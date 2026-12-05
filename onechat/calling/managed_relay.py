"""Discover the host-owned relay without escalating Frappe privileges."""
import json
import os
import stat
from pathlib import Path
from onechat.calling.turn import relay_configured
MANIFEST = Path("/etc/onechat-media/relay.json")

def read_manifest(path=MANIFEST):
    try:
        parent=path.parent.lstat()
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_mode & 0o022:
            return None
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,encoding="utf-8") as f:
            info=os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o037 or info.st_size>8192:
                return None
            d=json.loads(f.read(8193))
        if not isinstance(d,dict) or d.get("version")!=1 or not isinstance(d.get("sites"),list) or not all(isinstance(s,str) for s in d["sites"]):
            return None
        return d if relay_configured(d.get("turn"),d.get("secret")) else None
    except (OSError,ValueError,TypeError):
        return None

def resolve(conf,site,loader=read_manifest):
    for tk,sk,st in (("onechat_internal_turn","onechat_internal_turn_secret","onechat_internal_stun"),
                     ("onechat_voice_browser_turn","onechat_voice_turn_secret","onechat_voice_browser_stun")):
        if tk in conf or sk in conf:
            urls,secret=conf.get(tk),conf.get(sk)
            return dict(source="site" if relay_configured(urls,secret) else "site_incomplete",stun=conf.get(st),turn=urls,secret=secret)
    if str(conf.get("onechat_internal_managed_relay_disabled",0)).lower() not in ("1","true"):
        d=loader()
        if d and site in d["sites"]:
            return dict(source="host",stun=d.get("stun"),turn=d["turn"],secret=d["secret"])
    return dict(source="missing",stun=conf.get("onechat_voice_browser_stun"),turn=None,secret=None)

def current():
    import frappe
    return resolve(frappe.conf,frappe.local.site)
