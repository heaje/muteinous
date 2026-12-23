import unittest
import os
from unittest.mock import patch
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evalcore
import determinism
import gpu_memory
import perf

class PromptContractTests(unittest.TestCase):
    def test_phi4mini_ort_alias_uses_plain_ort_and_preserves_default(self):
        self.assertEqual(evalcore.DEFAULT_ROUTE["phi4mini"], "genai")
        self.assertEqual(evalcore.ARM_MODEL["phi4mini-ort"], "phi4mini")
        with patch.object(evalcore, "PlainTextAdapter") as adapter:
            result = evalcore.make_adapter("phi4mini-ort", "onnxruntime", "cpu")
        adapter.assert_called_once_with("phi4mini", True)
        self.assertIs(result, adapter.return_value)

    def test_corpus_hash_and_spans_are_validated(self):
        rows = evalcore.load_corpus()
        self.assertEqual(len(rows), 594)
        self.assertEqual(evalcore.CORPUS_SHA256, "ff1d8203e0c07ea5791069b22433a075c6d74ac672008ca4db97f17f7f0b028f")
        self.assertEqual(
            evalcore.CORPUS,
            Path(__file__).resolve().parents[2]
            / "tests"
            / "fixtures"
            / "context_eval"
            / "corpus.jsonl",
        )

    def test_marks_only_the_target_occurrence_using_codepoint_offsets(self):
        row = {"text": "😀damn and damn", "span": [10, 14], "matched": "damn"}
        self.assertEqual(evalcore.marked_context(row), "😀damn and [[damn]]")

    def test_prompt_has_exact_few_shot_turns_then_final_user_turn(self):
        corpus = evalcore.load_corpus()
        row = next(r for r in corpus if r["id"] == "dev-deity-002")
        messages = evalcore.build_messages(row, corpus)
        self.assertEqual(messages[0], {"role": "system", "content": evalcore.SYSTEM})
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user", "assistant", "user", "assistant", "user", "assistant", "user"])
        self.assertEqual([messages[i]["content"] for i in (2,4,6,8)], ["No", "No", "Yes", "Yes"])
        self.assertIn("Context: [[God]], the roof is leaking again!", messages[-1]["content"])
        self.assertIn("Optional speaker metadata: none", messages[-1]["content"])

    def test_tokenizer_and_graph_paths_are_discovered_from_model_files(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "base").mkdir()
            (root / "base" / "tokenizer.json").touch()
            self.assertEqual(evalcore._tokenizer_file(root), root / "base" / "tokenizer.json")
            onnx = root / "onnx"
            onnx.mkdir()
            (onnx / "embed_tokens_q4f16.onnx").touch()
            (onnx / "decoder_model_merged_q4f16.onnx").touch()
            self.assertEqual(evalcore._graph_files(onnx), (
                onnx / "embed_tokens_q4f16.onnx",
                onnx / "decoder_model_merged_q4f16.onnx",
            ))

    def test_determinism_computes_max_pairwise_yes_no_logit_differences(self):
        runs = [
            [{"item_id": "dev-a", "logit_yes": 1.0, "logit_no": 4.0}],
            [{"item_id": "dev-a", "logit_yes": 1.25, "logit_no": 3.5}],
            [{"item_id": "dev-a", "logit_yes": 0.75, "logit_no": 4.25}],
        ]
        result = determinism.max_pairwise_differences(runs)
        self.assertEqual(result["yes"], 0.5)
        self.assertEqual(result["no"], 0.75)
        self.assertEqual(result["by_item"]["dev-a"], {"yes": 0.5, "no": 0.75})

    def test_session_thread_override_is_optional_and_positive(self):
        class Options:
            def __init__(self):
                self.intra_op_num_threads = 0
        class FakeOrt:
            SessionOptions = Options
        with patch.dict(os.environ):
            os.environ.pop("CONTEXT_EVAL_INTRA_OP_NUM_THREADS", None)
            self.assertEqual(evalcore._session_options(FakeOrt).intra_op_num_threads, 0)
            os.environ["CONTEXT_EVAL_INTRA_OP_NUM_THREADS"] = "1"
            self.assertEqual(evalcore._session_options(FakeOrt).intra_op_num_threads, 1)
            os.environ["CONTEXT_EVAL_INTRA_OP_NUM_THREADS"] = "0"
            with self.assertRaisesRegex(ValueError, "positive integer"):
                evalcore._session_options(FakeOrt)

    def test_cpu_execution_provider_remains_the_default(self):
        self.assertEqual(evalcore._EXECUTION_PROVIDER, "cpu")
        self.assertEqual(evalcore.configure_execution_provider()["provider"], "CPUExecutionProvider")

    def test_webgpu_library_registration_is_once_per_process(self):
        device = SimpleNamespace(
            ep_name="WebGpuExecutionProvider",
            device=SimpleNamespace(
                name="RX 7900 XT", vendor="AMD", type="GPU",
                vendor_id=4098, device_id=29772, metadata={"luid": 88093},
            ),
        )
        class FakeOrt:
            registrations = []
            @staticmethod
            def disable_telemetry_events():
                pass
            @staticmethod
            def register_execution_provider_library(name, path):
                FakeOrt.registrations.append((name, path))
            @staticmethod
            def get_ep_devices():
                return [device]
        fake_webgpu = SimpleNamespace(
            get_library_path=lambda: "webgpu.dll",
            get_ep_name=lambda: "WebGpuExecutionProvider",
        )
        saved=(evalcore._EXECUTION_PROVIDER,evalcore._WEBGPU_REGISTERED,evalcore._WEBGPU_DEVICES)
        try:
            evalcore._WEBGPU_REGISTERED=False
            evalcore._WEBGPU_DEVICES=None
            with patch.dict(sys.modules, {"onnxruntime":FakeOrt,"onnxruntime_ep_webgpu":fake_webgpu}):
                first=evalcore.configure_execution_provider("webgpu")
                second=evalcore.configure_execution_provider("webgpu")
            self.assertEqual(len(FakeOrt.registrations),1)
            self.assertEqual(first,second)
            self.assertEqual(first["provider"],"WebGpuExecutionProvider")
            self.assertEqual(first["devices"][0]["device_id"],29772)
        finally:
            evalcore._EXECUTION_PROVIDER,evalcore._WEBGPU_REGISTERED,evalcore._WEBGPU_DEVICES=saved

    def test_gpu_memory_report_uses_process_peak_and_adapter_baseline(self):
        sampler = gpu_memory.GpuMemorySampler()
        sampler.adapter_rows.append({"adapter_dedicated": 100 * 1048576})
        sampler.process_rows.extend([
            {
                "process_dedicated": 500 * 1048576,
                "process_shared": 40 * 1048576,
                "adapter_dedicated": 700 * 1048576,
            },
            {
                "process_dedicated": 600 * 1048576,
                "process_shared": 60 * 1048576,
                "adapter_dedicated": 800 * 1048576,
            },
        ])
        result = sampler.finish()
        self.assertEqual(result["status"], "measured")
        self.assertEqual(result["peak_gpu_dedicated_mb"], 600)
        self.assertEqual(result["peak_gpu_shared_mb"], 60)
        self.assertEqual(result["samples"], 2)
        self.assertEqual(result["adapter_dedicated_before_load_mb"], 100)
        self.assertEqual(result["adapter_dedicated_peak_mb"], 800)

    def test_performance_provider_check_reads_smollm_session(self):
        providers = ["WebGpuExecutionProvider", "CPUExecutionProvider"]
        adapter = SimpleNamespace(
            session=SimpleNamespace(get_providers=lambda: providers)
        )
        self.assertEqual(perf.providers_for(adapter), {"session": providers})

    def test_metadata_shape_uses_declared_dynamic_dimensions(self):
        self.assertEqual(evalcore._metadata_shape(
            ["batch_size", 4, "past_sequence_length", 128], 1, 17, past=0
        ), (1, 4, 0, 128))
        self.assertEqual(evalcore._metadata_shape(
            [3, "batch_size", "sequence_length"], 1, 17
        ), (3, 1, 17))

    def test_position_ids_follow_declared_rank_and_dimensions(self):
        import numpy as np
        self.assertEqual(
            evalcore._position_ids([3, "batch_size", "sequence_length"], 1, 3, np).tolist(),
            [[[0, 1, 2]], [[0, 1, 2]], [[0, 1, 2]]],
        )
        self.assertEqual(
            evalcore._position_ids(["batch_size", "sequence_length"], 1, 3, np).tolist(),
            [[0, 1, 2]],
        )

    def test_wave2_qwen_and_gemma_formats_keep_only_the_frozen_system(self):
        corpus = evalcore.load_corpus()
        row = next(r for r in corpus if r["id"] == "dev-deity-002")
        messages = evalcore.build_messages(row, corpus)
        for family, role in (("qwen", "assistant"), ("gemma", "model")):
            adapter = object.__new__(evalcore.SplitGraphAdapter)
            adapter.family = family
            rendered = adapter.format(messages)
            if family == "qwen":
                system = rendered.split("<|im_start|>system\n", 1)[1].split("<|im_end|>", 1)[0]
            else:
                system = rendered.split("<|turn>system\n", 1)[1].split("<turn|>", 1)[0]
            self.assertEqual(system, evalcore.SYSTEM)
            self.assertIn(f"assistant\nNo<|im_end|>" if role == "assistant" else "model\nNo<turn|>", rendered)

    def test_smollm3_template_suppresses_defaults_and_preserves_frozen_system(self):
        corpus = evalcore.load_corpus()
        row = next(r for r in corpus if r["id"] == "dev-deity-002")
        adapter = object.__new__(evalcore.SmolLM3Adapter)
        rendered = adapter.format(evalcore.build_messages(row, corpus))
        system = rendered.split("<|im_start|>system\n", 1)[1].split("<|im_end|>", 1)[0]
        self.assertEqual(system, evalcore.SYSTEM)
        self.assertNotIn("Knowledge Cutoff Date", rendered)
        self.assertNotIn("Reasoning Mode:", rendered)
        self.assertNotIn("/system_override", rendered)
        self.assertIn("<think>\n\n</think>", rendered)
        self.assertTrue(rendered.endswith("<|im_start|>assistant\n<think>\n\n</think>\n"))

if __name__ == "__main__":
    unittest.main()
