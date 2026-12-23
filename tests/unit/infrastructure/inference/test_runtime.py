"""Contracts for telemetry-disabled ONNX Runtime loaders."""

import ast
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from muteinous.infrastructure.inference import runtime
from muteinous.infrastructure.inference.runtime import load_onnxruntime


@pytest.mark.portable
def test_package_import_overwrites_telemetry_environment() -> None:
    environment = os.environ.copy()
    environment["ORT_DISABLE_TELEMETRY"] = "0"
    environment["ORT_RUNNING_UNIT_TESTS"] = "0"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import os, sys, muteinous; assert os.environ['ORT_DISABLE_TELEMETRY'] == '1'; assert os.environ['ORT_RUNNING_UNIT_TESTS'] == '1'; assert 'onnxruntime' not in sys.modules; assert 'sherpa_onnx' not in sys.modules; print('ok')",
        ],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    assert result.stdout.strip() == "ok"


@pytest.mark.portable
def test_onnxruntime_telemetry_is_disabled_on_every_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = ModuleType("onnxruntime")
    calls: list[bool] = []
    module.disable_telemetry_events = lambda: calls.append(True)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "onnxruntime", module)

    assert load_onnxruntime() is module
    assert load_onnxruntime() is module
    assert len(calls) == 2


@pytest.mark.portable
def test_only_runtime_module_imports_onnx_packages() -> None:
    source = Path(__file__).resolve().parents[4] / "src" / "muteinous"
    violations = []
    for path in source.rglob("*.py"):
        if path.name == "runtime.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            if any(
                name.partition(".")[0] in {"onnxruntime", "sherpa_onnx"}
                for name in names
            ):
                violations.append(str(path))
    assert not violations


@pytest.mark.portable
def test_sherpa_loader_reasserts_telemetry_disable_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = ModuleType("sherpa_onnx")
    module.__file__ = str(Path("fake-sherpa") / "__init__.py")
    calls: list[Path] = []
    monkeypatch.setitem(sys.modules, "sherpa_onnx", module)
    monkeypatch.setattr(runtime, "_disable_sherpa_telemetry", calls.append)

    assert runtime.load_sherpa_onnx() is module
    assert runtime.load_sherpa_onnx() is module
    expected = (
        [Path(module.__file__).parent / "lib" / "onnxruntime.dll"] * 2
        if sys.platform == "win32"
        else []
    )
    assert calls == expected


def test_real_sherpa_loader_disables_telemetry() -> None:
    from muteinous.infrastructure.inference.runtime import load_sherpa_onnx

    assert load_sherpa_onnx().__name__ == "sherpa_onnx"
