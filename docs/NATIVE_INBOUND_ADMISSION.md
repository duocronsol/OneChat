# Native inbound admission, isolated pilot

This is a server-side gate, not an installed phone UI. Only a prepared,
provider-accepted inbound call queued directly to an available registered agent
is covered. Browsers retain all established call behavior. Native calls are
off unless the first-party test workspace sets `onechat_native_offer_pilot`
to the JSON boolean `true`. Keep it off on production.

- Authenticated `POST onechat.calling.native_offers.discover` takes the
  device's random identifier (64 lowercase hex digits) and returns an opaque
  call ID and proof for eligible direct offers. No customer details, team
  members, provider identifiers, SDP or numbers leave this endpoint.
- `POST onechat.calling.native_offers.claim` takes that device identifier,
  offer ID and proof. Proofs expire within 12 seconds and bind to the exact
  site, cookie session, signed-in agent, device identifier and current
  routing snapshot. The device identifier separates proof contexts; it is
  not hardware attestation. Never send a Frappe session or media credential
  through push notifications. Use ordinary Frappe CSRF checks.
- Claim rechecks current authorization and capacity under the existing user
  and call locks, rejects changed routes, and issues the same durable answer
  lease used by browsers. Only one concurrent endpoint gets that lease. No
  provider, media, transfer, or sound action is performed by claim.
- The eventual native media path uses existing `agent.answer` with the
  opaque call ID, lease and device token, then the existing scoped controls.
  A reservation is not a connected call. Cancellation and expiry continue
  through the existing reservation logic. Never log or copy lease values.

Run `python -m unittest tools.test_native_offer_policy` and invoke
`tools.check_native_offers_site.run` from the isolated synthetic acceptance
bench with its tools directory on PYTHONPATH. The fixture keeps the original
call connected while the second is redirected, checks agent, device and
session isolation and exercises browser/native lease contention. Media and
provider calls are mocked. The next release gates are native OS signaling
and audio, broader transports and routing modes, genuinely concurrent
physical endpoints, provider verification, and signed builds.
