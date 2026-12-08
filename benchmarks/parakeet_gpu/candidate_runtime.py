"""Load the already-approved local WebGPU model for speech-job experiments."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from probe import _gpu_device


def _session_options(ort: Any, threads: int) -> Any:
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return options


def load_candidate(
    model_dir: Path, *, decoder_threads: int
) -> tuple[Any, dict[str, Any]]:
    import onnxruntime as ort
    import onnxruntime_ep_webgpu as webgpu
    from onnx_asr import load_model

    ort.register_execution_provider_library("webgpu", webgpu.get_library_path())
    device, device_info = _gpu_device(ort, webgpu)
    encoder_options = _session_options(ort, decoder_threads)
    encoder_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    model = load_model(
        "nemo-parakeet-tdt-0.6b-v2",
        path=model_dir,
        quantization=None,
        sess_options=encoder_options,
        providers=[webgpu.get_ep_name(), "CPUExecutionProvider"],
        preprocessor_config={"use_numpy_preprocessors": True},
    )
    decoder_options = _session_options(ort, decoder_threads)
    decoder = ort.InferenceSession(
        str(model_dir / "decoder_joint-model.onnx"),
        sess_options=decoder_options,
        providers=["CPUExecutionProvider"],
    )
    model.asr._decoder_joint = decoder
    encoder_providers = model.asr._encoder.get_providers()
    if webgpu.get_ep_name() not in encoder_providers:
        raise RuntimeError("WebGPU was not selected for the Parakeet encoder")
    return model, {
        "encoder_providers": encoder_providers,
        "decoder_providers": decoder.get_providers(),
        "selected_webgpu_device": device_info,
        "decoder_threads": decoder_threads,
        "intra_op_spinning": False,
        "encoder_device_selection": (
            "providers= selects WebGPU; one RX 7900 XT WebGPU device is available"
        ),
    }
