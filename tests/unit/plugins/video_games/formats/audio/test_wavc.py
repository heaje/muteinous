"""Synthetic WAVC format registration contracts."""

from muteinous.plugins.video_games.formats.audio.wavc import WAVC_FORMAT, WAVCReader


def test_wavc_registration_and_open_contract() -> None:
    assert WAVC_FORMAT.id == "wavc"
    assert WAVC_FORMAT.suffixes == frozenset({".wavc"})
    assert WAVC_FORMAT.head_size == 4
    assert WAVC_FORMAT.matches_head(b"WAVCrest")
    assert not WAVC_FORMAT.matches_head(b"NOPE")
    assert WAVC_FORMAT.open is WAVCReader
