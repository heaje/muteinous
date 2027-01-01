# Standalone WAV scanning — Issue #79 and #269

The current uncompressed WAV contract is the [2026-12-25 PyAV amendment](architecture/decisions-amendments-december.md#amendment-2026-12-25-read-uncompressed-wav-with-pyav-269), which supersedes the earlier standalone-PCM scope and its strict structural requirements. The [installation scanning guide](scanning.md) describes scheduled scanning.

## Uncompressed WAV

- WAV is copied at open in bounded windows to a small-memory `SpooledTemporaryFile`; every source byte is observed once in order. A short source is malformed. PyAV reads only the copy, counts frames at open, and decodes again in `blocks()`. Both passes are cancellable and decoded blocks are bounded by `BLOCK_FRAMES`.
- RIFF/WAVE is required; RIFX and RF64 remain unsupported. PyAV's accepted uncompressed codecs are PCM u8, s16le, s24le, s32le, f32le and f64le. Other codecs are unsupported; decoder errors and missing audio streams are reported as unsupported. App-detected invalid RIFF/WAVE structure remains malformed. PCM metadata validation failures are unsupported.
- Extensible WAV uses its channel mask only when it has one bit per channel and is within `0x3FFFF`; otherwise the reported mask is 0. Plain WAV reports 0. Loop metadata is `None`. Native encoding labels retain `wav-pcm-` or `wav-extensible-pcm-` with the codec representation.
- When a `data` chunk declares zero bytes and the RIFF size plus eight equals the source size, the reader reports zero frames and yields no blocks, even if a following chunk is interpreted as audio by PyAV.
- No project completeness or RIFF-extent check is performed. Cut-short audio can be accepted and yields the frames PyAV decodes. Trailing non-audio chunks are not emitted as samples.

Standard compressed WAV routing and checks are unchanged except that the compressed reader no longer refuses a RIFF extent differing from the source size; see [compressed WAV reading](mp3-adpcm-reading.md).

## Writing censored audio (#450)

[`write_censored_wav`](../src/muteinous/plugins/video_games/formats/audio/wav_writer.py) stages a planned edit for loose uncompressed PCM WAV files, then re-reads and verifies the staged result before returning its fingerprint. It changes only merged, frame-rounded edit ranges; headers, other chunks and their order, padding, trailing bytes, and audio outside those ranges are preserved. The source is never overwritten, and an existing staged path is refused.

Compressed encodings, ambiguous multiple `fmt ` or `data` chunks, padded sample frames, incomplete declared PCM data, stale scan evidence, or sample bytes that do not match the reader's decoded PCM are refused. With multiple `data` chunks the reader decodes the last one, so a writer cannot establish which one should receive the edit and refuses the file. Reader failures propagate; failed staging is removed. Faded samples use the full container width even when a file declares fewer valid bits. `GameSession.prepare` also supports standalone MS/IMA ADPCM WAV silence edits through [`write_censored_adpcm_wav`](../src/muteinous/plugins/video_games/formats/audio/adpcm_wav_writer.py): only touched ADPCM blocks are re-encoded once, while other bytes are preserved. Other compressed WAV encodings, subsounds, and non-silence styles are refused. ADPCM is lossy, so re-encoding can reduce quality. Synthetic tests only; no real audio, listening test, or game acceptance has been verified. Installation remains the shared installer's responsibility.

The same PCM and ADPCM writers are also used for eligible loose XACT wave-bank entries; see [XWB writing](xwb-reading.md#writing-censored-audio-back). This does not make bank-contained audio a WAV file or change the standalone WAV limits above.

## Historical evidence

The 2026-11-30 installation census documented producer padding variants. The later #269 read-only local census found 5,912 of 21,175 archived sounds refused by the strict reader, with none missing audio. This evidence motivates the decoder change; it is not a broad game-compatibility claim.

This reader is distinct from the lossless scratch backend in [`src/muteinous/core/audio/wav.py`](../src/muteinous/core/audio/wav.py).

## Verification

Synthetic tests: [WAV reader unit tests](../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py) and [installation scan integration tests](../tests/integration/plugins/video_games/scanning/test_scan.py). Real installation behavior beyond recorded census evidence is unverified.

## Real-installation validation procedure

[`scripts/validate_installation.py`](../scripts/validate_installation.py) accepts required `--root`, `--out` and `--tools-root`, optional `--models-root`, `--scan-only`, `--threads`, `--workers` and `--label`. The tools root must contain `tools/vgmstream/r2168/vgmstream-cli.exe`. This decoder is Windows x64 only and must already be installed there; there is no command for downloading it yet, and the script never downloads it. See [vgmstream acquisition](wwise-reading.md#vgmstream-acquisition). By default, there is one thread per worker, and the worker count follows the hardware recommendation (physical cores, RAM-capped), limited to the occurrence count, under the [audio limit and per-core worker default amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default). Speech analysis therefore runs concurrently by default; use `--workers 1` for sequential analysis. It is read-only and offline: the caller confirms that the original installation is unmodified; provenance is not inferred, and models resolve locally without downloads. The output directory must be outside both the repository and the selected installation. `summary.json` contains aggregate results. `occurrences.jsonl` contains installation paths and transcripts, is local-only, and must never be committed. Keep `--out` outside the repository and `--root`.

PowerShell examples:

```powershell
.venv\Scripts\python.exe scripts\validate_installation.py --root <original installation> --out <local output folder> --tools-root <tools root> --models-root <models root>
.venv\Scripts\python.exe scripts\validate_installation.py --root <original installation> --out <local output folder> --tools-root <tools root> --scan-only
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
