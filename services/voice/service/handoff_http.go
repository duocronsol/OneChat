package service

import (
	"context"
	"net/http"
	"strings"
	"time"
)

// The active-call protocol is private and authenticated by the existing
// signed request envelope. The application must commit an exact operation
// journal before invoking it. No endpoint creates a parent media session.
func (s *Server) serveHandoff(w http.ResponseWriter, r *http.Request, req Request) {
	fail := func() { write(w, 409, map[string]string{"error": "handoff unavailable"}) }
	if !mobileKey.MatchString(req.Epoch) || req.Prompt != "" || len(req.Prompts) != 0 {
		fail()
		return
	}
	enabled := s.MobilePilot && s.HandoffPilot
	if req.Op == "handoff_bind" {
		if !enabled || (req.Source != "system" && req.Source != "whatsapp") || req.PreviousRevision < 0 || (req.PreviousEpoch != "" && !mobileKey.MatchString(req.PreviousEpoch)) || (req.PreviousEpoch == "" && req.PreviousRevision != 0) {
			fail()
			return
		}
		s.mu.Lock()
		v := s.sessions[sessionKey{req.Site, req.Account, req.Call}]
		if v == nil {
			s.mu.Unlock()
			fail()
			return
		}
		v.mu.Lock()
		bound := v.mobileBound()
		v.mu.Unlock()
		limit := s.MaxSessions
		if limit <= 0 {
			limit = 16
		}
		if !bound && s.usedLocked() >= limit {
			s.mu.Unlock()
			fail()
			return
		}
		err := v.beginHandoff(req, req.Source, req.PreviousEpoch, req.PreviousRevision)
		s.mu.Unlock()
		if err != nil {
			fail()
			return
		}
		write(w, 200, map[string]bool{"ok": true})
		return
	}
	if req.Source != "" || req.PreviousEpoch != "" || req.PreviousRevision != 0 || req.System != "" || req.Whatsapp != "" || req.Expires != 0 {
		fail()
		return
	}
	v, err := s.get(req, false)
	if err != nil {
		fail()
		return
	}
	if req.Op == "handoff_status" {
		if req.SDP != "" || req.Action != "" || req.Effect != "" || req.Endpoint != "" || req.Candidate != "" || req.Revision != 0 {
			fail()
			return
		}
		st, err := v.mobileStatus(req)
		if err != nil {
			fail()
			return
		}
		write(w, 200, st)
		return
	}
	if req.Op == "handoff_finish" {
		if req.SDP != "" || (!enabled && req.Action != "handoff_abort") || v.finishHandoff(req) != nil {
			fail()
			return
		}
		write(w, 200, map[string]bool{"ok": true})
		return
	}
	if !enabled || req.Revision != 0 || req.Action != "" || req.Effect != "" {
		fail()
		return
	}
	v.mu.Lock()
	m := v.mobile
	active := m != nil && m.handoff && m.epoch == req.Epoch && m.active != req.Endpoint && m.candidate(req.Endpoint) == req.Candidate
	v.mu.Unlock()
	if !active {
		fail()
		return
	}
	switch req.Op {
	case "handoff_browser_offer":
		if req.Endpoint != "system" || !strings.HasPrefix(req.SDP, "v=0") {
			fail()
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
		defer cancel()
		answer, err := v.answerScoped(ctx, s.Config, "agent", req.SDP, &req)
		if err != nil {
			fail()
			return
		}
		write(w, 200, map[string]string{"sdp": answer})
		return
	case "handoff_mobile_offer":
		if req.Endpoint != "whatsapp" || req.SDP != "" {
			fail()
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
		defer cancel()
		offer, err := v.mobileOffer(ctx, s.Config, req)
		if err != nil {
			fail()
			return
		}
		write(w, 200, map[string]string{"sdp": offer})
		return
	case "handoff_mobile_answer":
		if req.Endpoint != "whatsapp" || !strings.HasPrefix(req.SDP, "v=0") || v.mobileAnswer(req) != nil {
			fail()
			return
		}
		write(w, 200, map[string]bool{"ok": true})
		return
	default:
		fail()
	}
}
