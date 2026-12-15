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
