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

func TestSignedConferenceRoom(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 55*time.Second)
	defer cancel()
	server := &Server{Site: "test.local", Auth: Authenticator{Secret: testSecret}, MaxSessions: 4}
	defer server.Close()
	roomID := strings.Repeat("a", 64)
	seq := 0
	require := func(op, id, action, sdp string, rev, want int) map[string]any {
		t.Helper()
		seq++
		code, res := signed(t, server, Request{Site: server.Site, Account: conferenceAccount, Call: roomID, Op: op, Candidate: id, Action: action, SDP: sdp, Revision: rev}, fmt.Sprintf("conference-%d", seq))
		if code != want {
			t.Fatalf("%s: got %d want %d", op, code, want)
		}
		return res
	}
	type leg struct {
		id    string
		peer  *media.Peer
		codec *media.ConferenceOpus
		rx    chan []byte
	}
	var legs [4]leg
	for i := range legs {
		legs[i].id = fmt.Sprintf("%032x", i+1)
	}
	require("conference_reserve", legs[0].id, "", "", 0, 409)
	server.ConferencePilot = true
	for i := range legs {
		l := &legs[i]
		require("conference_reserve", l.id, "", "", 0, 200)
		require("conference_reserve", l.id, "", "", 0, 200)
		if st := require("conference_status", l.id, "", "", 0, 200); st["active"] != false || st["held"] != true {
			t.Fatal("candidate not isolated")
		}
		require("conference_command", l.id, "activate", "", 1, 409)
		var e error
		l.peer, e = media.NewPeer(media.Config{}, fmt.Sprintf("conference-client-%d", i))
		if e != nil {
			t.Fatal(e)
		}
		t.Cleanup(func() { l.peer.Close() })
		l.codec, e = media.NewConferenceOpus()
		if e != nil {
			t.Fatal(e)
		}
		defer l.codec.Close()
		l.rx = make(chan []byte, 256)
		l.peer.Connection.OnTrack(func(track *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
			for {
				p, _, e := track.ReadRTP()
				if e != nil {
					return
				}
				select {
				case l.rx <- append([]byte(nil), p.Payload...):
				default:
				}
			}
		})
		offer, e := l.peer.Offer(ctx)
		if e != nil {
			t.Fatal(e)
		}
		answer := require("conference_offer", l.id, "", offer, 0, 200)["sdp"].(string)
		if duplicate := require("conference_offer", l.id, "", offer, 0, 200)["sdp"]; duplicate != answer {
			t.Fatal("offer not idempotent")
		}
		if e = l.peer.SetAnswer(answer); e != nil {
			t.Fatal(e)
		}
	}
	require("conference_reserve", strings.Repeat("f", 32), "", "", 0, 409)
	if _, e := server.get(Request{Site: server.Site, Account: "other", Call: "no-capacity"}, true); e == nil {
		t.Fatal("global capacity ignored")
	}
	for i := range legs {
		l := &legs[i]
		for {
			st := require("conference_status", l.id, "", "", 0, 200)
			if st["connected"] == true && connected(l.peer) {
				break
			}
			select {
			case <-ctx.Done():
				t.Fatal("ICE timeout")
			case <-time.After(40 * time.Millisecond):
			}
		}
	}
	// All four candidates are connected, but receive no media before consent.
	var k uint16
	freq := []float64{400, 700, 1000, 1300}
	sendFrames := func(n int) {
		t.Helper()
		for j := 0; j < n; j++ {
			k++
			for i, l := range legs {
				var f media.ConferencePCM
				for x := range f {
					f[x] = int16(10000 * math.Sin(float64(int(k)*len(f)+x)*2*math.Pi*freq[i]/48000))
				}
				payload, e := l.codec.Encode(f)
				if e != nil {
					t.Fatal(e)
				}
				if e = l.peer.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: k, Timestamp: uint32(k) * 960, SSRC: uint32(i + 1)}, Payload: payload}); e != nil {
					t.Fatal(e)
				}
			}
			time.Sleep(20 * time.Millisecond)
		}
	}
	sendFrames(15)
	for _, l := range legs {
		if len(l.rx) != 0 {
			t.Fatal("unconsented audio delivery")
		}
	}
	for _, l := range legs {
		require("conference_command", l.id, "activate", "", 1, 200)
		require("conference_command", l.id, "activate", "", 1, 200)
		require("conference_command", l.id, "mute", "", 1, 409)
		require("conference_heartbeat", l.id, "", "", 0, 200)
	}
	sendFrames(65)
	time.Sleep(120 * time.Millisecond)
	for i, l := range legs {
		var energy [4]float64
		frames := 0
	drain:
		for {
			select {
			case p := <-l.rx:
				f, e := l.codec.Decode(p)
				if e != nil {
					t.Fatal(e)
				}
				frames++
				if frames < 10 {
					continue
				}
				for j, hz := range freq {
					var re, im float64
					for n, v := range f {
						a := float64(n) * 2 * math.Pi * hz / 48000
						re += float64(v) * math.Cos(a)
						im += float64(v) * math.Sin(a)
					}
					energy[j] += re*re + im*im
				}
			default:
				break drain
			}
		}
		if frames < 25 {
			t.Fatalf("listener %d received only %d frames", i, frames)
		}
		for j, v := range energy {
			if i != j && (v < 1e10 || v < 8*energy[i]) {
				t.Fatalf("listener %d tone %d %.0f self %.0f", i, j, v, energy[i])
			}
		}
	}
	require("conference_command", legs[0].id, "mute", "", 2, 200)
	require("conference_command", legs[1].id, "hold", "", 2, 200)
	require("conference_remove", legs[2].id, "", "", 0, 200)
	require("conference_remove", legs[2].id, "", "", 0, 200)
	if st := require("conference_status", legs[2].id, "", "", 0, 200); st["present"] != false {
		t.Fatal("removed participant still present")
	}
	require("conference_reserve", legs[2].id, "", "", 0, 409)
	// Exact revision and independent controls.
	if st := require("conference_status", legs[0].id, "", "", 0, 200); st["muted"] != true || st["held"] != false {
		t.Fatal("mute state")
	}
	if st := require("conference_status", legs[1].id, "", "", 0, 200); st["held"] != true {
		t.Fatal("hold state")
	}
	require("conference_command", legs[1].id, "resume", "", 4, 409)
	require("conference_command", legs[1].id, "resume", "", 3, 200)
	// Expire all seats without a heartbeat; no stale room may be recreated.
	server.Sweep(time.Now().Add(46 * time.Second))
	if st := require("conference_status", legs[0].id, "", "", 0, 200); st["present"] != false {
		t.Fatal("expired seat")
	}
	require("conference_reserve", strings.Repeat("e", 32), "", "", 0, 409)
	require("conference_close", "", "", "", 0, 200)
	if _, e := server.get(Request{Site: server.Site, Account: "other", Call: "capacity-restored"}, true); e != nil {
		t.Fatal(e)
	}
}
