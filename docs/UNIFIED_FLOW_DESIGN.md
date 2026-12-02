# Unified OneChat Flow design

Decision: 2026-12-02. Supersedes the separate IVR designer roadmap following
review of the native Flow Builder screenshots. One flow list, canvas, searchable
node library, inspector, recipe gallery, drafts, publishing, and versions.
Preserve the working chat automations and existing Go media service.

## B08 foundation (implemented in this branch)

- Incoming WhatsApp call trigger, Voice & IVR palette with greeting, keypad
  menu, gather, business hours, team transfer, flow jump and hangup.
- Native node ports, configuration, recipe and offline Test call panel.
- OneChat Flow graph and native version history are the authoring source.
  Compile the published voice graph into the existing bounded IVR interpreter.
  Do not run voice nodes through the generic chat engine. Mixed drafts can be
  edited but cannot publish or execute until explicit bridges are implemented.
- Account routing is opt-in via onechat_voice_unified_flows:
  exact OneChat Account document name -> exact active published OneChat Flow
  document name. Existing onechat_voice_ivr_flows remains untouched; new
  mapping takes precedence only for explicitly configured accounts. No automatic
  binding on Save or Publish. The ledger records unified_flow and root
  publication revision. Calls freeze all reachable definitions before accept.
- Legacy IVR menu is removed from navigation and old route redirects to Flows.
  Import the selected published definition or draft into a new, unsaved native
  canvas. It is not activated, copied into the database until Save, or bound to
  any account. Legacy records, revisions, routing and code remain available
  for compatibility. Some legacy transfer-success/abandoned branches require
  editing before publication because the actual runner ends at agent claim.
- Voice stats use call history, not the existing chat execution-log statistics.
  Native voice canvas hides chat-only failure/reply settings and live chat test.
  Runtime has no recording or outbound dialing additions in B08.

## Target hybrid design (not yet implemented)

The next work is not another canvas. It is an orchestration contract joining
the two runtimes. Keep the OneChat Flow native graph and published revision as
the single definition. Shared journey identity, exact account and contact,
safe typed variables, one pending continuation per journey, persisted expiry,
idempotent event transitions, and trace metadata without raw caller inputs or
SDP. Voice jobs must never wait for a chat reply. Chat sessions must never
own live media sockets. Channel compatibility must be validated along each
reachable path, not simply by the flow's first trigger. Forbid accidental
parallel handoffs and unexpected reentry.

Proposed B09 sequence:
1. Versioned journey record and explicit channel/ownership states; migration
   compatible with existing chat sessions and legacy IVRs.
2. Transactional continuation/outbox with lock, expiry, cancellation, duplicate
   event and late-event handling; freeze native graph revision and validate
   exact account/contact on each transition.
3. Chat -> Invite customer to call (existing WhatsApp native voice_call CTA,
   allowed service window, exact recipient and opt-in account). The customer
   chooses to call; do not represent an invitation as a completed call.
4. Await matching inbound call only within the authorized continuation window;
   account/contact matching is necessary but not a cryptographic correlation
   identifier. Explicit user intent, competing calls and unrelated inbound
   calls need a fail-closed policy; never silently steal an ordinary call.
5. Resume voice at the stored node with approved non-sensitive routing
   context, then queue/transfer to the team. Agent sees a bounded safe summary
   from the previous chat; existing visibility is enforced again.
6. Voice -> Continue in chat: explicit termination/handoff of live media,
   authorized message or approved template (respect WhatsApp messaging window),
   then await text or button reply with no voice worker blocked.
7. Shared logic and allowlisted read-only ERPNext/Helpdesk lookups from voice.
   Verify customer identity and record ownership; expose minimum data; do not
   speak financial, ticket or order details to unverified callers. No generic
   mutation nodes, arbitrary HTTP or arbitrary code in voice.
8. Full path-aware publish validation, mixed-channel rehearsal, unified
   execution trace, metrics and user-facing account routing settings.
9. Live staging checks: existing chat flow regression, real database
   concurrency, permission change, provider retry, duplicate call, no answer,
   message timeout, Meta consent and real browser media.

Attended transfer, outbound calling permission, recording/consent and retention,
unknown callers and full analytics remain separate media/provider workstreams.
Keep them on the roadmap; they do not justify another designer.

## Portal safety and migration

B07 deployed at ef60367. Portal's prior IVR test and account mapping must not be
removed or replaced automatically. The live voice activation flags were left
off because secure Frappe-side credential linkage could not be completed.
B08 requires additive schema sync for the new trigger option and voice ledger
link, frontend build, real Frappe checks and explicit deployment approval.
Only after a native flow is intentionally saved, validated and published should
the administrator switch the account mapping. Restore the previous mapping
to return to legacy execution. Do not enable live calling merely because the
native designer is present. Existing Meta subscription and messaging remain
unchanged.
