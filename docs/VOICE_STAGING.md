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
- B05 mounts the softphone at the OneChat application root. In-app navigation
  keeps the session; full page refresh, logout and closing the browser end local
  media. Real browser/navigation and microphone tests are still required.
- Hold pauses forwarding; hold music, recording, attended transfer and outbound
  calling remain pending. B05 adds opt-in native voice_call invitations and
  short-lived browser TURN credentials; actual Meta and TURN UAT is required.
- B04 supports blind team transfer subject to account, membership and contact access.
  Team transfer does not modify the existing chat assignment or bypass its visibility.
  B05 adds optional time-slot offers to available authorized agents. It does not
  reserve an agent before browser permission/ICE negotiation; an offer can expire
  while the agent is preparing to answer.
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


## B05: workspace and opt-in routing

- `onechat_voice_rotation_accounts`: list of exact account document names
  to enable timed agent offers. Default is disabled. Candidates must be
  registered enabled OneChat Users, Available, not already on a call, able to
  see the conversation and account, and members of the IVR destination team.
  Prefer the existing conversation owner, then least recently assigned voice
  agent, rotating every 15 seconds. Ordering is recalculated from the current
  candidate pool, not a durable reservation. Agents may miss a slot while
  granting microphone access; test offer timeout behavior before deployment.
- `onechat_voice_browser_turn`: up to four configured turn:/turns: URLs with
  DNS host names, optional ports and optional transport. Requires an actual
  coturn instance configured for shared-secret REST authentication.
- `onechat_voice_turn_secret`: separate strong shared secret, at least
  32 bytes, never committed or sent to the browser. The API issues
  HMAC-SHA1 credentials with a 125-minute lifetime (maximum sidecar call
  lifetime plus grace) and a pseudonymous username. Configure coturn
  limits and verify relayed media independently.
- `onechat_voice_cta_accounts`: explicit list of calling-enabled accounts
  allowed to send the native voice_call interactive invitation. Requires
  both existing staging flags, account allowlist, enabled Send WhatsApp call
  invitation action, ordinary message permission, exact contact/account,
  an open service window and explicit SEND confirmation. Button lifetime
  deliberately limited to 15 minutes for the agent action (validator 1–60).
  The invitation goes through the standard OneChat message ledger and is
  subject to its consent check. It does not place an outbound call or
  guarantee that the same agent answers. The Meta CTA format is based on
  the Whatomate voice_call contract (f341507f) and
  https://development.chattigo.com/en/api-cloud-channel-bsp-chattigo-isv/calling/.
  Confirm account/API-version support and delivery before enabling it.

New schema: OneChat User.last_voice_assigned_at, OneChat Ticket Link, and
new values in OneChat Conversation Action.action_key. Migrate only on an
isolated site first. New actions are disabled by default. Local ERPNext
customer/project/task lookups use explicit existing conversation links and
normal document permissions. The existing ERPNext auto-link matcher is not
changed; do not rely on it or a project ID alone as customer authentication.
No customer-facing dynamic menu was enabled in B05. Helpdesk replies use the
native agent method and existing requester, require SEND confirmation, and
refuse immediate-send mode; email settings and installed API compatibility
must be verified on staging. Ticket linking does not grant additional
permissions. No actual customer message or email was sent during development.

Call history summary covers only visible records on the returned source
page (50 underlying rows), not total organizational KPIs. Duration is from
provider acceptance to end, wait from call arrival to first agent handoff.
Post-handoff duration includes hold and transfer, not measured talk time.

B05 acceptance: answer with two real browsers, navigate between pages while
retaining the media stream, minimize/restore, test permissions revoked and
heartbeat failures, transfer and re-answer, check timed offers with multiple
available/away/busy users, validate TURN with relay-only connectivity, and
verify a test CTA with a supported WhatsApp client. Validate linked project
and ticket permissions, queued Helpdesk reply and schema migration in real
Frappe. No activation or production deployment is implied by merging.


## B06: IVR revision history, offline rehearsal and hold audio

- Isolated migration adds OneChat IVR Revision (append-only revision snapshots) and
  OneChat Voice Call.ivr_revision. Test publication, stale draft conflicts, normal
  permissions, checksum failures, and restore-to-draft. Restore must not republish.
  The last available old published definition is archived on its next publication;
  previously overwritten versions cannot be recovered by this migration.
- In the IVR editor choose Simulate, then synthetic outcomes. The simulator never
  places calls, reads customer data or invokes media/HTTP callbacks. It captures
  the root draft and clock for the rehearsal; linked published flows are resolved
  with the administrator's permissions on each request and can change during
  a rehearsal. Validate time windows, linked flow limits, retry exhaustion and
  handoff/no-answer paths. Actual timing, audio and connectivity need live tests.
- The call history IVR journey is permission-filtered and exposes allowlisted
  node types and the root published revision only; it never exposes keypad values
  or raw signaling. Old call rows may not have a revision.
- Optional sidecar setting ONECHAT_VOICE_HOLD_ASSET: absolute path to a
  trusted, lawfully usable local Ogg Opus asset, maximum 2 MiB/30 seconds,
  one 20 ms Opus frame per packet. The service validates it at startup;
  an invalid configured asset prevents startup. With no setting, hold
  remains silent. The file is not uploaded through OneChat, no music is
  bundled, and no external audio URL is fetched. While the call is held,
  only the caller hears the loop; agent/caller conversation audio remains
  suppressed. Playback stops on resume, agent detachment and call close.
  Verify actual hold music and voice continuity against a real test account,
  including transfer, reconnect, failed media and repeated hold/resume.
- Do not activate a new account or deploy the site/sidecar simply because
  this increment merged. Outbound permission, recordings, attended transfer,
  durable offer reservation and actual Meta/browser acceptance are pending.


## B07: durable answer reservations and queue lifecycle

- Migrate the additional OneChat Voice Call fields on an isolated Frappe site
  before testing. Use onechat_voice_reservation_accounts as an explicit list
  of exact account document names. Existing calling flags/account allowlist
  remain necessary. Default disabled. Frontend and backend should be updated
  together; old clients without the reservation token cannot answer an
  opted-in call.
- An agent must be registered, enabled, Available, and authorized to see the
  contact/account/team. Clicking Answer acquires an exclusive 45-second lease
  capped by the call's deadline, before browser microphone/ICE work. The
  random token stays in the pending browser attempt; only its digest is
  persisted. No token/other reservation owner is exposed in the list.
  Competing tabs/agents must not acquire another active lease. Cancellation
  and expiry release it; a late token cannot cancel or claim a newer lease.
  Timed offers still rotate before reservation; this is not automatic
  durable offer assignment or a global FIFO scheduler.
- Test with simultaneous browser tabs, separate agents, revoked availability,
  slow or rejected microphone permission, ICE failure, network interruption,
  remote hangup and scheduler expiry. Check real MariaDB row locks and
  deadlock/retry behavior. Confirm another call cannot be answered by an
  agent who already has a live reservation or connected/held call.
- Direct ringing answer deadline is 90 seconds after preparation (subject to
  existing hard cleanup); IVR queues follow their configured time within the
  remaining runner budget; blind-transfer queue deadline is 120 seconds.
  Lease expiry does not extend these deadlines. Verify the IVR no-answer edge
  runs without a scheduler prematurely terminating the call, and that a slow
  media negotiation cannot take a queue that has passed its deadline.
  Provider latency after the final deadline check can still add delay.
- Blind transfer requires another authorized team member and excludes the
  transferring agent from answering that same queue. It does not consult
  or return to the original agent automatically. Test no-answer termination,
  repeated transfer, and re-answer with different authorized users.
- Queue metrics and filters summarize only the loaded authorized calls
  (maximum 100 source rows), and history metrics only the visible page.
  Handoff/transfer counts are not reconstructed for historical calls.
  Real browser/Meta integration and release gates remain; no live activation
  is implied by the merge.

## B12 current configuration (supersedes previous staging flags)

Configure normal operation through OneChat Settings > Accounts > Calling.
The old onechat_voice_enabled, onechat_voice_staging_enabled,
onechat_voice_accounts, onechat_voice_unified_flows, onechat_voice_ivr_flows
and account-level voice feature allowlists are migration input/history only,
not runtime activation controls. Calling remains disabled by default.
The optional infrastructure emergency stop onechat_voice_emergency_stop
overrides every account. Account fields are written through the guarded
settings endpoint, not raw account editing. The migration imports valid
native selections and preferences; previously experimental activation is
not carried over without explicit readiness verification.

Install/migrate automatically checks schema and authenticates a synthetic
local media control request when deployment configuration is present. No
provider call, message, privileged command or credential output. For
deployment automation run the non-whitelisted check via trusted bench CLI:
bench --site <site> execute onechat.calling.deployment.check
Require media_authenticated=true before announcing voice infrastructure
ready. Provision the service and its matched shared authentication through
the authorized deployment/secret-management mechanism. Frappe migrations
must not install root packages, open firewalls, restart arbitrary services
or access root-only credentials. A complete privileged host installer and
live provider/browser integration verification remain outstanding.

The account's native flow and availability checks, field subscription
status, and latest call receipt/preparation are available in Calling.
Use Run readiness checks, then the explicit local Test microphone button.
A valid provider-side calls webhook and actual inbound call from an existing
account contact are still required to certify audio/DTMF/agent notifications.



## B14: independent OneChat media service adoption (current deployment)

Whatomate is a source reference only. The standalone Go module in
`services/voice` builds OneChat's own sidecar. It does not need a running
Whatomate application or its database. Retain upstream attribution.

For an already provisioned, local systemd service with a private, root-owned
EnvironmentFile containing a literal site name, shared secret and loopback
listener, the trusted host administrator may run the reviewed
`tools/reconcile_voice_service.py` (Python stdlib, isolated mode) with
`--bench <absolute-bench-path> --site <site> --site-owner <bench-user>
--service-env <absolute-private-environment-file>`. Omit `--apply` for a
read-only check; add it to initialize missing site configuration. Execute
only an integrity-verified copy or pass the reviewed source on stdin, not
an untrusted bench-writable script as root. Serialize with other site
configuration writes. The helper drops privileges before touching the
site file and writes a private backup only when needed. Existing nonempty
conflicting settings are refused, not overwritten. It cannot bootstrap
a missing service, generate a new service key, install OS packages, configure
network media/TURN, or enable Meta calling.

After applying, clear site cache and run
`bench --site <site> execute onechat.calling.deployment.check`.
Expect media_configuration=configured and media_authenticated=true.
This checks synthetic signed local control, not provider audio. Refresh
web/workers according to the deployment manager if necessary. Account
activation remains a separate explicit Settings > Accounts > Calling
operation. Do not change provider subscriptions during reconciliation.


## B15: native trigger routing and onboarding

Account Calling no longer selects a base flow. It reports the automatically
resolved active published call trigger and blocks activation if no eligible
publication or an ambiguous highest-priority match exists. Existing trigger
account scope is honored; account-specific beats global. Mark reusable
voice flows Only from another flow to exclude them from automatic inbound
selection. Existing voice_flow field is historical, not cleared by this
release. Check existing enabled accounts for conflicting triggers before
deployment. No automatic provider activation.

Calling settings provides Meta app/WhatsApp Manager dashboard links and
navigation back to existing credential setup. The native onboarding
checklist includes optional calling activation and prepared/accepted call
receipt milestones, detected from real site records and not manually
markable. A receipt is not proof of audible greeting, DTMF or two-way audio.
The original onboarding mechanism retains checklist progress; per-screen
resume across browser reloads is not newly implemented. Actual authenticated
browser tour UAT is still needed. The Meta links use dashboard destinations
and navigation instructions, as specific Meta UI screens may vary.


## B17: Linux network policy and WebRTC preflight

The voice systemd service requires AF_NETLINK in addition to AF_INET,
AF_INET6 and AF_UNIX for route/interface enumeration. Deploy the reviewed
drop-in at services/voice/deploy/10-network-families.conf under the exact
OneChat service unit's .service.d directory. Do not overwrite unrelated
drop-ins; inspect the effective unit, preserve the empty capability
bounding set and other restrictions, reload systemd and restart only
during a safe no-active-call maintenance window. Rollback is removal
of this specific drop-in and a daemon reload/restart. This is an
administrator deployment operation, not a Frappe web request.

The account readiness and install/migrate CLI now distinguish
media_authenticated from media_negotiated. The latter uses a fixed
synthetic offer with no remote ICE candidate or real remote certificate,
validates that a local candidate is returned, and closes the synthetic
session even on failure. No Meta provider call, customer contact or
message is involved. It can fail temporarily at service capacity or if
ICE gathering fails. It is not a two-peer live connection or proof of
remote audio, DTMF, firewall/NAT reachability, TURN or browser quality.


## B18: local neural speech pilot

The existing voice service uses an exact UTF-8 text SHA-256 .ogg asset
cache before its eSpeak fallback. For a trusted deployment operator,
tools/render_neural_prompts.py renders a JSON list of static text prompts
from stdin in a private staging directory, using isolated kokoro-onnx
0.6.1 and the pinned Kokoro v1.0 INT8 model and voices bundle from
https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1.
Both model digests are checked in the renderer. Kokoro model: Apache-2.0
(https://huggingface.co/hexgrad/Kokoro-82M). Retain upstream package and
model notices, and review dependencies/licenses for production packaging.
The renderer supports English US/GB profiles and bounded speed, limits CPU
affinity, clips finite mono audio to PCM WAV, encodes using existing FFmpeg
to 48kHz 20ms Opus and writes create-only cache files. Use an isolated
environment; do not install model dependencies into the Frappe bench venv.
Validate each staged asset with TestStagedNeuralPromptAssets and FFmpeg
decode before installing into the site's trusted prompt directory, never
overwrite an unrelated asset, never commit actual customer prompts or
audio. Existing service cache is read on each prompt; no restart required.
Rollback removes only newly installed pilot assets with matching digests.
This is NOT the completed native publish-time workflow, configurable voice
profile, audio preview or fresh-server neural provisioning mechanism.

## B20 dedicated queues

The host manager runs tools/configure_voice_queues.py as the bench owner, first --action register (dry-run, then --apply) against the correct bench. It adds only the two named worker definitions with private backups and refuses conflicts. Start dedicated workers using the versioned worker.service.template or the supported Bench service manager; the worker queue must be exactly one of onechat_voice_prepare and onechat_voice_ivr, with one and two consumers respectively initially. Verify queue registrations and running workers before --site <site> --action enable --apply. Restart affected Frappe processes during a safe maintenance window so cached queue definitions reload. No privileged operation from a Frappe request. To revert, disable the site flag, reload processes, drain its dedicated jobs and only remove OneChat-owned workers/definitions when no site needs them. Existing shared workers stay unchanged. Host registration, systemd manager integration, and clean-host lifecycle still require broader provisioning work. A worker registration is not a live audio test.

## B25 media binding

For a directly addressed server set ONECHAT_VOICE_BIND_IP to the actual local public media IP (same as ONECHAT_VOICE_PUBLIC_IP). The engine then restricts candidate gathering to that assigned address and family without redundant rewriting. On NAT systems use the verified local bind IP with the intended external address and correct mapping; do not assign the public IP unless it exists locally. Relay deployments need separate validation. Preserve firewall scope and avoid opening unrelated ports. Test local offer/answer and connected ICE-lite before deployment; remote provider connectivity and browser audio still require live testing.
