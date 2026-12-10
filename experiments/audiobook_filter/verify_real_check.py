"""Exercise verification against a generated short AAC audiobook fixture."""

from __future__ import annotations

import argparse
import contextlib
import io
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
        metadata = root / "chapters.ffmeta"
        metadata.write_text(
            ";FFMETADATA1\n"
            "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=15000\ntitle=Opening\n"
            "[CHAPTER]\nTIMEBASE=1/1000\nSTART=15000\nEND=30000\ntitle=Ending\n",
            encoding="utf-8",
        )
        cover = root / "cover.jpg"
        _run(
            [
                str(ffmpeg),
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:s=32x32:d=0.1",
                "-frames:v",
                "1",
                "-c:v",
                "mjpeg",
                "-q:v",
                "2",
                str(cover),
            ]
        )
        _run(
            [
                str(ffmpeg),
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=44100:duration=30",
                "-f",
                "ffmetadata",
                "-i",
                str(metadata),
                "-i",
                str(cover),
                "-map",
                "0:a:0",
                "-map",
                "2:v:0",
                "-map_metadata",
                "1",
                "-map_chapters",
                "1",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-c:v",
                "copy",
                "-disposition:v:0",
                "attached_pic",
                "-video_track_timescale",
                "90000",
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
                    "source_sha256": censor._hash_file(source),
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
            dry_run=True,
        )
        with contextlib.redirect_stdout(io.StringIO()):
            if censor._run(args) != 0:
                raise RuntimeError("synthetic edit fixture generation failed")
        _run(
            [
                str(ffmpeg),
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-i",
                str(source),
                "-map",
                "0:a:0",
                "-map",
                "0:v?",
                "-map_metadata",
                "0",
                "-map_chapters",
                "0",
                "-af",
                "volume=0:enable='between(t,5.92,6.48)'",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-c:v",
                "copy",
                "-disposition:v:0",
                "attached_pic",
                "-video_track_timescale",
                "90000",
                "-f",
                "ipod",
                str(output_dir / "synthetic (Censored).m4b"),
            ]
        )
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
        by_label = {item["label"]: item for item in report["checks"]}
        for required in (
            "attached cover bytes sha256",
            "chapter count",
            "chapter seek comparisons",
            "decoded frame count",
            "alignment probe lag samples",
        ):
            if required not in by_label or by_label[required]["status"] != "PASS":
                failures.append(f"required fixture check: {required}")
        if by_label["decoded frame count"]["value"]["source"] < 3 * 65536:
            failures.append("fixture did not span several decode blocks")
        for item in report["checks"]:
            print(f"{item['status']}: {item['label']}")
            if item["label"] == "chapter seek comparisons":
                print(f"INFO: chapter seek details: {item['value']}")
        print("INFO: retranscription skipped for speech-less synthetic fixture")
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
        print(f"FAIL: synthetic verification: {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
