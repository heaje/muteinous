from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
import wave
from argparse import Namespace
from pathlib import Path

import listen_cuts
from schema import fingerprint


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
                hyp.write_text(json.dumps(hypothesis) + "\\n", encoding="utf-8")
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

    def test_bad_protocol_revision_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "items.json").write_text(
                json.dumps({"schema": 1, "mode": "asr", "items": []}),
                encoding="utf-8",
            )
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
