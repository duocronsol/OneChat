package main

import "testing"

func TestReleasedCapabilities(t *testing.T) {
	for _, v := range []string{"", "1"} {
		if !releasedCapability(v) {
			t.Fatalf("not released: %q", v)
		}
	}
	for _, v := range []string{"0", "true", "false", "garbage"} {
		if releasedCapability(v) {
			t.Fatalf("unexpected release: %q", v)
		}
	}
}
