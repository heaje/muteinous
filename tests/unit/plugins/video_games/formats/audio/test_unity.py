from io import BytesIO

import pytest

from muteinous.plugins.video_games.formats.audio import unity as unity_format_module
from muteinous.plugins.video_games.formats.audio.unity import unity_format
from muteinous.plugins.video_games.formats.containers import (
    unity_bundle as unity_bundle_module,
)
from muteinous.plugins.video_games.formats.containers import (
    unity_serialized as unity_serialized_module,
)
from muteinous.plugins.video_games.formats.containers.unity_bundle import UnityBundle
from muteinous.plugins.video_games.formats.containers.unity_serialized import objects
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.audio_banks import fsb5, marker
from tests.support.unity import audio_clip, serialized_file, unity_bundle


def _bundle(
    *, source: str = "voice.resource", version: int = 21, type_tree: bool = False
) -> bytes:
    bank = fsb5(marker())
    clip = audio_clip(source, len(bank))
    serialized = serialized_file([(71, clip)], version=version, type_tree=type_tree)
    return unity_bundle(
        [("assets/main.assets", serialized, 4), ("voice.resource", bank, 0)],
        block_size=23,
        flags=0x200,
    )


@pytest.mark.portable
@pytest.mark.parametrize(
    ("version", "tree"),
    [(17, False), (17, True), (21, False), (21, True), (22, False), (22, True)],
)
def test_audio_clip_listed_across_compressed_padded_blocks(
    version: int, tree: bool
) -> None:
    raw = _bundle(version=version, type_tree=tree)
    listing = unity_format().sounds
    assert listing is not None
    result = listing(BytesIO(raw), len(raw))
    assert [sound.key for sound in result.sounds] == ["assets/main.assets/71"]
    assert not result.problems


@pytest.mark.parametrize("version", [21, 22])
def test_no_type_tree_has_multiple_types_and_objects(version: int) -> None:
    bank = fsb5(marker(["01000200"]))
    serialized = serialized_file(
        [(71, audio_clip("voice.resource", len(bank))), (72, b"x")],
        version=version,
        type_tree=False,
        extra_types=(1,),
        object_type_indexes=(0, 1),
    )
    raw = unity_bundle(
        [("main.assets", serialized, 4), ("voice.resource", bank, 0)],
        block_size=31,
    )
    listing = unity_format().sounds
    assert listing is not None
    result = listing(BytesIO(raw), len(raw))
    assert [item.key for item in result.sounds] == ["main.assets/71"]


def test_clips_after_leading_data_node_read_their_own_resource_bytes() -> None:
    first_bank = fsb5(marker(["01000200"]))
    second_bank = fsb5(marker(["02000300"]))
    first_assets = serialized_file(
        [(71, audio_clip("first.resource", len(first_bank)))]
    )
    second_assets = serialized_file(
        [(82, audio_clip("second.resource", len(second_bank)))]
    )
    raw = unity_bundle(
        [
            ("leading.resource", b"leading bytes", 0),
            ("first.assets", first_assets, 4),
            ("second.assets", second_assets, 4),
            ("first.resource", first_bank, 0),
            ("second.resource", second_bank, 0),
        ],
        block_size=19,
    )
    fmt = unity_format()
    assert fmt.sounds is not None and fmt.sound_data is not None
    listing = fmt.sounds(BytesIO(raw), len(raw))
    assert [sound.key for sound in listing.sounds] == [
        "first.assets/71",
        "second.assets/82",
    ]
    assert [fmt.sound_data(BytesIO(raw), sound).read() for sound in listing.sounds] == [
        first_bank,
        second_bank,
    ]


def test_relative_sibling_is_skipped_and_bad_clips_are_isolated() -> None:
    bank = fsb5(marker())
    objects = [
        (1, audio_clip("voice.resource", len(bank))),
        (2, audio_clip("sibling.resource", len(bank))),
        (3, audio_clip("archive:/outside/missing.resource", len(bank))),
        (4, audio_clip("voice.resource", len(bank), odd=True)),
        (5, audio_clip("voice.resource", len(bank))),
    ]
    serialized = serialized_file(objects)
    raw = unity_bundle(
        [
            ("a.assets", serialized, 4),
            ("voice.resource", bank, 0),
            ("bad.resource", b"nope", 0),
        ]
    )
    listing = unity_format().sounds
    assert listing is not None
    result = listing(BytesIO(raw), len(raw))
    assert [item.key for item in result.sounds] == ["a.assets/1", "a.assets/5"]
    assert {problem.key for problem in result.problems} == {"a.assets/3", "a.assets/4"}


def test_non_fsb_payload_and_unsupported_serialized_node_do_not_hide_valid_node() -> (
    None
):
    bank = fsb5(marker())
    good = serialized_file([(9, audio_clip("voice.resource", len(bank)))])
    invalid = bytearray(serialized_file([]))
    invalid[8:12] = (23).to_bytes(4, "big")
    raw = unity_bundle(
        [
            ("good.assets", good, 4),
            ("bad.assets", bytes(invalid), 4),
            ("voice.resource", bank, 0),
            ("video.resource", b"VIDEO", 0),
        ]
    )
    listing = unity_format().sounds
    assert listing is not None
    result = listing(BytesIO(raw), len(raw))
    assert [item.key for item in result.sounds] == ["good.assets/9"]
    assert len(result.problems) == 1 and result.problems[0].key == "bad.assets"
    non_fsb = unity_bundle(
        [
            ("main.assets", serialized_file([(4, audio_clip("video.resource", 5))]), 4),
            ("video.resource", b"VIDEO", 0),
        ]
    )
    malformed = listing(BytesIO(non_fsb), len(non_fsb))
    assert not malformed.sounds
    assert malformed.problems[0].key == "main.assets/4"


def test_bundle_lzma_and_encrypted_or_unknown_flags_are_refused() -> None:
    for raw in (
        unity_bundle([("x.resource", b"x", 0)], compression=1),
        unity_bundle([("x.resource", b"x", 0)], flags=0x100),
        unity_bundle([("x.resource", b"x", 0)], flags=0x200, revision="2019.4.14f1"),
    ):
        with pytest.raises(UnsupportedFormat):
            UnityBundle(BytesIO(raw), len(raw))


def test_block_count_limit_is_checked_before_block_table_materialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(unity_bundle_module, "_MAX_BLOCKS", 1)
    raw = unity_bundle([("a", b"abcdef", 0)], block_size=3)
    with pytest.raises(UnsupportedFormat, match="too many UnityFS blocks"):
        UnityBundle(BytesIO(raw), len(raw))


def test_serialized_reader_retains_only_bounded_audio_clips(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(unity_serialized_module, "_MAX_AUDIO_CLIPS", 1)
    serialized = serialized_file(
        [(71, audio_clip("voice.resource", 4)), (72, b"other")],
        extra_types=(1,),
        object_type_indexes=(0, 1),
    )
    _, records = objects(BytesIO(serialized), len(serialized))
    assert [record[0] for record in records] == [71]
    too_many = serialized_file(
        [(71, audio_clip("voice.resource", 4)), (72, audio_clip("voice.resource", 4))]
    )
    with pytest.raises(UnsupportedFormat, match="AudioClip count"):
        objects(BytesIO(too_many), len(too_many))


def test_bundle_clip_limit_refuses_listing_instead_of_accumulating_problems(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(unity_format_module, "_MAX_CLIPS_PER_BUNDLE", 1)
    bank = fsb5(marker(["01000200"]))
    serialized = serialized_file(
        [
            (71, audio_clip("voice.resource", len(bank))),
            (72, audio_clip("voice.resource", len(bank))),
        ]
    )
    raw = unity_bundle([("main.assets", serialized, 4), ("voice.resource", bank, 0)])
    listing = unity_format().sounds
    assert listing is not None
    with pytest.raises(UnsupportedFormat, match="bundle limit"):
        listing(BytesIO(raw), len(raw))


def test_unity_info_at_end_and_lz4hc_blocks() -> None:
    regular = unity_bundle(
        [("padded", b"padded data", 0)],
        compression=3,
        flags=0x200,
    )
    assert (
        UnityBundle(BytesIO(regular), len(regular)).view(0, 11).read() == b"padded data"
    )
    raw = unity_bundle(
        [("a", b"abcdef", 0), ("b", b"ghijkl", 0)],
        compression=3,
        block_size=3,
        info_at_end=True,
        flags=0x200,
    )
    bundle = UnityBundle(BytesIO(raw), len(raw))
    assert bundle.view(4, 6).read() == b"efghij"


def test_unity_6000_revision_uses_padded_data_start() -> None:
    raw = unity_bundle(
        [("resource", b"test bytes", 0)],
        revision="6000.0.1f1",
        flags=0x200,
    )
    assert UnityBundle(BytesIO(raw), len(raw)).view(0, 10).read() == b"test bytes"


def test_uncompressed_block_reads_only_the_requested_range() -> None:
    class Observed(BytesIO):
        requests: list[int]

        def __init__(self, data: bytes) -> None:
            super().__init__(data)
            self.requests = []

        def read(self, size: int | None = -1) -> bytes:
            self.requests.append(-1 if size is None else size)
            return super().read(size)

    payload = b"x" * (2 * 1024 * 1024)
    raw = unity_bundle([("large.resource", payload, 0)], compression=0)
    source = Observed(raw)
    bundle = UnityBundle(source, len(raw))
    assert bundle.view(100, 5).read() == b"x" * 5
    assert 5 in source.requests
    assert len(payload) not in source.requests


def test_truncated_and_mutated_bundles_raise_only_format_errors() -> None:
    raw = _bundle()
    truncated = [raw[:i] for i in (0, 1, 7, 25, len(raw) - 1)]
    for sample in truncated:
        with pytest.raises((MalformedFormat, UnsupportedFormat)):
            UnityBundle(BytesIO(sample), len(sample))

    mutated = []
    for position in (8, 24, len(raw) // 2, len(raw) - 2):
        changed = bytearray(raw)
        changed[position] ^= 0xFF
        mutated.append(bytes(changed))
    for sample in mutated:
        try:
            UnityBundle(BytesIO(sample), len(sample))
        except Exception as error:
            assert isinstance(error, (MalformedFormat, UnsupportedFormat))


def test_bundle_listing_cancellation() -> None:
    raw = unity_bundle(
        [(f"{index}.resource", bytes([index]), 0) for index in range(5)],
        block_size=1,
    )
    listing = unity_format().sounds
    assert listing is not None
    calls = 0

    def cancelled() -> bool:
        nonlocal calls
        calls += 1
        return calls > 2

    with pytest.raises(ReadCancelled):
        listing(BytesIO(raw), len(raw), cancelled=cancelled)
