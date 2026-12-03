"""Privileged deployment helper for an EXISTING OneChat voice service.

Run only through a trusted host deployment administrator, never a web request
or Frappe migration. It does not install services, enable calling, rotate
credentials, or call Meta. It adopts an existing local service's configuration
without printing credentials. Run while no other deployment is changing the
site configuration.
"""
import argparse
import hmac
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import stat
import tempfile

SITE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}")
TOKEN = re.compile(r"[A-Za-z0-9_+/=.-]{32,256}")


def read_service_config(path, site):
    # Do not source or evaluate a systemd EnvironmentFile as shell code.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077 or info.st_size > 65536:
            raise ValueError("Expected a private root-owned service environment file.")
        return parse_service_config(f.read(65537), site)


def parse_service_config(raw, site):
    if not SITE.fullmatch(site) or ".." in site:
        raise ValueError("Invalid site name.")
    values = {}
    allowed = {"ONECHAT_VOICE_SITE", "ONECHAT_VOICE_SECRET", "ONECHAT_VOICE_LISTEN"}
    for line in raw.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() in allowed:
            key = key.strip()
            if key in values:
                raise ValueError("Duplicate service setting.")
            # Support simple literal systemd values only; no shell expansion.
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            values[key] = value
    if values.get("ONECHAT_VOICE_SITE") != site:
        raise ValueError("Service belongs to a different site.")
    secret = values.get("ONECHAT_VOICE_SECRET", "")
    if not TOKEN.fullmatch(secret):
        raise ValueError("Service authentication missing or unsupported format.")
    listen = values.get("ONECHAT_VOICE_LISTEN", "127.0.0.1:8765")
    host, sep, port = listen.rpartition(":")
    if not sep or not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("Invalid local service endpoint.")
    ip = ipaddress.ip_address(host.strip("[]"))
    if not ip.is_loopback:
        raise ValueError("Service endpoint is not loopback.")
    return "http://" + (f"[{ip}]" if ip.version == 6 else str(ip)) + ":" + str(int(port)), secret


def reconcile(config, endpoint, secret):
    if not isinstance(config, dict):
        raise ValueError("Invalid site configuration.")
    result = dict(config)
    for key, value in (("onechat_voice_url", endpoint), ("onechat_voice_secret", secret)):
        current = result.get(key)
        if current not in (None, ""):
            if not isinstance(current, str) or not hmac.compare_digest(current.encode(), value.encode()):
                raise ValueError("Existing media configuration conflicts; explicit administrator resolution required.")
        else:
            result[key] = value
    return result


def site_config(path, endpoint, secret, apply=False):
    # Called after irreversible privilege drop. No root writes to bench paths.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > 1048576:
            raise ValueError("Expected a private site-owner configuration file.")
        original = f.read(1048577)
    current = json.loads(original)
    proposed = reconcile(current, endpoint, secret)
    if current == proposed:
        return "already_configured"
    if not apply:
        return "missing_configuration"
    # Preserve a private backup and atomically replace. Avoid overwriting a
    # configuration modified since it was read. Deployment must serialize
    # this tool with other site-config writers.
    backup_fd, backup = tempfile.mkstemp(prefix=".onechat-voice-before-", suffix=".json", dir=path.parent)
    with os.fdopen(backup_fd, "w", encoding="utf-8") as f:
        f.write(original)
        f.flush()
        os.fsync(f.fileno())
    tmp_fd, tmp = tempfile.mkstemp(prefix=".onechat-voice-", dir=path.parent)
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(proposed, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        st = path.lstat()
        if (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size) != (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size):
            raise ValueError("Site configuration changed during reconciliation.")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return "configured"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bench", required=True, type=Path)
    p.add_argument("--site", required=True)
    p.add_argument("--service-env", required=True, type=Path)
    p.add_argument("--site-owner", required=True)
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    try:
        if os.geteuid() != 0:
            raise ValueError("Host administrator authorization is required.")
        account = pwd.getpwnam(args.site_owner)
        if account.pw_uid == 0:
            raise ValueError("Site owner must not be root.")
        endpoint, secret = read_service_config(args.service_env, args.site)
        # No subprocess arguments, shell expansion, logs or exported secrets.
        # Drop supplementary groups and all root privileges before opening site.
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
        if os.getuid() == 0 or os.geteuid() == 0:
            raise ValueError("Privilege drop failed.")
        os.umask(0o077)
        path = args.bench / "sites" / args.site / "site_config.json"
        print("OneChat media configuration: " + site_config(path, endpoint, secret, args.apply))
    except Exception:
        # Errors may contain values from malformed JSON or environment; don't
        # print exception contents or tracebacks from the privileged CLI.
        print("OneChat media configuration reconciliation refused; inspect ownership, site identity and existing configuration.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
