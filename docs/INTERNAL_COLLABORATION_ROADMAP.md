# Conversation-first internal collaboration

User direction, 2026-12-04: direct and group calls must create or reuse the
same conversation as their participants' messages. Adding members to a call
must also add them to its conversation through a permission-checked operation.
A DM is a two-person conversation; group conversations can be channels.
OneChat should ultimately replace Raven for ordinary internal collaboration,
not require Raven as its internal messaging backend. Existing customer
communications and working IVR remain release-critical.

Status: approved product direction; design and acceptance gates only. B55–B60
extension, dialer and private two-party call-session foundations exist. No
native internal messaging, group calls or public internal signaling is
implemented by this document.

## 1. Current implementation and architectural boundary

- OneChat Contact is the external contact/account identity; OneChat Message
  is provider-oriented and its save/send lifecycle and contact permissions
  are external-specific. OneChat Conversation is a contact-linked
  service episode (open/resolved, SLA, assignment, CSAT), not a durable
  group or membership model. The native Inbox route and Thread currently
  use contact IDs. Do not coerce agents into fake WhatsApp contacts,
  use synthetic provider messages, or make a channel an open customer episode.
- B58–B60 OneChat Call Session is a private two-party call ledger using
  caller/callee, immutable extension snapshots, status and phase deadlines.
  Preserve this implementation; extend it additively with durable thread
  linkage and participant/leg records before enabling public signaling.
  Calls and conversation activities have different lifetimes.
- Introduce a durable transport-neutral logical conversation/thread ID,
  initially with an internal storage adapter and a legacy external-contact
  adapter. Proposed DocType names below are subject to schema review.
  One native Inbox, thread header, message composer, activity renderer,
  notification system and search; separate persistence and policies where
  necessary. No new standalone Raven-style app or second operational Inbox.

## 2. Conversation identity and reuse

| Kind | Identity | Resolution |
|---|---|---|
| Internal DM | Site-local canonical sorted pair of immutable registered user identities | Unique database key; reverse direction, dial pad, agent directory and new DM converge on same thread |
| Ad hoc private group | Stable group ID plus indexed canonical active member-set signature | Reuse exact member set only for eligible ad hoc groups; if multiple matches require selection; never choose by latest activity or merge histories |
| Named channel | Stable channel ID independent of member set or channel name | Call launched from a channel attaches to that channel even when only some members are invited or join |
| External | Existing verified channel/account/contact identity mapped to a logical thread | Preserve external permissions, contact history and service episodes; no external customer in an internal private thread |

Canonical signatures use versioned collision-safe serialization of sorted,
unique immutable user IDs; no phone, extension, display name or email alias
matching. Frappe site is the tenant boundary. Validate all users and
membership; reject self-DM, duplicate or disabled identities. Concurrent
DM creation must be serialized/unique; repeat requests idempotent. Private
group exact-set lookup is not a uniqueness rule for named channels, which
can legitimately have identical memberships but different purposes.
For an ad hoc call to an exact set: select an explicit authorized thread
first; otherwise reuse the unique eligible private group; if ambiguous,
show eligible matches and a create-new option, never silently merge.
For a two-person dial from the global dialer use canonical DM; from a named
channel use that channel. Do not add a second timeline card to the DM merely
because a channel call happens to involve two members.

## 3. Membership changes and call continuity

Membership, call invitation, actual media participation, call ownership and
customer assignment are independent records. A call may invite a subset of
channel members. Declining or leaving a call must not leave the channel.
Adding a registered member to a group call requires authorization to add
that member to the conversation; write membership and invitation
transactionally (or durable idempotent outbox) before releasing media
credentials. Failure to grant membership must fail the invitation closed.
Do not automatically invite all channel members or ring users without
an explicit call action. For private groups, an authorized invite adds the
user to the thread when the invitation is created, with clear UI that
membership persists after the call; declining media is not leaving chat.
Named channel membership is governed by channel policy; show confirmation
when adding a nonmember. Existing members invited to a call need no duplicate
membership record. The call leg records join/leave independently.

DM expansion is a special case: a private DM cannot simultaneously remain
a two-person canonical thread and become a multi-person channel. Preserve
the original DM and create/reuse an eligible group for the expanded roster,
link the same ongoing call to the group from the expansion point, and
navigate participants to it. Do not copy or expose the private DM history,
files, or pre-expansion call metadata to the new member. The original DM
retains only its own authorized call activity and a safe continuation marker;
the group receives the authorized continuation activity, not a fake second
call or a duplicated call ledger. Make the transition explicit before adding
the third participant. If group reuse is ambiguous, resolve it before
inviting. Existing group expansion retains that group's stable ID even if
another group has the same new membership; never merge histories.

Proposed privacy default: newly added private-group members see activity
from their join sequence forward; earlier history is not implicitly granted.
An explicitly configured channel history policy can grant older permitted
history; changing policy requires explicit authority and audit. Removed or
disabled members lose current access and future events/files/call tokens;
revocation cannot erase content already legitimately downloaded. Rejoining
does not silently restore intervening private history. Keep membership
intervals and authoritative access checks for timeline pagination, files,
search, notifications, deep links and media grants. No broad administrator
bypass through ordinary Inbox RPCs. Privileged maintenance is separately
audited. External participants never gain access to private staff threads
because an agent is added to a customer call. Staff consultation remains
private unless intentionally added to the external media leg; preserve
customer consent/provider restrictions.

## 4. Logical records and APIs

Proposed additive data model:
- Conversation Thread: kind, stable ID, internal canonical DM key or
  external adapter reference, title, visibility/history policy, owner
  where appropriate, lifecycle and latest activity sequence.
- Conversation Membership: thread/user unique current membership,
  role, notification preferences, join/revoke timestamps or sequence,
  membership interval history. Channel discoverability and joining
  separate from posting or inviting. Team membership may be an explicit
  provisioning source, never implicit access to private thread content.
- Internal Message: thread, author, client nonce, safe body, reply/source
  references, edit/delete policy; private attachments with per-access
  membership checks. No provider callbacks, external automation or
  WhatsApp 24-hour-window effects. Native reactions and mentions separately
  typed, not executable markup. Voice notes are private audio attachments.
- Typed Conversation Activity: thread, monotonic stable ordering,
  unique source event/segment key, message/call/membership type,
  safe projection and author; call ledger remains authoritative. Thread
  list preview and unread are derived from authorized activity, not
  external message counters. Call source ID + conversation segment prevents
  duplicate cards across retries and DM expansion.
- Participant Read State: per-thread/per-user last authorized sequence,
  mention and missed-call review state, mute/pin/archive; prevent reading
  one conversation or device from marking another user's history read.
- Call Session (existing) gains thread linkage and transport; call
  participants, device/session claims and call legs become separate
  child/related records with role, invitation, join and termination times.
  Conversation membership does not equal media authorization. SDP/ICE
  remain ephemeral, never timeline or ordinary DB log contents.
- Transactional service operations: get_or_create_dm, resolve_call_thread,
  create_channel/group, add/remove member, post/edit message, list/thread
  pagination, mark_read, invite participant, resolve call activity.
  All authenticated site-local server operations infer actor from session;
  no arbitrary user impersonation or trust in client-supplied membership.
  Durable uniqueness/idempotence keys, deterministic lock ordering and
  bounded pagination. After-commit realtime events carry minimal
  invalidations to eligible current users; clients fetch through ACLs.
  Check current membership again at dispatch, retrieval and device claim.

## 5. Native product design

See [Softphone and Inbox UX](SOFTPHONE_AND_INBOX_UX.md). Remove the separate internal menu; use the same list, All/Internal/External filter and typed row icons. Open includes ongoing internal threads, Unread/Mentions use member-specific state. Customer-only work filters stay scoped.


OneChat Inbox has an All conversations view with Internal and External
filters; native sidebar sections for Direct messages and Channels, optional
Favorites/pins. New message supports agent lookup and group/channel creation.
Existing standard search, unread and mentions compose with thread type.
Keep customer work filters (assignment, SLA, escalation) scoped to eligible
external threads; internal groups do not become support tickets.

Thread header: avatar(s), participant count, name/topic, call button,
details/members; add people from the member drawer or active call. Call
card appears in the same timeline from ringing (including missed/declined),
updates through connection and completion, safe participant/outcome/duration
and join/rejoin when authorized. Starting a call from the dial pad resolves
and navigates to the same conversation; no need to create a chat manually.
Use existing global softphone for audio while navigating other threads.
Mobile bottom sheets, native Frappe UI, keyboard access, dark mode, responsive
three-column layout. No placeholder functions represented as working.
Ordinary internal collaboration: rich text, files, voice notes, reply,
reactions, mentions, unread, search, channels, group calls, presence,
notifications and permissions. Threads/bookmarks/pins/mutes and channel
administration; evaluate further Raven parity based on actual Duocron use.
Optional ERP document links/actions remain permission checked. No need for
WhatsApp identity to use internal messaging or calls.

## 6. Acceptance-gated packages (COL-01–COL-16)

| ID | Scope | Acceptance gate | Status |
|---|---|---|---|
| COL-01 | Durable thread, type and external compatibility adapter | Existing customer route/history/episodes unchanged; schema additive, unique site scope | Private internal thread and stable participant identity foundation (B61–62); external logical adapter pending |
| COL-02 | Canonical DM and call conversation resolution | A-to-B/B-to-A/new message/dialer reuse same ID, concurrency and duplicate prevention; no fake provider identity | Canonical DM creation and private call linkage (B62/B67); concurrency and public dialing acceptance pending |
| COL-03 | Private groups and named channels | Stable group ID, exact member-set lookup only when appropriate, ambiguous match selection; same roster can have distinct named channels | Private groups/channels (B64), explicit DM expansion and exact-roster group reuse (B101–102); call selection/media pending |
| COL-04 | Membership and history authorization | Role/interval rules, add/remove/rejoin, permission checks on list/read/search/files, no cross-site or revoked-member data access | Current membership ACL and join-cutoff (B63/B64), scoped attachments/search (B95–100); full history intervals, disable/re-enable policy and live media revocation pending |
| COL-05 | Native internal messages and composer | Send, pagination, reply, edit/delete policy and safe formatting, no external side effects | Plain-text send, composer and history-scoped replies (B65/B70/B73); rich text/edit/delete pending |
| COL-06 | Call-to-thread linkage and typed activity | Atomic resolution/link before call publication; ringing and final activity once; missed calls visible; historical external behavior unchanged | Private DM call projection in same thread (B66–67); live signaling, group call linkage and external adapter pending |
| COL-07 | Unified native Inbox navigation and thread header | DM/Channels/Internal/External views, reusable thread/activity components, mobile and keyboard support | Native internal view and quick internal/external navigation (B70/B71); combined list/shared composer pending |
| COL-08 | Read state, mentions and notifications | Per-user unread, read cursor, scoped realtime/recovery and device push; no manual refresh or duplicate alerts | Read/unread, explicit mentions, filters, scoped invalidations/polling (B68–69/B72/B74); internal sound, unread reminders and push policy/outbox (B80–82); real-device delivery UAT pending |
| COL-09 | Attachments, voice notes, replies and reactions | Private file ACLs, validated content, revocation and accessible rendering | Replies/reactions (B73/B75), private attachment storage, scoped fetch, native file/image previews and voice-note composer (B95–99); actual browser/device UAT, expanded formats/quotas and retention pending |
| COL-10 | In-call add members and group expansion | DM-to-group continuity without leaking old DM, group membership and invite atomic, call leave separate from membership | Explicit non-call DM expansion and matching group reuse (B101–102); active-call expansion pending |
| COL-11 | Channel calls and multiparty media | Explicit subset invite, membership-gated join/rejoin, same-thread call events, revoke media and device claim on removal | Planned |
| COL-12 | Internal search, pins, mute, threads and bookmarks | Authorized results, stable pagination, per-user preferences, no hidden history leakage | Conversation title search and pin/mute (B71/B76), actual alert mute (B80–82), scoped message/caption search (B100); unified global search, threads/bookmarks pending |
| COL-13 | Channel administration and ERP collaboration | Create/join/invite/leave/archive, roles, optional team provisioning, permission-safe document links | Planned |
| COL-14 | Retention, audit and migration | Private history policies, admin actions audited, backup/rollback, no forced Raven migration or data loss | Planned |
| COL-15 | Raven replacement readiness | Inventory actual Duocron Raven use, feature/UAT gap matrix; optional authorized import plan, never uninstall or migrate without explicit go-ahead | Planned |
| COL-16 | Multi-user/security/load/device acceptance | DM/group concurrency, full membership lifecycle, notifications and two-/multi-device calls, external regressions and rollout gates | Planned |

## 7. Revised delivery order and release gates

1. COL-01/02/04 (thread identity and authorization) and COL-06 linkage
   before enabling public internal signaling/dialing (TEL-04/05/06).
   COL-03 group identities may be implemented alongside these; do not
   activate multiparty until COL-10/11 and TEL-16/17 pass.
2. COL-05/07/08 internal messages and native conversation UI alongside
   authenticated one-to-one signaling, shared capacity and media.
   First usable internal release: same DM for text/call, actual two-device
   audio, notifications, permission tests; not just backend or a disabled UI.
3. COL-03/04/09/10/11 group/channel messaging, membership, invite flow
   and conference transport with appropriate media topology.
4. COL-12–16 productivity, channel administration, security, retention,
   rollout and Raven replacement acceptance. Optional Raven interoperability
   and migration are deferred and must not become core dependencies.
5. Continue external live calling, IVR, unknown caller receipt identity,
   notifications, WhatsApp messaging and provider regression work throughout;
   no pause or destabilization of existing customer communications.

Critical tests: A calls B before chat -> one DM and ringing/final card;
B calls A -> same thread; text after call -> same thread; retry/race -> one
DM and one call projection; call A+B+C with existing eligible private group
-> reuse; two named channels with same roster -> no silent merge; channel
subset call -> same channel; adding C to A/B DM -> linked group and no
prior DM history; adding D to group -> existing group ID and authorized
membership; removing/disabled member -> denied fetch/search/file/media;
decline/missed/leave -> membership retained; external customer call ->
no private staff visibility or altered provider message window; no raw
media credentials in events. Run all on actual separate user sessions and
devices before declaring complete.

No production schema, frontend or server/media changes are needed to approve
this roadmap. No estimate or claim of full Raven parity until inventory and
acceptance tests. Existing call and notification release gates remain valid.

## Release-critical security dependency

See [Conversation Security Roadmap](CONVERSATION_SECURITY_ROADMAP.md), SEC-01–10. SEC-04/05/06/08/09 gate private collaboration and group calls; SEC-07/10 and all relevant P0 gates are mandatory for Raven replacement. B103–110 are candidate-only, B111–112 acceptance/rollout pending.


## COL-07 — Raven-style grouped inbox (user priority, 2026-12-04)

Separate Channels, Groups and Direct Messages in the unified list, using
the same conversation engine and existing membership policy. Customer
conversations remain a separate section, not a separate communication
application. Each internal section has a stable order, independent
server-side pagination, scoped search/unread/mentions/call filters,
local collapse controls, selection visibility, independent loading and
error/retry states, and a type-specific create shortcut. Pins sort
within their section. Do not use loaded-page counts as global counts.
No persistent private previews or roster data in local storage.
Acceptance: busy DMs cannot starve channel/group pages; revoked rows
and stale responses cannot reappear; keyboard/mobile and separate
ordinary-agent browser acceptance remain required.

### Unified conversation and WhatsApp replica priority — 2026-12-05
See [Unified conversation mirror roadmap](UNIFIED_CONVERSATION_MIRROR_ROADMAP.md)
UNI-01–15. Common customer/native UI and action capability, identity
separate from provider origin, consented DM sync, optional internal replica
groups, mixed groups with external participant badge, community topics.
Preserve all existing customer functions and native membership permissions;
no destructive contact/message migration, no automatic export of history,
no unsupported personal WhatsApp API. Prioritize verified endpoints with
TEL-29 and roll out capability-gated, forward-only mirroring.
