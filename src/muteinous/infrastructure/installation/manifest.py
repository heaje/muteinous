"""Strict canonical installation manifest persistence."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from muteinous.core.filtering.settings import AudioSettings, AudioStyle
from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.paths import (
    validate_destination,
    validate_destinations,
)
from muteinous.infrastructure.installation.scope import InstallScope, validate_scope
from muteinous.infrastructure.installation.survey import StampedFile
from muteinous.infrastructure.platform import durable_files
from muteinous.infrastructure.storage._filesystem import (
    StorageError,
    canonical_json,
    read_json,
)
from muteinous.models.source import SourceFingerprint

_TOKEN = re.compile(r"[0-9a-f]{16}\Z")
_SOURCE_FINGERPRINT = re.compile(r"blake3:[0-9a-f]{64}\Z")
_HEX_FINGERPRINT = re.compile(r"[0-9a-f]{64}\Z")
_STATES = {"applying", "installed", "restoring", "restored"}
_TOP_KEYS = {
    "version",
    "game_root",
    "content_id",
    "state",
    "experimental",
    "audio",
    "audio_settings",
    "language_rules",
    "language_outcome",
    "edit_outcome",
    "sources",
    "token",
    "files",
    "created_directories",
    "left_unchanged",
    "program_files",
    "scope",
}
_FILE_KEYS = {
    "destination",
    "operation",
    "original",
    "original_size",
    "installed",
    "installed_size",
}
_AUDIO_KEYS = {"before_ms", "after_ms", "fade_ms", "curve", "style"}


@dataclass(frozen=True)
class ManifestFile:
    destination: str
    operation: str
    original: SourceFingerprint | None
    original_size: int | None
    installed: SourceFingerprint
    installed_size: int


@dataclass(frozen=True)
class Manifest:
    game_root: str
    content_id: str
    state: str
    experimental: bool
    audio: AudioSettings
    audio_settings: str
    language_rules: str
    language_outcome: str
    edit_outcome: str
    sources: dict[str, SourceFingerprint]
    token: str
    files: tuple[ManifestFile, ...]
    created_directories: tuple[str, ...]
    left_unchanged: tuple[str, ...]
    scope: InstallScope
    version: int = 2
    program_files: tuple[StampedFile, ...] = ()


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise InstallationError(f"Invalid manifest field: {field}")
    return value


def _size(value: object, field: str, *, nullable: bool = False) -> int | None:
    if nullable and value is None:
        return None
    if type(value) is not int or value < 0:
        raise InstallationError(f"Invalid manifest size: {field}")
    return value


def _relative(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise InstallationError(f"Invalid manifest path: {field}")
    try:
        validate_destination(value)
    except InstallationError as exc:
        raise InstallationError(f"Unsafe manifest path: {field}") from exc
    return value


def manifest_data(manifest: Manifest) -> dict[str, object]:
    """Convert a manifest to its exact persisted data shape."""
    return {
        "version": manifest.version,
        "game_root": manifest.game_root,
        "content_id": manifest.content_id,
        "state": manifest.state,
        "experimental": manifest.experimental,
        "audio": {
            "before_ms": manifest.audio.before_ms,
            "after_ms": manifest.audio.after_ms,
            "fade_ms": manifest.audio.fade_ms,
            "curve": manifest.audio.curve,
            "style": manifest.audio.style.value,
        },
        "audio_settings": manifest.audio_settings,
        "language_rules": manifest.language_rules,
        "language_outcome": manifest.language_outcome,
        "edit_outcome": manifest.edit_outcome,
        "sources": dict(manifest.sources),
        "token": manifest.token,
        "files": [
            {
                "destination": item.destination,
                "operation": item.operation,
                "original": item.original,
                "original_size": item.original_size,
                "installed": item.installed,
                "installed_size": item.installed_size,
            }
            for item in manifest.files
        ],
        "created_directories": list(manifest.created_directories),
        "left_unchanged": list(manifest.left_unchanged),
        "program_files": [
            {"path": item.path, "size": item.size, "modified_ns": item.modified_ns}
            for item in manifest.program_files
        ],
        "scope": {
            "excluded": list(manifest.scope.excluded),
            "lines_scanned": manifest.scope.lines_scanned,
            "lines_changed": manifest.scope.lines_changed,
            "left_out_with_match": manifest.scope.left_out_with_match,
            "left_out_blocked": [
                list(item) for item in manifest.scope.left_out_blocked
            ],
            "unverified_language": manifest.scope.unverified_language,
            "left_by_language": manifest.scope.left_by_language,
            "unreadable_files": manifest.scope.unreadable_files,
        },
    }


def serialize_manifest(manifest: Manifest) -> bytes:
    """Return validated canonical JSON bytes for a manifest."""
    return canonical_json(manifest_data(manifest))


def parse_manifest(raw: bytes) -> Manifest:
    """Strictly parse canonical JSON and validate every persisted field."""
    try:
        value = read_json(raw)
    except StorageError as exc:
        raise InstallationError(
            "Installation manifest is unreadable or non-canonical."
        ) from exc
    if set(value) != _TOP_KEYS:
        raise InstallationError("Installation manifest has unknown or missing fields.")
    if type(value["version"]) is not int or value["version"] != 2:
        raise InstallationError("Unsupported installation manifest version.")
    scope_value = value["scope"]
    scope_keys = {
        "excluded",
        "lines_scanned",
        "lines_changed",
        "left_out_with_match",
        "left_out_blocked",
        "unverified_language",
        "left_by_language",
        "unreadable_files",
    }
    if not isinstance(scope_value, dict) or set(scope_value) != scope_keys:
        raise InstallationError("Invalid installation scope.")
    excluded_value = scope_value["excluded"]
    blocked_value = scope_value["left_out_blocked"]
    if (
        not isinstance(excluded_value, list)
        or not isinstance(blocked_value, list)
        or any(not isinstance(item, list) or len(item) != 2 for item in blocked_value)
    ):
        raise InstallationError("Invalid installation scope.")
    scope = InstallScope(
        tuple(excluded_value),
        scope_value["lines_scanned"],
        scope_value["lines_changed"],
        scope_value["left_out_with_match"],
        tuple(tuple(item) for item in blocked_value),
        scope_value["unverified_language"],
        scope_value["left_by_language"],
        scope_value["unreadable_files"],
    )
    if not validate_scope(scope):
        raise InstallationError("Invalid installation scope.")
    if not isinstance(value["game_root"], str) or not value["game_root"]:
        raise InstallationError("Invalid manifest game root.")
    if not isinstance(value["content_id"], str) or not value["content_id"]:
        raise InstallationError("Invalid manifest content ID.")
    if not isinstance(value["state"], str) or value["state"] not in _STATES:
        raise InstallationError("Invalid installation manifest state.")
    if type(value["experimental"]) is not bool:
        raise InstallationError("Invalid experimental flag in installation manifest.")
    audio_value = value["audio"]
    if not isinstance(audio_value, dict) or set(audio_value) != _AUDIO_KEYS:
        raise InstallationError("Invalid audio settings in installation manifest.")
    try:
        audio = AudioSettings(
            before_ms=audio_value["before_ms"],
            after_ms=audio_value["after_ms"],
            fade_ms=audio_value["fade_ms"],
            curve=audio_value["curve"],
            style=AudioStyle(audio_value["style"]),
        )
    except (TypeError, ValueError) as exc:
        raise InstallationError(
            "Invalid audio settings in installation manifest."
        ) from exc

    text_fields = (
        "audio_settings",
        "language_rules",
        "language_outcome",
        "edit_outcome",
    )
    strings = {field: _string(value[field], field) for field in text_fields}
    if any(_HEX_FINGERPRINT.fullmatch(item) is None for item in strings.values()):
        raise InstallationError("Invalid basis fingerprint in installation manifest.")
    if not isinstance(value["token"], str) or _TOKEN.fullmatch(value["token"]) is None:
        raise InstallationError("Invalid installation token.")
    sources_value = value["sources"]
    if not isinstance(sources_value, dict) or any(
        not isinstance(key, str)
        or not key
        or not isinstance(fingerprint, str)
        or _SOURCE_FINGERPRINT.fullmatch(fingerprint) is None
        for key, fingerprint in sources_value.items()
    ):
        raise InstallationError("Invalid source fingerprints in installation manifest.")
    if not isinstance(value["files"], list):
        raise InstallationError("Invalid installation manifest files.")
    files: list[ManifestFile] = []
    seen: list[str] = []
    for record in value["files"]:
        if not isinstance(record, dict) or set(record) != _FILE_KEYS:
            raise InstallationError("Invalid installation manifest file record.")
        destination = _relative(record["destination"], "files.destination")
        operation = record["operation"]
        if not isinstance(operation, str) or operation not in {"replace", "add"}:
            raise InstallationError("Invalid installation file operation.")
        original = record["original"]
        original_size = _size(record["original_size"], "original_size", nullable=True)
        if operation == "replace":
            if (
                not isinstance(original, str)
                or _SOURCE_FINGERPRINT.fullmatch(original) is None
                or original_size is None
            ):
                raise InstallationError("Invalid replacement original record.")
        elif original is not None or original_size is not None:
            raise InstallationError("Added files cannot have an original record.")
        installed = record["installed"]
        if (
            not isinstance(installed, str)
            or _SOURCE_FINGERPRINT.fullmatch(installed) is None
        ):
            raise InstallationError("Invalid installed fingerprint.")
        installed_size = _size(record["installed_size"], "installed_size")
        assert installed_size is not None
        files.append(
            ManifestFile(
                destination,
                operation,
                SourceFingerprint(original) if original is not None else None,
                original_size,
                SourceFingerprint(installed),
                installed_size,
            )
        )
        seen.append(destination)
    validate_destinations(tuple(seen))

    def path_list(field: str) -> tuple[str, ...]:
        items = value[field]
        if not isinstance(items, list):
            raise InstallationError(f"Invalid manifest path list: {field}")
        result = tuple(_relative(item, field) for item in items)
        if len(set(item.casefold() for item in result)) != len(result):
            raise InstallationError(f"Duplicate manifest paths: {field}")
        return result

    programs_value = value["program_files"]
    if not isinstance(programs_value, list):
        raise InstallationError("Invalid manifest program files.")
    programs: list[StampedFile] = []
    for item in programs_value:
        if not isinstance(item, dict) or set(item) != {"path", "size", "modified_ns"}:
            raise InstallationError("Invalid manifest program file record.")
        path = _relative(item["path"], "program_files.path")
        size = _size(item["size"], "program_files.size")
        modified = _size(item["modified_ns"], "program_files.modified_ns")
        assert size is not None and modified is not None
        if not path.casefold().endswith((".exe", ".dll")):
            raise InstallationError("Invalid manifest program path.")
        programs.append(StampedFile(path, size, modified))
    if len({item.path.casefold() for item in programs}) != len(programs):
        raise InstallationError("Duplicate manifest program paths.")
    return Manifest(
        game_root=value["game_root"],
        content_id=value["content_id"],
        state=value["state"],
        experimental=value["experimental"],
        audio=audio,
        audio_settings=strings["audio_settings"],
        language_rules=strings["language_rules"],
        language_outcome=strings["language_outcome"],
        edit_outcome=strings["edit_outcome"],
        sources={
            key: SourceFingerprint(fingerprint)
            for key, fingerprint in sources_value.items()
        },
        token=value["token"],
        files=tuple(files),
        created_directories=path_list("created_directories"),
        left_unchanged=path_list("left_unchanged"),
        scope=scope,
        program_files=tuple(programs),
    )


def load_manifest(path: Path) -> Manifest | None:
    """Load a manifest, returning None only when it does not exist."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise InstallationError(f"Cannot read installation manifest: {path}") from exc
    return parse_manifest(raw)


def write_manifest(path: Path, manifest: Manifest) -> None:
    """Atomically write canonical manifest bytes through a synced same-folder temp."""
    raw = serialize_manifest(manifest)
    temporary = path.parent / f".manifest-{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            durable_files.sync_file(stream.fileno())
        durable_files.replace(temporary, path)
    except OSError as exc:
        raise InstallationError(
            f"Cannot durably write installation manifest: {path}"
        ) from exc
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
