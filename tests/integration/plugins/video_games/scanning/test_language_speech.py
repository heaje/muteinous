"""Persisted language evidence and known-unsupported speech skipping (#179).

Synthetic fixtures only; path-heuristic verdicts here do not qualify them on
real installations.
"""

from pathlib import Path

import pytest

from muteinous.core.filtering.language import LanguagePortion, LanguageVerdict
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult, speech_coverage
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.scanning.persistence import InstallationPersistence
from tests.integration.plugins.video_games.scanning.test_persistence import (
    _installation,
    _speech,
)
from tests.integration.plugins.video_games.scanning.test_scan import (
    write_ast,
    write_wav,
)
from tests.integration.plugins.video_games.scanning.test_speech import (
    FakeRecognizer,
    _queue,
)

pytestmark = pytest.mark.portable

SKIPPED = SpeechAssessmentKind.SKIPPED_UNSUPPORTED
RECOGNIZED = SpeechAssessmentKind.SPEECH_RECOGNIZED


def _roots(tmp_path: Path, *names: str) -> tuple[Path, Path]:
    root, storage = tmp_path / "original", tmp_path / "storage"
    storage.mkdir()
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        write_ast(root / name)
    return root, storage


def _scan(installation: InstallationPersistence, **evidence: object) -> ScanResult:
    job = installation.start_scan(**evidence)  # type: ignore[arg-type]
    assert installation.queue.drain(5)
    return installation.publish_scan(job)


def _kinds(speech: SpeechScanResult) -> dict[str, SpeechAssessmentKind]:
    return {key: item.kind for key, item in speech.assessments.items()}


def test_only_known_unsupported_clips_are_skipped_and_reported(
    tmp_path: Path,
) -> None:
    root, storage = _roots(
        tmp_path,
        "english/named.ast",
        "japanese/guessed.ast",
        "japanese/confirmed.ast",
        "plain.ast",
        "tagged.ast",
        "overridden.ast",
        "mixed.ast",
    )
    # Two seconds, over the fake pipeline's one-second clip limit.
    write_wav(root / "japanese/long.wav", data=bytes(16000))
    recognizer = FakeRecognizer()
    with _queue() as queue:
        installation = _installation(queue, root, storage)
        scan = _scan(
            installation,
            asset_hints={
                SourceAssetId("tagged.ast"): "ja",
                SourceAssetId("overridden.ast"): "ja",
            },
            segment_hints={
                "ast:japanese/confirmed.ast": "en",
                "ast:overridden.ast": "en",
            },
            portions={
                "ast:mixed.ast": (
                    LanguagePortion("en", audio=(0.0, 0.0001)),
                    LanguagePortion("ja", audio=(0.0001, 0.0002)),
                )
            },
        )
        speech = _speech(installation, scan, recognizer)
        assert installation.persistence.load_speech(
            speech.signature, installation.configuration
        ) == (scan, speech)

    assert {
        key: (item.kind, item.language) for key, item in speech.assessments.items()
    } == {
        "ast:english/named.ast": (RECOGNIZED, LanguageVerdict.ENGLISH),
        "ast:japanese/guessed.ast": (SKIPPED, LanguageVerdict.UNSUPPORTED),
        "ast:japanese/confirmed.ast": (RECOGNIZED, LanguageVerdict.ENGLISH),
        "ast:plain.ast": (RECOGNIZED, LanguageVerdict.UNKNOWN),
        "ast:tagged.ast": (SKIPPED, LanguageVerdict.UNSUPPORTED),
        "ast:overridden.ast": (RECOGNIZED, LanguageVerdict.ENGLISH),
        "ast:mixed.ast": (RECOGNIZED, LanguageVerdict.MIXED),
        "wav:japanese/long.wav": (SKIPPED, LanguageVerdict.UNSUPPORTED),
    }
    assert recognizer.calls == 5
    assert set(speech.analyses) == {
        key for key, kind in _kinds(speech).items() if kind == RECOGNIZED
    }
    assert set(speech.source_fingerprints) == set(scan.fingerprints)
    assert speech.complete
    assert speech_coverage(scan, speech) == {
        "speech-recognized": 5,
        "skipped-unsupported-language": 3,
        "language-unverified": 1,
        "unsupported/uninspected": 0,
    }


def test_rescan_keeps_evidence_only_for_unchanged_sources(tmp_path: Path) -> None:
    root, storage = _roots(tmp_path, "segment.ast", "asset.ast", "same.ast")
    with _queue() as queue:
        installation = _installation(queue, root, storage)
        scan = _scan(
            installation,
            asset_hints={SourceAssetId("asset.ast"): "ja"},
            segment_hints={"ast:segment.ast": "ja", "ast:same.ast": "ja"},
        )
        speech = _speech(installation, scan, FakeRecognizer())
        assert set(_kinds(speech).values()) == {SKIPPED}

    with _queue() as queue:
        installation = _installation(queue, root, storage)
        assert _scan(installation) == scan

    write_ast(root / "segment.ast", left=44)
    write_ast(root / "asset.ast", left=45)
    recognizer = FakeRecognizer()
    with _queue() as queue:
        installation = _installation(queue, root, storage)
        refreshed = _scan(installation)
        updated = _speech(installation, refreshed, recognizer)

    assert refreshed.asset_language_hints == {}
    assert refreshed.segment_language_hints == {"ast:same.ast": "ja"}
    assert _kinds(updated) == {
        "ast:segment.ast": RECOGNIZED,
        "ast:asset.ast": RECOGNIZED,
        "ast:same.ast": SKIPPED,
    }
    assert recognizer.calls == 2


def test_new_evidence_changes_eligibility_and_reuses_only_analyzed_clips(
    tmp_path: Path,
) -> None:
    root, storage = _roots(tmp_path, "first.ast", "second.ast")
    with _queue() as queue:
        installation = _installation(queue, root, storage)
        # Evidence naming nothing the scan verified is not recorded.
        unhinted = _scan(
            installation,
            asset_hints={SourceAssetId("missing.ast"): "ja"},
            segment_hints={"ast:missing.ast": "ja"},
        )
        assert not unhinted.asset_language_hints
        assert not unhinted.segment_language_hints
        original = _speech(installation, unhinted, FakeRecognizer())

        hinted = _scan(installation, segment_hints={"ast:first.ast": "ja"})
        unused = FakeRecognizer()
        skipped = _speech(installation, hinted, unused)
        assert unused.calls == 0
        assert _kinds(skipped) == {
            "ast:first.ast": SKIPPED,
            "ast:second.ast": RECOGNIZED,
        }
        assert set(skipped.analyses) == {"ast:second.ast"}

        # An explicitly empty mapping withdraws the earlier hint.
        cleared = _scan(installation, segment_hints={})
        recognizer = FakeRecognizer()
        restored = _speech(installation, cleared, recognizer)

    assert recognizer.calls == 1
    assert restored == original


def test_skip_failure_and_stale_source_stay_distinct(tmp_path: Path) -> None:
    root, storage = _roots(
        tmp_path, "plain.ast", "japanese/kept.ast", "japanese/changed.ast"
    )
    with _queue() as queue:
        installation = _installation(queue, root, storage)
        scan = _scan(installation)
        write_ast(root / "japanese/changed.ast", left=44)
        speech = _speech(installation, scan, FakeRecognizer("clip"))

    assert {
        key: (item.kind, item.language) for key, item in speech.assessments.items()
    } == {
        "ast:plain.ast": (SpeechAssessmentKind.FAILED, LanguageVerdict.UNKNOWN),
        "ast:japanese/kept.ast": (SKIPPED, LanguageVerdict.UNSUPPORTED),
        "ast:japanese/changed.ast": (SpeechAssessmentKind.STALE_SOURCE, None),
    }
    assert speech_coverage(scan, speech)["language-unverified"] == 1
    assert not speech.complete
