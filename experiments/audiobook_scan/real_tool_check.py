"""Generated-only real FFmpeg check for the experimental audiobook scanner."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import struct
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
from muteinous.plugins.audiobooks.container import qualify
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


def _box_entries(
    data: bytes | bytearray, start: int, end: int
) -> list[tuple[bytes, int, int, int]]:
    entries = []
    offset = start
    while offset + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, offset)
        if size < 8 or offset + size > end:
            raise ValueError(f"invalid {kind!r} box at offset {offset}")
        entries.append((kind, offset, size, offset + 8))
        offset += size
    if offset != end:
        raise ValueError("trailing bytes in MP4 box sequence")
    return entries


def _child(
    data: bytes | bytearray, parent: tuple[bytes, int, int, int], kind: bytes
) -> tuple[bytes, int, int, int]:
    found = [
        entry
        for entry in _box_entries(data, parent[3], parent[1] + parent[2])
        if entry[0] == kind
    ]
    if len(found) != 1:
        raise ValueError(f"expected one {kind!r} box, found {len(found)}")
    return found[0]


def _patch_rate_declaration(source: Path, destination: Path) -> None:
    original = source.read_bytes()
    profile = qualify(io.BytesIO(original), len(original))
    data = bytearray(original)
    top = _box_entries(data, 0, len(data))
    moov = next(entry for entry in top if entry[0] == b"moov")
    mvhd = _child(data, moov, b"mvhd")
    audio_track = None
    for track in (entry for entry in _box_entries(data, moov[3], moov[1] + moov[2]) if entry[0] == b"trak"):
        mdia = _child(data, track, b"mdia")
        hdlr = _child(data, mdia, b"hdlr")
        if data[hdlr[3] + 8 : hdlr[3] + 12] == b"soun":
            if audio_track is not None:
                raise ValueError("generated source has multiple audio tracks")
            audio_track = (track, mdia)
    if audio_track is None:
        raise ValueError("generated source has no audio track")
    track, mdia = audio_track
    mdhd = _child(data, mdia, b"mdhd")
    minf = _child(data, mdia, b"minf")
    stbl = _child(data, minf, b"stbl")
    stsd = _child(data, stbl, b"stsd")
    sample_descriptions = _box_entries(data, stsd[3] + 8, stsd[1] + stsd[2])
    if len(sample_descriptions) != 1 or sample_descriptions[0][0] != b"mp4a":
        raise ValueError("generated source does not have one mp4a sample entry")
    mp4a = sample_descriptions[0]
    edts = _child(data, track, b"edts")
    elst = _child(data, edts, b"elst")
    if data[elst[3]] != 0 or struct.unpack_from(">I", data, elst[3] + 4)[0] != 1:
        raise ValueError("generated audio edit list is not one version-0 entry")
    movie_timescale = struct.unpack_from(">I", data, mvhd[3] + 12)[0]
    edit_duration = struct.unpack_from(">I", data, elst[3] + 8)[0]
    if not movie_timescale or edit_duration * profile.rate % movie_timescale:
        raise ValueError("generated edit list does not represent whole audio frames")
    presentation_frames = edit_duration * profile.rate // movie_timescale
    if presentation_frames != profile.presentation_frames:
        raise ValueError("generated edit list disagrees with qualified presentation")

    struct.pack_into(">I", data, mp4a[3] + 24, 48000 << 16)
    struct.pack_into(">I", data, mdhd[3] + 12, 48000)
    struct.pack_into(">I", data, mvhd[3] + 12, 48000)
    struct.pack_into(">I", data, elst[3] + 8, presentation_frames)
    destination.write_bytes(data)


def _make_fixture(
    ffmpeg: Path,
    directory: Path,
    *,
    name: str,
    sample_rate: int,
    channels: int,
    duration: str,
    rich: bool,
    cover_codec: str | None = None,
    chapter_starts_ms: tuple[int, int] | None = None,
) -> Path:
    output = directory / name
    has_chapters = rich or chapter_starts_ms is not None
    has_cover = rich or cover_codec is not None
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
    if has_chapters:
        starts = chapter_starts_ms or (0, 4000)
        chapter_text = "".join(
            f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={start}\n"
            f"END={starts[index + 1] if index + 1 < len(starts) else start + 4000}\n"
            f"title={'Opening' if index == 0 else 'Closing'}\n"
            for index, start in enumerate(starts)
        )
        chapters = directory / "chapters.txt"
        chapters.write_text(
            ";FFMETADATA1\n" + chapter_text,
            encoding="utf-8",
            newline="\n",
        )
    if has_cover:
        argv.extend(["-f", "lavfi", "-i", "color=c=blue:s=64x64:d=1"])
    if has_chapters:
        argv.extend(["-f", "ffmetadata", "-i", str(chapters)])
    argv.extend(
        [
            "-map",
            "0:a",
        ]
    )
    if has_cover:
        argv.extend(["-map", "1:v"])
    if has_chapters:
        metadata_input = "2" if has_cover else "1"
        argv.extend(
            ["-map_metadata", metadata_input, "-map_chapters", metadata_input]
        )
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
    if has_cover:
        argv.extend(
            [
                "-c:v",
                "png" if rich else cover_codec or "png",
                "-disposition:v",
                "attached_pic",
            ]
        )
    if rich:
        argv.extend(
            [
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


def _describe_expected_refusal(
    label: str,
    source: Path,
    tool: ToolIdentity,
    *,
    kind: str,
    detail: str,
) -> None:
    before = _sha256(source)
    scan = _scan(tool, source)
    after = _sha256(source)
    if before != after:
        raise AssertionError(f"Source changed during refusal check: {source.name}")
    failure = scan.result.failures.get(SourceAssetId(source.name))
    if failure is None or failure.kind.value != kind or failure.detail != detail:
        raise AssertionError(
            f"{label} expected {kind}: {detail}; got "
            f"{failure.kind.value + ': ' + failure.detail if failure else 'no refusal'}"
        )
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
        rich_scan = _describe_scan("stereo_chapters_cover", rich, tool)
        expected_texts = {
            "field:©nam": "Title e\u0301  \U0001d11e",
            "field:desc": "Description e\u0301  \U0001d11e",
            "field:©cmt": "Comment e\u0301  \U0001d11e",
            "chapter:0": "Opening",
            "chapter:1": "Closing",
        }
        if rich_scan is None:
            raise AssertionError("Expected rich stereo scan")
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

        stereo_44100 = _make_fixture(
            ffmpeg,
            directory,
            name="stereo_44100.m4b",
            sample_rate=44100,
            channels=2,
            duration="1",
            rich=False,
        )
        stereo_44100_scan = _describe_scan(
            "stereo_44100_no_metadata", stereo_44100, tool
        )
        if stereo_44100_scan is None or stereo_44100_scan.profile is None or (
            stereo_44100_scan.profile.rate,
            stereo_44100_scan.profile.channels,
        ) != (44100, 2):
            raise AssertionError("stereo_44100 did not qualify with expected profile")

        mono_48000 = _make_fixture(
            ffmpeg,
            directory,
            name="mono_48000.m4b",
            sample_rate=48000,
            channels=1,
            duration="1",
            rich=False,
        )
        mono_48000_scan = _describe_scan("mono_48000_no_metadata", mono_48000, tool)
        if mono_48000_scan is None or mono_48000_scan.profile is None or (
            mono_48000_scan.profile.rate,
            mono_48000_scan.profile.channels,
        ) != (48000, 1):
            raise AssertionError("mono_48000 did not qualify with expected profile")

        jpeg_cover = _make_fixture(
            ffmpeg,
            directory,
            name="jpeg_cover.m4b",
            sample_rate=48000,
            channels=2,
            duration="1",
            rich=False,
            cover_codec="mjpeg",
        )
        jpeg_scan = _describe_scan("stereo_jpeg_cover", jpeg_cover, tool)
        if (
            jpeg_scan is None
            or jpeg_scan.profile is None
            or jpeg_scan.metadata.chapters
            or len(jpeg_scan.metadata.artwork) != 1
            or jpeg_scan.metadata.artwork[0].type_flag != 13
        ):
            raise AssertionError("JPEG cover fixture did not qualify as expected")

        contradictory = directory / "contradictory_rate.m4b"
        _patch_rate_declaration(mono, contradictory)
        _describe_expected_refusal(
            "contradictory_rate_declaration",
            contradictory,
            tool,
            kind="malformed",
            detail="AAC sample-entry rate disagrees with AudioSpecificConfig",
        )

        past_end = _make_fixture(
            ffmpeg,
            directory,
            name="chapters_past_end.m4b",
            sample_rate=44100,
            channels=1,
            duration="0.5",
            rich=False,
            chapter_starts_ms=(0, 1000),
        )
        _describe_expected_refusal(
            "chapter_start_past_presentation",
            past_end,
            tool,
            kind="unsupported",
            detail="chapter start exceeds audio presentation duration",
        )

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
