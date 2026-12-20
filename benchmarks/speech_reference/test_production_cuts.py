"""Synthetic contracts for the opt-in production-equivalent listening-cut renderer."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import random
import tempfile
import unittest
import wave
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

import listen_cuts
from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, censor_blocks
from muteinous.core.filtering.settings import AudioSettings
from schema import fingerprint
from test_listen_cuts import fixture

PRODUCTION = listen_cuts.PRODUCTION_RENDERER
LEGACY = listen_cuts.LEGACY_RENDERER
REPRESENTATION = {1: "u8", 2: "s16", 3: "s24", 4: "s32"}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _direct(raw: bytes, channels: int, rate: int, width: int, frames: int,
            start: float, end: float) -> bytes:
    """Direct production call with literal 80/80 ms, 8 ms cosine settings, in 4096-frame blocks."""
    info = PCMFormat(
        rate=rate, channels=channels, representation=REPRESENTATION[width], frames=frames
    )
    step = BLOCK_FRAMES * info.frame_bytes
    blocks = [raw[offset : offset + step] for offset in range(0, len(raw), step)]
    return b"".join(
        censor_blocks(
            info, blocks, [(start, end)],
            before=0.08, after=0.08, fade=0.008, curve="cosine",
        )
    )


def _cut_values(raw: bytes, channels: int, width: int, rate: int, frames: int,
                start: float, end: float) -> list[list[int]]:
    """Render one production cut to a WAV and decode it into per-frame channel samples."""
    with tempfile.TemporaryDirectory() as temp:
        destination = Path(temp) / "cut.wav"
        listen_cuts._write_cut(
            raw, channels, rate, width, frames, destination, start, end, 80, 80,
            renderer=PRODUCTION,
        )
        with wave.open(str(destination), "rb") as stream:
            rendered = stream.readframes(frames)
    step = channels * width
    return [
        [
            listen_cuts._decode(
                rendered[frame * step + channel * width : frame * step + (channel + 1) * width],
                width,
            )
            for channel in range(channels)
        ]
        for frame in range(frames)
    ]


def _prepare(manifest: Path, clips: Path, hyp: Path, annotations: Path,
             out: Path, **options: object) -> dict:
    values = dict(
        manifest=manifest, clips_dir=clips, hypotheses=hyp, annotations=annotations,
        mode="asr", out=out, targets_per_clip=3, seed=3, head_ms=0, tail_ms=0,
        min_letters=3, limit_clips=None,
    )
    values.update(options)
    with contextlib.redirect_stdout(io.StringIO()):
        return listen_cuts.prepare(Namespace(**values))


def _summarize(args: Namespace) -> dict:
    with contextlib.redirect_stdout(io.StringIO()):
        return listen_cuts.summarize(args)


def _bound(root: Path) -> tuple[Path, Path, Path, Path]:
    """Fixture bound to its dataset and hypothesis run, so replay evidence verifies."""
    manifest, clips, hypotheses, annotations = fixture(root)
    data = json.loads(manifest.read_text())
    dataset = fingerprint(data)
    binding = {"dataset_fingerprint": dataset, "source_sha256": data["clips"][0]["source_sha256"]}
    annotation_path = annotations / "c0001.json"
    annotation = json.loads(annotation_path.read_text())
    annotation.update(binding)
    annotation_path.write_text(json.dumps(annotation))
    record = json.loads(hypotheses.read_text())
    record.update(binding)
    hypotheses.write_text(json.dumps(record) + "\n")
    (root / "run.json").write_text(json.dumps({
        "dataset_fingerprint": dataset,
        "hypotheses_id": _sha(hypotheses.read_bytes()),
    }))
    return manifest, clips, hypotheses, annotations


class ProductionRendererTests(unittest.TestCase):
    def test_render_matches_direct_censor_blocks_for_formats_rates_and_edges(self) -> None:
        for rate in (1000, 8000, 44100, 48000):
            for channels in (1, 2, 3):
                for width in (1, 2, 3, 4):
                    frames = round(rate * 0.2)
                    duration = frames / rate
                    raw = random.Random(rate + 10 * channels + width).randbytes(
                        frames * channels * width
                    )
                    ranges = {
                        "clip-start": (0.0, duration * 0.1),
                        "clip-end": (duration * 0.9, duration),
                        "interior": (duration * 0.4, duration * 0.45),
                        "whole-clip": (0.0, duration),
                    }
                    for name, (start, end) in ranges.items():
                        with self.subTest(
                            rate=rate, channels=channels, width=width, edge=name
                        ), tempfile.TemporaryDirectory() as temp:
                            destination = Path(temp) / "cut.wav"
                            listen_cuts._write_cut(
                                raw, channels, rate, width, frames, destination,
                                start, end, 80, 80, renderer=PRODUCTION,
                            )
                            with wave.open(str(destination), "rb") as stream:
                                self.assertEqual(
                                    (
                                        stream.getnchannels(),
                                        stream.getsampwidth(),
                                        stream.getframerate(),
                                        stream.getnframes(),
                                    ),
                                    (channels, width, rate, frames),
                                )
                                rendered = stream.readframes(frames)
                            self.assertEqual(
                                rendered,
                                _direct(raw, channels, rate, width, frames, start, end),
                            )
                            self.assertNotEqual(rendered, raw)

    def test_padding_is_eighty_ms_with_eight_ms_fades_inside_it(self) -> None:
        # 1 kHz mono s16, word [1.0, 1.2): silence core [0.928, 1.272), fades in the padding.
        rate, frames, channels, width = 1000, 2000, 1, 2
        raw = (10000).to_bytes(width, "little", signed=True) * frames
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "cut.wav"
            cut_start, cut_end, duration = listen_cuts._write_cut(
                raw, channels, rate, width, frames, destination, 1.0, 1.2, 80, 80,
                renderer=PRODUCTION,
            )
            with wave.open(str(destination), "rb") as stream:
                rendered = stream.readframes(frames)
        values = [
            listen_cuts._decode(rendered[i * width : (i + 1) * width], width)
            for i in range(frames)
        ]
        self.assertAlmostEqual(cut_start, 0.92)
        self.assertAlmostEqual(cut_end, 1.28)
        self.assertEqual(duration, 2.0)
        self.assertEqual(values[:920], [10000] * 920)
        self.assertEqual(values[928:1272], [0] * (1272 - 928))
        self.assertEqual(values[1280:], [10000] * (frames - 1280))
        self.assertTrue(all(a > b > 0 for a, b in zip(values[920:928], values[921:928])))
        self.assertTrue(all(a < b for a, b in zip(values[1272:1280], values[1273:1280])))

    def test_fade_known_answers_at_one_khz_for_short_and_zero_margins(self) -> None:
        # Synthetic 1 kHz mono s16 at constant level 10000. Each expected list is written out
        # from the declared contract, not from pcm.py: 80 ms padding rounded outward to whole
        # frames, 8 ms cosine fades clipped to the available margin, and a silent muted core
        # between the fades. A side with zero margin has no fade and its core reaches the
        # clip edge. Outer fade frames are full level and the first fade frame is nonzero.
        level, width, rate, channels = 10000, 2, 1000, 1
        cases = {
            # Two-frame word at 2 ms: the leading margin is clipped to 2 frames, so the fade is 2 frames.
            "two-frame word with clipped leading fade": (
                200, 0.002, 0.004,
                [10000, 5000] + [0] * 74
                + [381, 1464, 3087, 5000, 6913, 8536, 9619, 10000] + [10000] * 116,
            ),
            # Word starts at clip frame 0: no leading fade, the muted core starts at frame 0.
            "zero leading margin at clip start": (
                200, 0.0, 0.002,
                [0] * 74 + [381, 1464, 3087, 5000, 6913, 8536, 9619, 10000] + [10000] * 118,
            ),
            # Word ends at clip end: no trailing fade, the muted core runs to the final frame.
            "zero trailing margin at clip end": (
                200, 0.19, 0.2,
                [10000] * 110 + [10000, 9619, 8536, 6913, 5000, 3087, 1464, 381] + [0] * 82,
            ),
            # Trailing margin clipped to 5 frames (under 8 ms) at clip end: 5-frame trailing fade.
            "short trailing margin at clip end": (
                200, 0.19, 0.195,
                [10000] * 110 + [10000, 9619, 8536, 6913, 5000, 3087, 1464, 381] + [0] * 77
                + [955, 3455, 6545, 9045, 10000],
            ),
        }
        for name, (frames, start, end, expected) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(len(expected), frames)
                raw = level.to_bytes(width, "little", signed=True) * frames
                values = _cut_values(raw, channels, width, rate, frames, start, end)
                self.assertEqual([frame[0] for frame in values], expected)

    def test_three_channel_fades_are_applied_per_channel(self) -> None:
        # Channels at levels (10000, -6000, 3000) with the 2-frame leading fade of the word
        # [0.002, 0.004). Gain is shared; every channel is rounded to whole samples.
        frames, rate, width, channels = 200, 1000, 2, 3
        levels = (10000, -6000, 3000)
        raw = b"".join(level.to_bytes(width, "little", signed=True) for level in levels) * frames
        values = _cut_values(raw, channels, width, rate, frames, 0.002, 0.004)
        self.assertEqual(values[0], [10000, -6000, 3000])
        self.assertEqual(values[1], [5000, -3000, 1500])
        self.assertEqual(values[2:76], [[0, 0, 0]] * 74)
        self.assertEqual(
            [frame[1] for frame in values[76:84]],
            [-228, -879, -1852, -3000, -4148, -5121, -5772, -6000],
        )
        self.assertEqual(
            [frame[2] for frame in values[76:84]],
            [114, 439, 926, 1500, 2074, 2561, 2886, 3000],
        )
        self.assertEqual(values[84:], [[10000, -6000, 3000]] * 116)

    def test_default_stays_legacy_and_production_keeps_original_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            source = (clips / "c0001.wav").read_bytes()
            default = _prepare(manifest, clips, hyp, annotations, root / "default")
            legacy = _prepare(manifest, clips, hyp, annotations, root / "legacy",
                              cut_renderer=LEGACY)
            production = _prepare(manifest, clips, hyp, annotations, root / "production",
                                  cut_renderer=PRODUCTION, head_ms=80, tail_ms=80)

            self.assertNotIn("cut_renderer", default)
            self.assertNotIn("cut_renderer", legacy)
            self.assertEqual(
                [item["cut_sha256"] for item in default["items"]],
                [item["cut_sha256"] for item in legacy["items"]],
            )
            self.assertEqual(
                [(i["clip_id"], i["word_index"]) for i in production["items"]],
                [(i["clip_id"], i["word_index"]) for i in legacy["items"]],
            )
            self.assertEqual(production["cut_renderer"]["name"], PRODUCTION)
            self.assertEqual(production["head_ms"], 80)
            self.assertEqual(production["tail_ms"], 80)
            self.assertNotEqual(
                [item["cut_sha256"] for item in production["items"]],
                [item["cut_sha256"] for item in legacy["items"]],
            )
            for item in production["items"]:
                original = root / "production" / "audio" / f"{item['item_id']}_orig.wav"
                self.assertEqual(original.read_bytes(), source)
            self.assertEqual((clips / "c0001.wav").read_bytes(), source)

            on_disk = json.loads((root / "production" / "items.json").read_text())
            self.assertEqual(on_disk["cut_renderer"]["pcm_module_sha256"],
                             production["cut_renderer"]["pcm_module_sha256"])
            self.assertNotIn("cut_renderer", json.loads((root / "legacy" / "items.json").read_text()))

    def test_invalid_inputs_are_refused_before_output(self) -> None:
        raw = b"\0\0" * 10
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            with self.assertRaisesRegex(ValueError, "unknown cut renderer"):
                _prepare(manifest, clips, hyp, annotations, root / "bogus",
                         cut_renderer="bogus")
            with self.assertRaisesRegex(ValueError, "fixed 80 ms margins"):
                _prepare(manifest, clips, hyp, annotations, root / "margin",
                         cut_renderer=PRODUCTION, head_ms=0, tail_ms=80)
            self.assertFalse((root / "bogus").exists())
            self.assertFalse((root / "margin").exists())
            destination = root / "cut.wav"
            with self.assertRaisesRegex(ValueError, "unknown cut renderer"):
                listen_cuts._write_cut(raw, 1, 1000, 2, 10, destination, 0.0, 0.1, 0, 0,
                                       renderer="bogus")
            with self.assertRaisesRegex(ValueError, "fixed 80 ms margins"):
                listen_cuts._write_cut(raw, 1, 1000, 2, 10, destination, 0.0, 0.1, 0, 80,
                                       renderer=PRODUCTION)
            with self.assertRaisesRegex(ValueError, "unsupported WAV format"):
                listen_cuts._write_cut(raw, 1, 1000, 5, 2, destination, 0.0, 0.1, 80, 80,
                                       renderer=PRODUCTION)
            with self.assertRaisesRegex(ValueError, "invalid segment-relative"):
                listen_cuts._write_cut(raw, 1, 1000, 2, 10, destination, 0.5, 0.4, 80, 80,
                                       renderer=PRODUCTION)
            self.assertFalse(destination.exists())

    def test_tampered_renderer_metadata_is_refused_on_load(self) -> None:
        cases = {
            "before": lambda d: d["cut_renderer"].update(before_ms=79),
            "curve": lambda d: d["cut_renderer"].update(curve="linear"),
            "extra-key": lambda d: d["cut_renderer"].update(extra=1),
            "digest": lambda d: d["cut_renderer"].update(pcm_module_sha256="ABC"),
            "margins": lambda d: d.update(head_ms=0),
            "schema-1": lambda d: d.update(schema=1),
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            out = root / "production"
            _prepare(manifest, clips, hyp, annotations, out,
                     cut_renderer=PRODUCTION, head_ms=80, tail_ms=80)
            original = (out / "items.json").read_text()
            for name, mutate in cases.items():
                with self.subTest(case=name):
                    data = json.loads(original)
                    mutate(data)
                    (out / "items.json").write_text(json.dumps(data))
                    with self.assertRaisesRegex(ValueError, "invalid cut renderer"):
                        listen_cuts.load_items(out)
            (out / "items.json").write_text(original)
            self.assertEqual(listen_cuts.load_items(out)["cut_renderer"]["name"], PRODUCTION)

    def test_verify_renders_reproduces_cuts_and_detects_drift(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            legacy = _prepare(manifest, clips, hyp, annotations, root / "legacy")
            production = _prepare(manifest, clips, hyp, annotations, root / "production",
                                  cut_renderer=PRODUCTION, head_ms=80, tail_ms=80)
            self.assertEqual(listen_cuts.verify_cut_renders(root / "legacy"),
                             len(legacy["items"]))
            self.assertEqual(listen_cuts.verify_cut_renders(root / "production"),
                             len(production["items"]))

            out = root / "production"
            items_path = out / "items.json"
            pristine = items_path.read_text()
            data = json.loads(pristine)
            data["items"][0]["cut_sha256"] = "0" * 64
            items_path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "prepared cut identity mismatch"):
                listen_cuts.verify_cut_renders(out)

            items_path.write_text(pristine)
            original = out / "audio" / f"{data['items'][0]['item_id']}_orig.wav"
            audio = original.read_bytes()
            original.write_bytes(audio + b"\0")
            with self.assertRaisesRegex(ValueError, "original audio identity"):
                listen_cuts.verify_cut_renders(out)
            original.write_bytes(audio)

    def test_verify_detects_a_modified_prepared_cut_alone(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            out = root / "production"
            _prepare(manifest, clips, hyp, annotations, out,
                     cut_renderer=PRODUCTION, head_ms=80, tail_ms=80)
            items_path = out / "items.json"
            pristine = items_path.read_text()
            data = json.loads(pristine)
            cut = out / "audio" / f"{data['items'][0]['item_id']}_cut.wav"
            stored = cut.read_bytes()
            # Only the prepared cut changes; the original and items.json stay as recorded.
            cut.write_bytes(stored[:-1] + bytes([stored[-1] ^ 0xFF]))
            with self.assertRaisesRegex(ValueError, "prepared cut identity mismatch"):
                listen_cuts.verify_cut_renders(out)

            # Identity re-recorded to the altered file: the render no longer reproduces it.
            data["items"][0]["cut_sha256"] = _sha(cut.read_bytes())
            items_path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "re-rendered cut does not match prepared cut"):
                listen_cuts.verify_cut_renders(out)

            items_path.write_text(pristine)
            cut.write_bytes(stored)
            self.assertEqual(listen_cuts.verify_cut_renders(out), len(data["items"]))

    def test_verify_writes_nothing_and_uses_no_temporary_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            for name, options in (
                ("legacy", {}),
                ("production", {"cut_renderer": PRODUCTION, "head_ms": 80, "tail_ms": 80}),
            ):
                with self.subTest(renderer=name):
                    out = root / name
                    _prepare(manifest, clips, hyp, annotations, out, **options)
                    before = sorted(p.relative_to(out) for p in out.rglob("*"))
                    with patch.object(listen_cuts.tempfile, "TemporaryDirectory",
                                      side_effect=AssertionError("temporary directory used")), \
                         patch.object(listen_cuts.tempfile, "NamedTemporaryFile",
                                      side_effect=AssertionError("temporary file used")):
                        self.assertGreater(listen_cuts.verify_cut_renders(out), 0)
                    self.assertEqual(sorted(p.relative_to(out) for p in out.rglob("*")), before)

    def test_file_cut_equals_in_memory_render(self) -> None:
        raw = random.Random(5).randbytes(1000 * 2 * 2)
        for renderer, head, tail in ((LEGACY, 20, 20), (PRODUCTION, 80, 80)):
            with self.subTest(renderer=renderer), tempfile.TemporaryDirectory() as temp:
                destination = Path(temp) / "cut.wav"
                rendered, cut_start, cut_end, duration = listen_cuts._render_cut(
                    raw, 2, 1000, 2, 1000, 0.3, 0.6, head, tail, renderer=renderer)
                written = listen_cuts._write_cut(
                    raw, 2, 1000, 2, 1000, destination, 0.3, 0.6, head, tail,
                    renderer=renderer)
                self.assertEqual(destination.read_bytes(), rendered)
                self.assertEqual(written, (cut_start, cut_end, duration))

    def test_research_constants_track_production_defaults_as_drift_alert(self) -> None:
        # Drift alert only. If the production AudioSettings defaults change, review the
        # research renderer deliberately. Do not retarget these fixed parameters silently:
        # they are part of recorded cut identity. The literal known-answer tests above
        # pin the research values independently of production configuration.
        defaults = AudioSettings()
        self.assertEqual(
            (listen_cuts._PRODUCTION_MARGIN_MS, listen_cuts._PRODUCTION_MARGIN_MS,
             listen_cuts._PRODUCTION_FADE_MS, listen_cuts._PRODUCTION_CURVE),
            (defaults.before_ms, defaults.after_ms, defaults.fade_ms, defaults.curve),
        )

    def test_cli_prepares_and_verifies_production_items(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            base = [
                "prepare", "--manifest", str(manifest), "--clips-dir", str(clips),
                "--hypotheses", str(hyp), "--annotations", str(annotations),
                "--mode", "asr", "--seed", "3", "--targets-per-clip", "1",
                "--head-ms", "80", "--tail-ms", "80",
            ]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    listen_cuts.main(base + ["--out", str(root / "cli"),
                                             "--cut-renderer", PRODUCTION]),
                    0,
                )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(
                    listen_cuts.main(["verify-renders", "--items-dir", str(root / "cli")]),
                    0,
                )
            self.assertEqual(json.loads(output.getvalue()), {"items_verified": 1})
            with self.assertRaises(SystemExit):
                with contextlib.redirect_stderr(io.StringIO()):
                    listen_cuts.main(base + ["--out", str(root / "bad"),
                                             "--cut-renderer", "bogus"])

    def test_replay_and_heldout_summary_bind_the_renderer(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = _bound(root)
            production = dict(cut_renderer=PRODUCTION, head_ms=80, tail_ms=80)
            _prepare(manifest, clips, hyp, annotations, root / "A", **production)
            replay = _prepare(manifest, clips, hyp, annotations, root / "B",
                              paired_with=root / "A", **production)
            self.assertEqual(replay["paired_with_run_id"],
                             json.loads((root / "A" / "items.json").read_text())["run_id"])

            with self.assertRaisesRegex(ValueError, "paired cut renderer differs"):
                _prepare(manifest, clips, hyp, annotations, root / "C",
                         paired_with=root / "A")
            self.assertFalse((root / "C").exists())

            judgments = root / "judgments"
            judgments.mkdir()
            item_id = replay["items"][0]["item_id"]
            (judgments / f"{item_id}.json").write_text(json.dumps({
                "schema": 2, "item_id": item_id, "run_id": replay["run_id"],
                "status": "complete", "residue": "none", "neighbor_damage": "no",
                "note": "", "judged_at": "now",
            }))
            summary = _summarize(Namespace(
                items_dir=root / "B", judgments_dir=judgments, out=root / "held.json",
                markdown=None, label="held-out", protocol_revision="synthetic",
                manifest=manifest, hypotheses=hyp, annotations=annotations,
                paired_hypotheses=None,
            ))
            self.assertEqual(summary["n_judged"], 1)
            self.assertEqual(summary["markers"]["cut_renderer"], PRODUCTION)
            self.assertEqual(summary["head_ms"], 80)

            empty = root / "no-judgments"
            original = _summarize(Namespace(
                items_dir=root / "A", judgments_dir=empty, out=root / "pilot.json",
                markdown=None, label="pilot", protocol_revision="synthetic",
                manifest=None, hypotheses=None, annotations=None, paired_hypotheses=None,
            ))
            self.assertEqual(original["markers"]["cut_renderer"], PRODUCTION)

            # A replay whose recorded renderer was stripped no longer matches its predecessor.
            stripped = json.loads((root / "B" / "items.json").read_text())
            del stripped["cut_renderer"]
            (root / "B" / "items.json").write_text(json.dumps(stripped))
            with self.assertRaisesRegex(ValueError, "cut renderer differs"):
                _summarize(Namespace(
                    items_dir=root / "B", judgments_dir=judgments, out=root / "held2.json",
                    markdown=None, label="held-out", protocol_revision="synthetic",
                    manifest=manifest, hypotheses=hyp, annotations=annotations,
                    paired_hypotheses=None,
                ))


if __name__ == "__main__":
    unittest.main()
