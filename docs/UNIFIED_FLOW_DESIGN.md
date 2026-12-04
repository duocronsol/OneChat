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

### B09: explicit chat invitation boundary

A published active chat flow may use Invite customer to call in a WhatsApp
customer-message-triggered graph. The step uses the normal message pipeline,
requires a permitted automation user, exact account/contact and an open window,
and has Sent and Error outputs. Simulation does not send messages. No number
is dialed, no customer consent is presumed, and the step is not a wait node.

With the account explicitly listed in
`onechat_voice_correlated_invitation_accounts` as well as the existing voice
and CTA gates, OneChat stores an invitation keyed by session and node, with a
digest of a random opaque CTA payload and bounded expiry. An authenticated
inbound connect carrying the matching payload can link the invitation to that
call under a row lock. Unrelated and uncorrelated calls follow normal routing.
Call history exposes only the authorized origin flow and version, not the
invitation payload or chat transcript. The raw opaque token is necessarily in
the outbound CTA message payload. Provider support must be verified on the
actual account/client; see partner documentation:
https://developer.8x8.com/connect/docs/voice/whatsapp-business-calling/user-initiated/
and https://development.chattigo.com/en/api-cloud-channel-bsp-chattigo-isv/calling/.

This is attribution only. Same-graph suspension/resumption, shared variables,
voice-to-chat delivery and verified ERP/Helpdesk reads still require a durable
execution contract. Native voice publication must match the archived version;
mapped and published native voice flows and tracked invitation origins cannot
be destructively removed via normal flow deletion. Do not change existing
account bindings automatically.

### B10: explicit cross-flow transitions

The existing native canvas now offers an optional voice destination on Invite
customer to call, and Continue in chat at the end of a voice path. A selected
destination is separately account-gated; at invitation time the full reachable
compiled snapshot digest, root revision and permitted automation user are
stored. Only a correlated, claimed, unexpired inbound call can use it; the
snapshot and permissions are checked again at call preparation. If the
definition or authorization changes, retain ordinary account routing.

Continue in chat speaks a fixed consent prompt. Only an affirmative keypad
choice stages a literal message on the call ledger. The IVR worker releases
ownership and commits a Pending request before a separate worker can claim it.
The worker requires Meta termination acknowledgement and local media close
acknowledgement, then rechecks exact contact/account, authorized automation
identity, current messaging window and opt-out. No template fallback,
automatic retry after an ambiguous send, dynamic data or live media in the
messaging worker. The scheduler recovers pending work and retires stale
processing claims; it must not interrupt an agent-owned call. Test call
rehearsal uses synthetic confirm/decline/no-input outcomes.

These bounded transitions deliberately do not run arbitrary mixed-channel
graphs or resume a suspended chat session. Shared context and path-aware
continuation are still future work.

### B11: personal and team routing

The native Voice & IVR library includes Transfer call to agent (exact enabled
OneChat user), alongside Transfer call to team. Personal routes set queue_user
and clear queue_team; non-target agents cannot see or claim that waiting
call. The target must remain authorized, enabled and available. No-answer or
unavailable follows the explicit configured branch. No automatic broadcast,
no personal WhatsApp phone dialing, and no changes to existing chat assignment
or visibility semantics. Successful claim transfers media ownership to the
agent. Global incoming-call card has an Answer action; browser media and
notification behavior require live verification.

### B12: account-owned calling setup; native-only execution

Settings > Accounts > WhatsApp account > Calling is the authoritative
administration surface. Account fields store the native published flow,
activation and six optional calling preferences. The post-model-sync patch
copies previously configured native selections and feature preferences,
never enabling an account automatically. Old site-config routing and feature
allowlists are no longer consulted by the runtime. All new call preparation,
linked jumps and publication must use the native graph; legacy definitions
are retained for import/history and their save/publish/restore endpoints are
retired. Import of a legacy jump remains an editable draft; replace its target
with a native flow before publication.

The admin checks exact account access, native graph and linked graph reads,
team/agent eligibility, Meta calling and app subscription, scheduler and
worker registration, authenticated media control and recent call evidence.
Meta field-level subscription may remain unknown until a real event arrives.
The browser test checks microphone permission, active audio track and WebRTC
API availability; it stops its local stream, places no call and does not prove
remote audio. Enabling is gated by live readiness and an optimistic account
revision check. Disabling does not alter WhatsApp messaging or provider
settings. Existing terminal events and cleanup may still retire active calls.
Other agents may need to refresh their sessions to show changed controls.

Infrastructure: the unprivileged Frappe after_install/after_migrate hook
reports missing media authentication without breaking a messaging-only
installation. Host provisioning (binary, systemd user/service, public UDP
range, STUN/TURN, TTS and coordinated secret) remains a separate privileged
deployment responsibility. The hook is a preflight, not a root installer.
Portal currently has a running sidecar but its Frappe secret is absent.
Gateway blocked the earlier credential linkage and its Parameter Store
was unavailable; do not claim live calling is working or bypass the control.


## Trigger-first inbound selection (B15)

The account-level base voice_flow selection is retired for runtime. The
native published WhatsApp Call trigger owns account scope and entry mode.
An exact account match outranks a global match; multiple matches at the
highest priority block readiness and fail closed at call preparation.
Linked-only flows remain usable as explicit voice jump and invitation
destinations. One live call has one interpreter and one frozen reachable
publication graph; no concurrent IVR owners. Existing trigger definitions
with no entry_mode default to incoming. Existing voice_flow values are
retained for rollback, not consulted for selection.

Next design stages: native general-purpose reusable subflows with explicit
entry and return semantics, scoped shared variables and typed action
compatibility; durable voice-to-chat and chat-to-voice continuations;
verified ERP/Helpdesk reads and explicit authorization for writes; richer
trigger conditions and deterministic conflict preview. A voice jump is
currently terminal transfer, not a returning cross-channel subroutine.
Do not silently execute an unsupported mixed graph. Full fresh-host
provisioning and real inbound audio remain separate acceptance gates.


## Planned multilingual IVR and live interpretation

The native WhatsApp Call trigger continues to own entry; language selection
is a normal IVR menu/action, not a separate account-level root. Example:
press 1 English, 2 Espanol, 3 Hindi. Each branch updates a typed call
language variable, plays localized published prompts and passes context
to linked flows and agent routing. Validate each locale's prompt assets
before activating the publication; cache identity must include site,
locale, model/version, voice, speed and normalized exact prompt content.
Static prompts are pre-generated; never rely on in-call model loading.

Agent profile: preferred listening/speaking language, supported languages
and interpretation preference. Account policy: allowed languages, default
locale, voice profiles, native language routing priority, translation
mode (off/captions/voice), approved providers, limits and fallback.
Agent call controls: caller/agent language, interpretation status, switch
or pause, original/translated captions, repeat/clarification and manual
handoff. Preserve DTMF and native call state/permission checks.

Media architecture: caller RTP -> speech recognition/translation/synthesis
(or streaming speech-to-speech) -> agent audio; agent RTP -> independent
reverse direction -> caller audio. Do not feed generated speech back into
recognition. Use bounded streaming queues, endpointing, interruption
handling, cancellation, pacing, echo/overlap protection, language change
and transfer cleanup. Keep direct audio path available with clear
disclosure; don't mix competing audio streams without deliberate design.

Release stages: multilingual prompt generation and previews; typed
language context and language-aware routing; separate-device audio UAT;
caption-only translation; streaming synthesized interpretation; production
hardening and capacity tests. Local processing preferred subject to
quality and capacity. Optional external provider only with explicit
configuration, privacy/consent controls, cost limits and permitted data
handling. Retention off by default; no audio/transcript logs. Evaluation
must measure latency distribution, recognition/translation fidelity for
business details, overlap handling, failed-provider fallback, multi-site
permissions and resource isolation. Initial target language pairs:
English <-> Spanish, English <-> Hindi and Spanish <-> Hindi; support
actual tested pairs rather than promising every model language.

## Planned internal and website call triggers

Expand the native Flow Builder with Internal Call and Website Call triggers alongside WhatsApp Call. Use one typed published call context, transport capability validation and reusable subflows; support explicit extension, agent, ring-group and queue destinations plus permission-checked conference and transfer actions. Internal calls may also dial an authorized extension directly, without an IVR. No duplicate IVR designer. Website guest triggers expose only explicitly public-safe branches and bounded guest routing; never allow arbitrary extension or ERP data access. Optional Raven person/channel calls use the same signaling and participant model via membership-checked adapter. See docs/UNIFIED_TELEPHONY_ROADMAP.md for 27 acceptance-gated packages and delivery dependencies.

## Unified Inbox projection

Call receipt creates or attaches to a conversation regardless of agent handoff. Flow actions explicitly control eligible conversation assignment; media ownership and resolution remain separate. Conversation timeline uses typed call activities and safe recorded journey, never synthetic WhatsApp messages. Native unread, mine, mentions and call/chat/active filters are the common operational surface. Global floating call controls remain independent of selected thread. See UNIFIED_INBOX_ROADMAP.md for staged identity, access, projection and lifecycle work.

## B92–B94: reusable messaging entry and unified flow composition

User feedback 2026-12-04: agents should be able to start eligible active
published messaging journeys in an existing conversation; regular messaging
flows should be reusable destinations, not just IVR flows. A flow's runtime
is inferred from trigger/steps, not an IVR checkbox. The same native flow
builder, publication and account visibility rules remain authoritative.

- B92: conversation-specific Inbox Start flow query (no global cached list).
  Eligible active published Manual and Customer sends a message entries;
  verify exact contact/channel/account, agent read/create permission, active
  account and published revision again on execution. Explicit confirmation
  before replacing the current bot. Agent start does not synthesize an
  inbound provider event or bypass WhatsApp service windows. Existing
  message-triggered journeys default eligible, with an optional trigger
  setting to disable agent launch (published configuration only).
- B93: reusable messaging entry and Go to flow terminal handoff. Published
  compatible destination selector and publish-time validation, runtime
  cycle/self-link/12-handoff bound; preserve contact, account, variables,
  answers and one durable session; pin destination version through a wait
  and resume. Error port is available; no return to the source, no recursive
  nested bot run. Manual entry can be linked-only by turning agent start off.
- B94: precise compatible destination discovery, explicit entry-mode
  language and cross-channel guidance in the designer. Existing voice
  jump stays in the IVR interpreter; existing invitation and consented
  continue-in-chat bridge remain. Do not reinterpret an IVR as a message
  entry; real voice steps need live media ownership. In future unify
  destination capability selection (message->message, voice->voice,
  message->voice via consented invitation, voice->message via consented
  durable continuation); add returnable subflows with bounded stack,
  revision/variable contracts, multi-flow trace attribution and tests.
  Same-canvas hybrid publish/runtime and arbitrary voice-to-chat flow
  destination remain unimplemented.

The next previously planned attachment/voice-note and group-call packages
are not removed; user-visible flow issues took priority in this cycle.
