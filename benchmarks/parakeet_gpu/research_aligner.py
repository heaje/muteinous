"""Explicit research-only aligner backends for real-installation experiments."""

from __future__ import annotations

import shutil
from pathlib import Path

from muteinous.infrastructure.inference.manifest import (
    ModelFile,
    ModelManifest,
    ModelSettings,
)
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    ModelStore,
)
from muteinous.infrastructure.inference.nemo_ctc import (
    NemoCtcAligner,
    nemo_ctc_identity,
)
from muteinous.infrastructure.inference.pipeline import AlignerBackend

NEMO_INT8 = ModelManifest(
    model_id="nemo-ctc-en-conformer-small",
    role="aligner",
    engine="onnxruntime-cpu-research",
    upstream_repo="branchkit/nemo-ctc-en-conformer-small-onnx",
    revision="4b77ce39fd7da7f1c6ea3418f97c20a4306b2145",
    files=(
        ModelFile(
            "model.int8.onnx",
            "model.int8.onnx",
            27_419_471,
            "06828c7bc831e3d1be3a9c4aedcfd82d947e70e536dd2b01eb4e06712b462b86",
        ),
        ModelFile(
            "tokens.txt",
            "tokens.txt",
            11_611,
            "1adce7866285e6a4aac6208b120d5b8e4302b7cae5f2ae541c343097773fd988",
        ),
        ModelFile(
            "bpe.vocab",
            "bpe.vocab",
            26_947,
            "13d12e8b0fce5ad809774f53ddefb949b0b367b7217ec2e9875d32570030a095",
        ),
    ),
    license_id="CC-BY-4.0",
    settings=ModelSettings(precision="int8"),
    attribution="NVIDIA stt_en_conformer_ctc_small; modified ONNX INT8 conversion.",
)


def nemo_int8_backend() -> AlignerBackend:
    return AlignerBackend(
        NEMO_INT8,
        lambda manifest: nemo_ctc_identity(manifest, "int8"),
        lambda resolved, threads: NemoCtcAligner(resolved, threads=threads),
    )


def install_nemo_int8_artifacts(source: Path, models_root: Path) -> None:
    """Install previously verified local bytes into a disposable model-store copy."""
    destination = models_root / "models" / NEMO_INT8.model_id / NEMO_INT8.revision
    destination.mkdir(parents=True, exist_ok=True)
    for entry in NEMO_INT8.files:
        source_file = source / entry.local_filename
        target = destination / entry.local_filename
        if target.exists():
            target.unlink()
        shutil.copy2(source_file, target)
    store = ModelStore(models_root)
    store.activate(
        NEMO_INT8,
        ActivationApproval(NEMO_INT8.model_id, NEMO_INT8.revision),
    )
