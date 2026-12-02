"""Repository-pinned model artifact provenance and configuration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ModelRole = Literal["recognizer-cpu", "recognizer-gpu", "aligner"]
Precision = Literal["int8", "q5_0"]


@dataclass(frozen=True, slots=True)
class ModelFile:
    """One upstream file and its independently pinned local identity."""

    upstream_path: str
    local_filename: str
    size: int
    sha256: str


@dataclass(frozen=True, slots=True)
class ModelSettings:
    """Recognition/alignment options that materially identify model use."""

    precision: Precision
    language: str = "en"


@dataclass(frozen=True, slots=True)
class ModelManifest:
    """Immutable repository provenance for one supported model artifact set."""

    model_id: str
    role: ModelRole
    engine: str
    upstream_repo: str
    revision: str
    files: tuple[ModelFile, ...]
    license_id: str
    settings: ModelSettings
    attribution: str | None = None
    license_note: str | None = None


WHISPER_LARGE_V3_TURBO_Q5_0 = ModelManifest(
    model_id="whisper-large-v3-turbo-q5_0",
    role="recognizer-gpu",
    engine="whisper.cpp-vulkan",
    upstream_repo="ggerganov/whisper.cpp",
    revision="5359861c739e955e79d9a303bcbc70fb988958b1",
    files=(
        ModelFile(
            "ggml-large-v3-turbo-q5_0.bin",
            "ggml-large-v3-turbo-q5_0.bin",
            574_041_195,
            "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2",
        ),
    ),
    license_id="MIT",
    settings=ModelSettings(precision="q5_0"),
)

PARAKEET_TDT_0_6B_V2_INT8 = ModelManifest(
    model_id="parakeet-tdt-0.6b-v2-int8",
    role="recognizer-cpu",
    engine="sherpa-onnx",
    upstream_repo="csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8",
    revision="84b478d541cdbf0c296a7ab5f1e20a6f8f998114",
    files=(
        ModelFile(
            "encoder.int8.onnx",
            "encoder.int8.onnx",
            652_282_309,
            "92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b",
        ),
        ModelFile(
            "decoder.int8.onnx",
            "decoder.int8.onnx",
            7_257_753,
            "4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41",
        ),
        ModelFile(
            "joiner.int8.onnx",
            "joiner.int8.onnx",
            1_739_080,
            "77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428",
        ),
        ModelFile(
            "tokens.txt",
            "tokens.txt",
            9_384,
            "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d",
        ),
    ),
    license_id="CC-BY-4.0",
    attribution=(
        "NVIDIA parakeet-tdt-0.6b-v2; int8 ONNX conversion by sherpa-onnx/k2-fsa."
    ),
    settings=ModelSettings(precision="int8"),
)

WAV2VEC2_BASE_960H_ONNX = ModelManifest(
    model_id="wav2vec2-base-960h-onnx",
    role="aligner",
    engine="onnxruntime-cpu",
    upstream_repo="onnx-community/wav2vec2-base-960h-ONNX",
    revision="729c1a6730fb549c20a1c73a3d3f96f11020225e",
    files=(
        ModelFile(
            "onnx/model.onnx",
            "model.onnx",
            377_911_891,
            "00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1",
        ),
        ModelFile(
            "vocab.json",
            "vocab.json",
            358,
            "4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5",
        ),
    ),
    license_id="Apache-2.0",
    license_note=(
        "Inherited from the declared base model facebook/wav2vec2-base-960h "
        "(Apache-2.0); the converted artifact itself declares no license. "
        "Confirming the converted artifact's license remains an open "
        "production-admission item."
    ),
    settings=ModelSettings(precision="int8"),
)

MODEL_MANIFESTS: tuple[ModelManifest, ...] = (
    WHISPER_LARGE_V3_TURBO_Q5_0,
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
)
