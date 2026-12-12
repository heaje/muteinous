# Context-model evaluation harness — Issue #93

This is a research harness, not production code or an adoption decision. It is
isolated from `src/`; application code must not import it. The protocol,
candidate approvals, gates, and measured interpretation are in
[`docs/context-model-evaluation.md`](../../docs/context-model-evaluation.md)
and [`docs/context-model-evaluation-results.md`](../../docs/context-model-evaluation-results.md).
The harness retains the experiment mechanics and compact reproducibility
artifacts; the decision documents remain authoritative. The commands and
candidate approvals document the completed #93 research, not standing
permission to repeat it. Obtain applicable maintainer authorization before
new downloads, package installation, model execution, private-data access or
publication; preserve the original pinned identities and CPU-only policy.

## Workspace and setup

Use a workspace outside the checkout. `--workspace PATH` selects it, or set
`CONTEXT_EVAL_WORKSPACE`; without either, the documented default is
`~/.cache/context-model-evaluation`. Models, virtual environments, and run
outputs are stored under that workspace. The synthetic corpus defaults to
`../../tests/fixtures/context_eval/corpus.jsonl`, relative to this package, and
is SHA-256 checked. Never put restricted transcripts or labels in the workspace
shared with this repository.

Create a Python 3.14 virtual environment in the workspace and install
[`requirements.txt`](requirements.txt). WebGPU and GenAI are optional. The
versions reflect the measurement environment; WebGPU sampling is Windows-only.
WebGPU/GPU and GenAI variants below are retained reproduction routes, not active
production-admission or GPU-qualification requirements. The 2026-12-08 CPU-only
amendment governs context judgment; no judge is admitted.
The workspace's pinned `manifest.json` identifies every model file by model
revision, relative path, byte size and SHA-256. Download only the approved
revisions recorded by the evaluation protocol. Before scoring, verify every
file's size and SHA-256 against that manifest; refuse changed or missing files.
Model weights and virtual environments are not retained here.

Run the methodology tests with the workspace interpreter:

```powershell
python -m unittest discover -s benchmarks/context_model
```

All commands below are run from the repository root with the workspace
interpreter. Add `--workspace PATH` to select a non-default workspace.

## Experiments

DEV scoring example:

```powershell
python benchmarks/context_model/run.py --model aion-2.3b --split dev --out dev-aion-2.3b
```

DEV may be rerun while refining measurements; rerunning DEV after threshold
selection can change thresholds, so record which selected threshold file was
frozen before TEST. `CONTEXT_EVAL_ALLOW_TEST=1` gates inference in `run.py`;
`score.py` TEST reporting requires a threshold file containing every scored
model's threshold, but does not require that environment variable. Do not tune
prompt text, thresholds, adapters, or selection choices against TEST. To run a frozen TEST arm:

```powershell
$env:CONTEXT_EVAL_ALLOW_TEST = "1"
python benchmarks/context_model/run.py --model phi4mini --split test --out test-phi4mini
```

Score result JSONL files with `score.py`, choosing thresholds on DEV only.
Use `perf.py` for CPU latency and memory; `determinism.py` for repeatability;
`run.py --ep webgpu --route onnxruntime` for the WebGPU plugin; `batch_eval.py`
and `batch_padded.py` for batching/padding; and `prefix_eval.py` for prefix
boundary, KV-cache equivalence, determinism and throughput checks. Use
`robustness.py` for prompt perturbation checks. `gpu_memory.py --workspace PATH`
runs a Windows-only standalone sampler smoke check and writes under the
workspace. Report-only modes consume
workspace runs and write derived results under the workspace as well.

Comparisons must use the same frozen prompt version (`issue-93-v3`), corpus,
split, answer-token logit rule, and declared route. The prompt version is a
comparison control: changing it changes the experiment and invalidates
direct comparisons. Required gates are those recorded in the protocol:
DEV-selected thresholds, frozen TEST evaluation, paired accuracy/error
comparisons, false-keep/false-censor limits, latency and memory ceilings,
route equivalence, and reproducible prefix-cache logits. Results do not qualify
production admission.

## Adding a model adapter

Before adding a model, check pinned-source approval and record its immutable
revision and file hashes. Implement and test the model's chat template without
adding model-specific instruction text; compare rendered prompts with the
pinned `chat_template.jinja` and retain evidence of that comparison. The
existing hand-written formats and adapter tests do not mechanically establish
that comparison.
Confirm Yes and No each encode to one token and record the token IDs. Inspect
ONNX graph metadata for all KV-cache inputs, dimensions, dtypes and outputs;
do not infer shapes from a model's nominal size. Verify `position_ids` shapes
and semantics, including GQA and RoPE special cases, and compare cached versus
full-prompt logits item by item. Exercise errors, resume behavior, deterministic
repeats, and the declared CPU/GPU provider.

The existing adapters required family-specific message wrappers and answer
token IDs. Split-graph adapters discover graph files and use session metadata
for cache, mask, embedding, position and logits inputs. Qwen uses three-axis
position IDs and empty thinking blocks; Gemma uses its `model` assistant role
and explicit system message; Ministral uses explicit system/instruction
wrappers. SmolLM3 uses its declared single graph and empty cache inputs.
Phi/Aion cache paths have distinct model-specific RoPE/cache behavior; the
prefix experiment preserves those differences rather than assuming one generic
cache implementation.

## Retained results

The [`results/`](results/README.md) directory contains compact synthetic
summaries only; raw item runs and dialogue inputs are not retained.
Each artifact lists its source command and SHA-256.
