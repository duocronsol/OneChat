//go:build onechat_opus && cgo

// SPDX-License-Identifier: AGPL-3.0-only
package service

import (
	"context"
	"fmt"
	"math"
	"strings"
	"testing"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
	"github.com/pion/rtp"
	"github.com/pion/webrtc/v4"
)

func TestSignedActiveCallConferenceConversion(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 65*time.Second)
	defer cancel()
	s := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, InternalPilot: true, ConferencePilot: true, MaxSessions: 3}
	defer s.Close()
	parent, room := strings.Repeat("a", 64), strings.Repeat("b", 64)
	ids := []string{strings.Repeat("1", 32), strings.Repeat("2", 32), strings.Repeat("3", 32)}
	seq := 0
	require := func(req Request, want int) map[string]any {
		t.Helper()
		seq++
		req.Site = s.Site
		code, st := signed(t, s, req, fmt.Sprintf("convert-%d", seq))
		if code != want {
			t.Fatalf("%s got %d want %d", req.Op, code, want)
		}
		return st
	}
	internal := func(op, sdp string, want int) map[string]any {
		return require(Request{Account: spliceAccount, Call: parent, Op: op, SDP: sdp}, want)
	}
	conference := func(op, id, action, sdp string, rev, want int) map[string]any {
		return require(Request{Account: conferenceAccount, Call: room, Op: op, Candidate: id, Action: action, SDP: sdp, Revision: rev}, want)
	}
	type leg struct {
		peer  *media.Peer
		codec *media.ConferenceOpus
		rx    chan *rtp.Packet
	}
	legs := make([]leg, 3)
	for i := range legs {
		l := &legs[i]
		var e error
		l.peer, e = media.NewPeer(media.Config{}, fmt.Sprintf("converted-peer-%d", i))
		if e != nil {
			t.Fatal(e)
		}
		defer l.peer.Close()
		l.codec, e = media.NewConferenceOpus()
		if e != nil {
			t.Fatal(e)
		}
		defer l.codec.Close()
		l.rx = make(chan *rtp.Packet, 512)
		l.peer.Connection.OnTrack(func(tr *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
			for {
				p, _, e := tr.ReadRTP()
				if e != nil {
					return
				}
				select {
				case l.rx <- p:
				default:
				}
			}
		})
		if i == 2 {
			continue
		}
		offer, e := l.peer.Offer(ctx)
		if e != nil {
			t.Fatal(e)
		}
		role := "caller"
		if i == 1 {
			role = "callee"
		}
		ans := internal("internal_"+role+"_offer", offer, 200)["sdp"].(string)
		if e = l.peer.SetAnswer(ans); e != nil {
			t.Fatal(e)
		}
	}
	for {
		st := internal("internal_status", "", 200)
		if st["caller"] == "connected" && st["agent"] == "connected" {
			break
		}
		select {
		case <-ctx.Done():
			t.Fatal("ICE timeout")
		case <-time.After(40 * time.Millisecond):
		}
	}
	var n uint16
	freqs := []float64{400, 700, 1000}
	sendFrames := func(count, num int) {
		t.Helper()
		for j := 0; j < count; j++ {
			n++
			for i := 0; i < num; i++ {
				var f media.ConferencePCM
				for x := range f {
					f[x] = int16(10000 * math.Sin(float64(int(n)*len(f)+x)*2*math.Pi*freqs[i]/48000))
				}
				payload, e := legs[i].codec.Encode(f)
				if e != nil {
					t.Fatal(e)
				}
				if e = legs[i].peer.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: n, Timestamp: uint32(n) * 960, SSRC: uint32(i + 1)}, Payload: payload}); e != nil {
					t.Fatal(e)
				}
			}
			time.Sleep(20 * time.Millisecond)
		}
		time.Sleep(100 * time.Millisecond)
	}
	// Establish the original RTP flows before replacing them. The two
	// retained receivers must continue their existing SSRC/sequence space.
	sendFrames(20, 2)
	last := make([]*rtp.Packet, 2)
	for i := 0; i < 2; i++ {
	drain:
		for {
			select {
			case p := <-legs[i].rx:
				last[i] = p
			default:
				break drain
			}
		}
		if last[i] == nil {
			t.Fatal("no original audio")
		}
	}
	req := Request{Account: conferenceAccount, Call: room, Source: parent, Candidate: ids[0], System: ids[1], Op: "conference_convert"}
	require(req, 409)
	internal("internal_hold", "", 200)
	s.MaxSessions = 1
	require(req, 409)
	s.MaxSessions = 3
	aborted := req
	aborted.Call = strings.Repeat("d", 64)
	aborted.Op = "conference_convert_abort"
	if st := require(aborted, 200); st["aborted"] != true || st["committed"] != false {
		t.Fatal("abort proof")
	}
	aborted.Op = "conference_convert"
	if st := require(aborted, 200); st["aborted"] != true || st["committed"] != false {
		t.Fatal("late conversion bypassed abort")
	}
	if st := require(req, 200); st["committed"] != true || st["present"] != true {
		t.Fatal("conversion proof")
	}
	require(req, 200)
	bad := req
	bad.System = ids[2]
	require(bad, 409)
	internal("internal_status", "", 409)
	internal("internal_close", "", 200)
	for i := 0; i < 2; i++ {
		st := conference("conference_status", ids[i], "", "", 0, 200)
		if st["active"] != true || st["held"] != true || st["connected"] != true || st["revision"] != float64(1) {
			t.Fatal("held retained seat")
		}
	}
	sendFrames(12, 2)
	for i := 0; i < 2; i++ {
		if len(legs[i].rx) != 0 {
			t.Fatal("audio before activation")
		}
	}
	conference("conference_reserve", ids[2], "", "", 0, 200)
	offer, e := legs[2].peer.Offer(ctx)
	if e != nil {
		t.Fatal(e)
	}
	answer := conference("conference_offer", ids[2], "", offer, 0, 200)["sdp"].(string)
	if e = legs[2].peer.SetAnswer(answer); e != nil {
		t.Fatal(e)
	}
	for {
		st := conference("conference_status", ids[2], "", "", 0, 200)
		if st["connected"] == true {
			break
		}
		select {
		case <-ctx.Done():
			t.Fatal("third ICE timeout")
		case <-time.After(40 * time.Millisecond):
		}
	}
	conference("conference_command", ids[0], "resume", "", 2, 200)
	conference("conference_command", ids[1], "resume", "", 2, 200)
	conference("conference_command", ids[2], "activate", "", 1, 200)
	sendFrames(65, 3)
	for i, l := range legs {
		frames := 0
		var energy [3]float64
	drain2:
		for {
			select {
			case pkt := <-l.rx:
				frames++
				if i < 2 && frames == 1 {
					delta := uint16(pkt.SequenceNumber - last[i].SequenceNumber)
					if delta == 0 || delta > 10 || pkt.SSRC != last[i].SSRC {
						t.Fatalf("RTP discontinuity: peer %d delta %d", i, delta)
					}
				}
				f, e := l.codec.Decode(pkt.Payload)
				if e != nil {
					t.Fatal(e)
				}
				if frames < 10 {
					continue
				}
				for j, hz := range freqs {
					var re, im float64
					for k, v := range f {
						a := float64(k) * 2 * math.Pi * hz / 48000
						re += float64(v) * math.Cos(a)
						im += float64(v) * math.Sin(a)
					}
					energy[j] += re*re + im*im
				}
			default:
				break drain2
			}
		}
		if frames < 25 {
			t.Fatalf("peer %d only %d frames", i, frames)
		}
		for j, v := range energy {
			if i != j && (v < 1e10 || v < 8*energy[i]) {
				t.Fatalf("peer %d missing tone %d %.0f self %.0f", i, j, v, energy[i])
			}
		}
	}
	conference("conference_close", "", "", "", 0, 200)
	req.Op = "conference_convert_status"
	if st := require(req, 200); st["committed"] != true || st["present"] != false {
		t.Fatal("missing closed proof")
	}
	req.Op = "conference_convert"
	if st := require(req, 200); st["present"] != false {
		t.Fatal("closed conversion replay")
	}
}
