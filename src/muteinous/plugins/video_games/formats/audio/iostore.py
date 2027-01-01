"""Audio discovery and verified block reading for Unreal IoStore containers."""

from __future__ import annotations

import hashlib
import re
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, field, replace
from typing import BinaryIO, cast

from blake3 import blake3
from Crypto.Cipher import AES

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
    Extent,
    OpenVolume,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.containers import VerifiedBlockMismatch
from muteinous.plugins.video_games.formats.audio.cooked import BinkaReader
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedSound,
    bounded_slice,
    copied_entry,
    reject_identity_conflicts,
)
from muteinous.plugins.video_games.formats.audio.sead import find_embedded_bank
from muteinous.plugins.video_games.formats.containers.compression import decode_block
from muteinous.plugins.video_games.formats.containers.cooked import (
    MAX_PACKAGE_BYTES,
    parse_package,
    parse_soundwave,
)
from muteinous.plugins.video_games.formats.containers.iostore import (
    MAGIC,
    IoStoreBlock,
    IoStoreChunk,
    IoStoreDirectory,
    is_encrypted,
    max_chunk_size,
    read_directory,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    IncorrectKey,
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

EMBEDDED_UASSET_PROBE_BYTES = 64 * 1024
SPOOL_MAX_SIZE = 8 * 1024 * 1024


def _align16(size: int) -> int:
    return (size + AES.block_size - 1) & ~(AES.block_size - 1)


def _on_disk_block_size(compressed_size: int, encrypted: bool) -> int:
    return _align16(compressed_size) if encrypted else compressed_size


def _decrypt_block(data: bytes, key: ArchiveKey, size: int) -> bytes:
    return AES.new(key.value, AES.MODE_ECB).decrypt(data)[:size]


@dataclass(frozen=True, slots=True)
class IoStoreSound(Sound):
    chunk: IoStoreChunk = field(kw_only=True)
    blocks: tuple[tuple[int, int, int, str], ...] = field(kw_only=True)
    skip: int = field(kw_only=True)
    encrypted: bool = field(kw_only=True, default=False)


@dataclass(frozen=True, slots=True)
class CookedIoStoreSound(Sound):
    package: IoStoreSound = field(kw_only=True)
    bulk: IoStoreSound = field(kw_only=True)


def _chunk_layout(
    directory: IoStoreDirectory, chunk: IoStoreChunk
) -> tuple[int, tuple[tuple[int, IoStoreBlock], ...], int]:
    if chunk.size <= 0:
        return 0, (), 0
    first = chunk.offset // directory.block_size
    last = (chunk.offset + chunk.size - 1) // directory.block_size
    if last >= directory.block_count:
        raise MalformedFormat("IoStore chunk references a missing block")
    blocks: list[tuple[int, IoStoreBlock]] = []
    partition: int | None = None
    previous_end = -1
    stored_sum = 0
    for index in range(first, last + 1):
        block = directory.block(index)
        if partition is None:
            partition = block.partition
        elif block.partition != partition:
            raise UnsupportedFormat("IoStore chunk spans data partitions")
        if block.disk_offset < previous_end:
            raise MalformedFormat("IoStore blocks overlap or are unordered")
        disk_size = _on_disk_block_size(block.compressed_size, directory.encrypted)
        previous_end = block.disk_offset + disk_size
        stored_sum += disk_size
        blocks.append((index, block))
    first_offset = blocks[0][1].disk_offset
    span = previous_end - first_offset
    if span > stored_sum + len(blocks) * 16:
        raise MalformedFormat("IoStore block span contains excessive padding")
    return partition or 0, tuple(blocks), first_offset


def _decoded(
    source: BinaryIO,
    sound: IoStoreSound,
    *,
    cancelled: Callable[[], bool] | None,
    decoded_blocks: dict[int, bytes] | None = None,
    archive_key: ArchiveKey | None = None,
) -> Iterator[bytes]:
    for position, (relative, compressed, uncompressed, method) in enumerate(
        sound.blocks
    ):
        if cancelled is not None and cancelled():
            raise ReadCancelled("IoStore read cancelled")
        output = decoded_blocks.get(position) if decoded_blocks is not None else None
        if output is None:
            source.seek(relative)
            disk_size = _on_disk_block_size(compressed, sound.encrypted)
            data = source.read(disk_size)
            if len(data) != disk_size:
                raise MalformedFormat("truncated IoStore block")
            if sound.encrypted:
                if archive_key is None:
                    raise KeyRequired("Encrypted IoStore sound requires a key")
                data = _decrypt_block(data, archive_key, compressed)
            if not method:
                output = data
            else:
                output = decode_block(method, data, uncompressed)
        if len(output) != uncompressed:
            raise MalformedFormat("decoded IoStore block length mismatch")
        yield output


def _read_head(
    source: BinaryIO,
    blocks: tuple[tuple[int, int, int, str], ...],
    start: int,
    source_size: int,
    skip: int,
    maximum: int,
    logical_size: int,
    *,
    cancelled: Callable[[], bool] | None,
    decoded_blocks: dict[int, bytes] | None = None,
    archive_key: ArchiveKey | None = None,
    encrypted: bool = False,
) -> bytes:
    parts: list[bytes] = []
    head_size = 0
    maximum = min(maximum, logical_size)
    logical_at = 0
    for position, (relative, compressed, uncompressed, method) in enumerate(blocks):
        if head_size >= maximum:
            break
        if cancelled is not None and cancelled():
            raise ReadCancelled("IoStore read cancelled")
        disk_size = _on_disk_block_size(compressed, encrypted)
        if start + relative + disk_size > source_size:
            raise MalformedFormat("IoStore extent exceeds data volume")
        source.seek(start + relative)
        stored = source.read(disk_size)
        if len(stored) != disk_size:
            raise MalformedFormat("truncated IoStore block")
        if encrypted:
            if archive_key is None:
                raise KeyRequired("Encrypted IoStore sound requires a key")
            stored = _decrypt_block(stored, archive_key, compressed)
        needed = maximum + skip - logical_at
        if needed <= 0:
            break
        if not method:
            decoded = stored
        elif method in {"Oodle", "LZ4"}:
            output = decode_block(method, stored, uncompressed, uncompressed)
            if (
                uncompressed > 0
                and len(output) == uncompressed
                and decoded_blocks is not None
            ):
                decoded_blocks[position] = output
            decoded = output[:needed]
        else:
            decoded = decode_block(
                method, stored, uncompressed, min(needed, uncompressed)
            )
        begin = max(0, skip - logical_at)
        part = decoded[begin : begin + maximum - head_size]
        parts.append(part)
        head_size += len(part)
        logical_at += uncompressed
    return b"".join(parts)


def _copy_verified(
    source: BinaryIO,
    sound: IoStoreSound,
    write: Callable[[bytes], object],
    *,
    cancelled: Callable[[], bool] | None,
    check_temporary_space: bool = True,
    decoded_blocks: dict[int, bytes] | None = None,
    archive_key: ArchiveKey | None = None,
) -> None:
    if check_temporary_space:
        require_temporary_space(sound.size)
    sha = hashlib.sha1()
    blake = blake3()
    total = 0
    copied = 0
    for block in _decoded(
        source,
        sound,
        cancelled=cancelled,
        decoded_blocks=decoded_blocks,
        archive_key=archive_key,
    ):
        left = max(0, sound.skip - total)
        right = min(len(block), sound.skip + sound.size - total)
        if right > left:
            chunk = block[left:right]
            write(chunk)
            copied += len(chunk)
            sha.update(chunk)
            blake.update(chunk)
        total += len(block)
    if copied != sound.size:
        raise MalformedFormat("decoded IoStore chunk length mismatch")
    if (
        sha.digest()[:20] != sound.chunk.digest
        and blake.digest()[:20] != sound.chunk.digest
    ):
        raise MalformedFormat("IoStore chunk hash mismatch")


def _verify_iostore_directory_key(
    stream: BinaryIO,
    directory: IoStoreDirectory,
    archive_key: ArchiveKey,
    volumes: OpenVolume | None,
    *,
    cancelled: Callable[[], bool] | None,
) -> bool:
    candidates = sorted(
        (chunk for chunk in directory.chunks if chunk.size >= 16),
        key=lambda chunk: chunk.size,
    )
    if not candidates:
        raise UnsupportedFormat(
            "IoStore key cannot be verified: all listed chunks are too small"
        )
    if volumes is None:
        raise OSError("IoStore data volume is unavailable for key verification")
    attempts = 0
    unavailable: Exception | None = None
    decoder_error: UnsupportedFormat | None = None
    unavailable_methods: set[str] = set()
    for chunk in candidates:
        if attempts >= 32:
            break
        if cancelled is not None and cancelled():
            raise ReadCancelled("IoStore read cancelled")
        try:
            partition, selected, start = _chunk_layout(directory, chunk)
        except MalformedFormat:
            continue
        try:
            last_block = selected[-1][1]
            span = (
                last_block.disk_offset
                + _on_disk_block_size(last_block.compressed_size, directory.encrypted)
                - start
            )
            sound = IoStoreSound(
                chunk.path,
                0,
                chunk.size,
                chunk=chunk,
                blocks=tuple(
                    (
                        block.disk_offset - start,
                        block.compressed_size,
                        block.uncompressed_size,
                        block.method,
                    )
                    for _index, block in selected
                ),
                skip=chunk.offset % directory.block_size,
                encrypted=True,
            )
            if any(method in unavailable_methods for *_rest, method in sound.blocks):
                continue
            with volumes(partition) as (source, _source_size):
                try:
                    _copy_verified(
                        bounded_slice(source, start, span, _source_size),
                        sound,
                        lambda _data: None,
                        cancelled=cancelled,
                        check_temporary_space=False,
                        archive_key=archive_key,
                    )
                except UnsupportedFormat as error:
                    decoder_error = error
                    unavailable_methods.update(
                        method for *_rest, method in sound.blocks if method
                    )
                    continue
                except MalformedFormat:
                    attempts += 1
                    continue
                return True
        except UnstableSourceError:
            raise
        except ReadCancelled:
            raise
        except OSError as error:
            unavailable = error
            continue
        except UnsupportedFormat as error:
            decoder_error = error
            continue
    if attempts:
        raise IncorrectKey("IoStore key is incorrect or encryption is unverifiable")
    if decoder_error is not None:
        raise UnsupportedFormat(
            f"IoStore key could not be verified: {decoder_error}"
        ) from decoder_error
    if unavailable is not None:
        raise unavailable
    raise UnsupportedFormat(
        "IoStore key cannot be verified: no supported chunk could be decoded"
    )


def check_iostore_key(
    stream: BinaryIO,
    size: int,
    archive_key: ArchiveKey,
    volumes: OpenVolume,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    """Return true only when a chunk hash proves the supplied IoStore key."""
    try:
        directory = read_directory(
            stream, size, cancelled=cancelled, archive_key=archive_key
        )
        if not directory.encrypted or not directory.chunks:
            return False
        return _verify_iostore_directory_key(
            stream, directory, archive_key, volumes, cancelled=cancelled
        )
    except IncorrectKey, UnsupportedFormat, OSError, MalformedFormat:
        return False


def iostore_format(
    inner: Sequence[AudioFormat],
    limits: AudioLimits = DEFAULT_LIMITS,
    *,
    archive_key: ArchiveKey | None = None,
) -> AudioFormat:
    formats = tuple(inner)
    max_head = max((fmt.head_size for fmt in formats), default=0)
    sead = next((fmt for fmt in formats if fmt.id == "sead"), None)
    inner_suffixes = frozenset(ext for fmt in formats for ext in fmt.suffixes)

    def report(
        name: str,
        error: Exception,
        problems: list[SoundProblem],
        summary: list[Exception],
    ) -> None:
        if suffix(name) in inner_suffixes or suffix(name) in {".pak", ".vpk", ".zip"}:
            problems.append(SoundProblem(name, error))
        else:
            summary.append(error)

    def listing(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> SoundListing:
        directory = read_directory(
            stream, size, cancelled=cancelled, archive_key=archive_key
        )
        if directory.encrypted and directory.chunks:
            if archive_key is None:
                raise KeyRequired("Encrypted IoStore container requires a key")
            _verify_iostore_directory_key(
                stream, directory, archive_key, volumes, cancelled=cancelled
            )
        sounds: list[Sound] = []
        soundless: list[Sound] = []
        problems: list[SoundProblem] = []
        summary: list[Exception] = []
        bank_names: set[str] = set()
        total = 0
        layouts: dict[int, tuple[int, tuple[tuple[int, IoStoreBlock], ...], int]] = {}
        entries_by_path = {entry.path.casefold(): entry for entry in directory.chunks}

        def add_entry(
            entry: IoStoreChunk,
            selected: tuple[tuple[int, IoStoreBlock], ...],
            start: int,
            partition: int,
            opened: tuple[BinaryIO, int] | None,
            open_error: Exception | None,
        ) -> None:
            nonlocal total
            try:
                if entry.error is not None:
                    report(entry.path, entry.error, problems, summary)
                    return
                if entry.size == 0:
                    if suffix(entry.path) in inner_suffixes:
                        report(
                            entry.path,
                            MalformedFormat("claimed IoStore chunk is empty"),
                            problems,
                            summary,
                        )
                    return
                last = selected[-1][1]
                span_end = last.disk_offset + (
                    _on_disk_block_size(last.compressed_size, directory.encrypted)
                )
                span = span_end - start
                sound_blocks = tuple(
                    (
                        block.disk_offset - start,
                        block.compressed_size,
                        block.uncompressed_size,
                        block.method,
                    )
                    for _index, block in selected
                )
                sound = IoStoreSound(
                    entry.path,
                    0,
                    entry.size,
                    extents=(Extent(partition, start, span),),
                    chunk=entry,
                    blocks=sound_blocks,
                    skip=entry.offset % directory.block_size,
                    encrypted=directory.encrypted,
                )
                head = b""
                decoded_blocks: dict[int, bytes] = {}
                if opened is None:
                    read_error = open_error or MalformedFormat(
                        "IoStore volume is unavailable"
                    )
                else:
                    source, source_size = opened
                    read_error = None
                    try:
                        head = _read_head(
                            source,
                            sound_blocks,
                            start,
                            source_size,
                            sound.skip,
                            max(max_head, EMBEDDED_UASSET_PROBE_BYTES)
                            if suffix(entry.path) == ".uasset" and sead is not None
                            else max_head,
                            sound.size,
                            cancelled=cancelled,
                            decoded_blocks=decoded_blocks,
                            archive_key=archive_key,
                            encrypted=directory.encrypted,
                        )
                    except MalformedFormat as error:
                        read_error = error
                if nested_archive(entry.path, head[:max_head]):
                    report(
                        entry.path,
                        UnsupportedFormat("Nested archives are unsupported in IoStore"),
                        problems,
                        summary,
                    )
                    return
                embedded_bank = (
                    find_embedded_bank(
                        head,
                        entry.size,
                        cooked_tag=False,
                    )
                    if suffix(entry.path) == ".uasset" and sead is not None
                    else None
                )
                fmt = (
                    sead
                    if embedded_bank is not None
                    else claim(formats, entry.path, head[:max_head])
                )
                if fmt is None:
                    if (
                        suffix(entry.path) == ".uasset"
                        and entry.size <= MAX_PACKAGE_BYTES
                    ):
                        bulk_path = (entry.path[:-7] + ".ubulk").casefold()
                        bulk_entry = entries_by_path.get(bulk_path)
                    else:
                        bulk_entry = None
                    if bulk_entry is not None:

                        def cooked_problem(error: Exception) -> None:
                            problems.append(SoundProblem(entry.path, error))

                        if opened is None:
                            if read_error is not None:
                                report(entry.path, read_error, problems, summary)
                            return
                        package_sound = IoStoreSound(
                            entry.path,
                            0,
                            entry.size,
                            extents=(Extent(partition, start, span),),
                            chunk=entry,
                            blocks=sound_blocks,
                            skip=entry.offset % directory.block_size,
                            encrypted=directory.encrypted,
                        )
                        package_data = bytearray()
                        try:
                            package_source = bounded_slice(
                                opened[0], start, span, opened[1]
                            )
                            _copy_verified(
                                package_source,
                                package_sound,
                                package_data.extend,
                                cancelled=cancelled,
                                check_temporary_space=False,
                                decoded_blocks=decoded_blocks,
                                archive_key=archive_key,
                            )
                        except (MalformedFormat, UnsupportedFormat, OSError) as error:
                            report(entry.path, error, problems, summary)
                            return
                        package = parse_package(
                            bytes(package_data), cancelled=cancelled
                        )
                        if package is None:
                            if read_error is not None:
                                report(entry.path, read_error, problems, summary)
                            return
                        try:
                            cooked = parse_soundwave(
                                bytes(package_data), package, cancelled=cancelled
                            )
                            layout = layouts.get(bulk_entry.index)
                            if layout is None or bulk_entry.error is not None:
                                raise MalformedFormat(
                                    "cooked SoundWave .ubulk chunk is unavailable"
                                )
                            if bulk_entry.size > limits.max_sound_bytes - entry.size:
                                raise UnsupportedFormat(
                                    "cooked SoundWave exceeds the sound size limit"
                                )
                            if (
                                total + entry.size + bulk_entry.size
                                > limits.max_archive_audio_bytes
                            ):
                                raise UnsupportedFormat(
                                    "IoStore audio exceeds the archive audio limit"
                                )
                            bulk_partition, bulk_selected, bulk_start = layout
                            if not bulk_selected:
                                raise MalformedFormat(
                                    "cooked SoundWave bulk chunk is empty"
                                )
                            bulk_end = bulk_selected[-1][1].disk_offset + (
                                _on_disk_block_size(
                                    bulk_selected[-1][1].compressed_size,
                                    directory.encrypted,
                                )
                            )
                            bulk_span = bulk_end - bulk_start
                            bulk_blocks = tuple(
                                (
                                    block.disk_offset - bulk_start,
                                    block.compressed_size,
                                    block.uncompressed_size,
                                    block.method,
                                )
                                for _index, block in bulk_selected
                            )
                            bulk_sound = IoStoreSound(
                                bulk_entry.path,
                                0,
                                bulk_entry.size,
                                extents=(
                                    Extent(bulk_partition, bulk_start, bulk_span),
                                ),
                                chunk=bulk_entry,
                                blocks=bulk_blocks,
                                skip=bulk_entry.offset % directory.block_size,
                                encrypted=directory.encrypted,
                            )
                            if bulk_partition != partition:
                                raise UnsupportedFormat(
                                    "cooked SoundWave chunks span data partitions"
                                )
                            if cooked.bulk_size != bulk_entry.size:
                                raise MalformedFormat(
                                    "cooked audio record is corrupt or uses an unsupported layout"
                                )
                            bulk_offset = 0
                            for expected, length in cooked.bulk_offsets:
                                if expected != bulk_offset:
                                    raise MalformedFormat(
                                        "cooked audio record is corrupt or uses an unsupported layout"
                                    )
                                bulk_offset += length
                            if bulk_offset != bulk_entry.size:
                                raise MalformedFormat(
                                    "cooked audio record is corrupt or uses an unsupported layout"
                                )
                        except (MalformedFormat, UnsupportedFormat) as error:
                            cooked_problem(error)
                            return
                        total += entry.size + bulk_entry.size
                        sounds.append(
                            CookedIoStoreSound(
                                entry.path,
                                0,
                                entry.size + bulk_entry.size,
                                extents=(
                                    Extent(partition, start, span),
                                    Extent(partition, bulk_start, bulk_span),
                                ),
                                package=package_sound,
                                bulk=bulk_sound,
                            )
                        )
                    if read_error is not None:
                        report(entry.path, read_error, problems, summary)
                    return
                bank = fmt.sounds is not None
                if bank:
                    bank_names.add(entry.path)
                if read_error is not None:
                    report(entry.path, read_error, problems, summary)
                    return
                limit = (
                    limits.max_bank_bytes
                    if fmt.max_entry_bytes is None
                    else fmt.max_entry_bytes
                )
                maximum = limit if bank else limits.max_sound_bytes
                if entry.size > maximum:
                    report(
                        entry.path,
                        UnsupportedFormat(
                            f"IoStore entry exceeds the {describe_limit(maximum)} limit"
                        ),
                        problems,
                        summary,
                    )
                    return
                total += entry.size
                if total > limits.max_archive_audio_bytes:
                    report(
                        entry.path,
                        UnsupportedFormat(
                            f"IoStore audio exceeds the {describe_limit(limits.max_archive_audio_bytes)} limit"
                        ),
                        problems,
                        summary,
                    )
                    return
                if not bank:
                    sounds.append(sound)
                    return
                assert opened is not None
                try:
                    span_source = bounded_slice(opened[0], start, span, opened[1])
                    with ExitStack() as stack:
                        staged: BinaryIO
                        if embedded_bank is not None:
                            stack.enter_context(temporary_writes())
                            staged = cast(
                                BinaryIO,
                                stack.enter_context(
                                    tempfile.SpooledTemporaryFile(
                                        max_size=SPOOL_MAX_SIZE
                                    )
                                ),
                            )
                            _copy_verified(
                                span_source,
                                sound,
                                staged.write,
                                cancelled=cancelled,
                                check_temporary_space=entry.size > SPOOL_MAX_SIZE,
                                decoded_blocks=decoded_blocks,
                                archive_key=archive_key,
                            )
                        else:
                            staged = stack.enter_context(
                                copied_entry(
                                    copy_entry,
                                    span_source,
                                    sound,
                                    cancelled=cancelled,
                                )
                            )
                        staged.seek(0, 2)
                        staged_size = staged.tell()
                        staged.seek(0)
                        if embedded_bank is not None:
                            bank_offset, bank_size = embedded_bank
                            bank_source = bounded_slice(
                                staged, bank_offset, bank_size, entry.size
                            )
                        else:
                            bank_size = staged_size
                            bank_source = staged
                        bank_listing = fmt.sounds(
                            bank_source, bank_size, cancelled=cancelled
                        )  # type: ignore[misc]
                        inner_sounds = bank_listing.sounds
                        inner_problems = bank_listing.problems
                        release = bank_listing.release
                        if release is not None:
                            release()
                except UnstableSourceError, VerifiedBlockMismatch, ReadCancelled:
                    raise
                except (MalformedFormat, UnsupportedFormat, OSError) as error:
                    problems.append(SoundProblem(entry.path, error))
                    return
                problems.extend(
                    SoundProblem(f"{entry.path}::{item.key}", item.error)
                    for item in inner_problems
                )
                sounds.extend(
                    EmbeddedSound(
                        f"{entry.path}::{item.key}",
                        0,
                        entry.size,
                        item.prefetch,
                        sound.extents,
                        format=fmt,
                        inner=(
                            replace(item, offset=item.offset + embedded_bank[0])
                            if embedded_bank is not None
                            else item
                        ),
                        entry=sound,
                        release=release,
                    )
                    for item in inner_sounds
                )
                if not inner_sounds:
                    soundless.append(sound)
            except (MalformedFormat, UnsupportedFormat) as error:
                report(entry.path, error, problems, summary)
            except UnstableSourceError:
                raise
            except OSError as error:
                report(entry.path, error, problems, summary)

        groups: dict[
            int, list[tuple[IoStoreChunk, tuple[tuple[int, IoStoreBlock], ...], int]]
        ] = {}
        for entry in directory.chunks:
            if entry.error is not None:
                report(entry.path, entry.error, problems, summary)
                continue
            try:
                partition, selected, start = _chunk_layout(directory, entry)
            except (MalformedFormat, UnsupportedFormat) as error:
                report(entry.path, error, problems, summary)
                continue
            groups.setdefault(partition, []).append((entry, selected, start))
        for partition, entries in groups.items():
            for entry, selected, start in entries:
                layouts[entry.index] = (partition, selected, start)
        for partition, entries in groups.items():
            if cancelled is not None and cancelled():
                raise ReadCancelled("IoStore read cancelled")
            if volumes is None:
                for entry, selected, start in entries:
                    add_entry(
                        entry,
                        selected,
                        start,
                        partition,
                        None,
                        MalformedFormat("IoStore volume reader is unavailable"),
                    )
                continue
            try:
                with volumes(partition) as opened:
                    for entry, selected, start in entries:
                        add_entry(entry, selected, start, partition, opened, None)
            except UnstableSourceError:
                raise
            except (OSError, MalformedFormat) as error:
                for entry, selected, start in entries:
                    add_entry(entry, selected, start, partition, None, error)

        if summary:
            kind = (
                UnsupportedFormat
                if any(isinstance(x, UnsupportedFormat) for x in summary)
                else MalformedFormat
            )
            problems.append(
                SoundProblem(
                    "",
                    kind(
                        f"{len(summary)} unclaimed IoStore entries had read errors; "
                        f"first: {summary[0]}"
                    ),
                )
            )
        sounds, conflicts = reject_identity_conflicts(sounds, bank_names)
        problems.extend(conflicts)
        return SoundListing(tuple(sounds), tuple(problems), soundless=tuple(soundless))

    def unsupported_open(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("IoStore sounds must be opened individually")

    def copy_entry(
        source: BinaryIO,
        entry_sound: Sound,
        write: Callable[[bytes], object],
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        if not isinstance(entry_sound, IoStoreSound):
            raise MalformedFormat("IoStore sound has no chunk")
        with temporary_writes():
            _copy_verified(
                source, entry_sound, write, cancelled=cancelled, archive_key=archive_key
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
                "Embedded IoStore bank sounds require staged bank reading"
            )
        if isinstance(sound, CookedIoStoreSound):
            with tempfile.SpooledTemporaryFile(max_size=SPOOL_MAX_SIZE) as staged:
                package_span = sound.package.extents[0].size
                bulk_span = sound.bulk.extents[0].size
                total_span = package_span + bulk_span
                package_source = bounded_slice(source, 0, package_span, total_span)
                package_data = bytearray()
                _copy_verified(
                    package_source,
                    sound.package,
                    package_data.extend,
                    cancelled=cancelled,
                    archive_key=archive_key,
                )
                package = parse_package(bytes(package_data), cancelled=cancelled)
                if package is None:
                    raise MalformedFormat("cooked SoundWave package changed")
                cooked = parse_soundwave(
                    bytes(package_data), package, cancelled=cancelled
                )
                require_temporary_space(cooked.bulk_size + len(cooked.inline))
                staged.write(cooked.inline)
                bulk_source = bounded_slice(source, package_span, bulk_span, total_span)
                with temporary_writes():
                    _copy_verified(
                        bulk_source,
                        sound.bulk,
                        staged.write,
                        cancelled=cancelled,
                        archive_key=archive_key,
                    )
                staged_size = staged.tell()
                staged.seek(0)
                with closing(
                    cast(
                        AudioReader,
                        BinkaReader(
                            cast(BinaryIO, staged), staged_size, cancelled=cancelled
                        ),
                    )
                ) as reader:
                    yield reader
            return
        if not isinstance(sound, IoStoreSound):
            raise MalformedFormat("IoStore sound has no chunk")
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as staged:
            with temporary_writes():
                _copy_verified(
                    source,
                    sound,
                    staged.write,
                    cancelled=cancelled,
                    archive_key=archive_key,
                )
            staged.seek(0)
            head = staged.read(max_head)
            fmt = claim(formats, sound.key, head)
            if fmt is None or fmt.sounds is not None:
                raise UnsupportedFormat(
                    "IoStore entry no longer identifies supported audio"
                )
            staged.seek(0)
            try:
                reader = fmt.open(
                    cast(BinaryIO, staged), sound.size, cancelled=cancelled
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
        if (
            max_chunk_size(stream, size, cancelled=cancelled)
            <= ARCHIVE_MINIMUM_ENTRY_BYTES
        ):
            return 0
        directory = read_directory(
            stream, size, cancelled=cancelled, archive_key=archive_key
        )
        entries = sorted(
            (entry for entry in directory.chunks if entry.error is None),
            key=lambda entry: entry.size,
            reverse=True,
        )
        for entry in entries:
            if entry.size <= ARCHIVE_MINIMUM_ENTRY_BYTES:
                return 0
            if cancelled is not None and cancelled():
                raise ReadCancelled("IoStore read cancelled")
            try:
                partition, selected, start = _chunk_layout(directory, entry)
                opened_context = volumes(partition) if volumes is not None else None
                if opened_context is None:
                    continue
                with opened_context as opened:
                    source, source_size = opened
                    skip = entry.offset % directory.block_size
                    sound_blocks = tuple(
                        (
                            block.disk_offset - start,
                            block.compressed_size,
                            block.uncompressed_size,
                            block.method,
                        )
                        for _index, block in selected
                    )
                    head = _read_head(
                        source,
                        sound_blocks,
                        start,
                        source_size,
                        skip,
                        max(max_head, EMBEDDED_UASSET_PROBE_BYTES)
                        if suffix(entry.path) == ".uasset" and sead is not None
                        else max_head,
                        entry.size,
                        cancelled=cancelled,
                        archive_key=archive_key,
                        encrypted=directory.encrypted,
                    )
                    if suffix(entry.path) == ".uasset" and sead is not None:
                        if (
                            find_embedded_bank(
                                head,
                                entry.size,
                                cooked_tag=False,
                            )
                            is not None
                            and entry.size <= limits.max_bank_bytes
                        ):
                            return entry.size
                    fmt = claim(formats, entry.path, head[:max_head])
                    if fmt is None or nested_archive(entry.path, head[:max_head]):
                        continue
                    limit = (
                        limits.max_bank_bytes
                        if fmt.max_entry_bytes is None
                        else fmt.max_entry_bytes
                    )
                    maximum = (
                        limit if fmt.sounds is not None else limits.max_sound_bytes
                    )
                    if entry.size <= maximum:
                        return entry.size
            except MalformedFormat, UnsupportedFormat, OSError:
                continue
        return 0

    def volume_name(filename: str, index: int) -> str:
        stem = filename[:-5] if filename.casefold().endswith(".utoc") else filename
        return f"{stem}.ucas" if index == 0 else f"{stem}_s{index}.ucas"

    def volume_owner(filename: str) -> tuple[str, ...]:
        lower = filename.casefold()
        if not lower.endswith(".ucas"):
            return ()
        stem = filename[:-5]
        match = re.fullmatch(r"(.+)_s(\d+)", stem, re.IGNORECASE)
        if match:
            return (f"{match.group(1)}.utoc", f"{stem}.utoc")
        return (f"{stem}.utoc",)

    def reusable(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> bool:
        encrypted = is_encrypted(stream, size, cancelled=cancelled)
        if not encrypted:
            return True
        if archive_key is None or volumes is None:
            return False
        return check_iostore_key(
            stream, size, archive_key, volumes, cancelled=cancelled
        )

    def matches(head: bytes) -> bool:
        return head.startswith(MAGIC)

    return AudioFormat(
        "iostore",
        frozenset({".utoc"}),
        16,
        matches,
        unsupported_open,
        sounds=listing,
        open_sound=open_sound,
        copy_entry=copy_entry,
        minimum_temporary=minimum_temporary,
        volume_name=volume_name,
        volume_owner=volume_owner,
        reusable=reusable,
    )
