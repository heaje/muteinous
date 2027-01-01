"""Audio discovery and staged reading for generic Unreal pak archives."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, field, replace
from typing import BinaryIO, cast

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
from muteinous.plugins.video_games.formats.audio.archive_claims import (
    claim,
    nested_archive,
    suffix,
)
from muteinous.plugins.video_games.formats.audio.base import (
    ARCHIVE_MINIMUM_ENTRY_BYTES,
    AudioFormat,
    AudioReader,
    OpenVolume,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.containers import VerifiedBlockMismatch
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedSound,
    bounded_slice,
    reject_identity_conflicts,
)
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.sead import find_embedded_bank
from muteinous.plugins.video_games.formats.audio.ue4_opus import UE4OpusReader
from muteinous.plugins.video_games.formats.containers.legacy_package import (
    MAX_PACKAGE_BYTES,
    LegacyPackage,
    soundwave_export_classes,
    validate_audio_records,
)
from muteinous.plugins.video_games.formats.containers.legacy_package import (
    parse_package as parse_legacy_package,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    PakDirectory,
    PakEntry,
    _method,
    explain_block_error,
    matches_tail,
    read_directory,
    read_footer,
    read_head,
    verify_first_encrypted_block,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    copy_entry as copy_pak_entry,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    IncorrectKey,
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

EMBEDDED_UEXP_PROBE_BYTES = 16 * 1024
INITIAL_PACKAGE_PROBE_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class PakSound(Sound):
    entry: PakEntry = field(kw_only=True)
    directory: PakDirectory = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class CookedPakSound(Sound):
    package: PakEntry = field(kw_only=True)
    export: PakEntry = field(kw_only=True)
    bulk: PakEntry | None = field(kw_only=True)
    directory: PakDirectory = field(kw_only=True)
    serial_range: tuple[int, int] = field(kw_only=True)


def check_pak_key(
    stream: BinaryIO,
    size: int,
    archive_key: ArchiveKey,
    formats: Sequence[AudioFormat],
    *,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    """Return whether supplied key has evidence of decrypting this pak."""
    try:
        directory = read_directory(
            stream, size, archive_key=archive_key, cancelled=cancelled
        )
    except IncorrectKey:
        return False
    return _verify_directory_key(
        stream, directory, archive_key, formats, cancelled=cancelled
    )


def _verify_directory_key(
    stream: BinaryIO,
    directory: PakDirectory,
    archive_key: ArchiveKey,
    formats: Sequence[AudioFormat],
    *,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    if directory.footer.encrypted_index:
        return True
    encrypted_entries = [entry for entry in directory.entries if entry.encrypted]
    compressed = [entry for entry in encrypted_entries if entry.selector]
    likely_plain = [
        entry
        for entry in encrypted_entries
        if not entry.selector
        and (
            suffix(entry.path) in {".uasset", ".umap"}
            or any(suffix(entry.path) in fmt.suffixes for fmt in formats)
        )
    ][:32]
    tested_compressed = 0
    for entry in compressed:
        if tested_compressed >= 32:
            break
        if _method(directory.footer, entry) == "Unsupported":
            continue
        if cancelled is not None and cancelled():
            raise ReadCancelled("Pak read cancelled")
        try:
            if verify_first_encrypted_block(
                stream,
                directory,
                entry,
                archive_key,
                cancelled=cancelled,
            ):
                return True
            tested_compressed += 1
        except UnsupportedFormat:
            continue
        except IncorrectKey, MalformedFormat:
            tested_compressed += 1
            continue

    tested_plain = 0
    for entry in likely_plain:
        if tested_plain >= 32:
            break
        if cancelled is not None and cancelled():
            raise ReadCancelled("Pak read cancelled")
        try:
            head = read_head(
                stream,
                directory,
                entry,
                max(4, max((fmt.head_size for fmt in formats), default=0)),
                archive_key=archive_key,
                cancelled=cancelled,
            )
            if head.startswith(bytes.fromhex("c1832a9e")) or any(
                fmt.matches_head(head) for fmt in formats
            ):
                return True
            tested_plain += 1
        except UnsupportedFormat:
            continue
        except IncorrectKey, MalformedFormat:
            tested_plain += 1
            continue
    return False


def pak_format(
    inner: Sequence[AudioFormat],
    limits: AudioLimits = DEFAULT_LIMITS,
    *,
    archive_key: ArchiveKey | None = None,
) -> AudioFormat:
    formats = tuple(inner)
    max_head = max((fmt.head_size for fmt in formats), default=0)
    inner_suffixes = frozenset(ext for fmt in formats for ext in fmt.suffixes)
    sead = next((fmt for fmt in formats if fmt.id == "sead"), None)

    def own_problem(name: str) -> bool:
        return suffix(name) in inner_suffixes or suffix(name) in {
            ".zip",
            ".vpk",
            ".pak",
        }

    def report(
        name: str,
        error: Exception,
        problems: list[SoundProblem],
        summary: list[Exception],
    ) -> None:
        if own_problem(name):
            problems.append(SoundProblem(name, error))
        else:
            summary.append(error)

    def subclass_ranges(
        package: LegacyPackage,
        export_entry: PakEntry,
        bulk_entry: PakEntry | None,
        *,
        stream: BinaryIO,
        directory: PakDirectory,
        cancelled: Callable[[], bool] | None,
        candidate_exports: tuple[tuple[str, int, int], ...] | None = None,
    ) -> tuple[tuple[tuple[int, int], ...], tuple[str, ...], Exception | None]:
        candidates = candidate_exports or tuple(
            (name, start, length)
            for name, start, length in package.class_exports
            if name != "SoundWave"
        )
        possible = tuple(
            name for name, _start, _length in candidates if name.endswith("SoundWave")
        )
        amount = export_entry.size + (bulk_entry.size if bulk_entry else 0)
        if export_entry.size > 128 * 1024 * 1024 or amount > limits.max_sound_bytes:
            return (), possible, None
        try:
            with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as staged:
                if export_entry.size > 8 * 1024 * 1024:
                    require_temporary_space(export_entry.size)
                with temporary_writes():
                    copy_pak_entry(
                        stream,
                        directory,
                        export_entry,
                        staged.write,
                        archive_key=archive_key,
                        cancelled=cancelled,
                    )
                staged.seek(0)
                raw_export = staged.read()
        except (MalformedFormat, UnsupportedFormat) as error:
            return (), possible, error
        if len(raw_export) < 4 or raw_export[-4:] != bytes.fromhex("c1832a9e"):
            return (
                (),
                possible,
                MalformedFormat("invalid legacy SoundWave export range"),
            )
        ranges: list[tuple[int, int]] = []
        unreadable: list[str] = []
        codec_indices = tuple(
            (
                codec,
                tuple(
                    index for index, value in enumerate(package.names) if value == codec
                ),
            )
            for codec in ("OGG", "OPUS")
        )
        for class_name, serial_offset, serial_size in candidates:
            if cancelled is not None and cancelled():
                raise ReadCancelled("Pak read cancelled")
            rel = serial_offset - package.header_size
            if rel < 0 or serial_size > len(raw_export) - 4 - rel:
                if class_name.endswith("SoundWave"):
                    unreadable.append(class_name)
                continue
            try:
                validate_audio_records(
                    raw_export[rel : rel + serial_size],
                    package.names,
                    package.header_size,
                    rel,
                    len(raw_export),
                    bulk_entry.size if bulk_entry else 0,
                    cancelled=cancelled,
                    codec_indices=codec_indices,
                )
            except MalformedFormat, UnsupportedFormat:
                if class_name.endswith("SoundWave"):
                    unreadable.append(class_name)
                continue
            ranges.append((serial_offset, serial_size))
        return tuple(ranges), tuple(unreadable), None

    def listing(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> SoundListing:
        del volumes
        directory = read_directory(
            stream, size, archive_key=archive_key, cancelled=cancelled
        )
        verified_entry_key = False
        if not directory.footer.encrypted_index and any(
            entry.encrypted for entry in directory.entries
        ):
            if archive_key is not None:
                verified_entry_key = _verify_directory_key(
                    stream,
                    directory,
                    archive_key,
                    formats,
                    cancelled=cancelled,
                )
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        summary: list[Exception] = []
        for name, error in directory.problems:
            report(name, error, problems, summary)
        total = 0
        bank_names: set[str] = set()
        by_path = {item.path: item for item in directory.entries}
        for entry in directory.entries:
            if cancelled is not None and cancelled():
                raise ReadCancelled("Pak read cancelled")
            try:
                if entry.encrypted and not directory.footer.encrypted_index:
                    if archive_key is None:
                        raise KeyRequired("Encrypted pak entry requires a key")
                    if not verified_entry_key:
                        raise IncorrectKey(
                            "Pak key is incorrect or encryption is unverifiable"
                        )
                uexp_pair = (
                    suffix(entry.path) == ".uexp"
                    and entry.path[:-5] + ".uasset" in by_path
                    and sead is not None
                )
                head = read_head(
                    stream,
                    directory,
                    entry,
                    max(max_head, EMBEDDED_UEXP_PROBE_BYTES) if uexp_pair else max_head,
                    archive_key=archive_key,
                    cancelled=cancelled,
                )
            except (MalformedFormat, UnsupportedFormat) as error:
                # Intactness verification reads every stored block, so avoid it
                # for unclaimed errors once the summary is already unsupported.
                if own_problem(entry.path) or not any(
                    isinstance(item, UnsupportedFormat) for item in summary
                ):
                    explained: Exception = explain_block_error(
                        stream, directory, entry, error, cancelled=cancelled
                    )
                else:
                    explained = error
                report(entry.path, explained, problems, summary)
                continue
            if suffix(entry.path) == ".pak" or nested_archive(entry.path, head):
                report(
                    entry.path,
                    UnsupportedFormat("Nested archives are unsupported in pak"),
                    problems,
                    summary,
                )
                continue
            embedded_bank = find_embedded_bank(head, entry.size) if uexp_pair else None
            fmt = (
                sead if embedded_bank is not None else claim(formats, entry.path, head)
            )
            if fmt is None:
                package_suffix = suffix(entry.path)
                if package_suffix in {".uasset", ".umap"} and head.startswith(
                    bytes.fromhex("c1832a9e")
                ):
                    stem = entry.path[: -len(package_suffix)]
                    export_entry = by_path.get(stem + ".uexp")
                    if export_entry is not None and export_entry.encrypted:
                        if archive_key is None:
                            problems.append(
                                SoundProblem(
                                    entry.path,
                                    KeyRequired(
                                        "Encrypted pak companion requires a key"
                                    ),
                                )
                            )
                            continue
                        if not verified_entry_key:
                            problems.append(
                                SoundProblem(
                                    entry.path,
                                    IncorrectKey(
                                        "Pak key is incorrect or encryption is unverifiable"
                                    ),
                                )
                            )
                            continue
                    package_data = bytearray()
                    try:
                        if entry.size <= INITIAL_PACKAGE_PROBE_BYTES:
                            copy_pak_entry(
                                stream,
                                directory,
                                entry,
                                package_data.extend,
                                archive_key=archive_key,
                                cancelled=cancelled,
                            )
                        else:
                            package_data.extend(
                                read_head(
                                    stream,
                                    directory,
                                    entry,
                                    INITIAL_PACKAGE_PROBE_BYTES,
                                    archive_key=archive_key,
                                    cancelled=cancelled,
                                )
                            )
                    except (MalformedFormat, UnsupportedFormat) as error:
                        report(entry.path, error, problems, summary)
                        continue
                    has_soundwave_name = b"SoundWave\0" in package_data
                    has_codec_name = (
                        b"OGG\0" in package_data or b"OPUS\0" in package_data
                    )
                    if not has_soundwave_name and not has_codec_name:
                        continue
                    if entry.size > INITIAL_PACKAGE_PROBE_BYTES:
                        try:
                            package_data = bytearray()
                            if entry.size <= MAX_PACKAGE_BYTES:
                                copy_pak_entry(
                                    stream,
                                    directory,
                                    entry,
                                    package_data.extend,
                                    archive_key=archive_key,
                                    cancelled=cancelled,
                                )
                            else:
                                package_data.extend(
                                    read_head(
                                        stream,
                                        directory,
                                        entry,
                                        MAX_PACKAGE_BYTES,
                                        archive_key=archive_key,
                                        cancelled=cancelled,
                                    )
                                )
                        except (MalformedFormat, UnsupportedFormat) as error:
                            report(entry.path, error, problems, summary)
                            continue
                        has_soundwave_name = b"SoundWave\0" in package_data
                        has_codec_name = (
                            b"OGG\0" in package_data or b"OPUS\0" in package_data
                        )
                    package = None
                    if export_entry is not None and entry.size <= MAX_PACKAGE_BYTES:
                        try:
                            package = parse_legacy_package(
                                bytes(package_data), cancelled=cancelled
                            )
                        except (MalformedFormat, UnsupportedFormat) as error:
                            if has_soundwave_name:
                                problems.append(SoundProblem(entry.path, error))
                            continue
                    if package is None:
                        class_names = soundwave_export_classes(
                            bytes(package_data), cancelled=cancelled
                        )
                        if class_names:
                            kind = (
                                "cooked SoundWave"
                                if "SoundWave" in class_names
                                else "possible SoundWave subclass"
                            )
                            reason = (
                                f"{kind} .uexp entry is missing"
                                if export_entry is None
                                else f"{kind} .uasset exceeds the 16 MiB inspection limit"
                                if entry.size > MAX_PACKAGE_BYTES
                                else f"{kind} package layout is unsupported"
                            )
                            problems.append(
                                SoundProblem(entry.path, UnsupportedFormat(reason))
                            )
                        continue
                    bulk_entry = by_path.get(stem + ".ubulk")
                    unreadable_subclasses: tuple[str, ...] = ()
                    if package.soundwave_exports:
                        sound_ranges = list(package.soundwave_exports)
                        possible_extras = tuple(
                            export
                            for export in package.class_exports
                            if export[0] != "SoundWave"
                        )
                        if (
                            possible_extras
                            and has_codec_name
                            and export_entry is not None
                        ):
                            valid_ranges, unreadable_subclasses, staging_error = (
                                subclass_ranges(
                                    package,
                                    export_entry,
                                    bulk_entry,
                                    stream=stream,
                                    directory=directory,
                                    cancelled=cancelled,
                                    candidate_exports=possible_extras,
                                )
                            )
                            sound_ranges.extend(valid_ranges)
                            if staging_error is not None:
                                problems.append(SoundProblem(entry.path, staging_error))
                                continue
                    else:
                        sound_ranges = []
                        if has_codec_name and export_entry is not None:
                            valid_ranges, unreadable_subclasses, staging_error = (
                                subclass_ranges(
                                    package,
                                    export_entry,
                                    bulk_entry,
                                    stream=stream,
                                    directory=directory,
                                    cancelled=cancelled,
                                )
                            )
                            sound_ranges.extend(valid_ranges)
                            if staging_error is not None:
                                problems.append(SoundProblem(entry.path, staging_error))
                                continue
                        else:
                            unreadable_subclasses = tuple(
                                name
                                for name, _start, _length in package.class_exports
                                if name != "SoundWave" and name.endswith("SoundWave")
                            )
                    if not sound_ranges and not unreadable_subclasses:
                        continue
                    assert export_entry is not None
                    if len(sound_ranges) > 1 or (
                        not sound_ranges and len(unreadable_subclasses) > 1
                    ):
                        problems.append(
                            SoundProblem(
                                entry.path,
                                UnsupportedFormat(
                                    "multiple SoundWave exports are unsupported"
                                ),
                            )
                        )
                        continue
                    if not sound_ranges:
                        problems.append(
                            SoundProblem(
                                entry.path,
                                UnsupportedFormat(
                                    f"possible SoundWave subclass {unreadable_subclasses[0]} cannot be read"
                                ),
                            )
                        )
                        continue
                    if not ({"OGG", "OPUS"} & set(package.names)):
                        problems.append(
                            SoundProblem(
                                entry.path,
                                UnsupportedFormat("unsupported cooked SoundWave codec"),
                            )
                        )
                        continue
                    if bulk_entry is not None and bulk_entry.encrypted:
                        if archive_key is None:
                            problems.append(
                                SoundProblem(
                                    entry.path,
                                    KeyRequired(
                                        "Encrypted pak companion requires a key"
                                    ),
                                )
                            )
                            continue
                        if not verified_entry_key:
                            problems.append(
                                SoundProblem(
                                    entry.path,
                                    IncorrectKey(
                                        "Pak key is incorrect or encryption is unverifiable"
                                    ),
                                )
                            )
                            continue
                    amount = export_entry.size + (bulk_entry.size if bulk_entry else 0)
                    if (
                        export_entry.size > 128 * 1024 * 1024
                        or amount > limits.max_sound_bytes
                    ):
                        problems.append(
                            SoundProblem(
                                entry.path,
                                UnsupportedFormat(
                                    "cooked pak sound exceeds the sound size limit"
                                ),
                            )
                        )
                        continue
                    if total + amount > limits.max_archive_audio_bytes:
                        problems.append(
                            SoundProblem(
                                entry.path,
                                UnsupportedFormat(
                                    "Pak audio exceeds the archive audio limit"
                                ),
                            )
                        )
                        continue
                    total += amount
                    sounds.append(
                        CookedPakSound(
                            entry.path,
                            0,
                            size,
                            package=entry,
                            export=export_entry,
                            bulk=bulk_entry,
                            directory=directory,
                            serial_range=sound_ranges[0],
                        )
                    )
                    if unreadable_subclasses:
                        problems.append(
                            SoundProblem(
                                f"{entry.path}::{unreadable_subclasses[0]}",
                                UnsupportedFormat(
                                    f"possible SoundWave subclass {unreadable_subclasses[0]} cannot be read"
                                ),
                            )
                        )
                continue
            bank = fmt.sounds is not None
            limit = (
                limits.max_bank_bytes
                if fmt.max_entry_bytes is None
                else fmt.max_entry_bytes
            )
            if entry.size > (limit if bank else limits.max_sound_bytes):
                report(
                    entry.path,
                    UnsupportedFormat(
                        f"Pak entry exceeds the {describe_limit(limit if bank else limits.max_sound_bytes)} limit"
                    ),
                    problems,
                    summary,
                )
                continue
            total += entry.size
            if total > limits.max_archive_audio_bytes:
                report(
                    entry.path,
                    UnsupportedFormat(
                        f"Pak audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                    ),
                    problems,
                    summary,
                )
                continue
            sound = PakSound(entry.path, 0, size, entry=entry, directory=directory)
            if not bank:
                sounds.append(sound)
                continue
            bank_names.add(entry.path)
            try:
                with ExitStack() as stack:
                    stack.enter_context(temporary_writes())
                    staged = cast(
                        BinaryIO,
                        stack.enter_context(
                            tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
                        ),
                    )
                    copy_entry(stream, sound, staged.write, cancelled=cancelled)
                    staged.seek(0)
                    staged.seek(0, 2)
                    bank_size = staged.tell()
                    staged.seek(0)
                    bank_lister = fmt.sounds
                    assert bank_lister is not None
                    bank_source = staged
                    if embedded_bank is not None:
                        offset, bank_size = embedded_bank
                        bank_source = bounded_slice(
                            staged, offset, bank_size, entry.size
                        )
                    bank_listing = bank_lister(
                        bank_source, bank_size, cancelled=cancelled
                    )
                    inner_sounds, inner_problems, release = (
                        bank_listing.sounds,
                        bank_listing.problems,
                        bank_listing.release,
                    )
                    if release is not None:
                        release()
            except UnstableSourceError, VerifiedBlockMismatch, ReadCancelled:
                raise
            except (MalformedFormat, UnsupportedFormat, OSError) as error:
                problems.append(SoundProblem(entry.path, error))
                continue
            problems.extend(
                SoundProblem(f"{entry.path}::{item.key}", item.error)
                for item in inner_problems
            )
            sounds.extend(
                EmbeddedSound(
                    f"{entry.path}::{item.key}",
                    0,
                    size,
                    item.prefetch,
                    (),
                    format=fmt,
                    inner=(
                        replace(item, offset=embedded_bank[0] + item.offset)
                        if embedded_bank is not None
                        else item
                    ),
                    entry=sound,
                    release=release,
                )
                for item in inner_sounds
            )
        if summary:
            problem_type = (
                UnsupportedFormat
                if any(isinstance(error, UnsupportedFormat) for error in summary)
                else MalformedFormat
            )
            problems.append(
                SoundProblem(
                    "",
                    problem_type(
                        f"{len(summary)} unclaimed pak entries had read errors; "
                        f"first: {summary[0]}"
                    ),
                )
            )
        sounds, conflicts = reject_identity_conflicts(sounds, bank_names)
        problems.extend(conflicts)
        return SoundListing(tuple(sounds), tuple(problems))

    def unsupported_open(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("Pak sounds must be opened individually")

    def copy_entry(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        if not isinstance(entry_sound, PakSound):
            raise MalformedFormat("Pak sound has no archive entry")
        require_temporary_space(entry_sound.entry.size)
        with temporary_writes():
            copy_pak_entry(
                source,
                entry_sound.directory,
                entry_sound.entry,
                write,
                archive_key=archive_key,
                cancelled=cancelled,
            )

    @contextmanager
    def open_sound(
        source: BinaryIO,
        sound: Sound,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> Iterator[AudioReader]:
        if isinstance(sound, EmbeddedSound):
            raise UnsupportedFormat(
                "Embedded pak bank sounds require a staged bank reader"
            )
        if isinstance(sound, CookedPakSound):
            with (
                tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as package_file,
                tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as export_file,
                tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as bulk_file,
                tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as audio_file,
            ):
                for entry, target in (
                    (sound.package, package_file),
                    (sound.export, export_file),
                ):
                    if entry.size > 8 * 1024 * 1024:
                        require_temporary_space(entry.size)
                    with temporary_writes():
                        copy_pak_entry(
                            source,
                            sound.directory,
                            entry,
                            target.write,
                            archive_key=archive_key,
                            cancelled=cancelled,
                        )
                    target.seek(0)
                package = parse_legacy_package(package_file.read(), cancelled=cancelled)
                if package is None or sound.serial_range not in (
                    package.soundwave_exports
                    + tuple(
                        (start, length)
                        for _name, start, length in package.class_exports
                    )
                ):
                    raise MalformedFormat("legacy SoundWave package changed")
                raw_export = export_file.read()
                if len(raw_export) < 4 or raw_export[-4:] != bytes.fromhex("c1832a9e"):
                    raise MalformedFormat("invalid legacy SoundWave export range")
                serial_offset, serial_size = sound.serial_range
                rel = serial_offset - package.header_size
                if rel < 0 or serial_size > len(raw_export) - 4 - rel:
                    raise MalformedFormat("invalid legacy SoundWave export range")
                body = raw_export[rel : rel + serial_size]
                record = validate_audio_records(
                    body,
                    package.names,
                    package.header_size,
                    rel,
                    len(raw_export),
                    sound.bulk.size if sound.bulk is not None else 0,
                    cancelled=cancelled,
                )
                needs_bulk = any(
                    chunk_source == "ubulk" for chunk_source, _, _ in record.chunks
                )
                if needs_bulk:
                    if sound.bulk is None:
                        raise MalformedFormat("UE4 Opus bulk entry is missing")
                    if sound.bulk.size > 8 * 1024 * 1024:
                        require_temporary_space(sound.bulk.size)
                    with temporary_writes():
                        copy_pak_entry(
                            source,
                            sound.directory,
                            sound.bulk,
                            bulk_file.write,
                            archive_key=archive_key,
                            cancelled=cancelled,
                        )
                if record.codec == "OGG":
                    _chunk_source, position, length = record.chunks[0]
                    payload = memoryview(raw_export)[position : position + length]
                    if len(payload) != length:
                        raise MalformedFormat("truncated inline Ogg payload")
                    if length > 8 * 1024 * 1024:
                        require_temporary_space(length)
                    with temporary_writes():
                        audio_file.write(payload)
                    audio_file.seek(0)
                    reader = OGG_FORMAT.open(
                        cast(BinaryIO, audio_file), length, cancelled=cancelled
                    )
                else:
                    total = sum(length for _, _, length in record.chunks)
                    if total > 8 * 1024 * 1024:
                        require_temporary_space(total)
                    with temporary_writes():
                        for chunk_source, position, length in record.chunks:
                            if cancelled is not None and cancelled():
                                raise ReadCancelled("Pak read cancelled")
                            if chunk_source == "uexp":
                                chunk = memoryview(raw_export)[
                                    position : position + length
                                ]
                                if len(chunk) != length:
                                    raise MalformedFormat("truncated UE4 Opus chunk")
                                audio_file.write(chunk)
                            else:
                                if sound.bulk is None:
                                    raise MalformedFormat(
                                        "UE4 Opus bulk entry is missing"
                                    )
                                bulk_file.seek(position)
                                remaining = length
                                while remaining:
                                    if cancelled is not None and cancelled():
                                        raise ReadCancelled("Pak read cancelled")
                                    part = bulk_file.read(min(1024 * 1024, remaining))
                                    if not part:
                                        raise MalformedFormat(
                                            "truncated UE4 Opus bulk chunk"
                                        )
                                    audio_file.write(part)
                                    remaining -= len(part)
                    audio_file.seek(0)
                    reader = UE4OpusReader(
                        cast(BinaryIO, audio_file), total, cancelled=cancelled
                    )
                with closing(reader):
                    yield reader
            return
        if not isinstance(sound, PakSound):
            raise MalformedFormat("Pak sound has no archive entry")
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as staged:
            if sound.entry.size > 8 * 1024 * 1024:
                require_temporary_space(sound.entry.size)
            with temporary_writes():
                copy_pak_entry(
                    source,
                    sound.directory,
                    sound.entry,
                    staged.write,
                    archive_key=archive_key,
                    cancelled=cancelled,
                )
                staged.seek(0)
            head = staged.read(max_head)
            fmt = claim(formats, sound.key, head)
            if fmt is None or fmt.sounds is not None:
                raise UnsupportedFormat(
                    "Pak entry no longer identifies supported audio"
                )
            staged.seek(0)
            try:
                reader = fmt.open(
                    cast(BinaryIO, staged), sound.entry.size, cancelled=cancelled
                )
            except DecoderUnavailable as error:
                raise UnsupportedFormat(str(error)) from error
            with closing(reader):
                yield reader

    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> int:
        del volumes
        directory = read_directory(
            stream, size, archive_key=archive_key, cancelled=cancelled
        )
        verified_entry_key = False
        if (
            archive_key is not None
            and not directory.footer.encrypted_index
            and any(entry.encrypted for entry in directory.entries)
        ):
            verified_entry_key = _verify_directory_key(
                stream, directory, archive_key, formats, cancelled=cancelled
            )
        by_path = {item.path: item for item in directory.entries}
        for entry in sorted(
            directory.entries, key=lambda item: item.size, reverse=True
        ):
            if entry.size <= ARCHIVE_MINIMUM_ENTRY_BYTES:
                return 0
            if cancelled is not None and cancelled():
                raise ReadCancelled("Pak read cancelled")
            if entry.encrypted and not directory.footer.encrypted_index:
                if archive_key is None or not verified_entry_key:
                    continue
            try:
                uexp_pair = (
                    suffix(entry.path) == ".uexp"
                    and entry.path[:-5] + ".uasset" in by_path
                    and sead is not None
                )
                head = read_head(
                    stream,
                    directory,
                    entry,
                    max(max_head, EMBEDDED_UEXP_PROBE_BYTES) if uexp_pair else max_head,
                    archive_key=archive_key,
                    cancelled=cancelled,
                )
            except MalformedFormat, UnsupportedFormat:
                continue
            if uexp_pair and find_embedded_bank(head, entry.size) is not None:
                if entry.size <= limits.max_bank_bytes:
                    return entry.size
                continue
            fmt = claim(formats, entry.path, head)
            if fmt is None or nested_archive(entry.path, head):
                continue
            limit = (
                limits.max_bank_bytes
                if fmt.max_entry_bytes is None
                else fmt.max_entry_bytes
            )
            if entry.size <= (
                limit if fmt.sounds is not None else limits.max_sound_bytes
            ):
                return entry.size
        return 0

    def reusable(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> bool:
        del volumes
        footer = read_footer(stream, size)
        if footer.encrypted_index and archive_key is None:
            return False
        try:
            directory = read_directory(
                stream, size, archive_key=archive_key, cancelled=cancelled
            )
        except IncorrectKey:
            return False
        if footer.encrypted_index:
            return True
        if not any(entry.encrypted for entry in directory.entries):
            return True
        if archive_key is None:
            return False
        return _verify_directory_key(
            stream, directory, archive_key, formats, cancelled=cancelled
        )

    return AudioFormat(
        "pak",
        frozenset({".pak"}),
        0,
        lambda _head: False,
        unsupported_open,
        sounds=listing,
        open_sound=open_sound,
        copy_entry=copy_entry,
        minimum_temporary=minimum_temporary,
        tail_size=205,
        matches_tail=matches_tail,
        reusable=reusable,
    )
