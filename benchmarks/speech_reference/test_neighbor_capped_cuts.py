"""Synthetic contracts for the bounded neighboring-word research renderer."""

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


class NeighborCappedTailTests(unittest.TestCase):
    def test_cap_known_answers_and_invalid_or_missing_neighbors(self) -> None:
        extra = listen_cuts.neighbor_capped_extra_tail_ms
        self.assertEqual(extra(0.1, 0.2, {"start": 0.5, "end": 0.6}, 1.0, 60, 10), 60)
        self.assertAlmostEqual(extra(0.1, 0.2, {"start": 0.33, "end": 0.4}, 1.0, 60, 10), 40)
        self.assertEqual(extra(0.1, 0.2, {"start": 0.28, "end": 0.4}, 1.0, 60, 10), 0)
        self.assertEqual(extra(0.1, 0.2, None, 1.0, 60, 10), 0)
        self.assertEqual(extra(0.1, 0.2, {"start": None, "end": None}, 1.0, 60, 10), 0)
        # An untimed immediate successor is not skipped in favor of a later word.
        words = [
            {"start": 0.1, "end": 0.2},
            {"start": None, "end": None},
            {"start": 0.4, "end": 0.5},
        ]
        self.assertEqual(extra(0.1, 0.2, words[1], 1.0, 60, 10), 0)
        self.assertEqual(extra(0.1, 0.2, {"start": 0.2, "end": 0.3}, 1.0, 60, 10), 0)
        self.assertEqual(extra(0.1, 0.2, {"start": 0.19, "end": 0.3}, 1.0, 60, 10), 0)
        self.assertEqual(extra(float("nan"), 0.2, {"start": 0.4, "end": 0.5}, 1.0, 60, 10), 0)
        self.assertEqual(extra(0.1, 0.2, {"start": 0.4, "end": 0.5}, 1.0, float("inf"), 10), 0)

    def test_neighbor_render_matches_direct_censor_blocks_and_clamps_edge(self) -> None:
        rate, channels, width, frames = 1000, 1, 2, 1000
        raw = (10000).to_bytes(width, "little", signed=True) * frames
        extra_ms = 40
        info = PCMFormat(rate=rate, channels=channels, representation="s16", frames=frames)
        step = BLOCK_FRAMES * info.frame_bytes
        expected = b"".join(
            censor_blocks(
                info,
                [raw[offset : offset + step] for offset in range(0, len(raw), step)],
                [(0.1, 0.2)],
                before=0.080,
                after=0.080 + extra_ms / 1000,
                fade=0.008,
                curve="cosine",
            )
        )
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "cut.wav"
            cut_start, cut_end, _ = listen_cuts._write_cut(
                raw, channels, rate, width, frames, destination, 0.1, 0.2,
                80, 80, renderer=listen_cuts.NEIGHBOR_RENDERER, extra_ms=extra_ms,
            )
            with wave.open(str(destination), "rb") as rendered:
                actual = rendered.readframes(frames)
        self.assertEqual(actual, expected)
        self.assertAlmostEqual(cut_start, 0.02)
        self.assertAlmostEqual(cut_end, 0.32)
        self.assertEqual(actual[100 * width : 200 * width], b"\0" * (100 * width))
        no_extra = listen_cuts._render_cut(
            raw, channels, rate, width, frames, 0.1, 0.2, 80, 80,
            renderer=listen_cuts.NEIGHBOR_RENDERER, extra_ms=0,
        )
        baseline = listen_cuts._render_cut(
            raw, channels, rate, width, frames, 0.1, 0.2, 80, 80,
            renderer=listen_cuts.PRODUCTION_RENDERER,
        )
        self.assertEqual(no_extra[0], baseline[0])
        self.assertAlmostEqual(no_extra[2], 0.28)
        # At clip edge, production censor_blocks clamps the actual rendered bounds.
        edge = listen_cuts._render_cut(
            raw, channels, rate, width, frames, 0.9, 0.95, 80, 80,
            renderer=listen_cuts.NEIGHBOR_RENDERER, extra_ms=60,
        )
        self.assertEqual(edge[2], 1.0)

    def test_prepare_replay_metadata_verification_and_summary(self) -> None:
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
            neighbor = _prepare(
                manifest, clips, hypotheses, annotations, root / "neighbor",
                cut_renderer=listen_cuts.NEIGHBOR_RENDERER, head_ms=80, tail_ms=80,
                max_extra_ms=60, guard_ms=10, paired_with=root / "production",
            )
            self.assertEqual(neighbor["cut_renderer"]["name"], "neighbor-capped-tail")
            self.assertEqual(neighbor["cut_renderer"]["max_extra_ms"], 60)
            self.assertEqual(neighbor["cut_renderer"]["guard_ms"], 10)
            self.assertEqual(
                {(item["clip_id"], item["word_index"]) for item in neighbor["items"]},
                {(item["clip_id"], item["word_index"]) for item in production["items"]},
            )
            self.assertTrue(all("extra_ms" in item and "cap_bound" in item for item in neighbor["items"]))
            self.assertEqual(
                listen_cuts.verify_cut_renders(root / "neighbor"), len(neighbor["items"])
            )
            (root / "neighbor" / "judgments").mkdir()
            aggregate = listen_cuts.summarize(Namespace(
                items_dir=root / "neighbor", judgments_dir=root / "neighbor" / "judgments",
                out=root / "summary.json", markdown=None, label="pilot",
                protocol_revision="synthetic",
            ))
            self.assertEqual(aggregate["markers"]["cut_renderer"], "neighbor-capped-tail")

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


if __name__ == "__main__":
    unittest.main()
