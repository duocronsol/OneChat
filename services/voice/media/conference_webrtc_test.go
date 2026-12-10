//go:build onechat_opus && cgo

// SPDX-License-Identifier: AGPL-3.0-only

package media

import (
	"context"
	"fmt"
	"github.com/pion/rtp"
	"github.com/pion/webrtc/v4"
	"math"
	"testing"
	"time"
)

func TestConferenceFourWebRTCPeers(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 40*time.Second)
	defer cancel()
	room := NewConferenceRoom()
	defer room.Close()
	type leg struct {
		seat           ConferenceSeat
		client, server *Peer
		codec          *ConferenceOpus
		rx             chan []byte
	}
	var legs [4]leg
	freq := []float64{400, 700, 1000, 1300}
	for i := range legs {
		l := &legs[i]
		var e error
		l.seat, e = room.Join()
		if e != nil {
			t.Fatal(e)
		}
		l.client, e = NewPeer(Config{}, fmt.Sprintf("client-%d", i))
		if e != nil {
			t.Fatal(e)
		}
		t.Cleanup(func() { l.client.Close() })
		l.server, e = NewPeer(Config{}, fmt.Sprintf("server-%d", i))
		if e != nil {
			t.Fatal(e)
		}
		t.Cleanup(func() { l.server.Close() })
		l.codec, e = NewConferenceOpus()
		if e != nil {
			t.Fatal(e)
		}
		defer l.codec.Close()
		l.rx = make(chan []byte, 256)
		l.server.Connection.OnTrack(func(track *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
			if track.Codec().MimeType != webrtc.MimeTypeOpus {
				return
			}
			for {
				p, _, e := track.ReadRTP()
				if e != nil {
					return
				}
				_ = room.Push(l.seat, p)
			}
		})
		l.client.Connection.OnTrack(func(track *webrtc.TrackRemote, _ *webrtc.RTPReceiver) {
			if track.Codec().MimeType != webrtc.MimeTypeOpus {
				return
			}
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
		offer, e := l.client.Offer(ctx)
		if e != nil {
			t.Fatal(e)
		}
		answer, e := l.server.Answer(ctx, offer)
		if e != nil {
			t.Fatal(e)
		}
		if e = l.client.SetAnswer(answer); e != nil {
			t.Fatal(e)
		}
	}
	for {
		ready := true
		for _, l := range legs {
			for _, p := range []*Peer{l.client, l.server} {
				state := p.Connection.ICEConnectionState()
				if p.Connection.ConnectionState() != webrtc.PeerConnectionStateConnected || (state != webrtc.ICEConnectionStateConnected && state != webrtc.ICEConnectionStateCompleted) {
					ready = false
				}
			}
		}
		if ready {
			break
		}
		select {
		case <-ctx.Done():
			t.Fatal("conference ICE timeout")
		case <-time.After(40 * time.Millisecond):
		}
	}
	write := func(seat ConferenceSeat, p *rtp.Packet) error {
		for _, l := range legs {
			if l.seat == seat {
				return l.server.Audio.WriteRTP(p)
			}
		}
		return ErrConferenceParticipant
	}
	for k := 0; k < 65; k++ {
		for i, l := range legs {
			var f ConferencePCM
			for j := range f {
				f[j] = int16(10000 * math.Sin(float64(k*len(f)+j)*2*math.Pi*freq[i]/48000))
			}
			payload, e := l.codec.Encode(f)
			if e != nil {
				t.Fatal(e)
			}
			if e = l.client.Audio.WriteRTP(&rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: uint16(k + 1), Timestamp: uint32(k+1) * 960, SSRC: uint32(i + 1)}, Payload: payload}); e != nil {
				t.Fatal(e)
			}
		}
		time.Sleep(20 * time.Millisecond)
		out, e := room.Tick()
		if e != nil {
			t.Fatal(e)
		}
		for i := range out {
			if e = room.Send(&out[i], write); e != nil {
				t.Fatal(e)
			}
		}
	}
	time.Sleep(150 * time.Millisecond)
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
				for k, hz := range freq {
					var re, im float64
					for n, v := range f {
						a := float64(n) * 2 * math.Pi * hz / 48000
						re += float64(v) * math.Cos(a)
						im += float64(v) * math.Sin(a)
					}
					energy[k] += re*re + im*im
				}
			default:
				break drain
			}
		}
		if frames < 25 {
			t.Fatalf("listener %d only received %d frames", i, frames)
		}
		for j, v := range energy {
			if i != j && (v < 1e10 || v < 10*energy[i]) {
				t.Fatalf("WebRTC mix-minus listener %d tone %d %.0f self %.0f", i, j, v, energy[i])
			}
		}
	}
}
