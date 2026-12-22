"""Synthetic contracts for the mirror head and bounded-tail renderer."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path

import listen_cuts
from test_production_cuts import _prepare
from test_listen_cuts import fixture


class NeighborBoundedHeadTailTests(unittest.TestCase):
    def test_head_rule_known_answers_and_immediate_predecessor(self) -> None:
        head = listen_cuts.neighbor_bounded_head_seconds
        self.assertEqual(head(0.5, None, 1.0, 60, 40, is_first=True), (0.14, "head-first-word"))
        self.assertEqual(
            head(0.5, {"start": 0.1, "end": 0.2}, 1.0, 60, 40),
            (0.14, "head-bounded-extended"),
        )
        self.assertEqual(
            head(0.5, {"start": 0.3, "end": 0.4}, 1.0, 60, 40),
            (0.06, "head-bounded-shortened"),
        )
        self.assertEqual(
            head(0.5, {"start": 0.1, "end": 0.46}, 1.0, 60, 40),
            (0.0, "head-bounded-shortened"),
        )
        for previous, rule_class in (
            ({"start": None, "end": None}, "head-previous-untimed"),
            ({"start": -0.1, "end": 0.2}, "head-previous-invalid"),
            ({"start": 0.2, "end": 0.5}, "head-previous-invalid"),
            ({"start": 0.3, "end": 0.6}, "head-previous-invalid"),
        ):
            self.assertEqual(head(0.5, previous, 1.0, 60, 40), (0.08, rule_class))
        self.assertEqual(
            head(0.5, {"start": 0.1, "end": 0.38}, 1.0, 0, 40),
            (0.08, "head-bounded-baseline-range"),
        )
        self.assertEqual(head(0.5, None, 1.0, 0, 40, is_first=True), (0.08, "head-first-word"))

    def test_head_known_frames_target_and_outside_audio_and_clip_edge(self) -> None:
        rate, width, frames = 1000, 2, 1000
        raw = (10000).to_bytes(width, "little", signed=True) * frames
        rendered, cut_start, cut_end, _ = listen_cuts._render_cut(
            raw, 1, rate, width, frames, 0.3, 0.4, 80, 80,
            renderer=listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
            before_ms=60, after_ms=80,
        )
        with wave.open(io.BytesIO(rendered), "rb") as stream:
            samples = stream.readframes(frames)
        self.assertAlmostEqual(cut_start, 0.24)
        self.assertAlmostEqual(cut_end, 0.48)
        # The outer 8 ms cosine fade starts at cut_start, frame 240.
        self.assertEqual(
            [listen_cuts._decode(samples[i * width : (i + 1) * width], width)
             for i in range(240, 248)],
            [10000, 9619, 8536, 6913, 5000, 3087, 1464, 381],
        )
        self.assertEqual(samples[300 * width : 400 * width], b"\0" * (100 * width))
        self.assertEqual(samples[:240 * width], raw[:240 * width])
        self.assertEqual(samples[480 * width :], raw[480 * width :])
        for before_ms, expected_start in ((0, 0.3), (4, 0.296)):
            with self.subTest(before_ms=before_ms):
                cut, cut_start, cut_end, duration = listen_cuts._render_cut(
                    raw, 1, rate, width, frames, 0.3, 0.4, 80, 80,
                    renderer=listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
                    before_ms=before_ms, after_ms=80,
                )
                with wave.open(io.BytesIO(cut), "rb") as stream:
                    self.assertEqual(
                        (stream.getnchannels(), stream.getframerate(),
                         stream.getsampwidth(), stream.getnframes()),
                        (1, rate, width, frames),
                    )
                    rendered = stream.readframes(frames)
                self.assertAlmostEqual(cut_start, expected_start, delta=1 / rate)
                self.assertAlmostEqual(cut_end, 0.48)
                first = round(cut_start * rate)
                last = round(cut_end * rate)
                target_first, target_last = round(0.3 * rate), round(0.4 * rate)
                self.assertEqual(
                    rendered[target_first * width : target_last * width],
                    b"\0" * ((target_last - target_first) * width),
                )
                if before_ms == 4:
                    # down=min(8 fade frames, 4 head frames)=4. From
                    # _gain((start+down-frame)/down), gain(k) is
                    # (1+cos(pi*k/4))/2: 1, .85355, .5, .14645.
                    self.assertEqual(
                        [listen_cuts._decode(
                            rendered[i * width : (i + 1) * width], width
                        ) for i in range(296, 300)],
                        [10000, 8536, 5000, 1464],
                    )
                else:
                    # A zero head gives down=0: no leading fade, and target
                    # frame 300 is already silent.
                    self.assertEqual(
                        rendered[299 * width : 300 * width],
                        raw[299 * width : 300 * width],
                    )
                self.assertEqual(rendered[: first * width], raw[: first * width])
                self.assertEqual(rendered[last * width :], raw[last * width :])
        edge = listen_cuts._render_cut(
            raw, 1, rate, width, frames, 0.05, 0.1, 80, 80,
            renderer=listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
            before_ms=140, after_ms=80,
        )
        self.assertEqual(edge[1], 0.0)
        with wave.open(io.BytesIO(edge[0]), "rb") as stream:
            self.assertEqual(len(stream.readframes(frames)), len(raw))

    def test_tail_bytes_are_reused_and_cut_never_shortens_target(self) -> None:
        raw = (10000).to_bytes(2, "little", signed=True) * 1000
        for before in (80, 140, 0):
            tail = listen_cuts._render_cut(
                raw, 1, 1000, 2, 1000, 0.2, 0.3, 80, 80,
                renderer=listen_cuts.NEIGHBOR_RENDERER, after_ms=140,
            )
            both = listen_cuts._render_cut(
                raw, 1, 1000, 2, 1000, 0.2, 0.3, 80, 80,
                renderer=listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
                after_ms=140, before_ms=before,
            )
            # For 80 ms, complete cut WAVs are byte-identical, including the tail part.
            if before == 80:
                self.assertEqual(tail[0], both[0])
            self.assertLessEqual(both[1], 0.2)
            self.assertGreaterEqual(both[2], 0.3)

    def test_prepare_metadata_replay_guard_and_verification(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            production = _prepare(
                manifest, clips, hypotheses, annotations, root / "production",
                cut_renderer=listen_cuts.PRODUCTION_RENDERER, head_ms=80, tail_ms=80,
                targets_per_clip=20,
            )
            tail = _prepare(
                manifest, clips, hypotheses, annotations, root / "tail",
                cut_renderer=listen_cuts.NEIGHBOR_RENDERER, head_ms=80, tail_ms=80,
                max_extra_ms=60, guard_ms=40, paired_with=root / "production",
            )
            with self.assertRaisesRegex(ValueError, "requires nonnegative --guard-ms"):
                _prepare(
                    manifest, clips, hypotheses, annotations, root / "missing-guard",
                    cut_renderer=listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
                    head_ms=80, tail_ms=80,
                )
            head_tail = _prepare(
                manifest, clips, hypotheses, annotations, root / "head-tail",
                cut_renderer=listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
                head_ms=80, tail_ms=80, max_extra_ms=60, max_head_extra_ms=60,
                guard_ms=40, paired_with=root / "tail",
            )
            self.assertEqual(head_tail["cut_renderer"]["max_head_extra_ms"], 60)
            self.assertEqual(head_tail["cut_renderer"]["name"], "neighbor-bounded-head-tail")
            self.assertEqual(
                {(item["clip_id"], item["word_index"]) for item in head_tail["items"]},
                {(item["clip_id"], item["word_index"]) for item in tail["items"]},
            )
            tails = {
                (item["clip_id"], item["word_index"]): (item["tail_ms"], item["tail_class"])
                for item in tail["items"]
            }
            self.assertTrue(all(
                (item["tail_ms"], item["tail_class"])
                == tails[(item["clip_id"], item["word_index"])]
                for item in head_tail["items"]
            ))
            self.assertTrue(all(item["start"] >= item["cut_start"] for item in head_tail["items"]))
            self.assertTrue(all(item["end"] <= item["cut_end"] for item in head_tail["items"]))
            self.assertEqual(
                listen_cuts.verify_cut_renders(root / "head-tail"), len(head_tail["items"])
            )
            production_child = _prepare(
                manifest, clips, hypotheses, annotations, root / "head-from-production",
                cut_renderer=listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
                head_ms=80, tail_ms=80, guard_ms=40, paired_with=root / "production",
            )
            self.assertEqual(len(production_child["items"]), len(production["items"]))
            predecessor_path = root / "production" / "items.json"
            predecessor_data = json.loads(predecessor_path.read_text(encoding="utf-8"))
            predecessor_data["items"][0]["start"] += 0.001
            predecessor_path.write_text(json.dumps(predecessor_data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "paired target interval differs"):
                _prepare(
                    manifest, clips, hypotheses, annotations, root / "mismatched",
                    cut_renderer=listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
                    head_ms=80, tail_ms=80, guard_ms=40,
                    paired_with=root / "production",
                )
            with self.assertRaises(ValueError):
                _prepare(
                    manifest, clips, hypotheses, annotations, root / "illegal",
                    cut_renderer=listen_cuts.PRODUCTION_RENDERER,
                    head_ms=80, tail_ms=80, paired_with=root / "tail",
                )

            path = root / "head-tail" / "items.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["items"][0]["head_class"] = "head-previous-untimed"
            data["items"][0]["head_ms"] = 3
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid neighbor-bounded item metadata"):
                listen_cuts.load_items(root / "head-tail")

    def test_cli_requires_explicit_guard(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            args = [
                "prepare", "--manifest", str(manifest), "--clips-dir", str(clips),
                "--hypotheses", str(hypotheses), "--annotations", str(annotations),
                "--mode", "asr", "--out", str(root / "out"), "--seed", "3",
                "--head-ms", "80", "--tail-ms", "80", "--cut-renderer",
                listen_cuts.NEIGHBOR_HEAD_TAIL_RENDERER,
            ]
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(listen_cuts.main(args), 2)
            self.assertFalse((root / "out").exists())


if __name__ == "__main__":
    unittest.main()
