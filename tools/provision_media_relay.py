"""Trusted host administrator entrypoint. Ubuntu/Debian systemd + UFW.
One shared coturn per host; never run from a web worker or Frappe hook.
"""
import argparse
import grp
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import fcntl
import sys

ROOT=Path("/etc/onechat-media")
MANIFEST=ROOT/"relay.json"
CONF=Path("/etc/turnserver.conf")
DROP=Path("/etc/systemd/system/coturn.service.d/50-onechat-relay.conf")
MARK="# Managed by OneChat shared media relay v1"
MIN,MAX=49160,49359
PORT=3478
SITE=re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}")
SECRET=re.compile(r"[A-Za-z0-9_-]{43,128}")
DENIED=("0.0.0.0-0.255.255.255","10.0.0.0-10.255.255.255","100.64.0.0-100.127.255.255",
        "127.0.0.0-127.255.255.255","169.254.0.0-169.254.255.255","172.16.0.0-172.31.255.255",
        "192.168.0.0-192.168.255.255","198.18.0.0-198.19.255.255",
        "224.0.0.0-255.255.255.255")

def run(*args, check=True, capture=False):
    return subprocess.run(args,check=check,text=True,stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.PIPE if capture else None)

def valid_site(site):
    if not SITE.fullmatch(site) or ".." in site:
        raise ValueError("Invalid site name.")
    return site

def validate_ip(value):
    ip=ipaddress.IPv4Address(value)
    if not ip.is_global or ip.is_multicast:
        raise ValueError("A globally routable IPv4 address is required.")
    return str(ip)

def config(ip,secret):
    if not SECRET.fullmatch(secret):raise ValueError("Invalid managed secret.")
    ip=validate_ip(ip)
    return "\n".join([MARK,"listening-port=3478","listening-ip="+ip,"relay-ip="+ip,
        "min-port="+str(MIN),"max-port="+str(MAX),"realm=onechat-media",
        "fingerprint","use-auth-secret","static-auth-secret="+secret,"no-cli","no-tls","no-dtls",
        "no-tcp-relay","no-multicast-peers","relay-threads=2","user-quota=8","total-quota=128",
        "max-bps=250000","stale-nonce=600","no-software-attribute",
        *["denied-peer-ip="+r for r in DENIED],"syslog",""])

def atomic(path,content,gid,mode):
    if path.is_symlink():raise ValueError("Refusing symlink: "+str(path))
    fd,tmp=tempfile.mkstemp(prefix=".onechat-",dir=path.parent)
    try:
        os.fchown(fd,0,gid);os.fchmod(fd,mode)
        with os.fdopen(fd,"w") as stream:
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def trusted_json(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd) as f:
        s=os.fstat(f.fileno())
        if s.st_uid!=0 or not stat.S_ISREG(s.st_mode) or s.st_mode&0o037 or s.st_size>8192:
            raise ValueError("Expected private root-owned relay manifest.")
        return json.loads(f.read(8193))

def manifest(ip,secret,sites,group):
    return dict(version=1,mode="managed",public_ip=ip,group=group,sites=sorted(set(sites)),
                stun=[f"stun:{ip}:{PORT}"],turn=[f"turn:{ip}:{PORT}?transport=udp",f"turn:{ip}:{PORT}?transport=tcp"],secret=secret)

def package_present():
    p=run("dpkg-query","-W","-f=${Status}","coturn",check=False,capture=True)
    return p.returncode==0 and p.stdout.strip()=="install ok installed"

def occupied():
    out=run("ss","-H","-lntu",capture=True).stdout
    for line in out.splitlines():
        fields=line.split()
        if len(fields)<5:continue
        port=fields[4].rsplit(":",1)[-1]
        if port.isdecimal() and (int(port)==PORT or MIN<=int(port)<=MAX):
            return True
    return False

def local_ip(ip):
    rows=json.loads(run("ip","-j","-4","address","show",capture=True).stdout)
    return any(a.get("local")==ip for row in rows for a in row.get("addr_info",[]))

def dropin(ip,uid):
    # Prevent TURN allocations from relaying to other local public host ports,
    # without blocking relay-to-relay media on the allocated range.
    rule=f"-m owner --uid-owner {uid} -p udp --sport {MIN}:{MAX} -d {ip} ! --dport {MIN}:{MAX} -j REJECT"
    return "[Service]\nExecStartPre=+/bin/sh -c '/usr/sbin/iptables -w -C OUTPUT "+rule+" || /usr/sbin/iptables -w -I OUTPUT 1 "+rule+"'\n"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--site",required=True,type=valid_site)
    p.add_argument("--public-ip",required=True,type=validate_ip)
    p.add_argument("--group",required=True)
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    if os.geteuid()!=0:raise ValueError("Run as a host administrator.")
    gid=grp.getgrnam(a.group).gr_gid
    if gid==0:raise ValueError("Use the non-root bench owner's group.")
    if ROOT.exists():
        info=ROOT.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
            raise ValueError("Unsafe relay registry directory.")
    if not local_ip(a.public_ip):
        raise ValueError("Public IP must be assigned locally; NAT needs explicit infrastructure setup.")
    existing=trusted_json(MANIFEST) if MANIFEST.exists() else None
    if existing:
        if existing.get("mode")!="managed" or existing.get("public_ip")!=a.public_ip or existing.get("group")!=a.group:
            raise ValueError("Existing shared relay settings conflict; no service changes.")
        if CONF.is_symlink() or CONF.read_text()!=config(a.public_ip,existing["secret"]):
            raise ValueError("Managed coturn configuration changed; refusing overwrite.")
        if not package_present() or run("systemctl","is-active","--quiet","coturn",check=False).returncode:
            raise ValueError("Existing managed relay is not healthy; repair before enrolling sites.")
        if a.apply:
            desired=manifest(a.public_ip,existing["secret"],existing["sites"]+[a.site],a.group)
            if desired!=existing:atomic(MANIFEST,json.dumps(desired,indent=2)+"\n",gid,0o640)
        print("Shared relay already running; site enrollment "+("reconciled." if a.apply else "planned."))
        return
    if package_present() or CONF.exists() or DROP.exists() or occupied() or shutil.which("turnserver"):
        raise ValueError("Existing/unmanaged TURN service or port conflict detected; adopt its compatible relay explicitly instead of installing a duplicate.")
    if not shutil.which("ufw") or "Status: active" not in run("ufw","status",capture=True).stdout:
        raise ValueError("An active UFW firewall is required for this supported host installer.")
    if not a.apply:
        print("Plan: install coturn once; TCP/UDP 3478, UDP 49160-49359; enroll "+a.site+". No changes made.")
        return
    secret=secrets.token_urlsafe(48)
    # Prevent the distro's default service from starting before authentication.
    run("systemctl","mask","--runtime","coturn.service")
    try:
        run("apt-get","install","-y","--no-install-recommends","coturn")
        import pwd
        turn=pwd.getpwnam("turnserver")
        if CONF.is_symlink() or DROP.is_symlink():raise ValueError("Unexpected configuration symlink.")
        if CONF.exists():
            backup=ROOT/"original-turnserver.conf"
            ROOT.mkdir(mode=0o750,exist_ok=True);os.chown(ROOT,0,gid);os.chmod(ROOT,0o750)
            atomic(backup,CONF.read_text(),0,0o600)
        atomic(CONF,config(a.public_ip,secret),turn.pw_gid,0o640)
        DROP.parent.mkdir(mode=0o755,exist_ok=True)
        atomic(DROP,dropin(a.public_ip,turn.pw_uid),0,0o644)
        run("ufw","allow","in","proto","udp","to",a.public_ip,"port",str(PORT),"comment","OneChat shared STUN TURN")
        run("ufw","allow","in","proto","tcp","to",a.public_ip,"port",str(PORT),"comment","OneChat shared TURN TCP")
        run("ufw","allow","in","proto","udp","to",a.public_ip,"port",f"{MIN}:{MAX}","comment","OneChat shared TURN relay media")
        run("systemctl","unmask","--runtime","coturn.service")
        run("systemctl","daemon-reload")
        run("systemctl","enable","--now","coturn.service")
        run("systemctl","is-active","--quiet","coturn.service")
        ROOT.mkdir(mode=0o750,exist_ok=True);os.chown(ROOT,0,gid);os.chmod(ROOT,0o750)
        atomic(MANIFEST,json.dumps(manifest(a.public_ip,secret,[a.site],a.group),indent=2)+"\n",gid,0o640)
        print("Shared coturn provisioned; site enrolled. Test relay before activating internal calling.")
    except Exception:
        run("systemctl","stop","coturn.service",check=False)
        print("Provisioning incomplete; coturn stopped. Inspect host state before retrying.",file=sys.stderr)
        raise

if __name__=="__main__":
    try:
        # Serialize host setup across benches; lock is not writable by app users.
        if os.geteuid()!=0:raise ValueError("Run as host administrator.")
        with open("/run/lock/onechat-media-relay.lock","a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            main()
    except (ValueError, OSError, subprocess.CalledProcessError, KeyError) as exc:
        # Do not print exception data that might include configuration values.
        print(str(exc) if isinstance(exc,ValueError) else "Host provisioning failed; check service and package status.",file=sys.stderr)
        sys.exit(1)
