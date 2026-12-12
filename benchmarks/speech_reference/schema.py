"""Load and validate private human-reference manifests and annotations."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

CONTENT_VALUES = frozenset({"speech", "non-speech"})
LANGUAGE_VALUES = frozenset({"english", "unsupported", "mixed", "unknown"})
NON_SPEECH_KIND_VALUES = frozenset(
    {"silence", "effect", "music", "vocal-effort", "ambience", "other"}
)
ANNOTATION_STATUSES = frozenset({"draft", "complete"})
SPEAKER_VALUES = frozenset({"one", "multiple", "unknown"})
OVERLAP_VALUES = frozenset({"yes", "no", "unknown"})
_ALPHANUMERIC_TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)?")


def _json(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as source:
            return json.load(source)
    except (OSError, json.JSONDecodeError, UnicodeError) as error:
        raise ValueError("invalid JSON file") from error


def _mapping(value: Any) -> bool:
    return isinstance(value, dict)


def _finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def fingerprint(value: Any) -> str:
    """Canonical private identity of a manifest or annotation record."""
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    ).hexdigest()


def clip_binding(
    record: dict[str, Any], clip: dict[str, Any], dataset: str, *, required: bool = False
) -> bool:
    """Legacy unbound evidence is readable for pilot use, never held-out evidence."""
    expected = {
        "dataset_fingerprint": dataset,
        "source_sha256": clip["source_sha256"].lower(),
    }
    if not any(key in record for key in expected):
        if required:
            raise ValueError("missing dataset/audio identity")
        return False
    if any(record.get(key) != value for key, value in expected.items()):
        raise ValueError("dataset/audio identity mismatch")
    return True


def reference_binding(
    record: dict[str, Any], annotation: dict[str, Any], *, required: bool = False
) -> bool:
    if "reference_fingerprint" not in record:
        if required:
            raise ValueError("missing reference annotation identity")
        return False
    if record["reference_fingerprint"] != fingerprint(annotation):
        raise ValueError("reference annotation identity mismatch")
    return True


def run_binding(
    metadata: dict[str, Any] | None, dataset: str, hypotheses_id: str,
    *, required: bool = False,
) -> bool:
    expected = {"dataset_fingerprint": dataset, "hypotheses_id": hypotheses_id}
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("invalid run metadata")
    if metadata is None or not any(key in metadata for key in expected):
        if required:
            raise ValueError("missing hypothesis run identity")
        return False
    if any(metadata.get(key) != value for key, value in expected.items()):
        raise ValueError("hypothesis run identity mismatch")
    return True


def load_manifest(path: str | Path) -> dict[str, Any]:
    manifest = _json(Path(path))
    if (
        not _mapping(manifest)
        or type(manifest.get("schema")) is not int
        or manifest["schema"] != 1
    ):
        raise ValueError("invalid manifest schema")
    if isinstance(manifest.get("seed"), bool) or not isinstance(
        manifest.get("seed"), int
    ):
        raise ValueError("invalid manifest seed")
    if not isinstance(manifest.get("created"), str):
        raise ValueError("invalid manifest creation time")
    try:
        created = datetime.fromisoformat(manifest["created"].replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("invalid manifest creation time") from error
    if created.utcoffset() is None or created.utcoffset().total_seconds() != 0:
        raise ValueError("invalid manifest creation time")
    roots = manifest.get("roots")
    clips = manifest.get("clips")
    if not _mapping(roots) or not roots or not isinstance(clips, list):
        raise ValueError("invalid manifest roots or clips")
    for label, root in roots.items():
        if (
            not isinstance(label, str)
            or not label
            or not isinstance(root, str)
            or not Path(root).is_absolute()
        ):
            raise ValueError("invalid manifest root")
    seen: set[str] = set()
    for clip in clips:
        if not _mapping(clip):
            raise ValueError("invalid manifest clip")
        clip_id = clip.get("clip_id")
        if (
            not isinstance(clip_id, str)
            or not re.fullmatch(r"c\d{4,}", clip_id)
            or clip_id in seen
        ):
            raise ValueError("invalid or duplicate clip id")
        seen.add(clip_id)
        if clip.get("root") not in roots:
            raise ValueError("unknown clip root")
        if not all(
            isinstance(clip.get(key), str) for key in ("source_relative_path", "group")
        ):
            raise ValueError("invalid clip path or group")
        digest = clip.get("source_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            raise ValueError("invalid clip hash")
        if (
            not _finite_number(clip.get("duration_seconds"))
            or clip["duration_seconds"] < 0
        ):
            raise ValueError("invalid clip duration")
        if any(
            isinstance(clip.get(key), bool)
            or not isinstance(clip.get(key), int)
            or clip[key] <= 0
            for key in ("sample_rate", "channels", "bits")
        ):
            raise ValueError("invalid clip audio format")
    return manifest


def validate_annotation(
    obj: Any, duration_seconds: float, require_complete: bool
) -> dict[str, Any]:
    if not _mapping(obj) or type(obj.get("schema")) is not int or obj["schema"] not in (1, 2):
        raise ValueError("invalid annotation schema")
    legacy = obj["schema"] == 1
    if not _finite_number(duration_seconds) or duration_seconds < 0:
        raise ValueError("invalid clip duration")
    if not isinstance(obj.get("clip_id"), str) or not re.fullmatch(
        r"c\d{4,}", obj["clip_id"]
    ):
        raise ValueError("invalid annotation clip id")
    if (
        not isinstance(obj.get("status"), str)
        or obj["status"] not in ANNOTATION_STATUSES
    ):
        raise ValueError("invalid annotation status")
    content = obj.get("content")
    if not (not legacy and obj["status"] == "draft" and content is None) and (
        not isinstance(content, str) or content not in CONTENT_VALUES
    ):
        raise ValueError("invalid annotation content")
    if obj.get("language") is not None and (
        not isinstance(obj["language"], str) or obj["language"] not in LANGUAGE_VALUES
    ):
        raise ValueError("invalid annotation language")
    if obj.get("non_speech_kind") is not None and (
        not isinstance(obj["non_speech_kind"], str)
        or obj["non_speech_kind"] not in NON_SPEECH_KIND_VALUES
    ):
        raise ValueError("invalid non-speech kind")
    speaker_count = obj.get("speaker_count")
    if legacy:
        if (
            isinstance(speaker_count, bool)
            or not isinstance(speaker_count, int)
            or speaker_count < 0
        ):
            raise ValueError("invalid speaker count")
        if not isinstance(obj.get("overlap"), bool):
            raise ValueError("invalid overlap flag")
    else:
        speaker = obj.get("speaker")
        overlap = obj.get("overlap")
        if speaker is not None and (
            not isinstance(speaker, str) or speaker not in SPEAKER_VALUES
        ):
            raise ValueError("invalid speaker classification")
        if overlap is not None and (
            not isinstance(overlap, str) or overlap not in OVERLAP_VALUES
        ):
            raise ValueError("invalid overlap classification")
        if "speaker_count" in obj:
            raise ValueError("schema 2 does not use speaker_count")
    if not isinstance(obj.get("quality_note"), str) or len(obj["quality_note"]) > 500:
        raise ValueError("invalid quality note")
    if not isinstance(obj.get("annotated_at"), str) or not obj["annotated_at"]:
        raise ValueError("invalid annotation time")
    spans = obj.get("overlap_spans")
    if not isinstance(spans, list):
        raise ValueError("invalid overlap spans")
    for span in spans:
        if (
            not _mapping(span)
            or not _finite_number(span.get("start"))
            or not _finite_number(span.get("end"))
            or not 0 <= span["start"] < span["end"] <= duration_seconds
            or not isinstance(span.get("intelligible"), bool)
        ):
            raise ValueError("invalid overlap span")
    words = obj.get("words")
    if not isinstance(words, list):
        raise ValueError("invalid words")
    previous_start = -math.inf
    for word in words:
        if (
            not _mapping(word)
            or not isinstance(word.get("text"), str)
            or not word["text"]
        ):
            raise ValueError("invalid word")
        if not isinstance(word.get("uncertain"), bool) or not isinstance(
            word.get("filler"), bool
        ):
            raise ValueError("invalid word flags")
        if not isinstance(word.get("alternatives"), list) or any(
            not isinstance(item, str) for item in word["alternatives"]
        ):
            raise ValueError("invalid word alternatives")
        start, end = word.get("start"), word.get("end")
        if (start is None) != (end is None):
            raise ValueError("word timings must be paired")
        if start is not None:
            if (
                not _finite_number(start)
                or not _finite_number(end)
                or not 0 <= start < end <= duration_seconds
            ):
                raise ValueError("invalid word timing")
            if start < previous_start:
                raise ValueError("words must be sorted by start")
            previous_start = start
    if require_complete and obj["status"] != "complete":
        raise ValueError("annotation is not complete")
    if obj["status"] == "complete":
        if obj["content"] == "non-speech":
            if (
                obj.get("language") is not None
                or obj.get("non_speech_kind") is None
                or words
                or (speaker_count != 0 if legacy else obj.get("speaker") is not None or obj.get("overlap") is not None)
            ):
                raise ValueError("incomplete non-speech annotation")
        elif (
            obj.get("language") is None
            or obj.get("non_speech_kind") is not None
            or (speaker_count < 1 if legacy else obj.get("speaker") is None or obj.get("overlap") is None)
        ):
            raise ValueError("incomplete speech annotation")
        elif obj["language"] == "english":
            if not words:
                raise ValueError("English annotation requires words")
            if any(
                not _ALPHANUMERIC_TOKEN.findall(word["text"].casefold())
                for word in words
            ):
                raise ValueError("English word text must contain an alphanumeric token")
    return obj


def speaker_classification(annotation: dict[str, Any]) -> str | None:
    """Interpret legacy counts without inventing counts for new annotations."""
    if annotation["content"] != "speech":
        return None
    if annotation["schema"] == 1:
        return "one" if annotation["speaker_count"] == 1 else "multiple"
    return annotation["speaker"]


def overlap_classification(annotation: dict[str, Any]) -> str | None:
    """Overlap applies only to speech; legacy flags on non-speech are ignored."""
    if annotation["content"] != "speech":
        return None
    if annotation["schema"] == 1:
        return "yes" if annotation["overlap"] else "no"
    return annotation["overlap"]


def load_annotation(path: str | Path, duration_seconds: float) -> dict[str, Any]:
    return validate_annotation(
        _json(Path(path)), duration_seconds, require_complete=False
    )


def write_annotation_atomic(directory: str | Path, obj: dict[str, Any]) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    clip_id = obj.get("clip_id")
    if not isinstance(clip_id, str) or not re.fullmatch(r"c\d{4,}", clip_id):
        raise ValueError("invalid annotation clip id")
    destination = directory / f"{clip_id}.json"
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=directory, suffix=".tmp", delete=False
        ) as output:
            temporary = output.name
            json.dump(obj, output, ensure_ascii=False, allow_nan=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, destination)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)
    return destination


def load_all_annotations(
    directory: str | Path, manifest: dict[str, Any]
) -> list[dict[str, Any]]:
    annotations = []
    for clip in manifest["clips"]:
        annotation = load_annotation(
            Path(directory) / f"{clip['clip_id']}.json", clip["duration_seconds"]
        )
        if annotation["clip_id"] != clip["clip_id"]:
            raise ValueError("annotation clip id does not match manifest")
        annotations.append(annotation)
    return annotations
