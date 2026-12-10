"""Build a local synthetic word-alignment corpus with SAPI on Windows."""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import wave
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

RATE = 16000
NAMES = (
    "Zorvath Kaelindra Vel'Thorun Myr'keth Aeloria Dravennor Qyrel Vashira "
    "Thalorien Xandros Nymeris Orynth Caladrel Vaelora Keth'ra Morvane "
    "Eryndor Sylvaris Tazmira Korvax Elowen Vireth Orlanna Duskryn "
    "Raventh Iskaria Malverin Zephara Quorlan Avaris Thryssia Veylorn "
    "Nerathis Kaldora Yllara Vorenth Seryndel Ashkarin Luthien"
).split()
SENTENCES = (
    "The old map shows a quiet road.",
    "Please carry three silver keys tomorrow.",
    "A careful scout heard the distant signal.",
    "The seventh lantern marks the northern gate.",
    "Bring twelve blue stones to the harbor.",
    "The small green banner crossed the valley.",
    "At dawn the keeper opened the hidden door.",
    "Two brave travelers found an ancient crown.",
)
PUNCTUATED = ("Vel'Thorun waits near the well.", "Find the silver key-then return.")


def trim_voiced(
    samples: np.ndarray, threshold: float = 0.012
) -> tuple[np.ndarray, int, int]:
    """Trim to 12 ms RMS windows above threshold; boundaries inherit that bias."""
    if not len(samples):
        return samples, 0, 0
    frame = max(1, round(RATE * 0.012))
    usable = len(samples) // frame * frame
    if not usable:
        return samples, 0, len(samples)
    energy = np.sqrt(np.mean(samples[:usable].reshape(-1, frame) ** 2, axis=1))
    active = np.flatnonzero(energy >= threshold)
    if not len(active):
        return samples, 0, len(samples)
    start = int(active[0]) * frame
    end = min(len(samples), (int(active[-1]) + 1) * frame)
    return samples[start:end], start, end


def concatenate_truth(
    entries: list[tuple[str, np.ndarray, bool]],
    gaps: list[int],
    leading: int,
    trailing: int,
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Concatenate trimmed words and return exact construction boundaries."""
    pieces = [np.zeros(leading, dtype=np.float32)]
    cursor = leading
    truth = []
    for index, (word, audio, invented) in enumerate(entries):
        start = cursor
        pieces.append(audio)
        cursor += len(audio)
        truth.append(
            {
                "text": word,
                "start": start / RATE,
                "end": cursor / RATE,
                "is_invented": invented,
            }
        )
        if index < len(gaps):
            pieces.append(np.zeros(gaps[index], dtype=np.float32))
            cursor += gaps[index]
    pieces.append(np.zeros(trailing, dtype=np.float32))
    return np.concatenate(pieces), truth


def _synthesize_words(out: Path, words: list[str]) -> dict[str, np.ndarray]:
    temp = out / "_sapi"
    temp.mkdir(parents=True, exist_ok=True)
    source = temp / "words.json"
    script = temp / "synth.ps1"
    source.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    script.write_text(
        r"""
param([string]$InputFile,[string]$Output)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$words=Get-Content -Raw -Encoding UTF8 $InputFile | ConvertFrom-Json
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.Rate=0; $s.Volume=100
for($i=0;$i -lt $words.Count;$i++) {
  $s.SetOutputToWaveFile((Join-Path $Output ($i.ToString()+'.wav')),
    [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono))
  $s.Speak([string]$words[$i]); $s.SetOutputToNull()
}
$s.Dispose()
""".strip(),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-InputFile",
            str(source),
            "-Output",
            str(temp),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"SAPI word synthesis failed: {result.stderr.strip()}")
    audio = {}
    for index, word in enumerate(words):
        with wave.open(str(temp / f"{index}.wav"), "rb") as stream:
            raw = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
        audio[word] = trim_voiced(raw.astype(np.float32) / 32768)[0]
    return audio


def make_corpus(out: Path, seed: int = 1, count: int = 180) -> dict[str, Any]:
    if os.name != "nt":
        raise RuntimeError("Synthetic corpus generation requires Windows SAPI")
    if count < 1:
        raise ValueError("count must be positive")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    names = NAMES * ((count + len(NAMES) - 1) // len(NAMES))
    clip_specs = []
    all_words = set()
    for i in range(count):
        kind = (
            ("silence", "white_noise", "vocal_effort_noise")[i] if i < 3 else "speech"
        )
        if kind != "speech":
            clip_specs.append((kind, []))
            continue
        sentence = rng.choice(SENTENCES + PUNCTUATED)
        tokens = sentence.split()
        invented = []
        for _ in range(rng.randint(1, 3) if i % 3 == 0 else 0):
            name = names[(i + len(invented) * 7) % len(names)]
            tokens.insert(rng.randrange(len(tokens) + 1), name)
            invented.append(name)
        all_words.update(tokens)
        clip_specs.append((kind, [(word, word in invented) for word in tokens]))
    synthesized = _synthesize_words(out, sorted(all_words))
    truth_path = out / "truth.jsonl"
    duration_total = 0.0
    composition: Counter[str] = Counter()
    truth_checks = {
        "clips_checked": 0,
        "monotone": True,
        "non_overlapping": True,
        "inside_clip": True,
    }
    with truth_path.open("w", encoding="utf-8", newline="\n") as truth_stream:
        for i, (kind, words) in enumerate(clip_specs):
            clip_id = f"clip-{i:04d}"
            path = out / f"{clip_id}.wav"
            if kind == "speech":
                entries = [
                    (word, synthesized[word], invented) for word, invented in words
                ]
                gaps = [
                    rng.randint(50, 400) * RATE // 1000 for _ in range(len(entries) - 1)
                ]
                audio, timings = concatenate_truth(entries, gaps, RATE // 5, RATE // 4)
                if i % 7 == 0 and len(audio):
                    noise = np.random.default_rng(seed + i).normal(0, 0.001, len(audio))
                    audio = audio + noise.astype(np.float32)
                if len(audio) > 25 * RATE:
                    raise RuntimeError("Generated speech clip exceeds 25 seconds")
                words_out = [
                    {
                        **timing,
                        "is_invented": timing["is_invented"],
                        "punctuation": timing["text"],
                    }
                    for timing in timings
                ]
            elif kind == "silence":
                audio = np.zeros(RATE * 3, dtype=np.float32)
                words_out = []
            else:
                audio = np.zeros(RATE * 3, dtype=np.float32)
                rng_noise = np.random.default_rng(seed + i)
                if kind == "white_noise":
                    audio[:] = rng_noise.normal(0, 0.04, len(audio))
                else:
                    for start in (RATE // 2, RATE * 3 // 2, RATE * 5 // 2):
                        length = RATE // 10
                        audio[start : start + length] = rng_noise.normal(
                            0, 0.07, length
                        )
                words_out = []
            pcm = np.clip(audio * 32767, -32768, 32767).astype("<i2")
            duration = len(pcm) / RATE
            duration_total += duration
            composition[kind] += 1
            previous_end = 0.0
            for word in words_out:
                start, end = word["start"], word["end"]
                truth_checks["monotone"] &= start >= previous_end
                truth_checks["non_overlapping"] &= start >= previous_end
                truth_checks["inside_clip"] &= 0 <= start < end <= duration
                previous_end = end
            truth_checks["clips_checked"] += 1
            with wave.open(str(path), "wb") as target:
                target.setnchannels(1)
                target.setsampwidth(2)
                target.setframerate(RATE)
                target.writeframes(pcm.tobytes())
            truth_stream.write(
                json.dumps(
                    {"clip_file": path.name, "words": words_out, "kind": kind},
                    ensure_ascii=False,
                )
                + "\n"
            )
    for item in (out / "_sapi").glob("*"):
        item.unlink()
    (out / "_sapi").rmdir()
    speech_truth = [words for kind, words in clip_specs if kind == "speech"]
    return {
        "clip_count": count,
        "seed": seed,
        "truth": str(truth_path),
        "duration_seconds": duration_total,
        "composition": {
            "sentence_clips": composition["speech"],
            "invented_name_clips": sum(
                any(invented for _, invented in words) for words in speech_truth
            ),
            "invented_name_words": sum(
                invented for words in speech_truth for _, invented in words
            ),
            "negative_controls": {
                kind: composition[kind]
                for kind in ("silence", "white_noise", "vocal_effort_noise")
            },
        },
        "truth_sanity": truth_checks,
    }


def main() -> None:
    default = (
        Path(os.environ.get("LOCALAPPDATA", Path.home()))
        / "Temp/opencode/aligner-research/synthetic"
    )
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=default)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=180)
    args = parser.parse_args()
    print(json.dumps(make_corpus(args.out, args.seed, args.count), indent=2))


if __name__ == "__main__":
    main()
