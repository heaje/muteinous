import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from muteinous.plugins.video_games.vpk_mods import (
    VPKProblem,
    VPKRoute,
    check_vpk_routes,
)
from tests.support.vpk import build_vpk

pytestmark = pytest.mark.portable


def make_archive(path: Path, *, version: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(build_vpk("sound/vo/a.wav", b"x", version=version)[0])


def containing(path: Path, entry: str = "sound/vo/a.wav") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(build_vpk(entry, b"x")[0])


def routed_game(
    root: Path,
    search: str = '"game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"',
    *,
    version: int = 1,
) -> None:
    config(root / "modx", search)
    make_archive(root / "modx/modx_voice_dir.vpk", version=version)


def route(root: Path, *, managed: Callable[[str], bool] = lambda _r: False) -> VPKRoute:
    return check_vpk_routes(
        root, {"a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav")}, managed=managed
    )["a"]


def config(folder: Path, lines: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "gameinfo.txt").write_text(
        f'"GameInfo" {{ "FileSystem" {{ "SearchPaths" {{ {lines} }} }} }}',
        encoding="utf-8",
    )


def test_typical_custom_wildcard_route(tmp_path: Path) -> None:
    config(
        tmp_path / "modx",
        '"game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"',
    )
    make_archive(tmp_path / "modx/modx_voice_dir.vpk")
    assert check_vpk_routes(
        tmp_path, {"a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav")}
    ) == {"a": VPKRoute("modx/custom/muteinous/sound/vo/a.wav")}


def test_no_config_rewrites_and_unrelated_config_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "modx"
    folder.mkdir()
    (folder / "gameinfo.txt").write_text('"GameInfo" { "Other" "x" }')
    assert check_vpk_routes(
        tmp_path, {"a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav")}
    ) == {"a": VPKRoute()}


def test_config_that_does_not_reference_archive_is_unclear(tmp_path: Path) -> None:
    config(tmp_path / "modx", '"game" "modx/other.vpk"')
    assert (
        check_vpk_routes(
            tmp_path, {"a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav")}
        )["a"].problem
        == VPKProblem.LOAD_ORDER_UNCLEAR
    )


def test_gi_config_is_unclear(tmp_path: Path) -> None:
    folder = tmp_path / "modx"
    folder.mkdir()
    (folder / "gameinfo.gi").write_text("anything")
    make_archive(folder / "modx_voice_dir.vpk")
    assert (
        check_vpk_routes(
            tmp_path, {"a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav")}
        )["a"].problem
        == VPKProblem.LOAD_ORDER_UNCLEAR
    )


def test_conditional_reference_is_unclear(tmp_path: Path) -> None:
    config(
        tmp_path / "modx",
        '"game+mod" "modx/custom/*" [$X360] "game" "modx/modx_voice.vpk"',
    )
    make_archive(tmp_path / "modx/modx_voice_dir.vpk")
    assert (
        check_vpk_routes(
            tmp_path, {"a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav")}
        )["a"].problem
        == VPKProblem.LOAD_ORDER_UNCLEAR
    )


def test_archive_in_wildcard_folder_is_rewritten(tmp_path: Path) -> None:
    config(tmp_path / "modx", '"game+mod" "modx/*" "game" "modx/modx_voice.vpk"')
    make_archive(tmp_path / "modx/custom/modx_voice_dir.vpk")
    assert check_vpk_routes(
        tmp_path, {"a": ("modx/custom/modx_voice_dir.vpk", "sound/vo/a.wav")}
    ) == {"a": VPKRoute()}


def test_bad_config_and_unsafe_entry(tmp_path: Path) -> None:
    folder = tmp_path / "modx"
    config(folder, '"game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"')
    (folder / "gameinfo.txt").write_text(
        '"GameInfo" { "FileSystem" { "SearchPaths" { "game" "modx/../bad.vpk" } } }'
    )
    make_archive(folder / "modx_voice_dir.vpk")
    assert (
        check_vpk_routes(tmp_path, {"a": ("modx/modx_voice_dir.vpk", "../bad.wav")})[
            "a"
        ].problem
        == VPKProblem.LOAD_ORDER_UNCLEAR
    )


def test_earlier_loose_directory_conflicts(tmp_path: Path) -> None:
    routed_game(
        tmp_path,
        '"game" "modx/early" "game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"',
    )
    (tmp_path / "modx/early/sound/vo").mkdir(parents=True)
    (tmp_path / "modx/early/sound/vo/a.wav").write_bytes(b"x")
    assert route(tmp_path).problem == VPKProblem.CONFLICT


def test_other_custom_subfolder_conflicts(tmp_path: Path) -> None:
    routed_game(tmp_path)
    (tmp_path / "modx/custom/other/sound/vo").mkdir(parents=True)
    (tmp_path / "modx/custom/other/sound/vo/a.wav").write_bytes(b"x")
    assert route(tmp_path).problem == VPKProblem.CONFLICT


def test_other_custom_vpk_conflicts(tmp_path: Path) -> None:
    routed_game(tmp_path)
    containing(tmp_path / "modx/custom/other.vpk")
    assert route(tmp_path).problem == VPKProblem.CONFLICT


def test_destination_respects_managed_callback(tmp_path: Path) -> None:
    routed_game(tmp_path)
    destination = tmp_path / "modx/custom/muteinous/sound/vo/a.wav"
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"managed")
    assert route(tmp_path).problem == VPKProblem.CONFLICT
    assert (
        route(tmp_path, managed=lambda rel: rel.casefold().endswith("a.wav")).problem
        is None
    )


def test_duplicate_destination_conflicts_both_lines(tmp_path: Path) -> None:
    routed_game(
        tmp_path,
        '"game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk" "game" "modx/second.vpk"',
    )
    containing(tmp_path / "modx/second_dir.vpk")
    same_pair = check_vpk_routes(
        tmp_path,
        {
            "a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav"),
            "same": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav"),
        },
    )
    assert same_pair["a"].destination == same_pair["same"].destination
    result = check_vpk_routes(
        tmp_path,
        {
            "a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav"),
            "b": ("modx/second_dir.vpk", "sound/vo/a.wav"),
        },
    )
    assert result["a"].problem == result["b"].problem == VPKProblem.CONFLICT


def test_earlier_pak_chunk_conflicts(tmp_path: Path) -> None:
    routed_game(
        tmp_path,
        '"game" "modx/early" "game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"',
    )
    containing(tmp_path / "modx/early/pak01_dir.vpk")
    assert route(tmp_path).problem == VPKProblem.CONFLICT


def test_case_different_config_folder_spelling(tmp_path: Path) -> None:
    routed_game(tmp_path, '"game+mod" "ModX/Custom/*" "game" "ModX/modx_voice.vpk"')
    (tmp_path / "modx/custom").mkdir()
    assert route(tmp_path).destination == "modx/custom/muteinous/sound/vo/a.wav"


@pytest.mark.parametrize(
    "search",
    [
        '"game+mod" "|gameinfo_path|custom/*" "game" "|gameinfo_path|modx_voice.vpk"',
        '"game+mod" "|all_source_engine_paths|modx/custom/*" "game" "|all_source_engine_paths|modx/modx_voice.vpk"',
    ],
)
def test_supported_path_tokens(tmp_path: Path, search: str) -> None:
    config(tmp_path / "modx", search)
    make_archive(tmp_path / "modx/modx_voice_dir.vpk")
    assert route(tmp_path).destination is not None


def test_vpk_value_resolves_directory_vpk(tmp_path: Path) -> None:
    routed_game(tmp_path, '"game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"')
    assert route(tmp_path).destination is not None


def test_configs_disagree_rewrite_and_agree_route(tmp_path: Path) -> None:
    routed_game(tmp_path)
    config(tmp_path / "modx/child", '"game+mod" "other/*" "game" "modx_voice.vpk"')
    assert route(tmp_path) == VPKRoute()
    (tmp_path / "modx/child/gameinfo.txt").write_text(
        '"GameInfo" { "FileSystem" { "SearchPaths" { "game+mod" "custom/*" "game" "modx_voice.vpk" } } }'
    )
    assert route(tmp_path).destination is not None


def test_wildcard_after_archive_is_not_candidate(tmp_path: Path) -> None:
    routed_game(tmp_path, '"game" "modx/modx_voice.vpk" "game+mod" "modx/custom/*"')
    assert route(tmp_path) == VPKRoute()


def test_signed_v2_archive_and_signature_sidecar(tmp_path: Path) -> None:
    routed_game(tmp_path, '"game" "modx/modx_voice.vpk"', version=2)
    archive = tmp_path / "modx/modx_voice_dir.vpk"
    data = bytearray(archive.read_bytes())
    data[24:28] = (1).to_bytes(4, "little")
    archive.write_bytes(data)
    assert route(tmp_path).problem == VPKProblem.SIGNED

    routed_game(tmp_path, '"game" "modx/modx_voice.vpk"')
    (tmp_path / "anything.signatures").write_bytes(b"prefix MODX_VOICE_DIR.VPK suffix")
    assert route(tmp_path).problem == VPKProblem.SIGNED


@pytest.mark.parametrize(
    "earlier",
    ['"game" "modx/missing"', '"game" "modx/missing.vpk"', '"game" "modx/missing/*"'],
)
def test_missing_earlier_mount_is_not_conflict(tmp_path: Path, earlier: str) -> None:
    routed_game(
        tmp_path,
        f'{earlier} "game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"',
    )
    assert route(tmp_path).destination is not None


def test_wildcard_ignores_plain_files_and_checks_muteinous_vpks(tmp_path: Path) -> None:
    routed_game(tmp_path)
    (tmp_path / "modx/custom").mkdir()
    (tmp_path / "modx/custom/readme.txt").write_bytes(b"notes")
    assert route(tmp_path).destination is not None
    containing(tmp_path / "modx/custom/muteinous/extra.vpk")
    assert route(tmp_path).problem == VPKProblem.CONFLICT


def test_earlier_wildcard_uses_child_conflict_rules(tmp_path: Path) -> None:
    routed_game(
        tmp_path,
        '"game+mod" "modx/early/*" "game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"',
    )
    (tmp_path / "modx/early/child").mkdir(parents=True)
    (tmp_path / "modx/early/readme.txt").write_bytes(b"ignored")
    assert route(tmp_path).destination is not None
    containing(tmp_path / "modx/early/child/extra.vpk")
    assert route(tmp_path).problem == VPKProblem.CONFLICT


def test_shared_candidate_is_selected_and_missing_spelling_preserved(
    tmp_path: Path,
) -> None:
    routed_game(
        tmp_path,
        '"game+mod" "ModX/first/*" "game+mod" "ModX/second/*" "game" "ModX/modx_voice.vpk"',
    )
    config(
        tmp_path / "modx/child",
        '"game+mod" "second/*" "game" "modx_voice.vpk"',
    )
    assert route(tmp_path).destination == "modx/second/muteinous/sound/vo/a.wav"


def test_missing_wildcard_components_keep_config_spelling(tmp_path: Path) -> None:
    routed_game(tmp_path, '"game+mod" "ModX/Custom/*" "game" "modx/modx_voice.vpk"')
    assert route(tmp_path).destination == "modx/Custom/muteinous/sound/vo/a.wav"


def test_backslash_wildcard_is_recognized(tmp_path: Path) -> None:
    routed_game(
        tmp_path,
        '"game+mod" "modx\\custom\\*" "game" "modx/modx_voice.vpk"',
    )
    assert route(tmp_path).destination == "modx/custom/muteinous/sound/vo/a.wav"


def test_invalid_utf8_comment_does_not_hide_config(tmp_path: Path) -> None:
    folder = tmp_path / "modx"
    folder.mkdir()
    (folder / "gameinfo.txt").write_bytes(
        b'// comment \xff\n"GameInfo" { "FileSystem" { "SearchPaths" { "game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk" } } }'
    )
    make_archive(folder / "modx_voice_dir.vpk")
    assert route(tmp_path).destination is not None


def test_oversized_and_unreadable_config_are_bad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "modx"
    config(folder, '"game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"')
    make_archive(folder / "modx_voice_dir.vpk")
    (folder / "gameinfo.txt").write_bytes(b"x" * (1024 * 1024 + 1))
    assert route(tmp_path).problem == VPKProblem.LOAD_ORDER_UNCLEAR

    original = Path.read_bytes

    def unreadable(path: Path) -> bytes:
        if path.name == "gameinfo.txt":
            raise OSError("not readable")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", unreadable)
    assert route(tmp_path).problem == VPKProblem.LOAD_ORDER_UNCLEAR


def test_searchpaths_without_required_blocks_is_bad(tmp_path: Path) -> None:
    folder = tmp_path / "modx"
    folder.mkdir()
    (folder / "gameinfo.txt").write_text(
        '"GameInfo" { "Other" { "SearchPaths" { "game" "modx/x" } } }'
    )
    make_archive(folder / "modx_voice_dir.vpk")
    assert route(tmp_path).problem == VPKProblem.LOAD_ORDER_UNCLEAR


def test_game_directory_listing_failure_is_unclear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = Path.iterdir

    def broken(path: Path) -> Iterator[Path]:
        if path == tmp_path:
            raise OSError("not listable")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", broken)
    assert (
        check_vpk_routes(
            tmp_path, {"a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav")}
        )["a"].problem
        == VPKProblem.LOAD_ORDER_UNCLEAR
    )


def test_signature_tree_is_walked_once_for_same_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routed_game(tmp_path, '"game" "modx/modx_voice.vpk"')
    (tmp_path / "archive.signatures").write_bytes(b"not matching")
    calls = 0
    original = os.walk

    def counted(
        path: str | Path, *, followlinks: bool = False
    ) -> Iterator[tuple[str, list[str], list[str]]]:
        nonlocal calls
        calls += 1
        return original(path, followlinks=followlinks)

    monkeypatch.setattr("muteinous.plugins.video_games.vpk_mods.os.walk", counted)
    result = check_vpk_routes(
        tmp_path,
        {
            "a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav"),
            "b": ("modx/modx_voice_dir.vpk", "sound/vo/b.wav"),
        },
    )
    assert result["a"] == result["b"] == VPKRoute()
    assert calls == 1


def direct_game(root: Path, lines: str, *, version: int = 1) -> None:
    config(root / "modx", lines)
    make_archive(root / "modx/modx_voice_dir.vpk", version=version)


def test_earlier_plain_directory_route(tmp_path: Path) -> None:
    (tmp_path / "modx/update").mkdir(parents=True)
    direct_game(
        tmp_path,
        '"game" "modx/update" "game" "modx/modx_voice.vpk"',
    )
    assert route(tmp_path).destination == "modx/update/sound/vo/a.wav"


def test_gameinfo_folder_dot_routes_to_game_root(tmp_path: Path) -> None:
    config(
        tmp_path,
        '"game+mod" "|gameinfo_path|." "game" "|gameinfo_path|modx/modx_voice.vpk"',
    )
    make_archive(tmp_path / "modx/modx_voice_dir.vpk")
    assert route(tmp_path).destination == "sound/vo/a.wav"


def test_missing_plain_directory_rewrites(tmp_path: Path) -> None:
    direct_game(
        tmp_path,
        '"game" "modx/missing" "game" "modx/modx_voice.vpk"',
    )
    assert route(tmp_path) == VPKRoute()


def test_plain_directory_pak_containing_entry_rewrites(tmp_path: Path) -> None:
    (tmp_path / "modx/update").mkdir(parents=True)
    direct_game(
        tmp_path,
        '"game" "modx/update" "game" "modx/modx_voice.vpk"',
    )
    containing(tmp_path / "modx/update/pak01_dir.vpk")
    assert route(tmp_path) == VPKRoute()


def test_plain_destination_managed_or_unmanaged(tmp_path: Path) -> None:
    (tmp_path / "modx/update/sound/vo").mkdir(parents=True)
    direct_game(
        tmp_path,
        '"game" "modx/update" "game" "modx/modx_voice.vpk"',
    )
    destination = tmp_path / "modx/update/sound/vo/a.wav"
    destination.write_bytes(b"existing")
    assert route(tmp_path) == VPKRoute()
    assert (
        route(
            tmp_path,
            managed=lambda relative: (
                relative.casefold() == "modx/update/sound/vo/a.wav"
            ),
        ).destination
        == "modx/update/sound/vo/a.wav"
    )


def test_distinct_archives_sharing_direct_destination_rewrite(tmp_path: Path) -> None:
    (tmp_path / "modx/update").mkdir(parents=True)
    direct_game(
        tmp_path,
        '"game" "modx/update" "game" "modx/modx_voice.vpk" "game" "modx/second.vpk"',
    )
    containing(tmp_path / "modx/modx_voice_dir.vpk", "sound/vo/other.wav")
    containing(tmp_path / "modx/second_dir.vpk")
    result = check_vpk_routes(
        tmp_path,
        {
            "a": ("modx/modx_voice_dir.vpk", "sound/vo/a.wav"),
            "b": ("modx/second_dir.vpk", "sound/vo/a.wav"),
        },
    )
    assert result == {"a": VPKRoute(), "b": VPKRoute()}, result


def test_wildcard_is_preferred_to_earlier_plain_directory(tmp_path: Path) -> None:
    (tmp_path / "modx/update").mkdir(parents=True)
    direct_game(
        tmp_path,
        '"game" "modx/update" "game+mod" "modx/custom/*" "game" "modx/modx_voice.vpk"',
    )
    assert route(tmp_path).destination == "modx/custom/muteinous/sound/vo/a.wav"


def test_plain_directory_after_archive_is_not_candidate(tmp_path: Path) -> None:
    (tmp_path / "modx/update").mkdir(parents=True)
    direct_game(
        tmp_path,
        '"game" "modx/modx_voice.vpk" "game" "modx/update"',
    )
    assert route(tmp_path) == VPKRoute()


def test_unclean_direct_route_still_checks_signed_archive(tmp_path: Path) -> None:
    (tmp_path / "modx/update").mkdir(parents=True)
    direct_game(
        tmp_path,
        '"game" "modx/update" "game" "modx/modx_voice.vpk"',
        version=2,
    )
    archive = tmp_path / "modx/modx_voice_dir.vpk"
    content = bytearray(archive.read_bytes())
    content[24:28] = (1).to_bytes(4, "little")
    archive.write_bytes(content)
    containing(tmp_path / "modx/update/pak01_dir.vpk")
    assert route(tmp_path).problem == VPKProblem.SIGNED
