# IVR and conversation actions development

Approved scope: complete WhatsApp calling and IVR functionality plus configurable conversation actions. Keep the existing chatbot builder and other OneChat features unchanged.

Base: OneChat version-1 at 7c68fdf1e2115c434377897f1015c4b1117f8e14.
Reference: Whatomate main at f341507fcbdcd79502e596f06f97d394df29a3ef.
Both AGPL-3.0. The B02 media primitives adapt Whatomate WebRTC/DTMF code with source attribution and upstream license in services/voice/.

| Batch | Deliverable | Acceptance gate | Status |
|---|---|---|---|
| V01 | Architecture and IVR graph contract | Validated typed graph; unit tests; no production behavior change | IVR definition persistence, draft validation and publish API implemented; real Frappe test pending |
| V02 | Voice media service adapter | Pion session interfaces; isolate state; authenticated service contract | Signed Go sidecar, RTP bridge and prerecorded Opus playback tested in B04; B05 issues short-lived browser TURN credentials; real coturn/Meta connectivity pending |
| V03 | Calling webhook/signaling | Account-level HMAC, idempotency, fast acknowledgement, feature flag; messaging regressions | Account-gated dispatch and staged pre-accept/accept with frozen published flow; mocked tests passed; real webhook latency and DB tests pending |
| V04 | Inbound browser calling | Real bidirectional WhatsApp audio; incoming ring; answer and hangup | Application-root persistent browser softphone, global incoming notices, mute/hold/transfer and heartbeat cleanup implemented; real browser and Meta tests pending |
| V05 | Native IVR designer | Shared visual conventions; 8 core voice nodes; draft/publish/version validation | Separate Vue Flow canvas, inspector, immutable publication archive, restore-to-draft and offline simulation implemented; browser/Frappe UAT pending |
| V06 | IVR runtime | Greetings, audio/TTS, DTMF menu and gather, callbacks, timing, goto, hangup | Published IVR runner integrated with bounded Opus prompts, optional local TTS, DTMF menus/gather, retries, timing, flow jumps and team/no-answer handoff; local RTP and mocked runner tests passed; offline graph simulation and routing trace added in B06; live Meta speech/DTMF and verified callbacks pending |
| V07 | Team queues/transfers | Available agent, sticky route, rotation, hold/resume and no-answer fallback | Scoped team queues, blind transfers, optional 15s preferred/available-agent offers, final answer gate, expiry and notification implemented; B06 optional hold audio tested through local Pion; B07 opt-in durable answer reservations, queue deadlines, transfer loopback protection and queue workspace implemented; attended transfer and live multi-agent UAT pending |
| V08 | Chat-to-call | Native voice_call CTA; reuse verified project/team context; no duplicate inbox | Native voice_call invitation through existing message ledger, account allowlist/service window/confirmation gates and chat rendering implemented; no live CTA delivery or sticky project-context routing verified |
| V09 | Logs/recordings | Unified history, IVR path, missed call, private recording consent and retention | Call ledger, IVR node-type trace, first agent handoff, filtered/paged call history and visible-page duration/wait metrics implemented; B06 root publication provenance and authorized IVR journey added; B07 recorded handoff and transfer counts on visible-page history; consent, recording, retention and full organizational analytics pending |
| V10 | Outbound calling | Permission and geography eligibility checks; no unsupported calls | Planned |
| A01 | Safe custom action backend | Registry, role and contact/document authorization, typed inputs, audit | Allowlisted handlers, per-action roles, contact scope, validation and request audit implemented; real Frappe permissions/transaction tests pending |
| A02 | Action administration + inbox UI | Configure enabled actions; native menu, forms, validation and feedback | Native conversation action dialog and admin configuration implemented; browser UAT pending |
| A03 | ERPNext actions | Permissioned ticket/task/meeting and existing record actions; duplicate protection | Thirteen actions including project status, task read/create/update and Helpdesk actions implemented; normal permissions and mocked tests passed; meeting and other actions pending |
| H01 | Helpdesk local integration and customer ticket panel | Registry, explicit ERPNext/HD Customer mapping, permission-filtered pagination, UI and disconnect tests | Initial implementation and mocked unit tests passed; full runtime tests pending |
| H02 | Helpdesk conversation actions | Permission-checked creation, linking, status and reply actions | Customer-scoped ticket create/status/priority/internal note/link/reply implemented; reply requires explicit confirmation and queued native Helpdesk agent method; real schema and email test pending |
| R01 | Staging and release | Unit/integration/browser tests, real Meta inbound UAT, network and security checks, rollback | B04 Go and frontend builds passed; B07 Python regression (133) and frontend production build passed; unchanged B06 Go source previously passed 12 tests and binary build; real Frappe database, browser, Meta and network UAT remain release gates |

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


## B05 development increment — 2026-12-02

Branch feature/voice-workspace-b05, based on 5d8fb1af9f046295dec8afff4c3c227f4f8dd022. Twenty implementation increments (not twenty end-to-end accepted milestones):

| Increment | Deliverable | Status |
|---|---|---|
| B05.01 | Singleton browser media session | Implemented |
| B05.02 | Global expandable/minimizable softphone | Implemented |
| B05.03 | Conversation navigation during call | Implemented |
| B05.04 | Call timer, heartbeat and microphone cleanup | Implemented |
| B05.05 | Short-lived browser TURN REST credentials | Implemented |
| B05.06 | Prefer existing agent | Implemented |
| B05.07 | Timed offers and available-agent rotation | Implemented |
| B05.08 | Eligibility and final claim enforcement | Implemented |
| B05.09 | Duration and first-agent wait calculations | Implemented |
| B05.10 | Scoped paginated call history and filters | Implemented |
| B05.11 | Visible-page call metrics UI | Implemented |
| B05.12 | Linked ERPNext customer projects | Implemented |
| B05.13 | Project task listing in conversation sidebar | Implemented |
| B05.14 | View project status action | Implemented |
| B05.15 | View task status action | Implemented |
| B05.16 | Create project task action | Implemented |
| B05.17 | Update task status action | Implemented |
| B05.18 | Explicit audited ticket link and indicator | Implemented |
| B05.19 | Helpdesk reply with explicit confirmation | Implemented |
| B05.20 | Native WhatsApp voice_call invitation and bubble | Implemented |

Evidence:
- Final Python source at 46bedabed1dd293312924771e8d1473092611dfb: 82/82 tests passed; job job_01M8VS1QH0004EE7MNPDBP1WMW, exit 0. Compileall passed for changed calling, integrations and message paths. Includes 13 new tests for TURN credentials, rotation, metrics, scope, task creation, Helpdesk reply/link and CTA payload/gating. Mocked Frappe and no external messages sent.
- Earlier frontend build at 954e413b5775fc3055576301cdf7422cd39f931e succeeded, exit 0, 2655 modules transformed (job job_01M8VRPG53006HS801TT6MC2ZA). Final Vite build at 46bedabed1dd293312924771e8d1473092611dfb succeeded, exit 0, 2655 modules transformed; job job_01M8VS1JG0003TT3YK1BVAGGK5. Existing dependency peer warnings only. No frontend or Python source changes after the tested revision.
- GitHub compare confirms no Go source or dependency changes; previous 10/10 B04 Go tests and compiled sidecar still apply to unchanged source; not a fresh Go test execution in B05.
- Docs: VOICE_STAGING.md contains activation keys, migration notes and acceptance criteria. All new actions disabled by default. Calling remains gated by existing staging flags and specific account allowlist; rotation and CTA have separate opt-in account lists. No live site configuration, Meta changes, migration, deployment, customer message, call or email performed.
- Rotation uses current candidate pool and 15-second slots, not a durable reservation; slow permission/ICE negotiation may miss a slot. Existing contact/account permissions remain mandatory. Call invite uses existing message delivery pipeline; provider delivery/transaction retry behavior requires staging tests. No same-agent sticky CTA correlation. Call history metrics cover visible records of the current page only, not global KPIs. Existing contact auto-link behavior unchanged; dynamic customer-facing project/ticket lookup and unverified caller access are not enabled. Unknown callers, actual outbound permission/calling, attended transfer, hold music, recordings/consent/retention, verified dynamic menus, and real integration UAT remain outstanding.


## B06 development increment — 2026-12-02

Branch feature/ivr-revisions-hold-b06, based on B05 merge 9f9f20120be9d81261b7c11a65fa91495e183ffb. PR #6. Twenty implementation increments, not twenty independently end-to-end certified milestone releases:

| Increment | Deliverable | Status |
|---|---|---|
| B06.01 | Append-only IVR revision DocType | Implemented |
| B06.02 | Deterministic scoped revision identity and checksum validation | Implemented |
| B06.03 | Preserve the preceding published revision on republish | Implemented |
| B06.04 | Archive each new publication in the publication transaction | Implemented |
| B06.05 | Lock and compare the current publication revision before changes | Implemented |
| B06.06 | Admin-permission-filtered revision history API | Implemented |
| B06.07 | Restore an archived definition to draft without changing the live definition | Implemented |
| B06.08 | Native published revision selector and restore control | Implemented |
| B06.09 | Offline bounded IVR rehearsal engine with no call or provider side effects | Implemented |
| B06.10 | Synthetic keypad/menu path validation | Implemented |
| B06.11 | Gather retry, transfer handoff and no-answer simulation | Implemented |
| B06.12 | Timezone-aware business-hours rehearsal | Implemented |
| B06.13 | Permission-scoped linked-flow resolution and bounded flow jumps | Implemented |
| B06.14 | Native interactive simulation outcome controls | Implemented |
| B06.15 | Timing and flow-jump node tracing in the runtime | Implemented |
| B06.16 | Frozen root publication revision on the call ledger | Implemented |
| B06.17 | Authorized, sanitized IVR call-journey endpoint | Implemented |
| B06.18 | Call-history IVR journey and revision view | Implemented |
| B06.19 | Startup-only, bounded, administrator-provisioned Opus hold asset | Implemented |
| B06.20 | Continuous held-call RTP playback and cancellation on resume, transfer and close | Implemented |

Evidence at source commit 2061998f366dba0a0fa9113232a6efeb80d272e6:
- 102/102 Python isolated tests passed (20 new tests), compileall and git diff --check passed; job job_01M8VSV0W0000GPCSEQ5QKWHN9, exit 0. Mocked Frappe, not schema migration/transaction integration UAT.
- All 22 changed Git blob hashes verified identical to the local test source after fetching the branch; job job_01M8VSWGBJ00PVWVSZY8YMKDB1, exit 0.
- Go 12/12 tests and binary build succeeded on an exact fresh clone of the source commit, job job_01M8VSXCYV00WGEKRN5M381TX1, exit 0. New tests cover trusted asset loading/invalid assets and actual looped RTP delivery to a local Pion peer, with resume/transfer cancellation. The first Go run printed all tests passed and GO_CHECKS_PASS but exited 1 during cleanup (job job_01M8VSRF0E00588SBS6DMH9CC1); the clean rerun supersedes it.
- Vite full production build from a copy of the final frontend source succeeded, 2655 modules transformed, PWA generated, job job_01M8VSRCE900VJ7SYQFW7GAYGC, exit 0. Existing workbox peer dependency warnings remain. No frontend edits after the tested copy; Git blobs match the committed frontend. Not browser UAT.
- Migration adds OneChat IVR Revision and OneChat Voice Call.ivr_revision; previous publications overwritten before B06 cannot be reconstructed. The immediately preceding available snapshot is archived on the next publish, with subsequent revisions archived transactionally. No automatic bulk backfill. Offline simulation uses the captured root draft/time and currently readable linked published flows on each rehearsal request; linked flows can change between requests. It models successful input, retry exhaustion, handoff or no answer, not audio quality, actual queue latency or every media failure. Live traces store node types only, no prompts, SDP, keypad values or caller data in the trace.
- Hold audio is optional (ONECHAT_VOICE_HOLD_ASSET), only from a trusted administrator-selected local Opus asset. If absent, hold stays silent; no music is supplied by the repository. Loopback used a synthetic Opus test packet, not actual music or Meta media. No attended transfer, durable agent reservation, recording/consent/retention, outbound call permission/calling, verified customer-facing lookup, unknown-caller routing or real integration UAT completed here.
- No production deployment, migration, installed dependency changes, customer messages, live calls, or Meta configuration changes. Preserve the existing chatbot and other OneChat features. Manual UAT deferred per user direction; release gates remain.



## B07 development increment — 2026-12-02

Branch feature/voice-reservations-queues-b07, based on B06 merge 61a6e96cb7923eae1daed5bca59a06764bb4ba7e. PR #7. Twenty implementation increments (not twenty independent end-to-end milestone releases):

| Increment | Deliverable | Status |
|---|---|---|
| B07.01 | Durable answer reservation fields on call ledger | Implemented |
| B07.02 | Explicit per-account reservation opt-in | Implemented |
| B07.03 | Serialized per-agent active-call and lease capacity check | Implemented |
| B07.04 | Random per-attempt token, persisted digest, agent-bound validation | Implemented |
| B07.05 | Short lease capped by hard answer deadline | Implemented |
| B07.06 | Exclusive lease across competing agents and browser tabs | Implemented |
| B07.07 | Permission and eligibility recheck at reservation and final answer | Implemented |
| B07.08 | Token-bound cancellation and queue renotification | Implemented |
| B07.09 | Bounded expiry sweep and lease cleanup on terminal events | Implemented |
| B07.10 | Offer rotation excludes agents reserved on other calls | Implemented |
| B07.11 | Cross-tab advisory capacity and redacted reservation state in call list | Implemented |
| B07.12 | Direct-call deadline aligned with ephemeral answer TTL | Implemented |
| B07.13 | IVR queue deadline bounded by runner budget and fallback | Implemented |
| B07.14 | Slow media negotiation cannot claim an expired queue | Implemented |
| B07.15 | Blind-transfer deadline and independent expiry handling | Implemented |
| B07.16 | Authorized transfer-team choices and immediate loopback prevention | Implemented |
| B07.17 | Browser reservation before microphone negotiation, bounded/cancellable pending connection | Implemented |
| B07.18 | Pending connection countdown and global softphone state | Implemented |
| B07.19 | Visible queue wait metrics, sorting, state and team filters | Implemented |
| B07.20 | Handoff/transfer counters and visible-page call history metrics | Implemented |

Evidence at source commit 75b462218a5a58260b9d3c95e1a26d185b1e6d11:
- 133/133 isolated Python tests passed (31 new tests). Local final check job job_01M8VTX1ZR00E13BTS00PCPFEP exit 0; fresh Git archive of exact commit, compileall, and all 16 changed file blob hash comparisons succeeded in job job_01M8VTYAXN00NZ62ZF55NABQJV, exit 0. Tests use mocked Frappe and do not establish MariaDB lock behavior, real concurrent browser sessions, or Meta connectivity.
- Frontend Vite production build: 2655 modules transformed, PWA generated, FRONTEND_CHECKS_PASS, job job_01M8VTTQS200EYYXWNHA3GRM1Y, exit 0. Existing workbox peer warnings remain. Frontend source was unchanged after the build copy and matches the committed blobs.
- GitHub compare against B06 confirms no changed files under services/voice; B06's 12 Go tests and binary build apply to unchanged code. No new Go test run claimed.
- New call ledger fields require isolated Frappe migration. Reservations are opt-in through onechat_voice_reservation_accounts, require registered Available agents, and are acquired on explicit answer click, not automatically assigned by the scheduler. Timed offers remain advisory before reservation; no promise of globally fair queue dispatch. The 45-second lease does not extend IVR or direct-call deadlines. The server rechecks hard deadline after local media negotiation; provider network latency after the final check can still exceed it. Real transaction isolation, deadlock/retry behavior, browser permission delays and concurrent-agent behavior need staging UAT.
- Blind transfers have a 120-second answer deadline; no immediate return to the transferring agent while in that queue. Actual expired-call cleanup is scheduler-driven and not instantaneous. No attended or consultative transfer or automated fallback to the original agent. Prior historical handoff counts are not backfilled. Metrics cover visible loaded records, not total organizational analytics.
- No production deployment, migration, provider calls, messages or Meta configuration changes. Existing chatbot/messaging preserved. Outbound permission/calling, recording/consent/retention, verified dynamic IVR lookup, unknown-caller routing and real integration acceptance remain outstanding.


## B08 — unified authoring foundation (2026-12-02)

Replanned following the user's Portal screenshots and decision to put IVR into
the existing OneChat Flow Builder. See docs/UNIFIED_FLOW_DESIGN.md. B08 is a
foundation, not completed mixed-channel execution.

| Deliverable | Status |
|---|---|
| Native WhatsApp Call trigger and list/filter support | Implemented |
| Native Voice & IVR node library, renderer, inspector and outcome ports | Implemented |
| Native greeting, keypad menu, digit gather, hours, team transfer, jump and hangup | Implemented |
| Voice recipe and Test call panel, path highlighting | Implemented |
| Voice-specific flow settings, disabled chat-only run/stats | Implemented |
| Native graph compiler and voice-only publication gate | Implemented |
| Chat engine trigger, start, resume and simulation isolation | Implemented |
| Native published version freezing and call ledger linkage | Implemented |
| Explicit account binding, legacy route compatibility | Implemented |
| Non-destructive legacy draft/published import, old route redirect | Implemented |
| Durable cross-channel context and transitions | Pending B09 |
| Real Portal migration, authenticated browser and Meta UAT | Pending |

Evidence: 158/158 isolated Python regression tests (25 new) and git diff
--check passed, final frontend Vite/PWA build passed, job
job_01M8VWYAZQ00RG10M2NR4M4350 exit 0. Go media source unchanged. No live
deployment, account mapping changes, credential linkage, customer messages
or calls in this cycle. No automatic legacy conversion. Existing B07 Portal
deployment remains unchanged; both live calling flags were left off in the
previous deployment. The prior 30-increment continuation is reprioritized,
not represented as completed. B09 is the durable mixed-channel execution
contract and explicit consent-aware transitions.

## B09 — call invitations and durable journey attribution (2026-12-02)

Built on the canonical B08 merge 7882c605f610747c4385b45843abc1c2bfae2ff2.
This implements the first cross-channel boundary, not the complete
30-increment mixed-channel execution plan.

| Deliverable | Status |
|---|---|
| Native Invite customer to call action, Sent/Error outputs and recipe | Implemented |
| WhatsApp-only trigger validation, literal invitation configuration | Implemented |
| Explicit non-Administrator automation identity and contact/account/window checks | Implemented |
| Side-effect-free simulation and no automatic provider retry | Implemented |
| Opt-in durable invitation record, one session/node key, random CTA correlation | Implemented |
| Exact authenticated inbound offer correlation, expiry and row-locked claim | Implemented |
| Redacted origin flow/version in call journey history | Implemented |
| Archived native publication equality, native version immutability and deletion guards | Implemented |
| Durable same-graph pause/resume and voice-to-chat continuation | Pending |
| Shared variables, verified ERPNext/Helpdesk reads, agent handoff context | Pending |
| Live Portal migration and Meta/browser integration UAT | Pending |

Evidence: 186/186 isolated Python regressions (28 additional over B08),
job job_01M8VYC82H00TBHAQ972N0P0Y8 exit 0; real Frappe import check
job job_01M8VYFTX8007A9AHD2TC3CRF7 exit 0. Tests are not live provider calls
or MariaDB concurrency integration tests. Go media source unchanged.
New DocType and ledger field require migration; no site deployed in this cycle.

CTA sending remains subject to the existing voice and CTA account gates,
and attribution requires onechat_voice_correlated_invitation_accounts.
A valid provider-echoed payload is necessary for attribution: absent, invalid,
expired or mismatched payloads leave inbound routing unchanged. A successful
local send pipeline is not a delivery receipt. No claim of exactly-once
provider delivery across an ambiguous network failure or transaction rollback.
No automatic resume or routing override after claiming an invitation.

Final frontend production build and generated page/service worker checks:
job job_01M8VYFR6Z00AWC3H0ZFNGEYVE exit 0, FULL_FRONTEND_CHECKS_PASS.

## B10 — explicit voice/chat transitions (2026-12-02)

B09 deployment verified on Portal: ef60367 -> bf7026e, database backup
20261202_233426, frontend build, full site migrate and web/worker restart
(job job_01M8VYVFGY00CAM09SAV1RWE9X exit 0). Read-only verification
job job_01M8VZ6EQ600W7VRGRVXMJS8WX exit 0: invitation table and call
link exist, all five checked services active, HTTP 200, both calling
activation flags 0, maintenance mode 0.

B10 consolidates the following incremental deliverables into one
regression-tested release; these are not thirty independent deployments.

| Increment | Development | Status |
|---|---|---|
| B10.01 | Native Continue in chat terminal action | Implemented |
| B10.02 | Structural terminal-edge enforcement | Implemented |
| B10.03 | Literal bounded follow-up configuration | Implemented |
| B10.04 | Explicit account allowlist for follow-ups | Implemented |
| B10.05 | Consent prompt before request | Implemented |
| B10.06 | Bounded keypad confirmation and timeout | Implemented |
| B10.07 | Decline/invalid/no-input paths never request a message | Implemented |
| B10.08 | No raw keypad persistence or dynamic speech variables | Implemented |
| B10.09 | IVR-owned, agent-free staging under call lock | Implemented |
| B10.10 | Durable pending follow-up and expiry fields | Implemented |
| B10.11 | Commit one-attempt processing claim before external effects | Implemented |
| B10.12 | Provider termination and local media closure acknowledgement | Implemented |
| B10.13 | No interruption of an agent-owned call from stale follow-up | Implemented |
| B10.14 | Exact contact/account and automation permission recheck | Implemented |
| B10.15 | Open message window and opt-out validation | Implemented |
| B10.16 | Normal OneChat Message pipeline and provider ID acceptance check | Implemented |
| B10.17 | No automatic resend after ambiguous send | Implemented |
| B10.18 | Pending-job recovery and stale processing retirement | Implemented |
| B10.19 | Pending literal follow-up removed after completion/expiry | Implemented |
| B10.20 | Offline explicit consent simulation outcomes | Implemented |
| B10.21 | Native follow-up recipe, inspector and history outcome | Implemented |
| B10.22 | Optional published voice destination in invitation inspector | Implemented |
| B10.23 | Destination validation at publication | Implemented |
| B10.24 | Independent account routing gate plus correlation and CTA gates | Implemented |
| B10.25 | Bounded fingerprint of full reachable compiled graph | Implemented |
| B10.26 | Pin target revision, digest and automation user on invitation | Implemented |
| B10.27 | Target/linked-flow, account and contact permission checks | Implemented |
| B10.28 | Exact claimed-call, identity and expiry validation | Implemented |
| B10.29 | Revalidate snapshot and permissions before routing; normal fallback | Implemented |
| B10.30 | Record selected route only after provider accept; show in call history | Implemented |

Evidence: 218/218 isolated Python tests (32 additional over B09),
job job_01M8VZ9XAA009MGHQY7RNWJPBR exit 0; compileall and git diff --check
passed. Real Frappe import check job job_01M8VZAGF200DECF04XDNHAE8S exit 0.
Full production frontend build and generated page/PWA checks
job job_01M8VZADT300MP4BR244RKDEAT exit 0. Go source unchanged.

Follow-ups require `onechat_voice_chat_handoff_accounts`, a caller pressing
1, normal permissions and an already-open WhatsApp messaging window.
No templates or arbitrary dynamic values. The fixed English consent prompt
requires supported TTS or a corresponding pre-rendered prompt asset. A
provider timeout/ambiguous send is never retried automatically; a local
Success status with provider message ID is acceptance, not delivery.
The durable claim prevents normal duplicate attempts, not exactly-once
provider delivery under every external failure.

Selected invitation routing additionally requires
`onechat_voice_invitation_route_accounts`. The pinned digest is of the
reachable published graph set. A changed publication, linked definition,
disabled feature, expired correlation or changed automation identity/permission
uses normal account routing rather than an obsolete graph. Ordinary calls
are unaffected. This is explicit cross-flow routing and a terminal literal
follow-up, not arbitrary same-graph mixed-channel suspension/resumption.
Actual provider payload echo, TTS, browser media, real DB concurrent claim,
template fallbacks, shared variables and verified ERP/Helpdesk reads remain
integration/development work. No live provider messages/calls issued by tests.

## B11 — exclusive direct-agent IVR routing and incoming-call answer card

Portal investigation (2026-12-02): B10 was deployed at ed3d46c. Active
native flow "WhatsApp IVR welcome menu", revision 1, passed snapshot
validation. The duocron account is Connected, provider calling settings
reported ENABLED, expected app subscribed to the WABA, but no voice-call
rows existed. Both local calling flags were 0, Frappe's shared media
control secret was absent, the native account mapping was absent, and
the SDO team had no saved members. The sidecar service was active.

Restored the user's stated SDO membership for soral.apoorv@duocron.com
and configured the account-to-native-flow mapping, preserving the legacy
mapping. Job job_01M8W058X5001ZZS2JWGZCZYWT exit 0. Credential linkage
attempt was blocked; Gateway managed Parameter Store is unavailable.
Live activation flags deliberately remain off. Do not report live
calling as operational until authenticated local control and real Meta
call/DTMF/browser tests succeed. Existing exact-contact guard remains;
unknown callers cannot yet be routed.

Development:
- Native Transfer call to agent uses existing enabled agent selector,
  a bounded 5–120 second timeout, and explicit No answer / unavailable
  or fallback path. Registered agent and account/contact permissions
  are checked; unavailable target takes no-answer branch.
- Additive queue_user link on OneChat Voice Call. One named agent owns
  eligibility while queued, independent of team rotation. Recheck
  target, permission, availability, lease and capacity at answer.
  Team queues, transfers and no-answer unqueue clear the direct target.
  No automatic expansion to other users. Existing chat assignments
  and history visibility rules remain unchanged.
- Global incoming-call card shows authorized waiting call, direct/team
  distinction and Answer action, using existing singleton softphone.
  Realtime advisory notification plus six-second fallback poll. No
  guarantee of an audible ringtone or notifications outside browser.
- Offline simulator offers answered/no-answer for a direct transfer.
  Existing native and legacy team flows remain compatible.

Tests: 232/232 isolated Python regressions (14 added); job
job_01M8W0CTPR00TA02TWV848MH9P exit 0, compileall and diff check passed.
These are mocked boundaries, not live calling. Direct user targets
must already be enabled OneChat agents. Ganesh was not found among the
two current enabled Portal agents; add him through OneChat user setup
and grant appropriate account/contact visibility before selecting him.

Read-only real Portal/Frappe rehearsal from isolated source:
job job_01M8W0GFMW000Q0PE936QKRYY3 exit 0. Verified restored SDO
membership, native binding, registered personal target, synthetic
waiting/answered/no-answer states. No real call or message sent.
Production frontend/PWA build passed, job
job_01M8W0DEM100D5DTMVJJ3ZJ9WD exit 0.

## B12 — native-only routing, account calling settings and readiness

Based on B11 merge 40e5102. Portal B11 deployment completed (job
job_01M8W0N1VC00AHJWYRJ3JPZKEX exit 0); schema/service/HTTP verification
job job_01M8W0SRGE00M2YHGYPH8H16Z9 exit 0.

Thirty consolidated implementation increments (not independent deployments):

| ID | Deliverable |
|---|---|
| B12.01 | Calling tab on existing WhatsApp account editor |
| B12.02 | Native published flow selector and version display |
| B12.03 | Account activation switch and persisted status |
| B12.04 | Additive calling fields on OneChat Account |
| B12.05 | Six optional calling preferences with dependency validation |
| B12.06 | Native mapping and feature preference migration |
| B12.07 | No automatic activation during migration; preserve existing native selection |
| B12.08 | Retire old global activation flags and account allowlists |
| B12.09 | Account-level emergency-stop override |
| B12.10 | Remove legacy root fallback |
| B12.11 | Reject legacy linked jumps and snapshots |
| B12.12 | Retire legacy mutation/publication/restore API paths |
| B12.13 | Preserve historical definitions for non-destructive import |
| B12.14 | Guarded admin/account read and write permissions |
| B12.15 | Read authorization on reachable native flows |
| B12.16 | Prevent ordinary account editing from bypassing calling validation |
| B12.17 | Account revision check after network readiness probes |
| B12.18 | Live readiness-gated activation, disable without provider calls |
| B12.19 | Account and Meta signature configuration check |
| B12.20 | Authenticated synthetic media control check |
| B12.21 | Meta calling and business app subscription read checks |
| B12.22 | Calls-field verification distinguishes unknown from confirmed |
| B12.23 | Short/long worker and scheduler readiness |
| B12.24 | Per-team and direct-agent availability diagnostics |
| B12.25 | Last incoming call receipt/preparation diagnostics |
| B12.26 | Local browser microphone/WebRTC availability test |
| B12.27 | Session control refresh following save |
| B12.28 | Cleanup/terminal handling survives account disable |
| B12.29 | Install/migrate non-destructive deployment preflight |
| B12.30 | CLI infrastructure check and updated operational/design documentation |

Tests: 250/250 isolated Python regressions (18 additional over B11);
job job_01M8W1C0VZ0018EWS32GX80Y8C exit 0; compileall and diff check.
Real Frappe read-only rehearsal job job_01M8W17WXJ00T9K2YN2AG1KMXN exit 0:
Portal native welcome menu v2, Cloudy team and direct agent targets healthy,
Meta calling, business app subscription, scheduler and short/long workers
healthy; media authentication blocked, field-level webhook and incoming
call evidence unverified. No real calls/messages or Meta mutations.
Prior frontend build job job_01M8W1688W00EYAQDDR88FN8XA exit 0.
Final frontend build after adding microphone test is checked before merge.

Limitations: privileged host installation/credential provisioning remains
outstanding; auto install/migrate currently performs DB setup and reports
infrastructure readiness, not root installation. Existing media service
secret linkage remains blocked. No live activation, first-time caller
registration or arbitrary mixed-channel continuation in this cycle.
Final production frontend/PWA build (including microphone test):
job job_01M8W1ENB500760JY1Z6MVKAR4 exit 0,
FINAL_FRONTEND_CHECKS_PASS. The preceding isolated npm-path attempt
failed before build; rerun used checksum-verified Node 22.16.0.


## B13 — precise media readiness diagnostics (2026-12-03)

First increment of the requested 60-batch continuation, not 60 completed
batches. Portal regular bench verified at B12 merge 1f62741 (job
job_01M8WT975W00349QDFQ3TEH2HN). Read-only preflight
job_01M8WTAXRJ00TVBX76SCAJ5YMP: calling schema present, actual
duocron-onechat-voice-portal service active, local media configuration
and authentication false, emergency stop false. Endpoint exists but
shared authentication is missing (job job_01M8WT9X9200Z3DY0P4E70QA52).

Implemented fixed, redacted diagnostic states for missing endpoint,
missing shared authentication, offline unchecked control, failed signed
control and successful signed control (not live audio). Settings and
deployment CLI share the same configuration classification; offline and
incomplete configuration never invoke the service. No activation policy
relaxation, credential changes or provider actions.

Evidence: exact source commit d1d5e605d3527ea746c20ed3e69722d50364a3f5
from a fresh isolated clone on Pilot: 254/254 mocked regression tests
(4 new), compileall and diff check passed, job
job_01M8WTCKMF00N46AWPAY1M1NQV exit 0. Frontend/Go/schema unchanged.
Privileged shared-secret provisioning, live calls-field verification,
unknown-caller policy and real audio/DTMF/agent UAT remain open.
GitHub Issues disabled; tracker remains canonical.


## B14 — independent OneChat platform and managed service adoption (2026-12-03)

User confirms OneChat as sole platform; Whatomate was an evaluation only.
Pilot inventory jobs job_01M8WVCN5H0056PPDBZTWF8R0T and
job_01M8WVDAW5006F436JJVJB5T3N exit 0: no named Whatomate systemd unit,
process, Docker container/compose project or scoped app directory found.
No removal required from identified runtime; other workloads untouched.
OneChat voice service is a distinct executable at
/opt/duocron/onechat-voice/bin/onechat-voice and repository Go module is
github.com/duocronsol/OneChat/services/voice. Go not on ordinary execution
PATH; existing executable runs without the compiler. Retain attribution.

Implemented privileged deployment reconciliation for existing loopback
service, dry-run by default, immutable working configuration, exact
site identity, private environment file validation, privilege drop,
private backup and atomic missing-only site configuration update.
No provider actions or credential output. Tests at
201762451d9c7d1ad5f5065dad17b4d808305c91: 11 deployment tests and
254 isolated voice/action regressions passed, job
job_01M8WVHQ9X00ASQBGJA0A42RXT exit 0.

Portal infrastructure remediation: dry-run returned missing_configuration
(job job_01M8WVJAMS00KA8NQJG5DP1HCE exit 0), apply returned configured
(job job_01M8WVJRN4008D0B3JTWY117HW exit 0). Real Frappe CLI signed
control verification job job_01M8WVK66300DGB710NTK29P8Q exit 0:
schema=true, media_configured=true, media_configuration=configured,
media_authenticated=true, emergency_stop=false; four services active;
Portal HTTP 200. Existing service key was preserved; account activation,
Meta settings and provider subscriptions were not changed. No call or
message sent. B13 missing shared authentication blocker is resolved
for existing Portal service. Full fresh-host install/build/version
management, multi-site provisioning, automatic deployment integration,
TTS/TURN/network validation, unknown-caller routing and live UAT remain
open. This is one additional development batch, not completion of the
60-batch request.


## B15 — native incoming trigger routing and onboarding (2026-12-03)

User decision: no mandatory base IVR selection; discover published active
native triggers; retain all native flow functionality as the long-term
goal; use native onboarding and Meta dashboard navigation. Implemented
automatic account-scoped trigger resolution (exact account outranks global,
equal highest priority conflict blocks, linked-only flows excluded from
automatic entry), native trigger inspector, account route status instead
of a selector, old account mapping retained but ignored, readiness-gated
activation, safe Meta dashboard links and reuse of credential setup.
Added optional native onboarding tours and evidence-driven milestones for
activation and prepared/accepted inbound receipt. No manual completion
of these technical milestones.

Evidence: isolated source 61eac7dafe0e414630612208d0808efbcadb18ca:
258 voice/action regressions plus 11 deployment tests passed, compileall
and diff check passed (job job_01M8WW6JC4001TH00DBQYMC7SV exit 0).
Isolated production Vite/PWA build, generated page and service-worker
checks passed (job job_01M8WW7VD400TDZB4SF9PYQ4VT exit 0).
Real read-only Portal readiness rehearsal against isolated source
(job job_01M8WW8XD500VR4B8V727FK8J1 exit 0): duocron account already
enabled, automatic flow WhatsApp IVR welcome menu, 13 checks passed,
calls-field and receipt warnings; onboarding calling_setup=true and
calling_receipt=false. No provider mutation or test call. No schema/Go
changes. Fresh-host automated install, arbitrary mixed-channel/subflow
return semantics, richer call trigger conditions, unknown callers and
actual audio/DTMF/browser tour UAT remain outstanding. Existing onboarding
checklist persists completed steps; individual tour screen persistence
across reload is not newly implemented.


## B16 — authenticated unmatched caller entry and call failure diagnostics

Portal live read-only inventory (job job_01M8WWRH8E00V4F3F82W8HVZ1J
exit 0): B15 deployed, duocron calling enabled, one Missed call. The
configured TTS, FFmpeg and prompt paths exist; actual playback not tested.
Receipt check job job_01M8WWS0J100GQYX8RCYPPCDKT exit 0 showed
offer_received=true, contact=false, prepared=false, provider_accepted=false.
The stored remote identifier was not a valid 7–15 digit phone number;
no exact contact match. No raw caller identity or SDP extracted.

Implemented eleven related increments: separate opaque provider ID and
explicit phone field; reject conflicting numeric identities; exact
account-scoped match using explicit phone; late match on connect without
overwriting an existing contact; enqueue unmatched signed inbound offers;
allow static public IVR preparation; validate route before negotiating
media; reject invalid local answers; preserve private actions and agent
queue contact requirements with no-answer fallback; fixed failure_stage
field and cache cleanup; readiness reports signed receipt separately
from acceptance and redacted failure details.

Final tests at 6020f0d28fccc6e3b6e92cfbd6de55c868552908:
269 isolated voice/action regressions (11 new), 11 deployment tests,
compileall and diff check passed (job job_01M8WX0Z5J00KHRZDCK2D1GFAZ
exit 0). Frontend and Go unchanged. Additive DocType field requires sync.
Public IVR does not register contacts, enable unknown caller agent
handoff, or infer an opaque user's number; chat follow-up and private
data access remain denied. Existing call rows are not rewritten; real
provider answer, audio, DTMF and unknown-caller transfer remain unverified.
One consolidated development batch, not forty independent completed
releases. Fresh-host lifecycle and full mixed-channel subflows remain open.


## B17 — repair deployed media negotiation and add local preflight

After B16 deployment (job job_01M8WX2ZP900FGE91THSZZ93TC exit 0:
database/config backup, additive DocType reload, four services active,
HTTP recovered 502 to 200), real Portal read-only verification
job job_01M8WX600F001CXGMY5NA1B0ZR exit 0 identified a second signed
incoming offer that reached routing and failed media negotiation.

Reproduced local failure: signed synthetic offer returned HTTP 409
negotiation failed (job job_01M8WX912000A094069WSH78W3 exit 0);
a valid Pion-generated offer also failed in the live service
(job job_01M8WXCZG3005VW31MG9KK21ZD exit 0). Isolated Go public-address
rewrite test passed without the service restriction. Exact sandbox
reproduction job job_01M8WXFGR9001SH2B40H59DJD9 exit 0:
without AF_NETLINK, Pion failed creating network with netlinkrib
address family not supported; with AF_NETLINK, the same test passed.
The missing address family was the confirmed local negotiation blocker.

Host remediation job job_01M8WXGHKV00SY412SPXKDCPFX exit 0: zero active
calls before restart, narrowly scoped systemd drop-in allowing AF_NETLINK,
empty capability bounding set, NoNewPrivileges, ProtectHome and
ProtectSystem=strict retained. Voice service active; Portal HTTP 200.
Generated offer returned answer and candidate in 0.1 seconds and closed
successfully (job job_01M8WXHCFR00JBN4CZPN1FW2WN exit 0); fixed synthetic
offer also succeeded in 0.02 seconds with cleanup
(job job_01M8WXJDN0005F2AV877N95BNF exit 0).

Implemented versioned host drop-in, public-IP Go regression, synthetic
negotiation and cleanup readiness gate, install/migrate diagnostic,
fixed service rejection error preservation, and test coverage. Exact
source d39ac1cdfba9d3d83564b72432c33bf89e4f2f1a passed 273 voice/action
regressions, 11 deployment tests, compileall, diff check, and Go
media/service suites (job job_01M8WXNFJV00V0NHMY2AEAPHKA exit 0).
No Go production source, frontend or schema change. Existing binary
remains installed; tested systemd change is not a new binary build.
No Meta credentials/subscriptions changed, no provider calls placed.
Fresh-host automated provisioning, live remote acceptance/audio/DTMF,
anonymous agent handoff and full mixed-channel subflows remain open.
B16 and B17 are two consolidated batches, not forty complete releases.


## B18 — user live UAT and local neural speech pilot (2026-12-03)

User confirms actual WhatsApp IVR answer, audible greeting, keypad
redirection, agent incoming popup and agent answer. Two-way speech
uncertain on same handset; separate-device audio test required.
eSpeak NG robotic voice failed user quality expectation. Server inspection
showed existing eSpeak NG and
FFmpeg available, no cached Ogg assets, 3 current published literal prompts.
Local model pilot selected Kokoro v1.0 INT8, English US af_heart, default
speed 1.0, no cloud account or data transfer. Isolated kokoro-onnx 0.6.1
environment; first import check failed on optional soundfile, which is not
needed by the WAV implementation. Both official release model SHA-256
digests verified, pip check passed, three texts extracted read-only into
private staging (job job_01M8WY10F900PXAW12PNZP5W3Y exit 0).
Initial rendering used absent /usr/bin/ffmpeg; corrected to existing
trusted service FFmpeg path. Three neural assets generated and decoded
successfully (job job_01M8WY4G2T00KAHD5JS54Q2Q4M exit 0). No actual
prompt text or speech file committed to GitHub.

Added bounded offline renderer, integrity/profile/cache tests and actual
Go Opus parser validation of staged assets. Source
964124c35a0238b31c0cc3b968e5dccbca26e803: 6 renderer tests, 11 deployment
tests, 273 voice/action regressions, Go media/service suites and all 3
staged asset parses passed (job job_01M8WY62T6006PJB16S8RV4RZ7 exit 0).
Neural audio perceptual quality requires user listening. No claim of
emotional instruction control for Kokoro; native voice selection, preview,
automatic publish-time generation, no-robotic-fallback policy and full
fresh-host packaging remain open.


## Roadmap addition — managed dependencies and multilingual interpretation

User requests all supporting software, speech models and services be
automatically installed as part of OneChat deployment; multilingual IVR
and live bidirectional interpretation are required future features.
B18 remains an English-only renderer pilot with three cached prompts;
no fresh-host managed installation or live translation implementation
is being claimed. These work packages are pending, not completed batches.

| ID | Work package | Acceptance gate | Status |
|---|---|---|---|
| PROV-01 | Versioned dependency manifest and artifact integrity | Pin runtime, model, licenses, platform support and hashes | Pending |
| PROV-02 | Authorized host provisioning and Bench lifecycle | Clean host installs without per-dependency commands; site isolation | Pending |
| PROV-03 | Model/language-pack management and lifecycle | Automatic install/update, health, rollback, safe shared-asset cleanup | Pending |
| PROV-04 | Native onboarding and readiness | Installation progress, actionable checks, no silent robotic fallback | Pending |
| LANG-01 | Multilingual voice catalog and preview | English/Spanish/Hindi initially, validate upstream language profiles | Pending |
| LANG-02 | Publication-time multilingual prompt rendering | Locale/model/voice/version-aware cached assets, no stale prompts | Pending |
| LANG-03 | DTMF language selection and shared context | Language carried through linked native flows and transfers | Pending |
| LANG-04 | Agent language preferences and routing | Eligible same-language agents, authorized fallback | Pending |
| INT-01 | Direct two-way audio UAT and media instrumentation | Separate devices, stable speech both ways, no raw media logs | Pending |
| INT-02 | Local STT/translation and provider abstraction | Commercial license, language-pair accuracy and capacity benchmark | Pending |
| INT-03 | Live bilingual captions | Original and translated agent captions, scoped access and consent | Pending |
| INT-04 | Bidirectional streaming voice interpretation | Two independent directional streams, echo/overlap/interrupt tests | Pending |
| INT-05 | Agent/account controls and fallback | Language switching, pause, repeat, graceful direct/human handoff | Pending |
| INT-06 | Privacy, cost and concurrency hardening | Opt-in cloud providers, limits, retention policy, tenant isolation | Pending |
| INT-07 | Real-call multilingual UAT | English/Spanish/Hindi pairs, business terms, latency and intelligibility | Pending |

Priority decision: provisioning and multilingual static prompts precede
translation; validate direct media before changing live bridge. Local
processing is preferred, optional cloud provider is not a mandatory
subscription. No provider selected for live interpretation at this stage.
The roadmap change is documentation only and does not alter the deployed
voice runtime or count as a completed functional development batch.

## B19 — investigate repeated greeting failures and improve failure isolation

User reports renewed ringing and silence after B18. Live read-only inventory job job_01M8WYRVG400NRE5S4V2BRRQKR succeeded: three recent accepted and prepared calls failed at greeting, with generic ivr_runtime; latest two ended 0.97 and 1.59 seconds after acceptance. Prior completed call remains recorded. Host service active and local negotiation passes. Advertised IP matches a host interface, configured UDP range allowed by UFW; no TURN/ICE servers configured. All three installed neural assets readable by service identity. These are not proof of remote ICE or audio.

Implemented bounded remote connection wait (20 seconds instead of 10), explicit remote media failure detection during playback, fixed redacted failure stages, primary-error preservation during cleanup, and readiness warning for failed terminal calls even if provider accepted. Additive failure-stage options require DocType reload. Added actual neural asset RTP integration tests using local connected peers. At fc9258e932b08d316dcf0b1ad98bd307f1ddc883, job job_01M8WYZ7SV003QNGRWFKM8F3KS succeeded: 277 voice/action tests, 11 deployment tests, 6 renderer tests, Go suites, and all 3 actual deployed assets' RTP payload sequence and completion checks passed. No customer prompts/audio committed. The historical generic failures cannot be retroactively classified; no claim that the live root cause is fixed. No production synthetic call test was completed. Retain Kokoro, await new live evidence after deployment; prioritize remote ICE/media diagnostics and direct audio UAT before expanded features. This is one consolidated development batch of the requested 70, not completion of all 70.

## B20 — dedicated call execution queues and early termination diagnostics

Read-only Pilot inventory job job_01M8WZCQM400229TAGF9GTPXZM succeeded: latest post-B19 call Missed, offer received but not prepared/accepted. Follow-up read-only inventory showed caller ended after 6.811959 s. Finished RQ prepare job enqueued at 03:32:48.303642 UTC, started 03:32:57.861250 UTC (9.557608 s wait), after call ended. Short workers also process default queue (172 pending at inspection); direct evidence of preparation starvation on this attempt, not proof of root cause for earlier greeting failures. B20 adds dedicated FIFO prepare/IVR queues with opt-in deployment flag, prioritized compatibility fallback, worker readiness/isolation warning, early terminal and preparation expiry failure codes, unprivileged atomic configuration helper with private backups, and versioned worker service template. Tested source 68df38e2647cee9db9d14e0a70fd3b68b2fd8e3d: 280 isolated voice/action, 11 reconciliation, 6 neural renderer, 5 queue configuration tests (302 total), dry-run against real Portal bench configs and diff check passed (job job_01M8WZKQB800QR858M4T0NC6GG). No frontend/Go changes; additive select options only. Dedicated worker registration/activation is a host deployment step, not complete fresh-server installation. Actual post-deploy WhatsApp call and separate-device audio UAT remain required.

## B21 — published prompt asset readiness

Add authenticated read-only prompt_check operation (bounded batches, no session creation, no synthesis), shared cache parser, regular-file checks, and account readiness aggregation for reachable published prompts including the consent prompt. Corrupt assets block readiness; missing assets warn about existing legacy fallback, not yet automated neural publication. Tested source 8a2215f5ee359b4501f9cfd8d76117250cb5927c: 283 voice/action, 5 queue config, 11 reconciliation, 6 renderer tests (305 Python total); Go suites and all three deployed neural asset parser/RTP tests passed. Build job job_01M8WZWE3Y0088KGPQHWHHT9VC succeeded; candidate binary SHA-256 d4ebe11ce233e71b63d9ac44634499b5c2ca699a66a2cadc6426c75c1312c567. No schema/frontend change. Current live call evidence shows a completed call without agent handoff, plus separate ivr_snapshot and ivr_media_connection failures; this batch does not resolve those. Upgrade the engine only with no active calls, retain rollback binary, verify authenticated local negotiation and prompt checks after deployment. Fresh-host automation and neural publish-time generation remain open.

## B22 — versioned neural dependency manifest and preflight

Added a Pilot-validated Ubuntu 24.04 Linux x86_64/Python 3.12 profile with Go 1.26.0 and Go module lock reference, 13 exact Python package pins, Kokoro INT8/voices artifact URLs and SHA-256 checks, FFmpeg encoder requirement and dedicated queue names. Read-only preflight checks the isolated runtime, package versions and model hashes without synthesis, network, service changes or secrets. At b15a1f267dd0f432f4ca7e8d314604ad38e2b4a0, job job_01M8X0T9YW00EJ5QHKHW25EZJP succeeded: 283 voice/action tests, 5 queue config, 11 reconciliation, 6 renderer, 5 neural preflight tests (310 total); actual isolated Pilot runtime: all 13 pins, both model hashes, platform and venv isolation passed; pip check passed. No production runtime change. Package wheels still need hash locking, staging/installation must be automated, system service lifecycle remains pending, and model runtime currently resides in prior private staging. Do not claim full managed provisioning. B21 deployed at f5be235aa244d8645ec78965a573eff0392a86ec; job job_01M8X0NYM200GMMMEV6102BQH0 verified 3/3 assets, local negotiation and dedicated queues, HTTP 200. Live remote audio remains unverified.

## B23 — transactional frozen IVR handoff

Read-only Portal inventory job job_01M8X0ZJN600BRVJRAECF8YPPP confirmed no newer calls than 09:17:06 site time, latest failed at remote media connection, earlier frozen snapshot failure, dedicated queues healthy. Frappe cache implementation suppresses Redis connection errors on set_value, making a cache-only cross-worker snapshot a reliability weakness; historical cause is unconfirmed. Replaced frozen graph cache with bounded internal permlevel-1 Long Text snapshot on the accepted call row and one-time worker claim timestamp. Validate root/revision/graph/link references and serialized bounds, consume once under row lock, clear on termination/expiry, never replay a crashed worker. Ephemeral SDP handling unchanged. Tests at cc510aa16d5e9f1f5d033704333170ee3db35b9e: 287 voice/action + 27 tooling tests = 314 Python tests passed, compileall/diff check passed (job job_01M8X138DJ00ARN16BRP7FGAZM). Read-only candidate real published graph roundtrip passed (one graph, 950 bytes). Additive schema, no Go/frontend changes. Remote media reliability and clean-host provisioning remain unresolved. Deployment requires no active calls and coordinated worker reload.

## B24 — hash-locked offline neural runtime staging

Official PyPI index download job job_01M8X16MC7006XM8KH9464Y6G1 returned 13 binary wheels for validated Linux amd64/Python 3.12. Added exact wheel hash lock and manifest reference, private offline candidate staging helper (new venv, no-index, require-hashes, no-deps, pip check, isolated runtime validation, both verified model copies and imports), four tests. At da991c4d17916927da41519c44a3b16a074ed051, job job_01M8X19NSG003YBVTEDJE57KQS succeeded: 287 voice/action, 31 tooling tests (318 total), clean candidate staged under /home/frappe/onechat-neural-runtimes, synthetic neural speech rendered and decoded by FFmpeg. Existing active prompt assets and prior runtime unchanged. Candidate is not yet promoted or automatically provisioned; managed download, service lifecycle, publish-time rendering and clean-host tests remain outstanding. B23 deployed at 70cea959adedb3e2e88f136a4cd6994f0080ae72; job job_01M8X15M1N00SCE83FDVQCHCMF succeeded after 145.7MiB backup, zero active calls, schema reload and restart; job job_01M8X1BWXB007C9QFWVPAFTT0V verified both new columns, restricted metadata, real graph roundtrip, readiness and HTTP 200. No new live call evidence; remote media issue remains.

## B25 — public media candidate scope and truthful call outcomes

Latest real call at site time 10:53:35 was prepared and provider accepted, IVR worker began, only greeting traced, no agent handoff, terminal status Completed despite user's reported ringing/silence (job job_01M8X5TW9E00YQT6CM19656SV2). Dedicated prepare dispatch 0.281656 s, execution 4.677921 s; IVR dispatch 0.216226 s, execution 21.71842 s. Confirmed media engine advertised 18 candidates and bound 31 local addresses on host with multiple Docker interfaces, whereas UFW media ingress is restricted to eth0. Public configured address is directly assigned. Added explicit local IP filter, matching UDP family, no redundant rewriting when bind/public equal, allowlisted caller ICE/peer state, first completed prompt timestamp, and normalized FAILED provider termination status. Accepted calls ending before first prompt or agent connection are no longer marked successful by terminate webhook. Initial test expected one SDP candidate entry; corrected test to allow two components on the same intended address. 292 voice/action + 31 tooling tests (323 Python) passed at ea9d1374fe0ba9838833f2c6d5717dbef4d1c39d. Go test-only correction c401f77eb7f9a612160fa7e49833f1fe9abfd931 passed explicit bind validation, connected ICE-lite peer, full Go suites and build (job job_01M8X64W6N00SECF0FCDR8MYXW); candidate binary SHA256 a55e1c6e59388fb7363cda9fb2a6cf5082e3dd22fcde28f3aa05e95753752b60. Network configuration defect confirmed, specific historical remote failure cause not conclusively established. Pre-accept timing not changed; remote live call remains release gate. No historical call rows rewritten.

## B26 — agent ICE gathering and choppy audio investigation

User reports real IVR now audible (choppy), DTMF 1 routes to agent, two agent answers fail during negotiation. Latest call site time 11:48:36: ICE and peer connected, first prompt completed, trace greeting/menu/transfer_user/hangup, no first_agent_at. Nginx showed reserve and ice_config HTTP 200 at 07:18:59 server time, cancel 07:19:10; second reserve/ice_config 07:19:14, cancel 07:19:22; neither submitted agent.answer. Browser had one STUN server and no TURN. Previous code required complete ICE gathering with 10s timeout; new helper permits direct offer after a gathered candidate and short grace (500ms), total budget 2500ms; relay configuration gets 6500ms, no-candidate and abort fail explicitly. This addresses a confirmed client-side bottleneck, not proof of remote audio success. Six Node tests and production frontend build passed (job job_01M8X94R4Z002Q4ADDYDFCXNVC, frontend source 296685a6c1abb199e653dab2477aff71b890d021). Added actual neural asset RTP timing and sequence checks. Initial run while frontend build active: all 3 payload sequences passed, median gaps ~20ms, p95 34–69ms, max 187–433ms; separate existing bidirectional bridge test timed out. Initial priority test (CPUWeight 400/Nice -5) under build load passed 2 assets, third packet mismatch; not certified. 12 CPU cores, ~19GiB available RAM, zero swap, significant CPU/I/O pressure. Further audio qualification is required. No Go production source changes. No provider/flow/credentials changes; no TURN provisioning in this increment.

## Roadmap addition — unified internal and external telephony

User asks every agent to have an extension and internal calling, conferences, transfers/handover, and broad telephony capabilities inside OneChat, with optional future Raven person/channel calling and website click-to-call into a flow. Added 27 pending acceptance-gated packages TEL-01–TEL-27 in [Unified Telephony Roadmap](UNIFIED_TELEPHONY_ROADMAP.md), with architecture, dependency order, permissions and release tests. Existing WhatsApp live two-way audio and prompt clarity remain critical; shared softphone and transport-neutral call/participant model precede conferences; managed relay and dependency lifecycle required. No implementation, provider mutation, runtime restart or live configuration change in this documentation-only increment; no completed development batch claimed.

## B27 — unified Inbox roadmap and first call timeline increment

User requests all conversation sources in standard Inbox views, calls visible from receipt even with no agent, inline journey, flow-driven assignment, global floating dialer and controls. Added 12 pending work packages INBOX-01–INBOX-12 in docs/UNIFIED_INBOX_ROADMAP.md. First increment: permission-scoped read-only typed call activity API for existing matched contacts, bounded recent 100 records with active calls prioritized, sanitized trace and actual recorded timestamps, account/team preference and agent visibility checks. Native thread renders call cards alongside message/note/activity timeline; separate query, no synthetic messages, no change to messaging window or delivery/read semantics; refresh every 15s only visible selected thread, no embedded customer context. No unknown caller creation, unread, assignment, filter/count change or live trace persistence yet. 297 isolated voice/action tests passed (five new tests) at 5a89e421299f8d9b8b532bfd82426d2da71268cf. Frontend and deployment acceptance separate. Do not count pending packages as completed.

B27 follow-up: the prior Gateway build job timed out with termination unconfirmed, but the isolated build subsequently logged successful Vite/PWA completion (141.55s). Read-only verification job job_01M8XEK48T00CZPNEK7CH67KY4 verified clean tested source 5a89e421299f8d9b8b532bfd82426d2da71268cf, all HTML assets, service worker and timeline RPC in Inbox-CEFvnVQC.js. 328 Python and 6 Node tests passed; candidate actual Portal projection returned 14 redacted call records (job job_01M8XD19HF00RK2KNX2KKR41EM). Latest call has prompt and agent handoff evidence, not live audio certification. No media engine change.

## B28 — live IVR journey projection

Previously IVR trace persisted only after run_graph finished, making active conversation cards stale. Persist bounded node types at entry while status is IVR and not claimed, under the same row lock, updating only ivr_trace and committing before media waits. Diagnostic failure rolls back without stopping the call. Final trace remains fallback. No timestamps fabricated, no SDP/digits/prompt persistence, no frontend/schema/Go change. Tested source 23d9e2d7f10ea9003ab06cbce326f01dc88e158a: 301 isolated voice/action +31 tooling tests=332 Python passed, compileall/diff check passed, job job_01M8XEPHRM00FNT3GVR5WM05S8. B27 deployed at d2cda2b392b3c159b53936834fb2c9cb92020bc8 (job job_01M8XEMC0900H4CZQNDTFARBDH), HTTP 200/new Inbox chunk 200, voice services active, prior frontend retained. Live trace refresh remains 15s polling; real-call UI UAT and full Inbox receipt/identity/assignment/unread/filter integration outstanding.

## B29 — native conversation episode attachment

Add read-only searchable OneChat Voice Call.conversation link. Signed ringing/connect schedules a deduplicated post-commit short-queue job for matched contacts; media preparation scheduled first and projection enqueue errors isolated from receipt. Job locks call/contact, verifies account/channel/disabled state, reuses open native episode or creates a native episode with existing owner/team, reopens older resolved contact only for new inbound work, and preserves later agent resolution by linking the covering resolved episode when available. No synthetic message, message counts, messaging window, unread or SLA effects. No historical backfill or unknown-caller mapping; queue retry/reconciliation remains pending. At abf6bfcb85a4717c7559c55880ac72f1b843aeed, 309 isolated voice/action tests +31 tooling=340 Python passed; compileall/diff check passed (job job_01M8XF8MZB00Y3RSNCPTQDTVBK). Additive schema, no frontend/Go change. User explicitly authorizes Portal test-environment restarts as needed; preserve unrelated sites and configuration. Actual browser and live audio UAT remain separate.

## B30 — notification duplicate send, plain text and document-save isolation

User reports missing sounds/realtime updates, two identical WhatsApp invoice notifications showing literal HTML breaks and slower invoice save. Code audit confirmed plain notify_text directly posts then inserts Manual outgoing OneChat Message without flags.skip_send, which sends again in before_insert. DocType event hook synchronously invokes rule sending; network round trips can delay saves. Read-only Portal audit job job_01M8XFY5FB00WZACFCM926WYM1 found two recent Notification Manual message records, including one with literal br tag; no enabled Sales Invoice notification at inspection; exact timing of reported save not measured. Public Socket.IO Engine.IO polling handshake HTTP 200 and service active; authenticated namespace/event delivery not established. B30 fixes accepted history insertion skip_send, sanitizes HTML with preserved line breaks, canonicalizes and deduplicates recipient numbers, evaluates rule condition before plain send, and renders plain DocType notification at event then enqueues after commit. Worker rechecks enabled/plain rule; no full invoice or credential in job arguments. Per-object event/revision dedupe is not persistent exactly-once; queue failure/lost jobs or uncertain provider acceptance need durable outbox. Existing template and scheduled dispatch not converted to background in this increment. Tests at 73ff9da67adc9a2b04f97640d918f6b21cac1a2e: 6 new notification tests +301 voice/action +31 tooling =338 Python tests passed on pre-episode branch; combined suite required; compileall/diff checks passed job job_01M8XG3PWE00MFXGSR24M0QH1C. No real notification sent by test. New roadmap: authenticated realtime diagnostics and repair, reconnect catch-up, persistent ringing, configurable sounds/OS permission, Web Push subscription/service worker delivery and installation health, durable outbox with dedupe and status. Closed-tab push is not implemented.

B30 integrated on already deployed B29 conversation episode baseline 6cbb1feb4bb2b8bbf8b40758e16c401cd4e841d9. Combined test job job_01M8XG7WKB00APNCB1P44Z0BM1 passed 346 Python checks (309 voice/action, 31 tooling, 6 notification) at ab854281e23a23234105d8a52a86ee25686beafa. No frontend/schema changes. Earlier PR #34 superseded to avoid overlapping roadmap changes.

## B31 — realtime connection and open-app ringing

Pilot public Socket.IO Engine.IO transport was reachable but anonymous namespace probe without Origin using polling was rejected with invalid_origin; WebSocket with browser Origin reached missing_auth (expected), job verified on Portal. Authenticated end-to-end event test not completed; no weakening of Frappe origin/auth. Frontend now prefers same-origin WebSocket, retries namespace rejection, reconnect/focus/online catch-up and bounded 30s reconciliation, tracks disconnection. Recent thread merge preserves older pages, optimistic sends and concurrent newer records, respects hidden account/team preferences for notifications. Incoming offer UI now repeats distinctive ringtone while eligible, persistent desktop notification with generic content, stops on answer/cancellation/unmount; respects settings/quiet hours/browser permission. Incoming calls enabled by default in saved preferences; sound unlock explicit; unassigned incoming messages alert under new-chat preference. No closed-tab Web Push, no guaranteed background playback under OS suspension; see NOTIFICATION_RELIABILITY_ROADMAP.md. Test source eb53750253a8cad1146bf9aef2648ef2ae3d1e67: 309 voice/action +6 notification +10 Node tests passed; syntax checks passed, build pending at job job_01M8XGMX1300H27H26F61AH550. B30 deployment job job_01M8XG98T700K34QEC0Q6PZ0WX succeeded at 56de48c5ef53ebcc5d0f64bf87da6c429bb6b2cd, HTTP 200, web/short/long/socket/voice active. No live notification sent; no enabled invoice rule at initial audit. Full live UAT and durable outbox pending.

B31 production build job job_01M8XGMX1300H27H26F61AH550 succeeded (93.50s Vite build, 127 precache entries, generated SW). Asset verification confirmed all referenced HTML assets, new WebSocket/ring code in SectionNav-DrJ6Iozk.js and App-De3rOmhF.js, clean tested source eb53750253a8cad1146bf9aef2648ef2ae3d1e67. Ready for Portal deployment; authenticated browser event/alert UAT still required.

## B32 — stop delayed raw invoice notification

User confirms B30 corrected formatted delivery but a second message containing {{1}}, {{3}}, {{2}} appears later. Read-only Pilot audit job job_01M8XH0WVA00E0BJK447SQWQP1 confirms enabled Invoice Notification is DocType Event / Sales Invoice / After Save / plain, with stale hidden event_frequency=All. Recorded outbound notification at site time 14:03:01 had zero placeholders; at 14:04:58 had three, both provider IDs present. Previous pair also 13:48:07 rendered and 13:50:50 raw. Existing All scheduler query selected all enabled rules with matching frequency regardless of type; scheduled plain send lacked invoice context. Add explicit scheduler type filter and execution guard; date-based document scheduler type filter; condition applies to plain scheduler; correct event_frequency mandatory UI condition. Single-pass parameter substitution permits whitespace and zero, prevents cascading substitutions; block unresolved positional parameters after rendering and before account/provider lookup with fixed diagnostic. Existing settings and historical messages remain unchanged; static scheduler messages still supported. Test source 615633fa2540ba5d6a40fec5787fa66af90eaa35 passed 351 Python checks (309 voice/action, 31 tooling, 11 notification), compileall/diff check job job_01M8XH43JP00JWF48X1V05DMK7. No customer test message sent. B30 and B31 remain in place; closed-tab push and authenticated realtime test remain open.

## B33 — notification schema reload lifecycle guard

B32 initial deployment fast-forwarded source but reload-doc failed because Frappe import_doc deletes existing DocType metadata temporarily, sets in_import, and reinserts it while the global notification hook queried missing WhatsApp Notification metadata. Job job_01M8XH61ZM00EBE6M1XHZQDFX3 stopped before restart; read-only check following confirmed metadata, table and Invoice Notification rule intact after rollback. Guard business notification hook during DocType metadata import only, preserving ordinary business-document behavior. Combined 352 Python tests passed (309 voice/action, 31 tooling, 12 notification) at 14bbe1480ebccc1695cd64e5a8eb77200156bf6d, job job_01M8XH8H900019MDFAAYFFP8GY. This is a targeted deployment lifecycle correction; full clean-install certification remains open.

## B34 — private inbound media and repeated unanswered alerts

User reported missing voice note and requested repeated ten-second alerts. Actual Portal log at 14:13:47 site time recorded receive audio PermissionError in Frappe File.enforce_public_file_restrictions via Suite Drive override; original message rolled back. Incoming attachment now private, attachment savepoint preserves inserted message on download/save error and publishes fixed failure state; voice card explicitly indicates unavailable/loading. New scoped pending-reply API checks account-specific latest incoming and subsequent Agent/Bot reply, not unread; excludes resolved/snoozed, hidden accounts/teams, noneligible unassigned team pool, checks contact permission. Aggregated ten-second client reminders default enabled, respect quiet/sound/desktop preferences, no customer sends. Latest backend c8553d79ca959e74eae01e6b585d7e9977cb209e tested job job_01M8XJ2W1Y007R6HKFGVV8W8CX: 354 Python tests incl 2 media, 3 actual agent permission checks, administrator snapshot 2 rows (1249 ms including initialization); no load certification. Frontend source c9e394f344dc0ab0044b45fa3db5ddedad6ddf7f built successfully job job_01M8XHZDMK001JHD2E7CX17977, 10 Node tests; asset check job job_01M8XK9REF00781Q46B4XCFCD5 confirms index-B0VKyNG3.js, SectionNav-Ehl5jzkw.js, Inbox-53ytGwvR.js. Only backend permissions changed after frontend build. Previously lost voice note not recovered. Open-app alerts only; actual new media playback and reminder cadence require live browser UAT. No historical edits.

## B35 — bounded incoming media retrieval

B34 successfully deployed at aebcc4b58de094dcf345e8af57099584a5ac4449 (job job_01M8XKBSKH00VGVZFFG301W7GF), HTTP 200 and new three assets 200, six services active, rollback retained. Reminder query 272ms cold, 4.27/3.78ms warm on 38 messages/6 contacts; not scale certification. B35 replaces unbounded response.content with bounded streaming for direct Meta media, validates exact HTTPS host and media/account identifiers, uses phone_number_id scope, rejects redirects, verifies advertised size and optional SHA256, refreshes URL once after 404. Site limit 10MiB, absolute 100MiB, 64KiB metadata cap and cooperative 45s download deadline plus finite connect/read timeouts. No extra provider send or historical edits. Meta's direct API media docs: https://www.postman.com/meta/whatsapp-business-platform/request/ptjyi84/retrieve-media-url and https://www.postman.com/meta/whatsapp-business-platform/request/zsq66eh/download-media. Test job job_01M8XKHBAR000667AD3G3W10KN passed 362 Python checks (8 new download +12 notification +309 voice/action +31 tooling +2 webhook), active Portal account compatibility confirmed, site file limit 10485760 bytes. Tested source 75cfb55ce1e46dd0c5e18288ceb750a9e6eeaa3e. No actual provider media fetch or real agent playback tested. Direct Meta only; other custom provider URLs need an adapter. Download remains synchronous; durable retry/async ingestion and background push outstanding.

## B36 — communication infrastructure readiness and authenticated probe

Adds read-only Redis reachability/subscriber readiness and same-user nonce roundtrip test RPC (authenticated POST, 32 hex chars, no arbitrary recipients/payload). Install/migrate invokes a non-blocking infrastructure check independently of calling preflight; no proxy mutation or weakening authentication. Initial regression failed old one-warning assertion; updated to require both fixed diagnostic notices. Test source 1cff28dc34981290da7be8671773433a0f8954c7 job job_01M8XMM0MC00WXZRJ4PQATZYAC passed 367 Python checks (5 new health, 362 previous), live Portal Redis reachable/subscriber present. Actual authenticated browser roundtrip needs client UI/test; subscriber presence does not prove delivery. Closed-tab push remains not configured. B35 deployed at 4d60d93e36e7b6aacb27b5d75ef57c8558c242c0 job job_01M8XKKK9S00EF5SXEBEBZ6FPJ, HTTP 200 and six services active. No provider sends or schema changes.

## B37 — native device communication health panel

Settings → Notifications now includes device/socket status, authenticated nonce roundtrip, Redis/subscriber checks, desktop permission, audio readiness, service worker status and explicit closed-tab push not configured. Browser tests match only the expected nonce, timeout on RPC without event, clean listeners and handle disconnect/rejection. 13 Node regression tests and Vite/PWA production build passed job job_01M8XMRH9Y00W7NX6ED8V0DQDX at e49773b04e33a9789aa9d88f90e6f875a0bb086c (77.48s build, 127 precache entries). Verified HTML asset index-BoUlmBQ6.js and health RPC chunk App-DoKK2SHf.js. B36 deployed at 2b6576e49c4fc18f45170a805ca4355ec71cb42e, job job_01M8XMPANA008D6JYH0PARWMW3, Redis reachable/subscriber present. No user browser event test yet; no background push. Portal env already has pywebpush 2.5.0 / py-vapid 1.9.6 / cryptography 50.0.1; Frappe native push uses external FCM relay, not direct browser Web Push. Do not automatically register with an external relay. Need site-scoped VAPID, managed dependencies, subscription validation and opt-in, scoped delivery, SW lifecycle, real-device tests.

## B38 — indexed account-scoped reply lookup

Add migration-managed composite index OneChat Message(whatsapp_contact, whatsapp_account, type, creation), with schema guards and fresh-install after_sync provisioning. Targets the correlated incoming/reply queries used by ten-second reminders and per-account history. Existing separate indexes did not cover this prefix. No message or unread mutations, no query semantics change. 3 index tests and prior isolated/tooling suites passed (368 checks excluding two live webhook tests) at 3ae9079ef851877851e865b06dd79b249fbc0107, job job_01M8XN2B2700JXQ4VWDYJ4K7ZB. Actual index creation and plan verification required before deployment acceptance; small Portal data cannot certify production scale. B37 deployed at 28a40c983a75194286e1db85e2f77fc285cda098 job job_01M8XMZ14B00WT9VVJD9V6C56A, HTTP and new assets 200, six services active. User-device roundtrip pending.

## B39–B42 — browser Web Push foundation and device test

Four implementation increments combined into one release: B39 private identity/device schema and strict subscription endpoint/curve/auth validation; B40 encrypted site-specific VAPID identity, stable generation on install/migrate and declared pywebpush 2.5.0/py-vapid/cryptography dependencies (already installed on Pilot); B41 authenticated owner-only enrollment/list/revoke, encrypted endpoint data, eight-device cap, 30-day lease, native opt-in Settings UI; B42 service-worker generic test handler, fixed same-origin click route, explicit rate-limited test send, no redirects or environment proxies, finite timeout, expire server subscription on provider 404/410. Current exact provider host allowlist is FCM, Mozilla Autopush and web.push.apple.com, not all browsers. Automatic call/message push is NOT enabled. Shared device ownership transfer blocked; existing endpoint must be revoked before new account enrollment. Existing asset-scope SW retained; no broad site SW or external relay registration. Test source b7f2e98ac8f21bdf2d8efd0cf6925cf8ee35c75d: 372 Python isolated/tooling checks and 17 Node regression tests passed; Vite/PWA build 61.84s, 128 precache entries, job job_01M8XNXQ6C0077XD9FB7ZFW2GH. Verified HTML assets index-bo4sHIB9.js and App--j6_UbBR.js, worker imports push-events.js and exact handler copied. Portal existing encryption key present, new schema not yet loaded. Added rollback-only integration script tools/check_webpush_site.py for post-schema validation with actual encryption and mocked HTTP. No real provider request sent. Read-only health RPC accepts GET and POST for compatibility with Frappe UI. Automatic call/chat triggers, device lifecycle and actual browser delivery tests remain pending. B38 deployed at 99dfaa201002b95954817e3b4a1f45cf836dfcd8; new index verified and selected by sample EXPLAIN.

B42 deployment follow-up: PR #44 merged d7e01ed1c71c27d540302e572ccfe04d919393c3. Initial deployment job job_01M8XP3B7700BR52QY0V7TRGC7 loaded both additive DocTypes and provisioned the identity, but correctly stopped before switching frontend on py-vapid.from_raw string/bytes mismatch. Corrected ASCII byte conversion without rotating key; regression covers installed library. Candidate b06f53780a1a01695d90d428f05d102c6cc723d0 passed 5 Web Push tests and actual Portal rollback-only integration job job_01M8XP5K2B00NKVMNVK1Z2W4H7: stable key reconstruction, encrypted storage, idempotent enrollment, cross-user isolation, real encryption/signing with mocked HTTP, owner revocation, no synthetic rows retained. No provider traffic. Frontend unchanged from passed 17-test build. Final deployment and real-device test separate.

## B43–B46 — automatic background call/chat alerts and device lifecycle

B43 hooks committed eligible call offers, validates current visible/answerable state and offer epoch, short TTL (max45s), high urgency. B44 hooks incoming unread conversation activity, rechecks current user/account/team/assignment and qualifying reply, max300s TTL. Both use fixed generic payload, no message text/caller identity; only enabled agents with explicitly opted-in devices, desktop/event preferences and site-time quiet hours. B45 adds private per-device delivery ledger, deterministic hash dedupe, atomic Pending-to-Sending claim, terminal Accepted/Expired/Skipped/Failed/Unknown state, bounded recovery scheduler and 7-day cleanup. No retry on ambiguous send; initial postcommit fanout enqueue best effort, cap100 devices, shared short queue (3 workers/0 pending at audit), capacity/delivery latency unverified. B46 existing test-only devices remain off until explicit automatic opt-in, device UI shows status and renewal, best-effort local device revocation/unsubscribe on explicit OneChat logout. Other logout paths, repeated background reminders, cross-tab/device alert duplication and full OS delivery remain open. No provider sends in tests; Portal had zero enrolled devices before release. Source afaf707ddce07a694da2d89a3035a18768b030c1 passed 373 Python checks, 18 Node checks and production build (49.74s, 128 precache entries), job job_01M8Y5ENNA00SZE5RN00SHE672. Verified worker import/exact handler, assets index-DAlUgGLG.js and App-BkxyQ9Ba.js. Additional rollback-only integration script covers policies, dedupe, claimed delivery and revoked device suppression; execute after schema sync. B42 deployed b51ac3ca1c8dc444a1c14cb16d62351827a5fcf1, final job job_01M8XP7G7D00HSGQ0G7Q7K480X succeeded. Do not claim actual OS receipt or guaranteed ringing; test enrollment and calls/messages on real devices.

## B47–B50 — unified Inbox activity ordering, filters and live indicator

B47 adds read-only per-contact call activity projection (latest ended/started/creation timestamp and active count), native permission-aware contact subquery, excludes blocked/hidden accounts and nonmember/hidden queue teams and queued direct offers for other users. Chat activity derives visible account timestamp. B48 orders by greatest visible chat/call timestamp before pagination with deterministic modified/name ties. B49 All/Chats/Calls/Active calls filters in the native Inbox, server-side before pagination; cache separated by filter. B50 generic call preview and active-call indicator, incoming call invalidation and existing periodic recovery. No synthetic messages, schema edits, message timestamp or receipt changes. Existing sidebar counts remain whole-view counts. Existing contacts only; unknown caller identity, call unread, flow assignment and full lifecycle realtime invalidation pending. Tested source 7558fca615dc14ea760af832111a264337585729 job job_01M8YQQ7CH00V4W7MQSARR00YQ: 373 existing Python checks and 18 Node tests passed, actual read-only queries for Administrator + 3 agents (rows 6/2/0/6, 6/2/0/6, 0/0/0/0, 6/2/0/6; all/calls/active/chats), timeline cross-check and first-page order. Additional retained check tools/check_inbox_activity_site.py at 2421c1574253612be8009db67946e7219ff45aba job job_01M8YQSZ7G00W2P9XSXFW8S2AV verifies hidden-account exclusion. Vite/PWA build 70.49s, 128 precache entries; verified assets index-DoBLsoWY.js and Inbox-Ri2R3aCG.js. No active calls at test, no real browser UAT or large-data query benchmark; direct target condition reviewed but no live directed offer test. No outbound messages or customer data mutations. B46 deployed 941857d5f6641ef758d84df90adb8fdec3950114 and HTTP 200 at start. Four of requested thirty implementation increments ready for deployment; B51 onward outstanding.

## B54–B56 — lifecycle invalidation and internal extension foundation

B54 adds call controller update and persisted IVR trace invalidation, no payload identity, current/prior authorized agent audiences, after-commit publication; native Inbox, open journey, incoming call notice and Calls list consume updates with existing polling fallback. B55 private unique site extension registry, deterministic 2000–8999 allocation, per-agent lock plus database uniqueness, existing-agent provisioning on install/migrate and on enabled agent save, retain disabled mapping, release explicit deletion. B56 searchable native directory in WhatsApp Calls with own extension, availability, admin-only validated edits, no internal dialing yet. B51–B53 (unknown caller identity, call unread and flow assignment) remain pending; sequencing B54/55/56 ahead of them avoids unsafe ordinary-contact creation and assignment semantics. Tests job job_01M8YRFM4200Q1TAE0CSFF6PAF at 704a5367a67ff9a98f8457472981d5979f7e32f6 passed 378 Python (373 prior+5 focused) and 18 Node checks, Vite/PWA 56.18s, 128 precache entries. Final candidate 8eebe516e0dea894a49f3a2d71e1b6ab4a5d6417 has backend cleanup and rollback-only site checks; focused five tests and compile/diff check reran; frontend unchanged. Verified index-B3_gYeYR.js, VoiceCalls-Brsg5rgX.js, Inbox-BvVA_GRt.js, App-C1Ltdqn_.js, SectionNav-UdFdaq6C.js. Portal at B50, 12 enabled OneChat users, no active calls at audit. Deployment requires additive reload and existing agent allocation, then integration verification; no actual call or push sent. Real-device realtime and internal signaling/media still unverified/not implemented.

## B52 — per-agent missed-call review and unread integration

Private deterministic call/user review receipt, permission-checked acknowledgement, 30-day Missed-call backlog, separate count/badge and Missed calls filter, union with existing message unread before pagination and count queries. Prioritize pending missed calls in typed timeline, retain beyond loaded message page, no synthetic message or provider receipt mutation. 60-day review cleanup registered daily. Build job job_01M8YRZ8MT00VGW97Z7C95041X passed 382 Python checks (378+4 focused) and 18 Node checks; final timeline changes initially exposed an outdated isolated test fixture, corrected; final job job_01M8YS4JH4003BXCD1S16GP15E at f5f8e140f9674e5007e170e9fdcd4bd700842b95 passed 309 voice/action and four focused tests plus compile and Vite/PWA 59.22s. Assets index-B_BSnEr2.js and Inbox-m_sRHy4P.js verified. Rollback-only actual site acceptance script verifies synthetic missed-call union, hidden account, idempotent review, independent user review and no message counter changes. B54–B56 foundation deployed cd62b0c2a8d960052b5b022a2788fda1b3165d03; 12 unique agent extensions. B51 and B53 still pending. Real-device notification and internal calling acceptance outstanding. B52 scope is missed calls only, not every live call state.

## B53 — opt-in flow-driven assignment after agent media connection

Native transfer-to-team and transfer-to-agent nodes expose Conversation ownership (keep default, assign_unowned opt-in); strict published policy, frozen graph intent carried into the call ledger, cleared on fallback/unqueue/manual transfer. After-commit deduplicated assignment job triggered by answer/heartbeat; no media request on the heartbeat transaction. Requires sidecar peer connected and ICE connected/completed; re-lock verifies same handoff epoch and agent, then contact lock, matching account/channel, current authorization/write permission, registration and existing team membership. Never replace existing owner/team, never alter resolved status or message state. Update open conversation episode owner and audit; ordinary Inbox refresh, no external assigned webhook/customer send. Bounded outcome. Existing published flows remain unchanged. Source abe0e9fb072a968151a55ba7e4f4eb52cacd9019: 389 Python checks (316 isolated incl seven new +73 tooling) and 18 Node tests passed, Vite/PWA 84.69s, 128 precache entries, job job_01M8ZJMZZG00MXNB0T75616XJ1. Added rollback-only site test at c19e45c684c4b6aea3f56e032038cac986af2c24; compiled index-Ci3e95Kq.js and nodeTypes-C-bnr8SV.js verified. Additive fields require targeted reload and site integration before activation. Short calls can end before verification; real media and assignment UAT pending. Prior Portal at c07d47dd252f98d41c5cc0c53f939162f4374f6b. B51 unknown caller identity and actual B56 dialer remain pending; no claim of completing requested ten batches.

## B57 — global extension dial pad (UI foundation)

User flagged missing agent dial pad. Add native desktop rail and mobile header entry, responsive numeric keypad, keyboard/paste validation, self extension, prefix lookup and exact agent/availability match, reset/refresh/error handling; use existing authenticated directory, no new provider calls. Call action intentionally disabled until TEL-03–05 and media gates are implemented; this is not a working internal call, nor completion of TEL-06. Source 69cbc31 rebased on B53 passed 21 Node regression tests, diff check and production Vite/PWA build (128 precache entries) in job job_01M8ZJYN4900W34GJWRDM5HXXF. No schema or server code changes. Real-device browser UAT remains pending.

## B58–B60 — private internal call session foundation

B58 adds a private additive OneChat Call Session ledger with explicit Internal transport and immutable two-party extension snapshots, independent of WhatsApp records. B59 adds bounded ring (35s) and negotiation (25s) phases, actor-scoped state transitions, truthful accepted versus media-connected timestamps, terminal idempotence and deadline handling. B60 adds trusted service-only create/read/action commands, nonce dedupe, sorted User locks, extension revalidation, registered-agent checks, self-dial rejection, participant scope and advisory/current WhatsApp capacity checks. No whitelisted mutation, SDP/ICE storage, notification, external provider request, scheduler activation or enabled Call button. This is a foundation, not complete TEL-03–05: browser authentication/device claims, reciprocal capacity across transports, real signaling/media, expiry scheduling, multi-leg model and real-device UAT remain pending. Bench-venv regression job job_01M8ZPD47K00YYE9WPAYAAFSG7 passed 395 Python and 21 Node checks; initial system-Python run lacked py_vapid, corrected by using the actual bench venv. Compile and diff checks passed. Schema reload and rollback-only database acceptance script required before deployment acceptance.

## B58–B60 deployment follow-up

PR #52 merged 48b76b187fa44a237355412b6e177b3360ed0217; Portal database
backup 146.7 MiB and additive schema reload succeeded (job
job_01M8ZPET4Z004SSFQ24MQCY1DT). The first integration launch used the
wrong working directory; corrected job job_01M8ZPK05S00AV84DQ5CVBJS9H
passed participant scope, idempotency, busy policy, actor transitions,
media gate and expiry on the actual site, all synthetic rows rolled back,
HTTP 200. No public call endpoint.

## Roadmap revision — conversation-first internal collaboration

2026-12-04 user direction: agent-to-agent and group calls must share the
native conversation with text messaging; adding call participants must
also grant conversation membership subject to permissions. Native DMs and
channels should ultimately replace Raven. Added COL-01–COL-16 in
[Internal Collaboration Roadmap](INTERNAL_COLLABORATION_ROADMAP.md);
cross-linked TEL and INBOX roadmaps and AGENTS.md. Reorder delivery so
thread identity, membership ACLs and call activity linkage gate public
internal signaling; group membership and conference gates before multiparty.
Proposed privacy default: expand a DM into linked group without copying
private history, group membership changes keep group ID, newly added
private-group members see history from join; named channel ID prevails over
matching roster. Optional Raven interoperability deferred, no uninstall or
data migration. Planning only; no additional implementation batches
completed or live server/media/schema changes required.

## B61–B70 — internal collaboration foundation and native Inbox view

Ten incremental deliverables, one gated release: B61 private stable random
participant identity per User Link (no phone/extension keys); B62 durable
thread and unique order-independent DM key; B63 private membership ACLs
and join-sequence cutoff; B64 private groups/channels with stable IDs,
owner-only add/remove, exact-roster candidate lookup and ambiguity retained;
B65 bounded plain-text message send with per-thread/author nonce idempotence;
B66 typed monotonic activity timeline and bounded keyset pagination; B67
private internal Call Session linked atomically to canonical DM, one
call projection updated in place; B68 per-user monotonic read cursor
and unread count; B69 minimal after-commit member invalidations plus
10-second active-view polling; B70 native Inbox internal view with DM/group/
private channel creation, membership management, plaintext composer,
call cards, mobile/desktop layout, and dial pad Open conversation.
No fake provider contacts/messages or external sends. The internal call
button remains disabled; no real signaling or multiparty media. Feature
flag onechat_internal_collaboration_enabled defaults off; enable Portal
only after additive schema reload and rollback-only DB integration tests.
Private groups are capped at 32 members; rejoin starts a new visibility
cutoff (full interval audit pending). Internal list search currently
filters loaded rows; combined external/internal list, shared composer,
files, mentions, push, edit/reply, history/search governance, robust
disable/re-enable policy, load tests and browser/device UAT pending.
No Raven migration. Bench venv regression job
job_01M8ZQDPE700WBGR2CDTWBFV1G passed 401 Python checks; frontend
24 Node checks passed; final production Vite/PWA build passed in job
job_01M8ZQF34B00R54P2M6FQMKQB2. Frappe sanitization inspection prompted
plain-text JSON storage encoding (no XSS bypass) and a seventh key test;
402 Python tests now pass. Actual site acceptance required. Portal predeployment backup 146.7 MiB in job
job_01M8ZQ2R8S0049QP5ZBGD64X7E.

## B70 deployment follow-up

PR #54 merged d47a33f9a65cab7907c800f9511bf9a356af9a28. Site schema and
rollback-only integration passed in job job_01M8ZQPSKE00KBDSB5G6WFF0ZT;
deployment job job_01M8ZQSP0P00SYDPBDWS601ZGB verified Portal HTTP 200,
new main and internal route assets, service worker, registered-agent API,
and feature flag enabled. No real browser/audio UAT.

## B71–B76 — internal collaboration productivity

B71 adds server-side authorized literal conversation-title/DM-participant
search before pagination, with native debounced search and quick navigation
between internal and external Inbox views (combined list still pending).
B72 adds server-side unread and unread-mention views; B73 adds authorized
reply references with per-viewer history cutoff and nonce-bound metadata;
B74 adds explicit member-selected mentions (no freeform arbitrary-user
routing); B75 adds per-member idempotent allowlisted reactions with
membership-gated aggregation; B76 adds personal pin/mute preferences and
pin-aware keyset ordering. Muting is a stored preference for future
internal alert dispatch, not an assertion of working internal notifications.
No provider changes, calls, attachments, or media changes. Private
reaction DocType and additive activity/member fields require targeted
schema reload. Existing internal feature flag preserved; no Raven changes.
402 Python regression checks passed (job job_01M8ZSDTBF00Q2JD7DRM8E0KRS),
24 Node tests passed; production build and rollback-only actual database
test required. Portal database backup 146.7 MiB passed
(job job_01M8ZS7M7B00BEN7CQRPN29AG4). Reordered these six increments
ahead of file/voice upload and combined list to ship a coherent set of
internal text features without weakening attachment access controls.
Final Vite/PWA build passed (129 precache entries,
job job_01M8ZSCW5J00BVMS3T1T6YEWNS); schema and site checks still gated.

## B76 deployment follow-up
PR #55 merged 4a5f2b32f8dfdf1333bed9c5498d121bed85cdc3. Portal schema
and rollback-only productivity checks passed (job
job_01M8ZSK2SM003GDQH24AF3K6H7); deployment and HTTP/assets/registered
agent filter readiness passed (job job_01M8ZSN15600GEXWJ716K6KVBT).
No real audio or browser UAT.

## B77–B79 — unified softphone and Inbox UX
User feedback supersedes separate internal menu and modal dialer.
B77: persistent floating non-modal panel with explicit close/minimize,
restore, native keypad, selected destination and directory icon. B78:
same-panel sliding Internal/External phonebook, extensions and availability,
permission-visible paged external contacts excluding explicit User/Employee
links or exact agent email. No fuzzy matching or outbound call. Click row
or phone icon to select, conversation navigation available. Call action
disabled pending actual transport; existing inbound voice handling untouched.
B79: one native conversation list on both detail routes, All/Internal/
External filter, typed row icons, preview, internal Open/Unread/Mentions
and activity filters, aggregate Open/Unread counts; old internal links
remain usable. Internal data not persisted in customer list cache; customer
bulk actions remain external-only. Independent source pages sorted together
as loaded; full server-merged cursor, common composer, internal archive/
status and other workflow parity remain pending. Roadmap UX-01–06 added and
cross-linked. No schema changes. 402 Python and 24 Node checks passed
(job job_01M8ZW54K1005Z66B0D71H2X42). Rollback-only actual Portal
permission and activity integration passed in job job_01M8ZW91SZ005DHVK2EZNTBQYM.
Final build, exact identity exclusion verification and asset rollout gated.
Original B77+ files/voice notes/alerts deferred behind these requested UX
increments, not removed. No Raven or provider configuration changes.
Final Vite/PWA build (131 precache entries) passed in job
job_01M8ZWABKC00WW4K2SWTMGSWT3. Expanded verified identity-link query
and actual site rollback-only check passed in job
job_01M8ZWCS3C00QR7RYFKMV7QNG3. No new schema. Browser visual/interaction
acceptance still required.

## B79 deployment follow-up
PR #56 merged ea792767362cfa1ac4453e5233f2d3906fe6e831.
Portal rollout job job_01M8ZWEW7F00HAFSC26TTNJM9M verified HTTP 200,
assets and registered-agent phonebook/Inbox APIs.

## B80–B84 — internal notifications and call capacity
B80 generic member-scoped internal message invalidation, settings and
sound; B81 ten-second unread snapshot reminders (internal read acknowledgement
is distinct from external unanswered-reply semantics); B82 existing durable
push outbox with internal message policy, mute/read/membership checks and
generic existing message payload; B83 reciprocal capacity check under the
shared User row lock across WhatsApp and internal session claims; B84 bounded
private ring/connect expiry sweep through existing reservation scheduler.
No public internal call origination, media, SDP, device claim or live
delivery certification yet. Attachments and voice notes remain pending.
403 Python/24 Node tests and rollback-only site integration passed
(job job_01M901T5K400070QT03ZYTSPT0); initial mocked reservation fixtures
updated to exercise new table checks without changing old policy.
Production build passed (job job_01M901Q17600S9FHCFVR7EK68Z).
Portal predeployment database backup 146.8 MiB succeeded
(job job_01M901Q7SS00QTQ7AGNQXN5708). Additive push delivery event_kind
option reload required. No real alerts, external calls or messages generated
by the integration test. Production rollout and real-device UAT separate.

## Incoming call hotfix after B84
Portal live call on 2026-12-04: signed offer received; preparation worker
raised Frappe QueryDeadlockError (MariaDB 1020, stale snapshot) before
media preparation/acceptance. Frappe's generic background retry path does
not catch the translated exception. Bounded fresh-transaction retry of
preparation preflight only, never replay provider operations. Defer
optional conversation projection to prepared/terminal state and protect
against older queued projections. Existing account routing and media
configuration unchanged. 406 isolated Python tests passed, including
snapshot retry, terminal-call preservation and projection ordering.
Real inbound provider call retest still required. Separate message
status webhook lost-savepoint errors observed; not part of this hotfix.

## B84 inbound hotfix deployment follow-up

PR #58 merged e1eb8c42909e96c74eb6a745a62b8505487d19a2.
Dedicated prepare worker restarted with zero active calls; queue health
one prepare worker, two IVR workers, local media negotiation and HTTP 200
passed. No fresh provider call recorded after hotfix at start of B85.
Message-status webhook lost-savepoint problem remains separately open.

## B85–B91 — gated one-to-one internal calling candidate
B85 authenticated participant-scoped signaling API (site flag off by
default); B86 exclusive hashed device claims, role-scoped audio-only
SDP, immutable offer/answer in 90-second site Redis cache; B87 scoped
incoming advisory event, poll/accept/decline UI and existing ringing
preferences; B88 relay-only browser WebRTC audio candidate, two claimed
browser reports before connected status (not independent media proof);
B89 gated dial pad, phonebook and canonical DM call action; B90 persistent
minimizable active internal call panel, same conversation navigation;
B91 mute/hangup, heartbeat/watchdog and orphaned connected session sweep.
Hold, transfer, group participants and flow actions not implemented.
No changes to WhatsApp call negotiation or account/provider config.
Additive claim/seen/media fields on private Call Session. Portal has
STUN but no valid TURN credential config; onechat_internal_voice_enabled
must stay off until relay provisioning and two-device real audio test.
409 Python and 24 frontend tests, initial production build passed;
final build and rollback-only actual site claim tests required.
B92–94 file/image attachment, voice notes and group participant management
remain pending, not counted. No Raven changes.
Final Vite/PWA build (132 precache entries) passed in job
job_01M903C71N00QZ1TYK8CY8A2A2. Portal backup (146.9 MiB) completed
job_01M903BC3W0049F4GRA3F9TGTB. Production release gate remains off.

## B92–B94 — Inbox launch and reusable messaging flows

PR #59 / B91 deployed dd13d8f; two incoming WhatsApp calls completed
after PR #58, as recorded by the provider ledger. Internal voice still
gated off (TURN and two-device UAT). User testing: Start flow showed
No flows to start despite active Sales Enquiry Flow; original API only
listed Manual trigger. Actual Portal has Sales Enquiry Flow v4
(WhatsApp Incoming) and WhatsApp IVR welcome menu v3 (WhatsApp Call).
B92 uses context-bound published entry discovery/start authorization,
agent-start opt-out, revision check, native confirm, fresh per-thread menu.
B93 messaging Go to flow uses the same session and context, terminal tail
handoff, bounded history, pinned published target across wait/reply;
B94 reusable entry label, precise compatible linked picker and guidance.
Existing voice routing unchanged. No automatic migration or publication
of customer flows. No nested return, arbitrary mixed-runtime execution,
or full cross-flow analytics yet. Attachment, voice-note and group-call
packages deferred/resequenced, not counted as complete.
409 Python and 24 frontend checks passed in job
job_01M905090W00PJ4Y79GF7ZZYG4. Actual rollback-only site test
job_01M904Z2BF00E8K0HSN9F02Y5E passed for exact screenshot conversation,
same-session destination, context, pinned version after republish,
cycle and live-call rejection; no provider sends, no permanent test rows.
Final build/deployment gated.
Final Vite/PWA build passed in job job_01M90529G500VFJR85A2269WM5.

## B94 deployment follow-up
PR #60 merged 66f89005911bdfac8719c325211a48a775d484cb. Portal page HTTP 200,
served template references assets/index-DKpa8wRz.js (B95 audit).
No change to provider routing or republishing of user flows.

## B95–B102 — private collaboration media, message search and DM expansion
B95 private transactional attachment DocType, no generic File URL or
role permissions, bounded base64 content and validated file type/signature;
B96 file/image composer and metadata projection; B97 on-demand authorized
preview/download with object URL cleanup; B98 explicit microphone consent,
60-second browser recording, local preview, cancel/send and audio controls;
B99 same-message idempotence, reply/mention/notification integration;
B100 membership-interval-scoped message/caption search, literal wildcard
escape and paged results, jump to already loaded message; B101 explicit
DM-to-private-group expansion without copying prior DM history; B102
matching private group candidates and deliberate selection, exact roster
rechecked under locks; named channels never implicitly merged.
Limits: one file per message, 4 MiB, PDF/PNG/JPEG/WebP/UTF-8 text/CSV/common
audio containers; content validation is not antivirus or full media
decoding. Encoded bytes stored transactionally in private DB rows, not
public URLs; production large media storage, quota, scanning and retention
are separate work. Browser audio playback/recording UAT pending, downloaded
files cannot be recalled. Real multi-party call and live group expansion
not implemented. B103–104 remain pending; do not count as complete.
415 Python and 26 Node regression tests passed (job
job_01M905PRJX00X1RXC6807H0D78); initial Vite/PWA build passed
(job job_01M905NYNM00PQVPD3V1C3JB2T). Database backup completed 147.0 MiB
(job job_01M905QKPE002ZCSJWAMVPWAXJ). Final build and actual site integration
after additive private DocType reload required. No provider traffic.

## B103–112 security reprioritization

See [Conversation Security Roadmap](CONVERSATION_SECURITY_ROADMAP.md) SEC-01–10. B103–110 candidate implemented, 415 Python/26 frontend regressions and production build passed; actual multi-user integration blocked, no merge/deployment or live configuration change. B111–112 remain pending; B102 is the last verified deployment. Existing telephony packages retained.

## B103–B111 — security candidate and rollback-only acceptance (2026-12-04)
B103–110 local candidate recovered from prior session. Added enabled User
check for app access, reset moderator privileges when rejoining, and a
repeatable rollback-only multi-agent DB/RPC test in
tools/check_conversation_security_site.py. On actual Portal DB, using
candidate Python and request-local Select option overlay (no migration):
team/owner/global pool, unrelated-team denial, native list and document
permissions, account-specific message list/history, recipient-scoped
realtime (transport mocked), private channel moderator escalation denial,
ownership transfer, voluntary leave, administrator nonmember denial and
synthetic fixture rollback all passed (job job_01M90DAGXZ00H4CVD01KPFGE05).
No provider traffic and no changes to production visibility or schema.
B111 remains partial: actual migrated schema, separate HTTP/browser
sessions, push/attachment/revocation race coverage and full regression
checks required. B112 rollout and the team visibility setting remain
blocked until SEC-06 acceptance. Not Raven replacement certification.
Post-rebase checks on candidate 5f218a8: Python compileall passed; 415/415
standalone Python tests (each tools/test_*.py in a fresh process) and 26/26
Node tests passed (job job_01M90DEFNK0006DYBVG1AXGTSN).
Combined unittest discovery is not valid for these stand-alone Frappe
mock harnesses; isolated rerun resolved the discovery contamination.
Draft PR #63 tracks B103–111. Live Portal remains on c1b79f0 (B102).


### B111 continued — external search, account previews and delayed delivery
- Candidate PR #63 now enforces account restrictions and native document permissions in external message/note search; unread queries and active channel discovery respect account restrictions.
- Suppress aggregate last-message preview, unread count and activity timestamp when all known account history is hidden. Do not fall back to an aggregate from a different account.
- Follow-up, SLA and payment alerts reauthorize recipients at delivery time. Payment tests include denied-recipient coverage.
- New repeatable rollback-only check: tools/check_external_search_alert_security_site.py. On Portal's actual database using isolated candidate checkout a50a58e, external search/history, hidden aggregate preview/timestamp/unread scope, delayed follow-up recipient scope, payment recipient scope and synthetic fixture rollback passed (job job_01M90FCNM900NT4B805Z5FP0RX). No provider delivery. Initial payment test cache mock interfered with permission checks; corrected harness uses an isolated test key with cleanup.
- Final candidate compile and 415/415 standalone Python regression checks passed. These are not the full Frappe integration suite. SLA delivery-specific acceptance, native REST contact aggregate/child-field privacy and separate HTTP/browser tests remain pending.
- Previous internal revocation changes remain preserved in the separate Pilot development working tree (six modified files; prior commit/push was blocked). They are not yet incorporated in this PR. Do not treat separate candidate evidence as a combined release certification.
- B111 stays open; B112 remains gated. No production migration or visibility-setting change.


### B111 / SEC-02,03,08,09 — ten incremental work packages (2026-12-04)
These are implementation increments within the existing roadmap, not ten newly accepted numbered milestones. Preserve B112 as the release gate.

| Increment | Implementation | Evidence |
|---|---|---|
| 1 | Rebase and publish the six preserved private-revocation files | bc7410c; combined acceptance 11/11 |
| 2 | Native contact aggregate fields use manager-only permlevel 1 | 8c53c4a; candidate metadata overlay |
| 3 | Raw child account history fields use matching permlevel 1 | 865cb3c; candidate metadata overlay |
| 4 | Native Message/Note queries and linked-document access deny disabled users | 04dde0c |
| 5 | Explicit OneChat disable applies even to System Manager; admin/session endpoints guard access | fa91bf4 |
| 6 | Timeline/detail/related-contact reads respect native document and account permissions | 925ee7d |
| 7 | Native Desk team changes invalidate membership and account visibility | 7e03ba8 |
| 8 | Agent disable/delete/reactivation publishes identifier-free targeted invalidation after commit | 46e287f |
| 9 | Internal call browser revocation closes media and rejects stale incoming data; terminal signaling cleared | a2f1905, 028a1d3, 589324b |
| 10 | Stored OneChat notification feed, unread count and mark-read recheck current document permission | a08a54c, 6413f5d |

- Combined branch acceptance at bc7410c: 11/11 passed (job job_01M90H6RJJ00TTB1RFQDKVKC63). Repeated at 8c50895 before new tests. New native/lifecycle acceptance at ee4a48f: 6/6 passed (job job_01M90HQG1900CRH8WEY3CR9E7R). Includes native metadata overlay, notification query and count, SLA recipient denial, disabled-admin access and targeted events, team invalidation, rollback. No live metadata migration; notifications/realtime mocked for synthetic tests. Frappe v16 aggregate dict syntax fixed after initial test failure.
- Combined Python standalone regression suite 415/415, frontend 26/26, Vite/PWA build passed (job job_01M90HNYHE00KH5G739F4KNQFB, frontend identical at ee4a48f; subsequent change only Python aggregate query and test). 132 precache entries.
- Conservative native field policy: ordinary agents use scoped OneChat projections rather than raw aggregate/child fields even when all accounts are permitted; native managers retain oversight. Check installed custom DocPerm overrides and real migrated native REST/list/Desk, including filter/order side channels and native Notification Log outside OneChat. Existing downloaded content cannot be recalled.
- SEC-08/09 partial: targeted browser revocation implemented, but permanent membership intervals, explicit rejoin/ownership recovery, actual socket delivery/peer-device tests, group calling and media revocation are not certified. Public/restricted channels remain pending.
- PR #63 remains draft, B111 remains open pending isolated migrated schema plus separate authenticated HTTP/browser sessions. B112 not executed. Portal continues at c1b79f0 (B102); no Meta or live configuration changes. Do not count these ten increments as ten closed roadmap milestones.


### B111/B112 — release hardening and isolated acceptance (2026-12-04)
- 9eb2d53: bind reply/reaction enrichment to exact account and contact; separate permission-aware interactive single-message reads from trusted webhook projection.
- 93cc3aa / 0e60eb3: native Notification Log permission query and document checks protect linked OneChat conversations/messages/notes; unrelated log types remain outside this restriction.
- 5c1846e / 5a74048: permission-scoped label counts, source-document authorization for realtime payloads, identifier-free refresh fallback.
- 4b8ece9: clear inbox snapshots and cached count data on reconnect.
- Created disposable isolated Frappe 16.61.0 + OneChat site on Pilot, separate MariaDB and Redis, scheduler disabled, no copied Portal records or provider setup. Actual installed field permlevels and governance Select metadata verified.
- 89b19b5 / aa4824a: isolated schema acceptance runner with rollback-only non-login fixture users and corrected realtime fallback assertion. All 19 checks passed at aa4824a (job job_01M90JZRM100FQ6CYW2DMJ8K7A).
- 415/415 standalone Python regression checks passed at 4b8ece9 (job job_01M90JWSE300A57G9Z5E8ZJ6WG); 26/26 Node tests and candidate Vite/PWA build completed, 132 precache entries. Later changes were test scripts only. The full Frappe integration suite and specific new enrichment/label/native log direct-resource cases still need coverage.
- Separate authenticated HTTP/browser test provisioning was blocked by the execution environment. Production preflight was also blocked. No merge, backup, production migration, deployment or live configuration change this cycle. Portal observed at c1b79f0 / B102, HTTP 200 before changes. B111 partial, B112 pending. Do not count isolated database acceptance as live browser certification.
- Eight code/test commits plus isolated provisioning and acceptance constitute ten work increments, not ten closed roadmap batches. Public/restricted channels, lifecycle and conference work remain on the roadmap.


### SEC-07 — public channel implementation increment (2026-12-04)
- Added Private-default channel visibility and public self-join removal restriction fields (3bda5d7, ad7f6ae).
- Explicit opt-in create/discover/join endpoints (3e3b043); no pre-join message access, no private discovery or admin bypass. Membership cap 32. Existing channels remain private.
- Reinvitation resets role and join boundary, voluntary leave permits rejoin, moderator removal blocks self-join (65a4566, 0acfa54, 7f40ccf, adcff6d).
- Public channel creation and browse/search/paginated join UI, stale-response invalidation (a06511e, ffc71de).
- Isolated migrated DocTypes and six public channel acceptance checks (15cbceb); all six plus previous nineteen security checks passed (job job_01M90N94CX00AEARQHDM92CSNM). Fixture data rolled back.
- Final regression/build job job_01M90NADVJ00QDZTYF7M76XJEF started at ffc71de; record terminal results separately. No production changes. Restricted team/role/department channels, full employee offboarding and authenticated browser/device acceptance remain pending. SEC-07 partial; B111/B112 remain gated. PR #63 remains the candidate.


### SEC-07 — team-restricted channels (2026-12-04)
- Previous public-channel production build and 415 Python / 26 frontend regressions confirmed passing (ffc71de).
- Team restriction metadata and central policy service (e9c519d, 606b6f3).
- Enforced team eligibility on thread access, membership, invitations, governance, native team saves and linked team deletion (b57744b, 245452a, b446a92, 9325d13).
- Team-scoped directory, creation and explicit self-join; permission-scoped list/count/alert/mention paths (e74752d, 18093ad, d80e396, 240bb08).
- Restricted channel creator UI with eligible-team selector (f3e69c7); isolated acceptance runner (bfb0053).
- At bfb0053: all 31 isolated security checks passed (6 restricted, 6 public, 19 baseline), job job_01M90XS3NC008Z0JBP6Q9QMDY1. All 415 standalone Python checks, 26 frontend tests and Vite/PWA build passed, job job_01M90XTF5400SVY26FDP1CRFN2 (132 precache entries).
- Updated security roadmap at 06a8bd4. SEC-07 partial: role/department eligibility, provisioning, owner recovery, low-level mutation and concurrency checks remain. Authenticated browser/device tests and B111/B112 release gate remain outstanding; no production change, merge or feature activation. Public/restricted directory remains opt-in.


### SEC-08 / SEC-09 membership lifecycle increment — 2026-12-04
- Discovered that PR #63 was merged before its later commits: version-1 05c396f did not contain the 38-file candidate diff at c6d2b2c. Preserved all tested commits in new branch feature/sec08-membership-lifecycle and PR #64, with merge base integration at 7ac8859.
- Lifecycle service closes all active memberships for a disabled/deleted OneChat agent, preserves message data and existing join bans, resets role/preferences and emits targeted invalidation. Native disabled saves are idempotent; explicit DM reopening restores only the requesting participant's membership at a new history boundary. An incomplete DM is read-only; no sending until both current members are registered.
- Existing moderator can recover orphan ownership under thread lock only when no active owner row exists. No administrative bypass or automatic promotion. UI exposes recovery/read-only state.
- Internal signaling checks the activity sequence against each participant's current membership interval; old sessions cannot be reused after rejoin. Scheduler expires revoked sessions and clears transient signaling. P2P media revocation still needs separate-device acceptance.
- Acceptance initially failed due to noncanonical synthetic OneChat User document names (autoname field:user). Corrected fixture naming, retained assertions for actual native save, membership state, targeted notification, history, old call denial and moderator recovery. All 38 isolated acceptance checks passed at 830bc43 (job job_01M911GJRF00S2PAYEKHNN9HT5). 415 Python tests, 26 frontend tests, compile/diff checks and production Vite/PWA build (132 entries) passed (job job_01M911HRHB000ZNGAXQVGCE8XA).
- Fifteen development work increments: branch reconciliation; membership closure; native disabled/deleted save integration; explicit DM reopen; API integration; server send gate; moderator recovery; signaling interval validation; prior-session rejection; scheduler cleanup; owner projection; native composer/recovery UI; idempotent disabled-state repair; revocation fallback; real-schema lifecycle acceptance and fixture correction. These are implementation increments, not fifteen closed roadmap milestones.
- Production preflight confirmed clean existing B102 c1b79f0, Portal installed OneChat, normal HTTP redirect (job job_01M911K9HP00KDR7P6AMA8B9AR). No live configuration changes or production activation of unvalidated optional features. Authenticated multiuser browser, separate-device media, role/department provisioning, no-moderator recovery and concurrent lifecycle transitions remain open. Record actual deployment separately.


### Release disposition — PR #64
- Merged the verified candidate into version-1 at 1ff791f5978640294d0ff9bae0b1c6285e825cb3. The source tree incorporates the previously missing PR #63 commits and the lifecycle increments; the final pre-merge additions were documentation.
- Portal preflight and scope check succeeded: portal.duocron.com and demo.duocron.com both have OneChat installed on the shared Pilot regular bench (job job_01M911M6Q200VFPG2DKPB5KEM6). Portal followed redirect to HTTP 200; live app checkout remained c1b79f0, clean.
- Portal-only deployment is blocked by shared app code/assets and additive schema requirements on Demo. No live checkout, migrations, backup, feature flags, provider settings or service changes performed. A coordinated two-site rollout requires explicit scope authorization; otherwise isolate the site before deploying. Authenticated browser and separate-device call certification remain open.


### Portal rollout and Demo uninstall — 2026-12-04/05
- Explicit user authorization to remove OneChat from Demo and deploy Portal on the regular Pilot bench. Frappe uninstall preview initially failed because the app's before_uninstall hook deleted roles still referenced by DocTypes. Fixed non-destructive hook, retaining role records for possible external references (PR #65, merge 9711b53). Isolated preview passed and app remained installed.
- Demo database/config/public/private file backup and Portal database/config backup succeeded, both database gzip integrity checks passed (job job_01M917S94A00GQ61YF4DRV1R0P). Only the uninstall fix was temporarily cherry-picked onto old live code (a1476e4); Demo preview and actual native uninstall succeeded (jobs job_01M917XJF300JJWYYDWQ1N8GMD, job_01M917YDR200YGVW9EAJ44B365).
- Demo no longer has OneChat installed; Portal retains OneChat. Production version-1 fast-forwarded from c1b79f0 to 9711b53, source tree identical to built candidate except uninstall hook and documentation. Old frontend rollback copy /home/frappe/onechat-portal-release-rollback.iz6Z2j, database backup retained. Portal full migration and verified candidate asset sync succeeded (job job_01M91839RQ00GP60PB9Q7Z2W8X).
- Actual bench runs systemd, not Supervisor. Restarted six explicitly authorized regular-bench services, all active; Portal maintenance off; Portal and Demo login and Portal OneChat HTTP 200, Demo absence reconfirmed, live Git working tree clean (job job_01M918BQ0V00KSJWYJ1VZQG591). No provider/account settings or optional feature flags changed. Dedicated OneChat voice processes not restarted (no voice engine changes in this release). Authenticated browser and separate-device media certification remain open.


### Post-Portal rollout — SEC-07/08/10 policy and audit (PR #66)
Twenty-two implementation increments, not twenty-two closed roadmap milestones:
1. Additive role/department policy metadata.
2. Unified server eligibility checks.
3. Parameterized SQL eligibility for list/count/alerts.
4. Eligible policy target directory.
5. Validated role/department creation and joining.
6. Capability projection.
7. Restricted-channel moderator removal/self-join ban parity.
8. Native User role-change reconciliation.
9. Optional Employee/Department lifecycle and linked-target protection.
10. Native role/department selector with stale-response guard.
11. Role policy acceptance suite.
12. Membership audit metadata schema.
13. Typed immutable audit projection helper.
14. New DM/group initial membership audit.
15. Public/restricted channel creation/join audit.
16. Invitation/removal audit.
17. Role/ownership/voluntary leave audit.
18. Offboarding/policy revocation/DM reopen audit.
19. History-scoped timeline API projection.
20. Separate opt-in gate for unverified department integration.
21. Keyset-paginated periodic membership reconciliation.
22. Timeline audit UI and real-schema audit acceptance.

All 51 isolated checks passed at 7bf60c9 (38 prior, 7 role policy, 6 audit),
job job_01M918TN8X003WN8VZF2PBAPD9. 415 Python checks, 26 frontend
tests, compile/diff checks and Vite/PWA build with 132 precache entries
passed (job job_01M918WZ190080FJR38Y03CYN2). No production changes after
the successful 9711b53 Portal rollout. Optional department channels
remain disabled pending real ERPNext/HRMS verification; lack of optional
tables was tested, not actual HRMS employee mapping. No automatic
provisioning, moderator-less ownership recovery, conference media or
retention policy certification. Browser/device and concurrency gates
remain outstanding. Audit metadata is forward-only; legacy history is
not reconstructed.


### Grouped unified inbox and internal call readiness — PR #67
User priorities: Raven-style Channels / Groups / Direct messages sections,
and actual agent-to-agent calling. Portal read-only preflight at 9711b53:
12 extension records, internal collaboration and session schema ready,
emergency stop off, voice opt-in off, TURN URLs/secret absent, no
coturn/turnserver service unit found. No production changes.

Implemented 24 code/test increments:
1. Permission-scoped server per-kind paging.
2. Shared section/pagination helpers.
3. Independent section loading/cursors and refresh/revocation epochs.
4. Collapsible grouped list, independent states and create actions.
5. Section-specific new-dialog route handoff.
6. Central readiness reason and sanitized admin checks.
7. TURN URL/port validation, separate short-lived probe credentials.
8. Common readiness authorization for internal signaling.
9. Admin-only rate-limited relay diagnostic.
10. Shared call status labels and browser capability helpers.
11. Call status epoch handling and relay-candidate validation.
12. Dialer readiness reason and recheck action.
13. DM call button readiness explanation.
14. Recheck on reconnect/focus/membership changes.
15. Browser relay-only allocation probe, no mic or call.
16. Internal calling health settings panel.
17. Settings integration independent of WhatsApp account.
18. Exact authorized per-kind count aggregation.
19. Section count display and filtered count distinction.
20. Isolated grouped paging/count/revocation acceptance runner.
21. Section helper frontend regressions.
22. Relay-probe frontend regressions.
23. TURN validation/credential lifetime regression tests.
24. Isolated readiness/authorization/activation acceptance runner.

Roadmaps updated, new INTERNAL_CALL_ACTIVATION.md documents managed relay,
browser allocation and separate-agent two-way audio UAT. Existing active
Portal revision remains 9711b53; no relay provisioning or activation.
419 standalone Python tests, 35 Node tests and Vite/PWA production build
(132 precache entries) passed at 8ea4f11, job job_01M91ANX4X008TQ52C3AWS3S05.
After an initial four-job concurrency limit, all 61 isolated DB checks passed
at 8ea4f11, job job_01M91AWY7K00BZV733AWXHFHJ8 (51 prior + 5 grouped
inbox + 5 internal readiness checks, including fixture rollback). No new
code after the verified candidate; later commits are documentation.
No real TURN allocation, authenticated browser UAT or two-device audio
certification. These are implementation increments, not 24 closed milestones.

### TEL-08 internal media controls — PR #68 (2026-12-05)
Twelve implementation/test increments within TEL-08, not twelve closed
roadmap milestones:
1. Local microphone enumeration following explicit call microphone access.
2. Exact device constraints and audio-only capture with automatic gain control.
3. Connected-call microphone replacement without renegotiating the call.
4. Mute-safe replacement (new track remains disabled until adopted).
5. Failed/stale switch cleanup, preserving the existing device on failure.
6. Device-change refresh and stale enumeration response guard.
7. Explicit remote-audio playback recovery for autoplay-restricted browsers.
8. Connected-call elapsed time display and cleanup.
9. Optional per-call speaker routing on supporting browsers, system fallback.
10. Local inbound jitter and recent packet loss from aggregate audio RTP stats.
11. Stale reject, stats and speaker callback guards.
12. Eleven new standalone frontend tests for media helper behavior and edge cases.

At e312f92: 46/46 Node tests; 419/419 standalone Python tests,
compileall and diff checks passed (job job_01M926BB4E00P7JAB7VZMPJ54X);
production Vite/PWA build passed, 132 precache entries
(job job_01M926A1FN001Q1H7DP6N33TDQ). No new server schema or signaling
changes in PR #68. The underlying PR #67 had 61 isolated DB checks.
Hardware labels/IDs and quality statistics remain local and ephemeral.
No TURN allocation, physical microphone/speaker, or bidirectional audio
certification. Browser support varies; unavailable metrics are unknown,
not a zero-loss guarantee. TEL-08 remains partial. No changes to live
provider settings, activation flags or relay infrastructure. GitHub
issues are disabled on this fork; PR and versioned roadmap are the tracker.

### Shared STUN/TURN installation lifecycle — PR #70 (2026-12-05)
Eighteen implementation/verification increments within TEL-07/TEL-26:
1. Audit Pilot listeners, existing media services and Suite/Meet sources.
2. Host-owned relay registry with permission/symlink/size guards.
3. Site enrollment, explicit opt-out and site override precedence.
4. Internal signaling integration and site-namespaced REST credentials.
5. Admin readiness/source projection and UI.
6. Install/migrate discovery and sanitized site preflight.
7. Serialized host provisioning and input/address/port conflict validation.
8. Single coturn installation with masked pre-auth startup.
9. REST authentication, quotas and private-peer hardening.
10. Local-host egress restriction and scoped UFW rules.
11. Idempotent enrollment without restart/secret rotation.
12. Existing compatible relay adoption without service changes.
13. Single administrator install/migrate/build wrapper with explicit activation.
14. Reusable local UDP/TCP authenticated traffic acceptance.
15. Real Pilot provisioning and successful repeat enrollment.
16. Local authenticated traffic (zero loss), anonymous allocation rejection,
    and external UDP/TCP STUN binding.
17. 12 new standalone tests, isolated DB readiness regression and production build.
18. Shared Meet coexistence, lifecycle, failure/rollback and setup documentation.

Evidence: Pilot coturn 4.6.1-1build4 active/enabled; registry root:frappe 0640;
scoped UFW 3478 TCP/UDP, 49160–49359 UDP, local host egress rule active.
Fresh provision job job_01M927V2F200SEWXFC9DEQ44HR; idempotence job
job_01M927WZY300PHV8WFVK81JXMN local traffic passed both transports; external
STUN job job_01M927Y1VE00HN2J37JZ4PXR5K; anonymous allocation rejected.
431 Python / 46 Node regressions, Vite/PWA 132 precache entries and local
authenticated UDP/TCP data accepted (job job_01M92838FQ00T0E5XQRC2MCY5Y);
5 isolated readiness checks at 5ac4af2 (job job_01M92884SF00F6VWFT0FXZGSYM).
Wrapper dry-run verified; full clean-host wrapper not run end-to-end. The
actual Pilot host setup executed its provisioning helper successfully.
Suite 5848cf7 Meet has its independent SFU; optional TURN example keys
are not consumed by its installed transport implementation. No changes
to Suite or external provider configuration. Cross-network authenticated
TURN data, real browser allocation, two-agent microphone/audio UAT,
TURN/TLS, other host environments and full WhatsApp voice clean-host
automation remain unverified. Local transport tests are not user audio UAT.
Portal activation/deployment is recorded separately.

### TEL-09 — internal call hold/resume
Participant-owned hold flags, monotonically revisioned updates, claim-authorized
RPC, bidirectional audio gating, independent mute, explicit retry after
unconfirmed hold/resume, stale poll protection and terminal cleanup.
Held calls retain exclusive cross-transport capacity. Isolated additive schema
migration and participant-role, revision conflict, capacity and cleanup checks
passed with all synthetic rows rolled back. 436 standalone Python tests and
49 frontend tests passed; Vite/PWA build completed (132 precache entries;
outer Gateway job timed out after build output, artifacts checked separately).
Physical audio/device UAT, call waiting and DND remain pending.

### Internal composer UX and TEL-09 call presence — 2026-12-05

Thirteen implementation/verification increments:
1. Consolidate internal message composer into one Frappe UI surface.
2. Auto-grow the textarea with bounded height.
3. Responsive toolbar and labeled Send action.
4. Quoted reply context and focus.
5. Attachment, mention and voice-note previews.
6. Image-only clipboard paste, retaining ordinary text paste.
7. IME-safe Enter and Shift+Enter behavior.
8. Persistent local composer errors and protect pending send context.
9. Self-service DND for new incoming internal calls only.
10. Server-side DND gate serialized with new call creation.
11. Cross-transport call capacity presence, including held calls/leases.
12. Refresh phonebook presence and disable unavailable dial targets.
13. Additive extension schema migration, authorization and regression tests.

439 standalone Python and 53 frontend tests passed, isolated database
migration and DND/hold/busy/participant security checks passed, with all
synthetic rows rolled back. Production Vite/PWA build succeeded (132 precache
entries). No WhatsApp routing or Meet settings changed. Presence is an
advisory capacity snapshot, not verified online status. DND does not end
existing calls or change messaging/WhatsApp availability. Physical device
audio and authenticated browser visual acceptance remain open. Call waiting
and transfer are not enabled.

### TEL-28–37 agent mobile endpoint roadmap and policy foundation
User requests agent/admin routing preferences, manual call device switching
and simultaneous system/WhatsApp ringing. Added prioritized roadmap and
pure endpoint policy, eligibility, ring planning, race and make-before-break
handoff contracts. 14 new standalone tests passed. No live signaling,
provider requests, settings UI or schema change; outbound BIC and media
bridging approval/qualification remain required, as do persistent
coordinator and profile verification. Existing calls untouched.

### UNI-01–15 conversation unification and WhatsApp mirror foundation
Shared ConversationComposerFrame used by both contact and native
composers; existing external handlers retained, neutral Contact
conversations heading, common IME-safe send behavior. Pure mirror policy
with verified/consented membership, forward-only epoch, local-only
content, native roster, echo prevention, delivery-window and exact
account/sender/quote matching gates. Eight new Python tests; roadmap
UNI-01–15, AGENTS.md and collaboration roadmap updated. No new persisted
settings, no live provider delivery or data reclassification. Full
authenticated visual, feature parity and provider acceptance remain open.

### UNI-02 and UNI-06 / TEL-29 next two increments
Shared responsive conversation header and search control on both native and
external views, desktop and mobile, IME-safe keyboard shortcut, channel icon;
preserve existing authorization/action handlers. Admin-only read-only
candidate review of explicit contact links with conflicts and no verified
classification; shared account/site/agent/sender-bound expiring endpoint
proof contract. 466 Python and 54 frontend tests passed; isolated DB
authorization/conflict/rollback checks passed; production build passed.
Remaining: real UI acceptance, full search/action parity, persistent endpoint
registration/atomic proof consumption, webhook and consent/revocation.
No live mirror or handoff.

### UNI-06 / TEL-29 — persistent pending endpoint registration
Private OneChat Agent Endpoint DocType; owner/account scoped pending
registration, masked projection, separate messaging and calling opt-in
requests, requested call preference, optimistic revision and withdrawal
which clears the stored number. Profile panel and admin contact identity
review UI. New requests cannot mark ownership verified or grant delivery.
470 Python / 54 frontend tests, isolated additive schema/owner/privacy/
inactive-account/revision/revocation checks and production build passed.
Provider-authenticated ownership challenge delivery and atomic consumption,
verified uniqueness, consent revalidation, offboarding and DM sync remain
pending. No provider traffic or existing contact changes.

### Internal call setup hotfix — MariaDB snapshot conflict
User reported QueryDeadlockError on ice_config. Portal Error Log confirms
MariaDB 1020 Record has changed since last read at call-session locking
reads in poll and put_description. Pilot MariaDB 11.8 snapshot isolation
ON, REPEATABLE READ retained. ICE lookup no longer touches heartbeat;
poll writes at most every 5 seconds or on media transition, browser
setup/hold avoids concurrent local polling, known QueryDeadlockError
retries use fresh HTTP transactions (bounded, same nonce/claim/payload,
generation guard). No retries of arbitrary network/permission errors.
Agent-facing failure hides raw API URL. Profile pending registration
explicitly distinguishes ownership verification, administrator policy
and provider calling permission; no approval queue exists.
470 Python / 58 frontend tests, isolated actual 1020 reproduction and
fresh-transaction recovery, ICE claim/membership/read-only and sparse
heartbeat integration checks, existing hold/DND/role/lifecycle checks
and production build passed. Actual two-agent browser audio UAT pending.
No schema, global database settings, provider or Meet changes.

### Self-service WhatsApp proof and stable background refresh
Agent profile now issues a five-minute single-use challenge, opens the
official business WhatsApp chat with a prefilled control message, and
checks verification status silently. Inbound proof requires exact sender,
phone ID, business ID and account-specific signed webhook, a current
challenge and an eligible registered agent. Account lock serializes
ownership uniqueness; revoke/re-register invalidates proof. Control
messages are excluded from inbox and flow ingestion. No outbound delivery
or call routing is enabled by verification. No provider calls during tests.

Loaded empty internal sections no longer flash skeletons; authoritative
keyed snapshots preserve unchanged rows, timeline and drafts on transient
errors; access revocation clears immediately and stale views have bounded
retention. Softphone, internal-call status and WhatsApp call queue/notice
refreshes do not show ordinary background loading states. Reconnect
revalidates without clearing drafts; explicit access revocation retained.
470 Python / 60 frontend tests, isolated additive schema and endpoint
ownership/replay/duplicate/withdrawal checks with synthetic signature
adapter, production build passed. Portal preflight found one configured
active WhatsApp account and no active calls. Actual handset proof and
authenticated browser visual/audio acceptance remain open.

### UNI-07 — conversation-scoped DM consent and timeline
Private OneChat DM Sync DocType stores selected account, revision, consent
epoch and forward-only sequence boundary; each participant's consent is
bound to the verified endpoint revision and current membership interval.
Both agents need eligible opted-in endpoints on the same business account.
Both must consent separately; either can withdraw and invalidate the epoch.
Endpoint or membership changes invalidate saved consent; no history export.
DM menu exposes request/agree/withdraw and stable pending status; audit
events are visible in authorized timeline only. No provider traffic or
live synchronization. 472 Python / 60 frontend tests, isolated DB
membership/consent/revision/revocation/timeline checks, production build
passed. Actual handset/provider and authenticated UI acceptance pending.

### UNI-08 — durable mirror delivery and exact reply correlation
Private OneChat Mirror Delivery DocType stores canonical thread/message,
recipient identity, account, consent epoch, endpoint revision, delivery
state, claim token and unique account-scoped hashed provider identifier.
No message body or raw phone/provider ID duplicated. Internal ledger
primitives plan only post-consent events, deduplicate per recipient/epoch,
claim under thread lock, reject stale consent at claim, record accepted/
failed/uncertain outcomes, advance receipts without regression, resolve
quoted replies only for the original verified recipient/account/current
epoch. No RPC, scheduler, outbound network calls or inbound ingestion wired.
Cancellation of an unsent record happens at the next claim, not eagerly.
475 standalone Python tests and disposable DB integration passed:
forward-only boundary, duplicate planning/claim, monotonic receipts,
exact account/sender reply, stale consent, unknown outcome and rollback.
Before activation: fresh endpoint checks immediately before dispatch,
atomic creation-time enqueue, verified provider eligibility and messaging
windows, signed receipt/reply adapter with inbound event dedupe, crash/
uncertain-send reconciliation, dispatch/revocation race and actual
handset acceptance. No backfill of messages created before activation.

### UNI-08 — transactional enqueue and signed inbound text adapter
New canonical native text messages call a transactional mirror enqueue
hook after insert; duplicate client nonce returns before enqueue, no
backfill, attachments excluded. Release gate hard closed; no configuration
switch can activate it in this increment. Signed inbound adapter parses
authenticated provider bytes, binds exact phone/business/account secret,
correlates known quoted deliveries and checks current sender/consent/
membership. Account-scoped inbound ID hashes deduplicate canonical replies;
only other recipient gets a delivery plan for WhatsApp-origin replies.
Known invalid/revoked quotes are classified blocked, ordinary unrelated
messages classified unrelated; adapter is not wired into the live webhook.
Receipt handling is monotonic. 475 standalone Python tests and disposable
DB checks passed including real synthetic HMAC signatures, wrong secret/
account/phone/sender, replay, no echo, rollback of event and delivery
together, no backlog and revoked quote. All synthetic rows rolled back.
No schema, frontend, live webhook or provider changes. Next: per-account
activation/consent boundary, provider eligibility and window/quotas,
bounded dispatch worker and crash reconciliation, fresh dispatch checks,
safe per-event webhook integration with existing customer path, visible
delivery states and physical handset acceptance.

### UNI-08 / UNI-03 — four delivery preparation increments
1. Dormant outbound text worker prepares attributed plain-text Graph API
   payload, validates recipient/account/consent, requires explicit quota
   reservation callback, commits claim before provider I/O, rechecks in a
   fresh transaction, sanitizes and does not replay uncertain outcomes.
   Pinned HTTPS Meta Graph host, validated version/phone path, no redirects.
2. Conservative account/sender window evidence comes only from signed
   provider inbound timestamps; replay does not extend the 24-hour window,
   cache loss or future/expired timestamps fail closed. Explicit approved
   account allowlist is an additional restriction, not activation.
3. Closed-gate integration in the existing WhatsApp webhook filters known
   mirror replies/receipts, preserves ordinary traffic, verifies the exact
   account signature, rejects known stale/invalid quotes. Closed gate
   returns the ordinary payload without new queries or mirror writes.
4. Native DM timeline includes permission-scoped delivery counts from the
   ledger. Authors see aggregate counts; other participants see their
   own status only. Existing keyed background timeline updates retained.
   No provider identifiers, recipient identities or phone numbers exposed.
478 standalone Python tests, 61 frontend tests, isolated real-schema
signed-envelope/mixed traffic/rollback and scoped timeline tests, and
production build passed. Graph adapter tests mock requests, no live
provider I/O. No new schema. Hard gate remains closed; no scheduled
dispatch. Durable quota reservation, abandoned claim reconciliation,
receipt-before-submit handling, dispatch/revocation concurrency tests,
activation boundary, provider policy approval, real handset and
authenticated visual acceptance remain prerequisites to UNI-09.

### UNI-08 / UNI-05 / TEL-28–30 — fourteen implementation and validation increments
1. Private site-wide communication policy with persisted revision.
2. Admin permission, scoped account access and optimistic update validation.
3. Global requested ringing preference resolution.
4. Override, manual handoff, system-first timer and system fallback policy.
5. Administration > Communication policy settings UI.
6. Separate mirror pilot request and explicit account allowlist restriction.
7. Durable UTC-day quota counter and per-delivery reservation; attempts,
   including uncertain sends, consume capacity; no refunds or blind retries.
8. Unsent planned deliveries cancelled on explicit DM consent withdrawal
   or a new consent epoch, while retaining existing delivery history.
9. Abandoned claims older than ten minutes become Unknown, never resent.
10. Early/late receipt reconciliation with monotonic provider states.
11. Opaque callback correlation by account, original recipient binding and
    committed claim, hashed identifiers retained; actual provider echo
    acceptance not verified.
12. Admin metadata-only delivery diagnostics and bounded explicit recovery
    (max 50 abandoned claims per request).
13. Save messaging/calling preferences without invalidating valid number
    ownership; revision changes invalidate prior DM consent; profile shows
    requested mode under company policy versus effective system-only mode.
14. Shared text quick reply search/picker for DMs, groups and channels,
    permission checked against membership and Quick Reply read permission;
    insert into draft, no automatic send, no attachment or fake contact.

480 standalone Python tests and 64 frontend tests passed. Isolated schema
migration and six real-schema suites passed: reliability policy/quota,
early/late receipt correlation, explicit recovery, preference revision,
native quick reply access, signed mixed-envelope transport, ledger,
DM consent, endpoint registry and proof. Synthetic fixtures rolled back.
No live outbound provider I/O or activation. The worker and mobile
routing remain hard-gated. The admin settings are requested intent, not
permission to enable any external delivery. Quota correctness across
concurrent transactions, early-receipt behavior with actual provider
callbacks, final dispatch/revocation race, active permission and bridge,
and actual handset/visual acceptance remain prerequisites. Explicit
recovery does not claim a delivery succeeded. No scheduler activated.

### Native conversation capabilities — P0/P1/P2 increment
Guard DM call directory lookup against repeated clicks, changed selection
and revoked membership generation; existing server-side authorization and
system calling retained. Member-only mark-unread resets the read cursor
to the latest visible incoming message/call without crossing the join
boundary or affecting other users. Serialize local read acknowledgement
before the unread action, navigate to inbox on success, preserve drafts
created during the request. Copy the existing authorized conversation
route without granting membership. Close quick-reply dialog on access
revocation. Discovery filters by public/team/role/department visibility
and joined-only, returning visibility labels; existing eligible scope,
private exclusion, pagination and join rules retained.
480 Python / 64 frontend tests and isolated real-schema unread and
channel-filter checks passed. Synthetic data rolled back. No schema,
provider or routing activation changes. Browser interaction acceptance
pending. Actual community/topic hierarchy and live mobile routing remain
open; this is an incremental native capability release.

### UNI-05 native unread consistency — 2026-12-06
System-originated call activities without a participant identity now count
consistently in the native Inbox unread filter, grouped totals, and explicit
mark-unread action, matching the existing conversation badge. Preserve
membership and join/read boundaries; no provider or schema changes.
480 isolated Python tests, 64 frontend tests, and disposable database
unread/filter/count/mark-read/mark-unread/nonmember/discovery regression
passed. All synthetic fixture rows rolled back; no real call was placed.

### UNI-05 personal native follow-ups — 2026-12-06
DMs, groups and channels now support a private per-membership follow-up
flag, exposed in conversation preferences, row icon, combined Follow-ups
view and sidebar count. Flags are not shared with other participants,
not mirrored externally, and do not create customer tasks, SLA events,
reminder schedules or timeline activities. Clear on removal, leave,
offboarding or rejoin; existing membership ACLs and filters remain.
Additive member field; old-schema compatibility returns unsupported/empty
without selecting the missing column. 480 standalone Python and 65 frontend
checks, production PWA build, disposable schema reload, private flags and
counts, revocation/rejoin, fallback and prior unread regression passed.
Synthetic fixtures rolled back. Timed reminders, assignments and labels
remain separate native productivity milestones; visual UAT pending.

### P0 TEL-09/12 and UX-02/05 — user PBX acceptance feedback, 2026-12-06
Directed WhatsApp queue offers no longer disappear from the global notice
merely because the authorized target has a conflicting active call/lease.
Show explicit waiting notification, queue count and call-page access;
answer remains gated by capacity and the existing deadline. Other agents,
expired offers and unrelated busy team offers are not promoted. No change
to queue admission, IVR deadlines or actual media ownership. In-call
phonebook now opens beside the internal call panel with internal/external
search and local participant-aware labels; third-party peer details are
not exposed. Existing single-call hold/mute remains unchanged. Added
acceptance requirements for hold-and-answer, swap, ringing redirection,
blind/attended transfer, real conference and direct IVR extension dialing.
481 standalone Python tests, 67 frontend checks and production PWA build
passed. Real two-agent plus WhatsApp handset reproduction, browser/mobile
visual acceptance and exact original disconnect cause remain unverified.

### TEL-09/12/19 — directed queue redirect and direct IVR extension routing
Authorized target of a prepared, provider-accepted, unclaimed personal
queue may redirect to eligible named agent or team. The call row and
current agent are locked; no media detach, no deadline extension, no
source change, no assignment side effect. Private bounded redirect audit
excludes visited agents in the same queue epoch; new explicit IVR fallback
retains its own routing policy. Previous target receives no new private
projection. Queue rows expose authorized redirect capability and remaining
seconds, personal filter, destination dialog and local cross-transport
answer guard. Additive schema; old schema hides redirect action.
Native Dial agent extension node has bounded exact numeric collection,
retries, queue duration and explicit unavailable/no-answer fallbacks.
Administrator-only per-extension external dialing opt-in defaults off,
resolver is private and exact, and queue admission reuses existing matched
contact, account, agent registration and visibility checks. Busy eligible
agents remain queued under current single-call capacity policy. No raw
digits persisted to flow/trace; static prompt readiness and simulator
updated. No provider activation or media architecture changes.
492 standalone Python / 67 frontend tests, production PWA build and
real disposable schema, redirection ACL/deadline/audit/stale target and
extension opt-in checks passed. Synthetic fixture rows rolled back.
Live provider/handset and visual UAT pending. Hold-and-switch, active
internal transfer and conference remain gated on multi-leg media work.

### TEL-02/06/09/12 / UX-02/05 — persistent call controls and personal queue UX
Fetch directed unexpired offers independently of the bounded general call
list, deduplicate and reauthorize; expose directed-to-me separately from
answerability or redirection capability. Show personal queue filter,
remaining offer time and redirect action in the global notice, using a
shared stale-selection-safe dialog on notice and call page. Redirect-only
offers remain visible even if the agent cannot answer. Internal hold/mute,
phonebook, queue and conversation controls remain visible when minimized;
WhatsApp calls can open the same directory while ordinary second dialing
stays disabled. Directory adds sanitized Ringing/Connecting/On hold/On call
state without exposing other call participants; retain Busy capacity gate,
silent stable refresh while open and scoped realtime invalidations.
494 standalone Python / 69 frontend checks, production PWA build and
isolated queue/extension/participant signaling and hold/presence checks
passed, synthetic fixtures rolled back. Browser/mobile/handset acceptance
and real hold-and-switch, internal active transfer and conference remain
pending. No provider or live site changes.

### TEL-09/10/11/16 — safe browser audio and durable two-leg switch foundation
Shared SPA media-ownership fence prevents simultaneous internal/WhatsApp
microphone claims, including stale release; WhatsApp audio gates pause both
directions during pending/held/uncertain requests while preserving mute.
Explicit retry and resume controls and mutation generation prevent old
heartbeats or late responses overriding the current call state. Phonebook
remains visible in collapsed WhatsApp call controls.
A pure revisioned two-leg policy stages hold, muted candidate connection,
media-ready activation, abort, timeout restoration and swap. The private
Call Switch Workspace DocType and trusted store bind the initial internal
leg to the authenticated device claim, persist revisioned state plus
ordered deterministic effect intents transactionally and require exact
confirmed acknowledgements; stale or unauthorized updates and third legs
are rejected. No raw device token, SDP, provider request or scheduler.
504 standalone Python tests, 73 frontend checks, production PWA build and
isolated DB schema/device ownership/CAS/effect journal/rollback checks
passed; synthetic fixtures rolled back. No runtime second-call capacity
override, media adapter, dispatcher, internal transfer or conference
activation. Actual hold-and-answer remains gated on adapter evidence,
recovery dispatch, media and real-device UAT. The prior release dbc3aaa
was deployed on Portal with backup, additive schema sync, shared web and
voice-worker restart, and HTTP/service checks; this foundation is not
part of that deployed release.

### TEL-07/12/28 — shared workline concurrency and outbound contract
Portal Meta phone settings read succeeded; calling is enabled and no explicit
capacity field was returned. Existing inbound call keys, media session keys
and agent capacity are independently scoped. Increased dedicated Portal
preparation workers from one to two and IVR workers from two to four;
registered counts persisted with private config backup. All workers active,
queues empty, Portal HTTP 200; no existing worker or media restart. Existing
16-session media cap retained; no blanket account busy gate or change to
Meta settings. Two synthetic concurrent-lifetime media sessions under one
scope negotiated locally; close of one preserved the other; both cleaned up.
Real disposable DB confirmed one connected agent does not block another
agent reserving a second customer call on the same account. Added exact
provider destination and permission parsing, read-only account/contact-scoped
permission query, and pure outbound connect payload and response validation.
No outbound dispatch or customer permissions requested, no customer calls
placed, no runtime outbound signaling activated. 511 standalone Python tests
passed, including queue configuration, ledger isolation and outbound contracts.

### TEL-10/28 — individual transfer and native outbound permission check
Corrected the outbound permission contract against Meta’s official User Call
Permissions reference (temporary, permanent, no_permission, expiration_time;
accept expiration as documented alternative, fail closed on conflict). Do not
infer explicit permanent consent from the quality-based model’s permanent
status. Explicit action availability and provider limits remain required.
Native WhatsApp conversation header has a permission dialog on desktop and
mobile: on-demand direct Graph permission check, exact conversation/account
scope, agent/contact authorization, five-second Redis throttle and stale
response protection. It does not send permission requests or place calls.
Active WhatsApp call transfer now accepts exactly one named agent or team;
registered/available/authorized agent targets are listed, the original caller
leg is retained via existing detach_agent, exclusive queue target and 120s
answer deadline are persisted, and former owner cannot redirect the offer.
Blind transfer only, no attended consultation or personal WhatsApp ringing;
real media and destination answer UAT remain required. A disposable database
verified active transfer ACL, independent second caller, former-owner denial,
exact scoped Graph GET with a fake response and real Redis throttle. All
fixture rows rolled back. Frontend production build and 73 frontend tests passed.

### TEL-28 — native outbound pilot: fifteen scoped increments

1. Direct outbound WebRTC offer generation in OneChat's Go service.
2. Idempotent answer application and conflicting-answer rejection.
3. Initially held RTP bridge; enable only when both peers are connected.
4. Authenticated, read-only media capability and session-capacity reporting.
5. Bounded configurable media ceiling, default remains 16.
6. Additive per-account outbound feature (off by default; capability gated).
7. Restricted durable outbound attempt schema with exact phone/account/contact identity.
8. Browser-generated per-device claim digest and idempotent reservation key.
9. Shared internal/inbound/outbound per-agent capacity lock.
10. Same-contact duplicate attempt exclusion while different agents/contacts stay independent.
11. Browser media preparation before any provider connect.
12. Fresh Meta permission and a committed one-shot dispatch claim; no ambiguous connect retry.
13. Signed business-initiated answer/status/termination callback routing and bounded early-status reconciliation.
14. Terminal/unknown recovery, exact provider termination, local cleanup and heartbeat expiry.
15. Native conversation dial action, global outgoing call panel, shared microphone gate and busy presence.

All provider traffic uses the existing direct Graph API account; no telephony intermediary.
Source: Meta Business-Initiated Calls, User Call Permissions, and Calls API reference.
Pinned Go 1.26.0 toolchain fetched to private build directory and verified SHA-256
aac1b08a0fb0c4e0a7c1555beb7b59180b05dfc5a3d62e40e9de90cd42f88235.
Go service tests included actual local WebRTC peers and bidirectional RTP,
held-before-ready, duplicate/conflicting answer, media cap and call isolation.
523 standalone Python regression tests and 73 frontend tests passed; production
build passed. Disposable actual Frappe DB verified reservations/device ACL,
two-agent capacity, one-shot provider claim, callback identity, readiness gate,
monotonic terminal status and ambiguous dispatch recovery using simulated
Meta/sidecar transport. All fixture data rolled back. No customer call, new
Meta permission request, provider settings write or actual remote handset test.
Keep outbound disabled until controlled live account/region/permission UAT.
The new private outbound attempt is not yet projected to the unified call
timeline. Outbound dispatch uses the short queue to protect inbound workers;
dedicated outbound worker qualification, outbound hold/transfer, permission
request messaging, personal WhatsApp endpoint handoff, two-call switching and
real concurrency/quality acceptance remain open.

### TEL-28 — outbound usability, history and reliability: 28 scoped increments

1. Typed outbound conversation activity without fabricated chat messages.
2. Outbound history contact/account permission enforcement.
3. Private active-call visibility to owning agent.
4. Exclude cancelled preflight from placed-call history.
5. Merge inbound/outbound timeline with active/missed-review priority.
6. Direction-specific paged outbound history and metrics.
7. Direction-aware call activity cards and customer acceptance state.
8. Contact details call history from unified timeline.
9. Call history direction selector; no misleading outbound IVR journey.
10. Commit-gated, identifier-free outbound activity refresh.
11. Guard late contact timeline responses when switching conversations.
12. Native Meta free-form permission-request payload.
13. Exact business phone and contact permission request authorization.
14. Strict customer-service-window and opt-out checks.
15. Explicit user confirmation and fresh provider permission eligibility.
16. Atomic site/number cooldown shared across agents, retained on uncertain send.
17. Normal message ledger hook with server-only scoped send authority.
18. Permission-request composer, confirmation outcome and message bubble.
19. Dedicated permission-reply parser and exact WABA signature check.
20. Reply deduplication and scoped advisory invalidation, never a cached grant.
21. Durable outbound Held status and verified hold control.
22. Explicit two-peer media-ready resume; heartbeat cannot unhold.
23. Hold state and outbound ownership included in agent presence and admission.
24. Browser mutation fence against stale poll audio activation.
25. Browser setup timeout and cleanup of stale microphone permission.
26. Outbound busy-state parity in incoming notice, call list and directory.
27. Admin read-only native media capacity and worker/account counts.
28. Malformed callback bounds, status correlation, and confirmed cleanup retry.

535 Python regression tests, 73 frontend tests, production build, real Go RTP
hold/resume integration tests, disposable Frappe schema/ACL/lifecycle tests
and permission-request DocType/Redis tests passed. All synthetic fixtures
rolled back, provider send/permission transport mocked. No actual customer
calls or permission requests. The free-form request is pilot-gated and
conservatively limited to one local attempt per 24 hours; Meta independently
enforces its current limits. Redis cooldown is not a permanent consent
ledger. Permission replies only invalidate the UI; fresh Meta GET remains
authoritative. Outbound calls remain opt-in and require live handset UAT.
Known provider calls with unconfirmed termination stay closing rather than
falsely freeing capacity; operational intervention may be needed if provider
termination stays unavailable. Hold does not grant permission to answer a
second call. Outbound transfer, attended transfer, conference, multi-leg
switching and personal WhatsApp endpoint orchestration remain pending.

### TEL-29 — same-workline two-inbound-call pilot: 20 scoped implementation and qualification increments

1. Add hidden per-call device claim digest; legacy single-call clients remain supported.
2. Add per-account two-inbound-call pilot setting, disabled on new installs.
3. Preserve existing account feature and activation checks.
4. Bind a fresh authenticated browser claim at inbound answer.
5. Require the exact device claim for subsequent controls and heartbeat.
6. Clear the device claim on agent transfer.
7. Verify held state from the authenticated media service, not a client boolean.
8. Require both original peers connected and a fresh agent heartbeat.
9. Serialize second-call admission under the existing User row lock.
10. Enforce exactly one held original, same workline, distinct contact and direct personal offer.
11. Block conflicting internal/outbound sessions and other answer leases.
12. Force a bounded reservation for the second call, even when normal reservations are off.
13. Revalidate original held media after candidate negotiation and before provider acceptance.
14. Confirm hold/resume and prevent resume over an active or reserved second leg.
15. Keep separate WebRTC peers and one shared browser media-owner fence.
16. Add hold-and-answer on the incoming notice and queue page.
17. Add foreground/background call controls, swap and independent hangup.
18. Preserve the original held leg on candidate failure; require explicit resume.
19. Fence late async replies, heartbeat failures and abandoned local peer media.
20. Qualify same-workline media isolation with four real local WebRTC peers (inbound/inbound and inbound/outbound) and actual disposable Frappe database ownership/reservation/swap tests.

544 Python standalone tests, 80 frontend tests, full Go tests and disposable Frappe integration passed. The local RTP test uses separate peers and distinct packets; no actual Meta customer call was placed. The same-device pilot supports two incoming calls only, with a direct offer to the busy agent. Ordinary team rotation, internal/outbound cross-transport swapping, conference and personal WhatsApp parallel ringing are not activated. The existing outbound pilot is independently controlled.

### 2026-12-07 — direct customer call invitations
- Extend the existing invitation coordinator and WhatsApp permission dialog: explicit provider restriction reason, native inbound call button, mobile deep link, manual agent/team selection, optional fallback team, 5-minute to 24-hour expiry, cancellation, recent delivery/connection stats and conversation linkage.
- Accept only a signed, exact-account/contact, unexpired, single-use invitation. Ring the authorized target via the existing agent queue and use the selected fallback team or normal published IVR on unavailability/no answer. No provider outbound permission override.
- Reuse the Flow Builder invitation action with optional direct agent. Closed windows require a provider-approved static utility template containing one voice-call button. No automatic template creation or customer sends.
- Live provider acceptance, receipt and direct-agent two-device audio remain manual UAT; the account already had CTA and correlation enabled. Do not claim these checks from unit tests.

### TEL-30 — mixed-direction workline calling: 25 scoped implementation and qualification increments

1. Add independent account opt-in for outbound-to-inbound switching.
2. Check outbound and device-schema readiness before enabling.
3. Extend inbound admission with explicit held transport.
4. Lock the agent before second-call reservation across directions.
5. Require exactly one live outbound attempt and no existing inbound call.
6. Require exact authenticated outbound device claim.
7. Verify provider acceptance, applied answer, fresh lease and media not closed.
8. Confirm both real outbound media peers are connected and held.
9. Require same account/phone, distinct customer and direct personal offer.
10. Reject unrelated active internal calls, other outbound attempts and other answer leases.
11. Force the existing bounded inbound reservation for mixed admission.
12. Recheck held outbound media after candidate negotiation.
13. Serialize outbound hold/resume against incoming admission.
14. Prevent outbound resume over a pending incoming lease or unheld incoming leg.
15. Prevent inbound resume over unheld outbound media.
16. Keep an established pair recoverable after mixed admission is disabled.
17. Remove silent outbound unhold from the connected status poll.
18. Add exact-parent sibling media claim, at most two WhatsApp owners.
19. Share the existing in-memory device claim with the joined inbound leg.
20. Add mixed hold-and-answer on queue and incoming notification.
21. Add confirmed hold-before-resume switching both ways and independent cleanup.
22. Keep the panels separate, show blocked audio accurately, and retain explicit recovery.
23. Add outbound minimize, phonebook and conversation navigation.
24. Add seven server boundary regressions, seven frontend tests and real isolated DB mixed admission/swap/cleanup checks.
25. Requalify existing outbound and inbound DB suites and actual local four-peer media tests.

551 standalone Python tests, 87 frontend tests and full Go suite passed.
Three disposable DB integration checks (mixed direction, outbound lifecycle,
two inbound) passed with simulated provider/media transports. No real Meta
calls or permission requests were sent. The mixed pilot is independently
off by default; it starts with an outgoing call and accepts a direct incoming
offer on the same workline/browser. It is not an inbound-to-outbound
admission feature, a conference mixer, internal-to-external switch, attended
transfer or personal WhatsApp ring. Local WebRTC qualification is not
live Meta or browser handset UAT.

### TEL-31 — reverse mixed-direction workline calling (25 scoped development and verification increments)

1. Reverse mixed-direction admission.
2. Private additive source association.
3. Existing mixed account opt-in and schema readiness.
4. Exact browser claim digest.
5. Fresh agent, provider and held-peer verification.
6. Same workline and different customer.
7. Third-call, internal-call and lease exclusion.
8. Serialized agent admission.
9. Exact-source idempotent reservation retry.
10. Revalidation after contact locking.
11. Held-source check before media preparation.
12. Held-source check before queueing.
13. Serialized outbound worker claim.
14. Source check before provider permission GET.
15. Source check after permission GET, before provider POST.
16. Source check before initial audio activation.
17. Independent continuation after original caller ends after dispatch.
18. Bounded failure-stage projection.
19. Reverse capability in contact permission preflight.
20. Shared browser media claim for a held inbound call.
21. Third local leg prevention.
22. Hold and call customer in permission dialog.
23. Explicit recovery and conflicting control prevention.
24. Ten new Python and five new JavaScript boundary tests plus isolated reverse call lifecycle.
25. Existing outbound, inbound and mixed call regression qualification and local WebRTC media suite.

561 Python tests, 92 frontend tests, full Go suite, four isolated Frappe database scenarios and production build passed. Provider calls and media transports in the DB tests were simulated. No live customer calls or permission messages. Existing mixed pilot controls both directions and remains opt-in. Same browser, same workline and two distinct customers only. Pending or ambiguous outbound dispatch still occupies capacity until cleanup. Actual Meta handset and production-load qualification, internal/external switching, mobile endpoint orchestration, attended transfer and conference remain outstanding.

### Mobile TEL-31 — private provider permission readiness

25 scoped implementation and verification increments (not a live mobile bridge release):
1. Owner-only live permission endpoint.
2. Verified registered-agent requirement.
3. Exact account access and hidden-account checks.
4. Exact endpoint/owner/account/phone/WABA association.
5. Explicit calling opt-in requirement.
6. Reject own business number as handset endpoint.
7. Require current outbound calling configuration and no emergency stop.
8. Restrict provider transport to configured official Graph URL and valid API version.
9. Reuse official per-business-phone call permission GET.
10. Bounded provider response projection and error codes.
11. Per-agent five-second cooldown.
12. Revision-bound observation cache.
13. Bind observation to company-policy revision.
14. Expire observation after at most 60 seconds.
15. Expire temporary permission at the earlier provider expiry.
16. Recheck registration and account after provider I/O.
17. Owner-only signed permission reply invalidation, independently of CRM contact.
18. Opaque invalidation epoch prevents stale in-flight GET restoring evidence.
19. Profile permission-check controls and business-profile grant guidance.
20. Expiry and permission-change UI invalidation.
21. Clear late responses on account/revision change or unmount.
22. Admin account-scoped bounded readiness aggregates.
23. Nine new backend contract tests.
24. Isolated database/Redis tests for authorization, throttling, revocation and invalidation.
25. Existing endpoint proof/customer permission and full standalone regression checks.

570 standalone Python tests, 92 frontend tests and three isolated DB scenarios passed. The new endpoint does not place calls, request permission messages, create a customer contact, or alter routing. No live Meta GET has been made in testing. A quality-based provider permanent status may indicate default callability rather than an explicit permanent grant; the separate verified ownership and OneChat consent gates remain required. Observations are diagnostics, never authority to start a leg. Browser calling remains effective system-only for personal endpoint preferences; bridge/context approval, durable leg execution and actual handset/parallel ring acceptance remain pending.

### Mobile TEL-32 — private persistent endpoint race journal (2026-12-08)

Eight scoped implementation and qualification packages:
- Strict bounded race state, independent epoch and candidate identities.
- Additive private OneChat Mobile Call Race DocType with unique parent.
- Serialize mutations under agent, parent and journal locks, with exact revision checks.
- Revalidate direct queued parent, workline, current endpoint and policy revisions, existing capacity and consent.
- Separate selected from active; ordered isolation of the losing candidate before activation.
- Confirm only exact journal head, reject stale acknowledgements, and supersede expired selection with close intents.
- Ten new standalone boundary tests and disposable database qualification of selection, revocation, ordered effects and teardown.
- Existing mobile permission, ownership proof and reverse mixed-call integration regressions.

580 standalone Python tests passed. Four isolated database scenarios passed (new race journal, mobile readiness, endpoint proof, reverse mixed lifecycle); simulated effect confirmations and provider responses only. No frontend or Go source changed. No live provider calls, scheduler, dispatcher, or routing activation. The new private journal is not used by the existing browser answer flow. Actual concurrent transaction/load qualification, parent reservation/capacity integration, a durable effect executor with revision fencing enforced in the media service, verified provider/context approval, actual media isolation, provider callbacks, parallel and fallback ringing, and make-before-break handoff remain required. The selected/active states in tests are synthetic journal states, not live media. No user-facing activation switch is added.

### Mobile TEL-33 — isolated three-peer media and journal effect execution (2026-12-08)

Twelve scoped implementation/qualification packages:
1. Add a separate default-off Go mobile media pilot; no production launcher flag.
2. Bind exact parent, epoch, both candidates and a maximum 45-second offer deadline.
3. Reserve one additional media capacity slot per bound race.
4. Negotiate the system candidate with exact scoped SDP; reject legacy offer bypass.
5. Generate and apply independent handset SDP, idempotent exact answers.
6. Keep both candidates audio-isolated before a confirmed winner; forward only to/from the active candidate.
7. Validate canonical cross-language effect IDs, revision and candidate; ordered isolate/activate/close.
8. Fence concurrent conflicts, stale activation, legacy control bypass, and sweep expired candidates.
9. Store immutable business phone identity and deny a second nonclosed race for the same agent.
10. Add strict signed Python media adapter and read-before-retry effect proof.
11. Execute already-committed journal heads under the parent lock; require independent trusted activation authorization, exact signed status and ordered acknowledgement.
12. Test real local three-peer WebRTC RTP in both winner directions, concurrent/expiry fences, ten Python adapter boundaries, and isolated DB execution plus existing call regressions.

590 standalone Python tests, five isolated database scenarios, full Go suite and targeted Go race detector tests passed. Both local media winner scenarios passed twice on rerun and in the full suite; the first browser-winner attempt had an ICE connection timeout. Synthetic RTP markers, not spoken-audio quality or Meta handset acceptance. No frontend change. The production launcher does not enable MobilePilot and the Python executor has no live call sites or scheduling. No provider calls or messages were sent. The new media peer is not a mixer or a make-before-break switch of an already connected call. Capacity is reserved until parent close; expiry closes candidate media only, not the parent/provider call. No legacy hold/resume/detach in mobile mode yet. Actual provider approval, parent reservation integration, signed provider callback binding, permission revalidation adapter, scheduled durable effect/cleanup dispatcher, live handset and load acceptance remain required. Journal executor must run only on an already-committed head and commit the acknowledgement before dispatching the next head.

### Mobile TEL-34 — private provider-leg lifecycle and signed callback adapter (2026-12-09)

30 scoped implementation and qualification increments, not 30 separate production features:
1. Private provider-leg DocType.
2. Unique candidate correlation.
3. Unique parent association.
4. Immutable agent/account/phone/WABA/epoch and revision association.
5. Scoped destination digest without storing raw handset number or SDP.
6. Separate provider/context pilot and explicit account allowlist.
7. Exact existing race and direct parent authorization.
8. Reject self-dial to the customer or own business number.
9. Idempotent private reservation and pre-dispatch cancellation.
10. Reject known customer-outbound correlation/provider identity collisions.
11. Block new mobile race while prior provider ownership is unresolved.
12. Live permission check before media binding.
13. Exact candidate media binding and secure SDP preparation.
14. Repeat permission and identity checks before provider dispatch.
15. Durable Dispatching claim before irreversible provider connect.
16. Never replay ambiguous or expired dispatch.
17. Bind returned provider identity without reopening terminal state.
18. Exact callback routing by provider ID or candidate correlation, never destination alone.
19. Verify exact business/phone/number scope; numberless event only for known provider ID.
20. Separate provider acceptance and SDP answer state from real media readiness.
21. Preserve terminal closure against duplicate/late acceptance.
22. Stage journal close after terminal event for the selected mobile leg.
23. Select mobile candidate only with fresh permission and signed connected-media proof.
24. Fresh activation authorization under the existing effect executor.
25. Close selected mobile media through the journal before provider teardown.
26. Exact original account/provider binding for known-leg cleanup.
27. Bounded reconciliation step; never redial unresolved attempts.
28. Private signed raw-envelope adapter with bounded entry/change/event parsing and exact WABA verification.
29. 21 new standalone tests and extended isolated persistence, reservation, cancellation and synthetic late-event checks.
30. Full standalone and five isolated DB regression scenarios; release documentation and additive schema deployment.

611 standalone Python tests passed. Five isolated DB scenarios passed with synthetic provider status and media proof; fixtures rolled back. The complete provider POST/callback lifecycle was not exercised as one real DB transaction sequence: the combined test command was rejected by the execution environment; separate focused mock-transport and isolated DB tests passed. No real Meta calls, permission requests, messages, or handset media tests. No live webhook integration, scheduler, browser answer lease integration or production activation. The provider adapter and executor are private, disabled by default and not reachable from current routing. A durable worker must commit journal state before effects; account revocation/cancellation races after the irreversible provider claim, concurrent cross-transport capacity integration, parent lifecycle/lease, signed callback dispatch integration, unknown-call reconciliation and actual provider acceptance are still required. A timed-out provider attempt may remain unresolved until a matching signed event or operator reconciliation; no automatic redial. This release does not implement manual active-call handoff, actual parallel/fallback ringing, attended transfers or conferencing. No frontend or Go source changes relative to PR #101.

### Mobile TEL-35 — P0 direct customer endpoint runtime (2026-12-09)

Review branch: feature/mobile-admission-dec09. No merge or Portal deployment in this round.

- Bind the immutable original provider media session identity rather than the hashed database parent name. Verify exact site, account, phone and parent mapping.
- Route recognized private business-initiated events through the existing signature-verified webhook boundary; ordinary outbound events retain the legacy path.
- Share mobile ownership with inbound, outbound, internal and mixed-call capacity checks. Deny legacy answer, redirect and transfer of a privately owned parent.
- Persist an exclusive parent answer lease, scoped browser device digest and bounded ring schedule. Respect the original IVR deadline. Parallel and browser-first fallback schedules, including early authenticated browser decline, are implemented.
- Add authenticated browser reserve, scoped SDP offer, poll and cancellation operations. Browser audio stays gated until the promoted ordinary call is confirmed; a losing browser cannot hang up the handset winner.
- Add a default-off dedicated worker for direct queued customer offers, fresh permission preflight, committed reservation, candidate dispatch, readiness selection, ordered journal execution, active handset heartbeat and bounded recovery. Scheduler enqueues only when the explicitly configured dedicated mobile worker is available. No generic ERP/IVR worker fallback.
- Project a confirmed winner into the existing call ledger, retire promoted browser calls to normal controls, and close or release an expired/failed parent safely. Exact signed media absence is distinct from a timeout.
- Media service retains release/promotion tombstones, releases extra media capacity, restores ordinary IVR/browser controls after isolation, and fences stale mobile operations. Signed probe does not create sessions. Existing media pilot remains off unless explicitly configured. Local RTP tests cover both winner directions, isolation, system promotion and legacy hold/resume.
- Add focused admission, identity, callback, timing, recovery, worker and browser-polling tests. Existing isolated database tests now verify the durable lease and shared capacity fence.

Scope and release limitations: implementation candidate only. All provider and media proof in Python tests is synthetic. The combined end-to-end runtime DB test command was blocked by the execution environment; its intended complete browser/mobile winner sequence was not run. Actual dedicated worker provisioning, concurrent load qualification, real Meta permission/approval and handset end-to-end acceptance are outstanding. No live provider calls/messages, no production config or schema change, no merge. Strict handset-only routing, mid-call handoff, attended transfer, conference and cross-transport switching of an active handset leg remain outside this pilot. Existing customer/browser calls are unchanged with the runtime gate off. Provider GET latency and permission action quotas must be measured in the pilot; the 45-second hard window is not extended for slow upstream calls. The feature is not yet release-qualified for enabling on live accounts.

### Mobile TEL-35 — P0 closeout regression increment (2026-12-09)

- Merged the independently reviewed opt-in Order Cases preview (#69; Order Desk #97 dependency is already merged). Three wrapper tests and the current frontend suite passed; same-site live integration remains disabled.
- Extended the isolated DB fixture to use actual ledger-derived keys and exercise the complete application runtime browser-win and handset-win paths, parent projection/promotion, active handset heartbeat, signed-event cleanup, owner-only active handset projection and termination, exact token and wrong-agent rejection. All synthetic records roll back.
- Reserved a five-second IVR cleanup allowance inside the original offer deadline. The IVR worker may wait briefly for signed release without holding a transaction; no silent extension of the answer window. Invitation and IVR no-answer workers retain responsibility for their original fallback path.
- Added a distinct pre-provider Preparing claim. Slow permission GET and ICE offer generation no longer hold the user/parent transaction; separate dedicated dispatch queue and exact stale-claim revalidation prevent late sends. Tested browser selection during the permission GET and ambiguous one-shot provider POST.
- The opt-in queue registration tool can register dedicated mobile runtime and dispatch queues without affecting existing queue definitions or enabling the site. Runtime checks both queues. Actual host provisioning and load qualification are deployment gates.
- Added owner-only handset panel, ending confirmation, stale status and dialer/answer admission UI. Legacy browser hold/resume/hangup/heartbeat cannot manipulate a privately owned call before retirement. The handset retains its own audio/mute controls.
- P0 code is safe to merge with all pilot gates off. No production configuration change or live Meta call is made. Actual provider approval, handset audio, provider callback and concurrency/load acceptance are required before enabling.

Remaining P1/P2 are tracked separately; no claim of completed mid-call handoff, attended transfer or conference.

### 2026-12-09 — TEL-36 strict direct handset routing and operations
- Additional opt-in `onechat_mobile_whatsapp_only_pilot` gate, restricted to prepared, provider-accepted direct queue offers on the existing approved account/runtime scope. Legacy reservation/answer eligibility denies those offers until exact authorized fallback. Existing private candidate path allows browser fallback only after the provider leg closes and policy permits it.
- Worker preflight denial may publish a one-off browser fallback grant, bound to parent, account, agent, queue/deadline and current policy/endpoint revisions. No grant on strict no-fallback policy; no automatic redial. Worker loss before preflight still follows IVR no-answer; provisioning is mandatory. All gates default off.
- Settings communication policy: explicit admin/account-scoped aggregate ledger counts, unresolved cleanup, configured gates, signed local media capability and arbitration/dispatch worker counts. No handset numbers, provider IDs or agent identities. Historical counts are not live acceptance.
- Qualification: 655 Python tests, 96 frontend tests, isolated DB runtime winner regressions, strict preflight failure + exact fallback and scoped aggregate tests; synthetic records rolled back. No live provider calls or deployment. Mid-call handoff both ways, media-anchored internal/external switch, attended transfer, multiparty audio and fully consolidated softphone remain open.

### TEL-37 increment — active media handoff primitive, global softphone and analytics (2026-12-09)
- Real local WebRTC make-before-break handoff primitive preserves the current caller/source RTP path while an isolated alternate endpoint negotiates, and atomically switches under the forwarding mutex after both sidecar peers are connected. Exact epoch/candidate/effect identity, bounded lifetime and repeated handoff count, stale command rejection, abort/expiry preserve the original source. No HTTP entry point, provider dispatch, or production activation. The existing durable incoming-race journal and Meta provider leg still need a separate active-handoff transaction and signed adapter before this is a complete feature.
- Bidirectional actual local RTP-marker test covers browser-to-handset, handset-to-browser, abort, timeout and stale epoch. The first race-instrumented test exposed a test synchronization gap (remote ICE readiness preceded sidecar readiness); the corrected test independently waits for both and passed. Full ordinary Go suite passed prior to that test-only synchronization fix. No real Meta call.
- Unified global active-call workspace docks existing inbound, outbound, handset and internal controllers without remounting their audio owners or changing server admission. Common phonebook/queue shortcuts and typed parent deduplication; retained incoming notifications and individual controls. The existing external phonebook now opens the native permission/call-invitation dialog for WhatsApp contacts; no alternative dialing path or fabricated capability.
- On-demand bounded period analytics across inbound, outbound and participant-scoped internal calls, including connection rate, duration, daily volumes and per-transport counts. Existing account/team/contact and internal membership/history cutoffs enforced; hidden account filters respected. At most 500 source rows per transport before ACL filtering; no raw counts of inaccessible records or identifiers, no exhaustive total claim, no background polling.
- Verification: 659 Python and 98 JavaScript tests; actual disposable-DB analytics ACL, membership cutoff and rollback; full ordinary Go suite, corrected focused Go race test, production frontend build. Logged-in/browser layout acceptance remains outstanding.
- Still open: signed active handoff coordinator, Meta live acceptance, independently anchored internal/external hold and swap, attended transfer, conference media mixing and actual deployment. No claim of P1/P2 completion.

### TEL-38 — full-period cross-transport analytics (2026-12-09)
The existing fast sample remains available. The on-demand full-period report scans fixed creation-time bounds using a server-side keyset cursor, at most 150 source records per request; each page reapplies external account/team/contact ACLs or internal participant and history-cutoff permissions. Opaque short-lived continuations bind the user, period and scan direction, never exposing source identifiers or raw counts of inaccessible records. The client merges exact sums/counts for weighted averages, daily totals and status counts, and can cancel without issuing further pages. Completed scans have no fixed 500-record ceiling; they are live evaluations, not atomic DB snapshots. Partial/cancelled scans are labeled. No scheduler or provider I/O.

### TEL-39 — signed active handset return candidate (2026-12-09)
- Independent default-off sidecar handoff gate and signed bind/offer/answer/status/finish protocol. Exact previous media epoch/revision, candidate identity, effect digest and actual source/target connection, bounded capacity, stale and legacy negotiation rejection. Both directions verified by local real WebRTC RTP through the signed HTTP route, including rollback and expiry.
- Default-off owner-scoped handset-to-browser active return API, private durable return intent on the original race, existing browser device claim and media gate, explicit move-to-browser UI, worker revalidation and promotion. Provider leg stays bound to the source until confirmed promotion; late terminal events are reconciled against exact media proof. Aborted handoff advances the original source epoch without a new provider dial. No raw endpoint, SDP, or device token persisted.
- The new integrated DB/schema acceptance test command was rejected by the execution environment; only focused return mock tests and the existing real DB regression (without new return fixture) passed. Real Meta handset, integrated DB/worker and browser acceptance remain required. No merge of the active return candidate until these checks. No production config changes. Separate browser-to-handset provider orchestration, internal/external switching, attended transfer and multiparty conference remain open.

### TEL-39 follow-up — browser-to-handset active move candidate
Added a separate opt-in `onechat_mobile_active_move_pilot` path for an ordinary connected inbound browser call, exact source device ownership, single-call capacity, fresh verified endpoint and manual policy, durable source-preserving preparation, existing one-shot provider dispatch and signed callback reuse, signed atomic target switch and explicit abort/restore. The source browser remains audible until the media target is ready. UI exposes move/cancel only when the advisory gate is available. The first version rejects any parent with a previous mobile race/provider leg; historical-leg rollover and repeated round trips are not implemented. No live provider calls, schema acceptance or deployment. Both move and return require independent integrated DB/worker and browser acceptance. Keep the PR draft; do not enable any pilot gates.

### TEL-39 qualification and repeated active handoff (2026-12-09)
Confirmed closed provider legs are retained under their unique candidate/provider keys; parent index permits multiple historical legs. Rollover rechecks all old legs are closed and termination-confirmed under the current agent and parent locks, limits each parent to four handset legs, and requires the signed current ordinary media origin. Late terminal callbacks for historical closed legs are consumed without changing the current race. The sidecar can rebind a promoted or released browser only at the exact previous epoch/revision and with independent capacity admission. Both handoff directions reconcile a committed target even after a delayed response caused an abort intent. Integrated disposable MariaDB acceptance covers active move, return, cancel, exact device and agent ownership, late terminal callback and historical rollover; fixtures rolled back. Full ordinary Go suite and signed media race test passed, including promotion origin and capacity regression. No Meta traffic or deployment. Keep all existing pilot flags off until account approval, dedicated workers, and logged-in real device acceptance. Internal/external switching, attended transfer and conference remain separate P1 work.

### TEL-32 — anchored internal/external switching (2026-12-09)
- Native signed two-party internal sidecar namespace; independent pilot and
  capacity, participant/device-bound offers, verified connected/held status,
  terminal cleanup, no persisted SDP and existing P2P behavior when disabled.
- Exact-device internal + inbound/outbound pairing, source hold verification,
  reservations, revalidation, explicit swap and independent hangup; no third
  leg or unverified resume. Phonebook and incoming-call controls integrated.
- Isolated MariaDB anchor schema/authorization, actual inbound reserve/answer,
  bidirectional swap, independent hangup and rollback verified with simulated
  provider/sidecar responses. Actual local WebRTC signed RTP hold/isolation and
  race tests passed; production frontend build passed. No live account traffic
  or production configuration changes.

### TEL-09 — directed internal waiting over a sole external browser call
Default-off internal waiting gate, with the existing anchored internal and cross-transport gates. An idle caller may ring an occupied recipient with exactly one eligible established inbound/outbound browser leg. One bounded offer at a time; current DND and available status rechecked at answer. Durable exact source identity, no third call, no replacement leg, exact device and signed held-media proof before connection. Idle answer allowed if original ended and no replacement/lease exists. Directory hint, incoming notification and countdown, explicit Hold and answer, decline and existing expiry. Failed answer leaves source held for explicit resume. Disposable DB test covers actual start/answer/swap, wrong device/source, third-call denial, decline, expiry and ended-source answer with fixture rollback. Internal-on-internal waiting and handset-only waiting are not supported by this increment; live-device acceptance remains pending.

### TEL-33 — attended transfer application workflow (2026-12-10)
Private durable transfer intent on the inbound call, exact source and receiving consultation device claims, ordered party locks, target contact/team authorization and explicit target consent. The source holds the customer and establishes an anchored internal consultation; Transfer to consulting agent asks the other agent to accept. Target holds consultation, prepares a muted candidate using the existing browser controller, and exact signed connected proof stages commit. Confirmed commit transfers ledger ownership and retires the consultation. Decline/cancel preserves held source; uncertain effects remain reserved and reconcile against signed status or exact unbound proof; recovery keeps the target reserved even if admission is disabled. The recovery scheduler enqueues bounded deduplicated jobs. A revoked recipient after ambiguous commit fails closed instead of restoring detached source. Independent default-off site and sidecar gates; no provider dispatch. Five focused recovery/identity tests, isolated MariaDB workflow (simulated provider/media), existing regression suite, frontend build and actual local signed media tests qualify development, not live Meta/browser UAT. Scope: inbound WhatsApp browser to an authorized consulting agent; outbound/internal-only transfer and conferencing remain open.

### TEL-16 — bounded mix-minus PCM core (2026-12-10)
A standalone Go media primitive provides independent per-listener audio
frames for up to four seats, self-audio exclusion, safe 32-bit mixing,
independent mute and bilateral hold, missing-frame silence, seat
revocation, room isolation and monotonic ticks. No stored speech, new
dependency, HTTP route or existing media behavior change. Focused normal
and race tests passed (four tests); isolated four-seat PCM benchmark
approximately 47 microseconds per 20 ms frame on Pilot (excludes codecs,
RTP, network and scheduling; not a production capacity measurement).
Codec integration, jitter/egress fencing, actual multiparty media, durable
participant orchestration and consent, browser UI and live qualification
remain pending. Conference is not a user-visible feature yet.

### TEL-16 — Opus and four-peer packet qualification (2026-12-10)
Added isolated pinned libopus build profile (Ubuntu noble amd64),
independent per-participant encoding/decoding, explicit PLC, bounded
RTP reordering and timestamp/SSRC validation, generation-scoped one-shot
egress with codec-history reset on mute/hold/removal. Focused PCM and
codec tests passed; encoded four-tone mix-minus and actual four-peer
local WebRTC audio test passed. No host package installation, no
HTTP or application admission route, no production conference feature.
Remaining work: signed room ownership and transport lifecycle,
durable application admission/consent/roster/moderation and UI,
end-to-end network and capacity qualification.
Both full ordinary and Opus-tagged Go regression suites and focused
race-instrumented conference suite passed. A log-summary shell command
failed after the tests because of its multi-file tail syntax; all three
individual test logs report success.

### Qualified internal calling defaults — 2026-12-10
Four internal feature activation keys changed to default-on with
explicit opt-out. The two corresponding Go launcher switches also
default on; existing true/false semantics retained as rollback.
Schema and signed capability checks gate availability; ordinary
unpaired calls preserve compatibility fallback and paired calls
fail closed. No relaxation of provider, identity, media or capacity
checks. 681 Python tests (53 suites), full Go tests and candidate
binary build, disposable MariaDB internal waiting and attended
transfer workflow regressions passed; all fixture writes rolled back.
Actual logged-in browser and live provider/device acceptance remain
pending. Conference and handset-provider prerequisites remain separate.

### TEL-16/17 — internal conference room workflow (2026-12-10)
Added signed participant-isolated WebRTC conference transport and bounded
room/candidate lifecycle; private durable Frappe conference and participant
records; original membership epoch/role restrictions, exact device claims,
explicit join and fresh authorization, capacity fences across transports,
invite/decline/mute/hold/resume/remove/end and uncertain cleanup. Native
group/channel header starts a room, global call workspace handles invitations,
roster and controls without remounting audio on minimize. Conference activity
participates in native timeline and conversation filters. Managed tagged
Opus candidate build script checks pinned package digests and includes
libopus licensing; no host package installation. No external provider
conference or active two-party conversion. Live multi-device browser UAT
remains necessary.
Validation: 681 Python tests, 106 frontend tests, production frontend
build, disposable MariaDB workflow and fixture rollback, tagged Go
suite, signed conference/media race suite, and final ordinary Go suite
passed. One ordinary run alongside tagged/race/build work timed out in
the existing internal-anchor ICE test; the serial ordinary rerun passed.

### TEL-33 — outgoing WhatsApp attended transfer (2026-12-10)
Implemented outbound transfer with the shared signed recovery algorithm,
additive private intent fields, source/target locks, exact original provider
identity, independent scope checks, guarded old device and late commit
reconciliation. Browser adopts existing call through an isolated candidate,
not through outbound dial; call history includes transfer count. Local
inbound and outbound signed RTP tests, tagged full Go suite and focused
race run, both disposable MariaDB workflows with rollback, 681 existing
Python tests plus six new focused tests, all 106 frontend tests and build
passed. Live Meta/browser acceptance remains outstanding.

### 2026-12-10 — Internal call waiting and second internal leg
- Hold and dial a second idle internal agent, or receive a directed waiting offer while on a sole internal anchored call.
- Same-device claims, signed held-media confirmation, User-row serialized admission/resume, two-leg limit, exact waiting source, no external third leg, separate browser peer instances and explicit switch controls.
- Existing internal/external switching remains supported. Both disposable DB waiting workflows passed with mocked signed media; 687 Python and 107 frontend tests passed. Actual multi-browser audio acceptance remains pending.
- Internal-to-internal attended transfer and conversion of existing calls to a conference remain separate work; this is the prerequisite two-leg admission, not either of those features.

### TEL-16/17 — phonebook conference entry and handset readiness
The phonebook now selects two or three internal agents and creates an
explicit private group with a conference history in the same transaction;
the group/room nonce is stable and a changed roster is rejected. An active
conference host can invite eligible existing conversation members from the
phonebook. The four-seat limit, microphone ownership, explicit consent and
all membership protections remain. The handset Profile and communication
settings now derive bridge readiness, effective mode and failure reasons
from local schema, account qualification, dedicated workers, signed media
capability and a recent endpoint permission observation, instead of fixed
disabled placeholders. No provider traffic or account approval changes.
688 Python tests across 54 suites, 107 frontend tests and the isolated
conference ledger/phonebook workflow passed, including fixture rollback.

### Assignment-only inbox and customer chat notifications (2026-12-10)

"Own conversations" now excludes the unassigned pool and same-team chats
assigned to another agent. New installations default to Own conversations;
admin and manager external inbox oversight stays independent of alert
eligibility. Broader visibility modes remain explicit administrative choices.
The selected Portal setting is Own conversations, with existing ownership
unchanged. Unassigned chats require routing or supervisory assignment.

Customer-chat notifications now independently require current explicit owner
assignment, including frontend sounds, desktop alerts, message web push,
repeat reply reminders, customer-note mentions, payment alerts, SLA reminders
and old notification log rows. Reassignment invalidates the notification
feed; delayed events are rechecked. Internal conversations and calling
retain their existing separate membership, device and route authority.
New contacts explicitly created by an ordinary authenticated API agent in
Own mode are assigned to that creator; existing contacts cannot be claimed
through that creation path. Direct contact edits invalidate access and
contact merge no longer broadcasts a removed contact ID to a shared room.
Validated disposable DB native list, direct history denial, supervisory
oversight, feed count/links, owner-only alerts, push and reassignment;
all fixtures rolled back.

Future: Customer Portal Raven-to-OneChat migration is separately tracked
in customer-portal PR #180. Do not replace Raven before staged customer
identity, ticket/thread membership, history and attachment migration tests.

### Explicit inbound call routing under strict chat assignment
Separate live voice route authorization from customer chat/history access.
An eligible registered agent within the account scope can accept an
unexpired direct/team IVR offer, receive a blind or attended inbound
transfer, or redirect an exclusive queue offer. The connected owner retains
call controls even if the chat is assigned elsewhere. Call projections
redact contact IDs when chat access is absent, and history/journey APIs
continue requiring chat permission. Existing customer message alert and
inbox rules are unchanged; routed voice alerts are not chat alerts.
Direct invitation sending remains chat-authorized; destinations may be
eligible call recipients. Automatic IVR assignment remains opt-in,
non-overwriting and dependent on confirmed connection and role/team scope.
Validation: 688 Python tests, strict Own-mode disposable PBX queue workflow,
inbound and outbound attended-transfer regression fixtures passed.
Outbound initiation and outbound transfer scope are not widened by this
change. Real provider/device acceptance is still required.

### Outbound attended transfers to non-owners (2026-12-10)
An explicitly consented attended transfer may preserve an accepted outbound
WhatsApp provider leg for a registered, account-qualified agent who cannot
read the customer conversation. The durable transferred owner and exact
device retain live control; account, original provider identity and exact
destination are revalidated. New outbound calls, permission requests and
history remain subject to existing contact visibility; public call metadata
redacts the inaccessible contact and the conversation button is hidden.
No provider redial or ownership reassignment. Disposable Own-mode database
workflow passed (decline, abort, commit, stale device denial, non-owner
heartbeat/hold, new-dial denial, history denial and disabled-contact closure).

### Internal attended transfer — signed splice and unified call controls
Two anchored internal browser calls may be transferred without a third
dial: the transferor holds the first leg and consults the second agent.
Both receiving participants explicitly consent; a private durable intent
reserves all three identities and their exact device claims. A signed,
idempotent sidecar splice retains the two receivers' WebRTC peers, retires
both original media keys and holds the successor until the new ledger and
private DM history have been committed. Expiry or cancellation fences late
effects. No chat membership is expanded. An uncertain splice remains
reserved until verified closure or commit; the successor never resets
the original media session lifetime.

UI: a contextual transfer action on the consultation call, two-party
consent panel with countdown, clear transferring state, disabled stale
controls, compact minimized call controls and collapsible audio device
settings. No new audio capture is needed for the receiving peers.
Validation: 688 Python regressions, 110 frontend tests, default and
Opus-tagged full Go suites, focused four-peer WebRTC/race test, and
disposable real-schema internal transfer workflow. Physical devices and
production user acceptance are still separate.

### Active internal call to conference
The active internal call panel offers Add people to call, with a searchable
directory of up to two available additional agents. The original call is
held and the existing partner sees the exact invitation roster and can
agree or decline. Only after acceptance does the coordinator allocate
a private group and signed held mixer seats. The original browser peers
and device claims are retained, with continuous RTP sequence/timestamp
space and no new microphone permission or SDP negotiation. Once the
conversion and ledger are confirmed, the conference panel takes ownership
of the existing media. Invitees receive the normal conference invitation
only after durable adoption; rejected or expired pre-commit requests
preserve the original call, which can be resumed explicitly. Existing
chat privacy and membership rules remain unchanged.
Validation: 688 Python tests, 111 frontend tests, production frontend
build, real-schema consent/adoption/abort fixture and focused three-peer
WebRTC tone/sequence test passed. Real browser/device acceptance remains.

### Native app message alert beta

Added a default-off, first-party Expo message transport on a review branch.
The existing Web Push outbox still owns eligibility and deduplication. Native
enrollment requires the current live same-origin cookie session; storage is
encrypted and revocation is owner scoped. Local mocked sender/session tests
passed. No bench migration, provider delivery, production activation, signed
mobile build, or native call ringing is claimed.


### Integrated mobile QA branch

This branch combines the isolated native message alert transport with device-bound direct inbound call admission. Both default to off. Foreground handset code is reviewed in onechat-mobile PR #3; neither native lock-screen app behavior nor physical handset audio is established by merging these server slices.

### 2026-12-15 — live call P0 regressions
Portal testing showed that the legacy Send WhatsApp call invitation action
sent a plain CTA without correlation, unlike the newer direct invitation
dialog. It now delegates to the tracked service for the sending agent,
with the same account, consent, message window, registration, expiry and
recipient checks; failed sends do not stop the flow. The action is hidden
if tracking is unavailable. Call journey records safe routing outcomes
(no correlation payload, rejected correlation, unavailable destination,
direct agent/team, flow, and timeout fallback); no customer identifiers
or tokens are added.

Actual production internal calls encountered MariaDB locking conflicts in
incoming, ICE and polling. Ringing discovery is now a read-only snapshot
with membership checks and deadline checks. Mutating RPCs retry bounded
database-only preflight conflicts on a fresh transaction, before any
external media effects. Shared coordinator helpers do not roll back
callers' transactions. No server isolation settings changed. Disposable
MariaDB reproduced error 1020 and exercised the actual retry boundary.
689 Python tests, transfer/waiting/conversion DB fixtures passed.
Live user-to-user audio and provider callback acceptance remain required.

### Conversation-centric inbox foundation (staged, 2026-12-15)
Added separate issue data fields, message and dependent record links, private
issue-scoped persistence and permission/alert policy, exact quote routing,
one-use customer choice tokens, split/resolve/reassignment and linked
follow-ups. Built a responsive issue list component with scoped previews.
Isolated policy and database tests cover independent agents on the same
contact, cross-account/foreign choice rejection, ambiguous hold, replay,
review fences, predecessor redaction and migration idempotence. Read-only
Portal audit: 1,290 messages, 35 legacy episodes; 1,226 unique interval
candidates needing ownership review and 64 unmatched. No production
conversation data changed. Remaining integration/cutover requirements are
explicit in docs/CONVERSATION_CENTRIC_ROADMAP.md. Do not merge/activate the
new issue writers before retiring contact-level message and file readers.

### Conversation-centric access and transport adapters (2026-12-15)
Built schema-aware Frappe issue/message/note/File permission queries and
document checks, legacy managed-contact fences, new-share prevention,
existing-share/public-file inventory, read-only scoped workspace RPCs and
responsive history page. Added paginated customer selection with stale
choice invalidation and a private inbound routing adapter producing
WhatsApp menu intents, control callback isolation and reaction scope.
No provider effects or live issue writer activation. Existing document
shares/public URLs and all remaining old APIs must be reviewed before
cutover. Disposable DB tests passed for cross-owner and cross-account
denial, legacy fencing, uploader denial, reassignment, paging and callback
replay; previous legacy security fixture suite also passed. 728 Python
tests in 60 suites, 121 frontend tests and production build passed.
