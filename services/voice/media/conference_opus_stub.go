//go:build !onechat_opus || !cgo

// SPDX-License-Identifier: AGPL-3.0-only
package media

import "errors"

// Standard builds remain dependency-free; they must not advertise conference
// codec readiness. A qualified build explicitly includes the pinned codec.
type ConferenceOpus struct{}

func NewConferenceOpus() (*ConferenceOpus, error) {
	return nil, errors.New("conference Opus support not built")
}
func (*ConferenceOpus) Close() {}
func (*ConferenceOpus) Decode([]byte) (ConferencePCM, error) {
	return ConferencePCM{}, ErrConferenceFrame
}
func (*ConferenceOpus) Encode(ConferencePCM) ([]byte, error) { return nil, ErrConferenceFrame }

// ConferenceCodecAvailable reports the compiled codec profile, not production readiness.
func ConferenceCodecAvailable() bool { return false }
