"""Generated-only real FFmpeg check for the experimental audiobook scanner."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from typing import cast

from muteinous.core.scan import ScanFailure
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.sources.scheduled import (
    OriginalCheck,
    source_verification_capacities,
)
from muteinous.models.source import SourceAssetId
from muteinous.plugins.audiobooks.scan import (
    SCAN_BACKEND,
    AudiobookScan,
    submit_audiobook_scan,
    validate_audiobook_scan_plan,
)
from muteinous.plugins.audiobooks.decode import count_decoded_frames
from muteinous.plugins.audiobooks.tools import ToolIdentity, identify_tool
from muteinous.plugins.video_games.scanning.job import ProvisionalNamespace


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _run(argv: list[str]) -> None:
    subprocess.run(argv, check=True, stdin=subprocess.DEVNULL)


def _make_fixture(
    ffmpeg: Path,
    directory: Path,
    *,
    name: str,
    sample_rate: int,
    channels: int,
    duration: str,
    rich: bool,
) -> Path:
    output = directory / name
    argv = [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:sample_rate={sample_rate}:duration={duration}",
    ]
    if rich:
        chapters = directory / "chapters.txt"
        chapters.write_text(
            ";FFMETADATA1\n"
            "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=4000\ntitle=Opening\n"
            "[CHAPTER]\nTIMEBASE=1/1000\nSTART=4000\nEND=8000\ntitle=Closing\n",
            encoding="utf-8",
            newline="\n",
        )
        argv.extend(
            [
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=64x64:d=1",
                "-f",
                "ffmetadata",
                "-i",
                str(chapters),
            ]
        )
    argv.extend(
        [
            "-map",
            "0:a",
        ]
    )
    if rich:
        argv.extend(["-map", "1:v", "-map_metadata", "2", "-map_chapters", "2"])
    argv.extend(
        [
            "-ac",
            str(channels),
            "-c:a",
            "aac",
            "-b:a",
            "64k",
        ]
    )
    if rich:
        argv.extend(
            [
                "-c:v",
                "png",
                "-disposition:v",
                "attached_pic",
                "-metadata",
                "title=Title e\u0301  \U0001d11e",
                "-metadata",
                "description=Description e\u0301  \U0001d11e",
                "-metadata",
                "comment=Comment e\u0301  \U0001d11e",
            ]
        )
    argv.extend(["-f", "mp4", str(output)])
    _run(argv)
    return output


def _scan(ffmpeg: ToolIdentity, source: Path) -> AudiobookScan:
    def original(provider: str, source_id: str, root: Path) -> str | None:
        return None if provider == "audiobooks" and source_id == "generated" else "not original"

    queue = JobQueue(
        source_verification_capacities({"cpu": 1}),
        lambda plan: (
            validate_audiobook_scan_plan(plan, original)
            if plan.backend == SCAN_BACKEND
            else None
        ),
    )
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "generated"),
            path=source,
            check_original=original,
            ffmpeg=ffmpeg,
        )
        if not queue.drain(120):
            raise RuntimeError(f"Timed out waiting for scan: {source.name}")
        snapshot = queue.snapshot(job)
        if snapshot.state != JobState.COMPLETED:
            raise RuntimeError(f"Scan job {source.name}: {snapshot.state}: {snapshot.detail}")
        return cast(AudiobookScan, snapshot.result)
    finally:
        queue.close()


def _describe_scan(
    label: str, source: Path, tool: ToolIdentity, *, allow_refusal: bool = False
) -> AudiobookScan | None:
    before = _sha256(source)
    scan = _scan(tool, source)
    after = _sha256(source)
    if before != after:
        raise AssertionError(f"Source changed during scan: {source.name}")
    failures = scan.result.failures
    if failures:
        failure = failures[SourceAssetId(source.name)]
        if allow_refusal:
            print(f"{label}: refused={failure.kind.value}: {failure.detail}")
            print(f"  source_sha256={before} unchanged={before == after}")
            return None
        raise AssertionError(
            f"{label} unexpectedly refused: {failure.kind.value}: {failure.detail}"
        )
    if scan.profile is None:
        raise AssertionError(f"{label} completed without a qualified profile")
    decoded = count_decoded_frames(tool.path, source, scan.profile)
    print(
        f"{label}: frames={scan.profile.presentation_frames} "
        f"rate={scan.profile.rate} channels={scan.profile.channels} "
        f"decoded_count={decoded}"
    )
    print(
        "  segment_ids="
        + json.dumps(sorted(segment.id for segment in scan.result.segments), ensure_ascii=True)
    )
    print("  texts=" + json.dumps(dict(scan.texts), ensure_ascii=True, sort_keys=True))
    print(
        "  chapters="
        + repr([(chapter.title, str(chapter.start)) for chapter in scan.metadata.chapters])
    )
    print(f"  artwork={scan.metadata.artwork!r}")
    print(f"  fingerprint={scan.result.fingerprints[SourceAssetId(source.name)]}")
    print(f"  source_sha256={before} unchanged={before == after}")
    return scan


def _describe_refusal(label: str, source: Path, tool: ToolIdentity) -> None:
    before = _sha256(source)
    scan = _scan(tool, source)
    after = _sha256(source)
    if before != after:
        raise AssertionError(f"Source changed during refusal check: {source.name}")
    failure: ScanFailure | None = scan.result.failures.get(SourceAssetId(source.name))
    if failure is None:
        raise AssertionError(f"{label} was not refused")
    print(f"{label}: refused={failure.kind.value}: {failure.detail}")
    print(f"  source_sha256={before} unchanged={before == after}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ffmpeg", type=Path, help="absolute path to the selected ffmpeg executable")
    args = parser.parse_args()
    ffmpeg = args.ffmpeg
    if not ffmpeg.is_absolute():
        parser.error("ffmpeg path must be absolute")
    tool = identify_tool(ffmpeg)
    print(f"tool_path={tool.path}")
    print(f"tool_sha256={tool.sha256}")
    print(f"tool_version={tool.version_banner}")
    print(f"tool_configuration={tool.configuration_line}")
    print(f"tool_flags={sorted(tool.flags)!r}")

    with tempfile.TemporaryDirectory(prefix="muteinous-audiobook-scan-") as temporary:
        directory = Path(temporary)
        mono = _make_fixture(
            ffmpeg,
            directory,
            name="mono.m4b",
            sample_rate=44100,
            channels=1,
            duration="7.31",
            rich=False,
        )
        rich = _make_fixture(
            ffmpeg,
            directory,
            name="stereo.m4b",
            sample_rate=48000,
            channels=2,
            duration="8",
            rich=True,
        )
        _describe_scan("mono_no_metadata", mono, tool)
        rich_scan = _describe_scan(
            "stereo_chapters_cover", rich, tool, allow_refusal=True
        )
        expected_texts = {
            "field:©nam": "Title e\u0301  \U0001d11e",
            "field:desc": "Description e\u0301  \U0001d11e",
            "field:©cmt": "Comment e\u0301  \U0001d11e",
            "chapter:0": "Opening",
            "chapter:1": "Closing",
        }
        if rich_scan is not None:
            if dict(rich_scan.texts) != expected_texts:
                raise AssertionError(
                    f"Unexpected exact metadata text: {dict(rich_scan.texts)!r}"
                )
            if [
                (chapter.title, chapter.start) for chapter in rich_scan.metadata.chapters
            ] != [("Opening", 0), ("Closing", 4)]:
                raise AssertionError("Unexpected chapters")
            if not rich_scan.metadata.artwork:
                raise AssertionError("Expected attached cover artwork")

        truncated = directory / "truncated.m4b"
        truncated.write_bytes(mono.read_bytes()[:-1])
        _describe_refusal("truncated_copy", truncated, tool)

        wav = directory / "renamed.wav"
        _run(
            [
                str(ffmpeg),
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=44100:duration=1",
                "-c:a",
                "pcm_s16le",
                str(wav),
            ]
        )
        disguised = directory / "wav_as_m4b.m4b"
        wav.rename(disguised)
        _describe_refusal("wav_renamed_m4b", disguised, tool)

        video = directory / "video_track.m4b"
        _run(
            [
                str(ffmpeg),
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=48000:duration=2",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=64x64:rate=1:duration=2",
                "-map",
                "0:a",
                "-map",
                "1:v",
                "-c:a",
                "aac",
                "-c:v",
                "mpeg4",
                "-f",
                "mp4",
                str(video),
            ]
        )
        _describe_refusal("video_track", video, tool)


if __name__ == "__main__":
    main()
