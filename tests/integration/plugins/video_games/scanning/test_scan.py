"""Actual shared-queue installation scans over known synthetic original assets."""

import json
import os
import struct
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import BinaryIO, cast

import av
import numpy as np
import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.infrastructure.jobs.queue import (
    JobPlan,
    JobQueue,
    JobState,
    WorkCount,
)
from muteinous.infrastructure.sources import paths as source_paths
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.paths import ordinary_path as shared_ordinary_path
from muteinous.infrastructure.sources.paths import source_path as shared_source_path
from muteinous.infrastructure.sources.scheduled import (
    OriginalCheck,
    validate_source_plan,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.discovery import probe_installation, select_folder
from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT, ASTReader
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    SoundListing,
)
from muteinous.plugins.video_games.formats.audio.containers import ContainerEvidence
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled
from muteinous.plugins.video_games.scanning import inventory
from muteinous.plugins.video_games.scanning import job as scan_job_module
from muteinous.plugins.video_games.scanning.job import (
    SCAN_BACKEND,
    submit_scan,
    validate_scan_plan,
)
from tests.support.job_queue import ControlledWorker, eventually, plan
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank
from tests.support.wwise_packages import build_package

pytestmark = pytest.mark.portable


def write_ast(path: Path, left: int = -123, *, codec: int = 1) -> bytes:
    body = (
        b"BLCK"
        + struct.pack(">I", 4)
        + bytes(24)
        + struct.pack(">hhhh", left, 32767, -32768, 42)
    )
    native = (
        struct.pack(">4sI4H5I", b"STRM", len(body), codec, 16, 2, 0, 8000, 2, 0, 2, 4)
        + bytes(4)
        + b"\x7f"
        + bytes(23)
        + body
    )
    path.write_bytes(native)
    return native


def write_wav(path: Path, *, tag: int = 1, data: bytes = b"\x01\x02") -> bytes:
    fmt = struct.pack("<HHIIHH", tag, 1, 8000, 8000, 1, 8)
    payload = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    payload += b"data" + struct.pack("<I", len(data)) + data
    if len(data) & 1:
        payload += b"\0"
    native = b"RIFF" + struct.pack("<I", len(payload)) + payload
    path.write_bytes(native)
    return native


def write_wavc(path: Path) -> bytes:
    class BitWriter:
        def __init__(self) -> None:
            self.bits: list[int] = []

        def put(self, value: int, width: int) -> None:
            self.bits.extend((value >> index) & 1 for index in range(width))

        def bytes(self) -> bytes:
            output = bytearray((len(self.bits) + 7) // 8)
            for index, bit in enumerate(self.bits):
                output[index // 8] |= bit << (index % 8)
            return bytes(output)

    level, rows, channels = 7, 16, 1
    values = rows * (1 << level)
    bits = BitWriter()
    bits.put(0, 4)
    bits.put(1, 16)
    for _ in range(1 << level):
        bits.put(0, 5)
    acm = (
        b"\x97\x28\x03\x01"
        + struct.pack("<IHHH", values, channels, 8000, (rows << 4) | level)
        + bits.bytes()
    )
    native = (
        struct.pack(
            "<4s4sIIIHHHH",
            b"WAVC",
            b"V1.0",
            values * 2,
            len(acm),
            28,
            channels,
            16,
            8000,
            0,
        )
        + acm
    )
    path.write_bytes(native)
    return native


def write_opus(path: Path) -> bytes:
    output = av.open(str(path), mode="w", format="ogg")
    stream = output.add_stream("libopus", rate=48000)
    stream.codec_context.layout = "mono"
    frame = av.AudioFrame.from_ndarray(
        np.full((1, 4800), 1200, dtype=np.int16), format="s16", layout="mono"
    )
    frame.sample_rate = 48000
    for packet in stream.encode(frame):
        output.mux(packet)
    for packet in stream.encode(None):
        output.mux(packet)
    output.close()
    return path.read_bytes()


class FakeReader:
    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._stream = stream
        self._size = size
        self._observe = observe
        self._cancelled = cancelled
        if size % 4:
            raise MalformedFormat("Fake source is not stereo s16")
        self._info = PCMFormat(8000, 2, "s16", size // 4, 3)

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return None

    @property
    def native_encoding(self) -> str:
        return "fake-pcm-s16"

    def blocks(self) -> Iterator[bytes]:
        read = 0
        while read < self._size:
            if self._cancelled is not None and self._cancelled():
                raise ReadCancelled("Fake reading cancelled")
            data = self._stream.read(min(4096, self._size - read))
            if not data:
                raise OSError("Fake source truncated")
            read += len(data)
            if self._observe is not None:
                self._observe(data)
            yield data
        if read != self._size:
            raise OSError("Fake source size changed")


def open_fake(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> AudioReader:
    return FakeReader(stream, size, observe=observe, cancelled=cancelled)


def matches_fake_head(head: bytes) -> bool:
    return head.startswith(b"FAKEHEAD")


FAKE_FORMAT = AudioFormat(
    id="fake",
    suffixes=frozenset({".fake"}),
    head_size=8,
    matches_head=matches_fake_head,
    open=open_fake,
)


def originals(provider: str, source_id: str, root: Path) -> str | None:
    if (
        provider == "video-games"
        and source_id in {"known-originals", "other-originals"}
        and root.is_dir()
    ):
        return None
    return "Unverified original context"


@contextmanager
def make_queue(check: OriginalCheck = originals) -> Iterator[JobQueue]:
    queue = JobQueue(
        lambda submitted: (
            validate_scan_plan(submitted, check)
            if submitted.backend == SCAN_BACKEND
            else validate_source_plan(submitted, check)
            if submitted.backend == "blake3"
            else None
        ),
    )
    try:
        yield queue
    finally:
        queue.close()


def submit(
    queue: JobQueue,
    root: Path,
    *,
    namespace: ProvisionalNamespace | None = None,
    check: OriginalCheck = originals,
) -> str:
    return submit_scan(
        queue,
        namespace=namespace or ProvisionalNamespace("video-games", "known-originals"),
        root=root,
        check_original=check,
    )


def result(queue: JobQueue, job: str) -> ScanResult:
    assert queue.drain(5)
    snapshot = queue.snapshot(job)
    assert snapshot.state == JobState.COMPLETED, snapshot.detail
    assert isinstance(snapshot.result, ScanResult)
    return snapshot.result


def test_wwise_bank_and_package_scan_complete_sounds(tmp_path: Path) -> None:
    left = build_wem(b"\x01\x00\x02\x00")
    right = build_wem(b"\x03\x00\x04\x00")
    (tmp_path / "voice.bnk").write_bytes(build_bank([(17, left), (18, right)]))
    package = build_package(
        streams=[(29, 0, left)],
        banks=[(31, 0, build_bank([(32, right)]))],
    )
    (tmp_path / "voice.pck").write_bytes(package)
    formats = audio_formats(stand_in_provider())
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=tmp_path,
            check_original=originals,
            formats=formats,
        )
        scan = result(queue, job)
    assert {segment.id for segment in scan.segments} == {
        "bnk:voice.bnk::17",
        "bnk:voice.bnk::18",
        "pck:voice.pck::stream:English:29",
        "pck:voice.pck::bank:English:31:32",
    }, scan.failures
    assert not scan.failures


@pytest.mark.parametrize("edit_target", ("index", "sound"))
def test_container_edit_after_hash_is_asset_unstable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    edit_target: str,
) -> None:
    path = tmp_path / "voice.bnk"
    path.write_bytes(build_bank([(17, build_wem(b"\x01\x00\x02\x00"))]))

    def edit_file(offset: int) -> None:
        before = path.stat()
        data = bytearray(path.read_bytes())
        data[offset] ^= 1
        path.write_bytes(data)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

    formats = audio_formats(stand_in_provider())
    if edit_target == "index":
        fingerprint = cast(
            Callable[..., ContainerEvidence],
            getattr(scan_job_module, "fingerprint_container"),
        )

        def fingerprint_then_edit(
            stream: BinaryIO,
            size: int,
            *,
            cancelled: Callable[[], bool],
            progress: Callable[[int], None] | None = None,
        ) -> ContainerEvidence:
            evidence = fingerprint(stream, size, cancelled=cancelled, progress=progress)
            edit_file(0)
            return evidence

        monkeypatch.setattr(
            scan_job_module, "fingerprint_container", fingerprint_then_edit
        )
    else:
        container = next(
            audio_format for audio_format in formats if audio_format.sounds
        )
        assert container.sounds is not None
        list_sounds = container.sounds

        def list_then_edit(
            stream: BinaryIO,
            size: int,
            *,
            cancelled: Callable[[], bool] | None = None,
        ) -> SoundListing:
            listing = list_sounds(stream, size, cancelled=cancelled)
            edit_file(listing.sounds[0].offset)
            return listing

        formats = tuple(
            replace(audio_format, sounds=list_then_edit)
            if audio_format is container
            else audio_format
            for audio_format in formats
        )

    with make_queue() as queue:
        scan = result(
            queue,
            submit_scan(
                queue,
                namespace=ProvisionalNamespace("video-games", "known-originals"),
                root=tmp_path,
                check_original=originals,
                formats=formats,
            ),
        )

    asset = SourceAssetId("voice.bnk")
    assert not scan.segments
    assert not scan.fingerprints
    assert set(scan.failures) == {asset}
    assert scan.failures[asset].kind == ScanFailureKind.UNSTABLE


def test_bad_package_sound_keeps_other_sound_and_fails_by_sound_key(
    tmp_path: Path,
) -> None:
    (tmp_path / "mixed.pck").write_bytes(
        build_package(
            streams=[
                (41, 0, build_wem(b"\x01\x00\x02\x00")),
                (42, 0, b"not a WEM"),
            ]
        )
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=tmp_path,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        scan = result(queue, job)
    assert {segment.id for segment in scan.segments} == {
        "pck:mixed.pck::stream:English:41"
    }
    assert "mixed.pck::stream:English:42" in scan.failures
    assert "mixed.pck" not in scan.failures


def test_package_sound_past_eof_fails_only_that_sound(tmp_path: Path) -> None:
    intact = build_wem(b"\x01\x00\x02\x00")
    past_eof = build_wem(b"\x03\x00\x04\x00")
    package = bytearray(build_package(streams=[(41, 0, intact), (42, 0, past_eof)]))
    language_row_size = 4 + 8 + len("English".encode("utf-16-le")) + 2
    streams_table = 28 + language_row_size + 4
    second_size_field = streams_table + 4 + 20 + 8
    struct.pack_into("<I", package, second_size_field, len(package) + len(past_eof))
    (tmp_path / "mixed.pck").write_bytes(package)

    with make_queue() as queue:
        scan = result(
            queue,
            submit_scan(
                queue,
                namespace=ProvisionalNamespace("video-games", "known-originals"),
                root=tmp_path,
                check_original=originals,
                formats=audio_formats(stand_in_provider()),
            ),
        )

    assert {segment.id for segment in scan.segments} == {
        "pck:mixed.pck::stream:English:41"
    }
    failure_key = SourceAssetId("mixed.pck::stream:English:42")
    assert set(scan.failures) == {failure_key}
    assert scan.failures[failure_key].kind == ScanFailureKind.MALFORMED


def test_incomplete_bank_prefetch_is_not_listed_or_failed(tmp_path: Path) -> None:
    complete = build_wem(b"\x01\x00\x02\x00")
    incomplete_prefetch = build_wem(b"\x03\x00\x04\x00")[:-1]
    (tmp_path / "prefetch.bnk").write_bytes(
        build_bank([(51, complete), (52, incomplete_prefetch)])
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=tmp_path,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        scan = result(queue, job)
    assert {segment.id for segment in scan.segments} == {"bnk:prefetch.bnk::51"}
    assert not scan.failures


def test_bad_embedded_bank_is_per_bank_problem_and_keeps_package_sounds(
    tmp_path: Path,
) -> None:
    wem = build_wem(b"\x01\x00\x02\x00")
    (tmp_path / "mixed.pck").write_bytes(
        build_package(
            streams=[(71, 0, wem)],
            banks=[(72, 0, b"bad bank bytes")],
        )
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=tmp_path,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        scan = result(queue, job)
    assert {segment.id for segment in scan.segments} == {
        "pck:mixed.pck::stream:English:71"
    }
    assert "mixed.pck::bank:English:72" in scan.failures
    assert "mixed.pck" not in scan.failures


def test_non_riff_bank_media_is_unsupported_per_sound(tmp_path: Path) -> None:
    (tmp_path / "unsupported.bnk").write_bytes(
        build_bank([(81, b"bank media that is not RIFF")])
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=tmp_path,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        scan = result(queue, job)
    assert not scan.segments
    failure = scan.failures[SourceAssetId("unsupported.bnk::81")]
    assert failure.kind == ScanFailureKind.UNSUPPORTED


def test_scan_is_explicit_compact_read_only_and_isolates_errors(
    tmp_path: Path,
) -> None:
    original = write_ast(tmp_path / "valid.ast")
    write_ast(tmp_path / "unsupported.ast", codec=0)
    (tmp_path / "bad.ast").write_bytes(b"STRM")
    (tmp_path / "outside").mkdir()
    outside = write_ast(tmp_path / "outside" / "external.ast")
    root = tmp_path / "selected"
    root.mkdir()
    for name in ("valid.ast", "unsupported.ast", "bad.ast"):
        (tmp_path / name).replace(root / name)

    with make_queue() as queue:
        job = submit(queue, root)
        scanned = result(queue, job)
        assert not scanned.complete
        assert len(scanned.segments) == 1
        segment = scanned.segments[0]
        asset = SourceAssetId("valid.ast")
        assert scanned.dependencies[segment.id] == frozenset({asset})
        assert scanned.fingerprints == {asset: fingerprint_file(root / "valid.ast")}
        audio = scanned.audio[segment.id]
        assert audio.pcm.frames == 2
        assert audio.pcm.channels == 2
        assert audio.pcm.rate == 8000
        assert audio.pcm.representation == "s16"
        assert audio.duration == 2 / 8000
        assert audio.loop is None
        assert audio.native_encoding == "ast-pcm-s16be-planar"
        assert {
            str(key): failure.kind for key, failure in scanned.failures.items()
        } == {
            "unsupported.ast": ScanFailureKind.UNSUPPORTED,
            "bad.ast": ScanFailureKind.MALFORMED,
        }
        assert queue.snapshot(job).progress.overall_count is not None
        assert queue.snapshot(job).progress.overall_count == WorkCount(
            3, 3, reliable=True
        )
        assert not scanned.enumeration_failures
    assert (root / "valid.ast").read_bytes() == original
    assert (tmp_path / "outside" / "external.ast").read_bytes() == outside
    assert sorted(path.name for path in root.iterdir()) == [
        "bad.ast",
        "unsupported.ast",
        "valid.ast",
    ]


def test_default_scan_includes_wav_candidates_and_is_read_only(tmp_path: Path) -> None:
    root = tmp_path / "selected"
    root.mkdir()
    ast = write_ast(root / "voice.ast")
    wav = write_wav(root / "voice.wav")
    signature_wav = write_wav(root / "stream.bin")
    adpcm = write_wav(root / "unsupported.wav", tag=0x11)
    broken = wav[:-1]
    (root / "broken.wav").write_bytes(broken)

    with make_queue() as queue:
        scanned = result(queue, submit(queue, root))

    assert not scanned.complete
    assert {segment.id for segment in scanned.segments} == {
        "ast:voice.ast",
        "wav:voice.wav",
        "wav:stream.bin",
        "wav:broken.wav",
    }
    assert scanned.audio["wav:voice.wav"].pcm == PCMFormat(8000, 1, "u8", 2)
    assert scanned.audio["wav:voice.wav"].native_encoding == "wav-pcm-u8"
    assert scanned.fingerprints == {
        SourceAssetId("voice.ast"): fingerprint_file(root / "voice.ast"),
        SourceAssetId("voice.wav"): fingerprint_file(root / "voice.wav"),
        SourceAssetId("stream.bin"): fingerprint_file(root / "stream.bin"),
        SourceAssetId("broken.wav"): fingerprint_file(root / "broken.wav"),
    }
    assert {
        str(asset): failure.kind for asset, failure in scanned.failures.items()
    } == {
        "unsupported.wav": ScanFailureKind.UNSUPPORTED,
    }
    assert (root / "voice.ast").read_bytes() == ast
    assert (root / "voice.wav").read_bytes() == wav
    assert (root / "stream.bin").read_bytes() == signature_wav
    assert (root / "unsupported.wav").read_bytes() == adpcm
    assert (root / "broken.wav").read_bytes() == broken


def test_scan_accepts_unpadded_odd_data_quirk(tmp_path: Path) -> None:
    root = tmp_path / "selected"
    root.mkdir()
    raw = write_wav(root / "quirk.wav", data=b"\x10\x20\x30")
    raw = raw[:-1]
    raw = raw[:4] + struct.pack("<I", len(raw) - 7) + raw[8:]
    (root / "quirk.wav").write_bytes(raw)
    with make_queue() as queue:
        scanned = result(queue, submit(queue, root))
    assert [segment.id for segment in scanned.segments] == ["wav:quirk.wav"]
    assert scanned.audio["wav:quirk.wav"].pcm == PCMFormat(8000, 1, "u8", 3)


def test_content_detection_scans_wavc_and_ogg_named_wav(
    tmp_path: Path,
) -> None:
    root = tmp_path / "selected"
    root.mkdir()
    wavc = write_wavc(root / "compressed.wav")
    ogg_wav = write_opus(root / "wrong-extension.wav")
    with make_queue() as queue:
        scanned = result(queue, submit(queue, root))

    assert {segment.id for segment in scanned.segments} == {
        "wavc:compressed.wav",
        "ogg:wrong-extension.wav",
    }
    assert scanned.audio["wavc:compressed.wav"].native_encoding == "wavc-acm"
    assert scanned.audio["ogg:wrong-extension.wav"].native_encoding == "opus"
    assert not scanned.failures
    assert (root / "compressed.wav").read_bytes() == wavc
    assert (root / "wrong-extension.wav").read_bytes() == ogg_wav


def test_identity_is_relative_and_separate_from_content_validity(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    write_ast(first / "voice.ast")
    write_ast(second / "voice.ast")
    first_namespace = ProvisionalNamespace("video-games", "known-originals")
    second_namespace = ProvisionalNamespace("video-games", "other-originals")
    with make_queue() as queue:
        original = result(queue, submit(queue, first, namespace=first_namespace))
        copied = result(queue, submit(queue, second, namespace=second_namespace))
        write_ast(second / "voice.ast", left=52)
        changed = result(queue, submit(queue, second, namespace=second_namespace))
    assert original.segments == copied.segments == changed.segments
    assert original.fingerprints == copied.fingerprints
    assert changed.fingerprints != original.fingerprints
    assert original.content_id != copied.content_id == changed.content_id
    assert original.source_id != copied.source_id
    assert SegmentKey(original.content_id, original.segments[0].id) != SegmentKey(
        copied.content_id, copied.segments[0].id
    )


def test_inventory_finds_nested_and_signature_only_candidates(tmp_path: Path) -> None:
    nested = tmp_path / "levels" / "one" / "two" / "three"
    nested.mkdir(parents=True)
    write_ast(nested / "Voice.AST")
    write_ast(tmp_path / "stream.bin")
    (tmp_path / "not_audio.bin").write_bytes(b"other")
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        scanned = result(queue, submit(queue, tmp_path, namespace=namespace))
        repeated = result(queue, submit(queue, tmp_path, namespace=namespace))
    assert scanned.complete and repeated.complete
    assert scanned.content_id == repeated.content_id
    assert scanned.segments == repeated.segments
    expected = {
        SourceAssetId("levels/one/two/three/Voice.AST"),
        SourceAssetId("stream.bin"),
    }
    assert set(scanned.fingerprints) == expected
    assert len(set(scanned.fingerprints.values())) == 1
    assert len(scanned.segments) == 2
    segment_ids = {segment.id for segment in scanned.segments}
    assert len(segment_ids) == 2
    assert set(scanned.dependencies) == segment_ids
    assert set(scanned.dependencies.values()) == {
        frozenset({asset}) for asset in expected
    }
    assert scanned.dependencies == repeated.dependencies


def test_inventory_preserves_native_name_spelling(tmp_path: Path) -> None:
    root = tmp_path / "Game"
    root.mkdir()
    write_ast(root / "Voice.ast")
    expected = {SourceAssetId("Voice.ast")}
    other = root / "VOICE.AST"
    if not other.exists():
        write_ast(other)
        expected.add(SourceAssetId("VOICE.AST"))
    alias = tmp_path / "GAME"
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        first = result(queue, submit(queue, root, namespace=namespace))
        second = result(
            queue,
            submit(queue, alias if alias.exists() else root, namespace=namespace),
        )
    assert first.complete and second.complete
    assert set(first.fingerprints) == set(second.fingerprints) == expected
    assert first.segments == second.segments


def test_inventory_refuses_linked_directory(tmp_path: Path) -> None:
    root = tmp_path / "game"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    write_ast(outside / "external.ast")
    write_ast(root / "valid.ast")
    link = root / "linked"
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            check=True,
            capture_output=True,
        )
    else:
        link.symlink_to(outside, target_is_directory=True)
    with make_queue() as queue:
        scanned = result(queue, submit(queue, root))
    assert not scanned.complete
    assert scanned.enumeration_failures["linked"].kind == ScanFailureKind.INACCESSIBLE
    assert set(scanned.fingerprints) == {SourceAssetId("valid.ast")}
    assert not scanned.failures


def test_enumeration_failure_preserves_unaffected_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inaccessible = tmp_path / "inaccessible"
    inaccessible.mkdir()
    write_ast(inaccessible / "unknown.ast")
    write_ast(tmp_path / "valid.ast")
    ordinary = shared_ordinary_path

    def deny(path: Path, *, directory: bool) -> None:
        if path == inaccessible:
            raise PermissionError("Cannot access directory")
        ordinary(path, directory=directory)

    monkeypatch.setattr(source_paths, "ordinary_path", deny)
    with make_queue() as queue:
        scanned = result(queue, submit(queue, tmp_path))
    assert not scanned.complete
    assert scanned.enumeration_failures["inaccessible"].kind == (
        ScanFailureKind.INACCESSIBLE
    )
    assert set(scanned.fingerprints) == {SourceAssetId("valid.ast")}
    assert not scanned.failures


def test_cancellation_during_enumeration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for index in range(3):
        (tmp_path / f"signature-check-{index}.bin").write_bytes(b"other")
    entered, release = Event(), Event()
    source_path = shared_source_path
    inspected: set[Path] = set()

    def blocked(root: Path, relative: Path, *, directory: bool = False) -> Path:
        inspected.add(relative)
        entered.set()
        assert release.wait(5)
        return source_path(root, relative, directory=directory)

    monkeypatch.setattr(inventory, "source_path", blocked)
    with make_queue() as queue:
        job = submit(queue, tmp_path)
        try:
            assert entered.wait(5)
            assert queue.cancel(job)
            assert queue.snapshot(job).physical_running
        finally:
            release.set()
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.CANCELLED
        assert queue.snapshot(job).result is None
        assert not queue.snapshot(job).physical_running
    # Allow rechecks of the in-flight entry, but no inspection of another entry.
    assert len(inspected) == 1


def test_empty_inventory_is_complete(tmp_path: Path) -> None:
    with make_queue() as queue:
        scanned = result(queue, submit(queue, tmp_path))
    assert scanned.complete
    assert not scanned.segments


def test_detectable_source_change_rejects_only_affected_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changing = tmp_path / "changing.ast"
    write_ast(changing)
    write_ast(tmp_path / "stable.ast")
    initial = changing.stat()
    original = ASTReader.blocks
    calls = 0

    def changed(reader: ASTReader) -> Iterator[bytes]:
        nonlocal calls
        calls += 1
        for block in original(reader):
            if calls == 1:
                os.utime(
                    changing,
                    ns=(initial.st_atime_ns, initial.st_mtime_ns + 2_000_000_000),
                )
            yield block

    monkeypatch.setattr(ASTReader, "blocks", changed)
    with make_queue() as queue:
        scanned = result(queue, submit(queue, tmp_path))
    assert not scanned.complete
    assert (
        scanned.failures[SourceAssetId("changing.ast")].kind == ScanFailureKind.UNSTABLE
    )
    assert set(scanned.fingerprints) == {SourceAssetId("stable.ast")}
    assert len(scanned.segments) == 1


def test_scan_waits_for_active_job(tmp_path: Path) -> None:
    write_ast(tmp_path / "voice.ast")
    blocker = ControlledWorker()
    with make_queue() as queue:
        try:
            queue.submit(plan("other"), blocker)
            assert blocker.entered.wait(5)
            job = submit(queue, tmp_path)
            eventually(lambda: queue.snapshot(job).detail == "Waiting for active job")
            assert queue.snapshot(job).state == JobState.QUEUED
        finally:
            blocker.release.set()
        assert result(queue, job).complete


def test_cancellation_disallows_late_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")
    entered, release = Event(), Event()
    original = ASTReader.blocks

    def blocked(reader: ASTReader) -> Iterator[bytes]:
        entered.set()
        assert release.wait(5)
        yield from original(reader)

    monkeypatch.setattr(ASTReader, "blocks", blocked)
    with make_queue() as queue:
        job = submit(queue, tmp_path)
        try:
            assert entered.wait(5)
            assert queue.cancel(job)
            assert queue.snapshot(job).physical_running
            assert queue.snapshot(job).result is None
        finally:
            release.set()
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.CANCELLED
        assert queue.snapshot(job).result is None
        assert not queue.snapshot(job).physical_running


def test_original_context_refusal(tmp_path: Path) -> None:
    write_ast(tmp_path / "voice.ast")

    def refuse(provider: str, source_id: str, root: Path) -> str | None:
        return "Original provenance unavailable"

    with make_queue(refuse) as queue:
        job = submit(queue, tmp_path, check=refuse)
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.NEEDS_ATTENTION
        assert queue.snapshot(job).result is None


def test_discovery_probe_does_not_decode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Discovery or probing opened the AST decoder")

    monkeypatch.setattr(ASTReader, "__init__", unexpected)
    candidates = select_folder(tmp_path).candidates
    assert len(candidates) == 1
    assert probe_installation(candidates[0]).ast_signature


def test_original_context_rechecked_before_result_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")
    eligible = True
    original = ASTReader.blocks

    def check(provider: str, source_id: str, root: Path) -> str | None:
        if not eligible:
            return "Original context changed"
        return originals(provider, source_id, root)

    def invalidate(reader: ASTReader) -> Iterator[bytes]:
        nonlocal eligible
        yield from original(reader)
        eligible = False

    monkeypatch.setattr(ASTReader, "blocks", invalidate)
    with make_queue(check) as queue:
        job = submit(queue, tmp_path, check=check)
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.FAILED
        assert queue.snapshot(job).result is None


def test_scan_plan_requires_resolved_formats(tmp_path: Path) -> None:
    for invalid_formats in ([], ["ast", "ast"], ["ast", 1]):
        invalid_plan = JobPlan(
            "video-games",
            SCAN_BACKEND,
            json.dumps(
                {
                    "source_id": "known-originals",
                    "content_id": "provisional",
                    "root": str(tmp_path),
                    "formats": invalid_formats,
                }
            ),
        )
        assert validate_scan_plan(invalid_plan, originals) is not None


def test_multiple_formats_share_one_installation_scan(tmp_path: Path) -> None:
    write_ast(tmp_path / "voice.ast")
    (tmp_path / "line.fake").write_bytes(bytes(16))
    (tmp_path / "extensionless_fake.bin").write_bytes(b"FAKEHEAD" + bytes(8))
    write_ast(tmp_path / "stream.bin")
    formats: tuple[AudioFormat, ...] = (AST_FORMAT, FAKE_FORMAT)
    with make_queue() as queue:
        scanned = result(
            queue,
            submit_scan(
                queue,
                namespace=ProvisionalNamespace("video-games", "known-originals"),
                root=tmp_path,
                check_original=originals,
                formats=formats,
            ),
        )
    expected = {
        "ast:voice.ast",
        "ast:stream.bin",
        "fake:line.fake",
        "fake:extensionless_fake.bin",
    }
    assert scanned.complete
    assert {segment.id for segment in scanned.segments} == expected
    assert {
        segment_id: metadata.native_encoding
        for segment_id, metadata in scanned.audio.items()
    } == {
        "ast:voice.ast": "ast-pcm-s16be-planar",
        "ast:stream.bin": "ast-pcm-s16be-planar",
        "fake:line.fake": "fake-pcm-s16",
        "fake:extensionless_fake.bin": "fake-pcm-s16",
    }
    assert dict(scanned.dependencies) == {
        segment_id: frozenset({SourceAssetId(segment_id.split(":", 1)[1])})
        for segment_id in expected
    }
