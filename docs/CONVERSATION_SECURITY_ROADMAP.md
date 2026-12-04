# Conversation security and permissions — release-critical roadmap

Product direction: external customer conversations must be team-scoped;
native internal collaboration must provide mature private messaging and
channel governance before replacing Raven. Server authorization is mandatory;
UI filters, browser state and notification preferences are not security.

## Policy

External: an eligible ordinary agent can see the unassigned pool with
no team, their own assignments, and conversations routed to their teams
(including colleagues' assignments within those teams). An unrelated
team's unassigned pool is not global. Other agents' personal assignments
outside the user's teams are not visible. Account and native Frappe
permissions remain additional restrictions. Managers/admins retain
external oversight under the existing role model; review explicit
supervisor scope as a further enhancement. Default to Team conversations
on new installs; apply the requested site setting only after acceptance.

Internal: DM access is restricted to its two participants. Private groups
and channels require current membership, without an ordinary manager/admin
bypass. Explicit public channels can be discoverable/joinable by eligible
employees, not guests; restricted channels may use role/department/team
eligibility with an explicit membership and revocation policy. Separate
discoverability, membership, read/post, invite/moderate, ownership and
live media authorization. Owner/Moderator/Member governance must prevent
privilege escalation and orphan ownership. Default private history begins
at join sequence; configurable broader channel history must be authorized
and audited. Rejoining must not silently restore intervening history.
Offboarding/disable and membership removal revoke future data and media
access; already downloaded data cannot be recalled.

## Work packages

| ID | Priority | Scope | Acceptance |
|---|---|---|---|
| SEC-01 | P0 | External team/owner/account policy and safe default | Unassigned pool, own/team visibility, unrelated denial, admin scope, inactive/guest denial; settings and native roles consistent |
| SEC-02 | P0 | Server-side row and document authorization | Inbox/list/count/search/direct link/RPC/Desk/native REST, message/note/media/history/action permission parity; no hidden account previews or aggregate leakage |
| SEC-03 | P0 | Realtime, push, browser state and revocation | Recipient authorization at delivery and retrieval; no shared content rooms or unauthorized mentions; purge stale previews/history on permission change; reconnect and pending-response races |
| SEC-04 | P0 | Internal private membership and history | Canonical DM, private group/channel, nonmember and unrelated admin denied; join/remove/rejoin, read/write/attachments/replies/search/notifications follow current membership and history boundary |
| SEC-05 | P0 | Group/channel governance | Owner/moderator/member roles, invite/remove/leave/ownership transfer; prevent moderator escalation and orphan ownership; audit role changes |
| SEC-06 | P0 | Multi-user security acceptance and staged rollout | Positive and negative tests using separate ordinary agents, team members and unrelated managers; actual DB/HTTP/browser tests; regressions, schema, backup, rollback; apply team-scoped setting and verify actual deployed state |
| SEC-07 | P1 | Public/restricted channels and provisioning | Explicit discoverability/join/post policies; role/team/department provisioning, invite-only private channels; no unauthorized implicit history |
| SEC-08 | P0 | Membership and employee lifecycle | Disable/offboard removes access across all surfaces and stale sessions; explicit rejoin and ownership recovery; auditable intervals |
| SEC-09 | P0 | Media and call authorization | Participant invitation and membership transactional; token/device claims scoped; immediate revocation on removal; DM expansion privacy; customer/staff separation; no multiparty activation until passed |
| SEC-10 | P1 | History, audit and retention governance | Configurable history, audit of membership/role/policy changes, retention and authorized maintenance; no silent admin access or forced Raven migration |

P0 is a release blocker for the affected capability. SEC-01–06 are next
in delivery order before multiparty calling. SEC-08/09 gate employee
lifecycle and live group calls, respectively. SEC-07/10 and all applicable
P0 gates must be accepted before claiming full Raven replacement.
Cross-reference COL-04/10/11/13/14/16, INBOX-06/07/09/12, TEL-16/17/27.
Do not count a disabled feature, candidate code or an isolated unit test
as successful production acceptance.

## Current development checkpoint

B102 is the last verified deployed milestone. B103–110 are a local
candidate covering external permission hardening, account-specific history
and counts, scoped realtime, browser revocation, moderator roles,
ownership transfer and voluntary leave. Existing regression suite reported
415 Python and 26 frontend passes and a successful production build.
Multi-user integration and production rollout (B111–112 / SEC-06) remain
pending; the candidate is not merged or deployed and the live external
visibility setting has not been changed. Further security coverage must
be tested, not inferred from the candidate. Existing telephony, relay,
conference, transfer and flow-composition work is resequenced, not removed.


## SEC-07 public channel increment — 2026-12-04

Candidate adds explicit Public/Private channel visibility, default Private, gated by
`onechat_public_channels_enabled` plus internal collaboration and schema readiness.
Public means discoverable by registered enabled OneChat employees only, not by
guests or unregistered administrators. Discovery exposes channel name/title and
the caller's membership status, never member lists or message previews.
Creating a public channel starts with its owner; current cap is 32 members.
Joining is explicit, transactional and starts at the current activity sequence.
Voluntary leave permits a new join, with a new history boundary. Owner/moderator
removal blocks self-join and discovery for the removed person until explicit
reinvitation; reinvitation resets privilege to Member. No conversion of existing
private channels to public. The browser uses native-style controls and rejects
stale directory/creation responses. Public directory creation/join remain off
by default in production. Turning off the public directory flag stops discovery,
creation and self-join; existing members retain membership-based access.

Six public-channel checks and the previous nineteen isolated-security checks
passed on the disposable site with the two updated DocTypes installed
(job job_01M90N94CX00AEARQHDM92CSNM, candidate 15cbceb).
No authenticated browser or live socket certification. Restricted role/team/
department eligibility, provisioning and membership revocation remain pending;
do not advertise full SEC-07 or Raven replacement. B111/B112 release gates
remain open. Portal remains on the last verified B102 release.


## SEC-07 team-restricted channel increment — 2026-12-04

The previous public channel build completed successfully at ffc71de (415 Python,
26 frontend regressions, Vite/PWA build; job job_01M90NADVJ00QDZTYF7M76XJEF).
Added explicit Team restricted visibility, with an immutable OneChat Team
reference and no conversion from existing private channels. Only eligible
registered members of the selected team may create/discover/join or be
invited. Membership remains a separate required gate. Timeline, search,
posting, media RPCs (through shared thread access), mentions, governance,
counts, inbox, alert eligibility and pending notifications respect team
eligibility. Native OneChat Team saves close removed users' channel
membership intervals, reset roles and emit targeted identifier-free
revocation; subsequent team readdition does not restore membership or prior
history. Team deletion is denied while linked restricted channels exist.
The public-channel feature flag also gates restricted-channel directory,
creation and self-join. Existing conversations and the public directory
response format remain compatible.

Six restricted-channel checks plus six public and nineteen baseline
security checks passed on the isolated site with updated DocType schema
(job job_01M90XS3NC008Z0JBP6Q9QMDY1, candidate bfb0053).
Limitations: team-only restrictions so far; role/department eligibility,
automatic provisioning, ownership recovery following owner team removal,
direct low-level team-row mutation interval reconciliation, concurrent
team changes, authenticated browser/realtime and device acceptance
remain unverified or pending. Owner removal revokes access without
automatically elevating another user; use explicit ownership transfer
before changing the owner's team. No production activation or deployment.


## SEC-08/09 lifecycle increment — 2026-12-04

PR #64 recovers post-merge PR #63 commits and adds native agent disable/delete
membership closure, explicit own-DM reopening at the current sequence, read-only
incomplete DMs, moderator-only explicit orphan ownership recovery and current
membership-interval checks for one-to-one signaling. The scheduled sweep closes
revoked sessions. No silent restoration of historical messages or privileges.
An orphan with no active moderator still requires a deliberate recovery design;
do not grant a manager/administrator membership bypass. No multiparty calls
or Raven replacement certification yet.

38 isolated DB checks and 415 Python / 26 frontend regressions passed at
830bc43, with production build success. Earlier fixture failure was traced to
OneChat User autoname inconsistency and corrected. Browser/HTTP authenticated
multi-agent and separate-device media acceptance remain open. Any explicitly
authorized code rollout must preserve live feature flags and provider account
configuration, and be separately recorded; it does not certify the open gates.


## SEC-07/08/10 policy and audit increment — 2026-12-04/05

Portal rollout of the prior tested candidate succeeded at 9711b53. Demo
OneChat was explicitly uninstalled with backups, so shared-bench app/schema
scope no longer blocks Portal-only OneChat deployment.

PR #66 adds explicit role-restricted channels based on directly assigned,
enabled Frappe roles and optional department-restricted channels based on
active Employee records and enabled Department records. Eligibility is
an additional condition on discovery, joining, invitation, current member
access, inbox, alerts and all existing history-scoped RPCs; unknown policy
values fail closed. Native User/Role/Employee/Department hooks reconcile
lost eligibility, and linked target rename/deletion is guarded. Periodic
keyset-paged reconciliation repairs currently invalid memberships. It
cannot reconstruct a revoke-and-restore entirely between sweeps.

New optional department channel creation/discovery/join also requires
onechat_department_channels_enabled, which stays off until actual
ERPNext/HRMS integration acceptance. Isolated site lacks those modules;
only absence/fail-closed behavior has been tested. No broad admin bypass,
automatic provisioning, implicit historical access or automatic ownership
elevation has been added.

Append-only membership timeline metadata records initial memberships,
invitations, self-joins, removals, voluntary leaves, offboarding, eligibility
revocation, DM reopen, role changes and ownership changes. UI shows
sanitized target label, actor, reason and previous/new role only inside the
caller's authorized membership interval. Existing legacy events remain
untouched; historical data is not fabricated. Retention, export and
orphan ownership without moderators are not complete.

All 51 isolated security acceptance checks passed at 7bf60c9 (38 prior,
7 role policy, 6 audit), job job_01M918TN8X003WN8VZF2PBAPD9. Native User role
removal/restoration and disabled role denial verified; actual HRMS,
concurrent writes, linked-target native rename, browser/HTTP multi-agent
and separate-device media acceptance still open. Portal remains on the
prior verified deployment pending separately authorized release.
