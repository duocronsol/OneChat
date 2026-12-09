package service

import (
	"context"
	"errors"
	"fmt"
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
	server := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, MaxSessions: 2, MobilePilot: true, HandoffPilot: true}
	defer server.Close()
	base := Request{Site: server.Site, Account: "123", Call: "active-parent"}
	s, err := server.get(base, true)
	if err != nil {
		t.Fatal(err)
	}
	counter := 0
	send := func(r Request) (int, map[string]any) {
		counter++
		r.Site = base.Site
		r.Account = base.Account
		r.Call = base.Call
		return signed(t, server, r, fmt.Sprintf("handoff-%d", counter))
	}
	begin := func(r Request, source, previous string, rev int) error {
		r.Op = "handoff_bind"
		r.Source = source
		r.PreviousEpoch = previous
		r.PreviousRevision = rev
		if code, _ := send(r); code != 200 {
			return errors.New("signed bind rejected")
		}
		return nil
	}
	finish := func(r Request) error {
		r.Op = "handoff_finish"
		// The test's effect helper carries the binding fields; the signed
		// protocol accepts only the exact effect identity.
		r.System = ""
		r.Whatsapp = ""
		r.Expires = 0
		if code, _ := send(r); code != 200 {
			return errors.New("signed effect rejected")
		}
		return nil
	}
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
		var answer string
		if req == nil {
			answer, err = s.answerScoped(ctx, media.Config{}, role, offer, nil)
		} else {
			r := *req
			r.Op = "handoff_browser_offer"
			r.SDP = offer
			r.System = ""
			r.Whatsapp = ""
			r.Expires = 0
			code, res := send(r)
			if code != 200 {
				t.Fatalf("browser offer rejected: %d", code)
			}
			answer = res["sdp"].(string)
		}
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
	server.HandoffPilot = false
	if begin(first, "system", "", 0) == nil {
		t.Fatal("disabled pilot admitted")
	}
	server.HandoffPilot = true
	server.MaxSessions = 1
	if begin(first, "system", "", 0) == nil {
		t.Fatal("capacity bypass")
	}
	server.MaxSessions = 2
	if err := begin(first, "system", "", 0); err != nil {
		t.Fatal(err)
	}
	if err := finish(effect(first, "whatsapp", "handoff_commit")); err == nil {
		t.Fatal("early activation")
	}
	handset, hr := newPeer("handset")
	offerRequest := candidate(first, "whatsapp")
	offerRequest.Op = "handoff_mobile_offer"
	offerRequest.System = ""
	offerRequest.Whatsapp = ""
	offerRequest.Expires = 0
	legacy := offerRequest
	legacy.Op = "mobile_offer"
	if code, _ := send(legacy); code != 409 {
		t.Fatal("legacy negotiation bypass")
	}
	code, result := send(offerRequest)
	if code != 200 {
		t.Fatal("signed mobile offer rejected", code)
	}
	offer := result["sdp"].(string)
	answer, err := handset.Answer(ctx, offer)
	if err != nil {
		t.Fatal(err)
	}
	req := candidate(first, "whatsapp")
	req.SDP = answer
	req.Op = "handoff_mobile_answer"
	req.System = ""
	req.Whatsapp = ""
	req.Expires = 0
	if code, _ := send(req); code != 200 {
		t.Fatal("signed mobile answer rejected", code)
	}
	wait(handset)
	phase(20, []*media.Peer{caller, browser, handset}, []chan byte{cr, br, hr}, []int{1, 0, -1})
	commit := effect(first, "whatsapp", "handoff_commit")
	if err = finish(commit); err != nil {
		t.Fatal(err)
	}
	if err = finish(commit); err != nil {
		t.Fatal("idempotent commit", err)
	}
	phase(30, []*media.Peer{caller, nil, handset}, []chan byte{cr, br, hr}, []int{2, -1, 0})
	second := bind("d", "e", "f")
	if err = begin(second, "whatsapp", first.Epoch, 1); err != nil {
		t.Fatal(err)
	}
	if err = finish(commit); err == nil {
		t.Fatal("stale prior epoch")
	}
	newBrowser, nr := newPeer("new-browser")
	req = candidate(second, "system")
	connectBrowser(newBrowser, "agent", &req)
	wait(newBrowser)
	phase(40, []*media.Peer{caller, newBrowser, handset}, []chan byte{cr, nr, hr}, []int{2, -1, 0})
	if err = finish(effect(second, "system", "handoff_abort")); err != nil {
		t.Fatal(err)
	}
	phase(50, []*media.Peer{caller, nil, handset}, []chan byte{cr, nr, hr}, []int{2, -1, 0})
	third := bind("1", "2", "3")
	if err = begin(third, "whatsapp", second.Epoch, 1); err != nil {
		t.Fatal(err)
	}
	finalBrowser, fr := newPeer("return-browser")
	req = candidate(third, "system")
	connectBrowser(finalBrowser, "agent", &req)
	wait(finalBrowser)
	if err = finish(effect(third, "system", "handoff_commit")); err != nil {
		t.Fatal(err)
	}
	phase(60, []*media.Peer{caller, finalBrowser, nil}, []chan byte{cr, fr, hr}, []int{1, 0, -1})
	// Promotion releases the extra capacity slot but retains a fenced
	// media origin. A later active move must use exactly that origin.
	promote := candidate(third, "system")
	promote.Op = "mobile_promote"
	promote.Revision = 1
	promote.Action = "promote"
	promote.Effect = mobileEffectID(third.Epoch, 1, "promote", "system", third.System)
	promote.System = ""
	promote.Whatsapp = ""
	promote.Expires = 0
	if code, _ := send(promote); code != 200 {
		t.Fatal("promotion failed", code)
	}
	code, origin := send(Request{Op: "status"})
	if code != 200 || origin["handoff_origin_epoch"] != third.Epoch || origin["handoff_origin_revision"] != float64(1) {
		t.Fatal("missing origin", origin)
	}
	fourth := bind("4", "5", "6")
	if begin(fourth, "system", second.Epoch, 1) == nil {
		t.Fatal("stale promoted origin")
	}
	server.MaxSessions = 1
	if begin(fourth, "system", third.Epoch, 1) == nil {
		t.Fatal("promotion capacity bypass")
	}
	server.MaxSessions = 2
	if err = begin(fourth, "system", third.Epoch, 1); err != nil {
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
	if err = finish(effect(fourth, "whatsapp", "handoff_commit")); err == nil {
		t.Fatal("expired handoff committed")
	}
}
