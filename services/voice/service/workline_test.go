package service

import (
	"context"
	"fmt"
	"testing"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
	"github.com/pion/rtp"
	"github.com/pion/webrtc/v4"
)

// Real local WebRTC peers with overlapping call lifetimes. Verify no
// cross-session RTP, confirmed hold, independent swap and cleanup.
func TestConcurrentWorklineMedia(t *testing.T) {
	for _, outgoing := range []bool{false, true} {
		t.Run(fmt.Sprintf("second_outgoing_%v", outgoing), func(t *testing.T) {
			s := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, MaxSessions: 2}
			defer s.Close()
			ctx, cancel := context.WithTimeout(context.Background(), 40*time.Second)
			defer cancel()
			n := 0
			req := func(key, op, sdp string) (int, map[string]any) {
				n++
				return signed(t, s, Request{Site: s.Site, Account: "123", Call: key, Op: op, SDP: sdp}, fmt.Sprint(n))
			}
			must := func(key, op, sdp string) map[string]any {
				status, v := req(key, op, sdp)
				if status != 200 {
					t.Fatalf("%s %s: %d", key, op, status)
				}
				return v
			}
			peers := make([]*media.Peer, 4)
			received := make([]chan byte, 4)
			for i := range peers {
				p, err := media.NewPeer(media.Config{}, fmt.Sprintf("peer-%d", i))
				if err != nil {
					t.Fatal(err)
				}
				peers[i] = p
				defer p.Close()
				ch := make(chan byte, 512)
				received[i] = ch
				p.Connection.OnTrack(func(track *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
					for {
						packet, _, err := track.ReadRTP()
						if err != nil {
							return
						}
						if len(packet.Payload) > 0 {
							select {
							case ch <- packet.Payload[0]:
							default:
							}
						}
					}
				})
			}
			names := []string{"one", "two"}
			for i, key := range names {
				caller, agent := peers[2*i], peers[2*i+1]
				if i == 1 && outgoing {
					offer := must(key, "outbound_offer", "")["sdp"].(string)
					ans, err := caller.Answer(ctx, offer)
					if err != nil {
						t.Fatal(err)
					}
					must(key, "outbound_answer", ans)
				} else {
					offer, err := caller.Offer(ctx)
					if err != nil {
						t.Fatal(err)
					}
					if err = caller.SetAnswer(must(key, "caller_offer", offer)["sdp"].(string)); err != nil {
						t.Fatal(err)
					}
				}
				offer, err := agent.Offer(ctx)
				if err != nil {
					t.Fatal(err)
				}
				if err = agent.SetAnswer(must(key, "agent_offer", offer)["sdp"].(string)); err != nil {
					t.Fatal(err)
				}
				for {
					state := must(key, "status", "")
					if state["caller"] == "connected" && state["agent"] == "connected" {
						break
					}
					select {
					case <-ctx.Done():
						t.Fatal("peer connection timeout")
					case <-time.After(50 * time.Millisecond):
					}
				}
				if i == 1 && outgoing {
					must(key, "outbound_enable", "")
				}
			}
			if must("check", "capabilities", "")["used"] != float64(2) {
				t.Fatal("expected two live sessions")
			}
			if code, _ := req("overflow", "outbound_offer", ""); code != 409 {
				t.Fatal("capacity overflow")
			}
			// Collect actual packets for every live leg; any wrong marker fails even
			// if the expected marker is also received. Held leg must receive none.
			seq := 0
			phase := func(base byte, live [4]bool, send [4]bool) {
				for i := 0; i < 25; i++ {
					seq++
					for j, p := range peers {
						if send[j] {
							err := p.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: uint16(seq), Timestamp: uint32(seq * 960), SSRC: uint32(j + 1)}, Payload: []byte{base + byte(j), 0xff, 0xfe}})
							if err != nil {
								t.Fatal(err)
							}
						}
					}
					time.Sleep(20 * time.Millisecond)
				}
				time.Sleep(150 * time.Millisecond)
				for j, ch := range received {
					seen := false
					for draining := true; draining; {
						select {
						case mark := <-ch:
							if mark >= base && mark < base+4 {
								if !live[j] || mark != base+byte(j^1) {
									t.Fatalf("unexpected RTP on peer %d: marker %d in phase %d", j, mark, base)
								}
								seen = true
							}
						default:
							draining = false
						}
					}
					if live[j] && !seen {
						t.Fatalf("missing audio peer %d phase %d", j, base)
					}
				}
			}
			all := [4]bool{true, true, true, true}
			phase(10, all, all)
			must("one", "hold", "")
			if must("one", "status", "")["held"] != true {
				t.Fatal("hold not confirmed")
			}
			phase(20, [4]bool{false, false, true, true}, all)
			must("two", "hold", "")
			if must("two", "status", "")["held"] != true {
				t.Fatal("second hold not confirmed")
			}
			must("one", "resume", "")
			if must("one", "status", "")["held"] != false {
				t.Fatal("resume not confirmed")
			}
			phase(30, [4]bool{true, true, false, false}, all)
			must("one", "close", "")
			if outgoing {
				must("two", "outbound_enable", "")
			} else {
				must("two", "resume", "")
			}
			phase(40, [4]bool{false, false, true, true}, [4]bool{false, false, true, true})
			must("two", "close", "")
			if must("check", "capabilities", "")["used"] != float64(0) {
				t.Fatal("leaked sessions")
			}
		})
	}
}
