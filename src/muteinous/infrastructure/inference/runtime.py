"""Telemetry-disabled loaders for the supported ONNX Runtime packages."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from typing import Any


def load_onnxruntime() -> Any:
    import onnxruntime  # type: ignore[import-untyped]

    onnxruntime.disable_telemetry_events()
    return onnxruntime


def _disable_sherpa_telemetry(dll: Path) -> None:
    class ApiBase(ctypes.Structure):
        _fields_ = [("get_api", ctypes.c_void_p), ("get_version", ctypes.c_void_p)]

    library = getattr(ctypes, "WinDLL")(str(dll))
    library.OrtGetApiBase.restype = ctypes.POINTER(ApiBase)
    base = library.OrtGetApiBase().contents
    winfunctype = getattr(ctypes, "WINFUNCTYPE")
    get_api = winfunctype(ctypes.c_void_p, ctypes.c_uint32)(base.get_api)
    table = ctypes.cast(get_api(17), ctypes.POINTER(ctypes.c_void_p))
    disable = winfunctype(ctypes.c_void_p, ctypes.c_void_p)(table[6])
    status = disable(None)
    if status is not None:
        raise RuntimeError("sherpa-onnx telemetry disable call failed")


def load_sherpa_onnx() -> Any:
    import sherpa_onnx  # type: ignore[import-untyped]

    if sys.platform == "win32":
        dll = Path(sherpa_onnx.__file__).parent / "lib" / "onnxruntime.dll"
        _disable_sherpa_telemetry(dll)
    return sherpa_onnx
