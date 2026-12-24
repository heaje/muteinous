# Native standalone PCM WAV format — Issue #79

This format slice follows the [approved Issue #79 amendment](architecture/decisions-amendments-m1-m2.md#amendment-2026-11-30-standalone-pcm-wav-as-the-next-native-audio-format). The [installation scanning guide](scanning.md) describes the scheduled scan, provisional namespace and results.

## Supported native structure

- Little-endian RIFF/WAVE only. The RIFF size plus its eight-byte header must equal the source size exactly.
- Walk chunks in file order, including the one-byte pad after odd-sized chunks. An odd-sized final chunk may end at the source boundary without its pad byte; every odd-sized non-final chunk requires its pad. Unknown chunks are skipped. There must be one `fmt ` chunk before one `data` chunk; duplicate `fmt ` or `data` chunks and missing `data` are malformed.
- Plain PCM (`WAVE_FORMAT_PCM`, tag 1) has a 16-byte `fmt ` body, or an 18-byte body whose extension-size field is zero. WAVE_FORMAT_EXTENSIBLE (tag `0xFFFE`) has a 40-byte body, a 22-byte extension, and the PCM subformat GUID. Standard compressed WAV formats are described in [MP3 and compressed WAV reading](mp3-adpcm-reading.md).
- Integer PCM bit depths are 8, 16, 24 and 32, represented as unsigned 8-bit or signed 16/24/32-bit samples. At most 32 channels are supported. Extensible valid bits must equal container bits. A nonzero extensible channel mask must use only supported bits and have one bit per channel; plain PCM reports channel mask 0 (unspecified).
- Channel count and sample rate must be nonzero. Block alignment must equal channels times bytes per sample, and byte rate must equal sample rate times block alignment. Data is frame-aligned, except that an even data size exactly one byte greater than an odd-sized whole-frame payload is accepted when its final byte is zero; that byte is padding, not decoded audio. Zero-frame data is valid.
- Loop metadata is `None`. Native encoding is `wav-pcm-u8`, `wav-pcm-s16le`, `wav-pcm-s24le`, or `wav-pcm-s32le` for plain PCM, and `wav-extensible-pcm-` followed by the same representation label for extensible PCM.

For this PCM reader, unsupported cases include big-endian RIFX, RF64, IEEE float, unsupported extensible subformats, valid bits differing from container bits, unsupported channel masks, more than 32 channels, and other PCM bit depths. Other supported compressed WAV encodings are described in [MP3 and compressed WAV reading](mp3-adpcm-reading.md). Invalid signatures/forms, inconsistent RIFF or chunk extents, truncated structures or required padding, invalid chunk ordering/counts, malformed `fmt ` sizes/extensions, zero channels or sample rate, inconsistent rate/alignment fields and data sizes that are not frame-aligned or the accepted padding form are malformed. These rejections do not claim that other layouts are invalid WAV.

## Producer padding variants

A read-only real-installation header census observed two padding layouts accepted by this reader: (a) an odd-sized chunk at end of source omits its final pad byte, while the RIFF size still matches the source; (b) the even `data` size includes one zero byte after an odd-sized whole-frame payload. In both cases, all source bytes are observed once in file order and decoded samples pass through unchanged. A later rebuild would need to reproduce the source's padding layout; reconstruction is outside this slice.

Reading is sequential: unknown chunks are skipped in 64 KiB windows and each data read is bounded to at most `BLOCK_FRAMES` frames. Every byte is observed exactly once in file order for the existing BLAKE3 fingerprint. The reader does not seek, buffer the whole file or create temporary files; native PCM bytes pass through unchanged.

This reader is distinct from the lossless scratch backend in [`src/muteinous/core/audio/wav.py`](../src/muteinous/core/audio/wav.py).

## Verification

Synthetic tests: [WAV reader unit tests](../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py), [installation scan integration tests](../tests/integration/plugins/video_games/scanning/test_scan.py) and [speech-job integration tests](../tests/integration/plugins/video_games/scanning/test_speech.py). They cover supported byte-level representations, malformed and unsupported structures, bounded reads, source observation, scan identity/read-only behavior and speech-job flow.

## Real-installation validation procedure

[`scripts/validate_installation.py`](../scripts/validate_installation.py) accepts required `--root` and `--out`, optional `--models-root`, `--scan-only`, `--threads`, `--workers` and `--label`. By default, there is one thread per worker, and the worker count follows the hardware recommendation (physical cores, RAM-capped), limited to the occurrence count, under the [audio limit and per-core worker default amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default). Speech analysis therefore runs concurrently by default; use `--workers 1` for sequential analysis. It is read-only and offline: the caller confirms that the original installation is unmodified; provenance is not inferred, and models resolve locally without downloads. The output directory must be outside both the repository and the selected installation. `summary.json` contains aggregate results. `occurrences.jsonl` contains installation paths and transcripts, is local-only, and must never be committed. Keep `--out` outside the repository and `--root`.

PowerShell examples:

```powershell
.venv\Scripts\python.exe scripts\validate_installation.py --root <original installation> --out <local output folder> --models-root <models root>
.venv\Scripts\python.exe scripts\validate_installation.py --root <original installation> --out <local output folder> --scan-only
```

## Real-installation validation (2026-11-30, local only)

Environment: Windows 11 Pro, AMD Ryzen 9 9900X (24 logical CPUs), 32 GB RAM, locked CPython 3.14.10 environment, CPU speech engine (Parakeet TDT 0.6B v2 int8 with the wav2vec2 aligner), 4 threads, and installed models resolved offline. The run used [`scripts/validate_installation.py`](../scripts/validate_installation.py) on four maintainer-confirmed unmodified original installations, labelled A–D, from one machine's Steam library. A and B ran at `277ce30` with the padding variants accepted; C and D ran at `886d677` and were unaffected (C has no odd-size audio payloads; D has no candidates). Discovery matched every root to its launcher record (0.02 s).

| Install | Regular files / directories | Head reads | Standalone enumeration | WAV candidates | Decoded | Failures | Scan job | Decoded audio |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- | --- |
| A | 32,481 / 2,013 | 18,101 | 7.6 s (repeat run) | 14,380 | 14,380 | 0 | 17.4 s | 10.6 h; 48 kHz mono 16/24-bit dominant |
| B | 6,972 / 938 | 4,244 | 14.1 s first run; 1.8 s repeat | 2,728 | 2,728 | 0 | 3.2 s | 1.3 h; 22.05/24/48 kHz, 16/24-bit |
| C | 6,772 / 508 | 5,945 | 20.1 s (first run) | 827 | 827 | 0 | 4.7 s | 0.3 h; 22.05 kHz mono 16-bit |
| D (control) | 30,840 / 1,834 | 30,840 | 99.2 s (first run) | 0 | — | 0 | 10.9 s | — |

| Install | Speech recognized | No speech recognized | Silent | Failed / not assessed | Speech job wall | RTF | Process peak working set |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| A | 12,599 | 1,779 | 2 | 0 / 0 | 6,327 s | 0.166 | 2.4 GB |
| B | 2,101 | 625 | 2 | 0 / 0 | 590 s | 0.125 | 1.9 GB |
| C | 433 | 394 | 0 | 0 / 0 | 114 s | 0.095 | 1.7 GB |

- **Padding variants:** A read-only header census of all 8 installed games with loose `.wav` files found odd-size audio payloads only in A and B. A had 3,317 files missing the final pad byte (variant a; 6 padded correctly); B had 14 files counting the pad in the data size (variant b; 474 padded correctly). Before variant acceptance, these were rejected as malformed (A scanned 11,063 of 14,380; B 2,714 of 2,728); afterwards both scans were complete.
- **Unsupported codecs:** None in A–D. The census found 258 IMA ADPCM files (tag `0x11`) in one other installed game; these were headers only, not scanned.
- **Speech:** A had 12 unaligned words of 67,329; output-limit hits were A 5, B 6 and C 0. There were no failures.
- **Measurement notes:** "First run" enumerations read uncached file heads; repeat runs are warm. Head reads are regular files without a claimed suffix, derived from a separate stat-only walk. Peak working set is the process-lifetime peak. RTF is speech job wall time divided by the duration of clips that reached recognition. Speech clips were analysed sequentially in this 2026-11-30 run; the later implementation uses bounded in-job workers by default (see [speech guide](speech-recognition.md#scheduled-speech-analysis-job)). Word timing and transcripts were not human-verified in this run.

The separate Issue #82 throughput evaluation uses only approved aggregates and records historical measurements and decisions: [speech-throughput evaluation](speech-throughput-evaluation.md). Its bounded-worker, settings and preparation-identity decisions are implemented in [PR #119](https://github.com/heaje/muteinous/pull/119); current behavior is described in the [speech guide](speech-recognition.md#scheduled-speech-analysis-job).

Synthetic and real scans do not establish loader acceptance, edit safety or release acceptance. Real WAV producer variants beyond the tested ones are unverified.
