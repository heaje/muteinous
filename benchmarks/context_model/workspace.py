"""External workspace locations shared by the research harness."""

from __future__ import annotations

import os
from pathlib import Path

_WORKSPACE: Path | None = None


def workspace_root(value: str | Path | None = None) -> Path:
    """Return the configured external workspace, defaulting outside the checkout."""
    global _WORKSPACE
    if value is not None:
        root = Path(value).expanduser().resolve()
        _WORKSPACE = root
        return root
    if _WORKSPACE is not None:
        return _WORKSPACE
    configured = os.environ.get("CONTEXT_EVAL_WORKSPACE")
    return (
        Path(configured).expanduser().resolve()
        if configured
        else (Path.home() / ".cache" / "context-model-evaluation").resolve()
    )


def configure_workspace(value: str | Path | None) -> Path:
    """Select a workspace for this process and ensure it exists."""
    root = workspace_root(value)
    root.mkdir(parents=True, exist_ok=True)
    return root
