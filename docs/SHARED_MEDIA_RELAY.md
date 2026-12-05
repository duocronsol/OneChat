# Shared media relay installation and upgrade

A single authenticated coturn service can provide STUN and TURN for multiple
communication applications. A relay is not a conference SFU. Frappe Suite Meet
uses mediasoup and retains its separate SFU, JWTs and recording service.

## Supported administrator install (prepared Ubuntu/Debian Bench, systemd + active UFW)

After getting the approved app branch as the bench owner, a host administrator
runs the following from the trusted, reviewed checkout. Substitute the site's
name, actual local public IPv4, bench location, owner and Bench binary.

```sh
sudo python3 apps/onechat/tools/setup_onechat.py \
  --bench /home/frappe/frappe-bench --site example.com --owner frappe \
  --bench-command /home/frappe/.local/bin/bench --public-ip PUBLIC_IPV4
```

The default is a preflight plan. Add `--apply` to install/reuse coturn, enroll
the site, install OneChat if absent, migrate and build; add `--enable-internal`
to activate internal collaboration/calls after the local authenticated
data tests and site preflight. For NVM installations add `--node-bin` with the
absolute Node bin directory. Run deployment against an approved checkout, not
unreviewed root-executed code. Use normal backup/maintenance policy and the
bench's existing process manager to restart workers. Do not activate on a live
site without administrator approval; real two-agent audio acceptance is separate.

Ordinary `bench install-app onechat` / `bench migrate` automatically discover
the enrolled host relay and report its readiness. They never run apt, sudo,
systemctl, UFW or write /etc. Frappe application workers must not be root.
A new site can be enrolled by rerunning the single setup command; a new
site does not silently inherit another site's credentials. Migrations and
runtime read the same managed manifest, no per-site copy of the static secret.
The existing Go external WhatsApp voice-service deployment remains independent.

The root-managed service uses one host listener (3478 UDP/TCP), bounded UDP
relay range 49160–49359, REST HMAC credentials, quotas, IPv4 only, blocked
private/link-local/loopback/multicast peers, no anonymous allocation, no CLI,
and a local-host UDP output rule restricting relayed traffic to the relay
port range. The host registry is root-owned, group-readable by the explicitly
trusted bench UNIX group. The group can read the shared signing secret;
logical enrollment is not isolation against an untrusted UNIX tenant.
Use separate trust domains/externally managed relay for mutually untrusted
tenants. No static secret is returned to browsers. No automatic secret
rotation, no public TLS endpoint or TURN/TLS 443 fallback in this version.
NAT, other firewall managers, Kubernetes and managed cloud require an
operator-managed compatible relay; never open unrelated ports.

## If another app already uses TURN

The host installer refuses an existing unmanaged coturn package, configuration
or occupied listener/relay ports. It does not take ownership or start another
relay. To reuse a compatible existing TURN REST HMAC endpoint, a host admin
can create a **private root-owned** JSON file containing `turn` (array of URLs),
`stun` (optional array), and `secret` (shared REST signing secret, 32+ bytes).
Use `--adopt-config /path/to/private.json` instead of `--public-ip`. The
adoption helper registers it without package installation, firewall changes
or service restarts. A conflicting existing registry is refused. Do not copy
a third party's credentials or assume a static TURN username/password can
issue REST HMAC credentials. Adopted relay activation requires separate
network acceptance. Existing explicit internal or legacy site TURN settings
take precedence, even if incomplete; a legacy STUN-only list does not prevent
managed discovery. Set `onechat_internal_managed_relay_disabled` to 1 for
an explicit managed-service opt-out.

## Meet installed first or second

On Pilot, Suite commit 5848cf7 is installed on Portal. Its SFU example
environment lists optional TURN_SERVER_URL, TURN_USERNAME and TURN_PASSWORD,
but the installed implementation does not read these names or pass ICE
servers into Meet browser transports. The host had no coturn service before
this work. Do not configure dummy Meet credentials, change its JWT, SFU,
recorder or media ports, or claim its TURN integration is operational.
The original Frappe Meet deployment uses its SFU; if a future supported
Meet release actually consumes compatible TURN credentials, point it at
the existing relay rather than installing another. Meet-specific credential
issuance, guest and conference load tests remain required. No Suite core
changes. An app uninstall must never stop/remove a potentially shared relay.

## Health, rollback and lifecycle

Settings > Notifications > Agent-to-agent calling shows the effective relay
source and an admin browser allocation test. A successful browser candidate
does not prove two-way audio. Host check (as bench owner):
`python3 apps/onechat/tools/check_managed_media_relay.py` (local managed
relay only). Site diagnostic:
`bench --site SITE execute onechat.calling.deployment.internal_relay_preflight`.
Neither prints secret or URL. Use actual two separate agent devices for final
acceptance. TURN/TLS, NAT and public-network/physical-device certification
remain separate gates. Explicit emergency stop stays in effect.

For failure, keep internal voice activation off, preserve existing app settings,
inspect systemd/port/firewall state and the registry. A failed fresh install
stops the new coturn service and refuses blindly overwriting partial state;
host administrator must inspect before repair. Reruns with a matching
healthy managed service retain its secret and do not restart it. Keep
configuration and database backups protected. Removal/rotation requires an
explicit shared-dependency review and coordinated maintenance; never purge
coturn from a site migration or uninstall hook.
