// SPDX-License-Identifier: AGPL-3.0-only
// RFC 4733 event decoding adapted from Whatomate internal/calling/dtmf.go
// at f341507fcbdcd79502e596f06f97d394df29a3ef.
package media

// Decoder is scoped to one media reader. Suppress repeated end packets by
// SSRC, RTP timestamp and event ID, not by the digit itself. Never log digits.
type Decoder struct {
	recent [32]eventKey
	used int
	next int
}

type eventKey struct {
	ssrc uint32
	timestamp uint32
	event byte
}

func (d *Decoder) Decode(ssrc, timestamp uint32, payload []byte) (byte, bool) {
	if len(payload) < 4 || payload[1]&0x80 == 0 || payload[0] > 11 {
		return 0, false
	}
	key := eventKey{ssrc, timestamp, payload[0]}
	for i := 0; i < d.used; i++ {
		if d.recent[i] == key {
			return 0, false
		}
	}
	d.recent[d.next] = key
	d.next = (d.next + 1) % len(d.recent)
	if d.used < len(d.recent) {
		d.used++
	}
	return "0123456789*#"[payload[0]], true
}
