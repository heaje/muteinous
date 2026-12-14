from __future__ import annotations

import contextlib
import hashlib
import io
import json
import multiprocessing
import shutil
import tempfile
import unittest
import wave
from unittest.mock import patch
from argparse import Namespace
from pathlib import Path

import listen_cuts
from schema import fingerprint
from record_lock import record_lock


def _lock_holder(directory: str, ready, release) -> None:
    with record_lock(Path(directory)):
        ready.set()
        if not release.wait(15):
            raise RuntimeError("lock test was not released")


def _managed_root(root: Path, source: Path, session_count: int = 1) -> Path:
    target = root / "session-1" / "annotations"
    target.mkdir(parents=True)
    for path in source.glob("*.json"):
        shutil.copy2(path, target / path.name)
    (root / "session-count.json").write_text(json.dumps({
        "state_id": "0123456789abcdef0123456789abcdef", "count": session_count,
    }), encoding="utf-8")
    (root / ".writer.lock").write_bytes(b"\0")
    return target


def _managed_judgments(root: Path) -> Path:
    target = root / "session-2" / "run-1" / "judgments"
    target.mkdir(parents=True)
    (root / "session-count.json").write_text(json.dumps({
        "state_id": "0123456789abcdef0123456789abcdef", "count": 2,
    }), encoding="utf-8")
    (root / ".writer.lock").write_bytes(b"\0")
    return target


def _summary_worker(args, started, paused, release, result) -> None:
    original = listen_cuts._exclusive_json

    def publish(path, value):
        paused.set()
        if not release.wait(15):
            raise RuntimeError("publication test was not released")
        return original(path, value)

    listen_cuts._exclusive_json = publish
    try:
        listen_cuts.summarize(args)
        result.put("complete")
    except BaseException as error:
        result.put(type(error).__name__)


def _stop(process, *events) -> None:
    for event in events:
        event.set()
    process.join(10)
    if process.is_alive():
        process.terminate()
        process.join(10)


def _lock_attempt_worker(directory: str, result) -> None:
    try:
        with record_lock(Path(directory)):
            result.put("acquired")
    except OSError:
        result.put("blocked")


def _judgment_transition(directory: str, path: str, status: str, acquired, done,
                         blocked, retry) -> None:
    try:
        lock = record_lock(Path(directory))
        lock.__enter__()
    except OSError:
        blocked.set()
        if not retry.wait(15):
            raise RuntimeError("transition retry was not released")
        lock = record_lock(Path(directory))
        lock.__enter__()
    try:
        acquired.set()
        Path(path).write_text(json.dumps({
            "schema": 2, "item_id": "i0001", "run_id": "run",
            "status": status, "residue": "none", "neighbor_damage": "no",
            "note": "", "judged_at": "test",
        }))
    finally:
        lock.__exit__(None, None, None)
    done.set()


def wav(path: Path, width: int = 2, channels: int = 2, seconds: float = 1.0) -> None:
    rate = 1000
    frames = int(rate * seconds)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(width)
        output.setframerate(rate)
        if width == 1:
            data = bytes([200] * frames * channels)
        elif width == 3:
            data = b"".join(
                (100000).to_bytes(3, "little", signed=True)
                for _ in range(frames * channels)
            )
        else:
            data = b"".join(
                (1000).to_bytes(width, "little", signed=True)
                for _ in range(frames * channels)
            )
        output.writeframes(data)


def fixture(root: Path, width: int = 2) -> tuple[Path, Path, Path, Path]:
    clips = root / "clips"
    annotations = root / "annotations"
    manifest = root / "manifest.json"
    hypotheses = root / "hypotheses.jsonl"
    wav(clips / "c0001.wav", width)
    manifest.write_text(
        json.dumps(
            {
                "schema": 1,
                "seed": 1,
                "created": "2026-01-01T00:00:00Z",
                "roots": {"A": str(clips)},
                "clips": [
                    {
                        "clip_id": "c0001",
                        "root": "A",
                        "source_relative_path": "a.wav",
                        "source_sha256": hashlib.sha256((clips / "c0001.wav").read_bytes()).hexdigest(),
                        "duration_seconds": 1.0,
                        "sample_rate": 1000,
                        "channels": 2,
                        "bits": width * 8,
                        "group": "A",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    annotations.mkdir()
    annotation = {
        "schema": 1,
        "clip_id": "c0001",
        "status": "complete",
        "content": "speech",
        "language": "english",
        "non_speech_kind": None,
        "speaker_count": 1,
        "overlap": False,
        "overlap_spans": [],
        "quality_note": "",
        "annotated_at": "now",
        "words": [
            {
                "text": word,
                "start": None,
                "end": None,
                "uncertain": False,
                "filler": False,
                "alternatives": [],
            }
            for word in ("alpha", "uh", "be", "charlie", "delta", "echo")
        ],
    }
    (annotations / "c0001.json").write_text(json.dumps(annotation), encoding="utf-8")
    words = [
        {"word": word, "start": start, "end": end}
        for word, start, end in (
            ("alpha", 0.1, 0.2),
            ("uh", 0.25, 0.3),
            ("be", 0.35, 0.4),
            ("charlie", 0.45, 0.55),
            ("delta", 0.6, 0.7),
            ("echo", 0.8, 0.9),
        )
    ]
    hypotheses.write_text(
        json.dumps(
            {
                "schema": 1,
                "clip_id": "c0001",
                "mode": "asr",
                "words": words,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    return manifest, clips, hypotheses, annotations


class ListenCutsTests(unittest.TestCase):
    def test_standalone_missing_judgments_is_readonly_zero_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            items = root / "legacy"
            items.mkdir()
            (items / "items.json").write_text(json.dumps({
                "schema": 1, "mode": "asr", "head_ms": 0, "tail_ms": 0,
                "seed": 1, "run_id": "legacy", "items": [],
            }), encoding="utf-8")
            aggregate = listen_cuts.summarize(Namespace(
                items_dir=items, out=root / "summary.json", markdown=None,
                label="pilot", protocol_revision="test",
            ))
            self.assertEqual(aggregate["n_judged"], 0)
            self.assertFalse((items / "judgments").exists())
            self.assertFalse((items / ".writer.lock").exists())
            self.assertTrue((root / "summary.json").exists())

    def test_held_judgment_lock_blocks_summary_publication(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            items = root / "items"
            items.mkdir()
            (items / "items.json").write_text(json.dumps({
                "schema": 1, "mode": "asr", "head_ms": 0, "tail_ms": 0,
                "seed": 1, "run_id": "r", "items": [],
            }))
            judgments = _managed_judgments(root / "managed")
            ready, release = ctx.Event(), ctx.Event()
            holder = ctx.Process(target=_lock_holder, args=(str(judgments), ready, release))
            holder.start()
            summary = root / "summary.json"
            args = Namespace(items_dir=items, judgments_dir=judgments, out=summary,
                             markdown=None, label="pilot", protocol_revision="rev")
            try:
                self.assertTrue(ready.wait(10))
                with self.assertRaises(OSError):
                    with contextlib.redirect_stdout(io.StringIO()):
                        listen_cuts.summarize(args)
                self.assertFalse(summary.exists())
            finally:
                _stop(holder, release)
            self.assertEqual(holder.exitcode, 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(listen_cuts.summarize(args)["n_judged"], 0)
            self.assertTrue(summary.exists())

    def test_reader_lock_remains_held_through_publication(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            items = root / "items"
            items.mkdir()
            (items / "items.json").write_text(json.dumps({
                "schema": 1, "mode": "asr", "head_ms": 0, "tail_ms": 0,
                "seed": 1, "run_id": "r", "items": [],
            }))
            judgments = _managed_judgments(root / "managed")
            paused, release = ctx.Event(), ctx.Event()
            result = ctx.Queue()
            args = Namespace(items_dir=items, judgments_dir=judgments,
                             out=root / "summary.json", markdown=None,
                             label="pilot", protocol_revision="rev")
            reader = ctx.Process(target=_summary_worker,
                                 args=(args, None, paused, release, result))
            reader.start()
            try:
                self.assertTrue(paused.wait(10))
                writer_result = ctx.Queue()
                writer = ctx.Process(target=_lock_attempt_worker,
                                     args=(str(judgments), writer_result))
                writer.start()
                writer.join(10)
                self.assertFalse(writer.is_alive())
                self.assertEqual(writer_result.get(timeout=2), "blocked")
                self.assertFalse(args.out.exists())
                release.set()
                reader.join(10)
                self.assertFalse(reader.is_alive())
                self.assertEqual(result.get(timeout=2), "complete")
                self.assertTrue(args.out.exists())
            finally:
                _stop(reader, release)

    def test_draft_complete_transitions_wait_for_reader_then_change_next_aggregate(self):
        ctx = multiprocessing.get_context("spawn")
        for before, after, first_expected, expected in (
            ("complete", "draft", 1, 0),
            ("draft", "complete", 0, 1),
        ):
            with self.subTest(before=before), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                items = root / "items"
                items.mkdir()
                (items / "items.json").write_text(json.dumps({
                    "schema": 1, "mode": "asr", "head_ms": 0, "tail_ms": 0,
                    "seed": 1, "run_id": "run", "items": [{
                        "item_id": "i0001", "clip_id": "c0001", "word": "sample",
                        "start": 0.1, "end": 0.2, "clip_duration": 1.0,
                    }],
                }))
                judgments = _managed_judgments(root / "managed")
                record = judgments / "i0001.json"
                record.write_text(json.dumps({
                    "schema": 2, "item_id": "i0001", "run_id": "run",
                    "status": before, "residue": "none", "neighbor_damage": "no",
                    "note": "", "judged_at": "test",
                }))
                paused, release = ctx.Event(), ctx.Event()
                result = ctx.Queue()
                first_out = root / "first.json"
                args = Namespace(items_dir=items, judgments_dir=judgments,
                                 out=first_out, markdown=None, label="pilot",
                                 protocol_revision="rev")
                reader = ctx.Process(target=_summary_worker,
                                     args=(args, None, paused, release, result))
                reader.start()
                acquired, done, blocked, retry = (
                    ctx.Event(), ctx.Event(), ctx.Event(), ctx.Event()
                )
                writer = None
                try:
                    self.assertTrue(paused.wait(10))
                    writer = ctx.Process(target=_judgment_transition,
                                         args=(str(judgments), str(record), after,
                                               acquired, done, blocked, retry))
                    writer.start()
                    # The writer sets `blocked` only after its first attempt is refused
                    # by the paused reader's lock; it cannot acquire before `retry`.
                    self.assertTrue(blocked.wait(10))
                    self.assertFalse(acquired.is_set())
                    self.assertEqual(json.loads(record.read_text())["status"], before)
                    release.set()
                    reader.join(10)
                    self.assertFalse(reader.is_alive())
                    self.assertEqual(result.get(timeout=2), "complete")
                    self.assertEqual(json.loads(first_out.read_text())["n_judged"], first_expected)
                    retry.set()
                    self.assertTrue(acquired.wait(10))
                    self.assertTrue(done.wait(10))
                    writer.join(10)
                    self.assertFalse(writer.is_alive())
                    next_args = Namespace(items_dir=items, judgments_dir=judgments,
                                          out=root / "next.json", markdown=None,
                                          label="pilot", protocol_revision="rev")
                    aggregate = listen_cuts.summarize(next_args)
                    self.assertEqual(aggregate["n_judged"], expected)
                finally:
                    _stop(reader, release)
                    if writer is not None:
                        _stop(writer, retry)
    def test_exclusive_summary_publication_rejects_race_and_interruption(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "aggregate.json"
            real_link = listen_cuts.os.link

            def create_racer(source, destination):
                Path(destination).write_bytes(b"racer")
                return real_link(source, destination)

            with patch("listen_cuts.os.link", side_effect=create_racer):
                with self.assertRaises(FileExistsError):
                    listen_cuts._exclusive_json(target, {"ok": True})
            self.assertEqual(target.read_bytes(), b"racer")
            target.unlink()
            with patch("listen_cuts.json.dump", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    listen_cuts._exclusive_json(target, {"ok": True})
            self.assertFalse(target.exists())

    def test_summary_hardlinked_sentinel_is_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "sentinel"
            alias = root / "alias"
            source.write_bytes(b"preserve")
            try:
                alias.hardlink_to(source)
            except OSError as error:
                self.skipTest(f"hardlinks unavailable: {error}")
            with self.assertRaises(FileExistsError):
                listen_cuts._exclusive_json(alias, {"replace": True})
            self.assertEqual(source.read_bytes(), b"preserve")
            self.assertEqual(alias.read_bytes(), b"preserve")

    def test_summary_refuses_existing_output_paths_without_modifying_them(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs = root / "inputs"
            inputs.mkdir()
            (inputs / "judgments").mkdir()
            (inputs / "items.json").write_text(json.dumps({
                "schema": 1, "mode": "asr", "head_ms": 0, "tail_ms": 0,
                "seed": 1, "run_id": "r", "items": [],
            }))
            args = Namespace(
                items_dir=inputs, out=root / "out.json", markdown=None,
                label="pilot", protocol_revision="rev",
            )
            for field in ("out", "markdown"):
                target = root / f"{field}.sentinel"
                target.write_bytes(b"keep")
                args.out = root / "out.json"
                args.markdown = None
                setattr(args, field, target)
                with self.assertRaisesRegex(ValueError, "already exists"):
                    listen_cuts.summarize(args)
                self.assertEqual(target.read_bytes(), b"keep")

    def test_cut_fades_toward_silence_and_restores_audio(self) -> None:
        rate, frames, channels, width = 1000, 20, 2, 2
        source = b"".join(
            (10000).to_bytes(width, "little", signed=True)
            for _ in range(frames * channels)
        )
        for first, last in ((8, 12), (2, 5)):
            with self.subTest(first=first), tempfile.TemporaryDirectory() as temp:
                destination = Path(temp) / "cut.wav"
                listen_cuts._write_cut(
                    source,
                    channels,
                    rate,
                    width,
                    frames,
                    destination,
                    first / rate,
                    last / rate,
                    0,
                    0,
                )
                with wave.open(str(destination), "rb") as stream:
                    result = stream.readframes(frames)
                values = [
                    listen_cuts._decode(
                        result[
                            (frame * channels) * width : (frame * channels + 1) * width
                        ],
                        width,
                    )
                    for frame in range(frames)
                ]
                fade_start = max(0, first - 5)
                self.assertEqual(values[:fade_start], [10000] * fade_start)
                self.assertEqual(values[first:last], [0] * (last - first))
                self.assertTrue(
                    all(
                        a > b > 0
                        for a, b in zip(
                            values[fade_start : first - 1],
                            values[fade_start + 1 : first],
                        )
                    )
                )
                self.assertTrue(
                    all(
                        a < b
                        for a, b in zip(
                            values[last : last + 4], values[last + 1 : last + 5]
                        )
                    )
                )
                self.assertEqual(values[last + 5 :], [10000] * (frames - last - 5))

    def run_prepare(
        self,
        manifest: Path,
        clips: Path,
        hyp: Path,
        out: Path,
        seed: int = 3,
        **options: object,
    ) -> dict:
        values = dict(
            manifest=manifest,
            clips_dir=clips,
            hypotheses=hyp,
            annotations=None,
            mode="asr",
            out=out,
            targets_per_clip=3,
            seed=seed,
            head_ms=0,
            tail_ms=0,
            min_letters=3,
            limit_clips=None,
        )
        values["annotations"] = options.pop(
            "annotations", manifest.parent / "annotations"
        )
        values.update(options)
        args = Namespace(**values)
        with contextlib.redirect_stdout(io.StringIO()):
            return listen_cuts.prepare(args)

    def test_pcm_widths_cuts_margins_and_original_copy(self) -> None:
        for width in (1, 2, 3, 4):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                manifest, clips, hyp, _ = fixture(root, width)
                output = root / "out"
                result = self.run_prepare(
                    manifest,
                    clips,
                    hyp,
                    output,
                    targets_per_clip=1,
                    head_ms=20,
                    tail_ms=20,
                )
                item = result["items"][0]
                cut = output / "audio" / f"{item['item_id']}_cut.wav"
                original = output / "audio" / f"{item['item_id']}_orig.wav"
                self.assertEqual(
                    original.read_bytes(), (clips / "c0001.wav").read_bytes()
                )
                with wave.open(str(cut), "rb") as stream:
                    self.assertEqual(
                        (
                            stream.getnchannels(),
                            stream.getsampwidth(),
                            stream.getframerate(),
                            stream.getnframes(),
                        ),
                        (2, width, 1000, 1000),
                    )
                    raw = stream.readframes(1000)
                with wave.open(str(clips / "c0001.wav"), "rb") as stream:
                    source = stream.readframes(1000)
                first, last = (
                    round(item["cut_start"] * 1000),
                    round(item["cut_end"] * 1000),
                )
                for frame in range(first + 5, last - 5):
                    self.assertEqual(
                        raw[frame * 2 * width : (frame + 1) * 2 * width],
                        (b"\x80" if width == 1 else b"\0") * (2 * width),
                    )
                fade_start = max(0, first - 5)
                fade_end = first - 1
                self.assertNotEqual(
                    raw[fade_end * 2 * width : (fade_end + 1) * 2 * width],
                    source[fade_end * 2 * width : (fade_end + 1) * 2 * width],
                )
                self.assertEqual(
                    raw[: fade_start * 2 * width], source[: fade_start * 2 * width]
                )
                self.assertEqual(result["head_ms"], 20)

    def test_determinism_eligibility_and_margins_clamp(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, _ = fixture(root)
            a = self.run_prepare(
                manifest,
                clips,
                hyp,
                root / "a",
                seed=4,
                targets_per_clip=2,
                head_ms=1000,
                tail_ms=1000,
            )
            b = self.run_prepare(
                manifest,
                clips,
                hyp,
                root / "b",
                seed=4,
                targets_per_clip=2,
                head_ms=1000,
                tail_ms=1000,
            )
            c = self.run_prepare(
                manifest, clips, hyp, root / "c", seed=5, targets_per_clip=2
            )
            self.assertEqual(
                [(x["word_index"], x["item_id"]) for x in a["items"]],
                [(x["word_index"], x["item_id"]) for x in b["items"]],
            )
            self.assertNotEqual(
                [x["word_index"] for x in a["items"]],
                [x["word_index"] for x in c["items"]],
            )
            self.assertTrue(all(x["word_index"] not in (1, 2) for x in a["items"]))
            self.assertTrue(
                all(x["cut_start"] == 0 and x["cut_end"] == 1 for x in a["items"])
            )

    def test_reference_mode_annotations_and_privacy_console(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            args = Namespace(
                manifest=manifest,
                clips_dir=clips,
                hypotheses=hyp,
                annotations=annotations,
                mode="reference-aligned",
                out=root / "ref",
                targets_per_clip=1,
                seed=2,
                head_ms=0,
                tail_ms=0,
                min_letters=3,
                limit_clips=None,
            )
            record = json.loads(hyp.read_text())
            record["mode"] = "reference-aligned"
            hyp.write_text(json.dumps(record) + "\n")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = listen_cuts.prepare(args)
            self.assertEqual(result["mode"], "reference-aligned")
            self.assertTrue(result["items"])
            self.assertTrue(result["english_annotations"])
            self.assertNotIn("alpha", output.getvalue())
            self.assertNotIn("c0001", output.getvalue())
            self.assertNotIn(str(root), output.getvalue())

    def test_three_letters_in_both_modes(self) -> None:
        for mode in ("asr", "reference-aligned"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                manifest, clips, hyp, annotations = fixture(root)
                record = json.loads(hyp.read_text())
                record["mode"] = mode
                record["words"][0]["word"] = "a12!"
                record["words"][1]["word"] = "cat"
                hyp.write_text(json.dumps(record) + "\n", encoding="utf-8")
                ann_path = annotations / "c0001.json"
                ann = json.loads(ann_path.read_text())
                ann["words"][0]["text"] = "a12!"
                ann["words"][1]["text"] = "cat"
                ann_path.write_text(json.dumps(ann), encoding="utf-8")
                result = self.run_prepare(
                    manifest, clips, hyp, root / "out", mode=mode,
                    targets_per_clip=10,
                )
                words = {item["word"] for item in result["items"]}
                self.assertIn("cat", words)
                self.assertNotIn("a12!", words)
                self.assertNotIn("be", words)
                with self.assertRaises(ValueError):
                    self.run_prepare(
                        manifest, clips, hyp, root / "too-short",
                        mode=mode, min_letters=2,
                    )

    def test_refuse_repository_output(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, _ = fixture(root)
            args = Namespace(
                manifest=manifest,
                clips_dir=clips,
                hypotheses=hyp,
                annotations=None,
                mode="asr",
                out=listen_cuts._REPO_ROOT / "private-test-output",
                targets_per_clip=1,
                seed=1,
                head_ms=0,
                tail_ms=0,
                min_letters=3,
                limit_clips=None,
            )
            with self.assertRaises(ValueError):
                listen_cuts.prepare(args)

    def test_prepare_requires_annotations(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, _ = fixture(root)
            with self.assertRaisesRegex(ValueError, "--annotations is required"):
                self.run_prepare(manifest, clips, hyp, root / "out", annotations=None)

    def test_prepare_refuses_nonempty_judgments_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, _ = fixture(root)
            judgments = root / "out" / "judgments"
            judgments.mkdir(parents=True)
            (judgments / "stale.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "judgments directory"):
                self.run_prepare(manifest, clips, hyp, root / "out")

    def test_bad_frame_rate_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, _ = fixture(root)
            path = clips / "c0001.wav"
            data = bytearray(path.read_bytes())
            data[24:28] = b"\0\0\0\0"
            path.write_bytes(data)
            result = self.run_prepare(manifest, clips, hyp, root / "out")
            self.assertEqual(result["items"], [])

    def test_same_format_altered_samples_are_skipped_as_identity_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, _ = fixture(root)
            path = clips / "c0001.wav"
            data = bytearray(path.read_bytes())
            data[44] ^= 1
            path.write_bytes(data)
            result = self.run_prepare(manifest, clips, hyp, root / "out")
            self.assertEqual(result["items"], [])
            self.assertEqual(
                result["exclusions"]["clips"], {"clip identity mismatch": 1}
            )

    def test_prepare_refuses_any_existing_output_content_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, _ = fixture(root)
            for name in ("items.json", "unrelated.txt"):
                output = root / name.replace(".", "-") / "out"
                output.mkdir(parents=True)
                existing = output / name
                existing.write_text("existing")
                before = {
                    path.relative_to(output): path.read_bytes()
                    for path in output.rglob("*") if path.is_file()
                }
                with self.assertRaisesRegex(ValueError, "already exists|new empty"):
                    self.run_prepare(manifest, clips, hyp, output)
                self.assertEqual(before, {
                    path.relative_to(output): path.read_bytes()
                    for path in output.rglob("*") if path.is_file()
                })

    def test_summary_rates_partial_judging_and_privacy(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            outdir = root / "set"
            outdir.mkdir()
            items = [
                {
                    "item_id": f"i{i:04}",
                    "clip_id": f"c{i:04}",
                    "word": "secretword",
                    "start": 0,
                    "end": duration,
                    "clip_duration": clip,
                }
                for i, duration, clip in (
                    (1, 0.1, 0.5),
                    (2, 0.3, 2),
                    (3, 0.7, 5),
                    (4, 0.1, 12),
                    (5, 0.2, 2),
                )
            ]
            (outdir / "items.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "mode": "asr",
                        "english_annotations": True,
                        "run_id": "0123456789abcdef",
                        "head_ms": 0,
                        "tail_ms": 0,
                        "seed": 7,
                        "items": items,
                    }
                ),
                encoding="utf-8",
            )
            judgments = [
                ("none", "no"),
                ("start", "before"),
                ("none", "after"),
                ("start", "no"),
                ("none", "no"),
            ]
            (outdir / "judgments").mkdir()
            for index, (residue, damage) in enumerate(judgments, 1):
                (outdir / "judgments" / f"i{index:04}.json").write_text(
                    json.dumps(
                        {
                            "schema": 1,
                            "item_id": f"i{index:04}",
                            "residue": residue,
                            "neighbor_damage": damage,
                            "note": "private note",
                            "judged_at": "now",
                            "run_id": "0123456789abcdef",
                        }
                    ),
                    encoding="utf-8",
                )
            args = Namespace(
                items_dir=outdir,
                out=root / "aggregate.json",
                markdown=None,
                label="pilot",
                protocol_revision="rev",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                aggregate = listen_cuts.summarize(args)
            self.assertEqual(
                (aggregate["n_items"], aggregate["n_judged"], aggregate["n_unjudged"]),
                (5, 5, 0),
            )
            self.assertAlmostEqual(aggregate["overall"]["clean_cut_rate"], 2 / 5)
            self.assertAlmostEqual(aggregate["overall"]["residual_rate"], 2 / 5)
            self.assertAlmostEqual(aggregate["overall"]["neighbor_damage_rate"], 2 / 5)
            self.assertFalse(aggregate["overall"]["small_n"])
            self.assertTrue(aggregate["clip_duration"]["<1"]["small_n"])
            self.assertTrue(aggregate["english_annotations"])
            self.assertEqual(
                {
                    key: aggregate["target_span_duration"][key]["n"]
                    for key in ("<0.2", "0.2-0.5", ">=0.5")
                },
                {"<0.2": 2, "0.2-0.5": 2, ">=0.5": 1},
            )
            self.assertEqual(
                {
                    key: aggregate["clip_duration"][key]["n"]
                    for key in ("<1", "1-3", "3-10", ">=10")
                },
                {"<1": 1, "1-3": 2, "3-10": 1, ">=10": 1},
            )
            encoded = json.dumps(aggregate)
            for private in ("i0001", "c0001", "secretword", "private note"):
                self.assertNotIn(private, encoded)
            self.assertNotIn("run_id", encoded)

    def test_summary_preserves_inputs_and_refuses_unbound_heldout_judgment(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            with contextlib.redirect_stdout(io.StringIO()):
                prepared = listen_cuts.prepare(Namespace(
                    manifest=manifest, clips_dir=clips, hypotheses=hyp,
                    annotations=annotations, mode="asr", out=root / "items",
                    seed=3, targets_per_clip=1, min_letters=3,
                    head_ms=0, tail_ms=0, limit_clips=None,
                ))
            judgments = root / "judgments"
            judgments.mkdir()
            item_id = prepared["items"][0]["item_id"]
            record = judgments / (item_id + ".json")
            record.write_text(json.dumps({
                "schema": 1, "item_id": item_id, "residue": "none",
                "neighbor_damage": "no", "note": "", "judged_at": "now",
            }), encoding="utf-8")
            args = Namespace(
                items_dir=root / "items", judgments_dir=judgments,
                out=root / "summary.json", markdown=None,
                label="held-out", protocol_revision="synthetic",
            )
            with self.assertRaisesRegex(ValueError, "verified dataset/audio"):
                listen_cuts.summarize(args)
            self.assertFalse(args.out.exists())
            args.label = "pilot"
            for protected in (root / "items" / "items.json", record):
                args.out = protected
                before = protected.read_bytes()
                with self.assertRaisesRegex(ValueError, "disjoint"):
                    listen_cuts.summarize(args)
                self.assertEqual(protected.read_bytes(), before)
            args.out = root / "summary.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(listen_cuts.summarize(args)["n_judged"], 1)

    def test_bound_evidence_and_foreign_dataset_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            data = json.loads(manifest.read_text(encoding="utf-8"))
            binding = {
                "dataset_fingerprint": fingerprint(data),
                "source_sha256": data["clips"][0]["source_sha256"],
            }
            annotation_path = annotations / "c0001.json"
            annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
            annotation.update(binding)
            annotation_path.write_text(json.dumps(annotation), encoding="utf-8")
            hypothesis = json.loads(hyp.read_text(encoding="utf-8"))
            hypothesis.update(binding)
            def save_hypothesis():
                hyp.write_text(json.dumps(hypothesis) + "\n", encoding="utf-8")
                (root / "run.json").write_text(json.dumps({
                    "dataset_fingerprint": binding["dataset_fingerprint"],
                    "hypotheses_id": hashlib.sha256(hyp.read_bytes()).hexdigest(),
                }), encoding="utf-8")
            save_hypothesis()
            args = Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=hyp, annotations=annotations,
                mode="asr", out=root / "items", seed=3, targets_per_clip=1,
                min_letters=3, head_ms=0, tail_ms=0, limit_clips=None,
            )
            with contextlib.redirect_stdout(io.StringIO()):
                items = listen_cuts.prepare(args)
            self.assertTrue(items["source_identities_verified"])
            judgments = root / "judgments"
            judgments.mkdir()
            item_id = items["items"][0]["item_id"]
            record = judgments / (item_id + ".json")
            judgment = {
                "schema": 1, "item_id": item_id, "residue": "none",
                "neighbor_damage": "no", "note": "", "judged_at": "now",
            }
            record.write_text(json.dumps(judgment), encoding="utf-8")
            summary = Namespace(
                items_dir=args.out, judgments_dir=judgments, out=root / "aggregate.json",
                markdown=None, label="held-out", protocol_revision="synthetic",
                manifest=manifest, hypotheses=hyp, annotations=annotations,
            )
            with self.assertRaisesRegex(ValueError, "schema 2 judgments"):
                listen_cuts.summarize(summary)
            judgment.update(schema=2, status="complete", run_id=items["run_id"])
            record.write_text(json.dumps(judgment), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(listen_cuts.summarize(summary)["n_judged"], 1)
            args.out = root / "foreign"
            hypothesis["dataset_fingerprint"] = "1" * 64
            save_hypothesis()
            with self.assertRaisesRegex(ValueError, "dataset/audio identity mismatch"):
                listen_cuts.prepare(args)
            self.assertFalse(args.out.exists())

    def test_summary_rejects_mismatched_judgment_run_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            outdir = root / "set"
            outdir.mkdir()
            (outdir / "items.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "mode": "asr",
                        "head_ms": 0,
                        "tail_ms": 0,
                        "seed": 1,
                        "run_id": "current",
                        "items": [
                            {
                                "item_id": "i0001",
                                "start": 0,
                                "end": 1,
                                "clip_duration": 2,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            judgments = outdir / "judgments"
            judgments.mkdir()
            (judgments / "i0001.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "item_id": "i0001",
                        "residue": "none",
                        "neighbor_damage": "no",
                        "note": "",
                        "judged_at": "now",
                        "run_id": "stale",
                    }
                ),
                encoding="utf-8",
            )
            args = Namespace(
                items_dir=outdir,
                out=root / "aggregate.json",
                markdown=None,
                label="pilot",
                protocol_revision="rev",
            )
            with self.assertRaisesRegex(ValueError, "run_id"):
                listen_cuts.summarize(args)

    def test_heldout_summary_rechecks_fresh_manifest_hypotheses_and_annotations(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            data = json.loads(manifest.read_text())
            binding = {
                "dataset_fingerprint": fingerprint(data),
                "source_sha256": data["clips"][0]["source_sha256"],
            }
            ann_path = annotations / "c0001.json"
            ann = json.loads(ann_path.read_text())
            ann.update(binding)
            ann_path.write_text(json.dumps(ann))
            record = json.loads(hyp.read_text())
            record.update(binding)
            hyp.write_text(json.dumps(record) + "\n")
            (root / "run.json").write_text(json.dumps({
                "dataset_fingerprint": binding["dataset_fingerprint"],
                "hypotheses_id": hashlib.sha256(hyp.read_bytes()).hexdigest(),
            }))
            with contextlib.redirect_stdout(io.StringIO()):
                prepared = self.run_prepare(manifest, clips, hyp, root / "items", annotations=annotations)
            item_id = prepared["items"][0]["item_id"]
            judgments = root / "judgments"
            judgments.mkdir()
            (judgments / f"{item_id}.json").write_text(json.dumps({
                "schema": 2, "item_id": item_id, "run_id": prepared["run_id"],
                "status": "complete", "residue": "none", "neighbor_damage": "no",
                "note": "", "judged_at": "now",
            }))

            def summarize(out):
                return listen_cuts.summarize(Namespace(
                    items_dir=root / "items", judgments_dir=judgments, out=out,
                    markdown=None, label="held-out", protocol_revision="test",
                    manifest=manifest, hypotheses=hyp, annotations=annotations,
                    paired_hypotheses=None,
                ))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(summarize(root / "valid.json")["n_judged"], 1)
            for suffix in ("orig", "cut"):
                audio = root / "items" / "audio" / f"{item_id}_{suffix}.wav"
                original_audio = audio.read_bytes()
                audio.write_bytes(original_audio + b"modified")
                with self.assertRaisesRegex(ValueError, "prepared audio identity"):
                    summarize(root / f"modified-{suffix}.json")
                self.assertFalse((root / f"modified-{suffix}.json").exists())
                audio.write_bytes(original_audio)
            ann["quality_note"] = "corrected"
            ann_path.write_text(json.dumps(ann))
            with self.assertRaisesRegex(ValueError, "annotation identity mismatch"):
                summarize(root / "stale-annotation.json")
            self.assertFalse((root / "stale-annotation.json").exists())
            ann["quality_note"] = ""
            ann_path.write_text(json.dumps(ann))
            hyp.write_text(json.dumps(record) + "\n ")
            with self.assertRaisesRegex(ValueError, "hypothesis identity mismatch"):
                summarize(root / "stale-hypothesis.json")
            self.assertFalse((root / "stale-hypothesis.json").exists())
            hyp.write_text(json.dumps(record) + "\n")
            run_path = root / "run.json"
            run_path.write_text(json.dumps({
                "dataset_fingerprint": binding["dataset_fingerprint"],
                "hypotheses_id": hashlib.sha256(hyp.read_bytes()).hexdigest(),
            }))
            run_path.write_text(run_path.read_text() + " ")
            with self.assertRaisesRegex(ValueError, "hypothesis run identity mismatch"):
                summarize(root / "stale-run.json")
            self.assertFalse((root / "stale-run.json").exists())
            run_path.write_text(json.dumps({
                "dataset_fingerprint": binding["dataset_fingerprint"],
                "hypotheses_id": hashlib.sha256(hyp.read_bytes()).hexdigest(),
            }))
            manifest.write_text(manifest.read_text() + " ")
            with self.assertRaisesRegex(ValueError, "manifest identity mismatch"):
                summarize(root / "stale-manifest.json")
            self.assertFalse((root / "stale-manifest.json").exists())

    def test_prepare_refuses_stale_run_and_reference_annotation_bindings(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            dataset = fingerprint(json.loads(manifest.read_text()))
            record = json.loads(hyp.read_text())
            record.update(
                dataset_fingerprint=dataset,
                source_sha256=json.loads(manifest.read_text())["clips"][0]["source_sha256"],
                mode="reference-aligned",
                reference_fingerprint="0" * 64,
            )
            hyp.write_text(json.dumps(record) + "\n")
            (root / "run.json").write_text(json.dumps({
                "dataset_fingerprint": dataset,
                "hypotheses_id": "1" * 64,
            }))
            with self.assertRaisesRegex(ValueError, "hypothesis run identity mismatch"):
                self.run_prepare(
                    manifest, clips, hyp, root / "stale-run", annotations=annotations,
                    mode="reference-aligned",
                )
            (root / "run.json").write_text(json.dumps({
                "dataset_fingerprint": dataset,
                "hypotheses_id": hashlib.sha256(hyp.read_bytes()).hexdigest(),
            }))
            with self.assertRaisesRegex(ValueError, "reference annotation identity mismatch"):
                self.run_prepare(
                    manifest, clips, hyp, root / "stale-reference", annotations=annotations,
                    mode="reference-aligned",
                )

    def test_bad_protocol_revision_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "items.json").write_text(
                json.dumps({"schema": 1, "mode": "asr", "items": []}),
                encoding="utf-8",
            )
            (root / "judgments").mkdir()
            args = Namespace(
                items_dir=root,
                out=root / "aggregate.json",
                markdown=None,
                label="pilot",
                protocol_revision="bad/revision",
            )
            with self.assertRaisesRegex(ValueError, "protocol revision"):
                listen_cuts.summarize(args)


if __name__ == "__main__":
    unittest.main()
