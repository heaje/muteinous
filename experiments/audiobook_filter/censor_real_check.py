"""Run the generated-only real-FFmpeg check for the audiobook censor pipeline."""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.audiobook_filter import censor

FREEFORM_TAGS = {
    "AUDIBLE_ACR": "ACR ℗ e\u0301",
    "AUDIBLE_ASIN": "B012345678",
    "AUDIBLE_DRM_TYPE": "0",
    "AUDIBLE_LOCALE": "en",
    "PUBLISHER": "Example Press",
    "LANGUAGE": "en-US",
}


def _run(command: list[str]) -> bytes:
    result = subprocess.run(
        command, check=True, stdin=subprocess.DEVNULL, capture_output=True
    )
    return result.stdout


def _probe(ffprobe: Path, path: Path) -> dict[str, Any]:
    return json.loads(
        _run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-show_chapters",
                "-of",
                "json",
                str(path),
            ]
        )
    )


def _decode(ffmpeg: Path, path: Path) -> array.array[float]:
    values = array.array("f")
    values.frombytes(
        _run(
            [
                str(ffmpeg),
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-f",
                "f32le",
                "-acodec",
                "pcm_f32le",
                "pipe:1",
            ]
        )
    )
    return values


def _cover_hash(ffmpeg: Path, path: Path, destination: Path) -> str:
    _run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-c",
            "copy",
            str(destination),
        ]
    )
    return hashlib.sha256(destination.read_bytes()).hexdigest()


def _check(label: str, condition: bool, failures: list[str]) -> None:
    result = "PASS" if condition else "FAIL"
    print(f"{result}: {label}")
    if not condition:
        failures.append(label)


def _box(kind: bytes, payload: bytes) -> bytes:
    return censor._native_atom(kind, payload, context="synthetic source fixture")


def _inject_freeform_tags(path: Path, tags: dict[str, str]) -> None:
    offset, moov = censor._native_read_moov(path, output=False)
    moov_children = censor._native_boxes(moov[8:], context="fixture moov")
    udta_index = next(
        index for index, (kind, _raw) in enumerate(moov_children) if kind == b"udta"
    )
    udta = moov_children[udta_index][1]
    udta_children = censor._native_boxes(udta[8:], context="fixture udta")
    meta_index = next(
        index for index, (kind, _raw) in enumerate(udta_children) if kind == b"meta"
    )
    meta = udta_children[meta_index][1]
    meta_payload = meta[8:]
    meta_children = censor._native_boxes(meta_payload[4:], context="fixture meta")
    ilst_index = next(
        index for index, (kind, _raw) in enumerate(meta_children) if kind == b"ilst"
    )
    ilst = meta_children[ilst_index][1]
    ilst_items = censor._native_boxes(ilst[8:], context="fixture ilst")
    for name, value in tags.items():
        freeform = _box(
            b"----",
            _box(b"mean", b"\x00\x00\x00\x00com.apple.iTunes")
            + _box(b"name", b"\x00\x00\x00\x00" + name.encode("utf-8"))
            + _box(
                b"data",
                b"\x00\x00\x00\x01\x00\x00\x00\x00" + value.encode("utf-8"),
            ),
        )
        ilst_items.append((b"----", freeform))
    meta_children[ilst_index] = (
        b"ilst",
        _box(b"ilst", b"".join(raw for _kind, raw in ilst_items)),
    )
    udta_children[meta_index] = (
        b"meta",
        _box(
            b"meta",
            meta_payload[:4] + b"".join(raw for _kind, raw in meta_children),
        ),
    )
    moov_children[udta_index] = (
        b"udta",
        _box(b"udta", b"".join(raw for _kind, raw in udta_children)),
    )
    new_moov = _box(b"moov", b"".join(raw for _kind, raw in moov_children))
    with path.open("r+b") as stream:
        stream.seek(offset)
        stream.write(new_moov)
        stream.truncate(offset + len(new_moov))


def _fixture(ffmpeg: Path, directory: Path) -> tuple[Path, Path, Path]:
    cover = directory / "cover.jpg"
    chapters = directory / "chapters.ffmeta"
    source = directory / "synthetic.m4b"
    chapters.write_text(
        ";FFMETADATA1\n"
        "title=hell Book\n"
        "artist=Unchanged ℗ © — ’ “ ” e\u0301\n"
        "comment=hell ℗ © — ’ “ ” e\u0301\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=5000\ntitle=hell Opening\n"
        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=5000\nEND=10000\ntitle=Ending\n",
        encoding="utf-8",
        newline="\n",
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
            "sine=frequency=440:sample_rate=44100:duration=10",
            "-f",
            "ffmetadata",
            "-i",
            str(chapters),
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
            "-f",
            "mp4",
            "-brand",
            "isom",
            "-video_track_timescale",
            "1000",
            str(source),
        ]
    )
    _inject_freeform_tags(source, FREEFORM_TAGS)
    return source, cover, chapters


def _long_chapter_check(ffmpeg: Path, ffprobe: Path, directory: Path) -> bool:
    metadata = directory / "long.ffmeta"
    source = directory / "long-source.m4b"
    muxed = directory / "long-mux.m4b"
    broken = directory / "long-broken.m4b"
    cover = directory / "cover.jpg"
    chapter_data = [
        (0, 30, "Opening"),
        (30, 2030, "Long chapter one"),
        (2030, 4530, "Long chapter two"),
        (4530, 8530, "Long chapter three"),
        (8530, 9000, "Ending"),
    ]
    metadata.write_text(
        ";FFMETADATA1\n"
        + "".join(
            f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={start * 1000}\n"
            f"END={end * 1000}\ntitle={title}\n"
            for start, end, title in chapter_data
        ),
        encoding="utf-8",
        newline="\n",
    )
    chapters = [
        {
            "start_time": str(start),
            "tags": {"title": title},
        }
        for start, _end, title in chapter_data
    ]
    _run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=22050:duration=9000",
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
            "-ar",
            "22050",
            "-ac",
            "1",
            "-b:a",
            "32k",
            "-c:v",
            "copy",
            "-disposition:v:0",
            "attached_pic",
            "-f",
            "ipod",
            "-movie_timescale",
            "1000",
            str(source),
        ]
    )
    reproduction = subprocess.run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "warning",
            "-i",
            str(source),
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-map",
            "1:v?",
            "-map_chapters",
            "1",
            "-map_metadata",
            "1",
            "-c",
            "copy",
            "-f",
            "ipod",
            str(broken),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    repro_output = reproduction.stderr.decode("utf-8", errors="replace")
    reproduced = (
        "invalid" in repro_output.casefold()
        or "out of range" in repro_output.casefold()
    )
    print(
        "PASS: synthetic long-chapter FFmpeg mux defect reproduced"
        if reproduced
        else "FAIL: synthetic long-chapter FFmpeg mux defect reproduced"
    )
    _run(
        [
            str(ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-map",
            "0:v?",
            "-map_chapters",
            "-1",
            "-map_metadata",
            "0",
            "-c",
            "copy",
            "-f",
            "ipod",
            str(muxed),
        ]
    )
    censor._append_nero_chapters(muxed, chapters)
    result = _probe(ffprobe, muxed)
    actual = result.get("chapters", [])
    audio = next(
        stream for stream in result["streams"] if stream["codec_type"] == "audio"
    )
    return reproduced and (
        len(actual) == 5
        and [chapter.get("tags", {}).get("title") for chapter in actual]
        == [item[2] for item in chapter_data]
        and all(
            abs(float(chapter["start_time"]) - start) <= 0.001
            for chapter, (start, _end, _title) in zip(actual, chapter_data)
        )
        and abs(float(audio["duration"]) - 9000) <= 0.025
    )


def _run_check(ffmpeg: Path) -> int:
    if not ffmpeg.is_absolute() or not ffmpeg.is_file():
        raise ValueError("argv[1] must be an absolute path to an existing FFmpeg")
    ffprobe = ffmpeg.with_name(
        "ffprobe.exe" if ffmpeg.suffix.casefold() == ".exe" else "ffprobe"
    )
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="muteinous-censor-real-") as temp:
        root = Path(temp)
        input_dir = root / "source"
        input_dir.mkdir()
        ffprobe = ffmpeg.with_name(
            "ffprobe.exe" if ffmpeg.suffix.casefold() == ".exe" else "ffprobe"
        )
        source, _cover, _chapters = _fixture(ffmpeg, input_dir)
        _check(
            "long chapter mux preserves chapter timing/title and audio duration",
            _long_chapter_check(ffmpeg, ffprobe, input_dir),
            failures,
        )
        source_info = _probe(ffprobe, source)
        source_audio = next(
            stream
            for stream in source_info["streams"]
            if stream["codec_type"] == "audio"
        )
        source_chapters = source_info.get("chapters", [])
        cover_streams = [
            stream
            for stream in source_info["streams"]
            if stream.get("disposition", {}).get("attached_pic")
        ]
        if len(source_chapters) != 2 or len(cover_streams) != 1:
            raise RuntimeError(
                "synthetic source lacks expected chapters or attached cover"
            )

        words_path = root / "words.json"
        words_path.write_text(
            json.dumps(
                {
                    "source_sha256": censor._hash_file(source),
                    "duration_seconds": float(source_audio["duration"]),
                    "sample_rate": int(source_audio["sample_rate"]),
                    "channels": int(source_audio["channels"]),
                    "words": [
                        {"index": 0, "text": "hello", "start_s": 4.0, "end_s": 4.5},
                        {"index": 1, "text": "hell", "start_s": 5.0, "end_s": 5.4},
                        {"index": 2, "text": "world", "start_s": 6.0, "end_s": 6.4},
                    ],
                }
            ),
            encoding="utf-8",
        )
        extra_words_path = root / "extra-words.json"
        extra_words_path.write_text(
            json.dumps(
                {
                    "source_sha256": censor._hash_file(source),
                    "duration_seconds": float(source_audio["duration"]),
                    "sample_rate": int(source_audio["sample_rate"]),
                    "channels": int(source_audio["channels"]),
                    "words": [
                        {
                            "index": 0,
                            "text": "hell",
                            "start_s": 4.8,
                            "end_s": 5.1,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        (root / "metrics.json").write_text(
            json.dumps(
                {
                    "source_before": {"sha256": censor._hash_file(source)},
                    "windows_unresolved": [],
                }
            ),
            encoding="utf-8",
        )
        wordlist = root / "wordlist.toml"
        wordlist.write_text(
            """
[[word]]
text = "hell"
match = "word"
category = "profanity"
level = "moderate"
ambiguous = true
[presets.moderate]
include = ["profanity:moderate"]
[presets.strict]
include = ["profanity:*"]
""",
            encoding="utf-8",
        )
        reports, output = root / "reports", root / "published"
        reports.mkdir()
        output.mkdir()
        args = argparse.Namespace(
            ffmpeg=ffmpeg,
            book=source,
            words_json=words_path,
            extra_words_json=[extra_words_path],
            wordlist=wordlist,
            preset="moderate",
            out_dir=reports,
            output_dir=output,
            before_ms=80,
            after_ms=80,
            fade_ms=8,
            dry_run=False,
        )
        if censor._run(args) != 0:
            raise RuntimeError("censor pipeline returned a nonzero status")
        censor_edits = json.loads((reports / "edits.json").read_text(encoding="utf-8"))
        _check(
            "extra transcript extends the native censor region",
            censor_edits["params"]["extra_ranges_extended"] == 1
            and censor_edits["regions"][0]["start_s"] == 4.8
            and "extra:1" in censor_edits["regions"][0]["origins"],
            failures,
        )
        final = output / "synthetic (Censored).m4b"
        result_info = _probe(ffprobe, final)
        source_pcm, output_pcm = _decode(ffmpeg, source), _decode(ffmpeg, final)
        channels = int(source_audio["channels"])
        _check(
            "edited range near-silent",
            len(output_pcm) == len(source_pcm)
            and max(
                abs(output_pcm[index])
                for index in range(
                    int(5.1 * 44100 * channels), int(5.3 * 44100 * channels)
                )
            )
            < 0.02,
            failures,
        )
        outside = [
            (source_pcm[index], output_pcm[index])
            for index in range(min(len(source_pcm), len(output_pcm)))
            if index // channels < int(4.72 * 44100)
            or index // channels >= int(5.48 * 44100)
        ]
        outside_rms = math.sqrt(
            sum((original - edited) ** 2 for original, edited in outside)
            / max(1, len(outside))
        )
        _check("outside-padded-range AAC error bound", outside_rms < 0.04, failures)

        result_chapters = result_info.get("chapters", [])
        source_titles = [item.get("tags", {}).get("title") for item in source_chapters]
        result_titles = [item.get("tags", {}).get("title") for item in result_chapters]
        chapter_ok = (
            len(result_chapters) == len(source_chapters)
            and result_titles == ["**** Opening", "Ending"]
            and all(
                abs(float(original["start_time"]) - float(edited["start_time"]))
                <= 0.001
                for original, edited in zip(source_chapters, result_chapters)
            )
            and source_titles == ["hell Opening", "Ending"]
        )
        _check("chapter count/times/titles preserved", chapter_ok, failures)

        source_cover_hash = _cover_hash(ffmpeg, source, root / "source-cover.jpg")
        final_cover_hash = _cover_hash(ffmpeg, final, root / "final-cover.jpg")
        _check(
            "cover bytes hash preserved",
            source_cover_hash == final_cover_hash,
            failures,
        )

        tags = result_info.get("format", {}).get("tags", {})
        source_tags = source_info.get("format", {}).get("tags", {})
        actual_freeform = {
            name.casefold(): value
            for name, value in tags.items()
            if name.casefold() in {key.casefold() for key in FREEFORM_TAGS}
        }
        expected_freeform = {
            name.casefold(): value
            for name, value in source_tags.items()
            if name.casefold() in {key.casefold() for key in FREEFORM_TAGS}
        }
        _check(
            "all native free-form values preserved exactly",
            expected_freeform == actual_freeform
            and expected_freeform
            == {key.casefold(): value for key, value in FREEFORM_TAGS.items()},
            failures,
        )
        _check(
            "preserved vs masked tags",
            tags.get("artist") == "Unchanged ℗ © — ’ “ ” e\u0301"
            and tags.get("title") == "**** Book"
            and tags.get("comment") == "**** ℗ © — ’ “ ” e\u0301",
            failures,
        )
        _check(
            "output appears only under the final name",
            final.is_file()
            and [path.name for path in output.iterdir()] == [final.name],
            failures,
        )
        try:
            censor._run(args)
        except FileExistsError:
            refused = True
        else:
            refused = False
        _check("no-overwrite refusal on second publish", refused, failures)
    print(
        "FAIL: real FFmpeg censor check"
        if failures
        else "PASS: real FFmpeg censor check"
    )
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ffmpeg", type=Path, help="absolute path to FFmpeg")
    args = parser.parse_args()
    try:
        return _run_check(
            args.ffmpeg.resolve() if args.ffmpeg.is_absolute() else args.ffmpeg
        )
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ) as error:
        print(f"FAIL: real FFmpeg censor check: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
