"""UnityFS AudioClip discovery backed by the staged FSB decoder."""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import BinaryIO, cast

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.fsb import fsb_size
from muteinous.plugins.video_games.formats.audio.staged import bank_stage
from muteinous.plugins.video_games.formats.containers.unity_bundle import (
    UnityBlockView,
    UnityBundle,
    UnityLayout,
)
from muteinous.plugins.video_games.formats.containers.unity_serialized import (
    UnityAudioClipLimitExceeded,
    objects,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_MAX_CLIPS_PER_BUNDLE = 200_000
MAX_AUDIOCLIP_OBJECT_BYTES = 64 * 1024
MAX_CLIP_STRING_BYTES = 64 * 1024
SERIALIZED_FILE_NODE_FLAG = 4


@dataclass(frozen=True, slots=True)
class UnitySound(Sound):
    layout: UnityLayout = dataclass_field(kw_only=True)


def _clip(data: bytes, endian: str) -> tuple[str, str, int, int]:
    if len(data) > MAX_AUDIOCLIP_OBJECT_BYTES:
        raise UnsupportedFormat("Unity AudioClip object exceeds 64 KiB")
    position = 0

    def take(size: int) -> bytes:
        nonlocal position
        if size < 0 or size > len(data) - position:
            raise MalformedFormat("truncated Unity AudioClip")
        result = data[position : position + size]
        position += size
        return result

    def number(fmt: str) -> int | float:
        return cast(
            int | float, struct.unpack(endian + fmt, take(struct.calcsize(fmt)))[0]
        )

    def string() -> str:
        nonlocal position
        length = int(number("i"))
        if length < 0 or length > MAX_CLIP_STRING_BYTES:
            raise MalformedFormat("invalid Unity AudioClip string length")
        try:
            value = take(length).decode("utf-8")
        except UnicodeDecodeError as error:
            raise MalformedFormat("invalid Unity AudioClip UTF-8") from error
        position = (position + 3) & ~3
        if position > len(data):
            raise MalformedFormat("invalid Unity AudioClip alignment")
        return value

    name = string()
    for fmt in ("i", "i", "i", "i", "f"):
        number(fmt)
    take(2)
    position = (position + 3) & ~3
    number("i")
    take(3)
    position = (position + 3) & ~3
    source = string()
    offset, size = int(number("Q")), int(number("Q"))
    number("i")
    if position != len(data):
        raise UnsupportedFormat("unsupported Unity AudioClip layout")
    return name, source, offset, size


def unity_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    def collect(
        bundle: UnityBundle, cancelled: Callable[[], bool] | None
    ) -> SoundListing:
        nodes = bundle.nodes
        available = [node for node in nodes if not node[2] & SERIALIZED_FILE_NODE_FLAG]
        nodes_by_name = {node[3]: node for node in available}
        tails: dict[str, list[tuple[int, int, int, str]]] = {}
        for node in available:
            tails.setdefault(node[3].rsplit("/", 1)[-1], []).append(node)
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        clip_count = 0
        for serialized in (
            node for node in nodes if node[2] & SERIALIZED_FILE_NODE_FLAG
        ):
            node_start, node_size, _, node_name = serialized
            try:
                file_stream = cast(BinaryIO, bundle.view(node_start, node_size))
                endian, records = objects(file_stream, node_size, cancelled)
            except UnityAudioClipLimitExceeded:
                raise
            except (MalformedFormat, UnsupportedFormat) as error:
                problems.append(SoundProblem(node_name, error))
                continue
            for path_id, obj_offset, obj_size in records:
                if cancelled is not None and cancelled():
                    raise ReadCancelled("Unity clip listing cancelled")
                clip_count += 1
                if clip_count > _MAX_CLIPS_PER_BUNDLE:
                    raise UnityAudioClipLimitExceeded(
                        "Unity AudioClip count exceeds bundle limit"
                    )
                key = f"{node_name}/{path_id}"
                try:
                    if obj_size > MAX_AUDIOCLIP_OBJECT_BYTES:
                        raise UnsupportedFormat("Unity AudioClip object exceeds 64 KiB")
                    file_stream.seek(obj_offset)
                    _, source_name, data_offset, data_size = _clip(
                        file_stream.read(obj_size), endian
                    )
                    if not source_name or not data_size:
                        raise UnsupportedFormat(
                            "Unity AudioClip has no streamed audio data"
                        )
                    source_node: tuple[int, int, int, str] | None
                    if source_name.startswith("archive:/"):
                        candidates = tails.get(source_name.rsplit("/", 1)[-1], [])
                        if len(candidates) != 1:
                            raise UnsupportedFormat(
                                "Unity AudioClip data is outside the bundle"
                            )
                        source_node = candidates[0]
                    else:
                        source_node = nodes_by_name.get(source_name)
                        if source_node is None:
                            continue
                    if source_node is None:
                        continue
                    if data_offset + data_size > source_node[1]:
                        raise MalformedFormat(
                            "Unity AudioClip data exceeds resource node"
                        )
                    data_view = cast(
                        BinaryIO,
                        bundle.view(source_node[0] + data_offset, data_size),
                    )
                    if data_view.read(4) != b"FSB5":
                        raise UnsupportedFormat("Unity AudioClip data is not FSB5")
                    fsb_size(
                        data_view,
                        0,
                        data_size,
                        cancelled,
                        max_bytes=limits.max_bank_bytes,
                    )
                    sounds.append(
                        UnitySound(
                            key,
                            source_node[0] + data_offset,
                            data_size,
                            layout=bundle.layout,
                        )
                    )
                except (MalformedFormat, UnsupportedFormat) as error:
                    problems.append(SoundProblem(key, error))
        return SoundListing(tuple(sounds), tuple(problems), bundle.close)

    def listing(
        stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
    ) -> SoundListing:
        bundle = UnityBundle(stream, size, cancelled)
        try:
            return collect(bundle, cancelled)
        except BaseException:
            bundle.close()
            raise

    def sound_data(container: BinaryIO, sound: Sound) -> BinaryIO:
        if not isinstance(sound, UnitySound):
            raise MalformedFormat("Unity sound has no bundle layout")
        return cast(
            BinaryIO,
            UnityBlockView(
                container,
                sound.layout.blocks,
                sound.layout.starts,
                sound.offset,
                sound.size,
                sound.layout.lzma_store,
            ),
        )

    def unsupported_open(*_args: object, **_kwargs: object) -> object:
        raise UnsupportedFormat("Unity bundles do not have a whole-file reader")

    stage = bank_stage(".fsb", "unity", decoder, limits.max_bank_bytes)

    return AudioFormat(
        "unity",
        frozenset({".unity3d"}),
        8,
        lambda head: head.startswith((b"UnityFS\0", b"UnityWeb\0", b"UnityRaw\0")),
        unsupported_open,  # type: ignore[arg-type]
        "vgmstream-r2168",
        listing,
        stage=stage,
        sound_data=sound_data,
        max_entry_bytes=limits.max_bundle_bytes,
    )
