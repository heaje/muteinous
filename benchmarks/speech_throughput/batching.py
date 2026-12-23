"""Experimental sherpa stream decoding and padded ONNX alignment."""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
from muteinous.infrastructure.inference.runtime import load_sherpa_onnx
from common import build_pipeline, sampled, scan_root

from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.infrastructure.inference.manifest import PARAKEET_TDT_0_6B_V2_INT8
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.wav2vec2 import forced_align, normalize_word
from muteinous.infrastructure.sources.fingerprints import open_stable_source
from muteinous.infrastructure.sources.paths import source_path
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS


def _samples(item: Any) -> np.ndarray:
    fmt = next(value for value in AUDIO_FORMATS if value.id == item.format_id)
    with open_stable_source(source_path(Path(item.root), Path(item.asset_id))) as (
        source,
        size,
    ):
        reader = fmt.open(source, size)
        blocks = tuple(reader.blocks())
    return prepare_analysis_audio(reader.info, blocks)


def _tokens_from_result(result: Any) -> list[str]:
    tokens = getattr(result, "tokens", None)
    return (
        [str(value) for value in tokens]
        if tokens is not None
        else str(result.text).split()
    )


def _timings_differ(
    left: list[tuple[float | None, float | None]],
    right: list[tuple[float | None, float | None]],
) -> bool:
    if len(left) != len(right):
        return True
    for left_pair, right_pair in zip(left, right, strict=True):
        for left_value, right_value in zip(left_pair, right_pair, strict=True):
            if left_value is None or right_value is None:
                if left_value is not right_value:
                    return True
            elif not math.isclose(left_value, right_value, rel_tol=0, abs_tol=1e-6):
                return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sample", type=int, default=24)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--batch-sizes", nargs="+", type=int, default=[1, 2, 4, 8])
    args = parser.parse_args()
    inventory, _ = scan_root(args.root)
    items = sampled(inventory, args.sample, args.seed)
    pipeline, plan = build_pipeline(args.models_root, args.threads)
    samples = [_samples(item) for item in items]
    store = ModelStore(args.models_root)
    model = store.resolve_active(PARAKEET_TDT_0_6B_V2_INT8)
    paths = {path.name: path for path in model.files}
    recognizer = load_sherpa_onnx().OfflineRecognizer.from_transducer(
        encoder=str(paths["encoder.int8.onnx"]),
        decoder=str(paths["decoder.int8.onnx"]),
        joiner=str(paths["joiner.int8.onnx"]),
        tokens=str(paths["tokens.txt"]),
        num_threads=args.threads,
        sample_rate=16000,
        feature_dim=80,
        decoding_method="greedy_search",
        model_type="nemo_transducer",
        provider="cpu",
    )
    reference_stream_results = []
    reference = []
    for audio in samples:
        stream = recognizer.create_stream()
        stream.accept_waveform(16000, np.asarray(audio, dtype=np.float32))
        recognizer.decode_stream(stream)
        reference_stream_results.append(stream.result)
        reference.append(pipeline.recognizer.recognize(audio, lambda: False).transcript)
    recogn_batches = []
    for order_name, order in (
        ("scan", list(range(len(items)))),
        ("duration", sorted(range(len(items)), key=lambda i: len(samples[i]))),
    ):
        for batch_size in args.batch_sizes:
            output: dict[int, tuple[list[str], list[float]]] = {}
            elapsed = 0.0
            for offset in range(0, len(order), batch_size):
                group = order[offset : offset + batch_size]
                streams = []
                for index in group:
                    stream = recognizer.create_stream()
                    stream.accept_waveform(
                        16000, np.asarray(samples[index], dtype=np.float32)
                    )
                    streams.append(stream)
                started = time.perf_counter()
                recognizer.decode_streams(streams)
                elapsed += time.perf_counter() - started
                for index, stream in zip(group, streams, strict=True):
                    result = stream.result
                    output[index] = (
                        _tokens_from_result(result),
                        [float(value) for value in getattr(result, "timestamps", [])],
                    )
            identical = sum(
                str(getattr(reference_stream_results[i], "text", "")).strip()
                == reference[i]
                for i in range(len(items))
            )
            timing_differences = []
            token_count = 0
            for i, (tokens, timestamps) in output.items():
                baseline_tokens = _tokens_from_result(reference_stream_results[i])
                token_count += tokens == baseline_tokens
                baseline_times = [
                    float(value)
                    for value in getattr(reference_stream_results[i], "timestamps", [])
                ]
                for left, right in zip(timestamps, baseline_times):
                    timing_differences.append(abs(left - right))
            recogn_batches.append(
                {
                    "grouping": order_name,
                    "batch_size": batch_size,
                    "recognition_stage_seconds": elapsed,
                    "transcript_identity_count": identical,
                    "token_identity_count": token_count,
                    "clips_compared": len(items),
                    "token_timestamp_max_difference_seconds": max(
                        timing_differences, default=None
                    ),
                    "timestamp_comparisons_available": min(
                        sum(bool(value[1]) for value in output.values()),
                        sum(
                            bool(getattr(value, "timestamps", []))
                            for value in reference_stream_results
                        ),
                    ),
                }
            )

    aligner = pipeline.aligner
    reference_alignments = []
    words_by_clip = []
    for audio, transcript in zip(samples, reference, strict=True):
        words = tuple(transcript.split())
        words_by_clip.append(words)
        reference_alignments.append(aligner.align(audio, words, lambda: False))
    align_results = []
    for batch_size in args.batch_sizes:
        changed, differences, processed = 0, [], 0
        started = time.perf_counter()
        for offset in range(0, len(items), batch_size):
            group = list(range(offset, min(offset + batch_size, len(items))))
            lengths = [len(samples[i]) for i in group]
            maximum = max(lengths, default=0)
            batch = np.zeros((len(group), maximum), dtype=np.float32)
            for row, index in enumerate(group):
                values = np.asarray(samples[index], dtype=np.float32)
                batch[row, : len(values)] = (values - float(values.mean())) / max(
                    float(values.std()), 1e-7
                )
            logits = np.asarray(
                aligner.session.run(None, {aligner.input_name: batch})[0]
            )
            for row, index in enumerate(group):
                frames = max(0, (lengths[row] - 400) // 320 + 1)
                emissions = logits[row, :frames]
                words = words_by_clip[index]
                sequences = []
                for word in words:
                    normalized = normalize_word(word)
                    ids = (
                        None
                        if normalized is None
                        else tuple(
                            aligner.token_ids.get(char)
                            for char in normalized.replace(" ", "|")
                        )
                    )
                    sequences.append(
                        None
                        if ids is None or any(v is None for v in ids)
                        else tuple(ids)
                    )
                decoded = forced_align(
                    emissions,
                    tuple(sequences),
                    aligner.blank_id,
                    aligner.token_ids.get("|"),
                )
                timings = [
                    (None, None)
                    if value is None
                    else (value[0] * 0.02, value[1] * 0.02)
                    for value in decoded
                ]
                baseline = [
                    (word.start, word.end) for word in reference_alignments[index]
                ]
                changed += _timings_differ(timings, baseline)
                for a, b in zip(timings, baseline):
                    for x, y in zip(a, b):
                        if x is not None and y is not None:
                            differences.append(abs(x - y))
                processed += 1
        elapsed = time.perf_counter() - started
        align_results.append(
            {
                "batch_size": batch_size,
                "alignment_stage_seconds": elapsed,
                "clips_changed": changed,
                "clips_compared": processed,
                "max_abs_start_end_difference_seconds": max(differences, default=None),
            }
        )
    result = {
        "exploratory_only": True,
        "signature_sha256": plan.signature.sha256,
        "recognition": recogn_batches,
        "alignment_zero_padding": align_results,
        "normalization": "Wav2Vec2Aligner._emissions normalizes each utterance independently (mean/std); benchmark preserves that normalization before zero padding.",
        "timestamp_note": "Sherpa stream result timestamps are reported when exposed by the installed API; wrapper recognition returns token text only.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
