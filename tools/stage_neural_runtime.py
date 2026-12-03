"""Stage a new isolated neural runtime from hash-locked local wheels and models.

Run as the non-root bench owner. Never changes an existing runtime, service,
site config, or active model. The resulting candidate requires explicit
promotion by an authorized deployment manager.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import check_neural_runtime as check

ROOT = check.ROOT


def lock_pins(path):
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+) --hash=sha256:([0-9a-f]{64})", line)
        if not match:
            raise ValueError("Invalid wheel lock.")
        name, version, _ = match.groups()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in result:
            raise ValueError("Duplicate locked package.")
        result[key] = version
    return result


def copy_model(source, target, artifact):
    if check.artifact_status(source, artifact) != "ok":
        raise ValueError("Model source integrity failed.")
    name = artifact["name"]
    fd = os.open(source / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as src, (target / name).open("xb") as dst:
        info = os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= check.MAX_ARTIFACT:
            raise ValueError("Invalid model source.")
        # Bound the copy even if an untrusted source changes concurrently.
        remaining = check.MAX_ARTIFACT
        while True:
            chunk = src.read(min(1024 * 1024, remaining + 1))
            if not chunk:
                break
            remaining -= len(chunk)
            if remaining < 0:
                raise ValueError("Model exceeds bound.")
            dst.write(chunk)
    if check.artifact_status(target, artifact) != "ok":
        raise ValueError("Copied model integrity failed.")


def run_command(args):
    # No shell, no pip config or index access, no inherited pip environment.
    env = {k:v for k,v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
    env["PIP_CONFIG_FILE"] = os.devnull
    subprocess.run(args, env=env, check=True, timeout=240,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stage(parent, wheels, models):
    manifest = json.loads((ROOT / "dependencies.json").read_text())
    p = manifest["platform"]
    if (platform.system() != p["system"] or platform.machine() != p["machine"]
            or ".".join(map(str, sys.version_info[:2])) != p["python"]):
        raise ValueError("Unsupported candidate platform.")
    lock = ROOT / manifest["neural"]["wheel_lock"]
    if lock_pins(lock) != check.requirements(ROOT / "neural-requirements.txt"):
        raise ValueError("Version and hash manifests differ.")
    if not parent.is_dir() or parent.is_symlink() or parent.stat().st_uid != os.getuid() or parent.stat().st_mode & 0o077:
        raise ValueError("Expected private owner-managed staging parent.")
    if not wheels.is_dir() or wheels.is_symlink() or not models.is_dir() or models.is_symlink():
        raise ValueError("Expected local artifact directories.")
    candidate = Path(tempfile.mkdtemp(prefix="neural-candidate-", dir=parent))
    try:
        dest = candidate / "models"
        dest.mkdir(mode=0o700)
        for artifact in manifest["neural"]["artifacts"]:
            copy_model(models, dest, artifact)
        run_command([sys.executable, "-I", "-m", "venv", str(candidate / "venv")])
        python = str(candidate / "venv" / "bin" / "python")
        run_command([python, "-I", "-m", "pip", "--isolated", "install",
                     "--disable-pip-version-check", "--no-index", "--find-links", str(wheels),
                     "--only-binary=:all:", "--require-hashes", "--no-deps", "-r", str(lock)])
        run_command([python, "-I", "-m", "pip", "--isolated", "check"])
        run_command([python, "-I", str(Path(check.__file__).resolve()), "--models", str(dest)])
        run_command([python, "-I", "-c", "import kokoro_onnx, onnxruntime, numpy"])
        (candidate / "verified.json").write_text(json.dumps({"profile":manifest["profile"], "verified":True})+"\n")
        return candidate
    except Exception:
        shutil.rmtree(candidate)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--parent", required=True, type=Path)
    p.add_argument("--wheels", required=True, type=Path)
    p.add_argument("--models", required=True, type=Path)
    args = p.parse_args()
    try:
        if os.geteuid() == 0:
            raise ValueError("Run as non-root runtime owner.")
        os.umask(0o077)
        candidate = stage(args.parent.resolve(), args.wheels.resolve(), args.models.resolve())
        print(json.dumps({"ready":True,"candidate":str(candidate)}))
        return 0
    except Exception:
        print(json.dumps({"ready":False,"error":"neural_candidate_stage_failed"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
