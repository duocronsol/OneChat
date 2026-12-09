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

func TestSignedInternalAnchorHold(t *testing.T) {
	s := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, MaxSessions: 1}
	defer s.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 35*time.Second)
	defer cancel()
	base := Request{Site: s.Site, Account: "onechat-internal", Call: strings.Repeat("a", 64)}
	seq := 0
	send := func(op, sdp string) (int, map[string]any) {
		seq++
		r := base
		r.Op = op
		r.SDP = sdp
		return signed(t, s, r, fmt.Sprintf("internal-%d", seq))
	}
	makePeer := func(label string) (*media.Peer, chan byte) {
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
	a, ar := makePeer("caller")
	b, br := makePeer("callee")
	// A fast callee can negotiate before the caller; no peer-to-peer SDP.
	bo, err := b.Offer(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if code, _ := send("internal_callee_offer", bo); code != 409 {
		t.Fatal("disabled pilot")
	}
	s.InternalPilot = true
	if code, _ := send("agent_offer", bo); code != 409 {
		t.Fatal("legacy namespace bypass")
	}
	code, answer := send("internal_callee_offer", bo)
	if code != 200 {
		t.Fatal("callee offer", code)
	}
	if err = b.SetAnswer(answer["sdp"].(string)); err != nil {
		t.Fatal(err)
	}
	ao, err := a.Offer(ctx)
	if err != nil {
		t.Fatal(err)
	}
	code, answer = send("internal_caller_offer", ao)
	if code != 200 {
		t.Fatal("caller offer", code)
	}
	if err = a.SetAnswer(answer["sdp"].(string)); err != nil {
		t.Fatal(err)
	}
	for {
		code, proof := send("internal_status", "")
		if code == 200 && proof["caller"] == "connected" && proof["agent"] == "connected" && connected(a) && connected(b) {
			break
		}
		select {
		case <-ctx.Done():
			t.Fatal("ICE timeout")
		case <-time.After(40 * time.Millisecond):
		}
	}
	n := uint16(0)
	phase := func(marker byte, audible bool) {
		for i := 0; i < 30; i++ {
			n++
			for j, p := range []*media.Peer{a, b} {
				if err := p.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: n, Timestamp: uint32(n) * 960, SSRC: uint32(j + 1)}, Payload: []byte{marker + byte(j), 0xff, 0xfe}}); err != nil {
					t.Fatal(err)
				}
			}
			time.Sleep(20 * time.Millisecond)
		}
		time.Sleep(100 * time.Millisecond)
		for j, ch := range []chan byte{ar, br} {
			seen := false
		drain:
			for {
				select {
				case v := <-ch:
					if v == marker || v == marker+1 {
						if !audible || v != marker+byte(1-j) {
							t.Fatal("unexpected audio", marker, v)
						}
						seen = true
					}
				default:
					break drain
				}
			}
			if audible && !seen {
				t.Fatal("missing audio", marker, j)
			}
		}
	}
	phase(10, true)
	if code, _ := send("internal_hold", ""); code != 200 {
		t.Fatal("hold", code)
	}
	if code, p := send("internal_status", ""); code != 200 || p["held"] != true {
		t.Fatal("hold proof", p)
	}
	phase(20, false)
	if code, _ := send("internal_resume", ""); code != 200 {
		t.Fatal("resume", code)
	}
	phase(30, true)
	s.InternalPilot = false
	if code, _ := send("internal_hold", ""); code != 200 {
		t.Fatal("cleanup hold while disabled")
	}
	if code, _ := send("internal_resume", ""); code != 409 {
		t.Fatal("resume while disabled")
	}
	if code, _ := send("internal_close", ""); code != 200 {
		t.Fatal("close", code)
	}
	if code, _ := send("internal_status", ""); code != 409 {
		t.Fatal("closed session present")
	}
}
