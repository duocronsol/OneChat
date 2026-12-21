# Unified internal and external telephony roadmap

Status: extension foundation and dial pad lookup delivered in increments; internal calling remains unimplemented. User direction: every agent gets an
extension; OneChat is the central tool for messaging and calling, including
internal calls, conferences, transfer and handover. Native direct and group conversations are the primary internal collaboration
model; Raven replacement is the goal, optional interoperability only. Website
click-to-call remains planned. See [Internal Collaboration Roadmap](INTERNAL_COLLABORATION_ROADMAP.md).

## Architecture and scope

- Follow [Softphone and Inbox UX](SOFTPHONE_AND_INBOX_UX.md) (UX-01–06): persistent non-modal dialer, integrated internal/external phonebook, capability-gated outgoing calls and live controls, shared filtered Inbox with typed row icons. User direction 2026-12-04 supersedes separate internal navigation.


- Conversation-first constraint (2026-12-04): internal calls resolve/create
  their authorized native conversation before publication. Canonical DMs,
  named channels and ad hoc groups have distinct identity rules; joining
  media is not membership. A new call member requires permission-checked
  conversation membership. DM expansion preserves private history in the
  original thread and continues in a linked group. COL-01/02/04/06 gate
  public internal dialing; COL-10/11 gate multiparty activation.

- OneChat User remains the agent identity. Allocate a unique extension per
  site/dial-plan namespace with a database uniqueness constraint and locked
  assignment; administrator can change a number with audit and validation.
  Team/ring-group and service numbers must not collide. Extension length
  and defaults remain configurable design decisions. Internal calls need
  no WhatsApp account, phone number or external provider.
- Reuse the native OneChat global call UI and Flow Builder. Introduce a
  transport-neutral call/leg/participant abstraction and internal signaling
  adapter, with existing WhatsApp behavior maintained via its adapter.
  Keep site scope, authorization, rate limits, ephemeral SDP/ICE and
  one-time claims. Do not reinterpret old WhatsApp records as internal calls.
- Existing two-peer bridge is not a conference implementation. Qualify a
  multiparty media topology (bounded audio mixer or SFU plus compatible
  audio processing). Separate private consultation, transfer, and conference
  states; do not expose caller audio to an agent until authorized. No
  hidden monitoring, silent recording or automatic external audio export.
- Use managed media workers, TURN where needed, browser microphone and
  device controls, common diagnostics and call history. Prefer local
  processing and the existing service where suitable. Any new media
  service/library must be included in the authorized install/update,
  health, rollback and uninstall lifecycle. No unrelated ERP changes.
- Native Flow Builder triggers: WhatsApp Call (existing), Internal Call,
  Website Call; common actions only when valid for the transport. Preserve
  typed context, graph revision and permission gates. Internal user or
  extension routing, groups, queue and explicit safe fallbacks.
- Raven integration is optional and capability-gated; verify upstream
  integration points when implementing, respect user/channel membership and
  access changes, no Raven core modifications or requirement to install
  Raven. Website embed requires explicit microphone grant, origin checks,
  signed short-lived guest sessions, quotas/rate limits and guest-safe
  published flows. Guests may not dial arbitrary extensions, see internal
  directory or query ERP records. Offer direct-agent routes only if
  explicitly approved and scoped by the public flow.
- Live AI interpretation, multilingual IVR, captions and contact history
  should reuse the common call context with appropriate privacy and consent;
  do not delay direct calls waiting for optional AI. Recording/transcription
  defaults off. PSTN/SIP connectivity is a possible future adapter, not a
  dependency or a commitment in this scope; no emergency calling claim.

## Acceptance-gated development packages

| ID | Work package | Acceptance gate | Status |
|---|---|---|---|
| TEL-01 | Unified identity, endpoints and extension numbering | Site-unique extension, validated dial plan, atomic allocation, no collision or implicit cross-site dialing | Extension foundation implemented (B55); dial-plan namespace expansion pending |
| TEL-02 | Agent directory, presence and extension administration | Role-scoped directory, availability, DND, editable extension assignment, audit and migration | Directory and assignment implemented (B56); DND and audit gates pending |
| TEL-03 | Provider-neutral call and participant model | Separate transport from call lifecycle; preserve current WhatsApp call records and permissions | Private one-to-one session ledger (B58); participant/leg adapters pending |
| TEL-04 | Internal authenticated signaling and session ownership | Authenticated invitations, offers and answers, expiring session IDs, idempotence, cross-site denial | Private participant-scoped commands (B60); gated browser signaling, exclusive claim digests and bounded ephemeral SDP (B85–86); live acceptance pending |
| TEL-05 | Internal call lifecycle and busy policy | Ring, accept, decline, cancel, missed, busy and timeout; two-device UAT | Lifecycle and phase deadlines (B59), reciprocal transport capacity and private session expiry (B83–84); gated incoming UI and orphan cleanup (B87/B91); live media/device UAT pending |
| TEL-06 | Native softphone and extension dialer | Consistent global call controls, directory search, keyboard/mobile use, accessible notifications | Global dial pad (B57/B77–78), gated click-to-dial from phonebook/DM and persistent active panel (B89–90); real device UAT and shared external active panel pending |
| TEL-07 | Unified media and relay provisioning | Direct/TURN path, isolated per-site secrets, capacity and connectivity checks; no manual per-agent setup | Relay-only browser candidate B88; Portal TURN not configured/verified; activation blocked |
| TEL-08 | Media quality and device management | Mic/speaker selection, echo cancellation, mute, reconnect, RTP jitter/loss metrics, load and real-device tests | Gated audio peer, echo cancellation, mute, hangup and cleanup (B88/B91); device selection/quality/reconnect tests pending |
| TEL-09 | Hold, resume, DND and call waiting | Explicit busy/second-call policy, safe hold audio, no unintended simultaneous media | Pending |
| TEL-10 | Blind transfer and handover | Internal-to-internal and eligible external-to-internal transfer; ownership, timeout and failure recovery | Pending |
| TEL-11 | Attended transfer and consultation | Private consultation leg, explicit complete/cancel; restore original call on failure | Pending |
| TEL-12 | Ring groups, queues and overflow | Permission-aware extension/team routing, skills/presence, fallback, no-answer policies | Pending |
| TEL-13 | Call pickup, parking and retrieval | Authorized group pickup and expiring park slots, no unauthorized interception | Pending |
| TEL-14 | Forwarding, delegation and schedules | Cycle detection, DND and business hours, validated destinations | Pending |
| TEL-15 | Voicemail and missed-call follow-up | Consent/retention policy, scoped retrieval and notification, optional transcription | Pending |
| TEL-16 | Multiparty media architecture and conference bridge | Evaluate bounded mixer/SFU, codec and transport compatibility, measured participant capacity | Pending |
| TEL-17 | Ad hoc conferences and participant controls | Add/remove, invite/decline, participant mute, moderator policy, leave/end semantics | Pending |
| TEL-18 | External caller conference and multi-agent handover | Explicit consent/disclosure as appropriate, preserve provider constraints and caller media | Pending |
| TEL-19 | Native call-flow triggers and extension routing | Internal call and website call triggers, extension/queue targets, typed reusable subflows and published revision pinning | Pending |
| TEL-20 | Unified call history, diagnostics and supervision | Internal/external history, scoped call outcome and QoS, no covert monitoring | Pending |
| TEL-21 | Recording, retention and access governance | Off by default, notice/consent policy, authorized recording, audit and deletion; no raw media in logs | Pending |
| TEL-22 | Optional Raven interoperability adapter | Detect compatible installed app, permission-checked user/channel launch, no edits to Raven core | Deferred; native collaboration first |
| TEL-23 | Optional Raven channel interoperability | Membership checked at join, explicit invite, revoke on membership change, no auto-call to entire channel | Deferred; native COL-10/11 first |
| TEL-24 | Embeddable website call widget | Microphone on explicit click, origin allowlist, short-lived guest session, abuse/rate/concurrency limits | Pending |
| TEL-25 | Website guest routing into published flows | Public-safe IVR trigger, bounded queue, validated identity handoff; no guest access to internal directories or ERP data | Pending |
| TEL-26 | Deployment lifecycle and extensibility contracts | Managed dependencies, safe upgrades/rollback, provider/adapter capability interfaces; clean-host install | Pending |
| TEL-27 | Unified communications reliability and security acceptance | Regression WhatsApp messaging/calling, internal calls, conferences, transfer, guest isolation, real-device UAT and capacity | Pending |

## Delivery order

1. Stabilize actual WhatsApp answering and both audio directions, qualify
   prompt quality under load and configure managed relay readiness. These
   are existing release blockers, not deferred by this roadmap.
2. Native thread identity, DM reuse, membership and call activity linkage
   (COL-01/02/04/06), then authenticated signaling, internal messaging,
   one-to-one calls and shared softphone (TEL-01 through TEL-08; COL-05/07/08).
3. Core PBX-style features: hold, waiting, transfer, queues, parking,
   forwarding, voicemail (TEL-09 through TEL-15).
4. Native groups/channels, membership and conference media (COL-03/10/11;
   TEL-16 through TEL-18); preserve DM privacy on expansion.
5. Shared native flow integration, history, privacy and optional Raven/
   website adapters (TEL-19 through TEL-25), native collaboration
   productivity and Raven replacement readiness (COL-09/12–16).
6. Full lifecycle, migration, performance, security and real-device
   acceptance (TEL-26 through TEL-27). Deployment and security gates apply
   throughout, not just at the final stage.

This expands the roadmap by 27 separately acceptance-gated planned work
packages, not completed batches. Do not count these as implemented or
declare the current WhatsApp incident resolved. No change to the deployed
media service or live call configuration is required to record this plan.

## Security dependency before multiparty activation

[Conversation Security Roadmap](CONVERSATION_SECURITY_ROADMAP.md) SEC-04/05/06/08/09 gates native calling, group participant expansion, media/device grants and revocation; preserve existing WhatsApp routing. Pending PBX, relay, conference and flow features remain in the delivery plan.


## Internal one-to-one activation priority — 2026-12-04

Portal read-only readiness check at deployed 9711b53: internal collaboration
enabled, internal call-session schema ready, 12 provisioned extension
records, emergency stop off, internal voice opt-in off, TURN URLs and
secret absent, no coturn/turnserver systemd unit found. The agent-to-agent
call UI is intentionally gated, not forgotten. TEL-07/TEL-04–08 now take
priority over transfer, conference and other advanced PBX features:
managed authenticated relay provisioning, browser relay candidate test,
two distinct eligible agent devices, ringing/answer/bidirectional audio,
busy/reject/missed/cancel/mute/hangup, session/revocation cleanup. Separate
relay setup from WhatsApp account flags; never expose the static secret
or silently fall back to direct ICE. Configuration readiness and ICE
allocation are not proof of real bidirectional audio. No activation
until relay is reachable and actual device acceptance is recorded.

### TEL-08 media controls increment — 2026-12-05
PR #68 adds connected-call microphone switching with muted/stale track
cleanup, device refresh, optional supported speaker routing, autoplay
recovery, connected timer and local inbound audio diagnostics. Tested
46 frontend / 419 standalone Python checks and production build.
Actual microphone/speaker selection on real browsers, network quality
under load, reconnect behavior and two-device audio remain unverified.
TEL-07 relay allocation and pilot activation remain gating dependencies.

### TEL-07 / TEL-26 shared host relay — 2026-12-05
Pilot coturn provisioned once, active/enabled, authenticated local UDP/TCP
relay data zero packet loss, anonymous allocation denied, public STUN
binding reachable from an external server. PR #70 adds secure root-admin
provision/adopt/setup scripts and automatic enrolled relay discovery on
normal install/migrate. See SHARED_MEDIA_RELAY.md. Frappe Meet SFU and
WhatsApp configuration unchanged. Actual device allocation, two-way
agent audio, TURN/TLS and full installation portability remain open;
do not treat infrastructure tests as real call certification.

### TEL-09 hold/resume increment — 2026-12-05
Internal one-to-one participant-owned hold/resume implemented, with explicit
retry, independent mute and busy reservation retained. No hold music or
call waiting enabled. Both participants must release their own hold.
436 standalone Python and 49 frontend tests passed; isolated real-schema
migration and participant authorization, conflict/capacity and cleanup
checks passed. Physical two-device acceptance remains open.

### TEL-09 call presence and internal DND — 2026-12-05
Internal DND is a self-service preference on the extension and blocks new
incoming internal sessions under the existing user/extension locks. The
phonebook now shows Busy for active internal calls and eligible external
reservations/connected/held calls; held sessions retain their reservation.
Away and DND are distinct from messaging availability. No provider changes,
no interruption of ongoing calls. Tests: 439 Python, 53 frontend, isolated
schema migration and participant security/hold/DND/busy scenarios, production
build. Call waiting and transfer remain separate milestones; no live media
or browser visual certification claimed.

### Agent WhatsApp mobile endpoints — user priority 2026-12-05

See [Mobile endpoint and device handoff roadmap](MOBILE_ENDPOINT_HANDOFF_ROADMAP.md)
TEL-28–37. Prioritize alongside TEL-09/10/11 and shared participant/leg work:
admin policy, agent endpoint preference and verified private registration,
outbound WhatsApp permissions/adapter, durable atomic endpoint arbitration,
customer call switch and parallel/fallback ringing. Extend to internal and
group/conference only when the provider-approved media anchor and membership
gates are available. No customer number disclosure or personal WhatsApp
credentials. Pure policy/arbitration foundation implemented; live routing
remains unchanged and off until the required gates are satisfied.


## 2026-12-06 user acceptance feedback — core PBX priority

Internal agent-to-agent calls observed working by the user; this is not a
full media certification. A WhatsApp caller selected a specific agent in
IVR while that agent was already in an internal call; the caller dropped
and the agent saw no waiting offer. The queue projection previously hid
busy offers in the notification UI. Actual provider disconnect reason
requires call-specific acceptance evidence, not an assumption.

| Priority | Roadmap | Acceptance requirement |
|---|---|---|
| P0 | TEL-09 / UX-05 | Persistent controls in every active session: mute, hold/resume, duration, keypad where supported, transfer, add participant, hangup. Keep active media independent of navigation/minimize. |
| P0 | TEL-09 / TEL-12 | Explicit personal waiting queue across internal and external transports. Show directed callers while busy, waiting duration, caller identity as permitted, countdown and configured no-answer/overflow. Do not silently drop solely because agent is busy. |
| P0 | TEL-09 | Hold-and-answer/swap: per-agent multiple bounded call legs, at most one audible microphone/remote stream, explicit hold state, transactional claim and race-safe rollback. Resume first call if second connection fails. |
| P0 | TEL-10 / TEL-12 | Redirect a ringing/queued direct offer to an eligible named agent or permitted team without answering; preserve provider leg, deadline and audit, notify new target; reject unauthorized destinations, loops and stale claims. |
| P1 | TEL-10 / TEL-11 | Blind and attended transfer of active internal or WhatsApp calls; consultation, cancel, complete, safe rollback, no first-call release before handoff acknowledgement. |
| P1 | TEL-16 / TEL-17 / TEL-18 | Add agent from phonebook, invite/decline, multi-party media, remove/mute/leave and transfer; preserve membership scope and obtain appropriate external caller consent. Do not simulate a conference with disconnected peer calls. |
| P1 | TEL-19 | Native published IVR extension-routing step: collect exact four-digit extension (2000–8999), bounded timeout/retries, resolve site-local registered enabled extension using account/contact permission and explicit externally dialable policy, no directory enumeration or raw digits in logs; invalid/busy/DND/unavailable/no-answer branches and configured queue/overflow. |
| P0 | TEL-02 / UX-02 / UX-05 | Phonebook accessible during call, availability live, distinguish ringing/connecting/connected/held/DND; show own peer and participant relationship. Third-party peer identities remain protected by default; supervisor visibility requires explicit authorized policy. |

Implementation sequence: waiting offer visibility and safe in-call browse,
then queue lifecycle and ringing redirection, hold-and-switch, active
transfer, extension route, conference. Test the exact two-agent plus
WhatsApp handset scenario, including queue deadline/fallback and failed
second call. Current single-call capacity guard remains intact until the
multi-leg release gate. Hold/resume already exists in expanded internal
call panel; it does not currently release capacity. No provider activation
or new media topology is implied by this increment.

### TEL-09/12/19 directed queue and extension increment
Unclaimed prepared provider-accepted personal WhatsApp queue supports
explicit authorized agent/team redirection without ending the current call,
resetting deadline, changing IVR source or assigning the contact. Bounded
private audit, same-queue loop prevention, stale/leased/expired denial,
queue countdown/filter and target dialog implemented. Native Dial agent
extension node collects four digits and uses an admin-approved exact
site-local extension, existing account/contact ACL and bounded fallback.
New permission defaults off. Offline compiler/runtime/simulator, 492 Python,
67 frontend tests, production build and disposable schema/ACL checks passed.
Actual handset behavior and UI acceptance pending; not multi-call capacity,
internal active transfer, attended handoff or conference implementation.

### TEL-09/10/11/16 — two-leg switch foundation
Browser ownership and bidirectional hold gate protect single-call media
across transports. Private, device-bound workspace persists revisioned
hold/connection/swap/restore intents and ordered exact acknowledgements.
No second-call admission or live media dispatch is enabled. Next gates:
trusted adapter and recovery dispatcher, server-confirmed hold and media
readiness, safe foreground selection, terminal cleanup, internal transfer
and multiparty topology, real-device acceptance. Do not expose Hold &
Answer, Swap, attended transfer or conference as live capabilities until
those gates pass.

### TEL-28 — single business workline, simultaneous inbound and outbound
P0 acceptance: two different customers call the same business number, two
agents answer independently; the first agent remains connected while the
second call navigates IVR, is queued or redirected. A third free authorized
agent places an outbound customer call while inbound calls stay connected;
repeat with reverse direction, disconnects, stale events, duplicate callbacks
and exhausted local/provider capacity. Measure end-to-end bidirectional audio,
IVR latency, service capacity and per-agent/device ownership. Do not treat a
number-level lock or a busy agent as a busy business line.
Initial qualification: independent call keys and per-agent reservations tested,
two coexisting synthetic sidecar sessions and independent cleanup verified;
Portal 2 preparation and 4 IVR workers registered and running, 16-session
media ceiling retained. Meta calling enabled; no provider capacity field
returned by settings GET. Outbound permission/preflight and pure provider
payload contract implemented. Remaining release gates: live Meta concurrency
and handset UAT, durable outbound attempt lifecycle, server-originated media
offer and authenticated answer adapter, provider correlation and terminal
webhook isolation, agent UI and explicit permission request flow, regional
eligibility and runtime provider permission/limits, retries and cleanup.
Treat personal WhatsApp parallel ringing as a separate endpoint orchestration
and provider authorization gate. No live outbound activation in this increment.

TEL-10/28 increment: individual active WhatsApp blind transfer and permission
check in native conversation header implemented. Provider contract source:
https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/user-call-permissions
and https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/business-initiated-calls .
Do not use third-party platforms; direct Graph API and native OneChat media only.
Actual outbound call dispatch still requires durable attempt and callback
correlation, media offer/answer service, agent capacity and UI integration,
permission request message delivery with explicit authorization, and real UAT.
Official regional restrictions depend on business phone number country code,
not agent location; quality-based calling only when provider eligible. No
provider settings changed. Existing individual transfer path is a blind
handoff; no new promise of queue audio, consultation or endpoint ringing.

TEL-28 native outbound pilot: browser + durable device-bound attempt + direct
Meta dispatch + signed callback handling + native Go WebRTC bridge now implemented
and locally qualified. Account feature off by default; no production activation
or actual customer call. Admin capability check is not provider eligibility or
live remote audio proof. Require separate-device tests with an expressly
authorized destination, simultaneous inbound/outbound and multiple agents,
permission revocation, ambiguous response, disconnect, overflow and UAT.
Keep the 16-session media ceiling until load qualification. No automatic
callback-permission setting changes. Do not claim outbound conversations appear
in unified history until projection is implemented; outbound hold/transfer,
permission-request sends, personal mobile endpoint ringing and multi-leg
switching remain distinct acceptance packages.

TEL-28 usability increment: outgoing call activity, directional history,
native permission request and reply invalidation, explicit outbound hold/resume,
and admin capacity snapshot now implemented. Sources: Meta's User Call
Permissions and Business-Initiated Calls references. Test all in controlled
live account UAT before turning on outbound. The next acceptance gates remain
two simultaneous customer calls, one inbound while another agent calls out,
hold/answer/swap without cross-talk, personal WhatsApp endpoint consent/race,
and transfer/conference media. A held outbound call still occupies its agent;
do not bypass that fence to advertise call waiting answer support.

TEL-29: bounded same-device hold-and-answer and swap of two incoming calls
on the same workline is implemented as an explicit per-account pilot. Real
local WebRTC media isolation and disposable database integration passed.
Controlled live handset acceptance remains required. Cross-transport
switching, attended transfer, personal WhatsApp ringing and conference
remain distinct pending development packages.

TEL-30: mixed-direction hold and answer for an existing outgoing call and a
direct incoming offer on the same business workline, same browser and
authenticated device. Separate opt-in, bounded two-leg admission, confirmed
media hold and resume, independent hangup, explicit swap and no implicit
unhold. Controlled live Meta/handset acceptance remains outstanding.
Reverse admission (dial outbound while inbound is held), internal/external
switching, consultation, conference and agent personal WhatsApp endpoint
orchestration are still pending.

TEL-31: hold incoming and dial outgoing on the same workline, with the
existing mixed-call opt-in and exact browser ownership. Durable source
association and pre-dispatch/activation revalidation are implemented;
isolated database and local media qualification passed. No live Meta
handset or concurrent production load claim. Internal/external switching,
personal mobile endpoints, attended transfer and conference remain pending.

TEL-32: optional signed sidecar anchoring for internal calls and exact-device
internal/external hold-and-switch. Supports starting an internal consultation
from a held incoming or outgoing WhatsApp call, and holding an anchored internal
call before answering a direct incoming WhatsApp offer or dialing an outgoing
WhatsApp call. Both participants negotiate with the sidecar, not one another;
server media state confirms connection and hold. Admission/resume share the
agent lock, reject stale ownership and a third leg, and never infer hold from
browser assertions. Independently gated by onechat_internal_media_anchor_pilot,
onechat_internal_external_switch_pilot and ONECHAT_VOICE_INTERNAL_ANCHOR_PILOT.
All remain off by default. Local signed RTP and race tests, isolated schema and
database tests including actual inbound reserve/answer/swap, and frontend build
passed. Incoming internal waiting on an occupied agent, attended transfer and
conference remain distinct work; real-device/Meta qualification is outstanding.

TEL-33 draft: private, signed, bounded attended-transfer media primitive.
A held inbound customer stays connected to the original media session while
a candidate receiving browser negotiates in isolation. Exact epoch and
effect commit switches RTP atomically; cancellation and expiry preserve the
source. No production launcher activation. This is not yet a complete
attended-transfer feature: the durable Frappe consultation/authorization
coordinator, target consent, browser workflow, recovery and live UAT are
still required. Conference mixing and participant orchestration remain open.

TEL-09 internal waiting increment: one directed internal offer over a sole
eligible external browser call; explicit hold-and-answer, exact source/device,
DND recheck, timeout and decline. Independently gated by
onechat_internal_waiting_pilot plus the anchored/cross-transport gates.
Internal-on-internal and handset-only waiting remain outside this increment.

TEL-33 application increment: inbound browser customer call to an explicitly
consenting anchored internal consultation peer. Durable intent, exact device
claims and authorization, isolated media offer, signed commit, decline/abort
and recovery. Requires onechat_attended_transfer_pilot, existing internal
anchor/cross-transport gates and ONECHAT_VOICE_ATTENDED_PILOT. Default off.
Outbound and internal-only transfer, conference, and live UAT remain pending.

### TEL-16 conference PCM foundation — 2026-12-10
A private, codec-independent 48 kHz/20 ms mono mix-minus core supports up
to four explicitly admitted in-process seats. Each listener receives only
the other eligible microphones; mute affects contribution, bilateral hold
excludes both directions, missing input is silence, and removed/foreign
seats or repeated ticks fail closed. No network route, browser control,
recording, persistent speech or production configuration is added.

Next acceptance gates: choose and pin a managed Opus decoder/encoder
with a supported deployment profile; validate 20 ms PCM framing,
resampling/stereo downmix, jitter/reorder/PLC and continuous RTP timing;
fence already-produced audio at egress after revocation; run actual
three/four-peer WebRTC audio and capacity tests before exposing a signed
room protocol. Then implement durable account/roster/consent/device
authorization and moderation, leave/end recovery and global controls.
External customer participation additionally requires appropriate
consent/disclosure and independent provider/real-device qualification.
The current two-party bridge and attended transfer are unchanged.

### TEL-16 codec and packet-pipeline increment — 2026-12-10
Pinned Ubuntu 24.04 amd64 libopus 1.4 development/runtime archives;
private build-tagged static codec, explicit unavailable stub in normal
builds, independent mono 48 kHz encoder/decoder per seat, exact 20 ms
packets, bounded eight-packet reorder window with two-tick startup delay,
two-frame PLC, SSRC/timestamp fencing, rollover and bounded copies.
Room output is generation/tick scoped and one-shot under the same lock as
revocation; mute/hold/removal reset codec histories and invalidate all
queued output. A private local four-WebRTC-peer encoded-tone test confirms
mix-minus audio. This is not a signed production room or authorized call
workflow; transport integration, controller clock/backpressure, permission
and roster/consent lifecycle, browser controls and real network
qualification remain required. No package is installed on the host.
The development script verifies pinned Debian archive hashes. Retain the
upstream libopus license and source notices with any future distributed
binary, and qualify provisioning and updates before enabling conferences.

### Qualified internal calling release defaults — 2026-12-10
Internal two-peer anchoring, internal/external hold-and-switch,
directed internal waiting and inbound attended transfer no longer
require manually enabling the corresponding four site pilot keys or
two sidecar environment flags. Absent keys default to enabled where
schema, signed sidecar capability and existing authorization permit.
Explicit false/zero (environment 0) remains an emergency opt-out.
Ordinary unpaired internal calls may retain their original P2P path
when an older/unavailable sidecar cannot anchor; paired and waiting
calls never fall back to P2P. Existing user/device/team/account
authorization, DND, exact held-media proofs and capacity limits remain.
Handset/provider flags are not removed: dedicated arbitration and
dispatch readiness and provider-approved endpoint scope remain separate.

### TEL-16/17 — native internal group/channel conferences (2026-12-10)
Signed, independent conference namespace, exact room/candidate identity,
shared session capacity (one slot per reserved seat), isolated offers,
connected-proof activation, monotonic commands, bounded renewable 45-second
leases, seat removal/tombstones and terminal room cleanup. Actual encoded
four-peer audio and consent isolation tested through signed HTTP controls.
A durable private conference/participant ledger binds invitations to the
original conversation membership epoch and exact device. Host starts a
conference from a native group/channel, invites one to three members,
adds/removes participants, ends room; invitees explicitly join/decline,
mute/hold/resume/leave; shared microphone ownership and global docked
controls, realtime notification plus bounded polling, native timeline.
All other admission paths reserve conference capacity and fail closed on
uncertain cleanup. No live provider calls or external caller conferences.
Use the pinned, supported tagged Opus build; plain builds advertise no
conference capability, and there is no required hidden enable flag.
Scope remains standalone internal room creation: active DM/call promotion,
external WhatsApp conferencing, reinvitation of a departed seat,
large-room capacity and real-network browser acceptance are separate.

### TEL-33 — outbound attended transfer
The existing signed isolated candidate/commit protocol now also supports
an already-answered outbound WhatsApp media session. Exact source and target
device claims, original held media, live anchored consultation, current
account/contact access, durable intent, cross-transport target reservation
and signed reconciliation are checked. The original provider call ID and
media session survive transfer; no new Meta connect is sent. On proven
commit the consultation is retired and only the receiving agent owns the
outbound attempt. The unified call workspace exposes offer, accept/decline,
cancel and completion. Source hangup/resume cannot race a commit. Explicit
emergency opt-out and provider eligibility remain. Internal-only transfer
and external conference conversion are separate.

### Internal second-leg admission — 2026-12-10
Implemented same-device hold/dial and hold/answer for two internal anchored calls, including safe resume checks, two independent call cards and an explicit swap. Automated isolated database coverage validates the original source, claims, two-leg limit and cleanup. Real-browser acceptance is still required. Internal attended transfer, active two-party-to-conference conversion and external conference promotion are not included.

### Phonebook conference entry and truthful handset readiness
An idle agent can select two or three eligible internal agents from the
phonebook and start a native private-group conference. An active room host
can invite existing authorized conversation members through the phonebook.
The account's handset readiness is now derived from real local prerequisites
and an expiring provider observation. Account context approval and all
actual provider admission/ownership/consent checks remain independent.
This does not convert an active two-party call into a conference, splice a
WhatsApp leg into a conference, or constitute real-device provider UAT.

### Assignment-based external chat visibility and notification ownership
Strict Own conversations is the default and the selected Portal policy;
ordinary agents see only their assigned customer chats. Supervisors may
read all external chats, but do not receive another owner's chat alerts.
Internal conversation membership remains independent. Existing call routing
uses contact visibility; directed or team call routes to non-owners must
be qualified under the new strict policy without widening customer history
access. For unassigned contacts use automatic assignment or supervisor
assignment. Customer Portal Raven replacement is deferred to its own roadmap.

### Explicit inbound routing without customer chat access
Direct and team IVR routes, inbound transfer/redirect and accepted live
call control have an independent scoped authorization path. No contact
ownership is changed unless an existing explicit assign-on-connect action
succeeds. Non-owners see a generic routed call and cannot open customer
history. Assignment-only notification policy remains in force for chats.
Outbound transfer to a non-owner requires separate qualification; no
change to outbound preflight permission or provider consent.

### Outbound transfer to a non-owner
An accepted provider-bound outbound call may be transferred to an eligible
registered agent without granting customer chat or new-dial permission.
A completed handoff retains exact-device live authority, with ongoing
account and immutable destination checks. Real provider acceptance remains
separate from database and signed-media tests.

### Internal-only attended transfer
Qualified implementation: held anchored original leg and active private
consultation; explicit consent of both recipients; signed, held
peer-preserving splice, durable recovery and new private two-agent DM
history. Available by default when the sidecar and ledger are ready.
Control states and media admission remain independently enforced.
Active-call conference conversion and external WhatsApp conference
membership are separate remaining media orchestration work.

### Active internal call conversion
Signed, peer-preserving conversion of a held anchored internal call to a
private conference with explicit roster consent. Both existing participants
retain their media and exact device claims; additional agents join through
normal consented invitations. The call panel switches to the conference
panel without re-dialling. No external provider leg is converted by this
operation. Customer conference and handset provider qualification remain
separate.

### Same-host TURN-to-voice traffic acceptance — 2026-12-21
The managed relay intentionally denies local host destinations outside its
allocation range. On a directly addressed host, this also denied relay-only
browser connections to the separately reserved voice UDP ports. A bounded,
loopback-interface exception for the non-root coturn UID, local IPv4 address,
source relay range and exact voice range restores media without removing the
existing local-host deny or changing authentication. Administrator:
`sudo python3 tools/reconcile_local_voice_relay.py --unit duocron-onechat-voice-portal.service`
(plan), then repeat with `--apply` after checking the reserved range. Persistent
systemd pre-start rule; no media-service restart required. On Portal, the
authenticated echo probe received zero packets before, then three of three
via each UDP/TCP TURN transport after; an unrelated local UDP port remained
blocked. Actual multi-browser conference acceptance remains a separate gate.
A customer WhatsApp + agent conference is not the same as internal-only
conference conversion or held private consultation; external promotion is
still pending.

### Live synthetic three-browser conference media qualification — 2026-12-21

The live Portal media service was exercised from three independent Chromium
peer connections, relay-only ICE via the site's actual managed TURN credentials
and synthetic WebAudio tones, not customer or agent calls. All three
negotiated authenticated relay ICE/DTLS over both TURN UDP and TURN TCP runs and received decoded Opus audio
containing both other participants' distinct tones but not their own.
After a receiver playout drain interval, hold isolated the third source and
resume restored all three. No call ledger or provider message was created.
The synthetic random media room was closed in a finally block.

Repeat explicitly in an idle window using the bench Python with Playwright
and an existing Chromium binary:
`python tools/probe_live_conference.py --site SITE --sites-path /path/to/sites --chromium /path/to/chromium --transport udp --confirm-live-probe`.

This qualifies the same-host relay / signed conference media path, not the
authenticated multi-agent application UI on distinct devices, nor external
customer conference promotion (TEL-18).
