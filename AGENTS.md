# Duocron OneChat development instructions

Scope approved 2026-12-02: WhatsApp voice calling and IVR (including related queues, media, transfer, recording and history), plus configurable conversation actions. Preserve the existing chat flow builder, messaging, Instagram, campaigns, ERP integrations and Frappe UI design. Do not add unrelated Whatomate features or redesign the chatbot.

- Base: OneBook-ERP/OneChat version-1; development branch feature/ivr-conversation-actions. Keep app name onechat and existing configuration/data. No destructive migrations.
- Whatomate source reference: shridarpatil/whatomate main, commit f341507fcbdcd79502e596f06f97d394df29a3ef. Preserve AGPL-3.0, copyright notices and corresponding source; record imported files and adaptations.
- Reuse native Frappe UI, translation utilities, routing, user/team permissions, existing conversation visibility and realtime conventions. Support mobile, dark mode and keyboard access.
- OneChat owns Meta webhook, account identity, users, teams, contacts and conversation history. Voice media stays outside Frappe web workers; no duplicate messaging inbox or separate user login. Use a narrow authenticated service contract.
- Call signaling is feature-gated and fail-safe; verify per-account Meta signature and identity, deduplicate events, restrict event audiences and never log bearer tokens, raw SDP or sensitive keypad entries.
- Custom actions: administrator-configured, code-allowlisted handlers, per-action roles and document-level permissions; no arbitrary JavaScript/Python/HTTP endpoints. Validate input, use POST for mutations, audit successful actions, avoid elevated access.
- Maintain docs/DEVELOPMENT_PROGRESS.md with actual commit/test evidence; distinguish implemented, tested, deployed and live Meta verified. Keep changes incremental and regression-test existing messaging. Do not deploy to Portal or alter its live webhook without explicit deployment authorization and a rollback plan.

- Scope addition (2026-12-02): native same-site Helpdesk integration through the existing integrations registry. Show authorized customer HD Tickets alongside conversation; no separate ticket database, no fuzzy customer-name match, no elevated reads. Later ticket actions reuse the approved custom action framework.

- Merge policy (2026-12-02): user authorizes merging incremental PRs into this fork without waiting for their manual testing. Run automated checks and record any remaining integration/UAT gaps. Do not merge known failing or unsafe changes. Manual user UAT is deferred until development is complete; merge permission does not imply live deployment or permission to modify Meta configuration.

## Unified flow architecture — user decision 2026-12-02

This supersedes the earlier instruction to keep a separate IVR designer. The
existing Automation > Flows canvas, native palette/inspector, OneChat Flow
records and version history are the canonical authoring surface for chat,
voice and future mixed-channel journeys. Do not build another designer.
Preserve existing messaging flows and their runtime semantics. Legacy
OneChat IVR Flow definitions and immutable revisions remain available for
non-destructive import and rollback; never delete or silently rebind them.

Voice is a distinct bounded execution context, not a long-running chat
worker. The native compiler/adapter is an incremental bridge to the existing
media engine. Cross-channel transitions must be explicit, resumable, scoped to
the exact authorized account/contact, idempotent, time-bounded and consent/
messaging-window aware. Unsupported mixed graphs must fail publication and
execution rather than skip steps. Do not weaken normal ERPNext/Helpdesk
document permissions or allow arbitrary callbacks from voice. A call
invitation is not an outbound call or a guarantee of permission.
Follow docs/UNIFIED_FLOW_DESIGN.md for the revised development sequence.

- Deployment instruction (2026-12-02): the user explicitly requests keeping
  Portal updated during development. After verified merges, update OneChat on
  portal.duocron.com in the Pilot regular bench, with a backup/rollback plan,
  additive schema sync, frontend build and service/HTTP checks. Do not change
  Meta credentials, subscriptions, calling flags or account mappings merely
  to demonstrate development. Do not deploy to other sites by default.

- User decision (2026-12-02): native IVR must offer individual OneChat agent
  routing as well as team routing. A direct queue is exclusive to the
  named agent, not a broadcast; use explicit no-answer/unavailable edges.
  Preserve normal account/contact permissions and existing chat assignment.
  Surface actionable incoming-call notifications and account/flow readiness;
  an active flow is not proof of live provider readiness.

- User decision (2026-12-02): all ordinary calling configuration and
  readiness tests belong in Settings > Accounts > Calling. OneChat Account
  owns activation, native flow selection, and optional voice preferences.
  Never dispatch the legacy IVR runtime or use old site-config account routing
  or feature allowlists after migration. Retain legacy records for import and
  history only. Schema/preference conversion and a non-destructive media
  preflight run during normal install/migrate; deployment must provision
  privileged media infrastructure, not a browser request or Frappe hook.
  Do not expose credentials or imply that offline checks prove live calling.


## OneChat-only deployment policy — user decision 2026-12-03

- OneChat is the sole supported Duocron WhatsApp/messaging/IVR platform.
  Whatomate was an evaluation installation and is not a runtime dependency.
  Keep legally required attribution and adapted source in OneChat; do not
  require a Whatomate server, database, container, API, login or installation.
  Do not remove common Go, media, or shared host dependencies merely because
  they might also have been used during the evaluation.
- Manage the independent Go voice engine as a versioned component of OneChat.
  Make install/update/build/migrate reconcile dependencies and site-specific
  configuration wherever permissions permit. Production host provisioning
  must have explicit administrator authorization; never make Frappe workers
  root or give web requests arbitrary host operations. Support idempotence,
  private credentials, multiple sites, rollback and safe uninstall. Do not
  rotate working keys, activate provider calling, or silently change Meta
  credentials/subscriptions during migration or dependency setup.
- Existing local service adoption uses tools/reconcile_voice_service.py
  under trusted host deployment control. It validates the service site,
  private environment file and loopback endpoint, drops root privileges
  before site writes, preserves unrelated settings and refuses conflicts.
  Verify the signed control probe after reconciliation. The helper is not
  a full fresh-host installer and must not be invoked from a web request.


## Trigger-first calling and native onboarding — user decision 2026-12-03

- Supersedes B12 manual base-flow selection. Account Calling settings owns
  transport activation/readiness and optional features, not the automation
  destination. Native active published WhatsApp Call triggers own inbound
  routing. An account-specific match wins over a global match; equal-priority
  ambiguity must be surfaced, never run multiple live IVRs concurrently.
  A reusable voice flow may be marked linked-only and still invoked through
  a published voice jump. Retain old voice_flow data for rollback/history,
  never route from it.
- Native OneChat Flow Builder is the sole automation canvas; extend it for
  voice and chat. Goal is permission-safe flow-to-flow invocation across
  supported channels, including reusable subflows, shared context and
  resumable continuations. Do not imply arbitrary chat actions can run inside
  a live call until their channel and runtime contracts are implemented.
- Use the existing native onboarding checklist and spotlight tours, not a
  separate wizard. Add optional calling setup and actual inbound receipt
  milestones; derive progress from verified data and do not permit manual
  completion of technical evidence. Keep native account setup credentials,
  provide Meta dashboard links and clear instructions in Calling; do not
  ask for duplicate credentials or expose saved secrets. Preserve ordinary
  messaging webhooks while adding calls field; no automatic Meta changes.
- Fresh-server provisioning without ad-hoc shell steps is a release goal,
  not established by existing Pilot service adoption. Require an isolated
  fresh-host lifecycle test before claiming install/update/uninstall is
  automatic. No root privilege for Frappe web workers.


## Unmatched callers and diagnostics — B16

- A valid signed inbound offer for an enabled account may enter a public,
  literal-prompt IVR even if the provider user ID is opaque or there is no
  exact account contact. Never infer a phone number from an opaque ID or
  use last-digit matching; keep provider identity and explicit full phone
  fields distinct. An unmatched call cannot enter an agent queue, send
  chat follow-ups, access customer records or gain conversation visibility.
  Follow configured no-answer paths. Future anonymous agent routing and
  first-time contact creation require their own authorization and identity
  model, not a bypass of contact permissions.
- Keep call diagnostics limited to fixed stage codes; never persist raw
  SDP, caller inputs, provider error bodies or credentials as diagnostics.
  Check publication before media negotiation. Accepted-call evidence
  does not prove audible audio or DTMF.


## Media deployment verification — B17

- Linux voice service hardening must allow AF_NETLINK for unprivileged
  route/interface discovery by Pion WebRTC. Keep the capability bounding
  set empty, NoNewPrivileges and filesystem isolation; do not disable the
  sandbox. Version the narrowly scoped systemd drop-in under
  services/voice/deploy/10-network-families.conf and incorporate it into
  future host provisioning.
- A signed close/control request is not evidence of media readiness.
  Activation and deployment checks must also negotiate a synthetic,
  candidate-free offer, obtain a local answer and candidate, and close the
  synthetic session. Do not contact Meta, use a real caller or persist SDP
  during this test. Distinguish local negotiation from live audio/DTMF.


## Neural IVR voice quality — user feedback 2026-12-03

- User reports live inbound IVR answer, audible prompts, keypad routing,
  agent popup and answer successful. Two-way audio remains unverified:
  caller WhatsApp and agent browser were on the same handset. Do not
  certify it until separate-device testing.
- Robotic eSpeak speech failed the user's quality expectations. Natural
  neural speech is the target production experience, not merely a working
  speech engine. Prefer a locally managed, commercially compatible model
  for static prompts with no per-call cloud dependency. Optional premium
  cloud providers require explicit account configuration, consent/privacy
  consideration and cost visibility. Never silently send prompts externally.
- Generate static IVR prompts at publish time, not on the inbound call
  critical path. Future native UI must support voice choice, language,
  delivery/speed, pronunciation and preview, per-account defaults and
  per-node overrides, cache invalidation and generation status. Never
  silently fall back to robotic speech for a configured neural voice.
- B18 interim pilot uses local Kokoro-rendered exact-text cached assets;
  no automatic generation for newly edited prompts is implemented yet.
  Keep site scope, license notices, verified model digests, bounded
  resource use, rollback and no secret/customer prompt disclosure.


## Mandatory managed dependencies and multilingual calling — user direction

- OneChat is the sole deployable product. Every required library, binary,
  model, language pack, media worker, service, authentication key and
  supported system dependency must be owned by its versioned deployment
  lifecycle, including install, update, migrate, health, rollback and
  uninstall. Use isolated AI environments and verified model artifacts;
  shared host assets must not be removed while other sites use them.
  Privileged operations require an authorized deployment manager, never
  root web workers. Meta authorization and optional third-party API keys
  remain native onboarding steps. No manual per-component shell setup
  should be required on a supported fresh host after initial authorization.
  Test clean-host installation before claiming this release gate is met.
- Add multilingual neural prompts in the native Flow Builder and account
  Calling settings. Prioritize English, Mexican Spanish and Hindi; validate
  actual accent, pronunciation and installed voice availability. Support
  remaining model languages through a capability-aware catalog.
- Customer language is selected via DTMF or explicit choice, stored in
  call context and carried through linked flows, queues and transfers.
  Contact preference may be remembered only under an appropriate policy;
  never infer nationality from a number. Agent profile includes preferred
  listening/speaking language and supported languages. Prefer an available
  same-language agent when configured, otherwise offer interpretation.
- Live two-way speech interpretation is a planned product feature: each
  participant speaks naturally in their chosen language, hears translated
  speech in their own language, and agent can see original and translated
  captions when enabled. Preserve separate directional media streams,
  suppress feedback/retranslation, handle interruptions, transfer context
  and expose status, latency, failure and explicit fallback controls.
  Do not claim instantaneous, perfect or voice-cloned translation.
- Kokoro is speech synthesis, not speech recognition or translation.
  Evaluate a commercially compatible local STT + translation + TTS
  pipeline and optional streaming speech-to-speech provider adapters.
  No silent external audio transmission, cloud spend, recording or
  transcript retention. Provide disclosure/consent policy, tenant
  isolation, usage caps and explicit opt-in for external providers.
  Translation failures must not disconnect a working call or silently
  substitute an unintelligible language. Offer an appropriate fallback.
- Verify separate-device direct audio before inserting translation into
  the bridge; benchmark latency, accuracy, names, order numbers, dates,
  amounts, technical terms and concurrent load, plus two-way real calls
  for English/Spanish/Hindi. No privileged service setup by ordinary users.

## IVR regression gate — B19

- Do not treat provider acceptance or a valid synthetic SDP answer as proof of audible IVR. Record fixed redacted failure stages for frozen graph load, remote media connection, play request, playback and cleanup. Preserve the primary failure when cleanup fails. Test actual generated Opus assets over connected local WebRTC peers, not only the parser. Live calls on separate devices remain a release gate. Do not remove neural audio solely because a generic runtime failure coincides with its installation.

## Dedicated real-time call workers — B20

- Incoming preparation and IVR are latency-sensitive, not ordinary ERP jobs. Use versioned dedicated queues onechat_voice_prepare and onechat_voice_ivr, registered via the non-root configuration helper and consumed by dedicated deployment-managed workers. Keep call offers ephemeral and enqueue only after commit. Dedicated workers use FIFO; compatibility shared queue fallback is prioritized and must be visibly warned. Enable site flag only after real workers are verified. Do not let non-voice ERP backlog block calls. Preserve unrelated common/site configuration and shared assets. Roll back site flag before removing workers; drain queued jobs before removal. A caller terminating before preparation is not evidence of a failed media engine.

## Published prompt readiness — B21

- Verify published static speech assets through the signed, site-scoped voice service using the actual playback parser, not by file existence alone. Bound requests and return aggregate cached/missing/invalid counts only; no SDP, prompts, customer data or cache filenames in diagnostics. Readiness checks must not allocate live sessions or invoke TTS. Missing assets warn while legacy compatibility remains; invalid assets block activation. Do not call a valid Opus asset proof of remote audio.

## Dependency integrity — B22

- Maintain versioned dependency manifest and pinned isolated neural requirements; verify both model SHA-256 values and all pinned runtime versions before promoting a candidate. Current validated profile is Ubuntu 24.04 Linux amd64/Python 3.12; do not imply broader platform support without testing. Exact version pins alone are not a hash-locked Python supply chain. Add verified wheel hashes, durable versioned staging, authorized service installation/rollback and fresh-host UAT before declaring automatic dependency provisioning complete.

## Transactional IVR handoff — B23

- Persist the bounded validated published graph on the internal restricted call record in the same transaction as accepted status and after-commit IVR scheduling. Never persist SDP, digits or provider data in this snapshot. Claim under the call row lock, consume once, and clear on terminal/expiry paths. Duplicate or late jobs must not run or terminate an already claimed call. A crashed worker expires rather than replaying uncertain effects. Never rebuild from a newer publication. Do not expose the snapshot in call history/agent API. Deployment must drain existing live calls before changing the handoff contract.

## Hash-locked neural staging — B24

- Use the versioned platform-specific wheel lock, require SHA-256 checks and binary wheels, no implicit dependencies or source builds. Stage in a new private persistent owner-managed candidate directory, verify both model hashes, package pins, pip check, imports and an actual synthetic speech render before promotion. Do not mutate the active runtime or rely on a temporary directory as the production install. Full host-managed download, lifecycle and native publication integration remain required.

## Public media address and truthful outcomes — B25

- On directly addressed hosts configure an explicit assigned media bind IP, not indiscriminate public rewriting of Docker/virtual interfaces. Validate that address exists and restrict candidate gathering to the matching IP family. For NAT/relay deployments retain explicit administrator configuration and validate actual topology; do not assume direct binding universally. Test connected ICE-lite peer, candidate scope and production local negotiation. Preserve only allowlisted ICE/peer state and first-prompt completion evidence. Provider acceptance or a terminal webhook alone is not proof of audible IVR. Do not claim live remote repair without actual call evidence.

## Browser ICE negotiation and audio pacing — B26

- Do not require every external STUN candidate to finish gathering before submitting an agent offer. With direct media, use a gathered candidate after a short grace and a bounded total deadline; allow additional time for configured relays. Missing candidates and cancellation must fail explicitly. Retain non-trickle SDP and reservation semantics. A candidate is not proof of remote connectivity; relay deployment and real agent UAT remain required.
- Test audio using actual staged prompt payloads, RTP sequence/timestamp continuity and arrival-gap statistics, without recording speech or exposing addresses. Host CPU/I/O pressure can break otherwise valid media. Never claim a packet timing fix based on a successful file parse or only a mean gap. Keep media tuning narrow and versioned; do not change unrelated ERP workers.

## Unified internal and external telephony — user direction

- OneChat is the central Frappe communication platform for internal and external messaging/calls. Every enabled agent receives a site-unique managed extension; design atomic allocation, directory and presence. Internal calls must not depend on a WhatsApp account or provider. Share native softphone, call controls, history, Flow Builder and media infrastructure across transports while preserving existing external calling permissions and lifecycle.
- Plan full PBX-style capabilities: direct calls, hold, mute, call waiting, forwarding, queues, pickup/park, blind and attended transfer, consultation, handover, voicemail, conferences and multi-agent handling. Use a permission-scoped participant/leg model; current two-peer bridge does not support conferences. Measure media capacity, quality and real-device behavior before enabling new modes.
- Optional Raven adapter may launch person or channel calls only within Raven membership permissions; do not modify Raven core or make it mandatory. Website call widget enters an approved published native flow via authenticated, expiring guest sessions, explicit microphone permission and origin/rate/abuse controls; no unrestricted extension dialing or internal data access. No covert audio monitoring, silent recording or default retention. Any extra runtime must be managed by OneChat's deployment lifecycle.
- Follow docs/UNIFIED_TELEPHONY_ROADMAP.md (TEL-01–TEL-27). Stabilizing actual WhatsApp two-way audio, IVR clarity and managed relay readiness remains critical. Internal telephony is planned, not yet implemented. No requirement for paid PSTN or SIP services; future adapters may be evaluated separately.

## Unified Inbox — user direction

- All channels, calls and chat belong to native conversation views (Conversations, Unread, Assigned to me, Mentions etc.), not a parallel call inbox. Calls exist from signed receipt, including IVR-only and unknown callers; use verified channel-scoped identities, never synthetic message rows or fake message-window/receipt events. Keep call ledger authoritative and separate live media ownership from conversation assignment and resolution. Native call cards show safe actual journey and state, while global floating dialer, incoming popup and active controls remain. Compose channel/activity filters with standard filters and respect account/team/participant permissions; historical backfill must not alter unread without explicit policy. See docs/UNIFIED_INBOX_ROADMAP.md. No hidden data in timeline or guest contexts. Retain existing history route until replacement verified.

## Live IVR journey — B28

Persist bounded allowlisted IVR node-type trace at node entry under call row lock; update the projection only, not ownership or status. Diagnostic failures roll back without aborting speech. No keypad input, prompt or provider payload; historical steps are untimed unless timestamps actually recorded. Existing 15s selected-thread refresh is not realtime invalidation. Keep final trace fallback and verify under live load.

## Call conversation episodes — B29

Attach verified matched calls to native OneChat Conversation episodes from signed ringing/offer receipt via a deduplicated post-commit job. Keep media preparation independent; isolate optional Inbox queue failures. Lock call and contact, recheck channel/account/disabled status, preserve owner/team and message-specific counters/windows/SLA. New inbound work may reopen an older resolved conversation; delayed jobs must not undo later agent resolution. Unknown callers remain ledger-only pending scoped identity model. No automatic historical backfill. Test the schema and attachment transaction with rollback before release.

## Notification reliability — B30 and following

- Treat realtime delivery, missed-event reconciliation, persistent call ringing and browser/device push as release-critical for all communication transports. No manual refresh required. Verify authenticated Socket.IO namespace, subscription, actual event delivery and deployment readiness, not merely HTTP health. Browser autoplay, OS notification permission and closed-tab limits must be explicit. True background/closed-tab alerts require managed Web Push/service worker delivery or a compatible native client, not just local Notification API. Preserve authorization, DND/quiet settings and scoped recipient lists. Never expose customer message content on lock screens by default.
- DocType-event plain WhatsApp notifications render at the configured event and enqueue after commit. Never send a provider-accepted notification again when saving its history: set flags.skip_send. Normalize HTML text and recipient numbers, respect rule conditions, avoid duplicate rule/event/revision invocation, and do not automatically retry uncertain external sends. Do not claim durable exactly-once delivery; outbox and failure/retry policy remain separate work. Keep template event/scheduler semantics until separately tested. No live provider test messages without deliberate authorization.

## Notification mode isolation — B32

Scheduled frequency selectors must require notification_type=Scheduler Event; document-date selectors must require DocType Event. Hidden stale UI field values are not authorization to dispatch a rule in another mode. Recheck enabled/type in scheduled execution. Render positional placeholders once, preserve legitimate values (including zero), never send unresolved numeric placeholders or raw document-dependent templates without a source document. Fail closed and log a fixed diagnostic without customer content. Keep intentional static scheduler notifications working.

## Incoming media and unanswered reminders — B34

Store inbound WhatsApp media as private attachments, preserve the incoming message if attachment save/download fails; do not weaken Frappe public-file restrictions. Expose fixed failure diagnostics without raw provider URLs or content. Recurring message sounds use persisted account-specific incoming activity AND unread status in the currently assigned agent’s issue/contact account. Repeat every ten seconds while app is open and permission/settings permit, aggregate only that agent’s unread waiting conversations, stop on read acknowledgement/qualifying reply/resolution/snooze/reassignment. Read acknowledgement stops the sound without clearing SLA or reply clocks (user instruction 2026-12-18). Never send these reminders to customers. Closed-tab push and capacity certification are separate acceptance gates.

## Bounded inbound media — B35

For the direct Meta Cloud API retrieve media metadata with receiving phone_number_id, validate provider media identity and HTTPS graph/lookaside host, disable redirects, bound metadata and streaming bytes to Frappe's configured file limit (absolute 100 MiB), verify advertised size and SHA-256 when present. Refresh metadata only once on download 404; no unbounded retry. Keep fixed redacted failure messages and private attachment behavior. Nonstandard provider endpoints need separately qualified adapters. Attachment download is still synchronous; async durable ingestion/retry and real-device UAT remain open.

## Browser Web Push — B39–B42

- Direct opt-in browser push; no automatic external relay registration, no customer data in notifications. Store per-site VAPID private key and per-device endpoint/auth material encrypted using site key. Never print, return or log private material. Explicitly revoke devices; do not silently transfer ownership. Enrollment has 30-day lease and 8-device cap. Current exact HTTPS endpoint allowlist is FCM, Mozilla Autopush, web.push.apple.com; no redirects or proxy environment, finite timeouts. Other browser endpoints require verified adapter support. Public key is intentionally visible to authenticated agents only.
- Existing generated asset-scope service worker imports fixed versioned push handler; do not broaden scope to Desk or other apps. Notification click can only open/focus same-origin /onechat. Current sender is explicit, rate-limited generic test; provider acceptance does not prove OS receipt. Do not send arbitrary text or background call/chat alerts until authorized recipient fan-out, eligibility/expiry, preferences, account switch/logout and delivery recovery are verified. No promise of native phone-like background ringing.

## Automatic Web Push — B43–B46

- After explicit per-device automatic opt-in, use existing call offer and message permission rules; recheck enabled user, account/team visibility, hidden preferences, desktop/event settings, site-time quiet hours, current call eligibility/offer epoch and message reply state before dispatch. Only fixed generic call/message/test payloads. No caller identity, message text, provider ID or media in push. Call TTL <=45s, message TTL <=300s. Never route push on dedicated media/IVR workers; short queue delivery is best effort and must be load-tested. Explicit OneChat logout attempts owner revocation and local unsubscribe; other logout/session expiration and already in-flight push require further lifecycle hardening.
- Durable per-device attempt ledger uses hashed event/offer/device key, atomic Pending-to-Sending claim, accepted/expired/skipped/failed/unknown outcomes; recover Pending, never replay ambiguous Sending/Unknown. Bounded scheduler cleanup (7-day delivery retention, expired leases), compare ciphertext before removing expired endpoints. Initial after-commit fanout enqueue remains best effort; no exactly-once claim. Current fanout bounded to 100 active devices per event; larger deployments need paginated delivery and queue capacity qualification. Do not infer OS receipt from provider acceptance. Closed-tab recurring 10s reminders, native background ringtone and cross-device dedupe are not yet certified.

## Unified Inbox list activity — B47–B50

Call ledger remains authoritative. Derive visible call timestamp and active count with native contact permission query plus account/team/direct-agent restrictions and hidden preferences. Apply activity filters and sort before pagination; never overwrite last_message_at, last_incoming_at or unread counts with call activity. Use separate latest activity timestamp in the list and generic call indicator. Existing Inbox sidebar counts remain whole-view counts, not activity-filtered counts. Call-incoming invalidation and bounded recovery refresh list; full lifecycle realtime invalidation, call-only identity, unread/assignment and active-call real-device UAT remain open.

## Call lifecycle invalidation and extension directory — B54–B56

- Call lifecycle/IVR trace changes publish commit-gated, identifier-free invalidations to authorized current/prior audiences. Frontend refreshes its permission-checked call list, Inbox and journey; polling remains a fallback. Advisory failures cannot interrupt calls. Do not claim real-device delivery without UAT.
- Site-local extension registry uses a unique user and unique four-digit extension (2000–8999; other ranges reserved). Deterministic initial candidate plus collision probing, agent row lock, database uniqueness, stable migration/install and enabled-agent provisioning; retain disabled agents' numbers, release explicitly removed agents. Administrator-only changes through validated API and tracked DocType. Directory restricted to registered OneChat agents/admin, internal calling remains disabled until signaling/media is tested. No PSTN or guest directory access. B56 is directory foundation only, not a functioning dialer.

## Missed-call reviews — B52

Per-agent missed-call review receipts are independent of chat unread state and provider read receipts. Only authorized matched-contact Missed calls ended within the last 30 days count as outstanding; historical backlog in that window is intentionally visible. Explicit review is idempotent, does not acknowledge other agents' calls, and does not mutate message state. Include review state in Unread and Missed calls filter before pagination, prioritize outstanding calls in the timeline, clean receipts older than 60 days. Unknown caller identity and flow assignment remain separate pending work.

## Flow-driven conversation ownership — B53

- Native IVR Transfer call to team/agent has optional Conversation ownership: keep (default) or assign_unowned. Published policy is frozen per call; invalid values fail publication. Only record intent on a successfully queued IVR offer; clear on unqueue or subsequent manual transfer. Never assign while ringing or negotiating.
- After-commit deduplicated short-worker check on answer/heartbeat requires sidecar agent peer connected and ICE connected/completed, then reacquires the call lock and verifies the same agent/handoff epoch. Lock contact and recheck account, registered/visible/write-authorized agent and existing team membership. Preserve any existing owner, team, resolved conversation and message state. Record bounded outcome; refresh native Inbox without customer send or external assignment webhook. No connection verification claim for live audio until UAT; very short calls may finish before the job confirms media.

## Conversation-first internal collaboration — user decision 2026-12-04

- Follow docs/INTERNAL_COLLABORATION_ROADMAP.md (COL-01–COL-16), which
  extends and gates the telephony and unified Inbox roadmaps. OneChat is
  intended to replace Raven for native internal collaboration; Raven is
  optional interoperability/migration only, never a dependency.
- Internal text, voice notes, files and calls belong to the same durable
  conversation. Resolve/create canonical site-local two-person DM or explicit
  authorized group/channel before publishing any internal call. A named
  channel retains identity regardless of call subset or membership changes;
  ambiguous exact-roster ad hoc groups require explicit selection. Never
  create fake provider contacts or messages, alter customer SLA/windows, or
  infer membership from an extension alone.
- Invite nonmembers only through authorized conversation membership and
  call-invitation transaction/outbox. Keep conversation membership, call
  participant/device claims, media legs and customer assignment distinct.
  DM expansion preserves original private history and continues the same call
  in a linked authorized group; group expansion retains stable thread ID.
  New private-group members see history from join by default; channel
  history exceptions must be explicit/audited. Check membership at read,
  file, search, notification and media access; revoke on removal/disable.
- Public internal signaling/dialing is gated on COL-01/02/04/06 identity,
  membership and call-to-thread activity; multiparty release also requires
  COL-10/11 and TEL-16/17. Share native Inbox/Thread/Composer, Frappe UI and
  global call controls. Existing customer messaging and IVR release gates
  continue. Do not uninstall Raven or migrate its data without explicit
  approval and acceptance testing. No deployment of code merely to record
  this design.

## Persistent softphone and unified Inbox — user direction 2026-12-04

Follow docs/SOFTPHONE_AND_INBOX_UX.md. Global non-modal dialer with
explicit minimize/restore and close, icon-only phonebook control, right
pane Internal/External; phonebook access honors membership, contact
permissions and hidden accounts/teams. No inferred provider calling
capabilities or simulated calls. Shared in-call controls are gated by
actual transport capabilities, active-call ownership, authorized flow
revision and real audio. Remove separate Internal Conversations menu;
same Inbox list and filters, typed route identity, internal Open/Unread/
Mentions, preserve customer-only SLA/assignment and provider behavior.
Do not expose membership/private history through external APIs.

## Shared media infrastructure — user decision 2026-12-05
Treat application prerequisites as install/migrate lifecycle work, not
per-agent configuration. Use one authenticated shared host STUN/TURN
service with explicit operator setup/enrollment and existing-relay adoption;
never silently replace or duplicate another app's TURN, disable Meet's SFU
or run privileged host commands in Frappe hooks or browser requests.
Preserve explicit site overrides and emergency stop, no credential exposure.
OneChat install/migrate discover the host registry and expose sanitized
readiness; shared relay removal or rotation is a host dependency decision,
not a site uninstall action. See docs/SHARED_MEDIA_RELAY.md.

## Agent mobile WhatsApp endpoints — user priority 2026-12-05

Treat an agent's verified WhatsApp handset as an alternative endpoint of
the same OneChat participant, never a personal account integration. Follow
docs/MOBILE_ENDPOINT_HANDOFF_ROADMAP.md (TEL-28–37); prioritize alongside
transfer/call-leg development. Admin and agent preferences, manual handoff,
parallel/fallback ringing, private ownership verification and current
provider calling permission required. Make-before-break, atomic winner and
loser cleanup, preserve capacity/thread/identity, no number leakage or
automatic live activation; provider approval and actual media acceptance
per context are separate release gates.

## Unified conversation architecture — user priority 2026-12-05
Follow docs/UNIFIED_CONVERSATION_MIRROR_ROADMAP.md UNI-01–15. Shared
conversation interface and capability adapters, preserve all existing
provider/contact and native features, IDs, histories, permissions and
flows. Identity is not transport. Verified agent binding, explicit
reconciliation, DM forward-only consented sync with audit epochs,
explicit group replica mode, mixed groups default requested mirror with
external indicator, community/topic channels. Official provider APIs only,
no private notes or history export, no guessed routes, no silent fallback,
actual provider capability/consent/roster gates and distinct delivery
status. Keep new delivery modes disabled until durable coordinator,
verified ownership, provider eligibility and acceptance tests are ready.

## Consolidated development and release (user instruction, 2026-12-10)
Work through outstanding roadmap items in a single substantial development
run wherever possible; do not require repeated user prompts to continue or
intermediate manual acceptance of individual batches. Merge qualified changes
and synchronize Portal after safe deployment as part of that run. Default
completed functionality on without hidden pilot activation; keep real
provider permissions, device/roster/consent checks, prerequisite health and
explicit emergency rollback controls. Distinguish verified development from
live acceptance and report only actual remaining blockers. Never mark an
unfinished or failing feature complete or enable it merely to remove a flag.


## Issue Inbox UI regression gate — user direction 2026-12-18

Issue-based conversations must extend, not replace, the established agent
experience. Keep agent-only permission-scoped historical conversations,
non-financial customer/support context, projects and tasks, and the full
conversation action inventory accessible on desktop and compact layouts.
Never mount the contact-wide message/history APIs inside an issue workspace
or expose billing/accounting records in its support sidebar. Test each
replacement against the legacy capability inventory, document any remaining
parity gaps, and do not declare complete product parity on build success.

## Issue customer overview — user direction 2026-12-20

Customer and History sidebars must be compact graphical overviews, not
unstructured record dumps. Keep responsive number cards, status distribution
visualizations with counts, project progress, task breakdowns and drilldown
links; retain the underlying record lists and conversation actions. Compute
all figures in the current selected issue's authorized account, assignment
and linked ERP document scope. Use permission-filtered record counts across
all pages (not preview counts); omit unavailable/restricted metrics instead
of presenting false zeroes. Never expose contact-wide engagement scores or
financial/accounting indicators in the issue sidebar. Revalidate on selection,
refresh and permission invalidation and discard stale responses.

## Shared conversation toolbar — user direction 2026-12-20

Contact and issue conversations share one ordered toolbar, native status control,
labels, follow-up menu, calling dialog and action control. The selected issue
adapter must enforce exact issue identity and current owner for writes; contact-
wide history, messages, financial data and legacy assistant tools are forbidden
fallbacks. Preserve the customer dashboard and historical tabs when opening toolbar
dialogs or menus; split mode is inline with the messages. Compact overflow must
retain the same capabilities. Resolved issues remain terminal. Any provider or
permission restrictions must be explicit rather than silently routing to another
conversation. Test both toolbar types and all permission boundaries before release.
