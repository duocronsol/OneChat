# Agent mobile WhatsApp endpoint and device handoff

User direction 2026-12-05: an agent may prefer their own WhatsApp handset;
administrator defaults/enforcement, manual switching during a customer,
internal or group call, and parallel ringing must be supported. Prioritize
the policy and leg foundation alongside TEL-09/10/11, rather than postponing
all work until the conference release.

## Provider boundary and compatibility

The current meta.py accepts only inbound signaling actions and ledger.py
rejects business-initiated events. Existing browser internal calls use
peer-to-peer media via a relay, not a server mixer. Existing Go WhatsApp
media is a two-peer bridge. A WhatsApp handset is a new separately
authorized outbound business-call leg, not a transferable consumer account,
an additional WebRTC browser token, a PSTN number or an unofficial WhatsApp
session. Keep the customer's business call identity and the same OneChat
conversation/parent session. Never expose the agent's personal number to
customers or other agents, or ask for personal WhatsApp credentials.

Business-initiated calls require provider permission and account/region
eligibility; verify actual Meta account capability, permission lifetime,
rate/cost constraints and approved use before activation. Separate
WhatsApp-to-WhatsApp business media bridging and internal/conference-to-
WhatsApp bridging must be confirmed as permitted use; neither a generic
SIP integration nor a successful outbound call proves these uses are
supported. Do not bridge WhatsApp to PSTN. No undocumented call transfer
API, personal-account automation, or assumption of permission from
OneChat profile consent. Relevant references (reviewed 2026-12-05):
- https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/
- https://docs.360dialog.com/docs/messaging/calling/outbound-calls
- https://www.infobip.com/docs/whatsapp/whatsapp-business-calling/business-initiated-calling
- https://developer.vonage.com/en/voice/voice-api/concepts/whatsapp-business-calling

## Product behavior

Admin Settings > Calling > Mobile endpoints: master switch off by default;
default mode, optional self-service override, independent permission for
manual switch, bounded fallback delay (initial proposal 15 seconds, 5–30
seconds constrained by remaining call deadline), explicit system fallback
policy, approved outbound business account(s), per-context feature gates,
budget/quotas, consent and emergency stop. Admin may enforce system-only,
mobile-only, parallel, or system-first. No silent enabling for existing sites.

Agent Profile > Calling preferences: inherit, OneChat only, WhatsApp only,
ring both, OneChat first then WhatsApp. Register an E.164 number through
a verified ownership flow, separate explicit consent and live per-business
number provider permission. Changing number/account invalidates verification
and permission; offboarding or opt-out revokes eligibility. Private number
masked for permitted admin/owner, never in shared directory, thread activity,
push payload or generic user list. No arbitrary destination input for handoff.
Do not repurpose generic ERP employee/contact phone numbers.

In-call controls: 'Switch to my WhatsApp' and later 'Return to OneChat'.
Establish target leg privately; do not connect customer/group audio until
leg is authenticated, policy still valid and media confirmed. Original leg
remains connected until atomic commit; if target fails, times out, declines,
permission revokes or source ends, cancel target without dropping original
(where source remains live). End-call and membership revocation cancel all
pending legs. Keep mute/hold semantics, recording consent and call history.
Provide visible switching/cancel/failure state, not a fake connected label.

Parallel: reserve one agent participant, create at most one candidate per
endpoint, atomically award a single winner when accepted AND media-ready,
cancel other candidates (including late provider answers); never expose
audio to losers. Candidate acceptance alone cannot prove audio. A decline
on one endpoint is not a global decline unless explicitly chosen; explicit
cancel-all is distinct. System-first fallback does not reset the parent
deadline; timers must be bounded. DND, shifts, available agent policy and
existing cross-transport capacity apply to new incoming calls; handoff is
an endpoint substitution for an existing participant, not a second call.

## Acceptance-gated development packages

| ID | Work package | Acceptance gate | Status |
|---|---|---|---|
| TEL-28 | Endpoint preference resolution and policy | Admin precedence, overrides, opt-out, modes, fallback and manual controls fail closed | Pure policy implemented; persistence/UI pending |
| TEL-29 | Verified private mobile registration | Ownership, agent consent, provider permission/account binding, revocation, masking and access audit | Planned next |
| TEL-30 | Admin global policy and agent profile UI | Additive migration, default disabled, validated scoped configuration, role enforcement and clear readiness | Planned next |
| TEL-31 | Outbound WhatsApp adapter | Account/region and policy approval, permission lookup/request lifecycle, authenticated answer/termination webhooks, idempotency, timeout/retry limits | Provider gate; not enabled |
| TEL-32 | Durable parent/participant/candidate leg coordinator | Atomic winner, duplicate/stale event rejection, capacity ownership, reconciler, transactional outbox, losing leg teardown | Pure arbitration contract implemented; persistence pending |
| TEL-33 | Customer call device switch | Make-before-break media bridge; retain caller, owner, thread and timeline; rollback on failure | Depends on 29–32, provider approval and media UAT |
| TEL-34 | Parallel and sequential ringing | Both endpoints alert, first accepted media-ready endpoint wins, cancel loser, bounded fallback, no duplicate audio or billing leaks | Depends on 29–33 |
| TEL-35 | Internal call endpoint switch | Authorized server media anchor, no changes to peer identity/thread, safe rollback, permitted provider use | Depends on 29–34 and TEL-03/16 media work |
| TEL-36 | Conference/group participant switch | Membership checks at invite/commit/revocation, replace only one participant leg, consent and moderation intact | Depends on TEL-16–18 and 35 |
| TEL-37 | Unified settings, diagnostics and lifecycle acceptance | Permission expiry, race/timeout/load/device UAT, cost controls, installer/migration, emergency stop, rollback, unchanged WhatsApp baseline | Pending |

Delivery sequence: policy, registration and admin/profile settings; then
outbound adapter and durable leg arbitration; customer handoff and parallel
ringing first under a controlled pilot; internal/group handoff after
appropriate media anchoring and policy approval. Reuse TEL-10/11 transfer
and TEL-16 conference infrastructure; no competing call model or second
TURN service. Add live activation only after applicable provider, media,
authorization and rollback tests. If provider restrictions block a context,
keep OneChat mobile web/PWA answer as a separate potential fallback, not a
claim that native WhatsApp handoff works.

## Current increment

Pure mobile_endpoint_policy.py resolves administrator and agent preferences,
safe fallback, strict input and verified/consented/provider/bridge/context
eligibility. Pure mobile_leg_policy.py models first authenticated media-ready
winner and make-before-break commit/abort. No live RPC, profile field,
provider request, new database schema or actual ringing. A real coordinator
must persist state under locks, recheck eligibility and authorization at
claim/commit, bind each event to account/session/leg, and dispatch teardown
idempotently. The pure contracts are not evidence of live race safety.

### Shared identity verification foundation (UNI-06 / TEL-29)
Read-only explicit contact-link review and endpoint challenge primitives
implemented in collaboration.identity_review and endpoint_verification.
The same site/account/agent/sender proof will support both messaging and
calling. Existing CRM links remain unverified candidates. Persistence,
one-time transactional consumption, provider-authenticated proof, consent,
revocation and profile settings remain required before any live endpoint use.

### TEL-29 pending registration UI
Shared OneChat Agent Endpoint records and Profile panel now store private
pending requests and requested calling modes. No number is marked verified
and none of these preferences are effective for live routing. Withdrawal
clears the requested number and preferences. Actual provider proof,
permission, verified uniqueness and offboarding remain open.

### TEL-28–30 administrator policy and verified preferences
Administration > Communication policy persists requested global ringing
mode, overrides, manual handoff, fallback delay/system fallback and
requested enablement. Role/account-scoped update with revision checks.
Agent profile shows company-policy requested mode and actual effective
system-only mode. Verified agents can edit preferences without repeating
ownership proof; revision changes invalidate previous DM consent.
No outbound call permission request or call placement, no bridge or
candidate leg coordinator. The setting cannot activate live mobile
routing. TEL-31–37 provider permission, durable arbitration, media
handoff, device and policy acceptance remain open.

### Native call selection guard
Prevent duplicate directory lookups and stale DM selection from initiating
an internal call after switching conversation or losing access. This
does not activate mobile routing or satisfy outbound provider/media gates.

### Mobile TEL-31 private permission readiness (2026-12-08)
Verified agents can explicitly check the official Meta permission state
for their own registered handset and business phone. Short-lived advisory
observations are scoped to endpoint/account/policy revisions, expiry and
signed reply invalidation; admin sees bounded aggregates only. The API
does not dial or send permission requests. Agents can grant/revoke
permission from the company's WhatsApp business profile as supported by
Meta's user call permissions documentation:
https://developers.facebook.com/documentation/business-messaging/whatsapp/calling/user-call-permissions
Provider permission is distinct from consent and bridge/context approval.
The durable coordinator, media bridge and actual handoff/parallel ringing
are still pending. No live provider acceptance is claimed.

### Mobile TEL-32 persistent arbitration foundation (2026-12-08)
The private parent-scoped race journal is now implemented with serialized
selection, exact candidate identity, revision fencing of acknowledgements,
ordered isolate/activate intents, close intents and bounded offer expiry.
The existing live answer path is unchanged. This foundation is not yet a
dispatcher or a capacity reservation. Before live integration, bind provider
and system candidate callbacks to the journal, implement durable idempotent
execution with media-side fencing and confirmed isolation, integrate parent
answer leases and normal capacity, and qualify real concurrent transactions,
timeouts and actual handset media. No provider or bridge approval is inferred
from permission readiness. Manual handoff and fallback planning remain
separate work.

### Mobile TEL-33 three-peer local media prototype (2026-12-08)
A default-off media pilot now supports one inbound caller and two isolated
candidate peers. The exact journal revision and canonical effect ID gate
isolation, winner activation and ordered close. Local real RTP marker
tests passed for either winner, with no media delivered to the losing
candidate. The private signed adapter and journal-head executor validate
confirmed media status before advancing a head. The production launcher
does not expose the pilot and no live routing/worker invokes the executor.
The initial local browser-winner test timed out at ICE; repeated tests and
full suite passed. Actual WhatsApp handset media, authorization of
provider-to-provider bridging, parent lease integration, provider callback
and durable worker lifecycle, and hold/manual handoff are not yet ready.

### Mobile TEL-34 private provider coordination (2026-12-09)
The provider leg now has private durable reservation, immutable scope,
one-shot connect claim, exact callback correlation, terminal monotonicity,
candidate selection from provider plus signed media proof, fresh activation
authorization and original-scope termination/reconciliation. Signed raw
callback adapter is implemented but not installed in the live webhook
route. Separate account allowlist and provider/context gate remain off,
as does the media pilot. No provider I/O in tests. Focused mock-transport
and isolated DB tests passed; full end-to-end provider lifecycle DB
qualification and real Meta handset testing remain outstanding.
Next: integrate parent answer leases and cross-transport capacity, a durable
dispatch/cleanup worker and the signed live callback router; qualify
revocation, cancellation and late events under concurrent transactions.
Only then enable a controlled account-specific live pilot. Parallel and
fallback ringing, manual handoff, attended transfers and conferencing
remain gated.

### Mobile TEL-35 — P0 integration candidate (2026-12-09)
The direct customer-offer path now connects durable parent ownership,
authenticated browser candidates, Meta callback routing, provider leg
dispatch, ordered media effects, parent publication, browser promotion,
and dedicated-worker recovery. Parallel and browser-first delayed
ringing are coded, including authenticated decline and hard offer expiry.
The review branch is not merged or deployed.

Acceptance gates before a controlled pilot:
1. Run the complete isolated DB/worker sequence with fake provider and
   media transports (the combined test command was blocked), including
   commit/rollback, callback ordering, cancellation and competing claims.
2. Provision a dedicated onechat_voice_mobile worker queue (timeout 150s
   or more) using the deployment manager; do not share short or IVR
   workers. Verify queue health, retry and active-session recovery.
3. Obtain account-specific provider/context approval and qualify the
   exact Meta callback/permission contract and handset audio.
4. Keep onechat_mobile_runtime_pilot, onechat_mobile_dedicated_workers,
   onechat_mobile_executor_pilot, onechat_mobile_provider_customer_pilot,
   the provider customer account allowlist and ONECHAT_VOICE_MOBILE_PILOT
   disabled/unconfigured until the acceptance and change-control gates
   are satisfied. No activation on install/migrate.
5. Perform controlled browser-first, handset-first, no-answer, revoke,
   provider timeout and simultaneous endpoint tests. Preserve existing
   workline calls and IVR no-answer handling. Do not claim live readiness
   from the local WebRTC/standalone tests alone.

P1/P2 remain: strict handset-only routing qualification, active-call
make-before-break handoff, internal/external switching, attended transfer,
conference, full softphone controls and operational UX.

### P0 runtime closeout (2026-12-09)
The earlier blocked integrated database test has been replaced by actual
runtime sequences in the existing disposable DB fixture, using real ledger
keys, exact authorization and mocked external I/O. Both browser and handset
winner publication/cleanup passed. Provider preparation and arbitration now
use independent queues. Register with the dry-run-first
tools/configure_voice_queues.py --action register --mobile-workers N
helper; this registers both mobile queues, not an activation or a process
start. Host deployment must independently provision and verify dedicated
consumers. Preserve the five-second IVR release allowance and actual
signed media proof. Owner handset status/termination is available in the
existing call list and global handset card. No personal number or provider
identifier is exposed. All pilot gates stay off until real Meta/context
approval, handset and load acceptance. No P1 media switch is claimed.

### TEL-36 increment — strict handset-only direct offers (2026-12-09)
The `onechat_mobile_whatsapp_only_pilot` flag is a separate default-off gate for existing direct customer routing. A provider preflight failure grants ordinary browser fallback only when the saved policy allows it and the locked queue offer still matches the original policy/endpoint revisions. An already journaled offer uses the existing race fallback after confirmed handset closure. No worker/no preflight means the existing IVR no-answer deadline remains authoritative, not an implicit browser fallback. Requires schema migration, both dedicated queues, account/provider approval and real handset qualification before enabling. Account-scoped operational counts are available in Communication Policy settings. This does not implement manual active-call handoff, attended transfer, internal media anchoring or conference mixing.

### TEL-37 active endpoint handoff media increment (2026-12-09)
A local, private media primitive now implements both directions of make-before-break handoff. Actual local WebRTC RTP test proves the source remains the only audible endpoint during target preparation; commit switches under the same mutex as RTP forwarding, abort or expiry leaves the source audible. Exact epoch/effect checks reject stale operations. No production HTTP route invokes the prototype. The durable active-call handoff journal, exact provider-leg transition/cleanup, signed control adapter and real handset acceptance remain required. Internal/external anchoring, attended transfer and conferences remain open. No automatic enabling.

### TEL-39 signed active return candidate (2026-12-09)
Signed handoff transport is implemented and locally tested both ways. A separate default-off `onechat_mobile_active_return_pilot` site flag and `ONECHAT_VOICE_HANDOFF_PILOT` sidecar flag protect the handset-to-browser application return path. Requires existing mobile gates, manual policy and exact verified owner; never auto-enable on migration. Persist return intent before media effects, preserve source on abort, reconcile old provider terminal callbacks and publish only after exact target promotion. New schema/real-DB return acceptance was blocked; review branch stays draft. Actual browser-to-handset provider orchestration, attended transfer, internal/external switching, conference mixing and live device acceptance remain open.

### Browser-to-handset candidate follow-up
The ordinary inbound browser-to-handset candidate is implemented in the same review branch using the existing provider dispatch and exact signed media handoff. A new private move journal and independent gate protect the connected browser source. A parent with previous mobile history is deliberately excluded; multiple historical provider legs need a qualified schema rollover before repeated handoffs. This is not yet an operational release. Internal/external switching, attended transfer and conference mixing remain open.

### TEL-39 qualification update
The isolated DB blocker is resolved. A new active handoff integration fixture exercises both directions and a second move, preserving original provider identity. Rollover is bounded (four handset legs, sidecar eight handoff epochs) and denied while any earlier leg is unresolved. The exact previous sidecar origin is derived from signed ordinary status; stale provider callbacks and stale media effects cannot replace newer ownership. Full Go and focused race suites passed. These code paths remain separately default-off; live handset/Meta and browser qualification are required before activation.
