# Agent-to-agent calling activation and acceptance

Internal calls are independent of the WhatsApp account connection, Meta
webhook, provider voice service and external calling switches. They reuse
the private DM and the site-local extension registry. Do not enable live
calling just because the dial pad is visible.

## 1. Inspect readiness

Settings → Notifications → Agent-to-agent calling shows the caller's
availability and, for OneChat administrators, separate boolean checks for
collaboration, session schema, TURN config, activation, emergency stop,
registered agent and extension. The softphone explains the first blocker.
Check with an ordinary enabled agent; Administrator is not an internal
participant and cannot dial even if infrastructure is configured.

Portal preflight on 2026-12-04 (9711b53): collaboration true, schema true,
extension records 12, activation false, emergency stop false, TURN URL
and secret absent; no coturn/turnserver service unit found. The current
issue is infrastructure readiness, not missing extension records.

## 2. Provision a managed relay

- Select an organization-owned TURN endpoint or approved managed service.
  The current credential contract is coturn REST HMAC, not anonymous or
  permanent per-browser passwords. Use a dedicated site secret of at least
  32 random bytes, never in GitHub, a browser bundle, a support screenshot,
  shell output or a flow. Store using the approved site configuration
  secret mechanism, with restricted permissions and backup handling.
- Coordinate DNS, public address/NAT mapping, TLS certificate and required
  listener/relay ports with the infrastructure owner. Restrict relay port
  range and quotas, prohibit anonymous access and prevent relaying to local,
  link-local, metadata and private management networks. Do not open broad
  firewall ranges or modify another service's ports. Prefer dedicated TURN
  host or isolated service. Establish monitoring and rollback.
- Set site-only `onechat_voice_browser_turn` (array of up to four valid
  turn:/turns: URLs) and `onechat_voice_turn_secret`. Optional
  `onechat_voice_browser_stun` is not a substitute for authenticated TURN.
  `onechat_internal_voice_enabled` stays off during setup.
- Keep the existing WhatsApp credentials, webhook and media service intact.
  Do not relax relay-only browser policy to bypass missing configuration.

## 3. Test transport before activation

The administrator's **Test media relay** button obtains a short-lived
(120 seconds) credential and attempts relay-only ICE gathering with a
data channel. It creates no call, microphone stream, customer message,
persistent media data or provider traffic. The test closes the peer.
A relay candidate confirms allocation from that browser, not usable audio
between two devices. Run from different actual networks when possible.
A rejected allocation is a blocker, not a reason to turn on the voice flag.

## 4. Controlled activation and actual device UAT

After successful relay allocation and a controlled pilot approval,
enable `onechat_internal_voice_enabled` for the site only, without changing
external calling flags. Use two separately logged-in, ordinary, available,
enabled agents with distinct extensions and microphone permissions.
Test:

| Test | Expected evidence |
|---|---|
| Dial extension A → B | A ringing, B incoming popup and sound |
| Accept | Both connecting, then connected; actual audible two-way speech |
| Mute/unmute | Remote hears appropriate changes; no unrequested recording |
| Minimize and navigate | Global panel remains, audio continues, same DM |
| End | Both clients release microphone and capacity, one completed timeline event |
| Reverse call B → A | Same DM reused |
| Reject/cancel/missed | Final state, no stuck busy, no phantom call |
| Simultaneous and external busy | No second overlapping call |
| Disable agent during call | Access revoked, browser cleanup, server session expires |
| Reconnect and duplicate browser | One claimed device; stale claims denied |
| WhatsApp regression | Existing messaging/IVR unchanged |

Record actual devices, network, observations, call status and any problems;
never store SDP, audio, TURN passwords or customer content in GitHub.
No need to route a test through a customer. Verify both speech directions,
not just two browser status reports.

## 5. Rollback

Turn internal activation off and use emergency stop if necessary, end
pilot sessions, verify no ongoing media claim and preserve the existing
WhatsApp service. Disable/remove only the separately provisioned relay
after assessing all dependents; revoke the dedicated relay credential
if compromised. Retain sanitized diagnostic outcomes. A disabled UI,
database acceptance or frontend build does not constitute audio UAT.
