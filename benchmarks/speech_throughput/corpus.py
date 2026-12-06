"""Generate a local Windows SAPI PCM-WAV throughput corpus."""

from __future__ import annotations

import argparse
import json
import random
import struct
import subprocess
import wave
from pathlib import Path
from statistics import median

import numpy as np


def make_corpus(out: Path, seed: int = 1, count: int = 320) -> dict[str, object]:
    out.mkdir(parents=True, exist_ok=True)
    temp = out / "_sapi"
    temp.mkdir(exist_ok=True)
    rng = random.Random(seed)
    topics = [
        "A careful listener hears every word.",
        "The small blue boat crossed the harbor.",
        "Please bring the green folder tomorrow.",
        "Neighbors gathered near the station.",
        "The measurement records accurate timing.",
        "The curious student asked another question.",
    ]
    clips = []
    for i in range(count):
        nonspeech = i % 10 == 0
        short = i < 6
        nlines = 1 if short else max(1, min(5, round(rng.lognormvariate(-0.2, 0.65))))
        if i == count - 1:
            nlines = 30
        clips.append(
            {
                "id": f"clip-{i:04}",
                "text": " ".join(rng.choice(topics) for _ in range(nlines)),
                "kind": "noise"
                if nonspeech and i % 2
                else "silence"
                if nonspeech
                else "speech",
            }
        )
    input_file = temp / "corpus.json"
    input_file.write_text(json.dumps(clips), encoding="utf-8")
    ps = temp / "make.ps1"
    ps.write_text(
        r"""
param([string]$InputFile,[string]$Output)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$items=Get-Content -Raw -Encoding UTF8 $InputFile | ConvertFrom-Json
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.Rate=0; $s.Volume=100
foreach($item in $items) {
  if($item.kind -eq 'speech') {
    $s.SetOutputToWaveFile((Join-Path $Output ($item.id+'.wav')),
      [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(48000,
      [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
      [System.Speech.AudioFormat.AudioChannel]::Mono))
    $s.Speak($item.text); $s.SetOutputToNull()
  }
}
$s.Dispose()
""".strip(),
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps),
            "-InputFile",
            str(input_file),
            "-Output",
            str(temp),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(f"Windows SAPI synthesis failed: {completed.stderr.strip()}")
    durations: list[float] = []
    formats: dict[str, int] = {}
    for item in clips:
        path = out / f"{item['id']}.wav"
        if item["kind"] == "silence":
            samples = np.zeros(96000, dtype=np.int16)
            rate, width = 48000, 2
        elif item["kind"] == "noise":
            samples = (
                np.random.default_rng(seed + int(item["id"][-4:]))
                .normal(0, 1500, 96000)
                .clip(-32768, 32767)
                .astype(np.int16)
            )
            rate, width = 48000, 2
        else:
            with wave.open(str(temp / f"{item['id']}.wav"), "rb") as source:
                if source.getnchannels() != 1 or source.getframerate() != 48000:
                    raise RuntimeError("SAPI output was not 48 kHz mono")
                samples = np.frombuffer(
                    source.readframes(source.getnframes()), dtype="<i2"
                ).copy()
            if len(samples) < 1:
                samples = np.zeros(1, dtype=np.int16)
            if len(samples) > 25 * 48000:
                samples = samples[: 25 * 48000]
            if i_short(item["id"]):
                samples = samples[: max(1, int(0.2 * 48000))]
            rate = 22050 if int(item["id"][-4:]) % 20 == 1 else 48000
            if rate != 48000:
                new_len = round(len(samples) * rate / 48000)
                samples = (
                    np.interp(
                        np.arange(new_len) * 48000 / rate,
                        np.arange(len(samples)),
                        samples,
                    )
                    .round()
                    .clip(-32768, 32767)
                    .astype(np.int16)
                )
            width = 3 if int(item["id"][-4:]) % 10 == 3 else 2
        if width == 3:
            values = samples.astype(np.int32)
            raw = (
                np.column_stack(
                    (values & 255, (values >> 8) & 255, (values >> 16) & 255)
                )
                .astype(np.uint8)
                .tobytes()
            )
            write_pcm(path, raw, rate, 3)
        else:
            with wave.open(str(path), "wb") as target:
                target.setnchannels(1)
                target.setsampwidth(2)
                target.setframerate(rate)
                target.writeframes(samples.astype("<i2").tobytes())
        duration = len(samples) / rate
        durations.append(duration)
        formats[f"{rate}/{width * 8}-bit"] = (
            formats.get(f"{rate}/{width * 8}-bit", 0) + 1
        )
    for path in temp.glob("*"):
        path.unlink()
    temp.rmdir()
    return {
        "clip_count": count,
        "audio_seconds": sum(durations),
        "duration_median": median(durations),
        "duration_max": max(durations),
        "format_mix": formats,
    }


def i_short(name: str) -> bool:
    return int(name[-4:]) < 6


def write_pcm(path: Path, data: bytes, rate: int, width: int) -> None:
    channels = 1
    fmt = struct.pack("<HHIIHH", 1, channels, rate, rate * width, width, width * 8)
    body = (
        b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"data"
        + struct.pack("<I", len(data))
        + data
    )
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body) + 4) + b"WAVE" + body)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    print(json.dumps(make_corpus(args.out, args.seed), indent=2))


if __name__ == "__main__":
    main()
