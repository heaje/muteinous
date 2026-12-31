"""Inspect and optionally acquire the pinned models and audio decoder."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from muteinous.infrastructure.downloads import InstallState
from muteinous.infrastructure.inference.models import ModelStore, ModelStoreError
from muteinous.infrastructure.platform.app_root import default_app_root
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.tools.vgmstream_store import VgmstreamStore
from muteinous.workflow.downloads import DownloadProgress, DownloadService


def _size(size: int) -> str:
    unit = "MB" if size < 1_000_000_000 else "GB"
    divisor = 1_000_000 if unit == "MB" else 1_000_000_000
    return f"{size / divisor:.2f} {unit}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-root", type=Path)
    parser.add_argument("--models-root", type=Path)
    parser.add_argument("--tools-root", type=Path)
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--no-audio-tool", action="store_true")
    args = parser.parse_args(argv)
    app_root = (args.app_root or default_app_root()).expanduser().resolve()
    models_root = (args.models_root or app_root).expanduser().resolve()
    tools_root = (args.tools_root or app_root).expanduser().resolve()
    try:
        service = DownloadService(ModelStore(models_root), VgmstreamStore(tools_root))
        report = service.report()
    except (OSError, StorageError, ModelStoreError) as exc:
        print(f"Cannot use download roots: {exc}")
        return 2
    print("Download plan:")
    for item in report.items:
        print(
            f"{item.name}: {item.purpose}; version={item.version}; source={item.source}; licence={item.license}; notes={'; '.join(item.notes) or 'none'}; download={_size(item.download_bytes)}; storage={_size(item.storage_bytes)}; state={item.state.value}"
        )
        if item.replaces:
            print(f"  replaces selected {item.replaces}")
        if item.state is InstallState.DAMAGED:
            print(f"  damaged folder: {item.location}")
    print(
        f"Total download: {_size(report.download_bytes)}; storage use: {_size(report.storage_bytes)}"
    )
    print(f"Models: {models_root}; tools: {tools_root}")
    if not report.missing:
        print("Nothing is missing.")
        return 0
    if not args.approve:
        print(
            "Nothing was downloaded. --approve downloads and selects the listed items."
        )
        return (
            0
            if all(i.state is InstallState.READY for i in report.items if i.required)
            else 1
        )
    previous: dict[str, int] = {}

    def show_progress(event: DownloadProgress) -> None:
        percent = (
            100
            if event.item_total == 0
            else min(100, event.item_done * 100 // event.item_total)
        )
        if previous.get(event.item.key) != percent:
            previous[event.item.key] = percent
            print(
                f"{event.item.name}: {percent}% ({_size(event.done)} / {_size(event.total)})"
            )

    try:
        result = service.download(
            report.approve(include_optional=not args.no_audio_tool),
            progress=show_progress,
        )
    except KeyboardInterrupt:
        print("Cancelled")
        return 130
    for item_result in result.items:
        print(
            f"{item_result.item.name}: {item_result.outcome.value}{': ' + item_result.detail if item_result.detail else ''}"
        )
    print(f"Overall: {result.outcome.value}")
    return 0 if result.ready else 1


if __name__ == "__main__":
    sys.exit(main())
