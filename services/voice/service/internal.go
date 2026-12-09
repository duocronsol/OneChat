package service

import (
	"context"
	"net/http"
	"regexp"
	"strings"
	"time"
)

var internalKey = regexp.MustCompile("^[a-f0-9]{64}$")

// Independent internal media namespace. Both participants offer SDP to the
// sidecar, never to one another. No provider or WhatsApp account is involved.
// Existing authenticated envelope and global capacity limit remain in force.
func (s *Server) serveInternal(w http.ResponseWriter, r *http.Request, req Request) {
	fail := func() { write(w, 409, map[string]string{"error": "internal media unavailable"}) }
	if req.Account != "onechat-internal" || !internalKey.MatchString(req.Call) || req.Prompt != "" || len(req.Prompts) != 0 ||
		req.Epoch != "" || req.System != "" || req.Whatsapp != "" || req.Expires != 0 || req.Revision != 0 || req.Endpoint != "" || req.Candidate != "" || req.Effect != "" || req.Action != "" || req.Source != "" || req.PreviousEpoch != "" || req.PreviousRevision != 0 {
		fail()
		return
	}
	if req.Op == "internal_close" && req.SDP == "" {
		s.end(req)
		write(w, 200, map[string]bool{"ok": true})
		return
	}
	if !s.InternalPilot && req.Op != "internal_status" && req.Op != "internal_hold" {
		fail()
		return
	}
	if req.Op == "internal_caller_offer" || req.Op == "internal_callee_offer" {
		if !strings.HasPrefix(req.SDP, "v=0") {
			fail()
			return
		}
		v, err := s.get(req, true)
		if err != nil {
			fail()
			return
		}
		role := "caller"
		if req.Op == "internal_callee_offer" {
			role = "agent"
		}
		ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
		defer cancel()
		answer, err := v.answer(ctx, s.Config, role, req.SDP)
		if err != nil {
			fail()
			return
		}
		write(w, 200, map[string]string{"sdp": answer})
		return
	}
	if req.SDP != "" {
		fail()
		return
	}
	v, err := s.get(req, false)
	if err != nil {
		fail()
		return
	}
	switch req.Op {
	case "internal_status":
		write(w, 200, v.status())
		return
	case "internal_hold":
		v.setHold(true, nil)
	case "internal_resume":
		if !s.InternalPilot {
			fail()
			return
		}
		st := v.status()
		if st.Caller != "connected" || st.Agent != "connected" || st.Outbound {
			fail()
			return
		}
		v.setHold(false, nil)
	default:
		fail()
		return
	}
	write(w, 200, map[string]bool{"ok": true})
}
