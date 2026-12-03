"""Check the versioned local neural runtime without loading a model.

Execute in the candidate isolated environment as its non-root owner.
This read-only preflight does not install packages, download artifacts,
render prompts, contact Meta, expose secrets or change site configuration.
"""
import argparse
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[1] / "services" / "voice" / "deploy"
MAX_ARTIFACT = 1024 * 1024 * 1024


def requirements(path):
    pins = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)", line)
        if not match:
            raise ValueError("Invalid dependency pin.")
        name, version = match.groups()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in pins:
            raise ValueError("Duplicate dependency.")
        pins[key] = version
    if not pins:
        raise ValueError("Empty dependency list.")
    return pins


def artifact_status(directory, artifact):
    name, expected = artifact["name"], artifact["sha256"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in (".", "..") or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Invalid artifact specification.")
    try:
        fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_ARTIFACT:
                return "invalid"
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            return "ok" if digest == expected else "invalid"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "invalid"


def check(manifest, pins, model_directory, version_of=metadata.version):
    p = manifest["platform"]
    platform_ok = (platform.system() == p["system"] and platform.machine() == p["machine"]
        and ".".join(map(str, sys.version_info[:2])) == p["python"])
    isolated = sys.prefix != sys.base_prefix
    packages = {}
    for name, expected in pins.items():
        try:
            packages[name] = "ok" if version_of(name) == expected else "mismatch"
        except metadata.PackageNotFoundError:
            packages[name] = "missing"
    artifacts = {a["name"]: artifact_status(model_directory, a) for a in manifest["neural"]["artifacts"]}
    ready = platform_ok and isolated and bool(packages) and bool(artifacts) and all(v == "ok" for v in [*packages.values(), *artifacts.values()])
    return {"profile": manifest["profile"], "platform_ok": platform_ok,
            "isolated": isolated, "packages": packages, "artifacts": artifacts,
            "ready": ready}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--models", required=True, type=Path)
    args = p.parse_args()
    try:
        if os.geteuid() == 0:
            raise ValueError("Run as runtime owner.")
        manifest = json.loads((ROOT / "dependencies.json").read_text(encoding="utf-8"))
        if manifest["schema"] != 1:
            raise ValueError("Unsupported manifest.")
        result = check(manifest, requirements(ROOT / "neural-requirements.txt"), args.models)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["ready"] else 1
    except Exception:
        print(json.dumps({"ready": False, "error": "runtime_preflight_unavailable"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
