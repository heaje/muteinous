"""Load the already-approved local WebGPU model for speech-job experiments."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from probe import _gpu_device


class FixedBucketModel:
    """Use a stable padded width while preserving each waveform's true length."""

    def __init__(
        self,
        model: Any,
        *,
        bucket_samples: int | None = None,
        bucket_boundaries_samples: tuple[int, ...] | None = None,
    ) -> None:
        if (bucket_samples is None) == (bucket_boundaries_samples is None):
            raise ValueError("configure exactly one bucket strategy")
        if bucket_samples is not None and bucket_samples < 1:
            raise ValueError("bucket_samples must be positive")
        if bucket_boundaries_samples is not None and (
            not bucket_boundaries_samples
            or any(value < 1 for value in bucket_boundaries_samples)
            or tuple(sorted(set(bucket_boundaries_samples)))
            != bucket_boundaries_samples
        ):
            raise ValueError("bucket boundaries must be positive and increasing")
        self._model = model
        self._bucket_samples = bucket_samples
        self._bucket_boundaries_samples = bucket_boundaries_samples

    def recognize(self, samples: list[np.ndarray], *, sample_rate: int) -> list[str]:
        width = self.padded_width(max(map(len, samples)))
        waveforms = np.zeros((len(samples), width), dtype=np.float32)
        lengths = np.empty(len(samples), dtype=np.int64)
        for index, item in enumerate(samples):
            lengths[index] = len(item)
            waveforms[index, : len(item)] = item
        waveforms, lengths = self._model.resampler(waveforms, lengths, sample_rate)
        return list(self._model._recognize_batch(waveforms, lengths))

    def padded_width(self, sample_count: int) -> int:
        if self._bucket_samples is not None:
            return (
                (sample_count + self._bucket_samples - 1)
                // self._bucket_samples
                * self._bucket_samples
            )
        assert self._bucket_boundaries_samples is not None
        for boundary in self._bucket_boundaries_samples:
            if sample_count <= boundary:
                return boundary
        overflow_step = 30 * 16_000
        last_boundary = self._bucket_boundaries_samples[-1]
        return (
            last_boundary
            + ((sample_count - last_boundary + overflow_step - 1) // overflow_step)
            * overflow_step
        )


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
