//go:build onechat_opus && cgo

// SPDX-License-Identifier: AGPL-3.0-only
//
package media

import (
	"math"
	"testing"
)

func TestConferenceOpusRoundTrip(t *testing.T) {
	c, e := NewConferenceOpus()
	if e != nil {
		t.Fatal(e)
	}
	defer c.Close()
	var f ConferencePCM
	var peak int16
	for k := 0; k < 10; k++ {
		for i := range f {
			f[i] = int16(10000 * math.Sin(float64(i+k*len(f))*2*math.Pi*440/48000))
		}
		p, e := c.Encode(f)
		if e != nil {
			t.Fatal(e)
		}
		d, e := c.Decode(p)
		if e != nil {
			t.Fatal(e)
		}
		for _, v := range d {
			if v > peak {
				peak = v
			}
		}
	}
	if peak < 3000 {
		t.Fatalf("round-trip audio too quiet: %d", peak)
	}
	if _, e = c.Decode(nil); e != nil {
		t.Fatal(e)
	}
	if _, e = c.Decode(make([]byte, 1276)); e == nil {
		t.Fatal("oversize accepted")
	}
	if _, e = c.Decode([]byte{0}); e == nil {
		t.Fatal("non-20ms accepted")
	}
	c.Close()
	if _, e = c.Encode(f); e == nil {
		t.Fatal("closed encoder accepted")
	}
}
