# Unified Inbox roadmap

User direction: all communication belongs in the native Inbox and its
standard Conversations, Unread, Assigned to me, Mentions and other views.
Calls are conversations from receipt, even when handled entirely by an IVR.
The floating softphone/incoming/active-call widget remains global.
Dedicated WhatsApp Calls is useful for history/analytics, not a parallel
operational inbox. Prefer composable call/chat/activity filters.

## Design rules

- Follow [Softphone and Inbox UX](SOFTPHONE_AND_INBOX_UX.md) (UX-01–06): persistent non-modal dialer, integrated internal/external phonebook, capability-gated outgoing calls and live controls, shared filtered Inbox with typed row icons. User direction 2026-12-04 supersedes separate internal navigation.


- Conversation-first internal collaboration: see [Internal Collaboration
  Roadmap](INTERNAL_COLLABORATION_ROADMAP.md). Native direct messages, groups
  and channels share the Inbox and typed activity timeline with external
  threads while preserving external account/contact/SLA permissions. Internal
  calls create/reuse a canonical DM or authorized group/channel before
  publication; new call members gain membership through explicit authorization.
  Expanding a private DM continues in a linked group without exposing its
  previous history. Do not represent staff as fake external contacts or
  require Raven. COL-01/02/04/06 gate public internal calling.

- Preserve OneChat Contact and existing Conversation episode/history semantics
  during migration. Introduce transport-aware participant identities and
  typed activities with durable source IDs. No fabricated OneChat Message,
  fake 24h customer message window, message receipt, bot message trigger,
  implicit phone suffix match or cross-account exposure.
- Create/attach a conversation as soon as a signed inbound offer/ring is
  recorded; known contacts use exact verified identity; unknown/opaque
  callers get an account-scoped call-only identity, reconciled only on
  verified evidence. Internal/website/Raven participants use appropriately
  scoped identities. Never reveal private directory or ERP records to guests.
- Call state remains authoritative in the call ledger; activity is a
  projection, not an independently mutable call. Show ringing, IVR, menu,
  assignment, answer, hold, transfer, conference, outcome and safe timing
  where actually recorded. No raw SDP, provider IDs, keypad data, tokens,
  prompt text or hidden recording/transcript data. Do not invent timestamps
  for historical trace steps.
- Last activity and unread semantics must be channel-neutral without
  modifying last_message/last_incoming timestamps used by Meta messaging
  policy. Existing contact/team/account/doctype visibility and hidden
  number filters remain authoritative. Assignment follows explicit flow
  actions and eligible ownership; do not silently overwrite an unrelated
  assigned conversation. Separate assignment, live media ownership and
  conversation resolution; IVR hangup does not automatically resolve work.
- Call/Chat/Active filters compose with existing standard views, label,
  search and channel filters. Correct server-side pagination/counts,
  stable source IDs and safe realtime invalidation. Prefer native Frappe
  UI components, responsive timeline cards and global floating controls.
- Do not remove existing history routes until equivalent migration and
  usability verified. Shared telephony roadmap applies to all transports.

| ID | Work package | Acceptance gate | Status |
|---|---|---|---|
| INBOX-01 | Native typed call activity and journey in contact timeline | Existing matched calls, including IVR-only and active calls, appear alongside chat without fake messages. | Pending |
| INBOX-02 | Durable conversation identity at inbound call receipt | Every verified call has a conversation, including opaque/unknown callers; no fuzzy identity merge. | Pending |
| INBOX-03 | Unified conversation activity projection | Idempotent call/message/note events, separate last activity from last message; deterministic pagination. | Pending |
| INBOX-04 | Live call journey and realtime invalidation | Persist safe ordered stage transitions, authorized updates from ringing through IVR and terminal state. | Pending |
| INBOX-05 | Unified unread and read state | Call activity participates in existing unread rules; no duplicate unread on retries; preserve message receipt semantics. | Pending |
| INBOX-06 | Flow-driven assignment and routing | Explicit assignment to agent/team on flow or handover, reconcile call ownership and contact permissions without silently stealing existing work. | Pending |
| INBOX-07 | Conversation list channel and activity filters | All, Calls, Chats, Active calls; standard unread/mine/mentions and status filters compose; accurate counts before pagination. | Pending |
| INBOX-08 | Internal and guest conversation identities | Extend same Inbox to native internal DMs/channels and website calls with participant-scoped access; optional Raven interoperability only. | Pending |
| INBOX-09 | Unified call conversation search and history | Search safe metadata and activity; retain dedicated call history as optional filtered analytics view. | Pending |
| INBOX-10 | Floating call controls and conversation navigation | Global dialer/ring popup, mute/hold/transfer/add participants; open associated thread without interrupting media. | Pending |
| INBOX-11 | Assignment and lifecycle policy | IVR-only outcomes, missed calls, resolution policy, notes/mentions, SLA and followups; distinguish call completion from conversation resolution. | Pending |
| INBOX-12 | Migration, permissions and acceptance | No lost chats, correct account visibility, bounded queries, real-device and multi-site tests; optional historical backfill without changing unread. | Pending |

Delivery priority: stabilize live calling, establish typed conversation call
activity and permission rules, then durable receipt identity, projection,
unread/assignment/list filters, and channel expansion. 12 planned packages;
do not claim full integration merely because a timeline card is present.

## Release-critical conversation visibility

[Conversation Security Roadmap](CONVERSATION_SECURITY_ROADMAP.md) SEC-01–06 defines the external team/owner/unassigned policy and private internal membership rules. Apply identical authorization to direct access, list, search, counts, media, notifications and stale client data; do not rely on presentation filters.
