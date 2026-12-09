"""OneChat dedicated queue configuration, run as the non-root bench owner.

Register bench queue names, then enable a site only after its deployment
manager has started and verified dedicated workers. Dry-run by default.
This helper never starts processes, changes other queue definitions or
prints existing site configuration. Serialize with other Bench config writers.
"""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import tempfile

QUEUES = {"onechat_voice_prepare": {"timeout": 60, "background_workers": 1},
          "onechat_voice_ivr": {"timeout": 240, "background_workers": 2}}
FLAG = "onechat_voice_dedicated_queues"
MOBILE = {"timeout":150,"background_workers":2}


def plan(current, action, prepare=None, ivr=None, mobile=None):
    if not isinstance(current, dict):
        raise ValueError("Expected a configuration object.")
    result = dict(current)
    if action == "register":
        requested={"onechat_voice_prepare":prepare,"onechat_voice_ivr":ivr}
        definitions=dict(QUEUES)
        if mobile is not None:
            requested["onechat_voice_mobile"]=mobile
            definitions["onechat_voice_mobile"]=MOBILE
            requested["onechat_voice_mobile_dispatch"]=mobile
            definitions["onechat_voice_mobile_dispatch"]=MOBILE
        if any(n is not None and (type(n) is not int or not 1<=n<=16) for n in requested.values()):
            raise ValueError("Worker count must be 1–16.")
        workers = current.get("workers", {})
        if not isinstance(workers, dict):
            raise ValueError("Invalid worker configuration.")
        workers = dict(workers)
        for name, definition in definitions.items():
            existing=workers.get(name)
            if existing is not None and (not isinstance(existing,dict) or set(existing)!=set(definition) or existing.get("timeout")!=definition["timeout"] or type(existing.get("background_workers")) is not int or not 1<=existing["background_workers"]<=16):
                raise ValueError("Existing dedicated queue definition conflicts.")
            count=requested[name]
            workers[name]={**definition,"background_workers":count if count is not None else (existing or definition)["background_workers"]}
        result["workers"] = workers
    elif action in ("enable", "disable"):
        if prepare is not None or ivr is not None or mobile is not None:raise ValueError("Worker counts require register action.")
        if current.get(FLAG) not in (None, "", 0, 1, "0", "1", False, True):
            raise ValueError("Existing queue setting conflicts.")
        result[FLAG] = int(action == "enable")
    else:
        raise ValueError("Unknown action.")
    return result


def apply_config(path, action, apply=False, prepare=None, ivr=None, mobile=None):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > 1048576:
            raise ValueError("Expected private bench-owned configuration.")
        original = f.read(1048577)
    current = json.loads(original)
    proposed = plan(current, action, prepare, ivr, mobile)
    if current == proposed:
        return "already_configured"
    if not apply:
        return "change_required"
    fd, backup = tempfile.mkstemp(prefix=".onechat-queues-before-", suffix=".json", dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(original); f.flush(); os.fsync(f.fileno())
    fd, tmp = tempfile.mkstemp(prefix=".onechat-queues-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(proposed, f, indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
        st = path.lstat()
        if (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size) != (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size):
            raise ValueError("Configuration changed during reconciliation.")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return "configured"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bench", required=True, type=Path)
    p.add_argument("--site")
    p.add_argument("--action", choices=("register", "enable", "disable"), required=True)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--prepare-workers",type=int)
    p.add_argument("--ivr-workers",type=int)
    p.add_argument("--mobile-workers",type=int)
    args = p.parse_args()
    try:
        if os.geteuid() == 0:
            raise ValueError("Run as bench owner, not root.")
        os.umask(0o077)
        if args.action == "register":
            path = args.bench / "sites" / "common_site_config.json"
        else:
            if not args.site or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", args.site) or ".." in args.site:
                raise ValueError("Invalid site.")
            path = args.bench / "sites" / args.site / "site_config.json"
        print("OneChat voice queues: " + apply_config(path, args.action, args.apply,args.prepare_workers,args.ivr_workers,args.mobile_workers))
    except Exception:
        print("OneChat voice queue configuration refused; inspect ownership and conflicts.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
