# OneChat voice media foundation

This library is not a runnable calling server yet. It provides the initial
Pion WebRTC audio-peer and RFC 4733 DTMF primitives for the separate voice service.
No Meta webhook, signaling endpoint, or media worker is enabled by default.
Run `go test ./...` with Go 1.26 and network access to the Go module proxy.
The loopback test negotiates two local Pion peers; it is not a Meta call test.

## Attribution

Adapted from Whatomate (https://github.com/shridarpatil/whatomate),
commit f341507fcbdcd79502e596f06f97d394df29a3ef,
`internal/calling/webrtc.go` and `internal/calling/dtmf.go`.
The original project is AGPL-3.0, as is OneChat. Preserve the upstream license
and source notices. Changes: isolate media from Whatomate models and runtime,
add context cancellation and RTCP drain, remove raw media/DTMF logging, use
RTP timestamp-aware DTMF deduplication, and test the peer exchange.
