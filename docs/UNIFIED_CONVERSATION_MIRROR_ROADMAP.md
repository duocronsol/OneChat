# OneChat unified conversation experience and WhatsApp replica

User direction 2026-12-05: retain all current customer-contact features,
extend the same interaction model to native agent DM/group/channel, stop
classifying every provider contact as a customer, introduce channels as
community topics, and add opt-in two-way WhatsApp participation. This
supersedes the older separate-screen UX boundary, not existing access rules.

## Product model

Treat these as independent dimensions:
- Identity: verified agent, external contact (customer/lead/supplier/etc.
  only by explicit relationship), unclassified contact. Provider origin
  does not establish identity. A person may have multiple endpoint bindings
  and business relationships; agent status does not erase CRM links.
- Conversation: DM, group (internal or mixed), channel scoped to a community.
  Existing external contact/account conversation remains a supported legacy
  conversation adapter with its own episode/assignment and provider history.
- Transport: OneChat only, connected WhatsApp 1:1 endpoint, explicitly
  consented relay, eligible native WhatsApp replica group. Preserve Instagram
  and other existing adapters. Transport does not determine permissions.
- Activity: message, quote, media, reaction, delivery, call, assignment,
  note, label, follow-up, audit/action, membership and sync boundary events.

The canonical conversation identity and membership are independent of
delivery endpoints. One logical message has immutable ID, author, audience,
sequence and delivery projections per destination. Keep the current
OneChat Contact, OneChat Message, account-scoped history, assignment,
provider windows, send queue, flows, integrations, call records and native
OneChat Thread/Member/Activity data intact. Initially use authorized typed
adapters/read models and shared presentation, not a destructive table merge.
Maintain deep links, pagination, visibility and existing IDs.

## Shared feature parity and migration

Use a shared conversation header, action toolbar, timeline, search panel,
composer, reply/media/voice previews, quick replies, notes, labels, followups,
read/unread, status, assignment, flow selection, Assistant and integration
panel. Reuse current Frappe UI components where possible, not a second UI.
Keep provider-specific window/template, commerce and account selectors only
where supported. A visible unsupported action may explain why, never call a
legacy API with a native thread ID. Internal followup/labels/status are
separate scoped thread capabilities, not invented customer SLA or fake
OneChat Contact records. Preserve mention/typing/reaction/membership
governance, pin/mute, call context, media access and retention. Do not mirror
private notes, internal actions, hidden audit, AI output unless deliberately
sent as public content, or restricted attachment data. Permission-scoped
context/flow adapters must use typed targets, not fake customer references.
Maintain integrations and custom actions for internal/mixed conversations
when their selected entity and role allow them; existing contact actions
must continue to work unchanged. Feature parity means same affordance and
semantics where meaningful, not provider API support for every message type.

## Identity and legacy reconciliation

Reuse the planned private verified WhatsApp endpoint registry TEL-29, with
a messaging consent distinct from calling permission. Bind site, business
account/phone ID, verified provider participant and OneChat identity using
ownership proof, unique mapping and revocation; do not infer from display
name, test message, unverified profile number, or CRM email alone. Existing
User/Employee links are candidates for admin review, not authority to
export a private thread. Add an admin reconciliation preview (no mutations),
explicit confirm, conflicts quarantine, retain history and assignments,
audit, reversible association/unlink. Existing provider test contacts
remain visible and retain flows; do not automatically delete/reclassify/
merge their historical messages. Do not bypass original contact visibility
or native membership by joining the datasets. Agent endpoint messages
intended for internal relay must be explicitly correlated, not treated
as customer flow triggers; ordinary unmatched existing WhatsApp traffic
continues existing handling or explicit safe routing selection as appropriate.

## WhatsApp delivery design

Provider boundary: use official APIs only, never a personal-account login,
scraping, unofficial linked-device automation, or interception of personal
WhatsApp chats. Native group eligibility, participant cap, group invitation
and membership webhook, number/account type, content support and billing
must be confirmed for each account. Current 360dialog Groups documentation
reports OBA eligibility, max eight participants, invite-based joins, one
Cloud API business per group, not Coexistence/MSC, no calling or interactive/
commerce messages and no edit/delete. Do not assume unrestricted group
support or promise to import existing personal WhatsApp group history.
Verify approved employee-collaboration/business relay use and consent,
templates and messaging windows. See:
- https://docs.360dialog.com/docs/messaging/groups
- https://www.twilio.com/docs/whatsapp/key-concepts
- https://www.infobip.com/docs/whatsapp/message-types-and-templates

DM: sync defaults off. Authorized thread action requests sync; both agents
must explicitly consent and own verified endpoints. Either can stop. Record
enabled/disabled actor, time, revision and effective sequence in timeline.
Forward only; re-enable starts a new epoch, not a backlog export. Each
OneChat-authored public message delivers to both endpoints; WhatsApp-origin
sender already sees their own sent message, so relay only to other recipients.
A recipient sees the business number, conversation label and attributed
author; this is not a copy of their native personal DM with another agent.
Quoted reply mapping must be exact account + sender + provider message ID
+ current sync epoch + current membership. For unquoted ambiguous inbound
messages require an explicit authorized conversation picker / reply context,
never guess most recently active thread or forward to a customer. Do not
infer authority from message body tags. Avoid duplicates/echo loops.

Group: creation mode OneChat-only or WhatsApp replica, immutable in normal
conversation UI. For replica use official native group when eligible and
members have joined with matched provider roster. For unsupported accounts
explicitly offer a business-number relay after explaining different UX,
policy constraints and costs, not a secret fallback or fake native group.
Mixed group defaults to requested replica if any external participant;
actual delivery pending until all required approvals/consents, roster and
account capability are ready. Show external-participant icon and count,
mirror status, transport mode and privacy warning. Member joins/removals
require roster reconciliation and forward-only visibility; stop delivery
on drift/revocation, never silently export history. Provide audited admin
emergency suspension/opt-out even if routine group toggle is absent.
Group provider webhook events are ingest-only (no posting them back to
the same group). On 1:1 relay, per-recipient delivery states/window/billing
are visible; initial policy conservatively blocks when any required
recipient window is closed. Only legitimate approved templates for
allowed purposes; no arbitrary message content disguised as a template.
Later bounded retry/partial-delivery UX must make failures explicit.

Channels: community/topic containers with public/private/team/role/department
ACLs and existing ownership/moderator rules. Default OneChat-only. No
implicit membership from a WhatsApp group. No public/private leakage
between topics or automatic customer addition. Future optional approved
announcements bridge is a separate feature, not default group sync.

## Delivery security and reliability

Canonical event + transport delivery records, idempotency key per target,
transactional outbox, signed webhook verification, account-bound dedupe
and quote correlation; immutable source identity. Dispatch only after
fresh membership, verified binding, consent, capability, active epoch and
audience checks; serialize toggle and membership changes with enqueue,
recheck at dispatch, cancel unsent items on disable; already delivered
copies cannot be recalled and in-flight external sends may still arrive.
Revocation invalidates endpoint, tokens and pending delivery. No personal
phone number exposure in shared directory; native WhatsApp group
participants can see each other's numbers, so warn and require consent.
Status distinguishes pending verification/invite/window, sending, delivered,
read, failed, paused; never mark successful without provider confirmation.
Keep cost/recipient/rate quotas, per-account enable switch, site emergency
stop, bounded retries/dead-letter, no mirrored loops, content not in logs.
Mixed group private staff-only notes remain local. Shared content must use
an explicit audience, no private DM expansion history export.

## Acceptance-gated packages (prioritize alongside TEL-28–37)
| ID | Package | Gate / status |
|---|---|---|
| UNI-01 | Shared UX foundation and feature inventory | Shared composer frame, neutral contact heading implemented; authenticated visual parity pending |
| UNI-02 | Typed conversation adapter and common header/search | Stable IDs/routes, authorized query parity, independent cursors, current external behavior unchanged |
| UNI-03 | Common timeline, message rendering and composer tools | Replies, files, voice, reactions, quick replies, templates, notes and delivery states preserved |
| UNI-04 | Shared conversation action/automation framework | Permission/capability-based actions, published flows, AI and integrations; no fake contacts |
| UNI-05 | Native productivity parity | Labels, follow-up, assignment, status/archive, search, read state; no SLA conflation |
| UNI-06 | Verified identity and contact reconciliation | Reuse TEL-29; ownership, account scope, dry-run and reversible link, historical data unchanged |
| UNI-07 | DM mirror setting and audit epochs | Consent of both; forward-only enable/disable; private notes local; stale queued events blocked |
| UNI-08 | Delivery and webhook correlation coordinator | Durable outbox/receipts/dedupe, signed events, explicit unquoted routing selection; pure planning contract implemented |
| UNI-09 | WhatsApp 1:1 relay pilot | Provider-approved use, consent/window/template gates, quote reply, no echo/duplicate, cross-device acceptance |
| UNI-10 | Official native group adapter | Account eligibility, invitations, group ID, actual roster, member lifecycle, group limits |
| UNI-11 | Internal replica group creation | Explicit mode and permanent mirror status, preview consent, no silent fallback |
| UNI-12 | Mixed customer/agent groups | Default requested mirror, external icon, approved participant roster, private note separation |
| UNI-13 | Communities and topic channels | Membership, topic visibility, policy-governed access, migrations preserving current channel ACLs |
| UNI-14 | Mobile UX and calling integration | Reuse TEL-28–37 verified endpoints, same call history and group identity, native group calling unsupported |
| UNI-15 | Rollout, upgrade, rollback and parity certification | Fresh install/migrate, existing external UI/flows/WhatsApp regression, consent/revocation/race/load tests |

Start with common UX and verified endpoint/identity foundation in parallel
with telephony, then DM relay, native group capability and mixed groups,
followed by community organization and full parity. Feature flags default
off for all new delivery modes. Never hold existing customer fixes behind
the rewrite. Inventory external composer, Thread, ConversationActions,
followups, label, search, Flow Builder, Assistant, media and permission
capabilities before migration. Run representative end-to-end external
conversation acceptance before claiming parity.

## Current increment
Shared visual frame and send shortcut for external and native composers;
external send, template, quick reply, private note, collision and upload
handlers remain in place. Neutral contact list label replaces incorrect
blanket customer label. Pure mirror_policy.py and tests define classification,
mixed-group requested default, privacy and consent, epoch gate, native
group roster and echo protection, relay window and exact reply matching.
No new settings UI, persisted identity binding, roster, webhook mapping,
outbox, provider call or mirror activation. No existing contact or message
records changed.

### UNI-02 / UNI-06 / TEL-29 follow-up — 2026-12-05
Shared conversation header and search affordance now used by native and
external desktop/mobile views. Native Ctrl/Cmd+F, consistent active state,
channel icon and responsive toolbar; existing contact actions and underlying
search authorization preserved. This is a common presentation foundation,
not a merged search backend or full action parity.
Read-only identity_review.preview is admin-only, permission-scoped to the
contact, uses explicit User or readable Employee links, returns candidate/
conflict/unclassified, never marks provider ownership verified. Email/name
matching does not establish evidence. Shared endpoint_verification primitives
bind a high-entropy expiring challenge to site, business account, agent and
provider sender; only digest retained by the challenge object. Actual private
persistence, atomic single-use consumption, authenticated webhook, rate limits,
proof delivery, consent, revocation and registration UI remain pending.
466 standalone Python / 54 frontend tests and isolated real-schema review
checks passed; synthetic fixtures rolled back. Production build passed.
No migration, existing contact mutation, provider call or mirror activation.

### UNI-06 / TEL-29 registry and UI increment — 2026-12-05
Persistent private pending registrations and self-service Profile UI are
implemented, including separately requested message/call consent, call
preference, masked number, account scope, revision checks and withdrawal.
Contact details has an administrator-only read-only candidate review.
A pending request is NOT verified ownership or active consent; no
delivery or call routing is authorized. Verification webhook, durable
single-use proof, uniqueness, verified lifecycle and conversation consent
remain prerequisites to UNI-07 DM sync. No automatic contact merge.

### Self-service ownership proof and stable realtime experience
UNI-06 / TEL-29 now includes persisted one-time inbound proof initiated
from agent Profile. Provider signature, exact account/phone/business and
registered sender binding, expiration, replay rejection, account-serialized
ownership uniqueness and revocation are enforced. Existing inbox/flow
ingestion excludes reserved proof control messages. Ownership verification
does not authorize mobile calling or message mirroring. Real handset and
provider acceptance remain required. Shared list/timeline and call controls
now reconcile background snapshots without recurring skeletons or clearing
drafts on ordinary transient failures; explicit access revocation still
clears immediately. Keep these stable-refresh conventions for all future
conversation and call UI work.

### UNI-07 DM consent increment
Persistent DM sync requests, both participants' independent consent,
revision/epoch and forward-only timeline boundary now implemented. Consent
binds current verified endpoint revision and membership interval; either
participant may withdraw. A changed endpoint or membership invalidates
previous consent. The shared conversation menu exposes consent and pending
delivery status. No dispatch or incoming reply routing yet; UNI-08 durable
coordinator, provider eligibility and UNI-09 pilot acceptance remain gates.

### UNI-08 persistent delivery ledger increment
Private delivery records and internal coordinator primitives now implement
recipient/epoch idempotency, claim ownership, forward-only validation,
receipt progression, uncertain outcomes and exact account/recipient quote
correlation. Verified with 475 standalone Python tests and disposable
real-schema scenarios; no provider traffic. A claim rechecks consent and
cancels stale planned work. The ledger is not connected to live sending
or inbound reply ingestion. Creation-time transactional enqueue, activation
boundary (no backlog), fresh pre-dispatch checks, approved provider use,
message-window and quota gates, authenticated webhook adapter and inbound
dedupe, abandoned-claim reconciliation and race/handset testing remain
required before UNI-09. Do not interpret a stored consent as permission
to activate mirroring.

### UNI-08 transactional enqueue / signed text reply increment
The new native text creation path invokes a closed-gate transactional
enqueue hook. Existing nonce replay returns before enqueue; attachments
and earlier messages are not backfilled. Signed inbound text adapter
parses provider bytes, verifies account-specific HMAC and exact business/
phone, uses ledger quote correlation and account-scoped hashed event key,
inserts one canonical reply and plans only the other recipient. Invalid
known quotes are blocked; unrelated traffic remains unrelated. Adapter is
not connected to live webhook; transport gate is hard closed. 475 Python
tests and disposable signed-envelope, atomic rollback, deduplication,
revocation and no-echo checks passed. Provider approval/windows, activation
boundary, dispatch worker, per-event routing integration, stale claim
reconciliation, delivery UI and handset acceptance remain required.

### UNI-08 / UNI-03 four delivery preparation increments
Dormant outbound worker, signed timestamp window evidence, explicit
account allowlist, closed-gate webhook integration and permission-scoped
DM delivery indicators implemented. 478 Python, 61 frontend, isolated
signed envelope/real-schema and production build passed. Actual Graph
traffic not tested; no scheduler or active delivery. Worker requires a
durable quota reservation implementation before activation. Abandoned
claim/early receipt reconciliation, final revocation-race policy,
activation boundary and provider-approved handset pilot remain release
gates. UI labels reflect ledger states, not inferred delivery. Retain
customer workflows and silent background timeline reconciliation.

### UNI-08 reliability and UNI-05 quick reply increment
Private global communication policy stores requested pilot, allowed
accounts and daily attempt limit; deployer account allowlist remains
separate. Durable UTC-day account quota and per-delivery reservation,
explicit cancellation of planned work on consent withdrawal/new epoch,
abandoned-claim Unknown recovery, recipient/account-bound opaque callback
receipt reconciliation, admin aggregate diagnostics and bounded recovery.
Closed transport gate remains. Native text quick replies now use actual
conversation membership, shared reply library, scoped search, draft
insertion and safe placeholders; no attachments or automatic send.
480 Python, 64 frontend and six disposable database suites passed.
Provider approval, real callback acceptance, concurrency/revocation,
activation boundary and handset/visual acceptance remain required.

### UNI-05 / UNI-13 native conversation action and discovery increment
Internal member-only mark unread, copy conversation link, draft retention,
quick-reply revocation cleanup and visibility/joined-only discovery
filters implemented. Discovery does not grant history or membership.
This is navigation groundwork for UNI-13, not a community hierarchy.
480 Python / 64 frontend tests and isolated database checks passed.
Live provider mirroring, labels/assignments/follow-ups, actual community
membership and topics, and authenticated visual acceptance remain open.

### UNI-05 personal follow-up increment — 2026-12-06
Native DMs, groups and channels now share the Inbox Follow-ups navigation
through a private member-level flag, authorized filter and count. No
customer SLA, automatic reminder, assignment or provider effect. Membership
interval reset and old-schema safe fallback verified in disposable DB;
480 Python / 65 frontend checks and production build passed. Timed reminders,
labels, assignment and status/archive parity remain open.

### Delivery readiness diagnostics — 2026-12-21
The administrator can now distinguish a saved pilot request from configured
provider approval and the independent delivery runtime gate, per account,
without inspecting personal endpoint identities or message contents. The DM
panel explicitly distinguishes saved consent from active delivery. Production
dispatch and inbound reply transport remain gated: no private conversation
is sent to a provider merely by saving consent or enabling the policy.

### Account-gated text dispatch and revocation fence — 2026-12-21
Implemented bounded enqueue-after-commit, minute recovery for missed jobs and
abandoned claims, five-minute maximum age, exact account release with a
site-local activation timestamp and policy revision, fresh bilateral consent,
and last-mile locked submit. A committed claim is never replayed even on
uncertain provider outcomes. The final submit locks both participants, exact
conversation, policy, account and endpoints until the bounded HTTP request
returns. A withdrawal which commits first blocks submission; a message
already submitted cannot be recalled. Known quotes and callback receipts
remain isolated after shutdown. Unsupported attachments/private notes are
never forwarded, and ambiguous unquoted inbound is not routed to native DMs.

Deployment stays OFF unless the operator independently qualifies the provider
account and configures **all** of these site-specific entries:
- `onechat_mirror_delivery_enabled`: integer 1 (0 is emergency off)
- `onechat_mirror_approved_accounts`: exact qualified account names
- `onechat_mirror_release`: per-account object with `policy_revision` (current
  Communication Policy revision) and `not_before` (site-local timestamp
  YYYY-MM-DD HH:MM:SS). Use a NEW timestamp after each reactivation.
After activation each DM must disable its old consent and re-consent on both
endpoints. Never fabricate provider approval or backfill history. Policy
revisions suspend the current release. Provider/handset acceptance remains an
independent release requirement; test with consenting verified test endpoints.
