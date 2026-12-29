"""Canonical version-one payloads for edit-outcome bases."""

from __future__ import annotations

from collections.abc import Mapping

from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.models.source import SourceAssetId, SourceFingerprint

from ._filesystem import StorageError, canonical_json, is_digest, read_json
from .scan_payloads import _text


def edit_basis_value(basis: EditBasis) -> dict[str, object]:
    if basis.edits is None:
        raise StorageError("Incomplete edit basis cannot be persisted")
    return {
        "schema": 1,
        "content_id": basis.content_id,
        "audio_settings": basis.audio_settings,
        "language_rules": basis.language_rules,
        "language_outcome": basis.language_outcome,
        "edits": basis.edits,
        "sources": {str(key): str(value) for key, value in basis.sources.items()},
    }


def decode_edit_basis(raw: bytes) -> EditBasis:
    try:
        value = read_json(raw)
        if type(value["schema"]) is not int or value["schema"] != 1:
            raise ValueError("Invalid edit basis schema")
        if (
            value["audio_settings"] is not None
            and not is_digest(value["audio_settings"])
        ) or any(
            not is_digest(value[key])
            for key in ("language_rules", "language_outcome", "edits")
        ):
            raise ValueError("Invalid edit basis digest")
        sources = value["sources"]
        if not isinstance(sources, Mapping):
            raise ValueError("Invalid source fingerprints")
        basis = EditBasis(
            _text(value["content_id"]),
            value["audio_settings"],
            value["language_rules"],
            value["language_outcome"],
            value["edits"],
            {
                SourceAssetId(_text(key)): SourceFingerprint(_text(fp))
                for key, fp in sources.items()
            },
        )
        if canonical_json(edit_basis_value(basis)) != raw:
            raise ValueError("Noncanonical edit basis payload")
        return basis
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise StorageError("Invalid persisted edit basis") from exc
