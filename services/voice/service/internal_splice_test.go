// SPDX-License-Identifier: AGPL-3.0-only
package service

import (
	"context"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
	"github.com/pion/rtp"
	"github.com/pion/webrtc/v4"
)

func TestSignedInternalSplice(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 55*time.Second)
	defer cancel()
	s := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, InternalPilot: true, AttendedPilot: true, MaxSessions: 2}
	defer s.Close()
	old, consult, next := strings.Repeat("a", 64), strings.Repeat("b", 64), strings.Repeat("c", 64)
	counter := 0
	require := func(r Request, want int) map[string]any {
		t.Helper()
		counter++
		r.Site = s.Site
		r.Account = spliceAccount
		code, st := signed(t, s, r, fmt.Sprintf("splice-%d", counter))
		if code != want {
			t.Fatalf("%s got %d want %d", r.Op, code, want)
		}
		return st
	}
	type leg struct {
		p          *media.Peer
		rx         chan byte
		call, role string
	}
	legs := []leg{{call: old, role: "caller"}, {call: old, role: "callee"}, {call: consult, role: "caller"}, {call: consult, role: "callee"}}
	for i := range legs {
		l := &legs[i]
		var e error
		l.p, e = media.NewPeer(media.Config{}, fmt.Sprintf("splice-browser-%d", i))
		if e != nil {
			t.Fatal(e)
		}
		defer l.p.Close()
		l.rx = make(chan byte, 256)
		l.p.Connection.OnTrack(func(track *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
			for {
				p, _, e := track.ReadRTP()
				if e != nil {
					return
				}
				if len(p.Payload) > 0 {
					select {
					case l.rx <- p.Payload[0]:
					default:
					}
				}
			}
		})
		offer, e := l.p.Offer(ctx)
		if e != nil {
			t.Fatal(e)
		}
		ans := require(Request{Call: l.call, Op: "internal_" + l.role + "_offer", SDP: offer}, 200)["sdp"].(string)
		if e = l.p.SetAnswer(ans); e != nil {
			t.Fatal(e)
		}
	}
	for _, k := range []string{old, consult} {
		for {
			st := require(Request{Call: k, Op: "internal_status"}, 200)
			if st["caller"] == "connected" && st["agent"] == "connected" {
				break
			}
			select {
			case <-ctx.Done():
				t.Fatal("ICE timeout")
			case <-time.After(50 * time.Millisecond):
			}
		}
	}
	req := Request{Call: old, Source: consult, Candidate: next, Endpoint: "callee-caller", Op: "internal_splice"}
	require(req, 409) // cannot join live calls without both holds
	require(Request{Call: old, Op: "internal_hold"}, 200)
	require(req, 409)
	require(Request{Call: consult, Op: "internal_hold"}, 200)
	probe := req
	probe.Op = "internal_splice_status"
	if st := require(probe, 200); st["committed"] != false {
		t.Fatal("false splice proof")
	}
	aborted := req
	aborted.Candidate = strings.Repeat("d", 64)
	aborted.Op = "internal_splice_abort"
	if st := require(aborted, 200); st["committed"] != false || st["aborted"] != true {
		t.Fatal("abort fence")
	}
	aborted.Op = "internal_splice"
	if st := require(aborted, 200); st["committed"] != false || st["aborted"] != true {
		t.Fatal("delayed commit bypassed abort")
	}
	s.AttendedPilot = false
	require(req, 409)
	s.AttendedPilot = true
	var n uint16
	phase := func(mark byte, indices []int, wants map[int]byte) {
		t.Helper()
		for i := 0; i < 20; i++ {
			n++
			for _, j := range indices {
				if e := legs[j].p.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: n, Timestamp: uint32(n) * 960, SSRC: uint32(j + 1)}, Payload: []byte{mark + byte(j), 0xff, 0xfe}}); e != nil {
					t.Fatal(e)
				}
			}
			time.Sleep(20 * time.Millisecond)
		}
		time.Sleep(100 * time.Millisecond)
		for j, l := range legs {
			seen := false
		drain:
			for {
				select {
				case m := <-l.rx:
					if m >= mark && m < mark+4 {
						if want, ok := wants[j]; !ok || want != m {
							t.Fatalf("unexpected packet %d on %d", m, j)
						}
						seen = true
					}
				default:
					break drain
				}
			}
			if _, ok := wants[j]; ok && !seen {
				t.Fatalf("no forwarded audio on %d", j)
			}
		}
	}
	phase(10, []int{0, 1, 2, 3}, nil)
	st := require(req, 200)
	if st["committed"] != true || st["present"] != true || st["held"] != true || st["caller_connected"] != true || st["agent_connected"] != true {
		t.Fatal("missing held successor proof")
	}
	require(req, 200)
	bad := req
	bad.Endpoint = "caller-caller"
	require(bad, 409)
	require(Request{Call: old, Op: "internal_status"}, 409)
	require(Request{Call: consult, Op: "internal_status"}, 409)
	require(Request{Call: old, Op: "internal_close"}, 200)
	require(Request{Call: consult, Op: "internal_close"}, 200)
	phase(20, []int{0, 3}, nil) // no audio until explicit resume
	require(Request{Call: next, Op: "internal_resume"}, 200)
	phase(30, []int{0, 3}, map[int]byte{0: 33, 3: 30})
	require(Request{Call: next, Op: "internal_hold"}, 200)
	phase(40, []int{0, 3}, nil)
	require(Request{Call: next, Op: "internal_resume"}, 200)
	phase(50, []int{0, 3}, map[int]byte{0: 53, 3: 50})
	require(Request{Call: next, Op: "internal_close"}, 200)
	if st := require(probe, 200); st["committed"] != true || st["present"] != false {
		t.Fatal("lost terminal proof")
	}
	if st := require(req, 200); st["present"] != false {
		t.Fatal("replayed closed splice")
	}
}
