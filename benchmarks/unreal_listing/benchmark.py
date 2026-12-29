from __future__ import annotations

import argparse
import platform
import statistics
import sys
import tempfile
import time
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT))

from muteinous.plugins.video_games.formats.audio.containers import (  # noqa: E402
    VerifiedSlice,
    fingerprint_container,
)
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS  # noqa: E402
from tests.support.iostore import IoStoreFixtureEntry, build_iostore  # noqa: E402
from tests.support.pak import (  # noqa: E402
    PakFixtureEntry,
    build_pak,
    build_v11_pak_many,
)


def v11_many(count: int) -> bytes:
    return build_v11_pak_many(
        tuple(
            PakFixtureEntry(f"Content/Dir{i % 100}/Asset{i}.uasset", b"x")
            for i in range(count)
        )
    )


def timed(label: str, raw: Path, fmt, volumes=None) -> tuple[float, float]:
    minimums: list[float] = []
    listings: list[float] = []
    for _ in range(3):
        with raw.open("rb") as stream:
            start = time.perf_counter()
            fmt.minimum_temporary(stream, raw.stat().st_size, volumes=volumes)
            minimums.append(time.perf_counter() - start)
        with raw.open("rb") as stream:
            evidence = fingerprint_container(
                stream, raw.stat().st_size, cancelled=lambda: False
            )
            view = VerifiedSlice(
                stream,
                0,
                raw.stat().st_size,
                evidence.block_digests,
                raw.stat().st_size,
            )
            start = time.perf_counter()
            listing = fmt.sounds(view, raw.stat().st_size, volumes=volumes)
            assert not listing.problems, f"{label} produced listing problems"
            listings.append(time.perf_counter() - start)
    return statistics.median(minimums), statistics.median(listings)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=100_000)
    count = parser.parse_args().count
    formats = {item.id: item for item in AUDIO_FORMATS}
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        cases = [
            (
                "pak v8 stored",
                build_pak(
                    tuple(
                        PakFixtureEntry(f"Content/D{i % 100}/A{i}.uasset", b"x")
                        for i in range(count)
                    ),
                    version=8,
                ),
                formats["pak"],
                None,
            ),
            (
                "pak v8 zlib",
                build_pak(
                    tuple(
                        PakFixtureEntry(f"Content/D{i % 100}/A{i}.uasset", b"x", "Zlib")
                        for i in range(count)
                    ),
                    version=8,
                ),
                formats["pak"],
                None,
            ),
            ("pak v11 stored", v11_many(count), formats["pak"], None),
        ]
        for label, data, fmt, volume in cases:
            path = root / f"{label.split()[0]}-{label.split()[1]}.pak"
            path.write_bytes(data)
            minimum, listing = timed(label, path, fmt, volume)
            print(f"{label}: minimum_temporary={minimum:.6f}s listing={listing:.6f}s")
        for method in ("", "Zlib"):
            data, volumes = build_iostore(
                tuple(
                    IoStoreFixtureEntry(
                        f"Content/D{i % 100}/A{i}.uasset", bytes(64), method
                    )
                    for i in range(count)
                ),
                block_size=64,
                method=method,
            )
            path = root / ("iostore-zlib.utoc" if method else "iostore-stored.utoc")
            path.write_bytes(data)

            @contextmanager
            def volume_provider(_index: int):
                with BytesIO(volumes[0]) as stream:
                    yield stream, len(volumes[0])

            minimum, listing = timed(
                "IoStore " + (method or "stored"),
                path,
                formats["iostore"],
                volume_provider,
            )
            print(
                f"IoStore {method or 'stored'}: minimum_temporary={minimum:.6f}s listing={listing:.6f}s"
            )
        large_data, large_volumes = build_iostore(
            (
                *(
                    IoStoreFixtureEntry(f"Content/D{i % 100}/A{i}.uasset", bytes(64))
                    for i in range(count)
                ),
                IoStoreFixtureEntry("Content/Large.bin", b"x" * (8 * 1024 * 1024 + 1)),
            ),
            block_size=64,
        )
        large_path = root / "iostore-large.utoc"
        large_path.write_bytes(large_data)

        @contextmanager
        def large_volume_provider(_index: int):
            with BytesIO(large_volumes[0]) as stream:
                yield stream, len(large_volumes[0])

        minimum, listing = timed(
            "IoStore stored with large chunk",
            large_path,
            formats["iostore"],
            large_volume_provider,
        )
        print(
            f"IoStore stored with large chunk: minimum_temporary={minimum:.6f}s listing={listing:.6f}s"
        )
    print(f"Python {platform.python_version()} | {platform.platform()}")


if __name__ == "__main__":
    main()
