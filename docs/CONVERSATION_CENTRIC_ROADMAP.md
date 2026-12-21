# Conversation-centric external inbox — approved 2026-12-15

The contact is a shared identity, not a work item. A customer may have multiple
independently owned conversations on the same WhatsApp business account.
The native OneChat Conversation DocType remains the primary work item.

## P0: live calling
- [x] Route legacy direct call action through correlated invitation service.
- [x] Recover internal signaling DB preflight conflicts; make ringing listing read-only.
- [x] Expose safe invitation routing outcome in call journey.
- [ ] Live customer callback and two-agent browser/device audio acceptance, including hold, transfer, merge.

## P1: foundations (this branch)
- [x] Add independent issue subject, status metadata, owner/team, SLA/unread/snooze,
  predecessor and bot-session links. Message, note, reminder, invitation, flow
  session and action-log issue links are distinct from provider billing IDs.
- [x] Private issue creation, assignment, subject, split, resolve, projection,
  exact linked message history and owner-only alert eligibility primitives.
- [x] Exact scoped quoted reply, one active issue default, fresh issue on no active
  issue, linked new follow-up on closed issue, ambiguous hold rather than guess.
- [x] Opaque, expiring, one-use customer selector bound to account/contact/pending
  message. One choice consumes all sibling choices. Paginated selection now
  supports more than nine active issues with bounded next/previous tokens.
- [x] Read-only production migration audit and isolated legacy staging algorithm.
  Unique historical intervals are candidates, not ownership grants; unmatched
  and overlapping messages remain review records. No destructive migration.
- [x] Responsive conversation list component: independent issue rows for the
  same customer, subject/ID, status, safe preview, unread count, selection.
- [x] Pure policy tests, isolated real DB scope/routing/migration tests and
  component compilation. No production issue writers enabled.

## P1: access, preview and transport adapters (second increment)
- [x] Schema-aware Frappe list and document permission hooks for scoped
  conversations, linked messages and notes; account and exact owner checks.
- [x] Exclude managed contacts from legacy conversation list, contact detail,
  contact-scoped reader and realtime audience, including query-builder paths.
- [x] Scoped File query/controller checks, including denial to a former uploader;
  prevent new document shares and inventory existing shares/public files.
  Existing explicit DocShare entries can override Frappe controller denial;
  physical public URLs and aliases require cutover review.
- [x] Read-only scoped issue workspace list and thread API, with verified-only
  records, owner-only alert eligibility, and responsive browser page at
  /onechat/issues. Access invalidation clears displayed history and fences
  stale responses. No send or mutation controls enabled.
- [x] Paginated one-use selector and private authenticated ingress adapter:
  exact new-conversation command, ambiguous menu intent, control callbacks,
  replay denial, and exact reaction scope. Adapter has no provider effects
  and is not wired into live webhook hooks.
- [x] Real-schema direct/list/file/legacy security fixtures, 728 Python
  tests in 60 suites, 121 frontend tests and production build passed.

## P1: integration and release gates (not completed)
- [ ] Finish closing all direct/share/public-file bypasses and remaining
  attachment, export, report, search, customer-profile,
  payment, AI/CRM/helpdesk/ERP integration paths with issue-level boundaries.
  Legacy contact-wide history APIs must not remain an alternate path.
- [ ] Change inbound webhook, outbound composer, templates, reply/quote,
  reactions, private media, status receipts and delivery callbacks to persist
  and validate the immutable issue context before projecting or notifying.
- [ ] Wire the tested selector/ingress adapter into actual WhatsApp interactive
  delivery and verified callbacks; handle delayed/out-of-order responses;
  don't route a selection response to the contact's global flow.
- [ ] Native flow designer and runtime nodes: create, choose, set subject, assign,
  split, link, resolve, selector; per-issue session concurrency and cancellation.
  Existing contact bot_session must no longer serialize independent issues.
- [ ] Scope agent and native mobile push, realtime, unread/10s reminders, SLA,
  notes, mentions, audit and follow-ups to verified issue owner and current
  account authorization. Reassignment invalidates cached data.
- [ ] Complete interactive inbox integration beyond the read-only issue workspace: composer, call history,
  split/new actions, subject editor, assignment, filter, review and related
  issues UI. Preserve existing internal messaging and call workspace.
- [ ] Bind direct invitations, incoming and outgoing calls, IVR and call activity
  to the exact issue without granting unrelated history.
- [ ] Migration review UI: authorize historical ownership explicitly; preserve
  unmatched rows in restricted review, verify counts/checksums, rollback,
  run on staging copy, then cut over during maintenance.
- [ ] End-to-end browser and mobile access-denial tests, live provider acceptance,
  performance/concurrency, old endpoint and file-ID attacks, upgrade/rollback.

No ordinary agent may read another issue's content simply because both share
a contact. Admin/manager oversight does not imply alert eligibility. Do not
activate multi-issue writes while old contact-scoped readers or callbacks
can disclose those messages. This is a staged development branch, not a
configuration toggle to enable in production.

## P2
AI classification may suggest an issue but must not silently guess for
ambiguous/sensitive input. Customer Portal Raven-to-OneChat migration remains
tracked separately.

## 2026-12-17 — web P1 consolidation (branch feat/web-p1-conversation-controls-dec17)

This is a web/backend development branch based on merged PR #137
(4265cbfe31bf8931921e5e7e8bfb8fd502a6789e). Mobile sources and Portal
production configuration are not changed.

### Implemented in branch

- Native issue workspace: server search, status filter, subject/status controls,
  explicit new issue, bounded split with quote/reaction/file integrity, transfer
  and team selection, related issue link and navigation, quoted reply, owner-only
  read acknowledgement, private attachment composer, static approved templates,
  callback invitation and exact correlated call history.
- Assignment no longer rolls back when the former assignee loses issue read
  access after a transfer. Scope is revalidated under the contact lock.
- Flow builder: create issue (stores created ID), select exact issue in the same
  customer/account/assignment, subject, existing scoped assign and resolve,
  split the current incoming message, related link, return to selector. A switch
  clears previous issue context and refuses an already-running target flow.
  Flow starts take the contact lock. Return to selector uses an authenticated
  linked-message anchor without moving or replaying the original message.
- Customer choice: exact Choose conversation command, short-lived explicit
  selection preference; newer pending menus, new requests and quotes invalidate
  or suspend the previous preference. Delayed/expired callbacks remain fenced.
- Scope-aware direct resource/list guards for issue-linked flow sessions,
  execution logs, invitation records, reminders and action logs; public-file
  inventory and share guard cover these auxiliary records. Owner-only delivery
  status refresh. Legacy call episode projection refuses to guess for managed
  contacts. Direct callback native CTA binds the exact issue on correlation.
- Supervisor review page lists staged candidates and unmatched metadata.
  Approval requires explicit owner, all messages reviewed, exact snapshot and
  count, no scoped shares/public files or public attachment aliases, and no
  active legacy flow. Bounded to 500 messages per issue; larger or ambiguous
  records remain restricted. Historical data is not staged automatically.

### Release gates still open

- Full real database/schema upgrade, permission bypass and public storage alias
  inventory/reconciliation, end-to-end browser and provider acceptance.
- Broader contact/account integration paths (report/export/search/ERP, Helpdesk,
  CRM, payment, AI) and exact issue-level SLA, reminder, note/mention, audit and
  follow-up runtime surfaces need exhaustive end-to-end verification.
- Complete issue-scoped inbound non-correlated IVR and outbound call linkage,
  routing and live ownership/transfer acceptance. The native invitation path
  covers customer-initiated correlated inbound calls only; it requires an open
  reply window, eligible owner and enabled account features.
- Explicit historical staging in maintenance, ambiguous-message resolution,
  larger candidate review, reconciliation/checksums and rollback rehearsal.
  No production migration or release should be represented as complete based
  solely on mock tests or frontend compilation.

### Further web/backend P1 implementation (December 17)

- Exact-issue incoming and confirmed-response SLA clocks, split clock
  recalculation, owner-scoped unanswered alerts and follow-ups, SLA breach
  notification, and exact-issue internal notes and personal reminders.
- Browser notifications resolve to the corresponding issue and recheck current
  owner permission before alerting; former owners do not receive reminders.
- Scheduled flow resumption acquires the contact lock before the session lock,
  consistent with inbound routing.
- Pending verification: real scheduler/worker, site-local dates, concurrency,
  actual permission enforcement, historical migration, mention/audit coverage,
  and cross-integration and call-provider acceptance. No production activation.


## 2026-12-18 — issue workspace parity regression

The issue ID changes routing, not the features or permissions of the chat.
The native shared header, message bubbles and composer frame are used again;
issue-specific adapters must never fall back to the contact-wide inbox.

- Restored configured conversation actions under the original allowlist and
  target document permissions, with per-issue action audit. Supervisors can
  inspect authorized read-only actions; mutations require an active assignee.
- Restored issue-specific search, reply previews, reactions, private media,
  quick replies, call history/callback request, follow-ups, snooze, labels,
  subject/status/assignment and related issues. Customer context only reads
  ERP/Helpdesk records allowed by ordinary document permissions.
- Owner read acknowledgement is frontier checked and refreshes the combined
  Inbox list and counts; explicitly confirmed supervisor acknowledgement
  does not change ownership or permission to send. Snooze excludes reply
  reminder alerts, and issue labels/filters are independent.
- Recovered previously uncommitted native voice conversation steps and
  published exact-issue flow start/stop, call projection and chat-to-voice
  continuation work. Existing legacy threads and internal conversations
  retain their own handlers.

Remaining release gates: full browser UAT, real provider callback and audio,
all legacy contact panel capability adapters (including AI/payments and
provider-qualified outbound calling), migration inventory and historical
reconciliation, native mobile acceptance, and roadmap P2. Do not certify
full roadmap completion solely from unit tests/build.

### 2026-12-18 — Internal attachment and personal notification regression

- Internal private attachments use a separate generic download-only path for non-media formats, including Office files and archives; the existing size cap, membership/join fence, filename/encoding validation and strict voice/image previews remain. External provider-specific validators remain unchanged.
- Repeating customer message sounds require both unread and unanswered status and the current assigned owner, not merely an outstanding reply. Opening/acknowledging an issue stops the recurring chime without clearing the SLA or resolving the conversation. Realtime read events invalidate in-flight browser snapshots. Internal reminders remain member-specific.
- Existing contact conversations are unlinked legacy/contact-level work items; the inbox labels them accordingly while preserving history. Do not silently migrate or merge historical messages; new managed inbound conversations use specific issue IDs.

### Assignment provenance — 2026-12-21
New scoped assignment timeline events distinguish settings auto-assignment,
manual reassignment, inherited/split ownership, explicit flow assignment,
normal/error handover, and IVR routing. Existing records without source
remain unknown; never reconstruct an assignment reason from current settings.
No assignment rules or settings changed.
