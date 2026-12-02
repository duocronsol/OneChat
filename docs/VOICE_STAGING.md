# Voice service — isolated staging only

B03 implements a runnable voice sidecar and a direct inbound staging path. This
does not enable production calling or replace the existing chat flow builder.
B04 connects published IVR definitions to an explicitly selected account's
staging call path, bounded prompt playback and team queues. Do not set the flags on Portal until release approval.

## Build and test

From services/voice, using Go 1.26:

    go test -mod=readonly ./...
    go build -mod=readonly -o onechat-voice ./cmd/onechat-voice

The authenticated bridge integration test uses two local Pion peers and verifies
RTP packets in both directions. It is not a browser or Meta certification test.

## Staging architecture

One service instance per Frappe site; one strong unique shared secret per
instance. The control listener is loopback-only (default 127.0.0.1:8765).
Use an authenticated TLS reverse proxy if the media host differs from Frappe.
Do not expose the control endpoint directly to the Internet. Media UDP/ICE
connectivity is separate from this control listener. Configure firewall and NAT
on a dedicated staging host before using Meta. Do not install Go or alter
workers, firewall, systemd or site configuration on the production bench during
development.

Service environment:
- ONECHAT_VOICE_SITE: exact Frappe site name.
- ONECHAT_VOICE_SECRET: strong random secret, at least 32 bytes; store securely.
- ONECHAT_VOICE_LISTEN: loopback IP and port.
- ONECHAT_VOICE_PUBLIC_IP: reachable public media IP where necessary.
- ONECHAT_VOICE_ICE_JSON: private ICE server configuration; never put permanent
  TURN credentials in client-facing configuration.
- ONECHAT_VOICE_UDP_MIN/MAX: explicit UDP port range.
- ONECHAT_VOICE_RELAY_ONLY: 1 only when using a tested TURN relay.

Frappe site configuration (example keys, not actual secrets):
- onechat_voice_enabled: 1
- onechat_voice_staging_enabled: 1
- onechat_voice_accounts: list of exact OneChat Account document names
- onechat_voice_url: loopback HTTP or authenticated HTTPS proxy URL
- onechat_voice_secret: same secret as the service, never commit it
- onechat_voice_browser_stun: explicitly configured public STUN URLs

Both flags AND the account allowlist are required for inbound call intake.
Leave both flags off on existing sites. Verify Meta account calling eligibility
and subscribe to calling events only on the isolated test account. The existing
message webhook branch remains unchanged for non-call events.

## Direct inbound staging acceptance

1. Migrate the new DocTypes on an isolated Frappe site; build the frontend.
2. Start the isolated voice service, verify health and signed control request.
3. Use a verified Meta calling-enabled test number and an exact existing
   OneChat WhatsApp Contact scoped to that account.
4. Inbound connect event is validated against the exact account's WABA, phone
   ID and app secret. SDP is ephemeral in the site cache. Call ledger and
   call history contain no SDP or DTMF values.
5. An authorized agent opens Inbox > WhatsApp calls and answers a prepared call.
6. Verify real browser microphone and remote audio both ways, duplicate answer
   rejection, mute, hold/resume, hangup, remote hangup, timeout and abandoned
   browser cleanup. Confirm ordinary chat still works.
7. Verify account visibility, disabled actions and Helpdesk schema/permissions.
8. Roll back by disabling the flags, stopping staging service, and removing
   only the staging subscription. Do not change the shared production webhook.

## Explicit limitations

- No live Meta call has been verified yet. Direct calls currently require an
  unambiguous existing full-number/account contact match; unknown callers and
  BSUID-only identities are recorded but are not routed to ordinary agents.
- The browser is a page-local softphone; navigation ends a call after
  confirmation. Global incoming call notices are implemented; the persistent softphone remains pending.
- Hold pauses forwarding; hold music, recording, attended transfer, voice-call CTA,
  outbound calling and short-lived TURN credential issuance remain pending.
- B04 supports blind team transfer subject to account, membership and contact access.
  Team transfer does not modify the existing chat assignment or bypass its visibility.
  Agent rotation/automatic ringing remains pending.
- The call ledger uses SQL row locks and a unique deterministic key. The
  isolated tests mock Frappe; real database concurrency and transaction behavior
  need staging verification. Pre-accept/accept timing and job latency also
  need real Meta testing.
- No arbitrary HTTP callback, outbound call, recording or production deployment
  is enabled by this increment.


## B04: opt-in IVR configuration

After staging schema migration, publish a voice graph using Automation > IVR flows.
Add `onechat_voice_ivr_flows` to the staging site configuration as a mapping
from exact OneChat Account document name to exact published OneChat IVR Flow
document name. Accounts not in this mapping retain the direct staging call path.
Both existing activation flags and the exact account allowlist remain required.
Each call freezes the root and linked published definitions before accepting.
An invalid mapping or unauthorized destination fails closed.

Service environment for prompts:
- ONECHAT_VOICE_PROMPT_DIR: trusted read-only directory of pre-rendered Opus
  prompts, named by the SHA-256 hex digest of the exact UTF-8 prompt text
  followed by .ogg. One logical Ogg stream, one 20 ms Opus frame per packet,
  maximum 30 seconds and 2 MiB. No caller-supplied file path.
- ONECHAT_VOICE_TTS: optional absolute path to espeak-ng executable.
- ONECHAT_VOICE_FFMPEG: optional absolute path to ffmpeg executable with libopus.
  Both are required for local on-demand synthesis when a matching asset is
  absent. Fixed English voice in this increment. The service does not install
  either tool or send text to an external provider. Synthesis is bounded by
  output size and a 12-second process timeout; overlong or invalid prompts fail.

For staging only, prepare short prompts and verify playback over the actual
Meta media path. The automated Go test verifies an Opus test packet crosses a
real local Pion peer connection, not audible synthesized speech. eSpeak and
FFmpeg were not found on the isolated Pilot execution PATH; their installation
and real voice-quality testing remain prerequisites if using synthesis.
The worker has a 150-second IVR budget and uses the existing long queue, so
dedicated worker capacity and Meta pre-accept/accept latency must be evaluated
before production. Numeric gather is consumed/discarded, not used to authorize
ERPNext access. Raw keypad digits are not persisted. HTTP callbacks remain
blocked. Unknown callers and BSUID-only identities are still not routed.
