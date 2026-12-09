"""Exercise verification against a generated short AAC audiobook fixture."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.audiobook_filter import censor, verify


def _run(command: list[str]) -> None:
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, capture_output=True)


def run(ffmpeg: Path) -> int:
    ffmpeg = ffmpeg.resolve()
    if not ffmpeg.is_file():
        raise ValueError("FFmpeg executable is required")
    with tempfile.TemporaryDirectory(prefix="audiobook-verify-real-") as tmp:
        root = Path(tmp)
        source_dir, output_dir, report_dir = (
            root / "source",
            root / "output",
            root / "reports",
        )
        source_dir.mkdir()
        output_dir.mkdir()
        report_dir.mkdir()
        source = source_dir / "synthetic.m4b"
        _run(
            [
                str(ffmpeg),
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=44100:duration=12",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-f",
                "ipod",
                str(source),
            ]
        )
        wordlist = root / "words.toml"
        wordlist.write_text(
            """[[word]]
text = "hell"
match = "word"
category = "profanity"
level = "moderate"
[presets.moderate]
include = ["profanity:moderate"]
[presets.strict]
include = ["profanity:*"]
""",
            encoding="utf-8",
        )
        words = root / "words.json"
        words.write_text(
            json.dumps(
                {
                    "pipeline_signature": "fixture",
                    "words": [
                        {"index": 0, "text": "hello", "start_s": 5.0, "end_s": 5.3},
                        {"index": 1, "text": "hell", "start_s": 6.0, "end_s": 6.4},
                    ],
                }
            ),
            encoding="utf-8",
        )
        metrics = root / "metrics.json"
        metrics.write_text(
            json.dumps(
                {
                    "source_before": {"sha256": censor._hash_file(source)},
                    "windows_unresolved": [],
                }
            ),
            encoding="utf-8",
        )
        edits_dir = root / "censor-report"
        edits_dir.mkdir()
        args = argparse.Namespace(
            ffmpeg=ffmpeg,
            book=source,
            words_json=words,
            wordlist=wordlist,
            preset="moderate",
            out_dir=edits_dir,
            output_dir=output_dir,
            before_ms=80,
            after_ms=80,
            fade_ms=8,
            dry_run=False,
        )
        if censor._run(args) != 0:
            raise RuntimeError("synthetic censor failed")
        result = verify._run(
            argparse.Namespace(
                ffmpeg=ffmpeg,
                source=source,
                output=output_dir / "synthetic (Censored).m4b",
                edits_json=edits_dir / "edits.json",
                words_json=words,
                wordlist=wordlist,
                models_root=root,
                out_dir=report_dir,
                preset="moderate",
                seek_seconds=1,
                listen_count=3,
                skip_retranscribe=True,
            )
        )
        report = json.loads((report_dir / "verify.json").read_text(encoding="utf-8"))
        failures = [
            item["label"] for item in report["checks"] if item["status"] == "FAIL"
        ]
        print("PASS: synthetic verification generated reports")
        print("INFO: retranscription skipped for speech-less synthetic fixture")
        print(f"INFO: recorded {len(report['checks'])} checks")
        for label in failures:
            print(f"FAIL: {label}")
        return 1 if result == 4 else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ffmpeg", type=Path)
    args = parser.parse_args()
    try:
        return run(args.ffmpeg)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"FAIL: synthetic verification: {type(error).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
