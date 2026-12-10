// SPDX-License-Identifier: AGPL-3.0-only
package service

import (
	"github.com/duocronsol/OneChat/services/voice/media"
	"strings"
	"testing"
)

func TestConferenceSignedNamespaceAndBuildGate(t *testing.T) {
	s := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, ConferencePilot: true}
	defer s.Close()
	r := Request{Site: s.Site, Account: conferenceAccount, Call: strings.Repeat("a", 64), Candidate: strings.Repeat("b", 32), Op: "conference_reserve"}
	code, _ := signed(t, s, r, "namespace-1")
	if media.ConferenceCodecAvailable() && code != 200 || !media.ConferenceCodecAvailable() && code != 409 {
		t.Fatalf("build gate %d", code)
	}
	r.Account = "ordinary"
	if code, _ = signed(t, s, r, "namespace-2"); code != 409 {
		t.Fatalf("cross namespace %d", code)
	}
	r.Account = conferenceAccount
	r.Op = "caller_offer"
	r.SDP = "v=0"
	if code, _ = signed(t, s, r, "namespace-3"); code != 409 {
		t.Fatalf("ordinary bypass %d", code)
	}
}
