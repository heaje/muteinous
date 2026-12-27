import sys

import pytest

from scripts import qualify_speech, validate_installation


def test_validate_installation_performance_options_default_to_recommendations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_installation",
            "--root",
            "root",
            "--out",
            "out",
            "--tools-root",
            "tools",
            "--scan-only",
        ],
    )

    args = validate_installation._arguments()

    assert args.threads is None
    assert args.workers is None


def test_validate_installation_accepts_positive_performance_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_installation",
            "--root",
            "root",
            "--out",
            "out",
            "--tools-root",
            "tools",
            "--scan-only",
            "--threads",
            "3",
            "--workers",
            "5",
        ],
    )

    args = validate_installation._arguments()

    assert args.threads == 3
    assert args.workers == 5


@pytest.mark.parametrize(
    ("option", "value"),
    [("--threads", "0"), ("--workers", "0")],
)
def test_validate_installation_rejects_nonpositive_overrides(
    monkeypatch: pytest.MonkeyPatch, option: str, value: str
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_installation",
            "--root",
            "root",
            "--out",
            "out",
            "--tools-root",
            "tools",
            "--scan-only",
            option,
            value,
        ],
    )

    with pytest.raises(SystemExit):
        validate_installation._arguments()


def test_validate_installation_requires_tools_root_even_for_scan_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["validate_installation", "--root", "root", "--out", "out", "--scan-only"],
    )

    with pytest.raises(SystemExit):
        validate_installation._arguments()


def test_qualify_speech_keeps_its_threads_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["qualify_speech", "--models-root", "models", "--work", "work"],
    )

    args = qualify_speech._arguments()

    assert args.threads == 4
