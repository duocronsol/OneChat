// SPDX-License-Identifier: AGPL-3.0-only
package media

import (
	"errors"
	"sync"
)

// ConferenceFrameSamples is a 20 ms mono PCM frame at the Opus clock rate.
// This is a codec-independent mix-minus core, not a WebRTC conference endpoint.
const ConferenceFrameSamples = 960
const ConferenceMaxParticipants = 4

var ErrConferenceFrame = errors.New("invalid conference frame")
var ErrConferenceParticipant = errors.New("invalid conference participant")
var ErrConferenceCapacity = errors.New("conference capacity reached")

// ConferenceSeat is an in-process admission handle. It is never a user ID,
// public authorization token, or wire protocol value. A removed seat cannot
// be reused even when its position is filled by a new participant.
type ConferenceSeat struct {
	room  *ConferenceMixer
	epoch uint64
}

type conferenceSeatState struct{ muted, held bool }
type ConferencePCM [ConferenceFrameSamples]int16

// ConferenceMixer owns no codec, network peer, clock, or stored speech. The
// caller supplies one decoded frame per seat on each monotonically increasing
// tick. Missing frames are silence. All state changes and mixes serialize;
// callers must independently fence any already-produced frames before sending.
type ConferenceMixer struct {
	mu        sync.Mutex
	seats     map[ConferenceSeat]conferenceSeatState
	nextEpoch uint64
	lastTick  uint64
}

func NewConferenceMixer() *ConferenceMixer {
	return &ConferenceMixer{seats: make(map[ConferenceSeat]conferenceSeatState)}
}

func (m *ConferenceMixer) Join() (ConferenceSeat, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if len(m.seats) >= ConferenceMaxParticipants || m.nextEpoch == ^uint64(0) {
		return ConferenceSeat{}, ErrConferenceCapacity
	}
	if m.seats == nil {
		m.seats = make(map[ConferenceSeat]conferenceSeatState)
	}
	m.nextEpoch++
	s := ConferenceSeat{room: m, epoch: m.nextEpoch}
	m.seats[s] = conferenceSeatState{}
	return s, nil
}

func (m *ConferenceMixer) Leave(s ConferenceSeat) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if _, ok := m.seats[s]; !ok {
		return ErrConferenceParticipant
	}
	delete(m.seats, s)
	return nil
}

// SetState changes microphone mute and bilateral hold independently. Hold
// excludes a seat from both the contribution and receive paths; no frame from
// a held seat can reach another participant.
func (m *ConferenceMixer) SetState(s ConferenceSeat, muted, held bool) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if _, ok := m.seats[s]; !ok {
		return ErrConferenceParticipant
	}
	m.seats[s] = conferenceSeatState{muted: muted, held: held}
	return nil
}

// Mix returns one independent mix-minus frame for each non-held seat.
// Averaging across eligible other microphones (including missing frames as
// silence) gives headroom without gain changes caused by packet loss. Muted
// microphones are excluded but their seats may still listen. Invalid seats
// reject the entire tick; no partial output or speech is retained.
func (m *ConferenceMixer) Mix(tick uint64, in map[ConferenceSeat]ConferencePCM) (map[ConferenceSeat]ConferencePCM, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if tick == 0 || tick <= m.lastTick || len(in) > ConferenceMaxParticipants {
		return nil, ErrConferenceFrame
	}
	for s := range in {
		if _, ok := m.seats[s]; !ok {
			return nil, ErrConferenceParticipant
		}
	}
	m.lastTick = tick
	var sum [ConferenceFrameSamples]int32
	n := int32(0)
	for s, state := range m.seats {
		if state.muted || state.held {
			continue
		}
		n++
		frame := in[s]
		for i, v := range frame {
			sum[i] += int32(v)
		}
	}
	out := make(map[ConferenceSeat]ConferencePCM, len(m.seats))
	for s, state := range m.seats {
		if state.held {
			continue
		}
		var frame ConferencePCM
		others := n
		own := in[s]
		if !state.muted {
			others--
		}
		if others > 0 {
			for i, v := range sum {
				if !state.muted {
					v -= int32(own[i])
				}
				frame[i] = int16(v / others)
			}
		}
		out[s] = frame
	}
	return out, nil
}
