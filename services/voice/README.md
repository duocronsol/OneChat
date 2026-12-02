# OneChat voice media foundation

This module now includes a runnable, authenticated, loopback-only voice service
with bounded per-call Pion sessions, RTP bridging and DTMF capture. Build with
`go build -mod=readonly ./cmd/onechat-voice`. No voice service or Meta call
webhook path is enabled by default. See ../../docs/VOICE_STAGING.md.
Run `go test ./...` with Go 1.26 and network access to the Go module proxy.
The loopback tests negotiate local Pion peers and validate two-way RTP through
the signed service endpoint; they are not live WhatsApp or browser tests.

## Attribution

Adapted from Whatomate (https://github.com/shridarpatil/whatomate),
commit f341507fcbdcd79502e596f06f97d394df29a3ef,
`internal/calling/webrtc.go` and `internal/calling/dtmf.go`.
The original project is AGPL-3.0, as is OneChat. Preserve the upstream license
and source notices. Changes: isolate media from Whatomate models and runtime,
add context cancellation and RTCP drain, remove raw media/DTMF logging, use
RTP timestamp-aware DTMF deduplication, and test the peer exchange.

B03 session/bridge design references Whatomate `internal/calling/session.go` and
`internal/calling/bridge.go` at the same commit. The new service uses isolated
control-plane state, one reader per media track, account-scoped sessions and
explicit TTL cleanup rather than the upstream database-backed Manager.
