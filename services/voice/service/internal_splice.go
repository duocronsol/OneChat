// SPDX-License-Identifier: AGPL-3.0-only
package service

// A signed internal splice joins the two non-transferring endpoints of
// existing held, anchored calls. No SDP, extra peer, provider or PCM
// decoding is required. The successor starts HELD until durable publication
// and explicit resume. Original media keys are tombstoned atomically.
import (
	"errors"
	"net/http"
	"strings"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
)

var errSplice = errors.New("internal splice unavailable")

const spliceAccount = "onechat-internal"

type spliceRecord struct {
	original, consult, roles string
	expires                  time.Time
	aborted                  bool
}

func retained(s *Session, source string) (*media.Peer, *peerBinding, rewriter, *media.Peer) {
	if source == "caller" {
		return s.agent, s.agentBinding, s.agentSeq, s.caller
	}
	return s.caller, s.callerBinding, s.callerSeq, s.agent
}
func (s *Server) spliceStatusLocked(req Request) (map[string]any, error) {
	key := sessionKey{req.Site, req.Account, req.Candidate}
	p, ok := s.splices[key]
	if !ok {
		// Explicit absence cannot authorize reuse of another live/ended key.
		if _, exists := s.sessions[key]; exists {
			return nil, errSplice
		}
		if _, ended := s.ended[key]; ended {
			return nil, errSplice
		}
		return map[string]any{"committed": false, "aborted": false, "present": false, "original": req.Call, "consult": req.Source, "successor": req.Candidate, "roles": req.Endpoint}, nil
	}
	if p.original != req.Call || p.consult != req.Source || p.roles != req.Endpoint {
		return nil, errSplice
	}
	st := map[string]any{"committed": !p.aborted, "aborted": p.aborted, "present": false, "original": p.original, "consult": p.consult, "successor": req.Candidate, "roles": p.roles}
	if v := s.sessions[key]; v != nil {
		v.mu.Lock()
		st["present"] = !v.closed
		st["held"] = v.held
		st["caller_connected"] = connected(v.caller)
		st["agent_connected"] = connected(v.agent)
		v.mu.Unlock()
	}
	return st, nil
}
func (s *Server) splice(req Request) (map[string]any, error) {
	s.mu.Lock()
	if s.splices == nil {
		s.splices = map[sessionKey]spliceRecord{}
	}
	if s.ended == nil {
		s.ended = map[sessionKey]time.Time{}
	}
	k := sessionKey{req.Site, req.Account, req.Candidate}
	akey := sessionKey{req.Site, req.Account, req.Call}
	bkey := sessionKey{req.Site, req.Account, req.Source}
	if _, ok := s.splices[k]; ok {
		st, e := s.spliceStatusLocked(req)
		s.mu.Unlock()
		return st, e
	}
	if !s.InternalPilot || !s.AttendedPilot || len(s.splices) >= 10000 || len(s.ended) >= 9998 {
		s.mu.Unlock()
		return nil, errSplice
	}
	if _, exists := s.sessions[k]; exists {
		s.mu.Unlock()
		return nil, errSplice
	}
	if _, ended := s.ended[k]; ended {
		s.mu.Unlock()
		return nil, errSplice
	}
	a, b := s.sessions[akey], s.sessions[bkey]
	if a == nil || b == nil || a == b {
		s.mu.Unlock()
		return nil, errSplice
	}
	// All operations needing multiple session locks hold Server.mu first.
	a.mu.Lock()
	b.mu.Lock()
	unlock := func() { b.mu.Unlock(); a.mu.Unlock(); s.mu.Unlock() }
	valid := func(v *Session) bool {
		return v.internal && !v.closed && !v.outbound && !v.mobileBound() && !v.attendedBound() && v.held && connected(v.caller) && connected(v.agent) && v.callerBinding != nil && v.agentBinding != nil
	}
	if !valid(a) || !valid(b) {
		unlock()
		return nil, errSplice
	}
	roles := strings.Split(req.Endpoint, "-")
	remote, remoteBinding, remoteSeq, discardA := retained(a, roles[0])
	target, targetBinding, targetSeq, discardB := retained(b, roles[1])
	if remote == target || remote == discardA || remote == discardB || target == discardA || target == discardB || discardA == discardB {
		unlock()
		return nil, errSplice
	}
	now := time.Now()
	created := a.created
	if b.created.Before(created) {
		created = b.created
	}
	if now.Sub(created) >= 2*time.Hour {
		unlock()
		return nil, errSplice
	}
	next := &Session{internal: true, transferred: true, caller: remote, agent: target, callerBinding: remoteBinding, agentBinding: targetBinding, callerSeq: remoteSeq, agentSeq: targetSeq, held: true, created: created, last: now}
	next.callerSeq.reset = true
	next.agentSeq.reset = true
	next.mu.Lock()
	// Lock all old state before swapping binding pointers. A packet that
	// loaded an old route before the splice is discarded by the reader.
	for _, v := range []*Session{a, b} {
		v.stopHoldLocked()
		v.stopPromptLocked()
		v.closed = true
		v.caller = nil
		v.agent = nil
		v.callerAnswer = ""
		v.agentAnswer = ""
		v.digits = nil
		v.callerBinding = nil
		v.agentBinding = nil
	}
	remoteBinding.route.Store(&peerRoute{session: next, role: "caller"})
	targetBinding.route.Store(&peerRoute{session: next, role: "system"})
	delete(s.sessions, akey)
	delete(s.sessions, bkey)
	s.ended[akey] = now.Add(10 * time.Minute)
	s.ended[bkey] = now.Add(10 * time.Minute)
	s.sessions[k] = next
	// Proof survives close and retransmission; the successor itself expires
	// under the original call lifetime, never starts another 2-hour budget.
	s.splices[k] = spliceRecord{original: req.Call, consult: req.Source, roles: req.Endpoint, expires: now.Add(2*time.Hour + 10*time.Minute)}
	next.mu.Unlock()
	unlock()
	discardA.Close()
	discardB.Close()
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.spliceStatusLocked(req)
}

// Fences a delayed commit even after an uncertain response. An already
// committed splice is never reported as aborted.
func (s *Server) abortSplice(req Request) (map[string]any, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	k := sessionKey{req.Site, req.Account, req.Candidate}
	if _, ok := s.splices[k]; ok {
		return s.spliceStatusLocked(req)
	}
	if _, ok := s.sessions[k]; ok {
		return nil, errSplice
	}
	if _, ok := s.ended[k]; ok {
		return nil, errSplice
	}
	if len(s.splices) >= 10000 {
		return nil, errSplice
	}
	if s.splices == nil {
		s.splices = map[sessionKey]spliceRecord{}
	}
	s.splices[k] = spliceRecord{original: req.Call, consult: req.Source, roles: req.Endpoint, expires: time.Now().Add(2*time.Hour + 10*time.Minute), aborted: true}
	return s.spliceStatusLocked(req)
}
func (s *Server) serveSplice(w http.ResponseWriter, req Request) {
	fail := func() { write(w, 409, map[string]string{"error": "internal splice unavailable"}) }
	if req.Account != spliceAccount || !internalKey.MatchString(req.Call) || !internalKey.MatchString(req.Source) || !internalKey.MatchString(req.Candidate) || req.Call == req.Source || req.Call == req.Candidate || req.Source == req.Candidate || req.SDP != "" || req.Prompt != "" || len(req.Prompts) != 0 || req.Epoch != "" || req.System != "" || req.Whatsapp != "" || req.Expires != 0 || req.Revision != 0 || req.Effect != "" || req.Action != "" || req.PreviousEpoch != "" || req.PreviousRevision != 0 {
		fail()
		return
	}
	switch req.Endpoint {
	case "caller-caller", "caller-callee", "callee-caller", "callee-callee":
	default:
		fail()
		return
	}
	var st map[string]any
	var e error
	switch req.Op {
	case "internal_splice":
		st, e = s.splice(req)
	case "internal_splice_abort":
		st, e = s.abortSplice(req)
	case "internal_splice_status":
		s.mu.Lock()
		st, e = s.spliceStatusLocked(req)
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
