import io
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.pcm import CensorSpan, PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.ogg_vorbis_writer import (
    write_censored_vorbis,
)
from muteinous.plugins.video_games.formats.audio.pak_copies import (
    PakEdit,
    PakMod,
    PakModFile,
    PakTarget,
    index_pak,
    plan_pak_copies,
)
from muteinous.plugins.video_games.formats.audio.pak_mod import write_pak_mod
from muteinous.plugins.video_games.formats.audio.upk_copies import (
    UpkEdit,
    UpkPatch,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    copy_entry,
    read_directory,
)
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from muteinous.workflow.prepare_pak import PakCheck, PakWriteError, write_pak_files
from muteinous.workflow.prepare_upk import UpkCheck, UpkWriteError, write_upk_files
from muteinous.workflow.service import Review
from tests.support.legacy_package import build_package
from tests.support.pak import PakFixtureEntry, build_pak, build_v11_pak_many
from tests.support.vorbis import synthetic_vorbis


def _instruction(info: PCMFormat) -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("content", "segment"),
        AudioStyle.SILENCE,
        0.0,
        "cosine",
        (CensorSpan(0.1, 0.2, 0.3, 0.4),),
    )


def test_write_pak_files_reuses_origin_directory_for_interleaved_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ogg = synthetic_vorbis()
    source_a = tmp_path / "a.pak"
    source_a.write_bytes(
        build_pak(
            (
                PakFixtureEntry("a1.ogg", ogg),
                PakFixtureEntry("a2.ogg", ogg),
            ),
            version=5,
        )
    )
    source_b = tmp_path / "b.pak"
    source_b.write_bytes(
        build_pak((PakFixtureEntry("b1.ogg", ogg, method="Zlib"),), version=8)
    )
    digest_a1, digest_b1, digest_a2 = b"a1", b"b1", b"a2"
    files = (
        PakModFile("a1.ogg", "a.pak", digest_a1, 0, len(ogg)),
        PakModFile("a2.ogg", "a.pak", digest_a2, 0, len(ogg)),
        PakModFile("b1.ogg", "b.pak", digest_b1, 0, len(ogg)),
    )
    mods = (
        PakMod("a.pak", "a_muteinous.pak", 5, "../../../", (files[0], files[1])),
        PakMod("b.pak", "b_muteinous.pak", 8, "../../../", (files[2],)),
    )
    reader = OGG_FORMAT.open(io.BytesIO(ogg), len(ogg))
    try:
        instruction = _instruction(reader.info)
        edit = PakEdit(reader.info, instruction)
    finally:
        reader.close()
    check = PakCheck(
        {},
        mods,
        {digest_a1: edit, digest_b1: edit, digest_a2: edit},
        {},
        {},
        (),
    )

    def copy_censored(
        source: Path, staged: Path, *_args: object, **_kwargs: object
    ) -> None:
        staged.write_bytes(source.read_bytes())

    def write_mod(
        _mod: PakMod,
        _paths: object,
        _sounds: object,
        staged: Path,
        **_kwargs: object,
    ) -> SourceFingerprint:
        staged.write_bytes(b"mod")
        return fingerprint_file(staged)

    monkeypatch.setattr(
        "muteinous.workflow.prepare_pak.write_censored_vorbis", copy_censored
    )
    monkeypatch.setattr("muteinous.workflow.prepare_pak.write_pak_mod", write_mod)
    ordered = replace(
        check,
        edits={
            digest: check.edits[digest] for digest in (digest_a1, digest_b1, digest_a2)
        },
    )
    view = SimpleNamespace(path=lambda relative: tmp_path / relative)
    results = write_pak_files(
        cast(Review, None),
        ordered,
        cast(OriginalView, view),
        tmp_path,
        work=tmp_path / "work",
        archive_key=None,
        cancelled=lambda: False,
    )
    assert {relative for relative, _staged, _fingerprint in results} == {
        "a_muteinous.pak",
        "b_muteinous.pak",
    }


def test_pak_source_extraction_errors_are_wrapped(tmp_path: Path) -> None:
    pcm = PCMFormat(48000, 2, "s16", 48000)
    check = PakCheck(
        {},
        (
            PakMod(
                "source.pak",
                "source_muteinous.pak",
                5,
                "../../../",
                (PakModFile("voice.ogg", "source.pak", b"sound", 0, 5),),
            ),
        ),
        {b"sound": PakEdit(pcm, _instruction(pcm))},
        {},
        {},
        (),
    )

    def fail_path(_path: Path) -> Path:
        raise OSError("source unavailable")

    with pytest.raises(PakWriteError, match="source unavailable"):
        write_pak_files(
            cast(Review, None),
            check,
            cast(OriginalView, SimpleNamespace(path=fail_path)),
            tmp_path,
            work=tmp_path / "work",
            archive_key=None,
            cancelled=lambda: False,
        )


def test_upk_source_extraction_errors_are_wrapped(tmp_path: Path) -> None:
    pcm = PCMFormat(48000, 2, "s16", 48000)
    check = UpkCheck(
        {},
        {"source.upk": (UpkPatch(4, 5, b"sound"),)},
        {b"sound": UpkEdit(pcm, _instruction(pcm))},
        {},
        {},
        (),
    )

    def fail_path(_path: Path) -> Path:
        raise OSError("source unavailable")

    with pytest.raises(UpkWriteError, match="source unavailable"):
        write_upk_files(
            cast(Review, None),
            check,
            cast(OriginalView, SimpleNamespace(path=fail_path)),
            tmp_path,
            cancelled=lambda: False,
        )


def _exercise(
    tmp_path: Path, entries: tuple[PakFixtureEntry, ...], key: str, patched: str
) -> None:
    source = tmp_path / "source.pak"
    source.write_bytes(build_pak(entries, version=5))
    index = index_pak(((source.name, source),))
    ogg = synthetic_vorbis()
    info_reader = OGG_FORMAT.open(io.BytesIO(ogg), len(ogg))
    try:
        info = info_reader.info
    finally:
        info_reader.close()
    target = PakTarget(source.name, key, info, _instruction(info))
    plan = plan_pak_copies(index, {"target": target}, lambda _name: source)
    assert not plan.problems
    original = tmp_path / "original.ogg"
    censored = tmp_path / "censored.ogg"
    original.write_bytes(ogg)
    write_censored_vorbis(
        original,
        censored,
        plan.instructions["target"],
        fingerprint=fingerprint_file(original),
        pcm=info,
    )
    mod_path = tmp_path / "mod.pak"
    write_pak_mod(
        plan.mods[0],
        lambda _name: source,
        {next(iter(plan.edits)): censored},
        mod_path,
        work=tmp_path / "work",
    )
    with source.open("rb") as stream:
        source_dir = read_directory(stream, source.stat().st_size)
        source_entries = {item.path: item for item in source_dir.entries}
    with mod_path.open("rb") as stream:
        directory = read_directory(stream, mod_path.stat().st_size)
        for entry in directory.entries:
            output = bytearray()
            copy_entry(stream, directory, entry, output.extend)
            source_content = bytearray()
            with source.open("rb") as source_stream:
                copy_entry(
                    source_stream,
                    source_dir,
                    source_entries[entry.path],
                    source_content.extend,
                )
            if entry.path == patched:
                item = next(file for file in plan.mods[0].files if file.name == patched)
                replacement = censored.read_bytes()
                assert (
                    bytes(output[item.offset : item.offset + item.size]) == replacement
                )
                source_content[item.offset : item.offset + item.size] = replacement
            assert bytes(output) == bytes(source_content)


def test_patch_range_hash_mismatch_removes_staged_file(tmp_path: Path) -> None:
    source = tmp_path / "source.pak"
    source.write_bytes(build_pak((PakFixtureEntry("voice.ogg", b"OggS-original"),)))
    replacement = tmp_path / "replacement.ogg"
    replacement.write_bytes(b"OggS-replace")
    staged = tmp_path / "staged.pak"
    mod = PakMod(
        "source.pak",
        "source_muteinous_999_P.pak",
        5,
        "../../../",
        (PakModFile("voice.ogg", "source.pak", b"not-the-original-digest", 0, 12),),
    )

    with pytest.raises(MalformedFormat, match="identity mismatch"):
        write_pak_mod(
            mod,
            lambda _name: source,
            {b"not-the-original-digest": replacement},
            staged,
            work=tmp_path / "work",
        )

    assert not staged.exists()


def test_loose_ogg_is_censored_in_built_mod(tmp_path: Path) -> None:
    ogg = synthetic_vorbis()
    _exercise(
        tmp_path,
        (PakFixtureEntry("Audio/voice.ogg", ogg),),
        "Audio/voice.ogg",
        "Audio/voice.ogg",
    )


def test_cooked_inline_ogg_is_censored_in_uexp_mod(tmp_path: Path) -> None:
    ogg = synthetic_vorbis()
    cooked = build_package("OGG", ogg)
    _exercise(
        tmp_path,
        (
            PakFixtureEntry("Audio/voice.uasset", cooked.uasset),
            PakFixtureEntry("Audio/voice.uexp", cooked.uexp),
        ),
        "Audio/voice.uasset",
        "Audio/voice.uexp",
    )


def test_large_header_level_is_copy_indexed_and_written(tmp_path: Path) -> None:
    cooked = build_package("OGG", synthetic_vorbis(), table_padding=1024 * 1024 + 17)
    _exercise(
        tmp_path,
        (
            PakFixtureEntry("Audio/level.umap", cooked.uasset, method="Zlib"),
            PakFixtureEntry("Audio/level.uexp", cooked.uexp, method="Zlib"),
        ),
        "Audio/level.umap",
        "Audio/level.uexp",
    )


def test_unreadable_sibling_class_makes_pak_unchecked(tmp_path: Path) -> None:
    cooked = build_package(
        "OGG",
        synthetic_vorbis(),
        extra_class_name="DerivedSoundWave",
        extra_export_valid_audio=False,
    )
    source = tmp_path / "source.pak"
    source.write_bytes(
        build_pak(
            (
                PakFixtureEntry("Audio/voice.umap", cooked.uasset),
                PakFixtureEntry("Audio/voice.uexp", cooked.uexp),
            ),
            version=5,
        )
    )
    index = index_pak(((source.name, source),))
    assert index.unchecked == (source.name,)
    assert len(index.sounds) == 1


def test_identical_untargeted_copy_refuses_group(tmp_path: Path) -> None:
    data = synthetic_vorbis()
    source = tmp_path / "source.pak"
    source.write_bytes(
        build_pak(
            (
                PakFixtureEntry("Audio/voice.ogg", data),
                PakFixtureEntry("Elsewhere/copy.ogg", data),
            )
        )
    )
    index = index_pak(((source.name, source),))
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        target = PakTarget(
            source.name, "Audio/voice.ogg", reader.info, _instruction(reader.info)
        )
    finally:
        reader.close()
    plan = plan_pak_copies(index, {"voice": target}, lambda _name: source)
    assert plan.problems == {"voice": "other-copy"}


def test_different_patch_pak_version_at_virtual_path_refuses(tmp_path: Path) -> None:
    first = tmp_path / "base.pak"
    second = tmp_path / "patch.pak"
    first.write_bytes(
        build_pak((PakFixtureEntry("Audio/voice.ogg", synthetic_vorbis()),))
    )
    second.write_bytes(
        build_pak((PakFixtureEntry("Audio/voice.ogg", b"OggS-different"),))
    )
    index = index_pak(((first.name, first), (second.name, second)))
    data = synthetic_vorbis()
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        target = PakTarget(
            first.name, "Audio/voice.ogg", reader.info, _instruction(reader.info)
        )
    finally:
        reader.close()
    plan = plan_pak_copies(index, {"voice": target}, lambda name: tmp_path / name)
    assert plan.problems == {"voice": "other-copy"}


def test_signature_iostore_and_unreadable_pak_are_reported(tmp_path: Path) -> None:
    source = tmp_path / "signed.pak"
    source.write_bytes(build_pak((PakFixtureEntry("voice.ogg", synthetic_vorbis()),)))
    other_signature = tmp_path / "signed.sig"
    other_signature.write_bytes(b"signature")
    unsigned_index = index_pak(
        (("A/signed.pak", source), ("B/signed.sig", other_signature))
    )
    assert not unsigned_index.signed

    signature = tmp_path / "sibling.sig"
    signature.write_bytes(b"signature")
    signed_index = index_pak((("A/signed.pak", source), ("A/signed.sig", signature)))
    assert signed_index.signed
    reader = OGG_FORMAT.open(io.BytesIO(synthetic_vorbis()), len(synthetic_vorbis()))
    try:
        signed_target = PakTarget(
            source.name, "voice.ogg", reader.info, _instruction(reader.info)
        )
    finally:
        reader.close()
    assert plan_pak_copies(
        signed_index, {"voice": signed_target}, lambda _name: source
    ).problems == {"voice": "signed"}
    utoc = tmp_path / "install.utoc"
    utoc.write_bytes(b"")
    ucas = tmp_path / "install.ucas"
    ucas.write_bytes(b"")
    iostore_index = index_pak(
        ((source.name, source), (utoc.name, utoc), (ucas.name, ucas))
    )
    assert iostore_index.unchecked == ("install.ucas", "install.utoc")
    broken = tmp_path / "broken.pak"
    broken.write_bytes(source.read_bytes()[:-1] + b"x")
    broken_index = index_pak(((broken.name, broken),))
    assert broken_index.unchecked
    assert plan_pak_copies(
        broken_index, {"voice": signed_target}, lambda _name: broken
    ).problems == {"voice": "unchecked"}


def test_unreadable_unrelated_texture_does_not_block_pak(tmp_path: Path) -> None:
    source = tmp_path / "source.pak"
    source.write_bytes(
        build_pak(
            (
                PakFixtureEntry("voice.ogg", synthetic_vorbis()),
                PakFixtureEntry(
                    "texture.ubulk",
                    b"unsupported",
                    method="Oodle",
                    compressor=lambda _data: b"not-oodle",
                ),
            )
        )
    )
    assert not index_pak(((source.name, source),)).unchecked


def test_delete_record_at_virtual_path_refuses_group(tmp_path: Path) -> None:
    source = tmp_path / "source.pak"
    source.write_bytes(
        build_pak(
            (
                PakFixtureEntry("Audio/voice.ogg", synthetic_vorbis()),
                PakFixtureEntry("Audio/voice.ogg", b"", deleted=True),
            )
        )
    )
    index = index_pak(((source.name, source),))
    assert index.directories[source.name].deleted == ("Audio/voice.ogg",)
    data = synthetic_vorbis()
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        target = PakTarget(
            source.name, "Audio/voice.ogg", reader.info, _instruction(reader.info)
        )
    finally:
        reader.close()
    assert plan_pak_copies(index, {"voice": target}, lambda _name: source).problems == {
        "voice": "other-copy"
    }


def test_v11_delete_record_name_not_in_entries_refuses_group(tmp_path: Path) -> None:
    source = tmp_path / "v11.pak"
    source.write_bytes(
        build_v11_pak_many(
            (
                PakFixtureEntry("Audio/voice.ogg", synthetic_vorbis()),
                PakFixtureEntry("Audio/voice.ogg", b"", deleted=True),
            )
        )
    )
    index = index_pak(((source.name, source),))
    assert index.directories[source.name].deleted == ("Audio/voice.ogg",)
    data = synthetic_vorbis()
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        target = PakTarget(
            source.name, "Audio/voice.ogg", reader.info, _instruction(reader.info)
        )
    finally:
        reader.close()
    assert plan_pak_copies(index, {"voice": target}, lambda _name: source).problems == {
        "voice": "other-copy"
    }


def test_encrypted_target_and_old_pak_refuse_with_contract_problems(
    tmp_path: Path,
) -> None:
    data = synthetic_vorbis()
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    try:
        info = reader.info
    finally:
        reader.close()
    instruction = _instruction(info)
    key_bytes = bytes(range(32))
    encrypted = tmp_path / "encrypted.pak"
    encrypted.write_bytes(
        build_pak(
            (PakFixtureEntry("voice.ogg", data, encrypted=True),),
            key=key_bytes,
        )
    )
    encrypted_index = index_pak(
        ((encrypted.name, encrypted),), archive_key=ArchiveKey(key_bytes)
    )
    encrypted_target = PakTarget(encrypted.name, "voice.ogg", info, instruction)
    assert plan_pak_copies(
        encrypted_index,
        {"voice": encrypted_target},
        lambda _name: encrypted,
        archive_key=ArchiveKey(key_bytes),
    ).problems == {"voice": "encrypted"}

    old = tmp_path / "old.pak"
    old.write_bytes(build_pak((PakFixtureEntry("voice.ogg", data),), version=1))
    old_index = index_pak(((old.name, old),))
    old_target = PakTarget(old.name, "voice.ogg", info, instruction)
    assert plan_pak_copies(
        old_index, {"voice": old_target}, lambda _name: old
    ).problems == {"voice": "layout"}
