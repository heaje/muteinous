"""Local session routing, resume, and save-integrity contracts."""

from __future__ import annotations

import contextlib
import errno
import io
import json
import multiprocessing
import tempfile
import threading
import urllib.request
import urllib.error
from unittest.mock import patch
import unittest
from argparse import Namespace
from pathlib import Path

from interface_state import Conflict, Sessions, preflight
from interface import Server
from listen_cuts import prepare, summarize
from schema import load_manifest
from score import score
import score as score_cli
from test_listen_cuts import fixture, _managed_root, _stop
from record_lock import record_lock


def _hold_annotation_lock(directory: str, ready, release) -> None:
    with record_lock(Path(directory)):
        ready.set()
        if not release.wait(15):
            raise RuntimeError("lock test was not released")


class SessionTests(unittest.TestCase):
    def test_unrelated_annotation_output_symlink_does_not_block_startup(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture(root)
            dataset = root / "dataset"
            dataset.mkdir()
            (root / "manifest.json").replace(dataset / "manifest.json")
            (root / "clips").replace(dataset / "clips")
            outside = root / "unrelated"
            outside.mkdir()
            try:
                (dataset / "annotations").symlink_to(outside, target_is_directory=True)
            except NotImplementedError as error:
                self.skipTest(f"directory symlinks unsupported: {error}")
            except OSError as error:
                if error.errno in (errno.EPERM, errno.EACCES) or getattr(error, "winerror", None) == 1314:
                    self.skipTest(f"directory symlink creation denied: {error}")
                raise
            config = root / "config.json"
            config.write_text(json.dumps({"schema": 1, "sessions": [
                {"kind": "annotation", "dataset": str(dataset)}
            ]}), encoding="utf-8")

            sessions = Sessions(config, root / "state")

            self.assertEqual(sessions.get(0).kind, "annotation")

    def test_held_annotation_lock_prevents_score_cli_output_until_release(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, _, hypotheses, standalone = fixture(root)
            annotations = _managed_root(root / "managed-state", standalone)
            hypothesis = json.loads(hypotheses.read_text(encoding="utf-8"))
            hypothesis.update(
                assessment_kind="speech-recognized", transcript="alpha bravo",
                bounded_output=False, duration_seconds=1.0,
                recognition_seconds=0.1, alignment_seconds=0.1,
                elapsed_seconds=0.2,
            )
            hypotheses.write_text(json.dumps(hypothesis) + "\n", encoding="utf-8")
            output = root / "aggregate.json"
            argv = [
                "--manifest", str(manifest), "--annotations", str(annotations),
                "--hypotheses", str(hypotheses), "--label", "pilot",
                "--protocol-revision", "test", "--out", str(output),
            ]
            ready, release = ctx.Event(), ctx.Event()
            holder = ctx.Process(target=_hold_annotation_lock,
                                 args=(str(annotations), ready, release))
            holder.start()
            try:
                self.assertTrue(ready.wait(10))
                with self.assertRaises(OSError):
                    with contextlib.redirect_stdout(io.StringIO()):
                        score_cli.main(argv)
                self.assertFalse(output.exists())
            finally:
                _stop(holder, release)
            self.assertEqual(holder.exitcode, 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(score_cli.main(argv), 0)
            self.assertTrue(output.exists())

    def test_held_annotation_lock_prevents_prepare_output_until_release(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, standalone = fixture(root)
            annotations = _managed_root(root / "managed-state", standalone)
            ready, release = ctx.Event(), ctx.Event()
            holder = ctx.Process(target=_hold_annotation_lock,
                                 args=(str(annotations), ready, release))
            holder.start()
            output = root / "prepared"
            args = Namespace(manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                             annotations=annotations, mode="asr", out=output,
                             targets_per_clip=1, seed=3, head_ms=0, tail_ms=0,
                             min_letters=3, limit_clips=None, paired_with=None)
            try:
                self.assertTrue(ready.wait(10))
                with self.assertRaises(OSError):
                    with contextlib.redirect_stdout(io.StringIO()):
                        prepare(args)
                self.assertFalse(output.exists())
            finally:
                _stop(holder, release)
            self.assertEqual(holder.exitcode, 0)
            with contextlib.redirect_stdout(io.StringIO()):
                prepare(args)
            self.assertTrue((output / "items.json").exists())

    def test_server_address_is_exclusive_and_reusable_after_close(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dataset = root / "dataset"
            dataset.mkdir()
            fixture(dataset)
            config = root / "config.json"
            config.write_text(json.dumps({"schema": 1, "sessions": [
                {"kind": "annotation", "dataset": str(dataset)}
            ]}), encoding="utf-8")
            first_sessions = Sessions(config, root / "state-one")
            second_sessions = Sessions(config, root / "state-two")
            first = Server(first_sessions)
            port = first.server_port
            try:
                with self.assertRaises(OSError):
                    Server(second_sessions, port)
            finally:
                first.server_close()

            restarted = Server(second_sessions, port)
            try:
                self.assertEqual(restarted.server_port, port)
            finally:
                restarted.server_close()

    def test_annotation_drafts_and_correction(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture(root)
            config = root / "config.json"
            config.write_text(json.dumps({
                "schema": 1,
                "sessions": [{"kind": "annotation", "dataset": str(root / "dataset")}],
            }), encoding="utf-8")
            dataset = root / "dataset"
            dataset.mkdir()
            (root / "manifest.json").replace(dataset / "manifest.json")
            (root / "clips").replace(dataset / "clips")
            state = root / "state"
            state.mkdir()
            (state / ".writer.lock").write_bytes(b"\0")
            session = Sessions(config, state).get(0)
            view = session.view(0)
            values = view["values"]
            values.update(
                content="speech", language="english", speaker="unknown",
                overlap="unknown", transcript="Hello",
                words=[{
                    "text": "Hello", "start": None, "end": None,
                    "filler": False, "uncertain": True, "alternatives": [],
                }],
            )
            complete = session.save(0, {
                "revision": view["revision"], "status": "complete", "values": values,
            })
            self.assertEqual(session.status(0)["status"], "complete")
            hypothesis = {
                "schema": 1, "clip_id": "c0001", "mode": "asr",
                "assessment_kind": "speech-recognized", "transcript": "Hello",
                "words": [{"word": "Hello", "start": 0.1, "end": 0.2}],
                "bounded_output": False, "duration_seconds": 1.0,
                "recognition_seconds": 0.1, "alignment_seconds": 0.1,
                "elapsed_seconds": 0.2,
            }
            hypotheses = root / "hypotheses.jsonl"
            hypotheses.write_text(json.dumps(hypothesis) + "\n", encoding="utf-8")
            def aggregate():
                return score(
                    load_manifest(dataset / "manifest.json"),
                    state / "session-1" / "annotations",
                    hypotheses, "pilot", "synthetic",
                )
            result = aggregate()
            self.assertEqual(result["counts"]["complete_annotations"], 1)
            strata = result["metrics"]["strata"]
            self.assertEqual(strata["unknown-speaker"]["n_clips"], 1)
            self.assertEqual(strata["unknown-overlap"]["n_clips"], 1)
            self.assertNotIn("clean-single-speaker", strata)
            with self.assertRaises(Conflict):
                session.save(0, {
                    "revision": "", "status": "draft", "values": values,
                })
            session.save(0, {
                "revision": complete["revision"], "status": "skipped", "values": values,
            })
            session.set_cursor(0)
            reopened = Sessions(config, state).get(0)
            self.assertEqual(reopened.view(0)["status"], "skipped")
            record, _ = reopened.record(0)
            self.assertEqual(record["status"], "draft")
            self.assertEqual(reopened.cursor(), 0)
            result = aggregate()
            self.assertEqual(result["counts"]["complete_annotations"], 0)
            self.assertEqual(result["counts"]["draft_annotations"], 1)

    def test_completion_refuses_changed_audio_and_records_source_binding(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture(root)
            dataset = root / "dataset"
            dataset.mkdir()
            (root / "manifest.json").replace(dataset / "manifest.json")
            (root / "clips").replace(dataset / "clips")
            config = root / "config.json"
            config.write_text(json.dumps({
                "schema": 1, "sessions": [{"kind": "annotation", "dataset": str(dataset)}],
            }), encoding="utf-8")
            session = Sessions(config, root / "state").get(0)
            view = session.view(0)
            values = view["values"]
            values.update(content="non-speech", non_speech_kind="music")
            path = dataset / "clips" / "c0001.wav"
            original = path.read_bytes()
            path.write_bytes(original + b"changed")
            request = {"revision": view["revision"], "status": "complete", "values": values}
            with self.assertRaisesRegex(ValueError, "audio no longer matches"):
                session.save(0, request)
            self.assertEqual(session.view(0)["status"], "not-started")
            path.write_bytes(original)
            session.save(0, request)
            record, _ = session.record(0)
            self.assertEqual(record["dataset_fingerprint"], session.dataset_fingerprint)
            self.assertEqual(record["source_sha256"], load_manifest(dataset / "manifest.json")["clips"][0]["source_sha256"])

    def test_startup_boundaries_and_http(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dataset = root / "dataset"
            dataset.mkdir()
            fixture(dataset)
            config = root / "config.json"
            config.write_text(json.dumps({"schema": 1, "sessions": [
                {"kind": "annotation", "dataset": str(dataset)}
            ]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                preflight(config, dataset / "forbidden")
            self.assertFalse((dataset / "forbidden").exists())
            sessions = Sessions(config, root / "state")
            session = sessions.get(0)
            with Server(sessions) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    origin = server.origin
                    with urllib.request.urlopen(origin + "/api/sessions") as response:
                        self.assertEqual(json.load(response)["sessions"][0]["kind"], "annotation")
                    base = origin + "/api/state/" + sessions.state_id + "/session/0"
                    endpoint = base + "/item/0"
                    view = session.view(0)
                    payload = json.dumps({
                        "revision": view["revision"], "status": "draft",
                        "values": view["values"],
                    }).encode()
                    def post(request_origin, target=endpoint):
                        return urllib.request.urlopen(urllib.request.Request(
                            target, data=payload,
                            headers={"Content-Type": "application/json", "Origin": request_origin},
                        ))
                    # A different state root can have the same numeric session/item
                    # and blank revision. Its old tab must never be routed here.
                    other = Sessions(config, root / "other-state")
                    old_base = origin + "/api/state/" + other.state_id + "/session/0"
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        post(origin, old_base + "/item/0")
                    self.assertEqual(caught.exception.code, 409)
                    caught.exception.close()
                    for suffix in ("/item/0", "/audio/0/original", "/wave/0"):
                        with self.assertRaises(urllib.error.HTTPError) as caught:
                            urllib.request.urlopen(old_base + suffix)
                        self.assertEqual(caught.exception.code, 409)
                        caught.exception.close()
                    self.assertEqual(session.view(0)["status"], "not-started")
                    self.assertEqual(other.get(0).view(0)["status"], "not-started")
                    self.assertEqual(Sessions(config, root / "state").state_id, sessions.state_id)
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        post("https://invalid.example")
                    self.assertEqual(caught.exception.code, 403)
                    caught.exception.close()
                    with patch("interface_state.publish", side_effect=OSError):
                        with self.assertRaises(urllib.error.HTTPError) as caught:
                            post(origin)
                        self.assertEqual(caught.exception.code, 500)
                        caught.exception.close()
                    self.assertEqual(session.view(0)["status"], "not-started")
                    with post(origin) as response:
                        self.assertEqual(json.load(response)["status"], "draft")
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        post(origin)
                    self.assertEqual(caught.exception.code, 409)
                    caught.exception.close()
                    audio = base + "/audio/0/original"
                    with urllib.request.urlopen(urllib.request.Request(
                        audio, headers={"Range": "bytes=0-11"}
                    )) as response:
                        self.assertEqual(response.status, 206)
                        self.assertEqual(response.read()[:4], b"RIFF")
                    with self.assertRaises(urllib.error.HTTPError):
                        urllib.request.urlopen(base + "/audio/0/censored")
                    with self.assertRaises(urllib.error.HTTPError):
                        urllib.request.urlopen(base + "/audio/999/original")
                    with urllib.request.urlopen(base + "/wave/0?bins=10") as response:
                        self.assertEqual(len(json.load(response)), 10)
                    source = dataset / "clips" / "c0001.wav"
                    source.write_bytes(source.read_bytes() + b"changed")
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        urllib.request.urlopen(audio)
                    self.assertEqual(caught.exception.code, 400)
                    caught.exception.close()
                finally:
                    server.shutdown()
                    worker.join()

    def test_mixed_queue_routes_colliding_ids_privately(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            args = Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=hyp,
                annotations=annotations, mode="asr", out=root / "run-a",
                targets_per_clip=1, seed=3, head_ms=0, tail_ms=0,
                min_letters=3, limit_clips=None, paired_with=None,
            )
            with contextlib.redirect_stdout(io.StringIO()):
                first = prepare(args)
                args.paired_with = args.out
                args.out = root / "run-b"
                second = prepare(args)
            config = root / "config.json"
            config.write_text(json.dumps({
                "schema": 1, "sessions": [{
                    "kind": "listening", "seed": 19,
                    "runs": [str(root / "run-a"), str(root / "run-b")],
                }],
            }), encoding="utf-8")
            state = root / "state"
            state.mkdir()
            (state / ".writer.lock").write_bytes(b"\0")
            session = Sessions(config, state).get(0)
            queue = session.queue.copy()
            for i in range(2):
                view = session.view(i)
                self.assertNotIn("run_id", json.dumps(view))
                self.assertNotIn("cut_start", json.dumps(view))
                self.assertNotIn("run-a", json.dumps(session.public()))
                values = view["values"]
                values.update(residue="none", neighbor_damage="unknown")
                session.save(i, {
                    "revision": view["revision"], "status": "complete",
                    "values": values,
                })
            actual = [
                json.loads((state / "session-1" / f"run-{run}" /
                            "judgments" / "i0001.json").read_text(encoding="utf-8"))
                for run in (1, 2)
            ]
            self.assertEqual(
                [record["run_id"] for record in actual],
                [first["run_id"], second["run_id"]],
            )
            self.assertEqual(Sessions(config, state).get(0).queue, queue)
            self.assertFalse((root / "run-a" / "judgments").exists())
            with contextlib.redirect_stdout(io.StringIO()):
                aggregate = summarize(Namespace(
                    items_dir=root / "run-a",
                    judgments_dir=state / "session-1" / "run-1" / "judgments",
                    out=root / "summary.json", markdown=None,
                    label="pilot", protocol_revision="synthetic",
                ))
            self.assertEqual(aggregate["n_judged"], 1)
            self.assertEqual(aggregate["overall"]["residual_denominator"], 1)
            self.assertIsNone(aggregate["overall"]["neighbor_damage_rate"])
            for i, (run, _) in enumerate(queue):
                if run == 0:
                    current = session.view(i)
                    session.save(i, {
                        "revision": current["revision"], "status": "draft",
                        "values": current["values"],
                    })
            with contextlib.redirect_stdout(io.StringIO()):
                aggregate = summarize(Namespace(
                    items_dir=root / "run-a",
                    judgments_dir=state / "session-1" / "run-1" / "judgments",
                    out=root / "summary-after-draft.json", markdown=None,
                    label="pilot", protocol_revision="synthetic",
                ))
            self.assertEqual(aggregate["n_judged"], 0)
            self.assertEqual(aggregate["n_drafts"], 1)


if __name__ == "__main__":
    unittest.main()
