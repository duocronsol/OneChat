"""Enroll an existing compatible TURN REST relay without installing a service.
Input is a private root-owned JSON file with turn, stun, secret keys. The
operator must own/control the endpoint and verify its credential contract.
"""
import argparse
import fcntl
import grp
import json
import os
from pathlib import Path
import stat
import sys
import provision_media_relay as host
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from onechat.calling.turn import relay_configured,relay_urls

def validate(data,group,sites):
    if not isinstance(data,dict) or not relay_configured(data.get("turn"),data.get("secret")):
        raise ValueError("Compatible TURN REST URLs and a strong shared secret are required.")
    if relay_urls(data["turn"])!=data["turn"]:
        raise ValueError("Invalid or duplicate TURN URLs.")
    stun=data.get("stun",[])
    if not isinstance(stun,list) or len(stun)>4 or any(not isinstance(s,str) or not s.startswith("stun:") or len(s)>255 or any(c.isspace() for c in s) for s in stun):
        raise ValueError("Invalid STUN URLs.")
    return dict(version=1,mode="adopted",group=group,sites=sorted(set(sites)),
                turn=data["turn"],stun=stun,secret=data["secret"])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--site",required=True,type=host.valid_site)
    p.add_argument("--group",required=True)
    p.add_argument("--config",required=True,type=Path)
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    if os.geteuid()!=0:raise ValueError("Host administrator authorization required.")
    gid=grp.getgrnam(a.group).gr_gid
    if gid==0:raise ValueError("Non-root bench group required.")
    with open("/run/lock/onechat-media-relay.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if host.ROOT.exists():
            info=host.ROOT.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
                raise ValueError("Unsafe relay registry directory.")
        data=host.trusted_json(a.config)
        current=host.trusted_json(host.MANIFEST) if host.MANIFEST.exists() else None
        desired=validate(data,a.group,[a.site])
        if current:
            if {k:v for k,v in current.items() if k!="sites"}!={k:v for k,v in desired.items() if k!="sites"}:
                raise ValueError("Existing shared relay conflicts; no service or credential changes made.")
            desired["sites"]=sorted(set(current["sites"]+[a.site]))
        if a.apply:
            host.ROOT.mkdir(mode=0o750,exist_ok=True);os.chown(host.ROOT,0,gid);os.chmod(host.ROOT,0o750)
            if desired!=current:host.atomic(host.MANIFEST,json.dumps(desired,indent=2)+"\n",gid,0o640)
        print("Existing relay enrollment "+("reconciled." if a.apply else "planned.")+" No service installed or restarted.")
if __name__=="__main__":
    try:main()
    except (ValueError,OSError,KeyError):
        print("Relay adoption refused: invalid, inaccessible or conflicting host configuration.",file=sys.stderr)
        sys.exit(1)
