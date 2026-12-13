# Native call wake identity (isolated integration)

The work here is the server-readable identity used by a future native wake
handler. It does not add PushKit, CallKit, Android Telecom, a push sender,
a background answer action, or live phone behavior. Enabled only when both
`onechat_native_wake_auth_pilot` and `onechat_native_offer_pilot` are true on
the isolated site and the dedicated device DocType has been migrated.

- A currently registered agent opts in from an authenticated HTTPS Frappe
  workspace session with a CSRF-protected POST to
  `onechat.calling.native_devices.enroll`. Send that app installation's
  random 64-character hex identifier and platform iOS or Android. The
  response is a one-time returned installation credential, valid up to
  eight hours and rotation invalidates the predecessor.
- Store only the credential in installation-local platform secure storage.
  Never place it in URLs, push payloads, analytics, crash logs or app
  source; do not copy the Frappe cookie out of its WebView. A native HTTP
  client must pin the selected origin in its operation, verify TLS, disable
  redirects and limit request time. Do not grant general Frappe auth.
- A native handler can POST the exact opaque `offer_id` to
  `onechat.calling.native_devices.check_offer`, with credential only in
  `X-OneChat-Call-Device`. This narrowly scoped endpoint does not set the
  Frappe user or accept an action. It returns a no-store JSON response:
  only `ring` and a bounded `valid_for` duration. It rechecks the browser
  session, active agent, precise routing, call capacity and deadline.
  Never assume a green probe still guarantees a claim when the agent taps.
- The credential digest is stored instead of plaintext. The Frappe session
  reference is encrypted, and normal logout/session invalidation suppresses
  subsequent checks. Session change requires enrollment again; explicit
  owner revoke works even after disabling the pilot.

Run `python -m unittest tools.test_native_call_device_policy`, then use
`tools/check_native_call_device_site.py` on the disposable synthetic
acceptance site only. The smoke test verifies the actual DB schema,
credential rotation, wrong-agent denial, no-cache response, route change,
logout and revocation; it does not send a push or a call.
