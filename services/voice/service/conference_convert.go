// SPDX-License-Identifier: AGPL-3.0-only
package service

import (
	"net/http"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
	"github.com/pion/rtp"
)

type conferenceConversion struct {
	parent, caller, callee string
	expires                time.Time
	aborted                bool
}

func (s *Server) conversionStatusLocked(req Request) (map[string]any, error) {
	key := sessionKey{req.Site, conferenceAccount, req.Call}
	p, ok := s.conversions[key]
	if !ok {
		if s.conferences[key] != nil {
			return nil, errConference
		}
		return map[string]any{"room": req.Call, "source": req.Source, "caller_candidate": req.Candidate, "callee_candidate": req.System, "committed": false, "present": false, "aborted": false}, nil
	}
	if p.parent != req.Source || p.caller != req.Candidate || p.callee != req.System {
		return nil, errConference
	}
	return map[string]any{"room": req.Call, "source": p.parent, "caller_candidate": p.caller, "callee_candidate": p.callee,
		"committed": !p.aborted, "present": s.conferences[key] != nil, "aborted": p.aborted}, nil
}

func (s *Server) abortConversion(req Request) (map[string]any, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	key := sessionKey{req.Site, conferenceAccount, req.Call}
	if _, ok := s.conversions[key]; ok {
		return s.conversionStatusLocked(req)
	}
	if s.conferences[key] != nil || len(s.conversions) >= 10000 {
		return nil, errConference
	}
	if s.conversions == nil {
		s.conversions = map[sessionKey]conferenceConversion{}
	}
	s.conversions[key] = conferenceConversion{parent: req.Source, caller: req.Candidate, callee: req.System, aborted: true, expires: time.Now().Add(conferenceLifetime + 10*time.Minute)}
	return s.conversionStatusLocked(req)
}

// Both original peers remain attached to their existing DTLS/ICE
// transports. Allocate the entire mixer before changing the old route.
// Hold both seats until a durable application coordinator publishes consent.
func (s *Server) convertConference(req Request) (map[string]any, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	key := sessionKey{req.Site, conferenceAccount, req.Call}
	parent := sessionKey{req.Site, spliceAccount, req.Source}
	if _, ok := s.conversions[key]; ok {
		return s.conversionStatusLocked(req)
	}
	if !s.ConferencePilot || !s.InternalPilot || !media.ConferenceCodecAvailable() || len(s.conversions) >= 10000 || len(s.ended) >= 10000 || s.conferences[key] != nil {
		return nil, errConference
	}
	if _, ok := s.ended[key]; ok {
		return nil, errConference
	}
	v := s.sessions[parent]
	if v == nil {
		return nil, errConference
	}
	limit := s.MaxSessions
	if limit <= 0 {
		limit = 16
	}
	// Two mixer seats replace one existing session, requiring one extra slot.
	if s.usedLocked()+1 > limit {
		return nil, errConference
	}
	v.mu.Lock()
	defer v.mu.Unlock()
	now := time.Now()
	if !v.internal || v.closed || v.outbound || v.mobileBound() || v.attendedBound() || !v.held || !connected(v.caller) || !connected(v.agent) || v.callerBinding == nil || v.agentBinding == nil || now.Sub(v.created) >= conferenceLifetime {
		return nil, errConference
	}
	c := newConference(v.created)
	if e := c.reserve(req.Candidate, now); e != nil {
		c.close()
		return nil, e
	}
	if e := c.reserve(req.System, now); e != nil {
		c.close()
		return nil, e
	}
	c.mu.Lock()
	// Room lock prevents any clock tick observing a partial route change.
	for _, item := range []struct {
		id      string
		peer    *media.Peer
		binding *peerBinding
		seq     rewriter
	}{{req.Candidate, v.caller, v.callerBinding, v.callerSeq}, {req.System, v.agent, v.agentBinding, v.agentSeq}} {
		l := c.legs[item.id]
		l.peer = item.peer
		l.active = true
		l.held = true
		l.revision = 1
		l.action = "hold"
		// Preserve outbound RTP sequence and timestamp continuity on each peer.
		l.adopted = true
		l.output = item.seq
		l.output.reset = true
		item.binding.route.Store(&peerRoute{conference: c, candidate: item.id})
	}
	v.stopHoldLocked()
	v.stopPromptLocked()
	v.closed = true
	v.caller = nil
	v.agent = nil
	v.callerBinding = nil
	v.agentBinding = nil
	v.callerAnswer = ""
	v.agentAnswer = ""
	v.digits = nil
	if s.conferences == nil {
		s.conferences = map[sessionKey]*conferenceSession{}
	}
	if s.conversions == nil {
		s.conversions = map[sessionKey]conferenceConversion{}
	}
	if s.ended == nil {
		s.ended = map[sessionKey]time.Time{}
	}
	s.conferences[key] = c
	s.conversions[key] = conferenceConversion{parent: req.Source, caller: req.Candidate, callee: req.System, expires: now.Add(conferenceLifetime + 10*time.Minute)}
	delete(s.sessions, parent)
	// A delayed original offer must never recreate the replaced media.
	s.ended[parent] = now.Add(conferenceLifetime + 10*time.Minute)
	c.mu.Unlock()
	return s.conversionStatusLocked(req)
}

func (c *conferenceSession) pushAdopted(binding *peerBinding, route *peerRoute, peer *media.Peer, pkt *rtp.Packet) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	if binding.route.Load() != route {
		return true
	}
	l := c.legs[route.candidate]
	if c.closed || c.failed || l == nil || l.peer != peer || !l.adopted {
		return false
	}
	if l.active && time.Now().Before(l.expires) {
		_ = c.mixer.Push(l.seat, pkt)
	}
	return true
}

func (s *Server) serveConversion(w http.ResponseWriter, req Request) {
	fail := func() { write(w, 409, map[string]string{"error": "conference conversion unavailable"}) }
	if req.Account != conferenceAccount || !internalKey.MatchString(req.Call) || !internalKey.MatchString(req.Source) || req.Call == req.Source || !mobileKey.MatchString(req.Candidate) || !mobileKey.MatchString(req.System) || req.Candidate == req.System || req.SDP != "" || req.Prompt != "" || len(req.Prompts) != 0 || req.Epoch != "" || req.Whatsapp != "" || req.Expires != 0 || req.Endpoint != "" || req.Effect != "" || req.Action != "" || req.Revision != 0 || req.PreviousEpoch != "" || req.PreviousRevision != 0 {
		fail()
		return
	}
	var st map[string]any
	var e error
	switch req.Op {
	case "conference_convert":
		st, e = s.convertConference(req)
	case "conference_convert_abort":
		st, e = s.abortConversion(req)
	case "conference_convert_status":
		s.mu.Lock()
		st, e = s.conversionStatusLocked(req)
		s.mu.Unlock()
	default:
		fail()
		return
	}
	if e != nil {
		fail()
		return
	}
	write(w, 200, st)
}
