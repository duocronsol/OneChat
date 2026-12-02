# IVR and conversation actions development

Approved scope: complete WhatsApp calling and IVR functionality plus configurable conversation actions. Keep the existing chatbot builder and other OneChat features unchanged.

Base: OneChat version-1 at 7c68fdf1e2115c434377897f1015c4b1117f8e14.
Reference: Whatomate main at f341507fcbdcd79502e596f06f97d394df29a3ef.
Both AGPL-3.0. The B02 media primitives adapt Whatomate WebRTC/DTMF code with source attribution and upstream license in services/voice/.

| Batch | Deliverable | Acceptance gate | Status |
|---|---|---|---|
| V01 | Architecture and IVR graph contract | Validated typed graph; unit tests; no production behavior change | IVR definition persistence, draft validation and publish API implemented; real Frappe test pending |
| V02 | Voice media service adapter | Pion session interfaces; isolate state; authenticated service contract | Signed runnable Go service; bidirectional RTP and staged Opus prompt playback loopback passed; live Meta/NAT/TURN pending |
| V03 | Calling webhook/signaling | Account-level HMAC, idempotency, fast acknowledgement, feature flag; messaging regressions | Account-gated dispatch and staged pre-accept/accept with frozen published flow; mocked tests passed; real webhook latency and DB tests pending |
| V04 | Inbound browser calling | Real bidirectional WhatsApp audio; incoming ring; answer and hangup | Page-local browser softphone, direct/queued answers and global incoming notice implemented; live browser/Meta UAT pending |
| V05 | Native IVR designer | Shared visual conventions; 8 core voice nodes; draft/publish/version validation | Separate Vue Flow canvas and inspector implemented; browser UAT pending |
| V06 | IVR runtime | Greetings, audio/TTS, DTMF menu and gather, callbacks, timing, goto, hangup | Published IVR runner integrated with bounded Opus prompts, optional local TTS, DTMF menus/gather, retries, timing, flow jumps and team/no-answer handoff; local RTP and mocked runner tests passed; live Meta speech/DTMF and verified callbacks pending |
| V07 | Team queues/transfers | Available agent, sticky route, rotation, hold/resume and no-answer fallback | Scoped team queues, blind transfer, agent claims, expiry and notification implemented; mocked permission/transfer checks passed; automatic ringing/rotation, hold music and live media transfer tests pending |
| V08 | Chat-to-call | Native voice_call CTA; reuse verified project/team context; no duplicate inbox | Planned |
| V09 | Logs/recordings | Unified history, IVR path, missed call, private recording consent and retention | Call ledger, history, first agent handoff and IVR node-type trace; missed/abandoned cleanup; recording, consent and retention still pending |
| V10 | Outbound calling | Permission and geography eligibility checks; no unsupported calls | Planned |
| A01 | Safe custom action backend | Registry, role and contact/document authorization, typed inputs, audit | Allowlisted handlers, per-action roles, contact scope, validation and request audit implemented; real Frappe permissions/transaction tests pending |
| A02 | Action administration + inbox UI | Configure enabled actions; native menu, forms, validation and feedback | Native conversation action dialog and admin configuration implemented; browser UAT pending |
| A03 | ERPNext actions | Permissioned ticket/task/meeting and existing record actions; duplicate protection | Six allowlisted actions implemented (internal conversation note, ticket lookup/create/status/priority/internal note); other ERPNext document actions pending |
| H01 | Helpdesk local integration and customer ticket panel | Registry, explicit ERPNext/HD Customer mapping, permission-filtered pagination, UI and disconnect tests | Initial implementation and mocked unit tests passed; full runtime tests pending |
| H02 | Helpdesk conversation actions | Permission-checked creation, linking, status and reply actions | Customer-scoped ticket creation, status, priority and internal-note actions implemented; replies and linking pending; real Helpdesk test pending |
| R01 | Staging and release | Unit/integration/browser tests, real Meta inbound UAT, network and security checks, rollback | Full isolated Vite build and Go binary build passed; real Frappe schema/concurrency, browser microphone, Meta eligibility and staged UAT pending |

Release gates: no modification of live Portal in this branch until authorized; test with isolated account/site first. Verify number-specific calling eligibility, WebRTC NAT/UDP/TURN, consent and storage, and source license obligations. No claim of live calling until real two-way audio is verified.

## Evidence — 2026-12-02

- IVR graph validator: commit 75d8d26e48a7878348444c264f24c40a437b274f. Tests: 12753db2fe7d3ea26754795215ad9404a8f0034b.
- Custom action typed input contract: e2267c217f8b3bc0962c1649a4f48d6ec4508616. Tests: 19dd25789fc18d596bbe08e1194c654e4c7b7cda.
- Isolated Python unittest run: 18 passed (12 graph, 6 actions). All four tested source/test file Git blob hashes matched remote branch. This is not Frappe integration or voice media UAT.
- No active webhook changes, calling provider integration, IVR UI, action menu, or Portal deployment yet. No production data modified. Next: Frappe persisted IVR drafts/publish validation and authenticated voice-service boundary; custom-action configuration, permission-checked execution and audit.
- GitHub Issues is disabled on the fork; this document is the canonical batch tracker until enabled.

## Helpdesk addition — 2026-12-02

- Local read-only ticket endpoint: 21c2cbfc0da4621b7cddc62146d5dec740505ca3. Native panel: 50097c73d00cd0ee566b24d673327857496c0473. Registered in hooks and mounted in ContactPanel. Existing enable/disable semantics apply (installed integrations are enabled by default). Requires explicit HD Customer.erpnext_customer link and agent permissions; no fallback based on customer name. Pagination is 20 tickets per page. No Portal deployment or Frappe/frontend runtime tests yet. Validate against installed Helpdesk schema, account scope, customer links and roles before release. Create/update/reply actions remain pending.

- Helpdesk tests: d86c2b97996691ff255c2c1f4467a7908e73e723. Isolated execution of branch source on Pilot in a temporary directory with mocked Frappe: 23/23 unit tests passed (12 graph, 6 actions, 5 Helpdesk). Job job_01M8VMB6S40011ET9S66FCBWFK. No live bench or database changes. Browser build, real permissions/records and integration UAT remain pending. User requests incremental PR merges without manual review; full manual UAT at completion.

## B02 development increment — 2026-12-02

Branch feature/ivr-runtime-actions-b02, based on merge 882f954fdc7c092d8af81beea5acc76e20d29ddd. Ten existing milestone rows advanced (not ten end-to-end releases). Implemented: bounded IVR interpreter and publication configuration, draft/publish DocType and API, separate visual editor, Pion media peer and DTMF foundation, account-scoped calling payload/signature and service envelope, call state/queue ordering, configurable conversation action registry and log, action administration and agent dialogs, Helpdesk ticket status and creation. New actions disabled until configured. No change to existing chatbot builder or live messaging webhook. No deployment.

- Python isolated unit suite: 44/44 passed from cloned branch (job job_01M8VNRFBN001HX063GAB4B0SN), using mocked Frappe for Helpdesk and custom actions, plus compileall. No database, Frappe integration or browser UAT claim.
- First Go test run from commit d80175448812cb4f96963749586865ccb9cb2d30: all 3 tests printed PASS, including Pion offer/answer ICE loopback and DTMF de-duplication. Overall SSH job reported exit 1 after output; lockfiles captured from its go mod tidy. Repeat locked-dependency test from e48de446114a41f7b07eae21cf3a8bb1c6813b7b completed successfully, exit 0: 3/3 passed (job job_01M8VNQX3P0027N6Z7MF4H4PYR).
- Frontend build started from 0584e766688df32975633085061fb939a4e0dc0d. Dependency fetch retried and installed; Vite transformed all 2,648 modules, then the isolated SSH job timed out during final production bundling (job job_01M8VNJHY8005X780N0JNZ0N76, exit 143). This is not a successful full frontend build. No source changes to frontend after that commit; no frontend compile error was reported before timeout. Full build, Frappe schema migration and browser UAT remain release gates.
- Real Meta inbound calling, running Go service, media bridge, browser microphone, IVR playback and DTMF integration, call queues/transfers/recording/history remain unfinished. No Meta calling eligibility verified. No user manual testing requested at this stage.

- PR #2: https://github.com/duocronsol/OneChat/pull/2. Merge permitted by user for incremental development; no deployment until release gates pass. Ticket creation uses an authorized mapped HD Customer and its primary Contact with a valid email. The current editor stores one published snapshot with a revision counter; historical immutable published versions are not implemented yet.

## B03 development increment — 2026-12-02

Branch feature/voice-service-b03 based on merge f31effdd353e9332b818226f8550e14db52031da. Twelve implementation increments: (1) runnable Go service, (2) HMAC and replay controls, (3) scoped session lifecycle/capacity/TTL, (4) bidirectional RTP bridge and DTMF capture, (5) persistent call ledger, (6) account-gated webhook and SDP preparation, (7) serialized agent claims and authorized controls, (8) page-local browser softphone, (9) conversation call history, (10) missed/abandoned cleanup and heartbeat, (11) Helpdesk status/priority/internal-note actions, (12) staging runbook and release checks. These are implementation increments, not twelve end-to-end milestone closures.

### Evidence
- Go build and test, exact source at 74aa494f8b0713b59d88ce7d1340860050b118c1, job job_01M8VQ2NHV002C42BP0EJY73Q8, exit 0. Seven tests passed, including authenticated two-way RTP through two local Pion peers, replay protection, site scoping, session expiry and RTP continuity. The command also compiled cmd/onechat-voice. No actual Meta or browser call.
- Python regression suite: 55/55 passed, job job_01M8VQG2RW00FJQXZCCN7KRPVM, exit 0. Mocked Frappe tests cover strict account/contact identity, signature rejection, duplicate offer handling, ownership, Helpdesk write gates, status validation and escaped internal notes. Initial newline test failed and was fixed at ce5b02a4f3f9de370d96a3145b8553ef202c00ba before rerun. Compileall passed. Not a real Frappe DB/DocType migration test.
- Full isolated Vite frontend production build from 10d55289aca34f817b19e279a4b3adb721c5883e, job job_01M8VQ8WBN00QPSGBZKW1DZFH0, exit 0, 2,651 modules transformed. Existing dependency peer warnings were reported; no frontend source changed after this tested commit. No live browser UAT.
- docs/VOICE_STAGING.md documents staging controls and acceptance criteria. No live Portal deployment, Meta configuration changes or installed worker changes. Voice is disabled unless both flags and a specific account allowlist are configured; existing messaging path preserved.
- Direct calling currently requires exact existing account/contact number match. Unknown callers/BSUID-only calls are not routed. No IVR playback/TTS or live IVR integration, real transfer queues, persistent global softphone, voice_call button, recording, outbound calling or short-lived browser TURN credentials in this increment. Six custom actions now available, disabled by default until configured. Helpdesk email reply deliberately not enabled; only internal note here. Real DB concurrency and Meta calling eligibility are outstanding release blockers.

## B04 development increment — 2026-12-02

Branch feature/ivr-live-runtime-b04 based on ff0a6146a200f4eca25ce5c0691615f1a9c18fee. Thirteen implementation increments: (1) trusted prerecorded prompt assets, (2) optional local TTS/Opus rendering adapter, (3) bounded paced RTP playback/cancellation, (4) ephemeral DTMF capture, (5) menu/gather retry runtime, (6) live-path staging IVR orchestration, (7) timing and frozen linked flows, (8) account-specific published flow mapping, (9) scoped team queues, (10) no-answer branch, (11) authorized blind transfer with independent queue timeout, (12) global incoming notification, (13) first handoff and sanitized node-type history. Not thirteen end-to-end milestone closures.

### Evidence
- Go: 10/10 tests passed, binary build successful at 42f200741714a02e54858553f1b090b8b43115a1; job job_01M8VQZGVS00VFT34R1VF7TVPJ, exit 0. Includes two-way local RTP and actual pre-rendered Opus test packet over authenticated Pion loopback. No live Meta call and no actual synthesized speech verified.
- Python: 69/69 isolated tests passed; job job_01M8VR4TZ9006XZR4MEWQ36MGE, exit 0. New tests cover menu branching, invalid input, no answer, budget, failed playback, snapshot, WABA/account team access, single staged accept, transfer ownership and authorization. An invalid test fixture (transfer timeout 2 vs minimum 5) was corrected at 1bac3140583dfb0f3a476dd6371add2e4bc0ac1a before passing. Mocked Frappe, not live concurrency/migration tests.
- Reproducible harness committed as tools/test_voice_isolated.py. Full isolated Vite production build from 42f200741714a02e54858553f1b090b8b43115a1 succeeded, exit 0, 2,652 modules transformed (job job_01M8VQZX3M00BK9VVBBYFD78RS). Dependency download retried and upstream peer warnings remain; no frontend source changes after tested checkout. Reproducible harness and compileall rerun passed, 69/69, job job_01M8VR6AYD00VYBDBGG2FCSM89, exit 0.
- Activation requires both existing staging flags, account allowlist, and per-account published flow map. Unknown callers/BSUID-only identities still not routed. Existing chat permissions are never weakened by queue or transfer; target agents must already be able to see the contact and account. Blind transfer only; no auto agent rotation, attended transfer, hold music, recording, call CTA, outbound call permission, persistent cross-page softphone, dynamic ERPNext project/menu lookup or Helpdesk reply added this cycle. Gather digits discarded; HTTP callbacks blocked. Fixed English local TTS optional; espeak-ng and ffmpeg were not found on Pilot execution PATH. No production deployment, migration, voice flag or Meta change.
