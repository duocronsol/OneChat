# OneChat native incoming-call push pilot

Off by default. This design supports only the isolated first-party pilot, not
unrestricted customer-tenant enrollment. The serving worker needs a process-only
`ONECHAT_NATIVE_PUSH_SITE` equal to the site name and the site's
`onechat_native_push_dispatch_pilot` switch, in addition to the platform's
exact HTTPS origin and native call gates. Do not enable in shared customer
worker pools, grant service keys to customer sites, or point it at production.

Use an approved secret mount for `ONECHAT_NATIVE_APNS_KEY_FILE`,
`ONECHAT_NATIVE_APNS_TEAM`, `ONECHAT_NATIVE_APNS_KEY_ID`, and explicit
`ONECHAT_NATIVE_APNS_ENV` (start with sandbox). Use an authorized, dedicated
Firebase project and scoped service account with `ONECHAT_NATIVE_FCM_PROJECT`
and `ONECHAT_NATIVE_FCM_CREDENTIAL_FILE`. Do not store secrets in site config
or commit them. Native provider credentials cannot substitute for distribution
signing or app entitlements. Rotate and roll back through the approved secret
manager and remove the dispatch switch to stop new sends.

A separate internal table records one attempt for an exact routing epoch,
platform and enrolled device. The worker refuses stale, ended, reassigned or
already-claimed offers and revalidates the current enrollment after provider
authentication. No push contains contact details. Only explicit provider
unregistration can retire the exact matching enrollment token; ambiguous sends
are never replayed. Browser notifications are independent. A provider accepting
a request is not proof that a phone rang.

Before use: migrate the isolated test site, run synthetic dispatch and token
rotation tests, verify approved provider credentials, and confirm the two signed
approved handset builds including locked-screen ringing and two-way audio.
