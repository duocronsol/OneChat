// SPDX-License-Identifier: AGPL-3.0-only
package media

import (
	"errors"
	"sync"
	"testing"
)

func pcm(v int16) (f ConferencePCM) {
	for i := range f {
		f[i] = v
	}
	return
}
func seat(t *testing.T, m *ConferenceMixer) ConferenceSeat {
	t.Helper()
	s, e := m.Join()
	if e != nil {
		t.Fatal(e)
	}
	return s
}
func assertPCM(t *testing.T, got ConferencePCM, want int16) {
	t.Helper()
	if got != pcm(want) {
		t.Fatalf("frame differs from expected %d: first sample %d", want, got[0])
	}
}
func TestConferenceMixMinus(t *testing.T) {
	m := NewConferenceMixer()
	a, b, c := seat(t, m), seat(t, m), seat(t, m)
	out, e := m.Mix(1, map[ConferenceSeat]ConferencePCM{a: pcm(1000), b: pcm(2000), c: pcm(4000)})
	if e != nil {
		t.Fatal(e)
	}
	assertPCM(t, out[a], 3000)
	assertPCM(t, out[b], 2500)
	assertPCM(t, out[c], 1500)
	out, e = m.Mix(2, map[ConferenceSeat]ConferencePCM{a: pcm(1000)})
	if e != nil {
		t.Fatal(e)
	}
	assertPCM(t, out[a], 0)
	assertPCM(t, out[b], 500)
	assertPCM(t, out[c], 500)
	out, e = m.Mix(3, nil)
	if e != nil {
		t.Fatal(e)
	}
	for _, frame := range out {
		assertPCM(t, frame, 0)
	}
}
func TestConferenceMuteHoldAndHeadroom(t *testing.T) {
	m := NewConferenceMixer()
	a, b, c, d := seat(t, m), seat(t, m), seat(t, m), seat(t, m)
	if _, e := m.Join(); !errors.Is(e, ErrConferenceCapacity) {
		t.Fatalf("fifth seat: %v", e)
	}
	in := map[ConferenceSeat]ConferencePCM{a: pcm(32767), b: pcm(32767), c: pcm(32767), d: pcm(32767)}
	out, e := m.Mix(1, in)
	if e != nil {
		t.Fatal(e)
	}
	for _, frame := range out {
		assertPCM(t, frame, 32767)
	}
	for s := range in {
		in[s] = pcm(-32768)
	}
	out, e = m.Mix(2, in)
	if e != nil {
		t.Fatal(e)
	}
	for _, frame := range out {
		assertPCM(t, frame, -32768)
	}
	if e = m.SetState(b, true, false); e != nil {
		t.Fatal(e)
	}
	if e = m.SetState(c, false, true); e != nil {
		t.Fatal(e)
	}
	out, e = m.Mix(3, map[ConferenceSeat]ConferencePCM{a: pcm(100), b: pcm(32000), c: pcm(32000), d: pcm(300)})
	if e != nil {
		t.Fatal(e)
	}
	if _, ok := out[c]; ok {
		t.Fatal("held participant received speech")
	}
	assertPCM(t, out[a], 300)
	assertPCM(t, out[b], 200)
	assertPCM(t, out[d], 100)
}
func TestConferenceStaleAndForeignSeats(t *testing.T) {
	m := NewConferenceMixer()
	a, b := seat(t, m), seat(t, m)
	if e := m.Leave(b); e != nil {
		t.Fatal(e)
	}
	c := seat(t, m)
	if b == c {
		t.Fatal("seat reused")
	}
	foreign := seat(t, NewConferenceMixer())
	for _, invalid := range []ConferenceSeat{b, foreign, {}} {
		out, e := m.Mix(1, map[ConferenceSeat]ConferencePCM{a: pcm(100), invalid: pcm(1234)})
		if out != nil || !errors.Is(e, ErrConferenceParticipant) {
			t.Fatalf("invalid seat accepted: %v", e)
		}
		if !errors.Is(m.SetState(invalid, false, false), ErrConferenceParticipant) {
			t.Fatal("invalid state change")
		}
		if !errors.Is(m.Leave(invalid), ErrConferenceParticipant) {
			t.Fatal("invalid leave")
		}
	}
	out, e := m.Mix(1, map[ConferenceSeat]ConferencePCM{a: pcm(100)})
	if e != nil {
		t.Fatal(e)
	}
	assertPCM(t, out[c], 100)
	assertPCM(t, out[a], 0)
	for _, tick := range []uint64{0, 1} {
		if out, e := m.Mix(tick, nil); out != nil || !errors.Is(e, ErrConferenceFrame) {
			t.Fatalf("repeated tick: %v", e)
		}
	}
	out, e = m.Mix(4, nil)
	if e != nil {
		t.Fatal(e)
	}
	assertPCM(t, out[c], 0)
}
func TestConferenceConcurrentControls(t *testing.T) {
	m := NewConferenceMixer()
	a, b := seat(t, m), seat(t, m)
	var wg sync.WaitGroup
	wg.Add(2)
	go func() {
		defer wg.Done()
		for i := 0; i < 100; i++ {
			if e := m.SetState(b, i%2 == 0, false); e != nil {
				t.Error(e)
			}
		}
	}()
	go func() {
		defer wg.Done()
		for i := uint64(1); i <= 100; i++ {
			out, e := m.Mix(i, map[ConferenceSeat]ConferencePCM{a: pcm(10), b: pcm(20)})
			if e != nil {
				t.Error(e)
				return
			}
			if out[a] != pcm(0) && out[a] != pcm(20) {
				t.Error("invalid mix")
			}
		}
	}()
	wg.Wait()
}
func BenchmarkConferenceFourSeats(b *testing.B) {
	m := NewConferenceMixer()
	in := make(map[ConferenceSeat]ConferencePCM)
	for i := 0; i < ConferenceMaxParticipants; i++ {
		s, e := m.Join()
		if e != nil {
			b.Fatal(e)
		}
		in[s] = pcm(1000)
	}
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if _, e := m.Mix(uint64(i+1), in); e != nil {
			b.Fatal(e)
		}
	}
}
