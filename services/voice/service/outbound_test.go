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

func TestNativeOutboundBridge(t *testing.T) {
	s := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, MaxSessions: 2}
	defer s.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	customer, err := media.NewPeer(media.Config{}, "customer")
	if err != nil {
		t.Fatal(err)
	}
	defer customer.Close()
	agent, err := media.NewPeer(media.Config{}, "agent")
	if err != nil {
		t.Fatal(err)
	}
	defer agent.Close()
	ch1, ch2 := make(chan byte, 256), make(chan byte, 256)
	watch := func(p *media.Peer, ch chan byte) {
		p.Connection.OnTrack(func(track *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
			for {
				packet, _, e := track.ReadRTP()
				if e != nil {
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
	watch(customer, ch1)
	watch(agent, ch2)
	n := 0
	request := func(key, op, sdp string) (int, map[string]any) {
		n++
		return signed(t, s, Request{Site: s.Site, Account: "123", Call: key, Op: op, SDP: sdp}, fmt.Sprint(n))
	}
	require := func(key, op, sdp string) map[string]any {
		code, out := request(key, op, sdp)
		if code != 200 {
			t.Fatalf("%s: %d", op, code)
		}
		return out
	}
	require("check", "capabilities", "")
	offer := require("outgoing", "outbound_offer", "")["sdp"].(string)
	if offer != require("outgoing", "outbound_offer", "")["sdp"] {
		t.Fatal("offer changed")
	}
	if code, _ := request("outgoing", "outbound_enable", ""); code != 409 {
		t.Fatal("early unmute")
	}
	if code, _ := request("outgoing", "caller_offer", offer); code != 409 {
		t.Fatal("cross direction")
	}
	answer, err := customer.Answer(ctx, offer)
	if err != nil {
		t.Fatal(err)
	}
	require("outgoing", "outbound_answer", answer)
	require("outgoing", "outbound_answer", answer)
	if code, _ := request("outgoing", "outbound_answer", answer+"\r\n"); code != 409 {
		t.Fatal("conflicting answer")
	}
	agentOffer, err := agent.Offer(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if err = agent.SetAnswer(require("outgoing", "agent_offer", agentOffer)["sdp"].(string)); err != nil {
		t.Fatal(err)
	}
	for {
		status := require("outgoing", "status", "")
		if status["caller"] == "connected" && status["agent"] == "connected" {
			if status["held"] != true {
				t.Fatal("initial gate")
			}
			break
		}
		select {
		case <-ctx.Done():
			t.Fatal("connection timeout")
		case <-time.After(50 * time.Millisecond):
		}
	}
	// Legacy resume must not bypass the outbound gate.
	require("outgoing", "resume", "")
	if require("outgoing", "status", "")["held"] != true {
		t.Fatal("legacy resume bypass")
	}
	packets := func(first int, marker byte) {
		for i := first; i < first+20; i++ {
			for j, p := range []*media.Peer{customer, agent} {
				if e := p.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: uint16(i), Timestamp: uint32(i * 960), SSRC: uint32(j + 1)}, Payload: []byte{marker + byte(j), 0xff, 0xfe}}); e != nil {
					t.Fatal(e)
				}
			}
			time.Sleep(20 * time.Millisecond)
		}
	}
	packets(1, 1)
	select {
	case <-ch1:
		t.Fatal("audio while gated")
	case <-ch2:
		t.Fatal("audio while gated")
	case <-time.After(100 * time.Millisecond):
	}
	require("outgoing", "outbound_enable", "")
	packets(21, 7)
	for j, ch := range []chan byte{ch1, ch2} {
		select {
		case got := <-ch:
			if got != byte(8-j) {
				t.Fatalf("wrong audio: %d", got)
			}
		case <-ctx.Done():
			t.Fatal("no media")
		}
	}
	// Hold and resume after both legs have carried actual RTP. Drain old
	// packets so any newly forwarded hold marker is an unambiguous failure.
	require("outgoing", "hold", "")
	if require("outgoing", "status", "")["held"] != true {
		t.Fatal("hold not confirmed")
	}
	packets(41, 20)
	for _, ch := range []chan byte{ch1, ch2} {
		for draining := true; draining; {
			select {
			case got := <-ch:
				if got == 20 || got == 21 {
					t.Fatal("audio forwarded during hold")
				}
			default:
				draining = false
			}
		}
	}
	require("outgoing", "outbound_enable", "")
	if require("outgoing", "status", "")["held"] != false {
		t.Fatal("resume not confirmed")
	}
	packets(61, 30)
	for j, ch := range []chan byte{ch1, ch2} {
		for received := false; !received; {
			select {
			case got := <-ch:
				if got == byte(31-j) {
					received = true
				}
			case <-ctx.Done():
				t.Fatal("no audio after resume")
			}
		}
	}
	other := require("another", "outbound_offer", "")["sdp"].(string)
	if other == offer {
		t.Fatal("shared media")
	}
	if code, _ := request("third", "outbound_offer", ""); code != 409 {
		t.Fatal("capacity bypass")
	}
	require("outgoing", "close", "")
	if require("another", "status", "")["outbound"] != true {
		t.Fatal("unrelated call closed")
	}
	if code, _ := request("outgoing", "outbound_offer", ""); code != 409 {
		t.Fatal("resurrected")
	}
	require("another", "close", "")
	if require("check", "capabilities", "")["used"] != float64(0) {
		t.Fatal("session leaked")
	}
}
