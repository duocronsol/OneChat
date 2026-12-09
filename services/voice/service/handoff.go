package service

// Signed make-before-break media primitive. The application coordinator
// owns exact parent and endpoint authorization before calling this code.

import (
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
)

const maxHandoffs = 8

// beginHandoff installs a new bounded epoch but preserves the source peer
// and its existing forwarding route. It must be called under Server.mu
// after capacity admission by the future signed adapter.
func (s *Session) beginHandoff(r Request, source, previousEpoch string, previousRevision int) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !validMobileBind(r, time.Now().Unix()) || s.closed || s.outbound || s.attendedBound() || s.held || !connected(s.caller) {
		return errMobile
	}
	if source != "system" && source != "whatsapp" {
		return errMobile
	}
	old := s.mobile
	if old != nil && old.handoff && old.epoch == r.Epoch && old.system == r.System && old.whatsapp == r.Whatsapp && old.expires == r.Expires && old.active == source && old.previousEpoch == previousEpoch && old.previousRevision == previousRevision {
		return nil
	}
	if s.handoffEpochs == nil {
		s.handoffEpochs = make(map[string]bool)
	}
	if len(s.handoffEpochs) >= maxHandoffs || s.handoffEpochs[r.Epoch] || (old != nil && old.epoch == r.Epoch) {
		return errMobile
	}
	if old != nil {
		if old.handoff || old.epoch != previousEpoch || old.revision != previousRevision {
			return errMobile
		}
		if old.released || old.promoted {
			if source != "system" || old.peer != nil || (old.promoted && (old.closing || old.active != "system")) {
				return errMobile
			}
		} else if old.closing || old.active != source {
			return errMobile
		}
	} else if previousEpoch != "" || previousRevision != 0 || source != "system" {
		return errMobile
	}
	next := &mobileRace{epoch: r.Epoch, system: r.System, whatsapp: r.Whatsapp, expires: r.Expires, active: source, handoff: true, previousEpoch: previousEpoch, previousRevision: previousRevision}
	if source == "system" {
		if !connected(s.agent) || s.agentAnswer == "" || (old != nil && old.peer != nil) {
			return errMobile
		}
	} else {
		if old == nil || old.promoted || !old.answered || !connected(old.peer) || s.agent != nil {
			return errMobile
		}
		next.peer = old.peer
		next.offer = old.offer
		next.answered = old.answered
		next.answerHash = old.answerHash
	}
	if old != nil {
		s.handoffEpochs[old.epoch] = true
	}
	s.handoffEpochs[r.Epoch] = true
	s.mobile = next
	s.last = time.Now()
	return nil
}

// finishHandoff selects the exact prepared target in a single forwarding
// graph mutation. RTP reads/writes use this same session mutex. Failure or
// abort must never remove the still-active source. Provider leg termination
// is deliberately outside this media primitive.
func (s *Session) finishHandoff(r Request) error {
	s.mu.Lock()
	m := s.mobile
	if s.closed || m == nil || r.Epoch != m.epoch || r.Revision != 1 || r.Candidate != m.candidate(r.Endpoint) || m.candidate(r.Endpoint) == "" ||
		r.Effect != mobileEffectID(r.Epoch, r.Revision, r.Action, r.Endpoint, r.Candidate) || (r.Action != "handoff_commit" && r.Action != "handoff_abort") {
		s.mu.Unlock()
		return errMobile
	}
	if !m.handoff {
		ok := m.revision == r.Revision && m.lastEffect == r.Effect
		s.mu.Unlock()
		if ok {
			return nil
		}
		return errMobile
	}
	if m.active == r.Endpoint {
		s.mu.Unlock()
		return errMobile
	}
	source := m.active
	if r.Action == "handoff_commit" {
		if time.Now().Unix() >= m.expires || !connected(s.caller) || (source == "system" && !connected(s.agent)) || (source == "whatsapp" && !connected(m.peer)) ||
			(r.Endpoint == "system" && (!connected(s.agent) || s.agentAnswer == "")) ||
			(r.Endpoint == "whatsapp" && (!connected(m.peer) || !m.answered)) {
			s.mu.Unlock()
			return errMobile
		}
	}
	discardRole := r.Endpoint
	if r.Action == "handoff_commit" {
		discardRole = source
		m.active = r.Endpoint
	}
	discard := s.detachHandoffPeerLocked(discardRole)
	m.handoff = false
	m.revision = r.Revision
	m.isolated = discardRole
	m.lastEffect = r.Effect
	s.callerSeq.reset = true
	s.agentSeq.reset = true
	s.mobileSeq.reset = true
	s.last = time.Now()
	s.mu.Unlock()
	if discard != nil {
		discard.Close()
	}
	return nil
}

func (s *Session) detachHandoffPeerLocked(role string) *media.Peer {
	if role == "system" {
		p := s.agent
		s.agent = nil
		s.agentAnswer = ""
		return p
	}
	p := s.mobile.peer
	s.mobile.peer = nil
	s.mobile.offer = ""
	s.mobile.answered = false
	return p
}

func (s *Session) expireHandoffLocked(now time.Time) []*media.Peer {
	m := s.mobile
	if m == nil || !m.handoff || now.Unix() < m.expires {
		return nil
	}
	target := "system"
	if m.active == "system" {
		target = "whatsapp"
	}
	discard := s.detachHandoffPeerLocked(target)
	m.handoff = false
	m.revision = 1
	m.isolated = target
	m.lastEffect = mobileEffectID(m.epoch, 1, "handoff_abort", target, m.candidate(target))
	return []*media.Peer{discard}
}
