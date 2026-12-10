// SPDX-License-Identifier: AGPL-3.0-only
package media

import (
	"github.com/pion/rtp"
	"sync"
)

const conferenceWindow = 8
const conferenceMaxPacket = 1275

type conferencePacket struct{ data []byte }
type conferenceStream struct {
	codec         *ConferenceOpus
	packets       map[uint16]conferencePacket
	started       bool
	next          uint16
	timestamp     uint32
	delay, losses int
	muted, held   bool
	ssrc          uint32
	pinned        bool
	latest        uint32
	outputSeq     uint16
	outputTS      uint32
	sentTick      uint64
}

// ConferenceRoom is a private, manually clocked media engine. No external
// route is authorized here. The controller owns admission, a 20ms clock,
// source track identity and transport shutdown.
type ConferenceRoom struct {
	mu             sync.Mutex
	mixer          *ConferenceMixer
	streams        map[ConferenceSeat]*conferenceStream
	revision, tick uint64
	closed         bool
}
type ConferenceOutput struct {
	room           *ConferenceRoom
	revision, tick uint64
	seat           ConferenceSeat
	packet         *rtp.Packet
}

func NewConferenceRoom() *ConferenceRoom {
	return &ConferenceRoom{mixer: NewConferenceMixer(), streams: make(map[ConferenceSeat]*conferenceStream)}
}
func (r *ConferenceRoom) Join() (ConferenceSeat, error) { return r.join(false) }

// JoinHeld allocates an isolated candidate without resetting existing audio.
func (r *ConferenceRoom) JoinHeld() (ConferenceSeat, error) { return r.join(true) }
func (r *ConferenceRoom) join(held bool) (ConferenceSeat, error) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.closed {
		return ConferenceSeat{}, ErrConferenceParticipant
	}
	if len(r.streams) >= ConferenceMaxParticipants {
		return ConferenceSeat{}, ErrConferenceCapacity
	}
	c, e := NewConferenceOpus()
	if e != nil {
		return ConferenceSeat{}, e
	}
	s, e := r.mixer.Join()
	if e != nil {
		c.Close()
		return ConferenceSeat{}, e
	}
	if held {
		if e := r.mixer.SetState(s, false, true); e != nil {
			c.Close()
			_ = r.mixer.Leave(s)
			return ConferenceSeat{}, e
		}
	}
	r.streams[s] = &conferenceStream{codec: c, held: held, packets: make(map[uint16]conferencePacket)}
	r.revision++
	return s, nil
}
func (r *ConferenceRoom) Leave(s ConferenceSeat) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	p, ok := r.streams[s]
	if !ok {
		return ErrConferenceParticipant
	}
	// Reset the remaining encoders before revocation; an encoder may
	// otherwise emit a previous mix containing the removed microphone.
	if e := r.resetCodecs(); e != nil {
		r.closeLocked()
		return e
	}
	if e := r.mixer.Leave(s); e != nil {
		r.closeLocked()
		return e
	}
	p.codec.Close()
	delete(r.streams, s)
	r.revision++
	return nil
}
func (r *ConferenceRoom) Close() {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.closeLocked()
}
func (r *ConferenceRoom) closeLocked() {
	if r.closed {
		return
	}
	r.closed = true
	r.revision++
	for s, p := range r.streams {
		p.codec.Close()
		_ = r.mixer.Leave(s)
		delete(r.streams, s)
	}
}
func (r *ConferenceRoom) SetState(s ConferenceSeat, muted, held bool) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	p, ok := r.streams[s]
	if !ok {
		return ErrConferenceParticipant
	}
	if p.muted == muted && p.held == held {
		return nil
	}
	// Reset both codec histories so old audio is not replayed by PLC or encoder
	// lookahead when a participant changes contribution/receive permissions.
	// Other listeners' encoder state must also be replaced at the boundary.
	if e := r.resetCodecs(); e != nil {
		r.closeLocked()
		return e
	}
	if e := r.mixer.SetState(s, muted, held); e != nil {
		r.closeLocked()
		return e
	}
	p.muted = muted
	p.held = held
	r.revision++
	return nil
}

func (r *ConferenceRoom) resetCodecs() error {
	fresh := make(map[ConferenceSeat]*ConferenceOpus, len(r.streams))
	for k := range r.streams {
		c, e := NewConferenceOpus()
		if e != nil {
			for _, v := range fresh {
				v.Close()
			}
			return e
		}
		fresh[k] = c
	}
	for k, v := range r.streams {
		v.codec.Close()
		v.codec = fresh[k]
		v.packets = make(map[uint16]conferencePacket)
		v.started = false
		v.losses = 0
	}
	return nil
}

// Push takes ownership of a bounded copy, rejects stale or duplicate RTP,
// and pins the stream SSRC for the entire seat admission. The first
// packet establishes a local epoch; RTP clocks are never shared across peers.
func (r *ConferenceRoom) Push(s ConferenceSeat, pkt *rtp.Packet) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	p, ok := r.streams[s]
	if !ok {
		return ErrConferenceParticipant
	}
	if pkt == nil || len(pkt.Payload) == 0 || len(pkt.Payload) > conferenceMaxPacket {
		return ErrConferenceFrame
	}
	if p.pinned && pkt.SSRC != p.ssrc {
		return ErrConferenceFrame
	}
	if p.muted || p.held {
		if !p.pinned || int32(pkt.Timestamp-p.latest) > 0 {
			p.pinned = true
			p.ssrc = pkt.SSRC
			p.latest = pkt.Timestamp
		}
		return ErrConferenceFrame
	}
	if !p.started {
		if p.pinned && int32(pkt.Timestamp-p.latest) <= 0 {
			return ErrConferenceFrame
		}
		p.pinned = true
		p.latest = pkt.Timestamp
		p.started = true
		p.next = pkt.SequenceNumber
		p.timestamp = pkt.Timestamp
		p.ssrc = pkt.SSRC
		p.delay = 2
		p.losses = 0
	}
	delta := uint16(pkt.SequenceNumber - p.next)
	if pkt.SSRC != p.ssrc || delta >= conferenceWindow || pkt.Timestamp != p.timestamp+uint32(delta)*ConferenceFrameSamples {
		return ErrConferenceFrame
	}
	if _, ok := p.packets[pkt.SequenceNumber]; ok {
		return ErrConferenceFrame
	}
	if int32(pkt.Timestamp-p.latest) > 0 {
		p.latest = pkt.Timestamp
	}
	p.packets[pkt.SequenceNumber] = conferencePacket{append([]byte(nil), pkt.Payload...)}
	return nil
}
func (p *conferenceStream) frame() ConferencePCM {
	if !p.started || p.muted || p.held {
		return ConferencePCM{}
	}
	if p.delay > 0 {
		p.delay--
		return ConferencePCM{}
	}
	packet, ok := p.packets[p.next]
	delete(p.packets, p.next)
	p.next++
	p.timestamp += ConferenceFrameSamples
	if ok {
		f, e := p.codec.Decode(packet.data)
		if e == nil {
			p.losses = 0
			return f
		}
	}
	p.losses++
	if p.losses <= 2 {
		f, e := p.codec.Decode(nil)
		if e == nil {
			return f
		}
	}
	if p.losses >= conferenceWindow {
		p.started = false
		p.packets = make(map[uint16]conferencePacket)
	}
	return ConferencePCM{}
}

// Tick returns expiring, opaque egress handles. The next tick or any
// membership/state mutation invalidates previous output, including packets
// for unchanged listeners that could contain a removed microphone.
func (r *ConferenceRoom) Tick() ([]ConferenceOutput, error) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.closed {
		return nil, ErrConferenceParticipant
	}
	r.tick++
	in := make(map[ConferenceSeat]ConferencePCM, len(r.streams))
	for s, p := range r.streams {
		in[s] = p.frame()
	}
	mixed, e := r.mixer.Mix(r.tick, in)
	if e != nil {
		return nil, e
	}
	result := make([]ConferenceOutput, 0, len(mixed))
	for s, f := range mixed {
		p := r.streams[s]
		p.outputSeq++
		p.outputTS += ConferenceFrameSamples
		data, e := p.codec.Encode(f)
		if e != nil {
			return nil, e
		}
		result = append(result, ConferenceOutput{r, r.revision, r.tick, s, &rtp.Packet{Header: rtp.Header{Version: 2, SequenceNumber: p.outputSeq, Timestamp: p.outputTS}, Payload: data}})
	}
	return result, nil
}

// Send fences stale egress under the same lock as control changes. write
// must be a bounded, non-reentrant transport write, never a caller-supplied
// network request. The same handle may not be sent twice.
func (r *ConferenceRoom) Send(o *ConferenceOutput, write func(ConferenceSeat, *rtp.Packet) error) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	if o == nil || o.room != r || o.revision != r.revision || o.tick != r.tick || o.packet == nil || write == nil || r.closed {
		return ErrConferenceFrame
	}
	p, ok := r.streams[o.seat]
	if !ok || p.held {
		return ErrConferenceParticipant
	}
	// Invalidate this handle before I/O; the transport must not retry a
	// possibly-sent packet. A copied handle is not exposed outside this package
	// but additionally fence via last sent output sequence on the stream.
	if p.sentTick == r.tick {
		return ErrConferenceFrame
	}
	p.sentTick = r.tick
	packet := o.packet
	o.packet = nil
	return write(o.seat, packet)
}
