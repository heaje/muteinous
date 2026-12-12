"""Opt-in desktop-browser technical verification using generated speech only.

Uses installed Node 22+ and Chromium-family browsers; no package acquisition,
model execution, game audio, screenshots, or private evaluation data.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import math
import struct
import os
import shutil
import subprocess
import tempfile
import threading
import wave
from argparse import Namespace
from pathlib import Path

from interface import Server
from interface_state import Sessions
from listen_cuts import prepare
from test_listen_cuts import fixture


def generated_speech(path: Path) -> None:
    phrase = "Alpha, uh, be, Charlie, delta, echo."
    if os.name == "nt":
        env = dict(os.environ, MUTEINOUS_FIXTURE_WAV=str(path))
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.SetOutputToWaveFile($env:MUTEINOUS_FIXTURE_WAV); "
            f"$s.Speak('{phrase}'); $s.Dispose()"
        )
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env=env, check=True, timeout=30,
        )
    elif command := shutil.which("espeak") or shutil.which("espeak-ng"):
        subprocess.run([command, "-w", str(path), phrase], check=True, timeout=30)
    else:
        raise RuntimeError("No installed speech generator; no download authorized")


def setup(root: Path) -> Path:
    dataset = root / "dataset"
    dataset.mkdir()
    manifest, clips, hypotheses, annotations = fixture(dataset)
    path = clips / "c0001.wav"
    generated_speech(path)
    with wave.open(str(path), "rb") as source:
        duration = source.getnframes() / source.getframerate()
        info = {
            "duration_seconds": duration, "sample_rate": source.getframerate(),
            "channels": source.getnchannels(), "bits": source.getsampwidth() * 8,
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    if duration < 2:
        raise RuntimeError("Generated speech fixture is unexpectedly short")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["clips"][0].update(info)
    manifest.write_text(json.dumps(data), encoding="utf-8")
    data = json.loads(hypotheses.read_text(encoding="utf-8"))
    for i, word in enumerate(data["words"]):
        # Deliberately synthetic intervals: this is playback verification,
        # not evidence of alignment accuracy or the quality of a censor cut.
        word["start"] = duration * (i + 0.2) / 6
        word["end"] = duration * (i + 0.8) / 6
    hypotheses.write_text(json.dumps(data) + "\n", encoding="utf-8")
    args = Namespace(
        manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
        annotations=annotations, mode="asr", out=root / "run-a",
        targets_per_clip=1, seed=4, head_ms=0, tail_ms=0, min_letters=3,
        limit_clips=None, paired_with=None,
    )
    with contextlib.redirect_stdout(io.StringIO()):
        prepare(args)
        args.paired_with = args.out
        args.out = root / "run-b"
        prepare(args)
    # An additional deterministic tone validates pitch processing, not speech quality.
    tone_dataset = root / "tone-dataset"
    tone_dataset.mkdir()
    tone_manifest, tone_clips, _, _ = fixture(tone_dataset)
    tone_path = tone_clips / "c0001.wav"
    rate = 16000
    with wave.open(str(tone_path), "wb") as tone:
        tone.setnchannels(1)
        tone.setsampwidth(2)
        tone.setframerate(rate)
        tone.writeframes(b"".join(
            struct.pack("<h", round(10000 * math.sin(2 * math.pi * 440 * n / rate)))
            for n in range(rate * 6)
        ))
    tone_data = json.loads(tone_manifest.read_text(encoding="utf-8"))
    tone_data["clips"][0].update(
        duration_seconds=6.0, sample_rate=rate, channels=1, bits=16,
        source_sha256=hashlib.sha256(tone_path.read_bytes()).hexdigest(),
    )
    tone_manifest.write_text(json.dumps(tone_data), encoding="utf-8")
    config = root / "config.json"
    config.write_text(json.dumps({
        "schema": 1,
        "sessions": [
            {"kind": "annotation", "dataset": str(dataset)},
            {"kind": "listening", "runs": [str(root / "run-a"), str(root / "run-b")],
             "seed": 9},
            {"kind": "annotation", "dataset": str(tone_dataset)},
        ],
    }), encoding="utf-8")
    return config


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="append", required=True, type=Path)
    args = parser.parse_args()
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Installed Node 22+ required; no download authorized")
    version = subprocess.run(
        [node, "--version"], check=True, capture_output=True, text=True,
    ).stdout.strip()
    try:
        major = int(version.removeprefix("v").split(".", 1)[0])
    except ValueError as error:
        raise RuntimeError(f"Could not determine Node version from {version!r}") from error
    if major < 22:
        raise RuntimeError(f"Installed Node 22+ required; found {version}")
    for browser in args.browser:
        if not browser.is_file():
            raise RuntimeError("Selected browser is unavailable")
        if browser.name.lower().split(".", 1)[0] not in {
            "chrome", "chromium", "chromium-browser", "msedge",
        }:
            raise RuntimeError("Only Chromium-family browser executables are supported")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = setup(root)
            with Server(Sessions(config, root / "state")) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    subprocess.run(
                        [node, str(Path(__file__).with_suffix(".mjs")),
                         str(browser), server.origin, str(root / "profile")],
                        check=True, timeout=100,
                    )
                finally:
                    server.shutdown()
                    worker.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
