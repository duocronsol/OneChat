// SPDX-License-Identifier: AGPL-3.0-only
package service

import (
	"context"
	"crypto/sha256"
	"errors"
	"net/http"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
	"github.com/pion/rtp"
	"github.com/pion/webrtc/v4"
)

const conferenceAccount = "onechat-conference"
const conferenceLease = 45 * time.Second
const conferenceLifetime = 2 * time.Hour
const conferenceAdmissions = 16

var errConference = errors.New("conference unavailable")

type conferenceLeg struct {
	seat                media.ConferenceSeat
	peer                *media.Peer
	offer               [32]byte
	answer              string
	expires             time.Time
	revision            int
	action              string
	active, muted, held bool
	adopted             bool
	output              rewriter
}
type conferenceSession struct {
	mu      sync.Mutex
	mixer   *media.ConferenceRoom
	legs    map[string]*conferenceLeg
	used    map[string]bool
	created time.Time
	closed  bool
	failed  bool
	stop    chan struct{}
}

func newConference(now time.Time) *conferenceSession {
	c := &conferenceSession{mixer: media.NewConferenceRoom(), legs: map[string]*conferenceLeg{}, used: map[string]bool{}, created: now, stop: make(chan struct{})}
	go c.run()
	return c
}
func (c *conferenceSession) count() int { c.mu.Lock(); defer c.mu.Unlock(); return len(c.legs) }
func (c *conferenceSession) reserve(id string, now time.Time) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.closed || c.failed || now.Sub(c.created) >= conferenceLifetime {
		return errConference
	}
	if old := c.legs[id]; old != nil {
		if now.Before(old.expires) {
			return nil
		}
		return errConference
	}
	if c.used[id] || len(c.used) >= conferenceAdmissions || len(c.legs) >= media.ConferenceMaxParticipants {
		return errConference
	}
	seat, e := c.mixer.JoinHeld()
	if e != nil {
		return errConference
	}
	c.used[id] = true
	c.legs[id] = &conferenceLeg{seat: seat, expires: now.Add(conferenceLease), held: true}
	return nil
}
func (c *conferenceSession) offer(ctx context.Context, cfg media.Config, id, sdp string) (string, error) {
	c.mu.Lock()
	l := c.legs[id]
	if c.closed || c.failed || l == nil || l.active || !time.Now().Before(l.expires) {
		c.mu.Unlock()
		return "", errConference
	}
	hash := sha256.Sum256([]byte(sdp))
	if l.peer != nil {
		if l.offer == hash && l.answer != "" {
			a := l.answer
			c.mu.Unlock()
			return a, nil
		}
		c.mu.Unlock()
		return "", errConference
	}
	p, e := media.NewPeer(cfg, "conference")
	if e != nil {
		c.mu.Unlock()
		return "", errConference
	}
	l.peer = p
	l.offer = hash
	// Only this peer, this seat and its first audio track can feed the mixer.
	// Unactivated and held candidates cannot hear or inject conference audio.
	var claimed atomic.Bool
	p.Connection.OnTrack(func(track *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
		if !strings.EqualFold(track.Codec().MimeType, webrtc.MimeTypeOpus) {
			return
		}
		if !claimed.CompareAndSwap(false, true) {
			return
		}
		func() {
			for {
				pkt, _, e := track.ReadRTP()
				if e != nil {
					return
				}
				c.mu.Lock()
				current := c.legs[id]
				if c.closed || c.failed || current != l || l.peer != p {
					c.mu.Unlock()
					return
				}
				if l.active && time.Now().Before(l.expires) {
					_ = c.mixer.Push(l.seat, pkt)
				}
				c.mu.Unlock()
			}
		}()
	})
	c.mu.Unlock()
	answer, e := p.Answer(ctx, sdp)
	c.mu.Lock()
	if e != nil || c.closed || c.failed || c.legs[id] != l || l.peer != p || !time.Now().Before(l.expires) {
		if c.legs[id] == l && l.peer == p {
			l.peer = nil
			l.answer = ""
		}
		c.mu.Unlock()
		p.Close()
		return "", errConference
	}
	l.answer = answer
	c.mu.Unlock()
	return answer, nil
}
func (c *conferenceSession) command(id, action string, revision int, now time.Time) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	l := c.legs[id]
	if c.closed || c.failed || l == nil || !now.Before(l.expires) {
		return errConference
	}
	if revision == l.revision && action == l.action {
		return nil
	}
	if revision != l.revision+1 || revision > 10000 {
		return errConference
	}
	muted, held := l.muted, l.held
	switch action {
	case "activate":
		if l.active || l.answer == "" || !connected(l.peer) {
			return errConference
		}
		held = false
	case "mute", "unmute", "hold", "resume":
		if !l.active {
			return errConference
		}
		switch action {
		case "mute":
			muted = true
		case "unmute":
			muted = false
		case "hold":
			held = true
		case "resume":
			if !connected(l.peer) {
				return errConference
			}
			held = false
		}
	default:
		return errConference
	}
	if e := c.mixer.SetState(l.seat, muted, held); e != nil {
		c.mixer.Close()
		c.failed = true
		return errConference
	}
	l.active = true
	l.muted = muted
	l.held = held
	l.revision = revision
	l.action = action
	l.expires = now.Add(conferenceLease)
	return nil
}
func (c *conferenceSession) status(id string, renew bool, now time.Time) (map[string]any, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	l := c.legs[id]
	if c.closed || c.failed || l == nil || !now.Before(l.expires) {
		if !renew {
			return map[string]any{"candidate": id, "present": false}, nil
		}
		return nil, errConference
	}
	if renew {
		if !l.active || !connected(l.peer) {
			return nil, errConference
		}
		l.expires = now.Add(conferenceLease)
	}
	return map[string]any{"candidate": id, "present": true, "active": l.active, "connected": connected(l.peer), "muted": l.muted, "held": l.held, "revision": l.revision, "action": l.action, "count": len(c.legs)}, nil
}
func (c *conferenceSession) remove(id string) error {
	c.mu.Lock()
	l := c.legs[id]
	if l == nil {
		// Reserve a tombstone even if a delayed reservation has not arrived.
		if !c.used[id] && len(c.used) >= conferenceAdmissions {
			c.mu.Unlock()
			return errConference
		}
		c.used[id] = true
		c.mu.Unlock()
		return nil
	}
	e := c.mixer.Leave(l.seat)
	delete(c.legs, id)
	if e != nil {
		c.mixer.Close()
		c.failed = true
	}
	c.mu.Unlock()
	if l.peer != nil {
		l.peer.Close()
	}
	return e
}
func (c *conferenceSession) expire(now time.Time) bool {
	c.mu.Lock()
	var ids []string
	for id, l := range c.legs {
		if !now.Before(l.expires) {
			ids = append(ids, id)
		}
	}
	expired := c.closed || c.failed || now.Sub(c.created) >= conferenceLifetime
	c.mu.Unlock()
	// An expired lease must not be renewed after its deadline. The room clock
	// also checks expiry before every send, independent of the server sweeper.
	for _, id := range ids {
		_ = c.remove(id)
	}
	return expired || c.count() == 0
}
func (c *conferenceSession) close() {
	c.mu.Lock()
	if c.closed {
		c.mu.Unlock()
		return
	}
	c.closed = true
	close(c.stop)
	c.mixer.Close()
	var peers []*media.Peer
	for _, l := range c.legs {
		if l.peer != nil {
			peers = append(peers, l.peer)
		}
	}
	c.legs = nil
	c.mu.Unlock()
	for _, p := range peers {
		p.Close()
	}
}
func (c *conferenceSession) run() {
	ticker := time.NewTicker(20 * time.Millisecond)
	defer ticker.Stop()
	for {
		select {
		case <-c.stop:
			return
		case <-ticker.C:
			c.mu.Lock()
			if c.closed {
				c.mu.Unlock()
				return
			}
			now := time.Now()
			// Never mix expired participant speech into another listener's frame.
			// SetState flushes codec histories; sweeper releases peer resources.
			for _, l := range c.legs {
				if l.active && (!now.Before(l.expires) || now.Sub(c.created) >= conferenceLifetime) {
					if e := c.mixer.SetState(l.seat, true, true); e != nil {
						c.mixer.Close()
						c.failed = true
					}
					l.active = false
					l.held = true
					l.muted = true
				}
			}
			frames, e := c.mixer.Tick()
			if e == nil {
				for i := range frames {
					_ = c.mixer.Send(&frames[i], func(seat media.ConferenceSeat, pkt *rtp.Packet) error {
						for _, source := range c.legs {
							if source.active && !time.Now().Before(source.expires) {
								return errConference
							}
						}
						for _, l := range c.legs {
							if l.seat == seat && l.active && !l.held && connected(l.peer) && time.Now().Before(l.expires) {
								if l.adopted {
									pkt = l.output.packet(pkt)
								}
								return l.peer.Audio.WriteRTP(pkt)
							}
						}
						return errConference
					})
				}
			}
			c.mu.Unlock()
		}
	}
}
func (s *Server) conferenceGet(req Request, create bool) (*conferenceSession, error) {
	key := sessionKey{req.Site, req.Account, req.Call}
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.conferences == nil {
		s.conferences = map[sessionKey]*conferenceSession{}
	}
	if s.ended == nil {
		s.ended = map[sessionKey]time.Time{}
	}
	if _, ok := s.ended[key]; ok {
		return nil, errConference
	}
	c := s.conferences[key]
	if conversion, ok := s.conversions[key]; ok && (conversion.aborted || c == nil) {
		return nil, errConference
	}
	if !create {
		if c == nil {
			return nil, errConference
		}
		return c, nil
	}
	if c != nil {
		c.mu.Lock()
		existing := c.legs[req.Candidate] != nil
		c.mu.Unlock()
		if existing {
			return c, c.reserve(req.Candidate, time.Now())
		}
	}
	limit := s.MaxSessions
	if limit <= 0 {
		limit = 16
	}
	if s.usedLocked() >= limit || len(s.ended) >= 10000 {
		return nil, errConference
	}
	created := c == nil
	if created {
		c = newConference(time.Now())
	}
	if e := c.reserve(req.Candidate, time.Now()); e != nil {
		if created {
			c.close()
		}
		return nil, e
	}
	s.conferences[key] = c
	return c, nil
}
func (s *Server) conferenceEnd(req Request) {
	k := sessionKey{req.Site, req.Account, req.Call}
	s.mu.Lock()
	c := s.conferences[k]
	delete(s.conferences, k)
	if s.ended == nil {
		s.ended = map[sessionKey]time.Time{}
	}
	if c != nil || len(s.ended) < 10000 {
		s.ended[k] = time.Now().Add(10 * time.Minute)
	}
	// Close under the server lock to fence concurrent admission after end.
	if c != nil {
		c.close()
	}
	s.mu.Unlock()
}
func (s *Server) serveConference(w http.ResponseWriter, r *http.Request, req Request) {
	fail := func() { write(w, 409, map[string]string{"error": "conference unavailable"}) }
	if req.Account != conferenceAccount || !internalKey.MatchString(req.Call) || req.Prompt != "" || len(req.Prompts) != 0 || req.Epoch != "" || req.System != "" || req.Whatsapp != "" || req.Expires != 0 || req.Endpoint != "" || req.Effect != "" || req.Source != "" || req.PreviousEpoch != "" || req.PreviousRevision != 0 {
		fail()
		return
	}
	if req.Op == "conference_close" && req.Candidate == "" && req.SDP == "" && req.Revision == 0 && req.Action == "" {
		s.conferenceEnd(req)
		write(w, 200, map[string]bool{"ok": true})
		return
	}
	if !mobileKey.MatchString(req.Candidate) {
		fail()
		return
	}
	if (!s.ConferencePilot || !media.ConferenceCodecAvailable()) && req.Op != "conference_remove" && req.Op != "conference_status" {
		fail()
		return
	}
	if req.Op == "conference_offer" {
		if !strings.HasPrefix(req.SDP, "v=0") || req.Revision != 0 || req.Action != "" {
			fail()
			return
		}
	} else if req.SDP != "" {
		fail()
		return
	}
	if req.Op != "conference_command" && (req.Action != "" || req.Revision != 0) {
		fail()
		return
	}
	if req.Op == "conference_command" && (req.Action == "" || req.Revision <= 0) {
		fail()
		return
	}
	switch req.Op {
	case "conference_reserve", "conference_offer", "conference_command", "conference_status", "conference_heartbeat", "conference_remove":
	default:
		fail()
		return
	}
	c, e := s.conferenceGet(req, req.Op == "conference_reserve")
	if e != nil {
		if req.Op == "conference_status" {
			write(w, 200, map[string]any{"candidate": req.Candidate, "present": false})
			return
		}
		fail()
		return
	}
	switch req.Op {
	case "conference_reserve":
	case "conference_offer":
		ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
		defer cancel()
		answer, e := c.offer(ctx, s.Config, req.Candidate, req.SDP)
		if e != nil {
			fail()
			return
		}
		write(w, 200, map[string]string{"sdp": answer})
		return
	case "conference_command":
		if c.command(req.Candidate, req.Action, req.Revision, time.Now()) != nil {
			fail()
			return
		}
	case "conference_status", "conference_heartbeat":
		result, e := c.status(req.Candidate, req.Op == "conference_heartbeat", time.Now())
		if e != nil {
			fail()
			return
		}
		write(w, 200, result)
		return
	case "conference_remove":
		if c.remove(req.Candidate) != nil {
			fail()
			return
		}
	default:
		fail()
		return
	}
	write(w, 200, map[string]bool{"ok": true})
}
