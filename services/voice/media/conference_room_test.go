//go:build onechat_opus && cgo

// SPDX-License-Identifier: AGPL-3.0-only

package media

import (
	"github.com/pion/rtp"
	"math"
	"testing"
)

func TestConferenceRoomEncodedFrames(t *testing.T) {
	r := NewConferenceRoom()
	defer r.Close()
	seats := make([]ConferenceSeat, 4)
	enc := make([]*ConferenceOpus, 4)
	dec := make([]*ConferenceOpus, 4)
	for i := range seats {
		var e error
		seats[i], e = r.Join()
		if e != nil {
			t.Fatal(e)
		}
		enc[i], e = NewConferenceOpus()
		if e != nil {
			t.Fatal(e)
		}
		defer enc[i].Close()
		dec[i], e = NewConferenceOpus()
		if e != nil {
			t.Fatal(e)
		}
		defer dec[i].Close()
	}
	if _, e := r.Join(); e != ErrConferenceCapacity {
		t.Fatal("capacity")
	}
	var seq uint16 = 65530
	var stamp uint32 = 0xffffd000
	var old *rtp.Packet
	var outputs []ConferenceOutput
	var energy [4][4]float64
	freq := []float64{400, 700, 1000, 1300}
	for k := 0; k < 30; k++ {
		for i, s := range seats {
			var f ConferencePCM
			for j := range f {
				f[j] = int16(10000 * math.Sin(float64(k*len(f)+j)*2*math.Pi*freq[i]/48000))
			}
			payload, e := enc[i].Encode(f)
			if e != nil {
				t.Fatal(e)
			}
			pkt := &rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: seq, Timestamp: stamp, SSRC: uint32(i + 1)}, Payload: payload}
			if e = r.Push(s, pkt); e != nil {
				t.Fatalf("push %d/%d: %v", k, i, e)
			}
			if e = r.Push(s, pkt); e == nil {
				t.Fatal("duplicate")
			}
			if i == 0 {
				old = pkt
			}
		}
		seq++
		stamp += 960
		var e error
		outputs, e = r.Tick()
		if e != nil {
			t.Fatal(e)
		}
		if len(outputs) != 4 {
			t.Fatal("missing participants")
		}
		for i := range outputs {
			o := outputs[i]
			copy := o
			e = r.Send(&o, func(s ConferenceSeat, p *rtp.Packet) error {
				j := 0
				for seats[j] != s {
					j++
				}
				f, e := dec[j].Decode(p.Payload)
				if e != nil {
					return e
				}
				if k > 12 {
					for l, hz := range freq {
						var re, im float64
						for n, v := range f {
							a := float64(n) * 2 * math.Pi * hz / 48000
							re += float64(v) * math.Cos(a)
							im += float64(v) * math.Sin(a)
						}
						energy[j][l] += re*re + im*im
					}
				}
				return nil
			})
			if e != nil {
				t.Fatal(e)
			}
			if e = r.Send(&copy, func(ConferenceSeat, *rtp.Packet) error { t.Fatal("duplicate send"); return nil }); e == nil {
				t.Fatal("copied handle")
			}
		}
	}
	for i := range energy {
		for j, v := range energy[i] {
			if i != j && (v < 1e10 || v < 10*energy[i][i]) {
				t.Fatalf("mix-minus failed listener %d tone %d: %.0f self %.0f", i, j, v, energy[i][i])
			}
		}
	}
	pending, e := r.Tick()
	if e != nil {
		t.Fatal(e)
	}
	if e = r.SetState(seats[0], true, false); e != nil {
		t.Fatal(e)
	}
	for i := range pending {
		if r.Send(&pending[i], func(ConferenceSeat, *rtp.Packet) error { t.Fatal("stale audio"); return nil }) == nil {
			t.Fatal("stale handle")
		}
	}
	if e = r.SetState(seats[0], false, false); e != nil {
		t.Fatal(e)
	}
	if e = r.Push(seats[0], old); e == nil {
		t.Fatal("stale packet after unmute")
	}
	if e = r.SetState(seats[1], false, true); e != nil {
		t.Fatal(e)
	}
	pending, e = r.Tick()
	if e != nil {
		t.Fatal(e)
	}
	if len(pending) != 3 {
		t.Fatal("held recipient")
	}
	if e = r.Leave(seats[2]); e != nil {
		t.Fatal(e)
	}
	for i := range pending {
		if r.Send(&pending[i], func(ConferenceSeat, *rtp.Packet) error { t.Fatal("removed voice leaked"); return nil }) == nil {
			t.Fatal("revocation fence")
		}
	}
	if e = r.Push(seats[2], old); e != ErrConferenceParticipant {
		t.Fatal("stale seat")
	}
	r.Close()
	if _, e = r.Tick(); e == nil {
		t.Fatal("closed room")
	}
}
