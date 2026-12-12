"""Check canonical decisions, coverage, indexes and compatibility targets."""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECISIONS = ROOT / "docs/architecture/decisions.md"
COVERAGE = ROOT / "docs/architecture/decision-coverage.md"

# Count only real definitions and table rows. Detect malformed ID-like entries
# separately, including nonnumeric IDs and separators misplaced inside IDs.
DECISION_HEADING = re.compile(r"^#{2,6}[ \t]+D(0*[1-9]\d*)[ \t]+[—–-]", re.MULTILINE)
DECISION_CANDIDATE = re.compile(
    r"^#{2,6}[ \t]+D(?:[ \t_-]*\d|[A-Za-z]+[ \t]+[—–:-])",
    re.MULTILINE,
)
COVERAGE_ROW = re.compile(r"^\|[ \t]*D(0*[1-9]\d*)[ \t]*\|", re.MULTILINE)
COVERAGE_CANDIDATE = re.compile(
    r"^\|[ \t]*D(?!ecision[ \t]*\|)[^|\r\n]*\|", re.MULTILINE
)


def _ids(text: str, pattern: re.Pattern[str]) -> Counter[int]:
    return Counter(int(match) for match in pattern.findall(text))


def _format_ids(ids: set[int]) -> str:
    return ", ".join(f"D{number:02d}" for number in sorted(ids))


def _malformed_entries(
    text: str, candidate: re.Pattern[str], valid: re.Pattern[str], label: str
) -> list[str]:
    return [
        f"{label} at line {number}: {line}"
        for number, line in enumerate(text.splitlines(), 1)
        if candidate.match(line) and not valid.match(line)
    ]


def validate(decisions: str, coverage: str) -> list[str]:
    """Return all ID integrity failures, including malformed or duplicate entries."""
    log_ids = _ids(decisions, DECISION_HEADING)
    ledger_ids = _ids(coverage, COVERAGE_ROW)
    errors = _malformed_entries(
        decisions, DECISION_CANDIDATE, DECISION_HEADING, "Malformed decision heading"
    )
    errors.extend(
        _malformed_entries(
            coverage, COVERAGE_CANDIDATE, COVERAGE_ROW, "Malformed coverage row"
        )
    )
    if not log_ids:
        errors.append("No numbered decision headings found in the decision log")
    if not ledger_ids:
        errors.append("No numbered decision rows found in the coverage ledger")
    for label, counts in (("Decision log", log_ids), ("Coverage ledger", ledger_ids)):
        duplicates = {number for number, count in counts.items() if count > 1}
        if duplicates:
            errors.append(f"{label} has duplicate IDs: {_format_ids(duplicates)}")
    missing = set(log_ids) - set(ledger_ids)
    extra = set(ledger_ids) - set(log_ids)
    if missing:
        errors.append(f"Missing coverage rows: {_format_ids(missing)}")
    if extra:
        errors.append(f"Coverage rows without decisions: {_format_ids(extra)}")
    return errors


DECISION_INDEX_MARKER = "<!-- decision-topic-index -->"
COVERAGE_INDEX_MARKER = "<!-- coverage-topic-index -->"
HEADING = re.compile(r"^(#{1,6}) (.+)$", re.MULTILINE)
POINTER = re.compile(r"^\[([^\]]+)\]\(([^)]+)\)$")
DECISION_LOOKUP = re.compile(
    r"^#{2,6} \[(D(\d+) [—–-] [^\]\n]+)\]\(([^)\n]+)\)\n\n"
    r"Coverage: \[D(\d+)\]\(([^)\n]+)\)\.",
    re.MULTILINE,
)
COVERAGE_LOOKUP = re.compile(
    r"^\| \[D(\d+)\]\(([^)\n]+)\) \| \[D(\d+)\]\(([^)\n]+)\) \|$",
    re.MULTILINE,
)
DECISION_INDEX_CANDIDATE = re.compile(r"^#{2,6} \[D(?:\d|[A-Z])", re.MULTILINE)
COVERAGE_INDEX_CANDIDATE = re.compile(r"^\| \[D(?:\d|[A-Z])", re.MULTILINE)
LINK = re.compile(r"\]\(([^)\s]+)\)")
NAVIGATION_HEADINGS = {"Related records", "Numbered decisions"}


def _slug(title: str) -> str:
    """Plain-text Markdown heading slug used by these records."""
    return re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")


def _heading_text(title: str) -> str:
    pointer = POINTER.fullmatch(title)
    return pointer.group(1) if pointer else title


def _target(index: Path, link: str) -> tuple[Path, str]:
    filename, _, anchor = link.partition("#")
    return (index.parent / filename).resolve(), anchor


def _numbered_targets(
    pages: dict[Path, str], *, coverage: bool, errors: list[str]
) -> dict[int, tuple[Path, str]]:
    targets: dict[int, tuple[Path, str]] = {}
    for path, text in pages.items():
        heading = ""
        for line in text.splitlines():
            match = HEADING.fullmatch(line)
            if match:
                heading = match.group(2)
            record = (COVERAGE_ROW if coverage else DECISION_HEADING).match(line)
            if record:
                number = int(record.group(1))
                if coverage and heading != f"D{number:02d}":
                    errors.append(
                        f"Coverage row D{number:02d} lacks its heading: {path}"
                    )
                targets[number] = (path, _slug(heading))
    return targets


def _check_lookup(
    label: str, numbers: list[int], expected: set[int], errors: list[str]
) -> None:
    counts = Counter(numbers)
    missing = expected - counts.keys()
    extra = counts.keys() - expected
    duplicates = {number for number, count in counts.items() if count > 1}
    if missing:
        errors.append(f"{label} missing index entries: {_format_ids(missing)}")
    if extra:
        errors.append(f"{label} unexpected index entries: {_format_ids(extra)}")
    if duplicates:
        errors.append(f"{label} duplicate index entries: {_format_ids(duplicates)}")


def _check_pointers(
    index: Path,
    index_text: str,
    pages: dict[Path, str],
    anchors: dict[Path, Counter[str]],
    errors: list[str],
) -> None:
    pointers: set[tuple[Path, str]] = set()
    for _, title in HEADING.findall(index_text):
        match = POINTER.fullmatch(title)
        if not match:
            continue
        target = _target(index, match.group(2))
        if target[1] != _slug(match.group(1)):
            errors.append(f"Compatibility heading changed: {title}")
        path, fragment = target
        if path not in pages or anchors[path][fragment] != 1:
            errors.append(f"Broken or ambiguous compatibility target: {title}")
        if anchors[index][_slug(match.group(1))] != 1:
            errors.append(f"Ambiguous compatibility heading: {title}")
        pointers.add(target)
    for path, text in pages.items():
        for level, title in HEADING.findall(text):
            if (
                level == "#"
                or title in NAVIGATION_HEADINGS
                or re.fullmatch(r"D\d+", title)
            ):
                continue
            target = (path, _slug(title))
            if target not in pointers:
                errors.append(f"Missing compatibility heading: {path.name}#{target[1]}")


def _check_canonical_links(
    pages: dict[Path, str], anchors: dict[Path, Counter[str]], errors: list[str]
) -> None:
    for source, text in pages.items():
        for link in LINK.findall(text):
            filename, _, fragment = link.partition("#")
            if filename and not filename.startswith(("decisions", "decision-coverage")):
                continue
            if not filename and not fragment:
                continue
            path, anchor = _target(source, link) if filename else (source, fragment)
            if path not in anchors:
                errors.append(f"Broken canonical link in {source.name}: {link}")
            elif anchor and anchors[path][anchor] != 1:
                errors.append(f"Broken canonical fragment in {source.name}: {link}")


def validate_indexed(decisions: Path, coverage: Path) -> list[str]:
    """Check all canonical pages, complete indexes and compatibility headings."""
    decisions = decisions.resolve()
    coverage = coverage.resolve()
    log = decisions.read_text(encoding="utf-8")
    ledger = coverage.read_text(encoding="utf-8")
    errors: list[str] = []
    if DECISION_INDEX_MARKER not in log or COVERAGE_INDEX_MARKER not in ledger:
        return ["Both canonical indexes must use the indexed structure"]
    if DECISION_CANDIDATE.search(log) or COVERAGE_CANDIDATE.search(ledger):
        errors.append(
            "Canonical definitions or coverage rows must not occur in indexes"
        )
    decision_pages = {
        path.resolve(): path.read_text(encoding="utf-8")
        for path in sorted(decisions.parent.glob("decisions-*.md"))
    }
    coverage_pages = {
        path.resolve(): path.read_text(encoding="utf-8")
        for path in sorted(coverage.parent.glob("decision-coverage-*.md"))
    }
    errors.extend(
        validate("\n".join(decision_pages.values()), "\n".join(coverage_pages.values()))
    )
    definitions = _numbered_targets(decision_pages, coverage=False, errors=errors)
    rows = _numbered_targets(coverage_pages, coverage=True, errors=errors)
    expected = set(definitions)
    if expected:
        missing = set(range(1, max(expected) + 1)) - expected
        if missing:
            errors.append(f"Missing decision definitions: {_format_ids(missing)}")
    decision_numbers: list[int] = []
    coverage_numbers: list[int] = []
    for title, number, link, row_number, row_link in DECISION_LOOKUP.findall(log):
        n = int(number)
        decision_numbers.append(n)
        if _target(decisions, link) != definitions.get(n):
            errors.append(f"Incorrect decision target: D{n:02d}")
        if int(row_number) != n or _target(decisions, row_link) != rows.get(n):
            errors.append(f"Incorrect decision-to-coverage mapping: D{n:02d}")
        if _slug(title) != _target(decisions, link)[1]:
            errors.append(f"Incorrect decision index heading: D{n:02d}")
    for number, link, decision_number, decision_link in COVERAGE_LOOKUP.findall(ledger):
        n = int(number)
        coverage_numbers.append(n)
        if _target(coverage, link) != rows.get(n):
            errors.append(f"Incorrect coverage target: D{n:02d}")
        if int(decision_number) != n or _target(
            coverage, decision_link
        ) != definitions.get(n):
            errors.append(f"Incorrect coverage-to-decision mapping: D{n:02d}")
    if len(DECISION_INDEX_CANDIDATE.findall(log)) != len(decision_numbers):
        errors.append("Malformed decision index entry")
    if len(COVERAGE_INDEX_CANDIDATE.findall(ledger)) != len(coverage_numbers):
        errors.append("Malformed coverage index entry")
    _check_lookup("Decision index", decision_numbers, expected, errors)
    _check_lookup("Coverage index", coverage_numbers, expected, errors)

    all_pages = decision_pages | coverage_pages | {decisions: log, coverage: ledger}
    anchors = {
        path: Counter(_slug(_heading_text(title)) for _, title in HEADING.findall(text))
        for path, text in all_pages.items()
    }
    _check_pointers(decisions, log, decision_pages, anchors, errors)
    _check_pointers(coverage, ledger, coverage_pages, anchors, errors)
    _check_canonical_links(all_pages, anchors, errors)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, default=DECISIONS)
    parser.add_argument("--coverage", type=Path, default=COVERAGE)
    args = parser.parse_args()
    try:
        decisions = args.decisions.read_text(encoding="utf-8")
        coverage = args.coverage.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"Decision-ID check failed: {exc}")
        return 1

    if DECISION_INDEX_MARKER in decisions or COVERAGE_INDEX_MARKER in coverage:
        try:
            errors = validate_indexed(args.decisions, args.coverage)
        except OSError as exc:
            print(f"Decision-ID check failed: {exc}")
            return 1
    else:
        errors = validate(decisions, coverage)
    for error in errors:
        print(f"Decision-ID check failed: {error}")
    if errors:
        return 1
    print(
        "Decision-ID check passed: decision headings and coverage rows match uniquely"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
