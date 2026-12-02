# Voice service — isolated staging only

B03 implements a runnable voice sidecar and a direct inbound staging path. This
does not enable production calling or replace the existing chat flow builder.
The visual IVR definitions from B02 are not yet connected to audio playback or
live call routing. Do not set the flags on Portal until release approval.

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
  confirmation. Global notification and persistent softphone are pending.
- Hold pauses forwarding; hold music, recording, TTS, playback and actual
  IVR execution, team queue transfer, voice-call CTA, outbound calling and
  short-lived TURN credential issuance remain pending.
- The call ledger uses SQL row locks and a unique deterministic key. The
  isolated tests mock Frappe; real database concurrency and transaction behavior
  need staging verification. Pre-accept/accept timing and job latency also
  need real Meta testing.
- No arbitrary HTTP callback, outbound call, recording or production deployment
  is enabled by this increment.
