//go:build onechat_opus && cgo

// SPDX-License-Identifier: AGPL-3.0-only

package media

/*
#include <opus/opus.h>
#include <stdlib.h>
*/
import "C"
import (
	"errors"
	"unsafe"
)

const maxOpusPacket = 1275

// ConferenceOpus is owned by a single serialized room loop. Each participant
// needs independent decoder and encoder state; never share across seats.
type ConferenceOpus struct {
	decoder *C.OpusDecoder
	encoder *C.OpusEncoder
}

func NewConferenceOpus() (*ConferenceOpus, error) {
	var code C.int
	d := C.opus_decoder_create(48000, 1, &code)
	if code != C.OPUS_OK || d == nil {
		return nil, errors.New("conference decoder unavailable")
	}
	e := C.opus_encoder_create(48000, 1, C.OPUS_APPLICATION_VOIP, &code)
	if code != C.OPUS_OK || e == nil {
		C.opus_decoder_destroy(d)
		return nil, errors.New("conference encoder unavailable")
	}
	return &ConferenceOpus{decoder: d, encoder: e}, nil
}

func (c *ConferenceOpus) Close() {
	if c.decoder != nil {
		C.opus_decoder_destroy(c.decoder)
		c.decoder = nil
	}
	if c.encoder != nil {
		C.opus_encoder_destroy(c.encoder)
		c.encoder = nil
	}
}

// Decode accepts exactly one 20ms frame, including stereo Opus downmix.
// A nil packet explicitly requests 20ms packet-loss concealment.
func (c *ConferenceOpus) Decode(packet []byte) (ConferencePCM, error) {
	var out ConferencePCM
	if c.decoder == nil || len(packet) > maxOpusPacket {
		return out, ErrConferenceFrame
	}
	var ptr *C.uchar
	if len(packet) > 0 {
		ptr = (*C.uchar)(unsafe.Pointer(&packet[0]))
		if C.opus_packet_get_nb_samples(ptr, C.opus_int32(len(packet)), 48000) != ConferenceFrameSamples {
			return out, ErrConferenceFrame
		}
	}
	n := C.opus_decode(c.decoder, ptr, C.opus_int32(len(packet)), (*C.opus_int16)(unsafe.Pointer(&out[0])), ConferenceFrameSamples, 0)
	if n != ConferenceFrameSamples {
		return ConferencePCM{}, ErrConferenceFrame
	}
	return out, nil
}

func (c *ConferenceOpus) Encode(frame ConferencePCM) ([]byte, error) {
	if c.encoder == nil {
		return nil, ErrConferenceFrame
	}
	out := make([]byte, maxOpusPacket)
	n := C.opus_encode(c.encoder, (*C.opus_int16)(unsafe.Pointer(&frame[0])), ConferenceFrameSamples, (*C.uchar)(unsafe.Pointer(&out[0])), maxOpusPacket)
	if n <= 0 {
		return nil, ErrConferenceFrame
	}
	return out[:int(n)], nil
}

// ConferenceCodecAvailable reports the compiled codec profile, not production readiness.
func ConferenceCodecAvailable() bool { return true }
