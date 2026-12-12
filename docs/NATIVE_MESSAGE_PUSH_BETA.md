# Native message push: first-party test integration

This adds opt-in mobile **message** notifications. It does not add native call
ringing, answer controls, or an APNs VoIP delivery path. Browser Web Push
continues to use the existing VAPID transport. The native adapter is off by
default and does not publish or activate provider credentials.

## Scope and configuration

- Run an additive migration on an isolated OneChat site before enabling the
  adapter. Existing web subscriptions use `Web`; mobile rows use `Expo`.
- Only enable for a first-party Duocron-operated test workspace: site config
  `onechat_native_message_push` must be boolean `true` and the
  `onechat_expo_push_access_token` secret must be provided by the test operator.
  Enable enhanced push security for the app's Expo project. Keep the secret out
  of the mobile app, repositories, client responses, external tenant sites and
  logs. Do not distribute the first-party project token to customer servers.
  External tenant support requires a tenant-scoped relay or equivalent isolation
  before rollout. The client limits direct registration to its one trusted,
  build-configured HTTPS origin.
- The phone explicitly opts in. Registration binds the encrypted destination
  to the current user and live cookie session for up to 24 hours, is owner
  scoped and cannot be transferred to another account. Before switching
  accounts on the same phone, disable alerts while still signed into the
  old account. A user can also revoke an old registration from their existing
  push device management screen. Native messages use the existing OneChat
  notification event settings and quiet hours.
- The durable outbox rechecks assignment (external messages) or thread
  eligibility (internal messages), ACL, event freshness and live session
  before sending. Manual site logout, session invalidation, disconnect with
  explicit alert revocation, disabling the agent, or expiry suppresses future
  delivery attempts. A provider-accepted notification already in flight
  cannot be recalled. Merely closing the client is not sign-out.
- Only send generic titles/bodies, no tenant, agent, customer, message, link
  or call identifiers. The provider ticket shows only acceptance; push
  receipt processing and proof of OS delivery are separate release gates.

## Verify before promotion

Use a disposable test account and two synthetic assigned/unassigned users.
Run `python -m unittest tools.test_native_message_push` for transport checks
and run `tools/check_native_message_push_site.py` plus the existing push outbox site check against the isolated migrated acceptance site.
Then run authenticated enrollment/revocation and lock-screen message delivery
from separate iOS/Android devices. Test logout, reassignment, revoked devices,
quiet hours, and a browser Web Push regression. If a test fails, leave the
feature disabled, preserve existing VAPID, and remove the beta site's secret.

Local mocked coverage does not verify Frappe session-table compatibility,
provider receipt, mobile provisioning, or signed device behavior.
