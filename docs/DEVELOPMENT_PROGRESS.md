# IVR and conversation actions development

Approved scope: complete WhatsApp calling and IVR functionality plus configurable conversation actions. Keep the existing chatbot builder and other OneChat features unchanged.

Base: OneChat version-1 at 7c68fdf1e2115c434377897f1015c4b1117f8e14.
Reference: Whatomate main at f341507fcbdcd79502e596f06f97d394df29a3ef.
Both AGPL-3.0. No upstream voice code copied yet.

| Batch | Deliverable | Acceptance gate | Status |
|---|---|---|---|
| V01 | Architecture and IVR graph contract | Validated typed graph; unit tests; no production behavior change | Structural contract implemented and unit-tested; publish integration pending |
| V02 | Voice media service adapter | Pion session interfaces; isolate state; authenticated service contract | Planned |
| V03 | Calling webhook/signaling | Account-level HMAC, idempotency, fast acknowledgement, feature flag; messaging regressions | Planned |
| V04 | Inbound browser calling | Real bidirectional WhatsApp audio; incoming ring; answer and hangup | Planned |
| V05 | Native IVR designer | Shared visual conventions; 8 core voice nodes; draft/publish/version validation | Planned |
| V06 | IVR runtime | Greetings, audio/TTS, DTMF menu and gather, callbacks, timing, goto, hangup | Planned |
| V07 | Team queues/transfers | Available agent, sticky route, rotation, hold/resume and no-answer fallback | Planned |
| V08 | Chat-to-call | Native voice_call CTA; reuse verified project/team context; no duplicate inbox | Planned |
| V09 | Logs/recordings | Unified history, IVR path, missed call, private recording consent and retention | Planned |
| V10 | Outbound calling | Permission and geography eligibility checks; no unsupported calls | Planned |
| A01 | Safe custom action backend | Registry, role and contact/document authorization, typed inputs, audit | In progress: typed input contract implemented; registry/permissions/audit pending |
| A02 | Action administration + inbox UI | Configure enabled actions; native menu, forms, validation and feedback | Planned |
| A03 | ERPNext actions | Permissioned ticket/task/meeting and existing record actions; duplicate protection | Planned |
| H01 | Helpdesk local integration and customer ticket panel | Registry, explicit ERPNext/HD Customer mapping, permission-filtered pagination, UI and disconnect tests | Initial implementation and mocked unit tests passed; full runtime tests pending |
| H02 | Helpdesk conversation actions | Permission-checked creation, linking, status and reply actions | Planned |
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
