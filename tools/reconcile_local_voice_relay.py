"""Trusted administrator: reconcile a narrow same-host TURN-to-voice exception.

The managed relay denies arbitrary local public-IP destinations. A dedicated
OneChat voice service on that same address needs its own reserved UDP range.
Discover it from the active systemd service, not from a web request. Never
modify coturn authentication or open an arbitrary local service.
"""
import argparse
import fcntl
import os
from pathlib import Path
import pwd
import re
import shlex
import subprocess
import sys
from provision_media_relay import MIN, MAX, PORT, MANIFEST, atomic, trusted_json, validate_ip, local_ip

DROP = Path("/etc/systemd/system/coturn.service.d/51-onechat-local-voice.conf")
UNIT = re.compile(r"duocron-onechat-voice-[A-Za-z0-9-]+\.service")

def validate_range(low, high):
    if not (str(low).isdigit() and str(high).isdigit()):
        raise ValueError("Invalid dedicated voice UDP range.")
    low, high = int(low), int(high)
    if not 1024 <= low <= high <= 65535 or high-low+1 > 256 or low <= PORT <= high or not (high < MIN or low > MAX):
        raise ValueError("Dedicated voice ports must be bounded and disjoint from TURN.")
    return low, high

def rules(ip, uid, low, high):
    ip = validate_ip(ip)
    if type(uid) is not int or uid <= 0:
        raise ValueError("Expected non-root coturn UID.")
    low, high = validate_range(low, high)
    src = f"{MIN}:{MAX}"
    guard = ["-m","owner","--uid-owner",str(uid),"-p","udp","--sport",src,"-d",ip,
             "!","--dport",src,"-j","REJECT"]
    allow = ["-o","lo","-s",ip,"-d",ip,"-m","owner","--uid-owner",str(uid),"-p",
             "udp","--sport",src,"--dport",f"{low}:{high}","-j","ACCEPT"]
    return guard, allow

def dropin(allow):
    rule = shlex.join(allow)
    return "[Service]\nExecStartPre=+/bin/sh -c '/usr/sbin/iptables -w -C OUTPUT "+rule+" || /usr/sbin/iptables -w -I OUTPUT 1 "+rule+"'\n"

def run(*args, check=True):
    return subprocess.run(args, check=check, capture_output=True, text=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if os.geteuid() != 0 or not UNIT.fullmatch(args.unit):
        raise ValueError("Run as administrator with the exact managed voice unit.")
    pid = int(run("systemctl","show",args.unit,"-p","MainPID","--value").stdout.strip())
    if pid <= 0:
        raise ValueError("Voice service is not running.")
    env = dict(x.split(b"=",1) for x in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0") if b"=" in x)
    data = trusted_json(MANIFEST)
    ip = validate_ip(data.get("public_ip"))
    if data.get("mode") != "managed" or not local_ip(ip) or any(env.get(k,b"").decode()!=ip for k in (b"ONECHAT_VOICE_PUBLIC_IP",b"ONECHAT_VOICE_BIND_IP")):
        raise ValueError("Expected same-address managed TURN and voice services.")
    low, high = validate_range(env.get(b"ONECHAT_VOICE_UDP_MIN",b"").decode(),env.get(b"ONECHAT_VOICE_UDP_MAX",b"").decode())
    guard, allow = rules(ip,pwd.getpwnam("turnserver").pw_uid,low,high)
    run("iptables","-w","-C","OUTPUT",*guard)
    desired = dropin(allow)
    if DROP.is_symlink() or (DROP.exists() and DROP.read_text()!=desired):
        raise ValueError("Existing local voice exception differs; review explicitly instead of widening it.")
    print(f"Local TURN to dedicated voice UDP {low}:{high}; all other existing restrictions remain.")
    if not args.apply:
        print("Plan only; no change."); return
    if not DROP.exists():
        atomic(DROP,desired,0,0o644)
    run("systemctl","daemon-reload")
    if run("iptables","-w","-C","OUTPUT",*allow,check=False).returncode:
        run("iptables","-w","-I","OUTPUT","1",*allow)
    run("iptables","-w","-C","OUTPUT",*guard)
    run("iptables","-w","-C","OUTPUT",*allow)
    # A pre-existing later rule is not sufficient: the exception must precede
    # the local-port deny. Avoid silently declaring a shadowed rule healthy.
    lines = run("iptables","-w","-S","OUTPUT").stdout.splitlines()
    allowed = [i for i,l in enumerate(lines) if f"--dport {low}:{high} -j ACCEPT" in l and f"--uid-owner {pwd.getpwnam('turnserver').pw_uid}" in l and "-o lo" in l]
    denied = [i for i,l in enumerate(lines) if f"! --dport {MIN}:{MAX}" in l and "-j REJECT" in l]
    if not allowed or not denied or min(allowed) >= min(denied):
        raise ValueError("Local TURN guard ordering is incorrect; inspect firewall.")
    print("Scoped guard reconciled; coturn and voice services not restarted.")

if __name__ == "__main__":
    try:
        if os.geteuid()!=0:
            raise ValueError("Run as a host administrator.")
        with open("/run/lock/onechat-media-relay.lock","a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX); main()
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError):
        print("Local relay reconciliation failed; inspect managed service and firewall state. No secrets printed.",file=sys.stderr)
        sys.exit(1)
