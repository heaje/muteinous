"""Contract tests for human-reference JSON validation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from schema import (
    load_all_annotations,
    load_annotation,
    load_manifest,
    overlap_classification,
    validate_annotation,
    write_annotation_atomic,
)


def annotation(**changes: object) -> dict[str, object]:
    result: dict[str, object] = {
        "schema": 1,
        "clip_id": "c0001",
        "status": "complete",
        "content": "speech",
        "language": "english",
        "non_speech_kind": None,
        "speaker_count": 1,
        "overlap": False,
        "overlap_spans": [],
        "quality_note": "",
        "words": [
            {
                "text": "hello",
                "start": 0.1,
                "end": 0.5,
                "uncertain": False,
                "filler": False,
                "alternatives": [],
            }
        ],
        "annotated_at": "2026-12-09T12:00:00Z",
    }
    result.update(changes)
    return result


class SchemaTests(unittest.TestCase):
    def test_schema2_rejects_legacy_counts_and_invalid_classifications(self) -> None:
        valid = annotation()
        valid.update(schema=2, speaker="one", overlap="no")
        valid.pop("speaker_count")
        valid["overlap_spans"] = []
        validate_annotation(valid, 1.0, True)
        for changes in (
            {"speaker_count": 1},
            {"speaker": "many"},
            {"overlap": "sometimes"},
        ):
            with self.subTest(changes=changes):
                invalid = {**valid, **changes}
                with self.assertRaises(ValueError):
                    validate_annotation(invalid, 1.0, True)

    def test_legacy_overlap_classification_applies_only_to_speech(self) -> None:
        self.assertEqual(overlap_classification(annotation(overlap=True)), "yes")
        self.assertEqual(overlap_classification(annotation(overlap=False)), "no")
        non_speech = annotation(
            content="non-speech",
            language=None,
            non_speech_kind="effect",
            speaker_count=0,
            overlap=True,
            words=[],
        )
        self.assertIsNone(overlap_classification(non_speech))

    def test_valid_complete_speech_and_draft_with_unaligned_word(self) -> None:
        valid = annotation()
        self.assertIs(validate_annotation(valid, 1.0, True), valid)
        draft = annotation(
            status="draft",
            words=[{**annotation()["words"][0], "start": None, "end": None}],
        )
        self.assertIs(validate_annotation(draft, 1.0, False), draft)

    def test_rejects_invalid_ranges_and_unsorted_words(self) -> None:
        invalid = annotation(
            words=[
                {**annotation()["words"][0], "start": 0.6, "end": 0.8},
                {**annotation()["words"][0], "start": 0.2, "end": 0.3},
            ]
        )
        with self.assertRaises(ValueError):
            validate_annotation(invalid, 1.0, True)
        with self.assertRaises(ValueError):
            validate_annotation(
                annotation(
                    overlap_spans=[{"start": 0.0, "end": 1.1, "intelligible": True}]
                ),
                1.0,
                True,
            )

    def test_complete_content_rules_and_require_complete(self) -> None:
        non_speech = annotation(
            content="non-speech",
            language=None,
            non_speech_kind="silence",
            speaker_count=0,
            words=[],
        )
        validate_annotation(non_speech, 1.0, True)
        with self.assertRaises(ValueError):
            validate_annotation(annotation(status="draft"), 1.0, True)
        with self.assertRaises(ValueError):
            validate_annotation(annotation(words=[]), 1.0, True)

    def test_english_word_requires_scorable_token_only_when_complete(self) -> None:
        punctuation = annotation(
            words=[
                {
                    **annotation()["words"][0],
                    "text": "—",
                }
            ]
        )
        with self.assertRaisesRegex(ValueError, "alphanumeric token"):
            validate_annotation(punctuation, 1.0, True)

        hyphenated = annotation(
            words=[{**annotation()["words"][0], "text": "well-known"}]
        )
        validate_annotation(hyphenated, 1.0, True)

        draft = annotation(
            status="draft",
            words=[{**annotation()["words"][0], "text": "—"}],
        )
        validate_annotation(draft, 1.0, False)

    def test_complete_english_allows_null_timings_but_rejects_half_timing(self) -> None:
        word = annotation()["words"][0]
        untimed = annotation(words=[{**word, "start": None, "end": None}])
        validate_annotation(untimed, 1.0, True)

        half_timed = annotation(words=[{**word, "start": None}])
        with self.assertRaisesRegex(ValueError, "paired"):
            validate_annotation(half_timed, 1.0, True)

    def test_manifest_load_and_atomic_annotation_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            manifest = {
                "schema": 1,
                "seed": 2,
                "created": "2026-12-09T12:00:00Z",
                "roots": {"sample": str(directory.resolve())},
                "clips": [
                    {
                        "clip_id": "c0001",
                        "root": "sample",
                        "source_relative_path": "x.wav",
                        "source_sha256": "a" * 64,
                        "duration_seconds": 1.0,
                        "sample_rate": 16000,
                        "channels": 1,
                        "bits": 16,
                        "group": "sample",
                    }
                ],
            }
            manifest_path = directory / "manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            loaded = load_manifest(manifest_path)
            annotations = directory / "annotations"
            write_annotation_atomic(annotations, annotation())
            self.assertEqual(
                load_annotation(annotations / "c0001.json", 1.0)["clip_id"], "c0001"
            )
            self.assertEqual(
                load_all_annotations(annotations, loaded)[0]["clip_id"], "c0001"
            )
            manifest["clips"][0]["clip_id"] = "bad"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_manifest(manifest_path)


if __name__ == "__main__":
    unittest.main()
