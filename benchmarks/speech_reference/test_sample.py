"""Synthetic-WAV tests for deterministic private sampling."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from sample import main, sample


def write_wav(path: Path, frames: int = 16000, value: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        sample_frame = value.to_bytes(2, "little", signed=True)
        output.writeframes(sample_frame * frames)


class SampleTests(unittest.TestCase):
    def test_exclusive_manifest_publication_rejects_race_and_interruption(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "manifest.json"
            real_link = __import__("sample").os.link

            def create_racer(source, destination):
                Path(destination).write_bytes(b"racer")
                return real_link(source, destination)

            with patch("sample.os.link", side_effect=create_racer):
                with self.assertRaises(FileExistsError):
                    __import__("sample")._write_json_atomic(target, {"ok": True})
            self.assertEqual(target.read_bytes(), b"racer")
            target.unlink()
            with patch("sample.json.dump", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    __import__("sample")._write_json_atomic(target, {"ok": True})
            self.assertFalse(target.exists())

    def test_nonempty_output_is_refused_and_hardlinked_data_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = self.make_root(base)
            output = base / "output"
            output.mkdir()
            sentinel = output / "sentinel"
            sentinel.write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "new or empty"):
                sample({"voice": root}, output, 1, 1)
            self.assertEqual(sentinel.read_bytes(), b"keep")
            linked = base / "linked"
            try:
                linked.hardlink_to(sentinel)
            except OSError:
                return
            self.assertEqual(linked.read_bytes(), b"keep")

    def make_root(self, directory: Path) -> Path:
        root = directory / "private-input"
        for index in range(6):
            write_wav(root / f"group{index % 2}" / f"clip{index}.wav", value=index + 1)
        return root

    def test_fixed_seed_is_deterministic_and_ids_match_copied_clips(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = self.make_root(base)
            with contextlib.redirect_stdout(io.StringIO()):
                first = sample({"voice": root}, base / "out-one", 4, 19)
                second = sample({"voice": root}, base / "out-two", 4, 19)
            self.assertEqual(first["clips"], second["clips"])
            identifiers = [clip["clip_id"] for clip in first["clips"]]
            self.assertEqual(len(identifiers), len(set(identifiers)))
            self.assertEqual(
                {f"{clip_id}.wav" for clip_id in identifiers},
                {path.name for path in (base / "out-one" / "clips").iterdir()},
            )

    def test_exclusion_manifest_makes_a_disjoint_sample(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = self.make_root(base)
            with contextlib.redirect_stdout(io.StringIO()):
                first = sample({"voice": root}, base / "first", 2, 5)
            exclude = base / "first" / "manifest.json"
            with contextlib.redirect_stdout(io.StringIO()):
                second = sample(
                    {"voice": root},
                    base / "second",
                    4,
                    5,
                    exclude_manifests=[exclude],
                )
            first_hashes = {clip["source_sha256"] for clip in first["clips"]}
            second_hashes = {clip["source_sha256"] for clip in second["clips"]}
            self.assertTrue(first_hashes.isdisjoint(second_hashes))
            first_paths = {
                (clip["root"], clip["source_relative_path"]) for clip in first["clips"]
            }
            second_paths = {
                (clip["root"], clip["source_relative_path"]) for clip in second["clips"]
            }
            self.assertTrue(first_paths.isdisjoint(second_paths))

    def test_hash_exclusion_is_used_when_path_identity_differs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = self.make_root(base)
            with contextlib.redirect_stdout(io.StringIO()):
                first = sample({"original": root}, base / "first", 4, 8)
                second = sample(
                    {"renamed": root},
                    base / "second",
                    4,
                    8,
                    exclude_manifests=[base / "first" / "manifest.json"],
                )
            first_hashes = {clip["source_sha256"] for clip in first["clips"]}
            second_hashes = {clip["source_sha256"] for clip in second["clips"]}
            self.assertTrue(first_hashes.isdisjoint(second_hashes))
            self.assertLessEqual(len(second["clips"]), 2)

    def test_refuses_output_inside_repository_and_console_omits_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = self.make_root(base)
            repository_output = (
                Path(__file__).resolve().parents[2] / "temporary-private-output"
            )
            with self.assertRaises(ValueError):
                sample({"voice": root}, repository_output, 1, 1)
            with self.assertRaises(ValueError):
                sample({"voice": root}, root / "output", 1, 1)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                sample({"voice": root}, base / "safe-output", 1, 1)
            text = output.getvalue()
            self.assertNotIn(str(root), text)
            self.assertNotIn("clip", text)
            self.assertNotIn("group", text)

    def test_hash_excluded_and_duplicate_files_are_replaced_lazily(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "private-input"
            write_wav(root / "same-a.wav", value=1)
            write_wav(root / "same-b.wav", value=1)
            write_wav(root / "different.wav", value=2)
            with contextlib.redirect_stdout(io.StringIO()):
                result = sample({"voice": root}, base / "output", 3, 3)
            hashes = [clip["source_sha256"] for clip in result["clips"]]
            self.assertEqual(len(hashes), 2)
            self.assertEqual(len(set(hashes)), 2)

    def test_failed_source_read_diagnostic_does_not_include_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = self.make_root(base)
            private_path = str(root / "vanishing.wav")
            stderr = io.StringIO()
            with (
                patch(
                    "sys.argv",
                    [
                        "sample.py",
                        "--root",
                        f"voice={root}",
                        "--out",
                        str(base / "output"),
                        "--count",
                        "1",
                        "--seed",
                        "1",
                    ],
                ),
                patch("sample._sha256", side_effect=FileNotFoundError(private_path)),
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(main(), 2)
            self.assertNotIn(private_path, stderr.getvalue())
            self.assertEqual(stderr.getvalue(), "sampling failed: FileNotFoundError\n")

    def test_multiple_roots_do_not_weight_games_by_collection_size(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            large, small = base / "a", base / "b"
            for index in range(12):
                write_wav(large / f"{index}.wav", value=index + 1)
            for index in range(4):
                write_wav(small / f"{index}.wav", value=index + 101)
            with contextlib.redirect_stdout(io.StringIO()):
                manifest = sample({"A": large, "B": small}, base / "out", 6, 5)
            counts = {label: sum(item["root"] == label for item in manifest["clips"])
                      for label in ("A", "B")}
            self.assertEqual(counts, {"A": 3, "B": 3})

    def test_requested_count_shortfall_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = self.make_root(base)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = sample({"voice": root}, base / "output", 20, 11)
            chosen = len(result["clips"])
            self.assertEqual(chosen, 6)
            self.assertIn(
                f"total: requested=20 chosen={chosen} shortfall=14",
                output.getvalue(),
            )


if __name__ == "__main__":
    unittest.main()
