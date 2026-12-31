"""Identify unambiguous Source loose-file routes for VPK entries."""

from __future__ import annotations

import os
import re
import stat
import struct
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.paths import validate_destination
from muteinous.plugins.video_games.formats.containers.vpk import read_directory
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)


class VPKProblem(StrEnum):
    LOAD_ORDER_UNCLEAR = "load-order-unclear"
    CONFLICT = "mod-conflict"
    SIGNED = "signed-archive"


@dataclass(frozen=True, slots=True)
class VPKRoute:
    destination: str | None = None
    problem: VPKProblem | None = None


@dataclass(frozen=True, slots=True)
class _Search:
    ids: frozenset[str]
    value: str
    conditional: bool


@dataclass
class _Config:
    path: Path
    folder: Path
    base: Path
    searches: list[_Search]
    bad: bool = False


@dataclass(frozen=True)
class _Node:
    key: str
    value: str | tuple[_Node, ...]
    conditional: bool


_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|[{}]|[^\s{}"]+')
_PAK = re.compile(r"^pak\d\d_dir\.vpk$", re.IGNORECASE)
_CHUNK = re.compile(r"_\d{3}\.vpk$", re.IGNORECASE)


def _tokens(text: str) -> list[str]:
    result: list[str] = []
    for token in _TOKEN.findall(text):
        if token.startswith("//"):
            continue
        result.append(token[1:-1] if token.startswith('"') else token)
    return result


def _parse_tree(tokens: list[str]) -> tuple[_Node, ...]:
    def level(index: int, closing: bool) -> tuple[tuple[_Node, ...], int]:
        nodes: list[_Node] = []
        while index < len(tokens):
            key = tokens[index]
            if key == "}":
                if not closing:
                    raise ValueError
                return tuple(nodes), index + 1
            if key == "{" or index + 1 >= len(tokens):
                raise ValueError
            value = tokens[index + 1]
            if value == "{":
                children, index = level(index + 2, True)
                conditional = index < len(tokens) and tokens[index].startswith("[")
                if conditional:
                    index += 1
                nodes.append(_Node(key, children, conditional))
            else:
                conditional = index + 2 < len(tokens) and tokens[index + 2].startswith(
                    "["
                )
                nodes.append(_Node(key, value, conditional))
                index += 3 if conditional else 2
        if closing:
            raise ValueError
        return tuple(nodes), index

    tree, pos = level(0, False)
    if pos != len(tokens):
        raise ValueError
    return tree


def _parse_config(path: Path, game: Path, folder: Path) -> _Config | None:
    config = _Config(path, folder, folder.parent, [])
    mentions_searchpaths = False
    try:
        data = path.read_bytes()
        if len(data) > 1024 * 1024:
            config.bad = True
            return config
        toks = _tokens(data.decode("utf-8-sig", errors="replace"))
        mentions_searchpaths = any(token.casefold() == "searchpaths" for token in toks)
        if any(token.casefold() in ("#base", "#include") for token in toks):
            raise ValueError
        tree = _parse_tree(toks)
        if (
            not tree
            or tree[0].key.casefold() != "gameinfo"
            or not isinstance(tree[0].value, tuple)
        ):
            raise ValueError
        fs = next((n for n in tree[0].value if n.key.casefold() == "filesystem"), None)
        if fs is None or not isinstance(fs.value, tuple):
            config.bad = mentions_searchpaths
            return config if config.bad else None
        sp = next((n for n in fs.value if n.key.casefold() == "searchpaths"), None)
        if sp is None or not isinstance(sp.value, tuple):
            config.bad = mentions_searchpaths
            return config if config.bad else None
        if fs.conditional or sp.conditional:
            config.bad = True
            return config
        for node in sp.value:
            if isinstance(node.value, tuple):
                raise ValueError
            config.searches.append(
                _Search(
                    frozenset(x.casefold() for x in node.key.split("+")),
                    node.value,
                    node.conditional,
                )
            )
    except OSError:
        config.bad = True
        return config
    except UnicodeError, ValueError:
        if not mentions_searchpaths:
            return None
        config.bad = True
    return config


def _ordinary_dir(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _resolver(game: Path) -> Callable[[Path, tuple[str, ...]], tuple[Path, str]]:
    cache: dict[str, list[Path] | None] = {}

    def resolve(start: Path, parts: tuple[str, ...]) -> tuple[Path, str]:
        current = start
        for i, requested in enumerate(parts):
            key = str(current)
            if key not in cache:
                try:
                    cache[key] = list(current.iterdir())
                except OSError:
                    cache[key] = None
            children = cache[key]
            if children is None:
                return current.joinpath(*parts[i:]), "missing"
            matches = [
                child
                for child in children
                if child.name.casefold() == requested.casefold()
            ]
            if len(matches) > 1:
                return current.joinpath(*parts[i:]), "ambiguous"
            if not matches:
                return current.joinpath(*parts[i:]), "missing"
            current = matches[0]
        return current, "found"

    return resolve


def _parts(path: Path, game: Path) -> tuple[str, ...] | None:
    path_parts = tuple(part.casefold() for part in path.parts)
    game_parts = tuple(part.casefold() for part in game.parts)
    if len(path_parts) < len(game_parts) or path_parts[: len(game_parts)] != game_parts:
        return None
    return path_parts[len(game_parts) :]


def _entry_key(name: str) -> str:
    return name.replace("\\", "/").casefold()


def check_vpk_routes(
    game: Path,
    lines: Mapping[str, tuple[str, str]],
    *,
    managed: Callable[[str], bool] = lambda _r: False,
) -> dict[str, VPKRoute]:
    result = {line_id: VPKRoute() for line_id in lines}
    resolve = _resolver(game)
    try:
        list(game.iterdir())
    except OSError:
        return {key: VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR) for key in lines}

    ambiguous_paths: set[str] = set()

    def locate(path: Path) -> Path | None:
        parts = _parts(path, game)
        if parts is None:
            return path if path.exists() else None
        original = tuple(path.parts[len(game.parts) :])
        actual, state = resolve(game, original)
        if state == "ambiguous":
            ambiguous_paths.add(str(path))
            return None
        return actual if state == "found" else None

    try:
        folders = [game]
        for _depth in range(2):
            new: list[Path] = []
            for folder in folders:
                try:
                    new.extend(item for item in folder.iterdir() if _ordinary_dir(item))
                except OSError:
                    continue
            folders.extend(new)
    except OSError:
        return {key: VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR) for key in lines}
    configs: list[_Config] = []
    gi: list[tuple[Path, Path]] = []
    for folder in folders:
        try:
            for item in folder.iterdir():
                if item.name.casefold() == "gameinfo.gi":
                    gi.append((item, folder))
                elif item.name.casefold() == "gameinfo.txt":
                    parsed = _parse_config(item, game, folder)
                    if parsed is not None:
                        configs.append(parsed)
        except OSError:
            continue
    vpk_cache: dict[str, set[str] | None] = {}

    def names(path: Path) -> set[str] | None:
        key = str(path).casefold()
        if key not in vpk_cache:
            try:
                with path.open("rb") as stream:
                    directory = read_directory(
                        stream, os.fstat(stream.fileno()).st_size
                    )
                vpk_cache[key] = {_entry_key(e.name) for e in directory.entries} | {
                    _entry_key(n) for n, _ in directory.problems
                }
            except OSError, MalformedFormat, UnsupportedFormat:
                vpk_cache[key] = None
        return vpk_cache[key]

    def mount_path(config: _Config, value: str) -> tuple[Path, bool] | None:
        val = value.replace("\\", "/")
        wild = val.endswith("/*")
        if wild:
            val = val[:-2]
        if val.casefold().startswith("|gameinfo_path|"):
            base, val = config.folder, val[len("|gameinfo_path|") :]
        elif val.casefold().startswith("|all_source_engine_paths|"):
            base, val = config.base, val[len("|all_source_engine_paths|") :]
        elif "|" in val:
            raise ValueError
        else:
            base = config.base
        parts = tuple(x for x in val.split("/") if x and x != ".")
        if ".." in parts:
            raise ValueError
        return base.joinpath(*parts), wild

    def archive_refs(
        config: _Config, archive: Path
    ) -> list[tuple[int, _Search, Path, bool]]:
        target = _parts(archive, game)
        refs = []
        for idx, search in enumerate(config.searches):
            mounted = mount_path(config, search.value)
            if mounted is None:
                continue
            path, wild = mounted
            pparts = _parts(path, game)
            if pparts is None or target is None:
                continue
            located = locate(path)
            if located is None and not wild:
                if str(path) in ambiguous_paths:
                    continue
                if path.suffix.casefold() == ".vpk":
                    fallback = path.with_name(path.stem + "_dir.vpk")
                    located = locate(fallback)
                if located is None:
                    continue
            if located is not None:
                path = located
            if wild and target[: len(pparts)] == pparts:
                refs.append((idx, search, path, True))
                continue
            if path.suffix.casefold() == ".vpk":
                resolved = locate(path)
                if resolved is None:
                    continue
                if _parts(resolved, game) == target:
                    refs.append((idx, search, resolved, False))
            elif target[:-1] == pparts and _PAK.fullmatch(archive.name):
                refs.append((idx, search, path, False))
        return refs

    def contains(path: Path, entry: str) -> bool:
        found = names(path)
        return found is None or _entry_key(entry) in found

    def loose(directory: Path, entry: str) -> bool:
        parts = tuple(x for x in entry.replace("\\", "/").split("/") if x)
        path, state = resolve(directory, parts)
        if state == "ambiguous":
            return True
        if state != "found":
            return False
        try:
            return stat.S_ISREG(path.lstat().st_mode) and not managed(
                path.relative_to(game).as_posix()
            )
        except OSError, ValueError:
            return True

    def child_conflicts(
        folder: Path, entry: str, *, include_muteinous: bool = False
    ) -> bool:
        try:
            children = list(folder.iterdir())
        except OSError:
            return False
        for child in children:
            muteinous = child.name.casefold() == "muteinous"
            try:
                mode = child.lstat().st_mode
                if (
                    stat.S_ISLNK(mode)
                    or getattr(child.lstat(), "st_file_attributes", 0) & 0x400
                ):
                    return True
                if muteinous and not include_muteinous:
                    if stat.S_ISDIR(mode):
                        for vpk in child.iterdir():
                            if (
                                vpk.name.casefold().endswith(".vpk")
                                and not _CHUNK.search(vpk.name)
                                and contains(vpk, entry)
                            ):
                                return True
                    continue
                if stat.S_ISDIR(mode):
                    if loose(child, entry):
                        return True
                    for vpk in child.iterdir():
                        if (
                            vpk.name.casefold().endswith(".vpk")
                            and not _CHUNK.search(vpk.name)
                            and contains(vpk, entry)
                        ):
                            return True
                elif (
                    stat.S_ISREG(mode)
                    and child.name.casefold().endswith(".vpk")
                    and not _CHUNK.search(child.name)
                ):
                    if contains(child, entry):
                        return True
            except OSError:
                return True
        return False

    def conflicts(
        folder: Path,
        entry: str,
        configs_for_line: list[
            tuple[_Config, list[tuple[int, _Search, Path, bool]], int]
        ],
    ) -> bool:
        dest_parts = ("muteinous",) + tuple(entry.replace("\\", "/").split("/"))
        current = folder
        for part in dest_parts[:-1]:
            current, component_state = resolve(current, (part,))
            if component_state == "ambiguous":
                return True
            if component_state == "found" and not _ordinary_dir(current):
                return True
            if component_state == "missing":
                break
        dest, state = resolve(folder, dest_parts)
        if state == "ambiguous":
            return True
        if state == "found" and not stat.S_ISREG(dest.lstat().st_mode):
            return True
        if state == "found" and not managed(dest.relative_to(game).as_posix()):
            return True
        if folder.exists() and child_conflicts(folder, entry):
            return True
        for conf, refs, chosen_idx in configs_for_line:
            for index, search in enumerate(conf.searches[:chosen_idx]):
                if "game" not in search.ids:
                    continue
                mount = mount_path(conf, search.value)
                if mount is None:
                    continue
                path, wildcard = mount
                actual_path = locate(path)
                if actual_path is None and path.suffix.casefold() == ".vpk":
                    actual_path = locate(path.with_name(path.stem + "_dir.vpk"))
                if actual_path is None:
                    continue
                path = actual_path
                if wildcard:
                    if _parts(path, game) == _parts(folder, game):
                        continue
                    try:
                        if child_conflicts(path, entry, include_muteinous=True):
                            return True
                    except OSError:
                        return True
                elif path.suffix.casefold() == ".vpk":
                    resolved, state = resolve(path.parent, (path.name,))
                    if state == "missing":
                        resolved, state = resolve(
                            path.parent, (path.stem + "_dir.vpk",)
                        )
                    if state == "found" and contains(resolved, entry):
                        return True
                else:
                    if loose(path, entry):
                        return True
                    try:
                        for vpk in path.iterdir():
                            if _PAK.fullmatch(vpk.name) and contains(vpk, entry):
                                return True
                    except OSError:
                        return True
        return False

    def direct_clean(
        folder: Path,
        entry: str,
        contexts: list[tuple[_Config, list[tuple[int, _Search, Path, bool]], int]],
    ) -> str | None:
        folder_parts = _parts(folder, game)
        if folder_parts is None:
            return None
        parent = game
        for part in folder_parts:
            parent, state = resolve(parent, (part,))
            if state != "found" or not _ordinary_dir(parent):
                return None
        parts = tuple(entry.replace("\\", "/").split("/"))
        current = folder
        output_parts = list(folder.relative_to(game).parts)
        missing = False
        for index, part in enumerate(parts):
            current, state = resolve(current, (part,))
            if state == "ambiguous":
                return None
            if state == "missing":
                output_parts.extend(parts[index:])
                missing = True
                break
            output_parts.append(current.name)
            if index < len(parts) - 1 and not _ordinary_dir(current):
                return None
        if not missing:
            try:
                if not stat.S_ISREG(current.lstat().st_mode):
                    return None
                destination = current
                if not managed(destination.relative_to(game).as_posix()):
                    return None
            except OSError, ValueError:
                return None
        try:
            for child in folder.iterdir():
                if _PAK.fullmatch(child.name) and contains(child, entry):
                    return None
        except OSError:
            return None
        for conf, _refs, candidate_index in contexts:
            for search in conf.searches[:candidate_index]:
                if "game" not in search.ids:
                    continue
                if search.conditional:
                    return None
                try:
                    mounted = mount_path(conf, search.value)
                except ValueError:
                    return None
                if mounted is None:
                    continue
                path, wildcard = mounted
                actual = locate(path)
                if actual is None and path.suffix.casefold() == ".vpk":
                    actual = locate(path.with_name(path.stem + "_dir.vpk"))
                if actual is None:
                    continue
                if wildcard:
                    if child_conflicts(actual, entry, include_muteinous=True):
                        return None
                elif path.suffix.casefold() == ".vpk":
                    if contains(actual, entry):
                        return None
                else:
                    if loose(actual, entry):
                        return None
                    try:
                        for pak in actual.iterdir():
                            if _PAK.fullmatch(pak.name) and contains(pak, entry):
                                return None
                    except OSError:
                        return None
        return "/".join(output_parts)

    route_context: dict[
        str,
        tuple[
            Path, str, list[tuple[_Config, list[tuple[int, _Search, Path, bool]], int]]
        ],
    ] = {}
    direct_route_ids: set[str] = set()
    candidate_sets: list[dict[tuple[str, ...], tuple[int, _Search, Path]]] = []
    for line_id, (archive_rel, entry) in lines.items():
        archive_parts = tuple(archive_rel.replace("\\", "/").split("/"))
        archive, state = resolve(game, archive_parts)
        if state == "ambiguous":
            result[line_id] = VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
            continue
        archive_key = _parts(archive, game)
        applying = [
            c
            for c in configs
            if archive_key is not None
            and archive_key[: len(_parts(c.base, game) or ())]
            == (_parts(c.base, game) or ())
        ]
        if any(
            archive_key is not None
            and archive_key[: len(_parts(folder.parent, game) or ())]
            == (_parts(folder.parent, game) or ())
            for _, folder in gi
        ):
            result[line_id] = VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
            continue
        if not applying:
            continue
        if any(conf.bad for conf in applying):
            result[line_id] = VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
            continue
        try:
            refs_by_config = [(c, archive_refs(c, archive)) for c in applying]
        except ValueError:
            result[line_id] = VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
            continue
        if any(not refs for _, refs in refs_by_config):
            result[line_id] = VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
            continue
        if any(
            search.conditional for _, refs in refs_by_config for _, search, _, _ in refs
        ):
            result[line_id] = VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
            continue
        if any(any(wild for _, _, _, wild in refs) for _, refs in refs_by_config):
            continue
        candidate_sets = []
        direct_sets: list[dict[tuple[str, ...], tuple[int, _Search, Path]]] = []
        context = []
        for conf, refs in refs_by_config:
            first_idx, mount_search, _, _ = min(refs, key=lambda ref: ref[0])
            if any(
                s.conditional and s.value.endswith("/*")
                for s in conf.searches[:first_idx]
            ):
                result[line_id] = VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
                break
            candidates = []
            direct_candidates: list[tuple[int, _Search, Path]] = []
            for idx, search in enumerate(conf.searches[:first_idx]):
                normalized_value = search.value.replace("\\", "/")
                if "game" not in search.ids or "game" not in mount_search.ids:
                    continue
                if normalized_value.endswith("/*"):
                    is_wildcard = True
                else:
                    is_wildcard = False
                try:
                    mp = mount_path(conf, search.value)
                except ValueError:
                    continue
                assert mp is not None
                candidate, wild = mp
                if (
                    not wild
                    and not search.conditional
                    and candidate.suffix.casefold() != ".vpk"
                ):
                    located_direct = locate(candidate)
                    if located_direct is not None and _ordinary_dir(located_direct):
                        direct_candidates.append((idx, search, located_direct))
                if not is_wildcard:
                    continue
                parts = _parts(candidate, game)
                if wild and parts is not None:
                    located = locate(candidate)
                    if located is not None:
                        candidate = located
                    requested_parts = tuple(
                        part for part in candidate.parts[len(game.parts) :] if part
                    )
                    if located is None and str(candidate) in ambiguous_paths:
                        result[line_id] = VPKRoute(
                            problem=VPKProblem.LOAD_ORDER_UNCLEAR
                        )
                        break
                    actual, status = resolve(game, requested_parts)
                    if status == "ambiguous":
                        result[line_id] = VPKRoute(
                            problem=VPKProblem.LOAD_ORDER_UNCLEAR
                        )
                        break
                    candidates.append((idx, search, actual))
            if result[line_id].problem:
                break
            candidate_sets.append(
                {
                    tuple(p.casefold() for p in (_parts(x[2], game) or ())): x
                    for x in candidates
                }
            )
            direct_sets.append(
                {
                    tuple(p.casefold() for p in (_parts(x[2], game) or ())): x
                    for x in direct_candidates
                }
            )
            context.append((conf, refs, first_idx))
        if result[line_id].problem:
            continue
        wildcard_shared: set[tuple[str, ...]] = set()
        if candidate_sets and all(candidate_sets):
            wildcard_shared = set(candidate_sets[0])
            for candidate_map in candidate_sets[1:]:
                wildcard_shared &= set(candidate_map)
        if wildcard_shared:
            key = next(key for key in candidate_sets[0] if key in wildcard_shared)
            chosen = candidate_sets[0][key][2]
        else:
            if not direct_sets or any(not candidates for candidates in direct_sets):
                continue
            direct_shared = set(direct_sets[0])
            for candidate_map in direct_sets[1:]:
                direct_shared &= set(candidate_map)
            if not direct_shared:
                continue
            key = next(key for key in direct_sets[0] if key in direct_shared)
            chosen = direct_sets[0][key][2]
            destination = direct_clean(chosen, entry, context)
            if destination is None:
                continue
            if "\\" in entry:
                continue
            try:
                validate_destination(destination)
            except InstallationError:
                continue
            result[line_id] = VPKRoute(destination)
            direct_route_ids.add(line_id)
            continue
        if chosen.exists() and not _ordinary_dir(chosen):
            result[line_id] = VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
            continue
        entry_norm = entry.replace("\\", "/")
        if "\\" in entry:
            continue
        destination = chosen.relative_to(game).as_posix() + "/muteinous/" + entry_norm
        try:
            validate_destination(destination)
        except InstallationError:
            continue
        route_context[line_id] = (chosen, entry, context)
        result[line_id] = VPKRoute(destination)
    destinations: dict[str, dict[tuple[str, str], list[str]]] = {}
    for line_id, route in result.items():
        if route.destination is not None:
            source_archive, source_entry = lines[line_id]
            pair = (
                source_archive.replace("\\", "/").casefold(),
                _entry_key(source_entry),
            )
            destinations.setdefault(route.destination.casefold(), {}).setdefault(
                pair, []
            ).append(line_id)
    for pairs in destinations.values():
        if len(pairs) > 1:
            for line_ids in pairs.values():
                for line_id in line_ids:
                    if line_id in direct_route_ids:
                        result[line_id] = VPKRoute()
                    else:
                        result[line_id] = VPKRoute(problem=VPKProblem.CONFLICT)
    for line_id, (folder, entry, context) in route_context.items():
        if result[line_id].destination is not None and conflicts(
            folder, entry, context
        ):
            result[line_id] = VPKRoute(problem=VPKProblem.CONFLICT)
    signature_files: list[Path] | None = None
    signed_cache: dict[str, bool] = {}
    for line_id, (archive_rel, _) in lines.items():
        if result[line_id] != VPKRoute():
            continue
        archive = game.joinpath(*archive_rel.replace("\\", "/").split("/"))
        cache_key = str(archive).casefold()
        if cache_key in signed_cache:
            if signed_cache[cache_key]:
                result[line_id] = VPKRoute(problem=VPKProblem.SIGNED)
            continue
        try:
            with archive.open("rb") as stream:
                header = stream.read(28)
            signed = (
                len(header) == 28
                and struct.unpack_from("<I", header, 4)[0] == 2
                and struct.unpack_from("<I", header, 24)[0] > 0
            )
        except OSError:
            signed = False
        if not signed:
            if signature_files is None:
                signature_files = []
                for directory, dirnames, filenames in os.walk(game, followlinks=False):
                    dirnames[:] = [
                        name
                        for name in dirnames
                        if not (Path(directory) / name).is_symlink()
                    ]
                    signature_files.extend(
                        Path(directory) / name
                        for name in filenames
                        if name.casefold().endswith(".signatures")
                    )
            for signature_file in signature_files:
                try:
                    if (
                        signature_file.stat().st_size > 16 * 1024 * 1024
                        or archive.name.casefold().encode()
                        in signature_file.read_bytes().lower()
                    ):
                        signed = True
                        break
                except OSError:
                    signed = True
                    break
        signed_cache[cache_key] = signed
        if signed:
            result[line_id] = VPKRoute(problem=VPKProblem.SIGNED)
    return result
