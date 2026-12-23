"""Local session routing, resume, and save-integrity contracts."""

from __future__ import annotations

import argparse
import contextlib
import errno
import http.client
import io
import json
import multiprocessing
import tempfile
import threading
import urllib.request
import urllib.error
from typing import Iterator
from unittest.mock import patch
import unittest
from argparse import Namespace
from pathlib import Path

from interface_state import Conflict, Sessions, preflight
from interface import Server, main as interface_main, preview_origin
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
            with Server(Sessions(config, state)) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    response = urllib.request.urlopen(
                        server.origin + "/api/state/" + server.sessions.state_id
                        + "/session/0/audio/0/censored"
                    )
                    try:
                        self.assertEqual(response.status, 200)
                        self.assertEqual(response.read(4), b"RIFF")
                    finally:
                        response.close()
                finally:
                    server.shutdown()
                    worker.join()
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


PREVIEW = "http://openchamber-preview.localhost:49790"


class PreviewOriginTests(unittest.TestCase):
    """Only exact loopback origins and approved top-level navigations are allowed."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        dataset = root / "dataset"
        dataset.mkdir()
        fixture(dataset)
        config = root / "config.json"
        config.write_text(json.dumps({"schema": 1, "sessions": [
            {"kind": "annotation", "dataset": str(dataset)}
        ]}), encoding="utf-8")
        self.sessions = Sessions(config, root / "state")
        self.session = self.sessions.get(0)

    @contextlib.contextmanager
    def serve(self, allow_origin: str | None = None) -> Iterator[Server]:
        with Server(self.sessions, allow_origin=allow_origin) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                yield server
            finally:
                server.shutdown()
                worker.join()

    def send(self, server: Server, method: str, path: str, host: str,
             origin: str | None = None, site: str | None = "same-origin",
             body: bytes | None = None, mode: str | None = None,
             dest: str | None = None) -> int:
        headers = {"Host": host}
        if origin is not None:
            headers["Origin"] = origin
        if site is not None:
            headers["Sec-Fetch-Site"] = site
        if mode is not None:
            headers["Sec-Fetch-Mode"] = mode
        if dest is not None:
            headers["Sec-Fetch-Dest"] = dest
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            response.read()
            return response.status
        finally:
            connection.close()

    def item_path(self) -> str:
        return f"/api/state/{self.sessions.state_id}/session/0/item/0"

    def cursor_path(self) -> str:
        return f"/api/state/{self.sessions.state_id}/session/0/cursor/0"

    def save_body(self) -> bytes:
        view = self.session.view(0)
        return json.dumps({
            "revision": view["revision"], "status": "draft", "values": view["values"],
        }).encode()

    def test_default_accepts_preview_and_local_origins(self) -> None:
        with self.serve() as server:
            local = f"127.0.0.1:{server.server_port}"
            self.assertEqual(self.send(server, "GET", "/", "openchamber-preview.localhost:49790", site="none"), 200)
            self.assertEqual(self.send(server, "POST", self.item_path(),
                                       "openchamber-preview.localhost:49790", origin=PREVIEW,
                                       body=self.save_body()), 200)
            self.assertEqual(self.send(server, "GET", "/", "localhost:49790", site="none"), 200)
            self.assertEqual(self.send(server, "GET", "/", local, site="none"), 200)
            self.assertEqual(self.send(server, "POST", self.cursor_path(), local,
                                       origin=server.origin, body=b"{}"), 200)

    def test_opted_in_preview_reads_and_saves_while_local_still_works(self) -> None:
        with self.serve(PREVIEW) as server:
            host = "openchamber-preview.localhost:49790"
            self.assertEqual(self.send(server, "GET", "/", host, site="none"), 200)
            self.assertEqual(self.send(server, "GET", self.item_path(), host), 200)
            self.assertEqual(self.send(server, "POST", self.item_path(), host,
                                       origin=PREVIEW, body=self.save_body()), 200)
            self.assertEqual(self.session.view(0)["status"], "draft")
            local = f"127.0.0.1:{server.server_port}"
            self.assertEqual(self.send(server, "GET", self.item_path(), local), 200)
            self.assertEqual(self.send(server, "POST", self.cursor_path(), local,
                                       origin=server.origin, body=b"{}"), 200)

    def test_preview_opt_in_accepts_exact_loopback_hosts_across_ports(self) -> None:
        with self.serve(PREVIEW) as server:
            for hostname in (
                "localhost",
                "127.0.0.1",
                "openchamber-preview.localhost",
            ):
                with self.subTest(hostname=hostname):
                    host = f"{hostname}:49791"
                    origin = f"http://{host}"
                    self.assertEqual(self.send(server, "GET", "/", host, site="none"), 200)
                    self.assertEqual(self.send(
                        server, "POST", self.cursor_path(), host, origin=origin,
                        body=b"{}",
                    ), 200)

            # HTTP authorities and Origins omit port 80 by default.
            self.assertEqual(self.send(server, "GET", "/", "localhost", site="none"), 200)
            self.assertEqual(self.send(
                server, "POST", self.cursor_path(), "localhost",
                origin="http://localhost", body=b"{}",
            ), 200)

    def test_loopback_hosts_are_accepted_without_opt_in(self) -> None:
        with self.serve() as server:
            self.assertEqual(self.send(
                server, "GET", "/", "localhost:49791", site="none",
            ), 200)
            self.assertEqual(self.send(
                server, "POST", self.cursor_path(), "127.0.0.1:49791",
                origin="http://127.0.0.1:49791", body=b"{}",
            ), 200)

    def test_cross_site_top_level_navigation_is_limited_to_page(self) -> None:
        with self.serve() as server:
            host = "localhost:49790"
            navigation = {"site": "cross-site", "mode": "navigate", "dest": "document"}
            self.assertEqual(self.send(server, "GET", "/", host, **navigation), 200)
            self.assertEqual(self.send(server, "HEAD", "/", host, **navigation), 200)
            self.assertEqual(self.send(
                server, "GET", "/api/sessions", host, **navigation,
            ), 403)
            self.assertEqual(self.send(
                server, "GET",
                f"/api/state/{self.sessions.state_id}/session/0/audio/0/original",
                host, **navigation,
            ), 403)
            self.assertEqual(self.send(
                server, "GET", "/", host, site="same-site", mode="navigate",
                dest="document",
            ), 200)

    def test_non_navigation_cross_site_requests_are_refused(self) -> None:
        with self.serve() as server:
            host = "localhost:49790"
            for mode in ("cors", "no-cors"):
                with self.subTest(mode=mode):
                    self.assertEqual(self.send(
                        server, "GET", "/api/sessions", host, site="cross-site",
                        mode=mode, dest="empty",
                    ), 403)
            self.assertEqual(self.send(
                server, "GET", "/", host, site="cross-site", mode="navigate",
                dest="iframe",
            ), 403)
            self.assertEqual(self.send(
                server, "POST", self.cursor_path(), host,
                origin="http://localhost:49790", site="cross-site",
                body=b"{}", mode="navigate", dest="document",
            ), 403)

    def test_same_site_cross_origin_api_and_post_are_refused(self) -> None:
        with self.serve() as server:
            host = f"localhost:{server.server_port}"
            headers = {
                "origin": "http://localhost:3000",
                "site": "same-site",
                "mode": "cors",
                "dest": "empty",
            }
            self.assertEqual(self.send(
                server, "GET", "/api/sessions", host, **headers,
            ), 403)
            self.assertEqual(self.send(
                server, "POST", self.cursor_path(), host, body=b"{}", **headers,
            ), 403)
            self.assertFalse(self.session.cursor_file.exists())
            self.assertEqual(self.session.view(0)["status"], "not-started")

    def test_relay_rewritten_host_or_origin_is_accepted_only_for_approved_pair(self) -> None:
        with self.serve(PREVIEW) as server:
            local = f"127.0.0.1:{server.server_port}"
            # Host rewritten to the local origin, Origin preserved as the preview.
            self.assertEqual(self.send(server, "POST", self.cursor_path(), local,
                                       origin=PREVIEW, body=b"{}"), 200)
            # Origin rewritten to the local origin, Host preserved as the preview.
            self.assertEqual(self.send(server, "POST", self.cursor_path(),
                                       "openchamber-preview.localhost:49790",
                                       origin=server.origin, body=b"{}"), 200)

    def test_refused_post_with_body_returns_403_without_mutation(self) -> None:
        with self.serve(PREVIEW) as server:
            host = "openchamber-preview.localhost:49790"
            self.assertEqual(self.send(
                server, "POST", self.item_path(), host,
                origin="http://evil.localhost:49790", body=self.save_body(),
            ), 403)
            self.assertEqual(self.session.view(0)["status"], "not-started")

    def test_unapproved_host_origin_and_fetch_site_are_refused(self) -> None:
        host = "openchamber-preview.localhost:49790"
        cases = [
            ("wrong host", "evil.localhost:49790", PREVIEW, "same-origin"),
            ("wrong origin host", host, "http://evil.localhost:49790", "same-origin"),
            ("external origin", host, "http://evil.example:49790", "same-origin"),
            ("deceptive host suffix", "openchamber-preview.localhost.evil:49790", PREVIEW, "same-origin"),
            ("deceptive origin suffix", host, "http://openchamber-preview.localhost.evil:49790", "same-origin"),
            ("invalid origin port", host, "http://openchamber-preview.localhost:65536", "same-origin"),
            ("https origin", host, "https://openchamber-preview.localhost:49790", "same-origin"),
            ("missing origin", host, None, "same-origin"),
            ("cross-site fetch", host, PREVIEW, "cross-site"),
        ]
        with self.serve(PREVIEW) as server:
            for name, request_host, origin, site in cases:
                with self.subTest(name):
                    self.assertEqual(self.send(server, "POST", self.item_path(), request_host,
                                               origin=origin, site=site,
                                               body=self.save_body()), 403)
            self.assertEqual(self.send(server, "GET", self.item_path(), "evil.localhost:49790"), 403)
            self.assertEqual(self.send(
                server, "GET", "/", host, site="cross-site", mode="navigate",
                dest="document",
            ), 200)
            self.assertEqual(self.send(server, "GET", "/", "evil.example:49790"), 403)
            self.assertEqual(self.session.view(0)["status"], "not-started")

    def test_preview_origin_option_is_exact_loopback_http_origin(self) -> None:
        for value in (PREVIEW, "http://localhost:3000", "http://127.0.0.1:8080"):
            with self.subTest(value):
                self.assertEqual(preview_origin(value), value)
        for value in (
            "https://localhost:3000", "http://example.com:3000", "http://localhost",
            "http://localhost:3000/", "http://localhost:3000/app", "http://localhost:3000?x=1",
            "http://localhost:3000#x", "http://user@localhost:3000", "http://LOCALHOST:3000",
            "http://*.localhost:3000", "http://localhost:0", "http://localhost:65536",
            "http://evil.localhost:3000",
            "http://[::1]:3000", "http://localhost:3000 ", "http://localhost:03000",
        ):
            with self.subTest(value), self.assertRaises(argparse.ArgumentTypeError):
                preview_origin(value)


class ServeCliTests(unittest.TestCase):
    """main() wires --allow-origin into Server; serving itself is mocked out."""

    def run_main(self, *extra: str):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dataset = root / "dataset"
            dataset.mkdir()
            fixture(dataset)
            config = root / "config.json"
            config.write_text(json.dumps({"schema": 1, "sessions": [
                {"kind": "annotation", "dataset": str(dataset)}
            ]}), encoding="utf-8")
            argv = ["interface.py", "--config", str(config),
                    "--state", str(root / "state"), *extra]
            with patch("sys.argv", argv), patch("interface.Server") as server_class, \
                    contextlib.redirect_stdout(io.StringIO()):
                status = interface_main()
            return status, server_class

    def test_default_serves_without_preview_origin(self) -> None:
        status, server_class = self.run_main()
        self.assertEqual(status, 0)
        self.assertEqual(server_class.call_args.args[1:], (8765, None))

    def test_allow_origin_flag_reaches_server(self) -> None:
        status, server_class = self.run_main("--allow-origin", PREVIEW)
        self.assertEqual(status, 0)
        self.assertEqual(server_class.call_args.args[1:], (8765, PREVIEW))

    def test_invalid_allow_origin_is_rejected_before_serving(self) -> None:
        argv = ["interface.py", "--config", "config.json", "--state", "state",
                "--allow-origin", "https://example.com"]
        with patch("sys.argv", argv), patch("interface.Server") as server_class, \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                interface_main()
        self.assertEqual(caught.exception.code, 2)
        server_class.assert_not_called()


if __name__ == "__main__":
    unittest.main()
