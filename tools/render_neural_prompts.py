"""Offline neural IVR prompt renderer for a trusted deployment operator.

Use an isolated Python environment with the reviewed Kokoro ONNX runtime and
verified local model assets. It renders into a private staging directory only,
does not contact Meta or a speech API, and does not mutate Frappe or systemd.
Publish only validated assets using the voice service's existing exact-text
SHA-256 cache contract. This is not yet the end-user Flow Builder integration.
"""
import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import wave

MAX_BYTES = 8000
MAX_PROMPTS = 200
MAX_AUDIO_SECONDS = 29.5
MAX_OGG = 2 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024
VOICE = re.compile(r"[ab][fm]_[a-z0-9_]{1,32}")
LANGUAGE = {"en-us", "en-gb"}
MODEL_SHA256 = "ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c"
VOICES_SHA256 = "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"


def asset_name(prompt):
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest() + ".ogg"


def validate_prompts(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_PROMPTS:
        raise ValueError("Invalid prompt collection.")
    result = []
    for prompt in value:
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode("utf-8")) > MAX_BYTES:
            raise ValueError("Invalid prompt.")
        if prompt not in result:
            result.append(prompt)
    return result


def verify_digest(path, expected):
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != expected:
        raise ValueError("Neural model integrity check failed.")


def validate_profile(voice, lang, speed):
    if (not VOICE.fullmatch(voice) or lang not in LANGUAGE or
        (voice[0] == "a") != (lang == "en-us") or not math.isfinite(speed) or not 0.8 <= speed <= 1.2):
        raise ValueError("Unsupported English neural voice profile.")


def render(kokoro, prompt, voice, lang, speed, ffmpeg):
    import numpy as np
    samples, rate = kokoro.create(prompt, voice=voice, speed=speed, lang=lang)
    samples = np.asarray(samples)
    if (samples.ndim != 1 or not isinstance(rate, (int, np.integer)) or not 8000 <= rate <= 48000
            or samples.size == 0 or samples.size / rate > MAX_AUDIO_SECONDS or not np.isfinite(samples).all()):
        raise ValueError("Invalid or excessive neural audio.")
    pcm = np.round(np.clip(samples, -1, 1) * 32767).astype("<i2")
    if not np.any(pcm):
        raise ValueError("Empty neural audio.")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(int(rate))
        out.writeframes(pcm.tobytes())
    # Fixed encoder arguments. Prompt never enters shell or process arguments.
    result = subprocess.run([str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error",
        "-f", "wav", "-i", "pipe:0", "-ac", "1", "-ar", "48000", "-c:a", "libopus",
        "-frame_duration", "20", "-b:a", "24000", "-f", "ogg", "pipe:1"],
        input=buf.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=20, check=True)
    if not 0 < len(result.stdout) <= MAX_OGG or not result.stdout.startswith(b"OggS"):
        raise ValueError("Invalid encoded neural audio.")
    return result.stdout


def write_asset(directory, prompt, data):
    dest = directory / asset_name(prompt)
    if dest.exists() or dest.is_symlink():
        raise ValueError("Staging destination already exists.")
    fd, tmp = tempfile.mkstemp(prefix=".neural-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # Create-only hard link, never overwrite an existing asset.
        os.link(tmp, dest)
    finally:
        os.unlink(tmp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--voices", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path, default=Path("/usr/bin/ffmpeg"))
    parser.add_argument("--voice", default="af_heart")
    parser.add_argument("--language", default="en-us")
    parser.add_argument("--speed", type=float, default=1.0)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        validate_profile(args.voice, args.language, args.speed)
        if not args.ffmpeg.is_absolute() or not args.ffmpeg.is_file():
            raise ValueError("Invalid encoder.")
        if not args.output.is_dir() or args.output.is_symlink() or args.output.stat().st_mode & 0o077:
            raise ValueError("Use a private staging directory.")
        raw = sys.stdin.buffer.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            raise ValueError("Prompt collection too large.")
        prompts = validate_prompts(json.loads(raw))
        verify_digest(args.model, MODEL_SHA256)
        verify_digest(args.voices, VOICES_SHA256)
        # Limit local inference CPU usage on shared Linux ERP hosts.
        if hasattr(os, "sched_getaffinity"):
            cpus = sorted(os.sched_getaffinity(0))
            os.sched_setaffinity(0, cpus[:2])
        os.environ.setdefault("OMP_NUM_THREADS", "2")
        from kokoro_onnx import Kokoro
        model = Kokoro(str(args.model), str(args.voices))
        for prompt in prompts:
            data = render(model, prompt, args.voice, args.language, args.speed, args.ffmpeg)
            write_asset(args.output, prompt, data)
        print(f"Rendered {len(prompts)} neural IVR prompt assets.")
    except Exception:
        # No prompt contents, model paths or provider errors in routine output.
        print("Neural prompt rendering failed; staging assets are not certified.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
