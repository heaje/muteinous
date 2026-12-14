"""Conservative paired target selection across separate listening runs."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import multiprocessing
import shutil
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

import listen_cuts
from listen_cuts import prepare
from schema import fingerprint
from test_listen_cuts import fixture
from test_listen_cuts import _lock_holder, _managed_root


class PairedCutsTests(unittest.TestCase):
    def test_recursive_replay_observes_managed_ancestor_annotation_lock(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            managed_annotations = _managed_root(root / "managed-state", annotations)
            shutil.rmtree(annotations)
            data = json.loads(manifest.read_text())
            binding = {
                "dataset_fingerprint": fingerprint(data),
                "source_sha256": data["clips"][0]["source_sha256"],
            }
            annotation = json.loads((managed_annotations / "c0001.json").read_text())
            annotation.update(binding)
            (managed_annotations / "c0001.json").write_text(json.dumps(annotation))
            record = json.loads(hypotheses.read_text())
            record.update(binding)
            hypotheses.write_text(json.dumps(record) + "\n")
            (root / "run.json").write_text(json.dumps({
                **binding,
                "hypotheses_id": hashlib.sha256(hypotheses.read_bytes()).hexdigest(),
            }))

            def prep(name, predecessor=None):
                args = Namespace(
                    manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                    annotations=managed_annotations, mode="asr", out=root / name,
                    seed=3, targets_per_clip=2, min_letters=3, head_ms=0,
                    tail_ms=0, limit_clips=None, paired_with=predecessor,
                    paired_hypotheses=None,
                )
                with contextlib.redirect_stdout(io.StringIO()):
                    return prepare(args)

            prep("A")
            prep("B", root / "A")
            prep("C", root / "B")
            ctx = multiprocessing.get_context("spawn")
            ready, release = ctx.Event(), ctx.Event()
            holder = ctx.Process(
                target=_lock_holder,
                args=(str(managed_annotations), ready, release),
            )
            holder.start()
            try:
                self.assertTrue(ready.wait(10))
                replay_output = root / "D"
                with self.assertRaises(OSError):
                    prep("D", root / "C")
                self.assertFalse(replay_output.exists())
            finally:
                release.set()
                holder.join(10)
                if holder.is_alive():
                    holder.terminate()
                    holder.join()
            self.assertEqual(holder.exitcode, 0)
            replay = prep("D", root / "C")
            self.assertTrue(replay["items"])

    def _bound_replay_fixture(self, root: Path):
        manifest, clips, hypotheses, annotations = fixture(root)
        data = json.loads(manifest.read_text())
        dataset = fingerprint(data)
        clip = data["clips"][0]
        binding = {"dataset_fingerprint": dataset, "source_sha256": clip["source_sha256"]}
        annotation_path = annotations / "c0001.json"
        annotation = json.loads(annotation_path.read_text())
        annotation.update(binding)
        annotation_path.write_text(json.dumps(annotation))
        record = json.loads(hypotheses.read_text())
        record.update(binding)
        hypotheses.write_text(json.dumps(record) + "\n")
        (root / "run.json").write_text(json.dumps({
            "dataset_fingerprint": dataset,
            "hypotheses_id": hashlib.sha256(hypotheses.read_bytes()).hexdigest(),
        }))

        def prepare_to(name, predecessor=None):
            args = Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                annotations=annotations, mode="asr", out=root / name, seed=3,
                targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                limit_clips=None, paired_with=predecessor, paired_hypotheses=None,
            )
            with contextlib.redirect_stdout(io.StringIO()):
                return prepare(args)

        return manifest, clips, hypotheses, annotations, prepare_to

    def test_replay_chain_revalidates_each_ancestor_for_heldout_summary(self) -> None:
        for tamper in ("items", "hypothesis", "run", "audio", "cut-audio", "annotation"):
            with self.subTest(tamper=tamper), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                manifest, clips, hypotheses, annotations, prep = self._bound_replay_fixture(root)
                a = prep("A")
                b = prep("B", root / "A")
                c = prep("C", root / "B")
                item = c["items"][0]
                judgments = root / "judgments"
                judgments.mkdir()
                (judgments / f"{item['item_id']}.json").write_text(json.dumps({
                    "schema": 2, "item_id": item["item_id"], "run_id": c["run_id"],
                    "status": "complete", "residue": "none", "neighbor_damage": "no",
                    "note": "", "judged_at": "now",
                }))
                target = root / "aggregate.json"
                args = Namespace(
                    items_dir=root / "C", judgments_dir=judgments, out=target,
                    markdown=None, label="held-out", protocol_revision="synthetic",
                    manifest=manifest, hypotheses=hypotheses, annotations=annotations,
                    paired_hypotheses=None,
                )
                if tamper == "items":
                    path = root / "A" / "items.json"
                    path.write_text(path.read_text() + " ")
                elif tamper == "hypothesis":
                    hypotheses.write_text(hypotheses.read_text() + " ")
                elif tamper == "run":
                    path = root / "run.json"
                    path.write_text(path.read_text() + " ")
                elif tamper in ("audio", "cut-audio"):
                    suffix = "orig" if tamper == "audio" else "cut"
                    path = root / "A" / "audio" / f"{a['items'][0]['item_id']}_{suffix}.wav"
                    path.write_bytes(path.read_bytes() + b"x")
                else:
                    path = annotations / "c0001.json"
                    changed = json.loads(path.read_text())
                    changed["quality_note"] = "revised"
                    path.write_text(json.dumps(changed))
                with self.assertRaises(ValueError):
                    listen_cuts.summarize(args)
                self.assertFalse(target.exists())

    def test_replay_summary_requires_present_well_formed_lineage(self) -> None:
        for lineage in (None, {"items_dir": "relative"}):
            with self.subTest(lineage=lineage), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                manifest, _, hypotheses, annotations, prep = self._bound_replay_fixture(root)
                prep("A")
                prep("B", root / "A")
                c = prep("C", root / "B")
                path = root / "C" / "items.json"
                data = json.loads(path.read_text())
                data["replay_lineage"] = lineage
                path.write_text(json.dumps(data))
                args = Namespace(
                    items_dir=root / "C", out=root / "aggregate.json", markdown=None,
                    label="held-out", protocol_revision="synthetic", manifest=manifest,
                    hypotheses=hypotheses, annotations=annotations, paired_hypotheses=None,
                )
                with self.assertRaises(ValueError):
                    listen_cuts.summarize(args)
                self.assertFalse(args.out.exists())

    def test_missing_predecessor_counterpart_metadata_id_is_controlled_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, primary, annotations, prep = self._bound_replay_fixture(root)
            other_dir = root / "counterpart"
            other_dir.mkdir()
            counterpart = other_dir / "hypotheses.jsonl"
            counterpart.write_bytes(primary.read_bytes())
            (other_dir / "run.json").write_text(json.dumps({
                "dataset_fingerprint": fingerprint(json.loads(manifest.read_text())),
                "hypotheses_id": hashlib.sha256(counterpart.read_bytes()).hexdigest(),
            }))
            predecessor_args = Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=primary,
                annotations=annotations, mode="asr", out=root / "A", seed=3,
                targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                limit_clips=None, paired_with=None, paired_hypotheses=[counterpart],
            )
            with contextlib.redirect_stdout(io.StringIO()):
                predecessor = listen_cuts.prepare(predecessor_args)
                replay = prep("B", root / "A")
                final = prep("C", root / "B")
            predecessor_path = root / "A" / "items.json"
            predecessor_data = json.loads(predecessor_path.read_text())
            del predecessor_data["counterparts"][0]["run_metadata_id"]
            predecessor_path.write_text(json.dumps(predecessor_data))
            # Refresh only the enclosing lineage hashes so validation reaches the
            # malformed counterpart metadata itself.
            b_path = root / "B" / "items.json"
            b_data = json.loads(b_path.read_text())
            b_data["replay_lineage"]["items_sha256"] = hashlib.sha256(
                predecessor_path.read_bytes()
            ).hexdigest()
            b_path.write_text(json.dumps(b_data))
            c_path = root / "C" / "items.json"
            c_data = json.loads(c_path.read_text())
            c_data["replay_lineage"]["items_sha256"] = hashlib.sha256(
                b_path.read_bytes()
            ).hexdigest()
            c_path.write_text(json.dumps(c_data))
            item = final["items"][0]
            judgments = root / "judgments"
            judgments.mkdir()
            (judgments / f"{item['item_id']}.json").write_text(json.dumps({
                "schema": 2, "item_id": item["item_id"], "run_id": final["run_id"],
                "status": "complete", "residue": "none", "neighbor_damage": "no",
                "note": "", "judged_at": "now",
            }))
            output = root / "aggregate.json"
            args = Namespace(
                items_dir=root / "C", judgments_dir=judgments, out=output,
                markdown=None, label="held-out", protocol_revision="synthetic",
                manifest=manifest, hypotheses=primary, annotations=annotations,
                paired_hypotheses=None,
            )
            with self.assertRaises(ValueError):
                listen_cuts.summarize(args)
            self.assertFalse(output.exists())

    def test_valid_hashes_do_not_make_unbound_counterpart_heldout_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, primary, annotations = fixture(root)
            data = json.loads(manifest.read_text())
            dataset = fingerprint(data)
            binding = {
                "dataset_fingerprint": dataset,
                "source_sha256": data["clips"][0]["source_sha256"],
            }
            ann_path = annotations / "c0001.json"
            annotation = json.loads(ann_path.read_text())
            annotation.update(binding)
            ann_path.write_text(json.dumps(annotation))
            record = json.loads(primary.read_text())
            record.update(binding)
            primary.write_text(json.dumps(record) + "\n")
            (root / "run.json").write_text(json.dumps({
                "dataset_fingerprint": dataset,
                "hypotheses_id": hashlib.sha256(primary.read_bytes()).hexdigest(),
            }))
            counterpart_dir = root / "counterpart"
            counterpart_dir.mkdir()
            counterpart = counterpart_dir / "hypotheses.jsonl"
            unbound = dict(record)
            unbound.pop("dataset_fingerprint")
            unbound.pop("source_sha256")
            counterpart.write_text(json.dumps(unbound) + "\n")
            (counterpart_dir / "run.json").write_text(json.dumps({
                "dataset_fingerprint": dataset,
                "hypotheses_id": hashlib.sha256(counterpart.read_bytes()).hexdigest(),
            }))
            with contextlib.redirect_stdout(io.StringIO()):
                prepared = prepare(Namespace(
                    manifest=manifest, clips_dir=clips, hypotheses=primary,
                    annotations=annotations, mode="asr", out=root / "items", seed=3,
                    targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                    limit_clips=None, paired_with=None, paired_hypotheses=[counterpart],
                ))
            (root / "items" / "judgments").mkdir()
            self.assertFalse(prepared["source_identities_verified"])
            args = Namespace(
                items_dir=root / "items", out=root / "aggregate.json", markdown=None,
                label="held-out", protocol_revision="synthetic", manifest=manifest,
                hypotheses=primary, annotations=annotations,
                paired_hypotheses=[counterpart],
            )
            with self.assertRaisesRegex(ValueError, "verified dataset/audio"):
                listen_cuts.summarize(args)
            self.assertFalse(args.out.exists())

    def test_unbound_legacy_preparation_remains_pilot_usable_and_aggregate_is_private(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            prepared = prepare(Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                annotations=annotations, mode="asr", out=root / "legacy", seed=3,
                targets_per_clip=1, min_letters=3, head_ms=0, tail_ms=0,
                limit_clips=None, paired_with=None, paired_hypotheses=None,
            ))
            (root / "legacy" / "judgments").mkdir()
            self.assertFalse(prepared["source_identities_verified"])
            aggregate = listen_cuts.summarize(Namespace(
                items_dir=root / "legacy", out=root / "aggregate.json", markdown=None,
                label="pilot", protocol_revision="synthetic",
            ))
            self.assertEqual(aggregate["label"], "pilot")
            self.assertNotIn(str(root), json.dumps(aggregate))

    def test_annotation_revision_before_replay_is_an_explicit_correction(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations, prep = self._bound_replay_fixture(root)
            annotation_path = annotations / "c0001.json"
            annotation = json.loads(annotation_path.read_text())
            annotation["quality_note"] = "corrected before replay"
            annotation_path.write_text(json.dumps(annotation))
            # Rebind the reference-independent source run to revised annotation identity,
            # then create a fresh predecessor/replay pair under that revision.
            a = prep("A")
            b = prep("B", root / "A")
            self.assertEqual(b["replay_lineage"]["run_id"], a["run_id"])
            self.assertTrue(b["source_identities_verified"])

    def test_lineage_rejects_cycles_and_malformed_paths(self) -> None:
        import listen_cuts
        with self.assertRaisesRegex(ValueError, "invalid or excessive replay lineage"):
            listen_cuts._validate_lineage({}, {})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            loop = {
                "items_dir": str(root), "items_sha256": "0" * 64, "run_id": "r",
                "annotation_fingerprints": {},
            }
            with self.assertRaisesRegex(ValueError, "replay lineage cycle"):
                listen_cuts._validate_lineage(loop, {}, seen={root})
            loop["items_dir"] = 17
            with self.assertRaisesRegex(ValueError, "invalid or excessive replay lineage"):
                listen_cuts._validate_lineage(loop, {})

    def test_counterpart_bindings_and_predecessor_marker_control_verification(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, primary, annotations = fixture(root)
            data = json.loads(manifest.read_text(encoding="utf-8"))
            binding = {
                "dataset_fingerprint": fingerprint(data),
                "source_sha256": data["clips"][0]["source_sha256"],
            }
            ann_path = annotations / "c0001.json"
            annotation = json.loads(ann_path.read_text())
            annotation.update(binding)
            ann_path.write_text(json.dumps(annotation))
            record = json.loads(primary.read_text())
            record.update(binding)
            primary.write_text(json.dumps(record) + "\n")
            (root / "run.json").write_text(json.dumps({
                **binding,
                "hypotheses_id": hashlib.sha256(primary.read_bytes()).hexdigest(),
            }))

            def args(out, other=None, predecessor=None):
                return Namespace(
                    manifest=manifest, clips_dir=clips, hypotheses=primary,
                    annotations=annotations, mode="asr", out=out, seed=3,
                    targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                    limit_clips=None, paired_with=predecessor,
                    paired_hypotheses=[other] if other else None,
                )

            unbound_dir = root / "unbound-source"
            unbound_dir.mkdir()
            unbound = unbound_dir / "hypotheses.jsonl"
            unbound.write_text(json.dumps(json.loads(primary.read_text())) + "\n")
            with contextlib.redirect_stdout(io.StringIO()):
                candidate = prepare(args(root / "unbound", unbound))
            (root / "unbound" / "judgments").mkdir()
            self.assertFalse(candidate["source_identities_verified"])
            with self.assertRaisesRegex(ValueError, "verified dataset/audio"):
                import listen_cuts
                listen_cuts.summarize(Namespace(
                    items_dir=root / "unbound", out=root / "heldout.json",
                    markdown=None, label="held-out", protocol_revision="test",
                ))
            with contextlib.redirect_stdout(io.StringIO()):
                replay = prepare(
                    args(root / "unverified-replay", predecessor=root / "unbound")
                )
            self.assertFalse(replay["source_identities_verified"])

            mismatch_dir = root / "mismatch-source"
            mismatch_dir.mkdir()
            mismatch = mismatch_dir / "hypotheses.jsonl"
            wrong = json.loads(primary.read_text())
            wrong["dataset_fingerprint"] = "1" * 64
            mismatch.write_text(json.dumps(wrong) + "\n")
            with self.assertRaisesRegex(ValueError, "dataset/audio identity mismatch"):
                prepare(args(root / "mismatch", mismatch))

            verified_dir = root / "verified-source"
            verified_dir.mkdir()
            verified = verified_dir / "hypotheses.jsonl"
            verified.write_text(json.dumps(record) + "\n")
            (verified_dir / "run.json").write_text(json.dumps({
                "dataset_fingerprint": binding["dataset_fingerprint"],
                "hypotheses_id": hashlib.sha256(verified.read_bytes()).hexdigest(),
            }))
            with contextlib.redirect_stdout(io.StringIO()):
                paired = prepare(args(root / "verified", verified))
            (root / "verified" / "judgments").mkdir()
            self.assertTrue(paired["source_identities_verified"])
            import listen_cuts
            summarize_args = Namespace(
                items_dir=root / "verified",
                out=root / "fresh-paired.json",
                markdown=None,
                label="held-out",
                protocol_revision="test",
                manifest=manifest,
                hypotheses=primary,
                annotations=annotations,
                paired_hypotheses=[verified],
            )
            with contextlib.redirect_stdout(io.StringIO()):
                listen_cuts.summarize(summarize_args)
            verified.write_text(verified.read_text() + " ")
            summarize_args.out = root / "stale-paired.json"
            with self.assertRaisesRegex(ValueError, "counterpart identity mismatch"):
                listen_cuts.summarize(summarize_args)
            self.assertFalse(summarize_args.out.exists())

            with contextlib.redirect_stdout(io.StringIO()):
                predecessor = prepare(args(root / "predecessor"))
                next_run = prepare(args(root / "next", predecessor=root / "predecessor"))
            (root / "next" / "judgments").mkdir()
            self.assertTrue(predecessor["source_identities_verified"])
            self.assertTrue(next_run["source_identities_verified"])
            self.assertEqual(
                next_run["replay_lineage"]["run_id"], predecessor["run_id"]
            )
            self.assertNotIn(str(root), json.dumps({
                key: value for key, value in next_run.items()
                if key not in ("provenance_sources", "replay_lineage")
            }))

    def test_intersection_excludes_unplaced_counterpart_before_sampling(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            other = root / "other.jsonl"
            record = json.loads(hypotheses.read_text(encoding="utf-8"))
            record["words"][0]["start"] = None
            record["words"][0]["end"] = None
            other.write_text(json.dumps(record) + "\n", encoding="utf-8")
            args = Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                annotations=annotations, mode="asr", out=root / "first",
                seed=3, targets_per_clip=10, min_letters=3,
                head_ms=0, tail_ms=0, limit_clips=None,
                paired_with=None, paired_hypotheses=[other],
            )
            with contextlib.redirect_stdout(io.StringIO()):
                first = prepare(args)
                self.assertTrue(first["items"])
                self.assertNotIn(0, {i["word_index"] for i in first["items"]})
                args.paired_hypotheses = None
                args.paired_with = args.out
                args.hypotheses = other
                args.out = root / "second"
                second = prepare(args)
            self.assertEqual(
                {i["word_index"] for i in first["items"]},
                {i["word_index"] for i in second["items"]},
            )

    def test_same_occurrences_or_explicit_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            args = Namespace(
                manifest=manifest,
                clips_dir=clips,
                hypotheses=hypotheses,
                annotations=annotations,
                mode="asr",
                out=root / "first",
                seed=3,
                targets_per_clip=2,
                min_letters=3,
                head_ms=0,
                tail_ms=0,
                limit_clips=None,
                paired_with=None,
            )
            with contextlib.redirect_stdout(io.StringIO()):
                first = prepare(args)
                args.paired_with = args.out
                args.out = root / "second"
                args.seed = 9
                second = prepare(args)
            self.assertEqual(
                {(i["clip_id"], i["word_index"]) for i in first["items"]},
                {(i["clip_id"], i["word_index"]) for i in second["items"]},
            )
            record = json.loads(hypotheses.read_text(encoding="utf-8"))
            record["words"][0]["word"] = "different"
            hypotheses.write_text(json.dumps(record) + "\n", encoding="utf-8")
            args.out = root / "third"
            with self.assertRaises(ValueError):
                prepare(args)
            args.paired_with = None
            args.min_letters = 2
            with self.assertRaises(ValueError):
                prepare(args)
            self.assertFalse(args.out.exists())

    def test_exclusions_are_aggregate_only_and_reported_in_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            other = root / "different.jsonl"
            record = json.loads(hypotheses.read_text())
            record["words"][0]["word"] = "unrelated"
            other.write_text(json.dumps(record) + "\n")
            args = Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                annotations=annotations, mode="asr", out=root / "items",
                seed=1, targets_per_clip=2, min_letters=3, head_ms=0,
                tail_ms=0, limit_clips=None, paired_with=None,
                paired_hypotheses=[other],
            )
            with contextlib.redirect_stdout(io.StringIO()):
                prepared = prepare(args)
            (root / "items" / "judgments").mkdir()
            self.assertGreater(
                prepared["exclusions"]["clips"]["differing normalized word sequence"], 0
            )
            import listen_cuts
            aggregate = listen_cuts.summarize(Namespace(
                items_dir=args.out, out=root / "aggregate.json", markdown=None,
                label="pilot", protocol_revision="test",
            ))
            self.assertEqual(aggregate["selection"], prepared["exclusions"])
            self.assertTrue(aggregate["markers"]["paired_selection_conditions_sample"])
            self.assertIn("conditions the sample", aggregate["markers"]["paired_selection_rule"])
            encoded = json.dumps(aggregate)
            self.assertNotIn("c0001", encoded)
            self.assertNotIn(str(root), encoded)

    def test_replay_marker_reports_counterpart_conditioning_through_lineage(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            data = json.loads(manifest.read_text(encoding="utf-8"))
            dataset = fingerprint(data)
            binding = {
                "dataset_fingerprint": dataset,
                "source_sha256": data["clips"][0]["source_sha256"],
            }
            annotation_path = annotations / "c0001.json"
            annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
            annotation.update(binding)
            annotation_path.write_text(json.dumps(annotation), encoding="utf-8")
            record = json.loads(hypotheses.read_text(encoding="utf-8"))
            record.update(binding)
            hypotheses.write_text(json.dumps(record) + "\n", encoding="utf-8")
            (root / "run.json").write_text(json.dumps({
                "dataset_fingerprint": dataset,
                "hypotheses_id": hashlib.sha256(hypotheses.read_bytes()).hexdigest(),
            }), encoding="utf-8")
            # A second run of the same clip: same normalized words, different timing.
            other_dir = root / "other-run"
            other_dir.mkdir()
            other = other_dir / "hypotheses.jsonl"
            shifted = dict(record)
            shifted["words"] = [
                {**word, "start": word["start"] + 0.01, "end": word["end"] + 0.01}
                for word in record["words"]
            ]
            other.write_text(json.dumps(shifted) + "\n", encoding="utf-8")
            (other_dir / "run.json").write_text(json.dumps({
                "dataset_fingerprint": dataset,
                "hypotheses_id": hashlib.sha256(other.read_bytes()).hexdigest(),
            }), encoding="utf-8")

            def prep(name, predecessor=None, paired=None):
                with contextlib.redirect_stdout(io.StringIO()):
                    return prepare(Namespace(
                        manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                        annotations=annotations, mode="asr", out=root / name, seed=3,
                        targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                        limit_clips=None, paired_with=predecessor,
                        paired_hypotheses=paired,
                    ))

            def heldout_marker(name, paired=None):
                (root / name / "judgments").mkdir(exist_ok=True)
                with contextlib.redirect_stdout(io.StringIO()):
                    aggregate = listen_cuts.summarize(Namespace(
                        items_dir=root / name, out=root / f"{name}-aggregate.json",
                        markdown=None, label="held-out", protocol_revision="test",
                        manifest=manifest, hypotheses=hypotheses,
                        annotations=annotations, paired_hypotheses=paired,
                    ))
                self.assertTrue(aggregate["source_identities_verified"])
                return aggregate["markers"]["paired_selection_conditions_sample"]

            conditioned = prep("A", paired=[other])
            replay = prep("B", predecessor=root / "A")
            second_replay = prep("C", predecessor=root / "B")
            unconditioned = prep("U")
            unconditioned_replay = prep("UR", predecessor=root / "U")

            self.assertTrue(conditioned["items"])
            self.assertEqual(replay["counterparts"], [])
            self.assertEqual(
                {(i["clip_id"], i["word_index"]) for i in replay["items"]},
                {(i["clip_id"], i["word_index"]) for i in conditioned["items"]},
            )
            self.assertTrue(heldout_marker("A", paired=[other]))
            self.assertTrue(heldout_marker("B"))
            self.assertTrue(heldout_marker("C"))
            self.assertFalse(unconditioned["counterparts"])
            self.assertFalse(heldout_marker("U"))
            self.assertFalse(heldout_marker("UR"))

    def _counterpart_world(self, root: Path):
        """Bound fixture with a same-sequence counterpart run for conditioned selections."""
        manifest, clips, hypotheses, annotations = fixture(root)
        data = json.loads(manifest.read_text(encoding="utf-8"))
        dataset = fingerprint(data)
        binding = {"dataset_fingerprint": dataset, "source_sha256": data["clips"][0]["source_sha256"]}
        annotation_path = annotations / "c0001.json"
        annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
        annotation.update(binding)
        annotation_path.write_text(json.dumps(annotation), encoding="utf-8")
        record = json.loads(hypotheses.read_text(encoding="utf-8"))
        record.update(binding)
        hypotheses.write_text(json.dumps(record) + "\n", encoding="utf-8")
        (root / "run.json").write_text(json.dumps({
            "dataset_fingerprint": dataset,
            "hypotheses_id": hashlib.sha256(hypotheses.read_bytes()).hexdigest(),
        }), encoding="utf-8")
        other_dir = root / "other-run"
        other_dir.mkdir()
        other = other_dir / "hypotheses.jsonl"
        shifted = dict(record)
        shifted["words"] = [
            {**word, "start": word["start"] + 0.01, "end": word["end"] + 0.01}
            for word in record["words"]
        ]
        other.write_text(json.dumps(shifted) + "\n", encoding="utf-8")
        (other_dir / "run.json").write_text(json.dumps({
            "dataset_fingerprint": dataset,
            "hypotheses_id": hashlib.sha256(other.read_bytes()).hexdigest(),
        }), encoding="utf-8")

        def prep(name, predecessor=None, paired=None):
            with contextlib.redirect_stdout(io.StringIO()):
                return prepare(Namespace(
                    manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                    annotations=annotations, mode="asr", out=root / name, seed=3,
                    targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                    limit_clips=None, paired_with=predecessor, paired_hypotheses=paired,
                ))

        def summarize(name, label="held-out", paired=None):
            (root / name / "judgments").mkdir(exist_ok=True)
            freshness = {}
            if label == "held-out":
                freshness = dict(manifest=manifest, hypotheses=hypotheses, annotations=annotations)
            with contextlib.redirect_stdout(io.StringIO()):
                return listen_cuts.summarize(Namespace(
                    items_dir=root / name, out=root / f"{name}-{label}.json", markdown=None,
                    label=label, protocol_revision="test", paired_hypotheses=paired,
                    **freshness,
                ))

        return other, prep, summarize

    def test_null_mismatched_stray_and_legacy_lineage_are_not_established(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            other, prep, summarize = self._counterpart_world(root)
            prep("A", paired=[other])
            prep("B", predecessor=root / "A")
            prep("U")
            prep("UR", predecessor=root / "U")
            self.assertIs(summarize("B")["markers"]["paired_selection_conditions_sample"], True)
            self.assertIs(summarize("UR")["markers"]["paired_selection_conditions_sample"], False)

            def variant(source, name, edit):
                shutil.copytree(root / source, root / name)
                path = root / name / "items.json"
                data = json.loads(path.read_text(encoding="utf-8"))
                edit(data)
                path.write_text(json.dumps(data), encoding="utf-8")

            def drop_provenance(data):
                for key in ("counterparts", "replay_lineage", "paired_with_run_id"):
                    del data[key]

            b_lineage = json.loads((root / "B" / "items.json").read_text(encoding="utf-8"))["replay_lineage"]
            variant("B", "B-null", lambda d: d.update(replay_lineage=None))
            variant("B", "B-mismatch", lambda d: d.update(paired_with_run_id="0" * 16))
            variant("U", "U-stray", lambda d: d.update(replay_lineage=b_lineage))
            variant("U", "U-legacy", drop_provenance)

            # Pilot summaries stay usable and report that conditioning is not established.
            for name in ("B-null", "B-mismatch", "U-stray", "U-legacy"):
                with self.subTest(pilot=name):
                    marker = summarize(name, label="pilot")["markers"]
                    self.assertIsNone(marker["paired_selection_conditions_sample"])
                    self.assertIn("not established", marker["paired_selection_rule"])
                    self.assertNotIn("conditions the sample", marker["paired_selection_rule"])

            # Held-out summaries refuse each unestablished lineage instead of trusting it.
            refusals = {
                "B-null": "invalid or excessive replay lineage",
                "B-mismatch": "run mismatch",
                "U-stray": "unexpected replay lineage",
                "U-legacy": "lack fresh identities",
            }
            for name, message in refusals.items():
                with self.subTest(heldout=name), self.assertRaisesRegex(ValueError, message):
                    summarize(name, paired=None)
                self.assertFalse((root / f"{name}-held-out.json").exists())

            # A replay cannot be prepared from a stray predecessor either.
            with self.assertRaisesRegex(ValueError, "stray"):
                prep("from-stray", predecessor=root / "U-stray")
            self.assertFalse((root / "from-stray").exists())

    def test_heldout_chain_refuses_stray_ancestor_even_with_rebound_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            other, prep, summarize = self._counterpart_world(root)
            prep("A", paired=[other])
            prep("B", predecessor=root / "A")
            prep("U")
            prep("UR", predecessor=root / "U")
            b_lineage = json.loads((root / "B" / "items.json").read_text(encoding="utf-8"))["replay_lineage"]
            u_path = root / "U" / "items.json"
            u = json.loads(u_path.read_text(encoding="utf-8"))
            u["replay_lineage"] = b_lineage
            u_path.write_text(json.dumps(u), encoding="utf-8")
            # The child's recorded identity is updated to the edited bytes, so only the
            # stray-lineage invariant on the ancestor can refuse this chain.
            ur_path = root / "UR" / "items.json"
            ur = json.loads(ur_path.read_text(encoding="utf-8"))
            ur["replay_lineage"]["items_sha256"] = hashlib.sha256(u_path.read_bytes()).hexdigest()
            ur["replay_lineage"]["ancestors"] = b_lineage
            ur_path.write_text(json.dumps(ur), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "stray"):
                summarize("UR")

    def test_heldout_refuses_lineage_without_ancestors_key_and_publishes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            other, prep, summarize = self._counterpart_world(root)
            prep("A", paired=[other])
            prep("B", predecessor=root / "A")
            prep("U")
            prep("UR", predecessor=root / "U")
            # The predecessor hash stays valid: only the recorded ancestor key is removed.
            for name in ("B", "UR"):
                with self.subTest(replay=name):
                    path = root / name / "items.json"
                    data = json.loads(path.read_text(encoding="utf-8"))
                    del data["replay_lineage"]["ancestors"]
                    path.write_text(json.dumps(data), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "predecessor lineage is incomplete"):
                        summarize(name)
                    self.assertFalse((root / f"{name}-held-out.json").exists())

    def test_unverified_pilot_replay_chain_stays_usable_at_depth_two(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)

            def prep(name, predecessor=None):
                with contextlib.redirect_stdout(io.StringIO()):
                    return prepare(Namespace(
                        manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                        annotations=annotations, mode="asr", out=root / name, seed=3,
                        targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                        limit_clips=None, paired_with=predecessor, paired_hypotheses=None,
                    ))

            prep("A")
            b = prep("B", root / "A")
            c = prep("C", root / "B")
            self.assertFalse(c["source_identities_verified"])
            (root / "C" / "judgments").mkdir()
            with contextlib.redirect_stdout(io.StringIO()):
                aggregate = listen_cuts.summarize(Namespace(
                    items_dir=root / "C", out=root / "pilot.json", markdown=None,
                    label="pilot", protocol_revision="test",
                ))
            # Recorded (unverified) provenance: no counterparts anywhere in the chain.
            self.assertIs(aggregate["markers"]["paired_selection_conditions_sample"], False)
            self.assertEqual(c["replay_lineage"]["run_id"], b["run_id"])
            # Unverified pilot provenance is never promoted to held-out evidence.
            with self.assertRaisesRegex(ValueError, "verified dataset/audio"):
                listen_cuts.summarize(Namespace(
                    items_dir=root / "C", out=root / "heldout.json", markdown=None,
                    label="held-out", protocol_revision="test",
                ))
            self.assertFalse((root / "heldout.json").exists())

    def test_distinct_managed_ancestor_roots_block_replay_and_heldout_until_release(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            data = json.loads(manifest.read_text(encoding="utf-8"))
            dataset = fingerprint(data)
            binding = {"dataset_fingerprint": dataset, "source_sha256": data["clips"][0]["source_sha256"]}
            annotation_path = annotations / "c0001.json"
            annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
            annotation.update(binding)
            annotation_path.write_text(json.dumps(annotation), encoding="utf-8")
            record = json.loads(hypotheses.read_text(encoding="utf-8"))
            record.update(binding)
            hypotheses.write_text(json.dumps(record) + "\n", encoding="utf-8")
            (root / "run.json").write_text(json.dumps({
                "dataset_fingerprint": dataset,
                "hypotheses_id": hashlib.sha256(hypotheses.read_bytes()).hexdigest(),
            }), encoding="utf-8")
            # Each lineage level uses its own managed state root with identical annotation
            # contents, so ancestor locks are distinct from the current root's lock.
            roots = {level: _managed_root(root / f"state-{level}", annotations) for level in "abcd"}

            def prep(name, level, predecessor=None):
                with contextlib.redirect_stdout(io.StringIO()):
                    return prepare(Namespace(
                        manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                        annotations=roots[level], mode="asr", out=root / name, seed=3,
                        targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                        limit_clips=None, paired_with=predecessor, paired_hypotheses=None,
                    ))

            def heldout(out_name, level):
                (root / "C" / "judgments").mkdir(exist_ok=True)
                with contextlib.redirect_stdout(io.StringIO()):
                    return listen_cuts.summarize(Namespace(
                        items_dir=root / "C", out=root / f"{out_name}.json", markdown=None,
                        label="held-out", protocol_revision="test", manifest=manifest,
                        hypotheses=hypotheses, annotations=roots[level], paired_hypotheses=None,
                    ))

            prep("A", "a")
            prep("B", "b", root / "A")
            prep("C", "c", root / "B")
            ctx = multiprocessing.get_context("spawn")
            for ancestor in ("a", "b"):
                with self.subTest(locked_ancestor=ancestor):
                    ready, release = ctx.Event(), ctx.Event()
                    holder = ctx.Process(
                        target=_lock_holder, args=(str(roots[ancestor]), ready, release),
                    )
                    holder.start()
                    try:
                        self.assertTrue(ready.wait(10))
                        with self.assertRaises(OSError):
                            prep(f"D-{ancestor}", "d", root / "C")
                        self.assertFalse((root / f"D-{ancestor}").exists())
                        with self.assertRaises(OSError):
                            heldout(f"held-{ancestor}", "c")
                        self.assertFalse((root / f"held-{ancestor}.json").exists())
                    finally:
                        release.set()
                        holder.join(10)
                        if holder.is_alive():
                            holder.terminate()
                            holder.join()
                    self.assertEqual(holder.exitcode, 0)
                    replay = prep(f"D-{ancestor}", "d", root / "C")
                    self.assertTrue(replay["items"])
                    aggregate = heldout(f"held-{ancestor}", "c")
                    self.assertTrue(aggregate["source_identities_verified"])
                    self.assertTrue((root / f"held-{ancestor}.json").is_file())

    def test_unverified_conditioned_depth_two_pilot_reports_recorded_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            record = json.loads(hypotheses.read_text(encoding="utf-8"))
            other_dir = root / "other-run"
            other_dir.mkdir()
            other = other_dir / "hypotheses.jsonl"
            shifted = dict(record)
            shifted["words"] = [
                {**word, "start": word["start"] + 0.01, "end": word["end"] + 0.01}
                for word in record["words"]
            ]
            other.write_text(json.dumps(shifted) + "\n", encoding="utf-8")

            def prep(name, predecessor=None, paired=None):
                with contextlib.redirect_stdout(io.StringIO()):
                    return prepare(Namespace(
                        manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                        annotations=annotations, mode="asr", out=root / name, seed=3,
                        targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                        limit_clips=None, paired_with=predecessor, paired_hypotheses=paired,
                    ))

            a = prep("A", paired=[other])
            b = prep("B", root / "A")
            c = prep("C", root / "B")
            for result in (a, b, c):
                self.assertFalse(result["source_identities_verified"])
            self.assertTrue(c["items"])
            (root / "C" / "judgments").mkdir()
            with contextlib.redirect_stdout(io.StringIO()):
                aggregate = listen_cuts.summarize(Namespace(
                    items_dir=root / "C", out=root / "pilot.json", markdown=None,
                    label="pilot", protocol_revision="test",
                ))
            self.assertFalse(aggregate["source_identities_verified"])
            markers = aggregate["markers"]
            # Conditioning is inherited from the recorded, unverified counterpart of A.
            self.assertIs(markers["paired_selection_conditions_sample"], True)
            self.assertIn("recorded, unverified provenance", markers["paired_selection_rule"])
            self.assertIn("conditions the sample", markers["paired_selection_rule"])
            with self.assertRaisesRegex(ValueError, "verified dataset/audio"):
                listen_cuts.summarize(Namespace(
                    items_dir=root / "C", out=root / "heldout.json", markdown=None,
                    label="held-out", protocol_revision="test",
                ))
            self.assertFalse((root / "heldout.json").exists())

    def test_pilot_conditioning_marker_is_unknown_without_recorded_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            other = root / "other.jsonl"
            record = json.loads(hypotheses.read_text(encoding="utf-8"))
            shifted = dict(record)
            shifted["words"] = [
                {**word, "start": word["start"] + 0.01, "end": word["end"] + 0.01}
                for word in record["words"]
            ]
            other.write_text(json.dumps(shifted) + "\n", encoding="utf-8")

            def prep(name, predecessor=None, paired=None):
                with contextlib.redirect_stdout(io.StringIO()):
                    return prepare(Namespace(
                        manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                        annotations=annotations, mode="asr", out=root / name, seed=3,
                        targets_per_clip=2, min_letters=3, head_ms=0, tail_ms=0,
                        limit_clips=None, paired_with=predecessor,
                        paired_hypotheses=paired,
                    ))

            def pilot(directory):
                (directory / "judgments").mkdir(exist_ok=True)
                with contextlib.redirect_stdout(io.StringIO()):
                    aggregate = listen_cuts.summarize(Namespace(
                        items_dir=directory, out=root / f"{directory.name}-aggregate.json",
                        markdown=None, label="pilot", protocol_revision="test",
                    ))
                self.assertNotIn(str(root), json.dumps(aggregate))
                return aggregate["markers"]

            # Shape written by the first committed prepare (schema 1): no dataset identity,
            # no counterparts, and no replay lineage, so conditioning is not recorded.
            historical = root / "historical"
            historical.mkdir()
            (historical / "items.json").write_text(json.dumps({
                "schema": 1, "mode": "asr", "head_ms": 0, "tail_ms": 0, "seed": 3,
                "min_letters": 3, "english_annotations": True,
                "run_id": "0123456789abcdef",
                "items": [{
                    "item_id": "i0001", "clip_id": "c0001", "word": "alpha",
                    "start": 0.1, "end": 0.2, "clip_duration": 1.0,
                }],
            }), encoding="utf-8")
            historical_markers = pilot(historical)
            self.assertIsNone(historical_markers["paired_selection_conditions_sample"])
            self.assertNotIn("conditions the sample", historical_markers["paired_selection_rule"])

            prep("unconditioned")
            self.assertIs(pilot(root / "unconditioned")["paired_selection_conditions_sample"], False)
            prep("unconditioned-replay", predecessor=root / "unconditioned")
            unconditioned_replay = pilot(root / "unconditioned-replay")
            self.assertIs(unconditioned_replay["paired_selection_conditions_sample"], False)
            self.assertNotIn("conditions the sample", unconditioned_replay["paired_selection_rule"])
            self.assertIn(
                "recorded, unverified provenance states no paired selection",
                unconditioned_replay["paired_selection_rule"],
            )

            conditioned = prep("conditioned", paired=[other])
            self.assertTrue(conditioned["items"])
            self.assertIs(pilot(root / "conditioned")["paired_selection_conditions_sample"], True)
            prep("conditioned-replay", predecessor=root / "conditioned")
            replay_markers = pilot(root / "conditioned-replay")
            self.assertIs(replay_markers["paired_selection_conditions_sample"], True)
            self.assertIn("conditions the sample", replay_markers["paired_selection_rule"])

            # Malformed recorded lineage is unreadable provenance: pilot summaries stay
            # usable and report unknown rather than asserting either conditioning value.
            shutil.copytree(root / "conditioned-replay", root / "malformed-lineage")
            path = root / "malformed-lineage" / "items.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["replay_lineage"] = {"items_dir": "relative"}
            path.write_text(json.dumps(data), encoding="utf-8")
            malformed = pilot(root / "malformed-lineage")
            self.assertIsNone(malformed["paired_selection_conditions_sample"])


if __name__ == "__main__":
    unittest.main()
