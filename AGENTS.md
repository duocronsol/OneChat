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

## Unified flow design decision — 2026-12-02

The user explicitly superseded the separate IVR designer approach. Reuse
the existing OneChat Flow Builder (native node library, Vue Flow canvas,
node inspector, recipes, check/test and publication/version UX). All new
voice actions belong to this same designer under Voice & IVR. Reuse the
existing chat, ERP and Helpdesk capabilities rather than duplicating their
implementations. Keep the established media sidecar and call/queue controls.

- Native OneChat Flow is the authoritative design and version source for new
  voice definitions. Compile only explicitly supported steps into the bounded
  voice runtime; unsupported mixed-channel paths must fail validation rather
  than be silently skipped. Maintain legacy IVR access and unchanged account
  routing until a validated, explicitly authorized conversion/cutover.
- Use one customer conversation across channels. A full chat-to-call or
  call-to-chat continuation must bind the verified contact, exact account,
  pinned flow version and a durable execution identity; enforce idempotency,
  timeout/cancellation and permission rechecks. A CTA invitation is not a
  completed transition or an outbound call. No arbitrary cross-customer data
  queries; customer-facing ERP/Helpdesk lookups need explicit authorization.
- Preserve native chat flow behavior and existing permissions. No live
  activation or changes to Portal mappings/credentials as part of development
  alone. Do not claim hybrid execution, deployment or live Meta verification
  until actually tested.
