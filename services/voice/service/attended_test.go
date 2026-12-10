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

func TestSignedAttendedTransferMedia(t *testing.T)         { testSignedAttendedTransferMedia(t, false) }
func TestSignedOutboundAttendedTransferMedia(t *testing.T) { testSignedAttendedTransferMedia(t, true) }
func testSignedAttendedTransferMedia(t *testing.T, outbound bool) {
	ctx, cancel := context.WithTimeout(context.Background(), 40*time.Second)
	defer cancel()
	server := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, MaxSessions: 2}
	defer server.Close()
	base := Request{Site: server.Site, Account: "123", Call: "consult-parent"}
	if outbound {
		base.Call = "out-" + strings.Repeat("a", 32)
	}
	s, err := server.get(base, true)
	if err != nil {
		t.Fatal(err)
	}
	seq := 0
	send := func(r Request) (int, map[string]any) {
		seq++
		r.Site = base.Site
		r.Account = base.Account
		r.Call = base.Call
		return signed(t, server, r, fmt.Sprintf("attended-%d", seq))
	}
	require := func(r Request, want int) map[string]any {
		t.Helper()
		code, result := send(r)
		if code != want {
			t.Fatalf("%s: got %d want %d", r.Op, code, want)
		}
		return result
	}
	peer := func(label string) (*media.Peer, chan byte) {
		p, err := media.NewPeer(media.Config{}, label)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { p.Close() })
		ch := make(chan byte, 256)
		p.Connection.OnTrack(func(track *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
			for {
				pkt, _, err := track.ReadRTP()
				if err != nil {
					return
				}
				if len(pkt.Payload) > 0 {
					select {
					case ch <- pkt.Payload[0]:
					default:
					}
				}
			}
		})
		return p, ch
	}
	offer := func(p *media.Peer, role string, r *Request) {
		o, err := p.Offer(ctx)
		if err != nil {
			t.Fatal(err)
		}
		var a string
		if r == nil {
			a, err = s.answer(ctx, media.Config{}, role, o)
		} else {
			q := *r
			q.Op = "attended_offer"
			q.Expires = 0
			q.SDP = o
			a = require(q, 200)["sdp"].(string)
		}
		if err != nil {
			t.Fatal(err)
		}
		if err = p.SetAnswer(a); err != nil {
			t.Fatal(err)
		}
	}
	wait := func() {
		for {
			s.mu.Lock()
			ready := connected(s.caller) && connected(s.agent) && (!s.attendedBound() || connected(s.attended.peer))
			s.mu.Unlock()
			if ready {
				return
			}
			select {
			case <-ctx.Done():
				t.Fatal("ICE timeout")
			case <-time.After(40 * time.Millisecond):
			}
		}
	}
	c, cr := peer("customer")
	a, ar := peer("source")
	resumeOp := "resume"
	if outbound {
		// The server owns the customer offer and retains its provider leg.
		customerOffer := require(Request{Op: "outbound_offer"}, 200)["sdp"].(string)
		// No signed transfer before a provider answer.
		require(Request{Op: "attended_bind", Epoch: strings.Repeat("a", 32), Candidate: strings.Repeat("b", 32), Expires: time.Now().Unix() + 60}, 409)
		customerAnswer, e := c.Answer(ctx, customerOffer)
		if e != nil {
			t.Fatal(e)
		}
		require(Request{Op: "outbound_answer", SDP: customerAnswer}, 200)
		resumeOp = "outbound_enable"
	} else {
		offer(c, "caller", nil)
	}
	offer(a, "agent", nil)
	wait()
	if outbound {
		require(Request{Op: resumeOp}, 200)
	}
	var sn uint16
	phase := func(mark byte, peers []*media.Peer, chans []chan byte, expected []int) {
		t.Helper()
		for k := 0; k < 18; k++ {
			sn++
			for i, p := range peers {
				if p != nil {
					if e := p.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: sn, Timestamp: uint32(sn) * 960, SSRC: uint32(i + 1)}, Payload: []byte{mark + byte(i), 0xff, 0xfe}}); e != nil {
						t.Fatal(e)
					}
				}
			}
			time.Sleep(20 * time.Millisecond)
		}
		time.Sleep(100 * time.Millisecond)
		for i, ch := range chans {
			seen := false
		drain:
			for {
				select {
				case b := <-ch:
					if b >= mark && b < mark+byte(len(peers)) {
						if expected[i] < 0 || b != mark+byte(expected[i]) {
							t.Fatalf("RTP leak phase %d recipient %d from %d", mark, i, b)
						}
						seen = true
					}
				default:
					break drain
				}
			}
			if expected[i] >= 0 && !seen {
				t.Fatalf("missing RTP %d %d", mark, i)
			}
		}
	}
	phase(10, []*media.Peer{c, a}, []chan byte{cr, ar}, []int{1, 0})
	require(Request{Op: "hold"}, 200)
	bind := func(e, k string) Request {
		return Request{Op: "attended_bind", Epoch: strings.Repeat(e, 32), Candidate: strings.Repeat(k, 32), Expires: time.Now().Unix() + 60}
	}
	first := bind("a", "b")
	require(first, 409)
	server.AttendedPilot = true
	server.MaxSessions = 1
	require(first, 409)
	server.MaxSessions = 2
	require(first, 200)
	require(first, 200)
	require(Request{Op: resumeOp}, 409)
	require(Request{Op: "detach_agent"}, 409)
	b, br := peer("candidate-cancel")
	offer(b, "", &first)
	wait()
	phase(20, []*media.Peer{c, a, b}, []chan byte{cr, ar, br}, []int{-1, -1, -1})
	finish := func(r Request, action string) Request {
		r.Op = "attended_finish"
		r.Expires = 0
		r.Revision = 1
		r.Action = action
		r.Effect = mobileEffectID(r.Epoch, 1, action, "system", r.Candidate)
		return r
	}
	abort := finish(first, "attended_abort")
	require(abort, 200)
	require(abort, 200)
	require(finish(first, "attended_commit"), 409)
	require(Request{Op: resumeOp}, 200)
	phase(30, []*media.Peer{c, a, nil}, []chan byte{cr, ar, br}, []int{1, 0, -1})
	require(Request{Op: "hold"}, 200)
	second := bind("c", "d")
	require(second, 200)
	require(finish(second, "attended_commit"), 409)
	target, tr := peer("receiving-agent")
	offer(target, "", &second)
	wait()
	phase(40, []*media.Peer{c, a, target}, []chan byte{cr, ar, tr}, []int{-1, -1, -1})
	commit := finish(second, "attended_commit")
	require(commit, 200)
	require(commit, 200)
	require(abort, 409)
	phase(50, []*media.Peer{c, nil, target}, []chan byte{cr, ar, tr}, []int{2, -1, 0})
	proof := second
	proof.Op = "attended_status"
	proof.Expires = 0
	status := require(proof, 200)
	if outbound {
		if st := require(Request{Op: "status"}, 200); st["outbound"] != true || st["outbound_answered"] != true {
			t.Fatal(st)
		}
	}
	if status["action"] != "attended_commit" || status["held"] != false || status["agent_connected"] != true || status["caller_connected"] != true {
		t.Fatal(status)
	}
	require(Request{Op: "hold"}, 200)
	third := bind("e", "f")
	require(third, 200)
	server.Sweep(time.Now().Add(65 * time.Second))
	require(finish(third, "attended_commit"), 409)
	require(finish(third, "attended_abort"), 200)
	require(Request{Op: resumeOp}, 200)
	phase(60, []*media.Peer{c, nil, target}, []chan byte{cr, ar, tr}, []int{2, -1, 0})
}
