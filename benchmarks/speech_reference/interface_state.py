"""Private, single-writer session state for the speech-reference interface."""

from __future__ import annotations

import hashlib
import json
import random
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from listen_cuts import _atomic_json, load_items, validate_judgment
from schema import clip_binding, fingerprint, load_manifest, validate_annotation
from score import tokens

REPOSITORY = Path(__file__).resolve().parents[2]
_WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")


class Conflict(ValueError):
    """A save is based on an obsolete revision."""


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


def private_path(value: str) -> Path:
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("use absolute private paths")
    path = Path(value).resolve()
    if path.is_relative_to(REPOSITORY) or REPOSITORY.is_relative_to(path):
        raise ValueError("private paths must be outside the repository")
    return path


def child(root: Path, *parts: str) -> Path:
    """Only fixed caller-generated components, never browser-supplied paths."""
    result = root
    for part in parts:
        if not part or Path(part).name != part or part in (".", ".."):
            raise ValueError("invalid path component")
        result = result / part
        if result.is_symlink() or not result.resolve().is_relative_to(root):
            raise ValueError("unsafe private file reference")
    return result


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def publish(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_json(path, record)


def _pair_keys(data: dict[str, Any]) -> set[tuple[Any, ...]]:
    return {
        (item["clip_id"], item["word_index"], item["sequence_id"], item["original_sha256"], tuple(tokens(item["word"])))
        for item in data["items"]
    }


class Session:
    def __init__(
        self, index: int, spec: dict[str, Any], directory: Path, state_root: Path
    ) -> None:
        self.index = index
        self.kind = spec["kind"]
        self.directory = directory
        self.sources: list[Path] = []
        self.manifests: list[dict[str, Any]] = []
        protected: list[Path] = []
        if self.kind == "annotation":
            source = private_path(spec["dataset"])
            manifest_path = child(source, "manifest.json")
            manifest = load_manifest(manifest_path)
            self.dataset_fingerprint = fingerprint(manifest)
            self.sources.append(source)
            self.manifests.append(manifest)
            protected.extend(private_path(root) for root in manifest["roots"].values())
            entries = [(0, item) for item in range(len(manifest["clips"]))]
            fingerprints = [digest(manifest_path)]
            seed = None
        elif self.kind == "listening":
            if (
                not isinstance(spec["runs"], list)
                or not spec["runs"]
                or type(spec["seed"]) is not int
            ):
                raise ValueError("listening sessions need runs and a seed")
            for value in spec["runs"]:
                source = private_path(value)
                child(source, "items.json")
                manifest = load_items(source)
                self.sources.append(source)
                self.manifests.append(manifest)
            first = self.manifests[0]
            if len({m["run_id"] for m in self.manifests}) != len(self.manifests):
                raise ValueError("duplicate listening run identity")
            if len(self.manifests) > 1 and (
                any(m["schema"] != 2 for m in self.manifests)
                or any(
                    m["dataset_id"] != first["dataset_id"]
                    or m["mode"] != first["mode"]
                    or m["min_letters"] != first["min_letters"]
                    or len(_pair_keys(m)) != len(m["items"])
                    or _pair_keys(m) != _pair_keys(first)
                    for m in self.manifests
                )
            ):
                raise ValueError("mixed runs require equivalent prepared targets")
            entries = [
                (run, item)
                for run, manifest in enumerate(self.manifests)
                for item in range(len(manifest["items"]))
            ]
            fingerprints = [
                digest(child(source, "items.json")) for source in self.sources
            ]
            seed = spec["seed"]
        else:
            raise ValueError("invalid session kind")
        for source in self.sources + protected:
            if state_root.is_relative_to(source) or source.is_relative_to(state_root):
                raise ValueError("state and input directories must be disjoint")
        identity = {
            "schema": 1,
            "kind": self.kind,
            "inputs": [str(source) for source in self.sources],
            "fingerprints": fingerprints,
            "seed": seed,
        }
        queue_file = child(directory, "queue.json")
        if queue_file.exists():
            previous = read_json(queue_file)
            if previous["identity"] != identity:
                raise ValueError("session inputs changed; use a new state directory")
            queue = [tuple(entry) for entry in previous["queue"]]
            if sorted(queue) != sorted(entries):
                raise ValueError("invalid saved session queue")
        else:
            queue = entries.copy()
            if seed is not None:
                random.Random(seed).shuffle(queue)
            publish(queue_file, {"identity": identity, "queue": queue})
        self.queue = queue
        self.audio_fingerprints: dict[Path, tuple[int, int, str]] = {}
        self.cursor_file = child(directory, "cursor.json")
        # Validate all existing state before allowing any editing.
        for item in range(len(queue)):
            self.record(item)

    def item(self, index: int) -> tuple[int, dict[str, Any]]:
        if not 0 <= index < len(self.queue):
            raise ValueError("invalid item number")
        run, item = self.queue[index]
        field = "clips" if self.kind == "annotation" else "items"
        return run, self.manifests[run][field][item]

    def record_path(self, index: int) -> Path:
        run, item = self.item(index)
        if self.kind == "annotation":
            return child(self.directory, "annotations", item["clip_id"] + ".json")
        return child(
            self.directory, f"run-{run + 1}", "judgments", item["item_id"] + ".json"
        )

    def audio(self, index: int, variant: str) -> Path:
        run, item = self.item(index)
        source = self.sources[run]
        if self.kind == "annotation" and variant == "original":
            path = child(source, "clips", item["clip_id"] + ".wav")
            expected = item["source_sha256"].lower()
        elif self.kind == "listening" and variant in ("original", "censored"):
            suffix = "_orig.wav" if variant == "original" else "_cut.wav"
            path = child(source, "audio", item["item_id"] + suffix)
            expected = item.get("original_sha256" if variant == "original" else "cut_sha256")
        else:
            raise ValueError("invalid audio variant")
        if not path.is_file():
            raise ValueError("missing audio file")
        if expected is not None:
            info = path.stat()
            cached = self.audio_fingerprints.get(path)
            signature = (info.st_size, info.st_mtime_ns, expected)
            if cached != signature:
                if digest(path) != expected:
                    raise ValueError("audio no longer matches its prepared identity")
                self.audio_fingerprints[path] = signature
        return path

    def duration(self, index: int) -> float:
        _, item = self.item(index)
        return item["duration_seconds" if self.kind == "annotation" else "clip_duration"]

    def validate(self, index: int, record: dict[str, Any]) -> None:
        run, item = self.item(index)
        if not isinstance(record, dict) or record.get("schema") != 2:
            raise ValueError("interface state requires schema 2")
        if type(record.get("ui_skipped")) is not bool or (
            record["ui_skipped"] and record.get("status") != "draft"
        ):
            raise ValueError("invalid skipped state")
        if self.kind == "annotation":
            if record.get("clip_id") != item["clip_id"]:
                raise ValueError("annotation identity mismatch")
            validate_annotation(record, self.duration(index), False)
            clip_binding(record, item, self.dataset_fingerprint)
            transcript = record.get("transcript")
            if not isinstance(transcript, str) or [
                word["text"] for word in record["words"]
            ] != _WORD.findall(transcript):
                raise ValueError("transcript and word records differ")
        else:
            validate_judgment(record, item, self.manifests[run]["run_id"])

    def record(self, index: int) -> tuple[dict[str, Any] | None, str]:
        path = self.record_path(index)
        if not path.exists():
            return None, ""
        raw = path.read_bytes()
        record = json.loads(raw)
        self.validate(index, record)
        return record, hashlib.sha256(raw).hexdigest()

    def status(self, index: int) -> dict[str, Any]:
        record, _ = self.record(index)
        if record is None:
            return {"status": "not-started", "uncertain": False}
        status = "skipped" if record["ui_skipped"] else record["status"]
        if self.kind == "annotation":
            uncertain = (
                "unknown" in (record["speaker"], record["overlap"], record["language"])
                or any(word["uncertain"] for word in record["words"])
            )
        else:
            uncertain = "unknown" in (record["residue"], record["neighbor_damage"])
        return {"status": status, "uncertain": uncertain}

    def cursor(self) -> int:
        if not self.cursor_file.exists():
            return 0
        value = read_json(self.cursor_file)["item"]
        if type(value) is not int or not 0 <= value < len(self.queue):
            raise ValueError("invalid saved cursor")
        return value

    def set_cursor(self, index: int) -> None:
        self.item(index)
        publish(self.cursor_file, {"item": index})

    def public(self) -> dict[str, Any]:
        return {
            "id": self.index,
            "kind": self.kind,
            "cursor": self.cursor(),
            "items": [self.status(i) for i in range(len(self.queue))],
        }

    def view(self, index: int) -> dict[str, Any]:
        _, item = self.item(index)
        record, revision = self.record(index)
        if self.kind == "annotation":
            fields = (
                "content", "language", "non_speech_kind", "speaker", "overlap",
                "quality_note", "transcript", "words",
            )
            values = {field: record[field] for field in fields} if record else {
                "content": None, "language": None, "non_speech_kind": None,
                "speaker": None, "overlap": None, "quality_note": "",
                "transcript": "", "words": [],
            }
        else:
            fields = ("residue", "neighbor_damage", "note", "human_boundary")
            values = {field: record[field] for field in fields} if record else {
                "residue": None, "neighbor_damage": None, "note": "",
                "human_boundary": None,
            }
        result = {
            "revision": revision,
            "values": values,
            "status": "not-started" if record is None else (
                "skipped" if record["ui_skipped"] else record["status"]
            ),
            "duration": self.duration(index),
        }
        if self.kind == "listening":
            result["target"] = item["word"]
        return result

    def save(self, index: int, payload: dict[str, Any]) -> dict[str, Any]:
        run, item = self.item(index)
        _, revision = self.record(index)
        if payload.get("revision") != revision:
            raise Conflict("saved item changed; reload before editing")
        status = payload.get("status")
        values = payload.get("values")
        if status not in ("draft", "complete", "skipped") or not isinstance(values, dict):
            raise ValueError("invalid save request")
        record: dict[str, Any] = {
            "schema": 2,
            "status": "complete" if status == "complete" else "draft",
            "ui_skipped": status == "skipped",
        }
        if self.kind == "annotation":
            fields = (
                "content", "language", "non_speech_kind", "speaker", "overlap",
                "quality_note", "transcript", "words",
            )
            if set(values) != set(fields):
                raise ValueError("invalid annotation fields")
            record.update(values)
            record.update(
                clip_id=item["clip_id"], annotated_at=timestamp(), overlap_spans=[],
                dataset_fingerprint=self.dataset_fingerprint,
                source_sha256=item["source_sha256"].lower(),
            )
        else:
            fields = ("residue", "neighbor_damage", "note", "human_boundary")
            if set(values) != set(fields):
                raise ValueError("invalid listening fields")
            record.update(values)
            record.update(
                item_id=item["item_id"], run_id=self.manifests[run]["run_id"],
                judged_at=timestamp(),
            )
        self.validate(index, record)
        if status == "complete":
            self.audio(index, "original")
            if self.kind == "listening":
                self.audio(index, "censored")
        publish(self.record_path(index), record)
        return self.view(index)


def preflight(configuration: Path, state: Path) -> dict[str, Any]:
    """Check every input boundary before creating even the writer lock."""
    config_path = private_path(str(configuration))
    root = private_path(str(state))
    config = read_json(config_path)
    if (
        not isinstance(config, dict)
        or config.get("schema") != 1
        or not isinstance(config.get("sessions"), list)
        or not config["sessions"]
    ):
        raise ValueError("invalid session configuration")
    protected = [config_path]
    for spec in config["sessions"]:
        if not isinstance(spec, dict):
            raise ValueError("invalid session configuration")
        if spec.get("kind") == "annotation":
            source = private_path(spec["dataset"])
            manifest = load_manifest(child(source, "manifest.json"))
            protected.extend([source, *(private_path(p) for p in manifest["roots"].values())])
        elif spec.get("kind") == "listening":
            if (
                not isinstance(spec.get("runs"), list)
                or not spec["runs"]
                or type(spec.get("seed")) is not int
            ):
                raise ValueError("invalid listening session")
            for value in spec["runs"]:
                source = private_path(value)
                child(source, "items.json")
                load_items(source)
                protected.append(source)
        else:
            raise ValueError("invalid session kind")
    if any(root.is_relative_to(p) or p.is_relative_to(root) for p in protected):
        raise ValueError("state and inputs must be disjoint")
    if root.exists():
        permitted = {".writer.lock", "session-count.json"}
        permitted.update(f"session-{i + 1}" for i in range(len(config["sessions"])))
        if not root.is_dir() or any(p.name not in permitted for p in root.iterdir()):
            raise ValueError("use a dedicated state directory")
        for entry in root.iterdir():
            child(root, entry.name)
    return config


class Sessions:
    def __init__(self, configuration: Path, state: Path) -> None:
        config = preflight(configuration, state)
        self.root = private_path(str(state))
        count = child(self.root, "session-count.json")
        if count.exists() and read_json(count)["count"] != len(config["sessions"]):
            raise ValueError("session configuration changed; use a new state directory")
        self.root.mkdir(parents=True, exist_ok=True)
        self.sessions = [
            Session(i, spec, child(self.root, f"session-{i + 1}"), self.root)
            for i, spec in enumerate(config["sessions"])
        ]
        if not count.exists():
            publish(count, {"count": len(self.sessions), "state_id": secrets.token_hex(16)})
        metadata = read_json(count)
        self.state_id = metadata.get("state_id")
        if not isinstance(self.state_id, str) or not re.fullmatch(r"[0-9a-f]{32}", self.state_id):
            raise ValueError("invalid state identity")

    def get(self, index: int) -> Session:
        if not 0 <= index < len(self.sessions):
            raise ValueError("invalid session number")
        return self.sessions[index]
