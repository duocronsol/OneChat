package service

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
	"github.com/pion/rtp"
	"github.com/pion/webrtc/v4"
)

func TestActiveHandoffMedia(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 55*time.Second)
	defer cancel()
	s := &Session{created: time.Now(), last: time.Now()}
	defer s.close()
	newPeer := func(label string) (*media.Peer, chan byte) {
		p, err := media.NewPeer(media.Config{}, label)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = p.Close() })
		ch := make(chan byte, 512)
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
	connectBrowser := func(p *media.Peer, role string, req *Request) {
		offer, err := p.Offer(ctx)
		if err != nil {
			t.Fatal(err)
		}
		answer, err := s.answerScoped(ctx, media.Config{}, role, offer, req)
		if err != nil {
			t.Fatal(err)
		}
		if err = p.SetAnswer(answer); err != nil {
			t.Fatal(err)
		}
	}
	wait := func(peers ...*media.Peer) {
		for {
			ready := true
			for _, p := range peers {
				ready = ready && connected(p)
			}
			// The sidecar's peer connection state, not the remote client's
			// notification alone, is the actual commit precondition.
			s.mu.Lock()
			ready = ready && connected(s.caller)
			if s.agent != nil {
				ready = ready && connected(s.agent)
			}
			if s.mobile != nil && s.mobile.peer != nil {
				ready = ready && connected(s.mobile.peer)
			}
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
	caller, cr := newPeer("customer")
	browser, br := newPeer("browser")
	connectBrowser(caller, "caller", nil)
	connectBrowser(browser, "agent", nil)
	wait(caller, browser)
	seq := uint16(0)
	phase := func(mark byte, peers []*media.Peer, channels []chan byte, expected []int) {
		for i := 0; i < 25; i++ {
			seq++
			for j, p := range peers {
				if p != nil {
					err := p.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: seq, Timestamp: uint32(seq) * 960, SSRC: uint32(j + 1)}, Payload: []byte{mark + byte(j), 0xff, 0xfe}})
					if err != nil {
						t.Fatal(err)
					}
				}
			}
			time.Sleep(20 * time.Millisecond)
		}
		time.Sleep(150 * time.Millisecond)
		for j, ch := range channels {
			seen := false
		drain:
			for {
				select {
				case b := <-ch:
					if b >= mark && b < mark+byte(len(peers)) {
						if expected[j] < 0 || b != mark+byte(expected[j]) {
							t.Fatalf("RTP leak at phase %d to %d: %d", mark, j, b)
						}
						seen = true
					}
				default:
					break drain
				}
			}
			if expected[j] >= 0 && !seen {
				t.Fatalf("missing RTP at phase %d to %d", mark, j)
			}
		}
	}
	phase(10, []*media.Peer{caller, browser}, []chan byte{cr, br}, []int{1, 0})
	bind := func(a, b, c string) Request {
		return Request{Epoch: strings.Repeat(a, 32), System: strings.Repeat(b, 32), Whatsapp: strings.Repeat(c, 32), Expires: time.Now().Unix() + 45}
	}
	candidate := func(r Request, endpoint string) Request {
		r.Endpoint = endpoint
		r.Candidate = r.System
		if endpoint == "whatsapp" {
			r.Candidate = r.Whatsapp
		}
		return r
	}
	effect := func(r Request, endpoint, action string) Request {
		r = candidate(r, endpoint)
		r.Revision = 1
		r.Action = action
		r.Effect = mobileEffectID(r.Epoch, 1, action, endpoint, r.Candidate)
		return r
	}
	first := bind("a", "b", "c")
	if err := s.beginHandoff(first, "system", "", 0); err != nil {
		t.Fatal(err)
	}
	if err := s.finishHandoff(effect(first, "whatsapp", "handoff_commit")); err == nil {
		t.Fatal("early activation")
	}
	handset, hr := newPeer("handset")
	offer, err := s.mobileOffer(ctx, media.Config{}, candidate(first, "whatsapp"))
	if err != nil {
		t.Fatal(err)
	}
	answer, err := handset.Answer(ctx, offer)
	if err != nil {
		t.Fatal(err)
	}
	req := candidate(first, "whatsapp")
	req.SDP = answer
	if err = s.mobileAnswer(req); err != nil {
		t.Fatal(err)
	}
	wait(handset)
	phase(20, []*media.Peer{caller, browser, handset}, []chan byte{cr, br, hr}, []int{1, 0, -1})
	commit := effect(first, "whatsapp", "handoff_commit")
	if err = s.finishHandoff(commit); err != nil {
		t.Fatal(err)
	}
	if err = s.finishHandoff(commit); err != nil {
		t.Fatal("idempotent commit", err)
	}
	phase(30, []*media.Peer{caller, nil, handset}, []chan byte{cr, br, hr}, []int{2, -1, 0})
	second := bind("d", "e", "f")
	if err = s.beginHandoff(second, "whatsapp", first.Epoch, 1); err != nil {
		t.Fatal(err)
	}
	if err = s.finishHandoff(commit); err == nil {
		t.Fatal("stale prior epoch")
	}
	newBrowser, nr := newPeer("new-browser")
	req = candidate(second, "system")
	connectBrowser(newBrowser, "agent", &req)
	wait(newBrowser)
	phase(40, []*media.Peer{caller, newBrowser, handset}, []chan byte{cr, nr, hr}, []int{2, -1, 0})
	if err = s.finishHandoff(effect(second, "system", "handoff_abort")); err != nil {
		t.Fatal(err)
	}
	phase(50, []*media.Peer{caller, nil, handset}, []chan byte{cr, nr, hr}, []int{2, -1, 0})
	third := bind("1", "2", "3")
	if err = s.beginHandoff(third, "whatsapp", second.Epoch, 1); err != nil {
		t.Fatal(err)
	}
	finalBrowser, fr := newPeer("return-browser")
	req = candidate(third, "system")
	connectBrowser(finalBrowser, "agent", &req)
	wait(finalBrowser)
	if err = s.finishHandoff(effect(third, "system", "handoff_commit")); err != nil {
		t.Fatal(err)
	}
	phase(60, []*media.Peer{caller, finalBrowser, nil}, []chan byte{cr, fr, hr}, []int{1, 0, -1})
	fourth := bind("4", "5", "6")
	if err = s.beginHandoff(fourth, "system", third.Epoch, 1); err != nil {
		t.Fatal(err)
	}
	s.mu.Lock()
	discard := s.expireHandoffLocked(time.Unix(fourth.Expires, 0))
	s.mu.Unlock()
	for _, p := range discard {
		if p != nil {
			p.Close()
		}
	}
	phase(70, []*media.Peer{caller, finalBrowser}, []chan byte{cr, fr}, []int{1, 0})
	if err = s.finishHandoff(effect(fourth, "whatsapp", "handoff_commit")); err == nil {
		t.Fatal("expired handoff committed")
	}
}
