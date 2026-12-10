package service

// Private media primitive for an attended transfer. A durable application
// coordinator must authorize both agents and the consultation before use.
// The held customer never hears the candidate until exact commit.

import (
	"context"
	"crypto/sha256"
	"errors"
	"net/http"
	"strings"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
)

var errAttended = errors.New("attended transfer unavailable")

const maxAttended = 8

type attendedTransfer struct {
	epoch, candidate string
	expires          int64
	revision         int
	effect, action   string
	peer             *media.Peer
	offer            [32]byte
	answer           string
}

func (s *Session) attendedBound() bool { return s.attended != nil && s.attended.revision == 0 }
func (s *Session) beginAttended(r Request) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.closed || (s.outbound && !s.outboundAnswered) || s.mobileBound() || !s.held || !connected(s.caller) || !connected(s.agent) || !mobileKey.MatchString(r.Epoch) || !mobileKey.MatchString(r.Candidate) || r.Epoch == r.Candidate || r.Expires <= time.Now().Unix() || r.Expires > time.Now().Unix()+90 {
		return errAttended
	}
	if s.attendedBound() {
		a := s.attended
		if a.epoch == r.Epoch && a.candidate == r.Candidate && a.expires == r.Expires {
			return nil
		}
		return errAttended
	}
	if s.attendedEpochs == nil {
		s.attendedEpochs = make(map[string]bool)
	}
	if len(s.attendedEpochs) >= maxAttended || s.attendedEpochs[r.Epoch] {
		return errAttended
	}
	s.attendedEpochs[r.Epoch] = true
	s.attended = &attendedTransfer{epoch: r.Epoch, candidate: r.Candidate, expires: r.Expires}
	return nil
}
func (s *Session) attendedOffer(ctx context.Context, cfg media.Config, r Request) (string, error) {
	s.mu.Lock()
	a := s.attended
	if s.closed || !s.held || !s.attendedBound() || a.epoch != r.Epoch || a.candidate != r.Candidate || time.Now().Unix() >= a.expires {
		s.mu.Unlock()
		return "", errAttended
	}
	hash := sha256.Sum256([]byte(r.SDP))
	if a.peer != nil {
		if a.offer == hash && a.answer != "" {
			answer := a.answer
			s.mu.Unlock()
			return answer, nil
		}
		s.mu.Unlock()
		return "", errAttended
	}
	p, err := media.NewPeer(cfg, "attended-agent")
	if err != nil {
		s.mu.Unlock()
		return "", err
	}
	a.peer = p
	a.offer = hash
	s.attach(p, false)
	s.mu.Unlock()
	answer, err := p.Answer(ctx, r.SDP)
	s.mu.Lock()
	if s.closed || s.attended != a || !s.attendedBound() || a.peer != p || time.Now().Unix() >= a.expires || err != nil {
		if a.peer == p {
			a.peer = nil
			a.answer = ""
		}
		s.mu.Unlock()
		p.Close()
		return "", errAttended
	}
	a.answer = answer
	s.mu.Unlock()
	return answer, nil
}
func (s *Session) attendedFinish(r Request) error {
	s.mu.Lock()
	a := s.attended
	if s.closed || a == nil || a.epoch != r.Epoch || a.candidate != r.Candidate || r.Revision != 1 ||
		(r.Action != "attended_commit" && r.Action != "attended_abort") ||
		r.Effect != mobileEffectID(r.Epoch, 1, r.Action, "system", r.Candidate) {
		s.mu.Unlock()
		return errAttended
	}
	if a.revision == 1 {
		ok := a.effect == r.Effect
		s.mu.Unlock()
		if ok {
			return nil
		}
		return errAttended
	}
	var discard *media.Peer
	if r.Action == "attended_commit" {
		if time.Now().Unix() >= a.expires || (s.outbound && !s.outboundAnswered) || !s.held || !connected(s.caller) || !connected(s.agent) || !connected(a.peer) || a.answer == "" {
			s.mu.Unlock()
			return errAttended
		}
		discard = s.agent
		s.agent = a.peer
		s.agentOffer = a.offer
		s.agentAnswer = a.answer
		s.stopHoldLocked()
		s.stopPromptLocked()
		s.held = false
		s.callerSeq.reset = true
		s.agentSeq.reset = true
	} else {
		discard = a.peer
	}
	a.peer = nil
	a.answer = ""
	a.revision = 1
	a.effect = r.Effect
	a.action = r.Action
	s.last = time.Now()
	s.mu.Unlock()
	if discard != nil {
		discard.Close()
	}
	return nil
}
func (s *Session) expireAttendedLocked(now time.Time) *media.Peer {
	if !s.attendedBound() || now.Unix() < s.attended.expires {
		return nil
	}
	a := s.attended
	p := a.peer
	a.peer = nil
	a.answer = ""
	a.revision = 1
	a.action = "attended_abort"
	a.effect = mobileEffectID(a.epoch, 1, a.action, "system", a.candidate)
	return p
}
func (s *Server) bindAttended(r Request) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	v := s.sessions[sessionKey{r.Site, r.Account, r.Call}]
	if v == nil {
		return errAttended
	}
	v.mu.Lock()
	bound := v.attendedBound()
	v.mu.Unlock()
	limit := s.MaxSessions
	if limit <= 0 {
		limit = 16
	}
	if !bound && s.usedLocked() >= limit {
		return errAttended
	}
	return v.beginAttended(r)
}
func (s *Server) serveAttended(w http.ResponseWriter, r *http.Request, req Request) {
	fail := func() { write(w, 409, map[string]string{"error": "attended transfer unavailable"}) }
	if !mobileKey.MatchString(req.Epoch) || !mobileKey.MatchString(req.Candidate) || req.Prompt != "" || len(req.Prompts) != 0 ||
		req.System != "" || req.Whatsapp != "" || req.Endpoint != "" || req.Source != "" || req.PreviousEpoch != "" || req.PreviousRevision != 0 {
		fail()
		return
	}
	if !s.AttendedPilot && req.Op != "attended_status" && req.Op != "attended_probe" && !(req.Op == "attended_finish" && req.Action == "attended_abort") {
		fail()
		return
	}
	if req.Op == "attended_bind" {
		if req.SDP != "" || req.Revision != 0 || req.Action != "" || req.Effect != "" || s.bindAttended(req) != nil {
			fail()
			return
		}
		write(w, 200, map[string]bool{"ok": true})
		return
	}
	if req.Expires != 0 {
		fail()
		return
	}
	if req.Op == "attended_probe" {
		if req.SDP != "" || req.Action != "" || req.Effect != "" || req.Revision != 0 {
			fail()
			return
		}
		s.mu.Lock()
		v := s.sessions[sessionKey{req.Site, req.Account, req.Call}]
		if v == nil {
			s.mu.Unlock()
			write(w, 200, map[string]any{"present": false, "bound": false, "matching": false})
			return
		}
		v.mu.Lock()
		a := v.attended
		matching := a != nil && a.epoch == req.Epoch && a.candidate == req.Candidate
		result := map[string]any{"present": true, "bound": v.attendedBound(), "matching": matching, "held": v.held, "caller_connected": connected(v.caller), "agent_connected": connected(v.agent)}
		v.mu.Unlock()
		s.mu.Unlock()
		write(w, 200, result)
		return
	}
	v, err := s.get(req, false)
	if err != nil {
		fail()
		return
	}
	switch req.Op {
	case "attended_offer":
		if req.Revision != 0 || req.Action != "" || req.Effect != "" || !strings.HasPrefix(req.SDP, "v=0") {
			fail()
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
		defer cancel()
		answer, err := v.attendedOffer(ctx, s.Config, req)
		if err != nil {
			fail()
			return
		}
		write(w, 200, map[string]string{"sdp": answer})
		return
	case "attended_finish":
		if req.SDP != "" || v.attendedFinish(req) != nil {
			fail()
			return
		}
	case "attended_status":
		if req.SDP != "" || req.Action != "" || req.Effect != "" || req.Revision != 0 {
			fail()
			return
		}
		v.mu.Lock()
		a := v.attended
		if a == nil || a.epoch != req.Epoch || a.candidate != req.Candidate {
			v.mu.Unlock()
			fail()
			return
		}
		result := map[string]any{"epoch": a.epoch, "candidate": a.candidate, "revision": a.revision, "effect": a.effect, "action": a.action, "held": v.held, "caller_connected": connected(v.caller), "agent_connected": connected(v.agent), "candidate_connected": connected(a.peer), "expires": a.expires}
		v.mu.Unlock()
		write(w, 200, result)
		return
	default:
		fail()
		return
	}
	write(w, 200, map[string]bool{"ok": true})
}
