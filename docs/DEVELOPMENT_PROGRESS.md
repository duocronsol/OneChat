# IVR and conversation actions development

Approved scope: complete WhatsApp calling and IVR functionality plus configurable conversation actions. Keep the existing chatbot builder and other OneChat features unchanged.

Base: OneChat version-1 at 7c68fdf1e2115c434377897f1015c4b1117f8e14.
Reference: Whatomate main at f341507fcbdcd79502e596f06f97d394df29a3ef.
Both AGPL-3.0. The B02 media primitives adapt Whatomate WebRTC/DTMF code with source attribution and upstream license in services/voice/.

| Batch | Deliverable | Acceptance gate | Status |
|---|---|---|---|
| V01 | Architecture and IVR graph contract | Validated typed graph; unit tests; no production behavior change | IVR definition persistence, draft validation and publish API implemented; real Frappe test pending |
| V02 | Voice media service adapter | Pion session interfaces; isolate state; authenticated service contract | Isolated Pion peers and DTMF decoder implemented; loopback tests passed; service coordinator and bridge pending |
| V03 | Calling webhook/signaling | Account-level HMAC, idempotency, fast acknowledgement, feature flag; messaging regressions | Account-specific signature, normalized events, signed service envelope and inbound Meta API adapter implemented; live dispatch pending |
| V04 | Inbound browser calling | Real bidirectional WhatsApp audio; incoming ring; answer and hangup | Planned |
| V05 | Native IVR designer | Shared visual conventions; 8 core voice nodes; draft/publish/version validation | Separate Vue Flow canvas and inspector implemented; browser UAT pending |
| V06 | IVR runtime | Greetings, audio/TTS, DTMF menu and gather, callbacks, timing, goto, hangup | Bounded transport-independent interpreter, timing, menu outcomes and flow jumps implemented; audio/TTS/DTMF transport pending; HTTP callbacks blocked until handler registry |
| V07 | Team queues/transfers | Available agent, sticky route, rotation, hold/resume and no-answer fallback | Call lifecycle and capacity-aware preferred-agent ordering implemented; reservations, ring/transfer/hold media pending |
| V08 | Chat-to-call | Native voice_call CTA; reuse verified project/team context; no duplicate inbox | Planned |
| V09 | Logs/recordings | Unified history, IVR path, missed call, private recording consent and retention | Planned |
| V10 | Outbound calling | Permission and geography eligibility checks; no unsupported calls | Planned |
| A01 | Safe custom action backend | Registry, role and contact/document authorization, typed inputs, audit | Allowlisted handlers, per-action roles, contact scope, validation and request audit implemented; real Frappe permissions/transaction tests pending |
| A02 | Action administration + inbox UI | Configure enabled actions; native menu, forms, validation and feedback | Native conversation action dialog and admin configuration implemented; browser UAT pending |
| A03 | ERPNext actions | Permissioned ticket/task/meeting and existing record actions; duplicate protection | Internal note, Helpdesk status lookup and ticket creation implemented; project/task/meeting actions pending |
| H01 | Helpdesk local integration and customer ticket panel | Registry, explicit ERPNext/HD Customer mapping, permission-filtered pagination, UI and disconnect tests | Initial implementation and mocked unit tests passed; full runtime tests pending |
| H02 | Helpdesk conversation actions | Permission-checked creation, linking, status and reply actions | Customer-scoped status lookup and ticket creation implemented; ticket replies, linking and updates pending |
| R01 | Staging and release | Unit/integration/browser tests, real Meta inbound UAT, network and security checks, rollback | Planned |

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
