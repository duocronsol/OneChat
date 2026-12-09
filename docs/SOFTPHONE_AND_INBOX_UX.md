# Unified softphone and conversation experience

User direction 2026-12-04. Replace the modal dial pad and separate
internal conversation destination with one native, cohesive Inbox and
global persistent softphone. Do not implement a second communications app.

## Softphone
- Floating non-modal native Frappe UI panel; compact keypad, extension
  and selected destination; one icon for phonebook; explicit close and
  minimize/restore (outside clicks never discard dial or active session).
- Open the directory as a sliding right-hand pane on desktop, same panel
  stacked/mobile pane on narrow displays. Internal tab lists registered
  agents with managed extensions, names, available/away status (do not
  confuse availability with actual online or busy). External tab lists
  permission-visible contacts, excluding verified employee/agent identities;
  search and paginate server-side. Do not infer identity by name or
  fuzzy number. Keep hidden team/account and native DocType permissions.
  Non-callable contacts remain visible and marked; no arbitrary outbound
  PSTN capability or provider fallback.
- Row selection populates dialer and shows explicit call action. Actual
  click-to-dial is capability gated per destination and transport. Internal
  requires authenticated signaling, capacity, device claims and proven
  media; external requires provider authorization, recipient consent,
  supported outbound WhatsApp capability and validated account choice.
  No outbound call API or unsupported dialing disguised as working.
- On call initiation/receipt use a shared global session panel with
  participant names/status/duration, mute, hold, hangup, blind/attended
  transfer, add participants/conference, and call a published eligible
  flow. Flow action must respect transport capabilities, published revision,
  authorization, routing, ownership and no duplicate audio. Reuse existing
  WhatsApp call controls where supported, never interrupt current media
  when minimizing or navigating. Only enable controls when supported.
  Native in-call controls and call flows require TEL gates; not implemented
  by the presentation layer alone.

## Unified Inbox
- All conversations is the operational surface. Type filter All/Internal/
  External above the same conversation list; subtle internal/group/channel
  vs WhatsApp/Instagram icons on rows. No separate Internal conversations
  menu. Old deep links remain compatible, resolve into same Inbox context.
- Existing Unread, Mentions and Open filters include eligible internal
  threads. Internal persistent DMs/groups/channels are Open by default;
  do not invent customer SLA/assignment/CSAT or resolve work merely on
  call completion. Personal archive/restore, internal labels, follow-ups
  and common status semantics need explicit implementation and tests.
  Pending/Resolved, Assigned, Overdue, external linked/label/account
  scopes remain external-specific until equivalent internal feature exists.
- Shared authorized list with stable typed route keys; preserve customer
  query, pagination, unread receipts, account and team permissions.
  Internal membership and history cutoffs remain authoritative. No fake
  contacts or messages or provider windows. Merge sorted streams without
  treating independent cursors as a single offset; no client-side cache
  of private internal rows. Full counts, unified search and common
  composer/attachment capabilities are follow-up gates.
- Clicking an internal row opens its existing native thread and composer
  in the same list/detail layout, preserving list filters and routing.
  New conversation starts from the Inbox; mobile back returns to shared
  list. Keep normal customer work actions scoped to external rows;
  no bulk assignment/status API calls on internal IDs.

| Package | Scope | Acceptance |
|---|---|---|
| UX-01 | Persistent floating dialer | Outside click doesn't close; minimize restores draft; responsive native layout |
| UX-02 | Integrated phonebook | Internal extensions/status; external visible contacts, verified internal exclusions, search/paging, no permission bypass |
| UX-03 | Cohesive Inbox | Shared list, typed filter/icons, open/unread/mentions, native thread navigation and old links |
| UX-04 | Actual click-to-dial | TEL internal signaling/media and provider-specific outbound consent/capabilities; accurate call state |
| UX-05 | Unified in-call panel | Real mute/hold/hangup/transfer/conference/flow controls, capability gating, persistent session and device UAT |
| UX-06 | Common conversation workflows | Full unified pagination/counts/search, archive/status, follow-ups, common composer and permission checks |

B77–B79 implements the UX-01–03 first increment: non-modal panel,
permission-scoped directory, shared native list and row routing,
internal Open/Unread/Mentions and activity filtering, sidebar counts.
Independent source pages are merged on the client; globally exact merged
pagination and common composer are not complete. Click-to-dial and in-call
features remain capability-gated. No outbound adapter implemented.

Prioritize UX-01–03 alongside collaboration work. UX-04/05 gate on
TEL-04–19 and COL-06/10/11. UX-06 extends COL-07/08/12/13 and INBOX.
Do not count the entire roadmap done just because the UI is redesigned.


## In-call directory and waiting offers — 2026-12-06

Retain global current-call controls while browsing internal/external
directory; no second call via ordinary keypad while active. Show own
current peer and counterpart relationship, other agents' Busy status
without exposing their private peer identities. Directed WhatsApp offers
must remain visible during an internal call and explicitly indicate
waiting, not answerable; provide a route to the queue. Later same panel
must expose redirect, hold-and-answer, swap, transfer and add-participant
actions only when the relevant server/media capability is ready. Mobile
and desktop interaction acceptance required.

### Personal queue and in-call controls increment
Directed queue fetch is independent of the general bounded list. Shared
redirect dialog is available from notice or queue page, bound to a live
authorized row; personal queue shortcut, countdown, visible hold/mute,
phonebook during either transport, and sanitized busy detail added. The
Busy gate still blocks ordinary second dialing and peer identity remains
participant scoped. No multi-leg media capability implied. Visual UAT and
real hold-and-answer/swap/transfer/conference remain open.

### Global workspace and cross-transport analytics (2026-12-09)
Existing call controllers now render in a single docked workspace with shared directory and queue shortcuts. Exact typed IDs prevent double counting the same inbound parent during a handset race. Phonebook WhatsApp contact dialing reuses the permission and invitation dialog. The new on-demand bounded analytics panel summarizes authorized finished inbound, outbound and internal calls independent of the 50-row history page. Label the 500-source-row-per-transport limit explicitly. Internal participant/history-cutoff and hidden account checks passed in a disposable DB. Real browser layout and media interaction acceptance still required; unsupported handoff, conference and attended-transfer controls remain unavailable.
