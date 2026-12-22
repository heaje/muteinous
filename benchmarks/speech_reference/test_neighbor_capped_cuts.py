"""Synthetic contracts for the neighboring-word-bounded research renderer."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import wave
from argparse import Namespace
from pathlib import Path

import listen_cuts
from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, censor_blocks
from test_production_cuts import _prepare
from test_listen_cuts import fixture


class NeighborBoundedTailTests(unittest.TestCase):
    def test_tail_rule_known_answers_for_neighbor_and_final_cases(self) -> None:
        tail = listen_cuts.neighbor_bounded_tail_seconds
        duration, maximum, guard = 1.0, 60, 40
        self.assertEqual(
            tail(0.2, {"start": 0.6, "end": 0.7}, duration, maximum, guard),
            (0.14, "bounded-extended"),
        )
        partial, partial_class = tail(
            0.2, {"start": 0.35, "end": 0.4}, duration, maximum, guard
        )
        self.assertAlmostEqual(partial, 0.11)
        self.assertEqual(partial_class, "bounded-extended")
        same, same_class = tail(0.2, {"start": 0.32, "end": 0.4}, duration, maximum, guard)
        self.assertAlmostEqual(same, 0.08)
        self.assertEqual(same_class, "bounded-baseline-range")
        self.assertEqual(
            tail(0.2, {"start": 0.27, "end": 0.3}, duration, maximum, guard),
            (0.03, "bounded-shortened"),
        )
        self.assertEqual(
            tail(0.2, {"start": 0.24, "end": 0.3}, duration, maximum, guard),
            (0.0, "bounded-shortened"),
        )
        self.assertEqual(tail(0.2, None, duration, maximum, guard, is_last=True), (0.14, "final"))

    def test_untimed_next_is_not_skipped_and_invalid_neighbors_keep_baseline(self) -> None:
        tail = listen_cuts.neighbor_bounded_tail_seconds
        sequence = [
            {"start": 0.1, "end": 0.2},
            {"start": None, "end": None},
            {"start": 0.4, "end": 0.5},
        ]
        self.assertEqual(tail(0.2, sequence[1], 1.0, 60, 40), (0.08, "next-untimed"))
        self.assertEqual(
            tail(0.2, {"start": 0.2, "end": 0.3}, 1.0, 60, 40),
            (0.08, "next-invalid"),
        )
        self.assertEqual(
            tail(0.2, {"start": 0.19, "end": 0.3}, 1.0, 60, 40),
            (0.08, "next-invalid"),
        )
        self.assertEqual(
            tail(0.2, {"start": float("inf"), "end": 0.5}, 1.0, 60, 40),
            (0.08, "next-invalid"),
        )

    def test_zero_and_short_tails_have_independent_known_frame_answers(self) -> None:
        rate, width, frames = 1000, 2, 1000
        level = 10000
        raw = level.to_bytes(width, "little", signed=True) * frames
        # Independent cosine known answers at 1 kHz: the 8 ms pre-fade in the
        # 80 ms head margin is [10000, 9619, ..., 381]. A zero tail has no
        # trailing fade; a 2 ms tail has two gains of 1/2 and 1.
        fade_out = [10000, 9619, 8536, 6913, 5000, 3087, 1464, 381]
        cases = {
            0: [level] * 120 + fade_out + [0] * 172 + [level] * 700,
            2: [level] * 120 + fade_out + [0] * 172 + [5000, level] + [level] * 698,
        }
        for tail_ms, expected in cases.items():
            with self.subTest(tail_ms=tail_ms):
                rendered, _, cut_end, _ = listen_cuts._render_cut(
                    raw,
                    1,
                    rate,
                    width,
                    frames,
                    0.2,
                    0.3,
                    80,
                    80,
                    renderer=listen_cuts.NEIGHBOR_RENDERER,
                    after_ms=tail_ms,
                )
                with wave.open(io.BytesIO(rendered), "rb") as stream:
                    samples = stream.readframes(frames)
                values = [
                    listen_cuts._decode(samples[i * width : (i + 1) * width], width)
                    for i in range(frames)
                ]
                self.assertEqual(values, expected)
                self.assertAlmostEqual(cut_end, 0.3 + tail_ms / 1000)

    def test_renderer_byte_equivalence_clamp_and_item_metadata(self) -> None:
        rate, channels, width, frames = 1000, 1, 2, 1000
        raw = (10000).to_bytes(width, "little", signed=True) * frames
        for tail_ms in (0, 30, 140):
            with self.subTest(tail_ms=tail_ms):
                wrapped = listen_cuts._render_cut(
                    raw, channels, rate, width, frames, 0.1, 0.2, 80, 80,
                    renderer=listen_cuts.NEIGHBOR_RENDERER, after_ms=tail_ms,
                )
                info = PCMFormat(
                    rate=rate, channels=channels, representation="s16", frames=frames
                )
                step = BLOCK_FRAMES * info.frame_bytes
                direct = b"".join(
                    censor_blocks(
                        info,
                        [raw[offset : offset + step] for offset in range(0, len(raw), step)],
                        [(0.1, 0.2)],
                        before=0.080,
                        after=tail_ms / 1000,
                        fade=0.008,
                        curve="cosine",
                    )
                )
                with wave.open(io.BytesIO(wrapped[0]), "rb") as stream:
                    actual = stream.readframes(frames)
                self.assertEqual(actual, direct)
                self.assertEqual(actual[100 * width : 200 * width], b"\0" * (100 * width))
                self.assertAlmostEqual(wrapped[2], 0.2 + tail_ms / 1000)

        edge = listen_cuts._render_cut(
            raw, channels, rate, width, frames, 0.9, 0.95, 80, 80,
            renderer=listen_cuts.NEIGHBOR_RENDERER, after_ms=140,
        )
        self.assertEqual(edge[2], 1.0)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            production = _prepare(
                manifest, clips, hypotheses, annotations, root / "production",
                cut_renderer=listen_cuts.PRODUCTION_RENDERER, head_ms=80, tail_ms=80,
                targets_per_clip=20,
            )
            with self.assertRaisesRegex(ValueError, "requires nonnegative --guard-ms"):
                _prepare(
                    manifest, clips, hypotheses, annotations, root / "missing-guard",
                    cut_renderer=listen_cuts.NEIGHBOR_RENDERER, head_ms=80, tail_ms=80,
                )
            bounded = _prepare(
                manifest, clips, hypotheses, annotations, root / "bounded",
                cut_renderer=listen_cuts.NEIGHBOR_RENDERER, head_ms=80, tail_ms=80,
                max_extra_ms=60, guard_ms=40, paired_with=root / "production",
            )
            self.assertEqual(bounded["cut_renderer"]["name"], "neighbor-bounded-tail")
            self.assertEqual(bounded["cut_renderer"]["rule"], "bounded-tail v1")
            self.assertEqual(
                {(item["clip_id"], item["word_index"]) for item in bounded["items"]},
                {(item["clip_id"], item["word_index"]) for item in production["items"]},
            )
            final = next(item for item in bounded["items"] if item["word_index"] == 5)
            self.assertEqual(final["tail_class"], "final")
            self.assertEqual(final["tail_ms"], 140)
            self.assertTrue(final["tail_clamped"])
            self.assertEqual(
                listen_cuts.verify_cut_renders(root / "bounded"), len(bounded["items"])
            )
            (root / "bounded" / "judgments").mkdir()
            aggregate = listen_cuts.summarize(Namespace(
                items_dir=root / "bounded", judgments_dir=root / "bounded" / "judgments",
                out=root / "summary.json", markdown=None, label="pilot",
                protocol_revision="synthetic",
            ))
            self.assertEqual(aggregate["markers"]["cut_renderer"], "neighbor-bounded-tail")

    def test_missing_guard_is_refused_by_cli(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            args = [
                "prepare", "--manifest", str(manifest), "--clips-dir", str(clips),
                "--hypotheses", str(hypotheses), "--annotations", str(annotations),
                "--mode", "asr", "--out", str(root / "out"), "--seed", "3",
                "--head-ms", "80", "--tail-ms", "80", "--cut-renderer",
                listen_cuts.NEIGHBOR_RENDERER,
            ]
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(listen_cuts.main(args), 2)
            self.assertFalse((root / "out").exists())

    def test_replay_requires_identical_target_interval(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            production = _prepare(
                manifest, clips, hypotheses, annotations, root / "production",
                cut_renderer=listen_cuts.PRODUCTION_RENDERER, head_ms=80, tail_ms=80,
                targets_per_clip=20,
            )
            accepted = _prepare(
                manifest, clips, hypotheses, annotations, root / "bounded",
                cut_renderer=listen_cuts.NEIGHBOR_RENDERER, head_ms=80, tail_ms=80,
                max_extra_ms=60, guard_ms=40, paired_with=root / "production",
            )
            predecessor_by_target = {
                (item["clip_id"], item["word_index"]): item for item in production["items"]
            }
            for item in accepted["items"]:
                predecessor = predecessor_by_target[(item["clip_id"], item["word_index"])]
                self.assertEqual((item["start"], item["end"]), (predecessor["start"], predecessor["end"]))

            predecessor_path = root / "production" / "items.json"
            predecessor_data = json.loads(predecessor_path.read_text(encoding="utf-8"))
            predecessor_data["items"][0]["start"] += 0.001
            predecessor_path.write_text(json.dumps(predecessor_data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "paired target interval differs"):
                _prepare(
                    manifest, clips, hypotheses, annotations, root / "mismatched",
                    cut_renderer=listen_cuts.NEIGHBOR_RENDERER, head_ms=80, tail_ms=80,
                    max_extra_ms=60, guard_ms=40, paired_with=root / "production",
                )

    def test_contradictory_tail_class_is_refused_by_load_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            _prepare(
                manifest, clips, hypotheses, annotations, root / "production",
                cut_renderer=listen_cuts.PRODUCTION_RENDERER, head_ms=80, tail_ms=80,
                targets_per_clip=20,
            )
            bounded = _prepare(
                manifest, clips, hypotheses, annotations, root / "bounded",
                cut_renderer=listen_cuts.NEIGHBOR_RENDERER, head_ms=80, tail_ms=80,
                max_extra_ms=60, guard_ms=40, paired_with=root / "production",
            )
            final = next(item for item in bounded["items"] if item["tail_class"] == "final")
            path = root / "bounded" / "items.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            item = next(item for item in data["items"] if item["item_id"] == final["item_id"])
            item["tail_class"] = "bounded-shortened"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid neighbor-bounded item metadata"):
                listen_cuts.load_items(root / "bounded")
            with self.assertRaisesRegex(ValueError, "invalid neighbor-bounded item metadata"):
                listen_cuts.verify_cut_renders(root / "bounded")


if __name__ == "__main__":
    unittest.main()
