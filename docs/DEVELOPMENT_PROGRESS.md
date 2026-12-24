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
| B12.03 | Accoun
## 2026-12-17 — issue inbox inbound automation regression
Portal HTTP and database inspection confirmed new inbound WhatsApp messages
were persisted and linked, but managed-contact legacy flow gates prevented
automation and the legacy inbox correctly excluded issue-scoped messages.
Issue-scoped flow sessions, verified same-account/contact outbound links,
selector callback isolation, scoped conversation handover, and human reply
stop rules restore the intended integration without bypassing access checks.
104 focused flow, webhook and issue integration unit tests passed in the
isolated checkout. A rollback-only rehearsal using the actual Portal Routing
Flow and a recent inbound row selected the correct flow and generated the
welcome text and interactive menu; no provider message was sent. Five
verified active Portal issues were reassigned to the requested eligible
administrator through the existing assignment service. Live provider and UI
acceptance remain separate from unit and rollback-only verification.

## 2026-12-17 — chained flow and unified inbox regression
Live execution Routing Flow-kl9ie64mnj failed at the go-to-flow step with
"Destination is not compatible with this conversation/account." The legacy
contact visibility guard rejects every managed contact, including for the
configured automation administrator. The handoff now checks an exact open
verified issue, same contact/account, permitted account and issue read access.
A full rollback-only replay of the actual inbound greeting and Technical
Support selection reached the Technical Support Flow's next interactive
menu. 106 focused automated tests passed including cross-issue/account scope
and fresh greeting choice. The unified inbox now lists verified issue
threads separately beside legacy contacts, preserving the issue-scoped
reader and assignment guard. Fresh greetings with a single active issue
offer continue/new unless a bot is waiting or the message is explicitly
quoted; ordinary follow-ups route without prompts.
The General Enquiries Flow destination on the Portal Routing Flow was already
inactive; this deployment does not silently activate or modify the user's
published configurations.

## 2026-12-17 — web/backend P1 conversation controls and security

Base: 4265cbfe (merged PR #137). Worktree isolated from live app on Pilot.
See the updated Conversation Centric Roadmap for the implemented controls
and outstanding release gates. The code includes the scoped workspace,
native flow actions, selector navigation, safe historical review/approval,
private attachments, static templates, and correlated callback history.

Verification of the development branch:
- Python compileall and git diff --check passed.
- 131 focused Python tests across issue integration/workspace, flow engine,
  flow assignment, direct invitation, invitation tracking, flow invitation,
  and call episode suites passed (temporary Frappe context with mocked DB,
  no Portal database or provider writes).
- 121 frontend Node tests passed; isolated Vite/PWA production build passed
  (build job job_01MA1FD96W00WT56H7JXVTYVPP, exit 0).
- Real-schema upgrade, live WhatsApp/voice, browser acceptance, full
  cross-integration threat-model checks, and migration/cutover rehearsal
  remain unverified. No live schema migration, activation or assignment of
  historical messages was performed.

Second increment: issue-scoped SLA clocks, split recalculation, owner-only
unanswered notifications/follow-ups, personal reminders and internal notes,
and consistent contact/session lock ordering for scheduled flows.

Development verification: 144 focused Python tests passed in a temporary
Frappe context with mocked database (job_01MA1G5XZR0012TMNQSZN63GAB);
121 frontend Node tests and isolated Vite/PWA production build passed
(job_01MA1G3X5S00447CYPCYY813HM). Python compileall and diff checks passed.
These are not real-site database, browser or provider acceptance tests.
The remaining release gates in the roadmap must be verified before rollout.

## 2026-12-18 — Issue workspace parity release candidate

- Restored shared conversation UI, configurable actions, issue-scoped composer, message history and control adapters. Issue labels, snooze, search, read acknowledgement and supervisor confirmation no longer use contact-wide state. Recovered native voice conversation flow steps from the prior development worktree.
- Verified 151 focused Python tests, 116 frontend tests, production Vite build, and fresh isolated Frappe/MariaDB schema installation. Actual database acceptance scripts `check_issue_foundation_site.py` and `check_issue_access_site.py` passed (independent ownership/read state, labels, search, quotes, routing, selector, reassignment, permissions for messages/notes/files, legacy staging, and replay denial); fixtures rolled back. The selector fixtures now assert reference-bearing descriptions and explicitly expire a previous selection before testing ambiguity.
- Broad mocked discovery is not an acceptance gate: existing base and candidate both report the same 12 failures and 86 errors and one skip under a generic MagicMock database; no added failing/error test names. No live provider or human browser/audio acceptance was claimed.
- Remaining work: see the release gates in `CONVERSATION_CENTRIC_ROADMAP.md`. Do not ask the product owner for incremental UAT; consolidate acceptance after the remaining roadmap and provider gates are delivered.

## 2026-12-18 — Internal attachment and personal chime regression

- Internal private attachment API accepts arbitrary safely named nonempty files up to 4 MiB as opaque download-only bytes, with existing strict image/audio/voice preview validation and unchanged external-provider MIME rules. No archive extraction, active markup preview, provider mirroring, broad file URLs, or authorization changes. Existing per-message membership, join cutoff, revocation and idempotence protections remain. No antivirus scanner was introduced.
- Recurring ten-second notification eligibility is now current assigned owner AND unread AND unanswered, separate from SLA/follow-up clocks. Scoped issue and legacy account unread counters are used; committed read events fence outstanding browser snapshots, including cross-tab read acknowledgements. Existing contact-level section clearly indicates not issue-linked; historical data stays untouched.
- Verified read-only Portal diagnostic: product owner had two already-read unresolved issues triggering the old snapshot, zero internal unread threads; candidate returned zero eligible external and internal recurring alerts. A valid OpenPyXL workbook passed byte-for-byte generic validation. 61 focused Python tests plus 7 internal-media and 3 native external media policy tests, 118 frontend tests, final production Vite build passed. Fresh isolated Frappe/MariaDB acceptance passed real XLSX send/fetch, denied nonmember and removed-member fetch, read event scoping, alert stop, new inbound reactivation, other owner/sibling isolation and history/reassignment gates; all fixtures rolled back. No live recipient/provider messages created. Actual browser/device UAT remains deferred to consolidated acceptance.


## 2026-12-18 — Issue sidebar and actions regression

- Restore a default-open wide-screen customer sidebar with dedicated Customer,
  History and Details sections, mobile-accessible action menu, and existing
  issue mutations/notes/calls/flow controls preserved. History navigates to
  separately authorized issues without conflating their messages.
- Customer links are allowlisted to non-financial support/identity records.
  Paginated Helpdesk tickets, projects and selected project tasks are
  revalidated under the current issue and ordinary ERP document permissions.
  No invoices, balances, payment data or contact-wide chat payloads added.
- Local checks: two frontend sidebar contract tests passed; Python source
  compilation passed. Added mocked history scope, non-financial allowlist
  and project/task isolation tests. Production build and site deployment
  require separate verification. Broader parity (including optional Order
  Desk preview and Assistant integration) is not certified by this change.

- Candidate 447c92ab tested in a detached Pilot worktree (not the live app):
  all 128 frontend tests and production Vite/PWA build passed; 11 focused
  Python permission/parity tests passed with the candidate import path in
  the Frappe environment. No provider send or live database change was
  made by those tests. Real-agent visual acceptance and actual deployment
  are separate from these results.

## 2026-12-20 — Visual issue customer overview

- Added responsive metric cards for visible conversations, Helpdesk tickets,
  projects and tasks; click cards to drill into history or matching records.
  Status distributions support configured/custom statuses; project progress
  and project task summaries remain interactive, with a compact timeline
  for historical conversations. Recent record previews expand to all pages.
- Counts aggregate all permission-filtered records under the same customer
  filters used by the existing list APIs, not the 20-row preview. Only
  verified same-contact/account issues readable by the agent (or permitted
  supervisor) contribute to conversation summaries. Per-project task
  requests revalidate the project document and relationship. Global task
  summary is omitted for more than 200 readable-list projects, with per-
  project summaries available to bound the document-permission scan.
- No billing/accounting data or unrestricted legacy contact engagement
  scores. Optional integration summaries are hidden when inaccessible;
  direct list actions remain separately permission checked.
- Local: 5 focused frontend tests passed, Python compilation passed. Real
  Frappe v16 query preflight confirmed the permission-aware grouped count
  API supports configured statuses. Candidate production build, broader tests,
  deployment and authenticated visual acceptance require separate evidence.

- Candidate 3640adf: all 131 frontend tests, 18 focused Python parity/
  permission tests, and production Vite/PWA build passed in a detached
  Pilot worktree. Real read-only Portal checks compared complete summary
  counts against permission-filtered lists (including a customer with 44
  accessible tickets, one project, four tasks, and three visible issues).
  A non-supervisor's owned issue returned only its permitted conversation
  metric; reading a different assignee's issue was rejected. No record
  mutations or WhatsApp provider actions were performed. Authenticated
  browser visual acceptance remains separate.

## Shared contact/issue toolbar — 2026-12-20

- Central ordered toolbar and status control; existing labels, follow-up,
  outbound calling, search, custom actions, Assistant icon and flow actions.
  Issue-only related/new/split, notes and calls are independent of the graphical
  sidebar; split uses inline selection rather than a blocking dialog.
- Issue outbound attempts carry an explicit additive issue link and recheck
  owner, account, customer and status at reservation/dispatch. Permission
  requests and callbacks are scoped to the selected issue. Legacy call-history
  readers exclude issue attempts. Callback target remains the assigned agent;
  legacy arbitrary contact routes are not a safe issue fallback.
- Assistant uses the configured provider on explicit request with only 30
  authorized recent issue messages, no contact-wide tools or history; allows
  reply drafts, no automatic sends. No billing/ERP tools are enabled in this
  issue assistant.
- Tests and deployment evidence recorded separately after verification.

Verification: 133 frontend tests passing; 73 targeted backend tests passing in the Portal Frappe environment with rollback. Read-only Portal smoke check confirmed scoped call options/history and denial for a non-owner. The sampled owner lacked outbound eligibility under current account/registration configuration.

## Issue conversation realtime recovery — 2026-12-21

- Issue refresh signals now reach the assigned agent and supervisors who pass
  the same issue/account and DocType read checks as the thread endpoint. The
  payload contains only the issue identifier and is sent to explicit user rooms
  after commit, including from background tasks. No change to personal
  notification eligibility or supervisor write/mark-read permissions.
- Incoming, manual/automation outgoing, delivery and flow status changes use
  the common refresh path. The open thread catches missed events every 15s
  while visible and on focus/network return without discarding older pages,
  draft subject edits or scroll position when reading earlier messages.
- Portal read-only diagnostic: recent inbound messages were linked to an
  assigned issue. A synthetic Guest-room WebSocket/Redis round trip succeeded.
  Candidate recipient projection included the actual issue owner and authorized
  supervisors; no nonowner was eligible for personal alerts.
- Candidate tests: 133 frontend tests and 93 focused Frappe unit tests passed;
  Vite/PWA production build passed. Live authenticated WhatsApp-window
  acceptance remains separate from these automated checks.

### 2026-12-21 — issue resolution, CSAT and rating investigation

- Restored shared resolution dialog for the issue workspace. Exact-issue reason/note/waiting/owner rules enforced on the server. Terminal resolution cancels stale issue navigation and stops the issue flow; no immediate assistance menu.
- Restored configured three-button WhatsApp CSAT on terminal resolution using a post-commit job, exact account/contact/issue, opt-out and service-window checks, one-time opaque callback and one recorded score. Rating replies and stale controls cannot initiate a new conversation or restart automation. Delivery states support investigation; an uncertain provider send is not automatically retried.
- Admin Insights > Customer ratings: date/customer/agent/score/survey-state filters and summary, exact conversation link, resolution and delivery evidence; ambiguous historical scope is excluded. No historical survey sends, no inferred historical scores, no live flow graph edits.
- Pilot diagnosis: existing reason and CSAT settings were enabled; issue closure did not use the prior contact resolution path. The named assistance prompt is configured in Technical Support flow; inspected records did not establish that the manual close itself emitted it. Guard delayed selection and stale callbacks; reinitiation is routed independently.
- Validation before merge: 111 focused Python tests (resolution/CSAT, events, integration gates, flow engine, parity, toolbar), 134 frontend Node tests, production Vite build passed; provider calls mocked, no live customer messages sent in tests. Portal schema sync and read-only smoke are deployment gates; live WhatsApp customer UAT remains required.

### 2026-12-21 — issue conversation timeline and note parity

- User decision: contact-to-issue transition must preserve conversation capabilities, not just WhatsApp messages. Resolution dialog is the shared existing component (PR 145); reassign under More > Details and assignment, with exact account/team eligibility and no reopening of resolved conversations. Identity review is read-only possible User/Employee linkage, not identity verification or assignment.
- Unified issue timeline: actual messages, existing and new issue-scoped private notes, factual opening/resolution milestones, recent exact-issue call/invitation history, sanitized custom actions, and persisted assignment/team/status/subject/label/snooze/flow/split/related changes. Audit defaults visible, separately hideable; chronological keyset pagination across sources. Existing contact-wide events are not copied or guessed.
- Shared NoteBubble and composer Reply/Internal note mode; authorized author/admin edit/delete and issue-scoped search; notes never sent externally. Issue note hooks stop legacy room publishes and trigger scoped refresh. Assignment events are persisted for agent changes, incoming assignment, automation and IVR; issue flow labels now modify the issue labels instead of contact labels. Voice resolution uses the shared terminal closure path.
- No schema changes or historic assignments fabricated; note hooks and event records are transaction scoped. Recent call entries remain bounded by the existing call-history endpoint. Contact-wide identity, marketing consent, unrelated note/mention history, and account-level controls are not replicated into each issue. Broader composer/media-library, typing/presence and safe issue-only mentions remain explicit parity work, requiring an issue-authorized adapter (do not expose other issue data).
- Validation: 163 focused Python tests, 135 frontend Node tests; candidate read-only Portal smoke paginated ten verified issues, including notes/calls, with no duplicate keys; Guest denied. Version write/project test rolled back via savepoint, no live customer messages or changes committed. Live browser/provider UAT not performed.

### 2026-12-21 — WhatsApp New Issue confirmation

- fcf24dd sends picker reference after commit on both New Issue paths. No schema or asset changes.
- 91 tests passed (reference, integration gates, web issue controls, flow engine). Mocked transport. Portal rollout and provider receipt unverified at commit time.

### 2026-12-24 — issue-scoped call invitation regression and release checks

- Portal diagnosis: two active CRM contacts had the same exact WhatsApp number and account; both have existing issue and message history. Legacy unique-contact validation blocked the issue invitation before any provider request while the dialog advertised availability. No contact merge, deletion, provider credentials or account flags changed.
- A manual invitation from a verified open issue is now scoped to its current owner, exact contact, primary account, full number and consent. The authenticated callback may disambiguate duplicate records only through its locked, sent invitation token and exact linked outgoing message, current verified issue and authorized owner. Unknown/unsolicited calls and legacy contact-wide calling remain subject to unique identity; no fuzzy lookup or newest-contact fallback. Duplicate records still require a separate administrator-reviewed identity reconciliation for generic incoming and contact-wide calling.
- Candidate validation: 114 focus tests passed in isolated Frappe runtime with mocked DB/Redis/provider, 135 frontend Node tests passed. Updated stale fixtures to test application access, queue selection and the account identity contract independently of live site settings. Candidate read-only Portal check confirmed correct issue readiness; synthetic callback with actual issue/account/owner evidence and mocked sent-message proof selected the intended contact. No external message or call was sent; no customer data committed.
- CI now includes frontend tests/build and full Go service tests on pull requests and pushes to version-1, alongside server tests. Go toolchain was unavailable in the Pilot candidate runner; Go sources unchanged. No GitHub Actions execution or required branch-protection check claimed until observed. Live provider delivery and audio remain explicit acceptance gates. No schema or frontend asset changes in this fix.

### 2026-12-24 — resolved issue retention

- Roadmap: [ISSUE_RETENTION_ROADMAP.md](ISSUE_RETENTION_ROADMAP.md). Additive schema, verified resolved-only archive and restore, bulk owner/admin actions, permission-scoped paginated archive search (including message content), shared toolbar and Resolve & Archive, admin retention settings, retention holds and optional scheduled/explicit admin purge. Restore does not reopen a terminal issue; it starts a fresh archival grace period.
- Purging is disabled by default, requires archived age and no hold/pending survey, and retains issue/provider IDs, analytics and linked ERP records. It removes issue-owned message/note text and eligible exclusively attached private files; external copies, call recordings, shared attachments, independently retained logs and backups are not subject to this policy.
- Local checks: 137 frontend Node regression tests passed, Python compilation and Ruff checks passed; formatting normalized changed files and made existing source assertions whitespace-tolerant without changing their meaning. Full CI/build and Portal deployment are separate release gates.
- Follow-up: explicit Vue handler blocks avoid a Prettier 2/Vue compiler incompatibility with multi-statement template handlers. Local production Vite/PWA build succeeded (55 seconds); 137 frontend regression tests passed after formatting. The first CI candidate also passed Frappe v15 and voice regression; the final candidate requires its own gates.
