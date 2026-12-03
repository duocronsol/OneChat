# Notification and realtime reliability — release priority

User reports messages/replies visible only after manual refresh, missed
incoming calls, insufficient ringtone, duplicate plain invoice alerts,
literal HTML markup and slow invoice save. The same alert infrastructure
must serve internal and external calls/messages and unified Inbox.

## Acceptance-gated work

| ID | Scope | Acceptance |
|---|---|---|
| ALERT-01 | Realtime transport/authentication | Same-origin WebSocket-first, explicit reconnect, real authenticated browser event delivery; no origin-validation bypass |
| ALERT-02 | Missed-event recovery | Reconcile recent thread and list on reconnect/focus with bounded fallback, no destructive optimistic-message reset; measure load |
| ALERT-03 | Open-app call alerts | Repeated distinctive ringtone and persistent desktop alert while offer is eligible; stops on answer/expiry; no private caller data on desktop |
| ALERT-04 | Device readiness | Surface socket, audio unlock, OS permission, subscription expiry and browser limitations; test notification and ringtone |
| ALERT-05 | Durable authorized event feed | Server-generated source IDs, bounded cursor catch-up and dedupe for incoming chat, assignment, mentions and calls across connected/disconnected app routes; authorized recipient checks |
| ALERT-06 | Web Push enrollment | Native per-device enable/test/revoke with site-scoped VAPID management, verified subscriptions, HTTPS/secure context and service worker scope; no secrets in browser logs |
| ALERT-07 | Closed-tab push delivery | Worker-based delivery to authorized active subscriptions; generic lock-screen content by default; expired endpoint cleanup and provider error handling; no public URL fetch/SSRF from arbitrary subscription endpoints |
| ALERT-08 | Call push lifecycle | Short TTL, call expiry and eligibility recheck; click opens authenticated OneChat and revalidates offer; cancellation and multi-device dedupe; do not promise browser can ring like native telephony when OS suspends it |
| ALERT-09 | Managed deployment and diagnostics | App install/migrate/build registers versioned service worker/assets and validates Web Push dependencies, HTTPS and Socket.IO proxy/namespace; host-level config applied only by authorized deployment manager, no insecure origin rewriting |
| ALERT-10 | Cross-browser and device acceptance | Actual Chrome/Edge/Firefox/mobile supported scenarios, background/minimized/closed tabs, device sleep, permission denied and reconnect; latency and capacity evidence |
| NOTIFY-01 | Plain notification correctness | Preserve line breaks, no double provider call on history insert, normalized recipients and correct condition; B30 deployed, provider UAT pending |
| NOTIFY-02 | Async document notification dispatch | Plain notifications commit-gated B30; extend template/attachment sends while preserving event-time data/conditions and share-key semantics |
| NOTIFY-03 | Durable outbox and dispatch status | Atomic event/recipient idempotency, queue recovery, distinguish sent/failed/unknown, no automatic retry after uncertain provider acceptance; user-visible status |
| NOTIFY-04 | Notification save performance and regression | Measure document save and queue dispatch separately, no external network request inside invoice save, no duplicate sends on repeated callbacks, rollback never sends, no unwanted live customer test |

B31 begins ALERT-01–04: transport/reconnect, recent merge, open-tab ring
and explicit sound permission. Closed-tab delivery is not implemented.
A browser cannot override user-denied notification permission, OS focus/DND,
sleep or suspended background audio. Native/PWA platform capabilities
must be documented and verified. No recording or private content required.
Keep existing permission and account/team preferences intact. Test with
a synthetic recipient or authorized test account only.

## B34 addition

ALERT-11: ten-second unanswered-reply reminders, default enabled, account-specific response state independent of read receipts, scoped to eligible owner/team, grouped notifications; stop on qualifying answer, resolution, snooze or reassignment. B34 implementation open-app only; browser throttling, closed-tab push and capacity remain open. MEDIA-01: private incoming attachments and visible failure state (B34); MEDIA-02: bounded download/retry, private playback authorization and live media acceptance pending.

## B39–B42 implementation

ALERT-06 foundation: validated encrypted subscriptions, stable VAPID key, owner-only opt-in/revoke and lease/cap; B42 generic explicit background test and generated worker handler. ALERT-07/08 automatic delivery and incoming call eligibility/expiry still pending. Test accepts only fixed generic versioned payload; browser provider receipt, OS notification and mobile install behavior require live UAT. No external relay enrollment. Verify shared browser account switches and logout policy before automatic alerts; expired browser endpoints may require local unsubscribe/resubscribe. No customer content in lock-screen payloads.

## B43–B46 implementation

ALERT-07/08 initial automatic generic push for committed inbound message and answerable call offer; current policy rechecked at dispatch. Per-device explicit opt-in, short-lived push, no lock-screen customer data. Delivery ledger records accepted vs failed/unknown, recovers pending attempts and cleans expired leases. Bounded initial fanout (100 devices), shared short queue; initial enqueue loss and larger-capacity operation require further work. Explicit OneChat logout best-effort unsubscribe/revoke; other logout paths and account switch acceptance remain. ALERT-10 real browser/OS tests, latency and native-like ringing remain outstanding. Closed-tab repeated 10-second unanswered reminders not implemented; open-app reminder remains intact.
