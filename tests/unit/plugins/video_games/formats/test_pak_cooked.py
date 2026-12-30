from __future__ import annotations

import io

import pytest

from muteinous.core.archive_key import ArchiveKey
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.pak import CookedPakSound, pak_format
from muteinous.plugins.video_games.formats.errors import (
    IncorrectKey,
    KeyRequired,
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.legacy_package import (
    build_package,
    encode_opus_packets,
    ue4_opus_stream,
)
from tests.support.pak import PakFixtureEntry, build_pak
from tests.unit.plugins.video_games.formats.audio.test_ogg import encoded_ogg


def _archive(case: str) -> tuple[bytes, type[Exception], bool]:
    packets = encode_opus_packets()
    stream = ue4_opus_stream(packets, 4800)
    codec_name: str | None = None
    soundwave_exports = 1
    inline_offset_delta = 0
    inline_disk_delta = 0
    body = stream
    external: tuple[bytes, ...] = ()
    include_bulk = False
    encrypted_export = False
    expected: type[Exception] = MalformedFormat
    refused_at_listing = False

    if case == "corrupt-inline-offset":
        inline_offset_delta = 1
    elif case == "wrong-payload-size":
        inline_disk_delta = 1
    elif case == "bulk-missing":
        body, external = stream[:24], (stream[24:],)
        expected = MalformedFormat
    elif case == "bulk-wrong-length":
        body, external = stream[:24], (stream[24:],)
        include_bulk = True
        expected = MalformedFormat
    elif case == "unsupported-codec":
        codec_name = "PCM"
        refused_at_listing = True
        expected = UnsupportedFormat
    elif case == "two-soundwave-exports":
        soundwave_exports = 2
        refused_at_listing = True
        expected = UnsupportedFormat
    elif case == "three-channels":
        body = ue4_opus_stream(packets, 4800, channels=3)
        expected = UnsupportedFormat
    elif case == "encrypted-export":
        encrypted_export = True
        refused_at_listing = True
        expected = UnsupportedFormat
    elif case == "truncated-opus-stream":
        body = stream[:-1]
        expected = MalformedFormat
    elif case == "sample-count-too-large":
        body = ue4_opus_stream(packets, 100_000)
        expected = MalformedFormat
    else:
        raise AssertionError(case)

    bad = build_package(
        "OPUS",
        body,
        external=external,
        codec_name=codec_name,
        soundwave_exports=soundwave_exports,
        inline_offset_delta=inline_offset_delta,
        inline_disk_delta=inline_disk_delta,
    )
    good = build_package("OGG", encoded_ogg("vorbis", 4800))
    entries = [
        PakFixtureEntry("bad/sound.uasset", bad.uasset),
        PakFixtureEntry("bad/sound.uexp", bad.uexp, encrypted=encrypted_export),
        PakFixtureEntry("good/sound.uasset", good.uasset),
        PakFixtureEntry("good/sound.uexp", good.uexp),
    ]
    if include_bulk:
        entries.append(PakFixtureEntry("bad/sound.ubulk", (bad.ubulk or b"") + b"\x00"))
    return build_pak(tuple(entries), version=5), expected, refused_at_listing


@pytest.mark.parametrize(
    "case",
    (
        "corrupt-inline-offset",
        "wrong-payload-size",
        "bulk-missing",
        "bulk-wrong-length",
        "unsupported-codec",
        "two-soundwave-exports",
        "three-channels",
        "encrypted-export",
        "truncated-opus-stream",
        "sample-count-too-large",
    ),
)
def test_cooked_pak_refusal_keeps_good_sound_openable(case: str) -> None:
    archive, expected, refused_at_listing = _archive(case)
    fmt = pak_format((OGG_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert listing is not None
    good = next(sound for sound in listing.sounds if sound.key == "good/sound.uasset")
    assert isinstance(good, CookedPakSound)

    bad = next(
        (sound for sound in listing.sounds if sound.key == "bad/sound.uasset"), None
    )
    if refused_at_listing:
        assert any(isinstance(problem.error, expected) for problem in listing.problems)
        assert bad is None
    else:
        assert isinstance(bad, CookedPakSound)
        assert fmt.open_sound is not None
        with pytest.raises(expected):
            with fmt.open_sound(io.BytesIO(archive), bad) as reader:
                tuple(reader.blocks())

    assert fmt.open_sound is not None
    with fmt.open_sound(io.BytesIO(archive), good) as reader:
        assert reader.info.channels == 2
        assert sum(len(block) for block in reader.blocks()) > 0


def test_damaged_supported_package_is_reported_and_good_sound_lists() -> None:
    damaged = build_package("OPUS", ue4_opus_stream(encode_opus_packets(), 4800))
    uasset = bytearray(damaged.uasset)
    name_terminator = uasset.index(b"/Script/CoreUObject\0") + len(
        b"/Script/CoreUObject"
    )
    uasset[name_terminator] = ord("X")
    good = build_package("OGG", encoded_ogg("vorbis", 4800))
    archive = build_pak(
        (
            PakFixtureEntry("bad/sound.uasset", bytes(uasset)),
            PakFixtureEntry("bad/sound.uexp", damaged.uexp),
            PakFixtureEntry("good/sound.uasset", good.uasset),
            PakFixtureEntry("good/sound.uexp", good.uexp),
        ),
        version=5,
    )

    fmt = pak_format((OGG_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))

    assert any(
        problem.key == "bad/sound.uasset" and isinstance(problem.error, MalformedFormat)
        for problem in listing.problems
    )
    assert any(sound.key == "good/sound.uasset" for sound in listing.sounds)


@pytest.mark.parametrize(
    ("archive_key", "expected"),
    ((None, KeyRequired), (ArchiveKey(bytes(reversed(range(32)))), IncorrectKey)),
)
def test_encrypted_cooked_companion_requires_key_evidence(
    archive_key: ArchiveKey | None, expected: type[Exception]
) -> None:
    package = build_package("OGG", encoded_ogg("vorbis", 4800))
    archive = build_pak(
        (
            PakFixtureEntry("sound/sound.uasset", package.uasset),
            PakFixtureEntry("sound/sound.uexp", package.uexp, encrypted=True),
        ),
        key=bytes(range(32)),
    )
    fmt = pak_format((OGG_FORMAT,), archive_key=archive_key)
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert not listing.sounds
    assert any(isinstance(problem.error, expected) for problem in listing.problems)


@pytest.mark.parametrize("case", ("missing-uexp", "oversized"))
def test_unread_cooked_sound_is_reported_without_hiding_good_sound(case: str) -> None:
    cooked = build_package("OGG", encoded_ogg("vorbis", 4800))
    good = build_package("OGG", encoded_ogg("vorbis", 4800))
    uasset = cooked.uasset
    include_uexp = True
    if case == "missing-uexp":
        include_uexp = False
    elif case == "oversized":
        uasset += bytes(1024 * 1024 + 1 - len(uasset))
    entries = [PakFixtureEntry("bad/sound.uasset", uasset)]
    if include_uexp:
        entries.append(PakFixtureEntry("bad/sound.uexp", cooked.uexp))
    entries.extend(
        (
            PakFixtureEntry("good/sound.uasset", good.uasset),
            PakFixtureEntry("good/sound.uexp", good.uexp),
        )
    )
    archive = build_pak(tuple(entries), version=5)
    fmt = pak_format((OGG_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))

    assert any(
        problem.key == "bad/sound.uasset"
        and isinstance(problem.error, UnsupportedFormat)
        for problem in listing.problems
    )
    assert "good/sound.uasset" in {sound.key for sound in listing.sounds}


@pytest.mark.parametrize(
    (
        "variant",
        "legacy_version",
        "export_stride",
        "import_stride",
        "soft_paths",
        "ue5_version",
        "holds_soundwave",
    ),
    (
        ("ue4-stride", -7, 100, 28, False, 0, True),
        ("ue5", -8, 104, 32, True, 0, True),
        ("ue5.6-unversioned", -9, 104, 28, False, 0, True),
        ("ue5.6-versioned", -9, 104, 28, False, 1016, True),
        ("ue5.6-before-hash", -9, 104, 28, False, 1015, True),
        ("ue4-stride-reference", -7, 100, 28, False, 0, False),
        ("ue5.6-reference", -9, 104, 28, False, 0, False),
    ),
)
def test_unread_layout_reports_only_actual_soundwave_exports(
    variant: str,
    legacy_version: int,
    export_stride: int,
    import_stride: int,
    soft_paths: bool,
    ue5_version: int,
    holds_soundwave: bool,
) -> None:
    package = build_package(
        "OGG",
        encoded_ogg("vorbis", 4800),
        holds_soundwave=holds_soundwave,
        legacy_version=legacy_version,
        ue5_version=ue5_version,
        export_stride=export_stride,
        import_stride=import_stride,
        soft_object_paths=soft_paths,
    )
    archive = build_pak(
        (
            PakFixtureEntry(f"{variant}/sound.uasset", package.uasset),
            PakFixtureEntry(f"{variant}/sound.uexp", package.uexp),
        ),
        version=5,
    )
    fmt = pak_format((OGG_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    if holds_soundwave:
        assert any(
            problem.key == f"{variant}/sound.uasset"
            and isinstance(problem.error, UnsupportedFormat)
            for problem in listing.problems
        )
    else:
        assert not listing.problems
    assert not listing.sounds


def test_uninterpretable_soundwave_header_is_ignored_beside_good_sound() -> None:
    malformed = build_package("OGG", encoded_ogg("vorbis", 4800))
    truncated = malformed.uasset[:8] + b"SoundWave\0"
    good = build_package("OGG", encoded_ogg("vorbis", 4800))
    archive = build_pak(
        (
            PakFixtureEntry("bad/sound.uasset", truncated),
            PakFixtureEntry("bad/sound.uexp", malformed.uexp),
            PakFixtureEntry("good/sound.uasset", good.uasset),
            PakFixtureEntry("good/sound.uexp", good.uexp),
        ),
        version=5,
    )
    fmt = pak_format((OGG_FORMAT,))
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert not any(problem.key == "bad/sound.uasset" for problem in listing.problems)
    assert "good/sound.uasset" in {sound.key for sound in listing.sounds}
