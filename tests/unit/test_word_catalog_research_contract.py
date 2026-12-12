"""Run small project-catalog contract tests in the normal validation suite."""

import subprocess
import sys
from pathlib import Path


def test_project_catalog_research_contract() -> None:
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "unittest",
            "discover",
            "-s",
            str(root / "benchmarks" / "word_catalog"),
            "-p",
            "test_project*.py",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
