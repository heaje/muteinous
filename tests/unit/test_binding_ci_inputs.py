from __future__ import annotations

import re
import shlex
import subprocess
import sys
from pathlib import Path


def test_binding_test_imports_are_ci_inputs() -> None:
    root = Path(__file__).resolve().parents[2]
    loader = """
import importlib
import pathlib
import sys
import types

root = pathlib.Path.cwd().resolve()
sys.path[:0] = [str(root / "native/oozextract/tests"), str(root)]
binding = types.ModuleType("muteinous_oozextract")
binding.OodleError = type("OodleError", (Exception,), {})
binding.decompress = lambda data, size: b""
sys.modules["muteinous_oozextract"] = binding
for path in sorted((root / "native/oozextract/tests").glob("test_*.py")):
    importlib.import_module(path.stem)
for module in tuple(sys.modules.values()):
    filename = getattr(module, "__file__", None)
    if filename is None:
        continue
    resolved = pathlib.Path(filename).resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError:
        continue
    if ".venv" not in relative.parts and resolved.is_file():
        print(relative.as_posix())
"""
    loaded = subprocess.run(
        [sys.executable, "-c", loader],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    workflow = (root / ".github/workflows/pr.yml").read_text(encoding="utf-8")
    match = re.search(r"(?ms)^\s+inputs=\(\n(.*?)^\s+\)", workflow)
    assert match is not None
    pathspecs = shlex.split(match.group(1), comments=True)
    tracked = subprocess.run(
        [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            *pathspecs,
        ],
        cwd=root,
        check=True,
        capture_output=True,
    ).stdout.split(b"\0")
    covered = {path.decode() for path in tracked if path}
    uncovered = sorted(set(loaded) - covered)
    assert not uncovered, (
        "Binding test imports missing from CI inputs; add them to "
        ".github/workflows/pr.yml: " + ", ".join(uncovered)
    )
