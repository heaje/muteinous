"""Private, single-writer session state for the speech-reference interface."""

from __future__ import annotations

import hashlib
import json
import math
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


def empty_word() -> dict[str, Any]:
    return {"text": "", "start": None, "end": None, "state": "marked"}


def validate_boundary_record(record: dict[str, Any], item: dict[str, Any], duration: float, dataset_fingerprint: str) -> None:
    if (
        not isinstance(record, dict) or record.get("schema") != "boundary-study" or record.get("version") != 1
        or record.get("clip_id") != item["clip_id"]
        or record.get("source_sha256") != item["source_sha256"].lower()
        or record.get("dataset_fingerprint") != dataset_fingerprint
        or record.get("status") not in ("draft", "complete", "skipped")
        or record.get("skip_reason") not in (None, "no-speech", "non-english", "unintelligible", "other")
    ):
        raise ValueError("invalid boundary-study record")
    for name in ("left", "target", "right"):
        word = record.get(name)
        if not isinstance(word, dict) or set(word) != {"text", "start", "end", "state"}:
            raise ValueError("invalid boundary-study word")
        if not isinstance(word["text"], str) or word["state"] not in ("marked", "absent", "uncertain"):
            raise ValueError("invalid boundary-study word")
        start, end = word["start"], word["end"]
        if (start is None) != (end is None):
            raise ValueError("word boundaries must be paired")
        if start is not None and (
            type(start) not in (int, float) or type(end) not in (int, float)
            or not math.isfinite(start) or not math.isfinite(end)
            or not 0 <= start < end <= duration
        ):
            raise ValueError("invalid word boundaries")
        if word["state"] in ("absent", "uncertain") and (word["text"] or start is not None):
            raise ValueError("absent or uncertain words cannot have text or boundaries")
    if record["status"] == "skipped":
        if record["skip_reason"] is None:
            raise ValueError("skipped records need a reason")
    elif record["skip_reason"] is not None:
        raise ValueError("only skipped records have a skip reason")
    if record["status"] == "complete":
        target = record["target"]
        if not target["text"].strip() or target["state"] != "marked" or target["start"] is None:
            raise ValueError("complete boundary study needs a timed target word")
        for name in ("left", "right"):
            word = record[name]
            if word["state"] == "marked" and (not word["text"].strip() or word["start"] is None):
                raise ValueError("complete boundary study needs timed neighbor words or explicit absent/uncertain")


def validate_assisted_record(
    record: dict[str, Any], item: dict[str, Any], duration: float,
    dataset_fingerprint: str, proposal: dict[str, Any], source: dict[str, Any],
) -> None:
    if (
        not isinstance(record, dict)
        or record.get("schema") != "assisted-diagnostic"
        or record.get("version") != 1
        or record.get("clip_id") != item["clip_id"]
        or record.get("source_sha256") != item["source_sha256"].lower()
        or record.get("dataset_fingerprint") != dataset_fingerprint
        or record.get("proposal") != source
        or record.get("proposal_words") != proposal.get("words", [])
        or record.get("assisted") is not True
        or record.get("status") not in ("draft", "complete", "skipped")
    ):
        raise ValueError("invalid assisted diagnostic record")
    if record.get("skip_reason") not in (None, "no-speech", "non-english", "unintelligible", "other"):
        raise ValueError("invalid assisted diagnostic skip reason")
    corrections = record.get("corrections")
    words = proposal.get("words", [])
    if not isinstance(corrections, list) or len(corrections) != len(words):
        raise ValueError("corrections must retain every proposed word")
    for correction, original in zip(corrections, words, strict=True):
        if not isinstance(correction, dict) or set(correction) != {
            "text", "start", "end"
        }:
            raise ValueError("invalid assisted word correction")
        if not isinstance(correction["text"], str) or not correction["text"].strip():
            raise ValueError("corrected words need text")
        start, end = correction["start"], correction["end"]
        if (start is None) != (end is None):
            raise ValueError("corrected boundaries must be paired")
        if start is not None and (
            type(start) not in (int, float) or type(end) not in (int, float)
            or not math.isfinite(start) or not math.isfinite(end)
            or not 0 <= start < end <= duration
        ):
            raise ValueError("invalid corrected boundaries")
    if record["status"] == "skipped":
        if record["skip_reason"] is None:
            raise ValueError("skipped records need a reason")
    elif record["skip_reason"] is not None:
        raise ValueError("only skipped records have a skip reason")
    if record["status"] == "complete" and (
        not corrections or any(word["start"] is None for word in corrections)
    ):
        raise ValueError("complete assisted records need timed words")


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
        self.assisted_proposals: dict[str, dict[str, Any]] = {}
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
        elif self.kind == "boundary-study":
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
        elif self.kind == "assisted-diagnostic":
            source = private_path(spec["dataset"])
            manifest_path = child(source, "manifest.json")
            manifest = load_manifest(manifest_path)
            self.dataset_fingerprint = fingerprint(manifest)
            self.sources.append(source)
            self.manifests.append(manifest)
            protected.extend(private_path(root) for root in manifest["roots"].values())
            hypotheses_path = private_path(spec["hypotheses"])
            run_path = private_path(spec["run_metadata"])
            if hypotheses_path.name != "hypotheses.jsonl" or run_path.name != "run.json":
                raise ValueError("assisted diagnostic requires hypotheses.jsonl and run.json")
            if hypotheses_path.parent != run_path.parent:
                raise ValueError("hypotheses and run metadata must share a directory")
            metadata = read_json(run_path)
            if (
                not isinstance(metadata, dict)
                or metadata.get("schema") != 1
                or metadata.get("mode") != "asr"
                or metadata.get("dataset_fingerprint") != self.dataset_fingerprint
                or not isinstance(metadata.get("model_identities"), dict)
                or not {"recognizer", "aligner"} <= set(metadata["model_identities"])
            ):
                raise ValueError("hypothesis run metadata does not match the dataset")
            self.assisted_source = {
                "mode": metadata.get("mode"),
                "model_identities": metadata["model_identities"],
                "run_metadata_id": digest(run_path),
                "hypotheses_id": metadata.get("hypotheses_id"),
            }
            records: dict[str, dict[str, Any]] = {}
            for line in hypotheses_path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                if (
                    not isinstance(row, dict)
                    or row.get("dataset_fingerprint") != self.dataset_fingerprint
                    or not isinstance(row.get("clip_id"), str)
                    or row["clip_id"] in records
                    or not isinstance(row.get("words"), list)
                ):
                    raise ValueError("invalid or duplicate hypothesis record")
                records[row["clip_id"]] = row
            self.assisted_proposals = records
            if metadata.get("hypotheses_id") != digest(hypotheses_path):
                raise ValueError("hypotheses file does not match run metadata")
            entries = [(0, item) for item in range(len(manifest["clips"]))]
            fingerprints = [digest(manifest_path), digest(hypotheses_path), digest(run_path)]
            protected.extend([hypotheses_path, run_path])
            seed = None
        else:
            raise ValueError("invalid session kind")
        for source in self.sources + protected:
            if state_root.is_relative_to(source) or source.is_relative_to(state_root):
                raise ValueError("state and input directories must be disjoint")
        if self.kind in ("boundary-study", "assisted-diagnostic") and directory.exists():
            allowed = {
                "queue.json", "cursor.json",
                "boundary-study" if self.kind == "boundary-study" else "assisted-diagnostic",
            }
            if any(entry.name not in allowed for entry in directory.iterdir()):
                raise ValueError("boundary-study requires a dedicated state directory")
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
        field = "items" if self.kind == "listening" else "clips"
        return run, self.manifests[run][field][item]

    def record_path(self, index: int) -> Path:
        run, item = self.item(index)
        if self.kind == "annotation":
            return child(self.directory, "annotations", item["clip_id"] + ".json")
        if self.kind == "boundary-study":
            return child(self.directory, "boundary-study", item["clip_id"] + ".json")
        if self.kind == "assisted-diagnostic":
            return child(self.directory, "assisted-diagnostic", item["clip_id"] + ".json")
        return child(
            self.directory, f"run-{run + 1}", "judgments", item["item_id"] + ".json"
        )

    def audio(self, index: int, variant: str) -> Path:
        run, item = self.item(index)
        source = self.sources[run]
        if self.kind in ("annotation", "boundary-study", "assisted-diagnostic") and variant == "original":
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
        return item["clip_duration" if self.kind == "listening" else "duration_seconds"]

    def validate(self, index: int, record: dict[str, Any]) -> None:
        run, item = self.item(index)
        expected_schema = (
            "boundary-study" if self.kind == "boundary-study"
            else "assisted-diagnostic" if self.kind == "assisted-diagnostic" else 2
        )
        if not isinstance(record, dict) or record.get("schema") != expected_schema:
            raise ValueError("interface state requires schema 2")
        if self.kind not in ("boundary-study", "assisted-diagnostic") and (type(record.get("ui_skipped")) is not bool or (
            record["ui_skipped"] and record.get("status") != "draft"
        )):
            raise ValueError("invalid skipped state")
        if self.kind == "boundary-study":
            validate_boundary_record(record, item, self.duration(index), self.dataset_fingerprint)
        elif self.kind == "assisted-diagnostic":
            validate_assisted_record(
                record, item, self.duration(index), self.dataset_fingerprint,
                self.assisted_proposal(index), self.assisted_source,
            )
        elif self.kind == "annotation":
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
        status = record["status"] if self.kind in ("boundary-study", "assisted-diagnostic") else (
            "skipped" if record["ui_skipped"] else record["status"]
        )
        if self.kind in ("boundary-study", "assisted-diagnostic"):
            if self.kind == "assisted-diagnostic":
                return {"status": status, "uncertain": False}
            uncertain = any(record[name]["state"] == "uncertain" for name in ("left", "target", "right"))
        elif self.kind == "annotation":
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

    def assisted_proposal(self, index: int) -> dict[str, Any]:
        _, item = self.item(index)
        proposal = self.assisted_proposals.get(item["clip_id"])
        if (
            proposal is None
            or proposal.get("source_sha256") != item["source_sha256"].lower()
            or proposal.get("mode") != "asr"
            or proposal.get("assessment_kind") in ("failed", "not-assessed")
        ):
            return {"words": []}
        words = proposal["words"]
        for word in words:
            if (
                not isinstance(word, dict)
                or not isinstance(word.get("word"), str)
                or not word["word"].strip()
                or (word.get("start") is None) != (word.get("end") is None)
            ):
                raise ValueError("invalid proposed word")
            start, end = word.get("start"), word.get("end")
            if start is not None and (
                type(start) not in (int, float) or type(end) not in (int, float)
                or not math.isfinite(start) or not math.isfinite(end)
                or not 0 <= start < end <= self.duration(index)
            ):
                raise ValueError("invalid proposed word timing")
        return proposal

    def view(self, index: int) -> dict[str, Any]:
        _, item = self.item(index)
        record, revision = self.record(index)
        if self.kind == "assisted-diagnostic":
            proposal = self.assisted_proposal(index)
            values = {
                "corrections": record["corrections"] if record else [
                    {"text": word["word"], "start": word["start"], "end": word["end"]}
                    for word in proposal["words"]
                ],
                "skip_reason": record["skip_reason"] if record else None,
            }
        elif self.kind == "boundary-study":
            values = {field: record[field] for field in ("skip_reason", "left", "target", "right")} if record else {
                "skip_reason": None, "left": empty_word(), "target": empty_word(),
                "right": empty_word(),
            }
        elif self.kind == "annotation":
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
                record["status"] if self.kind in ("boundary-study", "assisted-diagnostic") else (
                    "skipped" if record["ui_skipped"] else record["status"]
                )
            ),
            "duration": self.duration(index),
        }
        if self.kind == "listening":
            result["target"] = item["word"]
        if self.kind == "assisted-diagnostic":
            proposal = self.assisted_proposal(index)
            result["proposal"] = {
                "words": proposal["words"],
                "source": "Local ASR + word aligner proposal; aligner identity concealed",
                "assessment_kind": proposal.get("assessment_kind"),
            }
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
            "schema": (
                "boundary-study" if self.kind == "boundary-study"
                else "assisted-diagnostic" if self.kind == "assisted-diagnostic" else 2
            ),
            "status": status if self.kind in ("boundary-study", "assisted-diagnostic") else (
                "complete" if status == "complete" else "draft"
            ),
        }
        if self.kind not in ("boundary-study", "assisted-diagnostic"):
            record["ui_skipped"] = status == "skipped"
        if self.kind == "assisted-diagnostic":
            if set(values) != {"corrections", "skip_reason"}:
                raise ValueError("invalid assisted diagnostic fields")
            record.update(
                version=1,
                clip_id=item["clip_id"],
                source_sha256=item["source_sha256"].lower(),
                dataset_fingerprint=self.dataset_fingerprint,
                proposal=self.assisted_source,
                proposal_words=self.assisted_proposal(index)["words"],
                corrections=values["corrections"],
                skip_reason=values["skip_reason"] if status == "skipped" else None,
                assisted=True,
            )
        elif self.kind == "boundary-study":
            if set(values) != {"skip_reason", "left", "target", "right"}:
                raise ValueError("invalid boundary-study fields")
            record.update(values)
            record["skip_reason"] = values["skip_reason"] if status == "skipped" else None
            record.update(
                version=1, clip_id=item["clip_id"],
                source_sha256=item["source_sha256"].lower(),
                dataset_fingerprint=self.dataset_fingerprint,
            )
        elif self.kind == "annotation":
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
        if spec.get("kind") in ("annotation", "boundary-study"):
            source = private_path(spec["dataset"])
            manifest = load_manifest(child(source, "manifest.json"))
            protected.extend([source, *(private_path(p) for p in manifest["roots"].values())])
        elif spec.get("kind") == "assisted-diagnostic":
            source = private_path(spec["dataset"])
            manifest = load_manifest(child(source, "manifest.json"))
            hypotheses = private_path(spec["hypotheses"])
            metadata = private_path(spec["run_metadata"])
            if (
                hypotheses.name != "hypotheses.jsonl"
                or metadata.name != "run.json"
                or hypotheses.parent != metadata.parent
            ):
                raise ValueError("invalid assisted diagnostic prediction paths")
            run = read_json(metadata)
            if (
                not isinstance(run, dict)
                or run.get("schema") != 1
                or run.get("mode") != "asr"
                or run.get("dataset_fingerprint") != fingerprint(manifest)
                or run.get("hypotheses_id") != digest(hypotheses)
                or not isinstance(run.get("model_identities"), dict)
                or not {"recognizer", "aligner"} <= set(run["model_identities"])
            ):
                raise ValueError("assisted diagnostic predictions are not bound to this dataset")
            protected.extend([
                source, *(private_path(p) for p in manifest["roots"].values()),
                hypotheses, metadata,
            ])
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
    isolated_kinds = ("boundary-study", "assisted-diagnostic")
    if any(spec["kind"] in isolated_kinds for spec in config["sessions"]) and (
        len(config["sessions"]) != 1 or config["sessions"][0]["kind"] not in isolated_kinds
    ):
        raise ValueError("research sessions must own a separate state directory")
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
