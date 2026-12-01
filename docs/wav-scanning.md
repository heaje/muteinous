# Native standalone PCM WAV format — Issue #79

This format slice follows the [approved Issue #79 amendment](architecture/decisions.md#amendment-2026-11-30-standalone-pcm-wav-as-the-next-native-audio-format). The [installation scanning guide](scanning.md) describes the scheduled scan, provisional namespace and results.

## Supported native structure

- Little-endian RIFF/WAVE only. The RIFF size plus its eight-byte header must equal the source size exactly.
- Walk chunks in file order, including the one-byte pad after odd-sized chunks. An odd-sized final chunk may end at the source boundary without its pad byte; every odd-sized non-final chunk requires its pad. Unknown chunks are skipped. There must be one `fmt ` chunk before one `data` chunk; duplicate `fmt ` or `data` chunks and missing `data` are malformed.
- Plain PCM (`WAVE_FORMAT_PCM`, tag 1) has a 16-byte `fmt ` body, or an 18-byte body whose extension-size field is zero. WAVE_FORMAT_EXTENSIBLE (tag `0xFFFE`) has a 40-byte body, a 22-byte extension, and the PCM subformat GUID.
- Integer PCM bit depths are 8, 16, 24 and 32, represented as unsigned 8-bit or signed 16/24/32-bit samples. At most 32 channels are supported. Extensible valid bits must equal container bits. A nonzero extensible channel mask must use only supported bits and have one bit per channel; plain PCM reports channel mask 0 (unspecified).
- Channel count and sample rate must be nonzero. Block alignment must equal channels times bytes per sample, and byte rate must equal sample rate times block alignment. Data is frame-aligned, except that an even data size exactly one byte greater than an odd-sized whole-frame payload is accepted when its final byte is zero; that byte is padding, not decoded audio. Zero-frame data is valid.
- Loop metadata is `None`. Native encoding is `wav-pcm-u8`, `wav-pcm-s16le`, `wav-pcm-s24le`, or `wav-pcm-s32le` for plain PCM, and `wav-extensible-pcm-` followed by the same representation label for extensible PCM.

Unsupported cases include big-endian RIFX, RF64, non-integer-PCM encodings (including IEEE float), unsupported extensible subformats, valid bits differing from container bits, unsupported channel masks, more than 32 channels, and other PCM bit depths. Invalid signatures/forms, inconsistent RIFF or chunk extents, truncated structures or required padding, invalid chunk ordering/counts, malformed `fmt ` sizes/extensions, zero channels or sample rate, inconsistent rate/alignment fields and data sizes that are not frame-aligned or the accepted padding form are malformed. These rejections do not claim that other layouts are invalid WAV.

## Producer padding variants

A read-only real-installation header census observed two padding layouts accepted by this reader: (a) an odd-sized chunk at end of source omits its final pad byte, while the RIFF size still matches the source; (b) the even `data` size includes one zero byte after an odd-sized whole-frame payload. In both cases, all source bytes are observed once in file order and decoded samples pass through unchanged. A later rebuild would need to reproduce the source's padding layout; reconstruction is outside this slice.

Reading is sequential: unknown chunks are skipped in 64 KiB windows and each data read is bounded to at most `BLOCK_FRAMES` frames. Every byte is observed exactly once in file order for the existing BLAKE3 fingerprint. The reader does not seek, buffer the whole file or create temporary files; native PCM bytes pass through unchanged.

This reader is distinct from the lossless scratch backend in [`src/muteinous/core/audio/wav.py`](../src/muteinous/core/audio/wav.py).

## Verification

Synthetic tests: [WAV reader unit tests](../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py), [installation scan integration tests](../tests/integration/plugins/video_games/scanning/test_scan.py) and [speech-job integration tests](../tests/integration/plugins/video_games/scanning/test_speech.py). They cover supported byte-level representations, malformed and unsupported structures, bounded reads, source observation, scan identity/read-only behavior and speech-job flow.

## Real-installation validation procedure

[`scripts/validate_installation.py`](../scripts/validate_installation.py) accepts required `--root` and `--out`, optional `--models-root`, `--scan-only`, `--threads` (default 4) and `--label`. It is read-only and offline: the caller confirms that the original installation is unmodified; provenance is not inferred, and models resolve locally without downloads. The output directory must be outside both the repository and the selected installation. `summary.json` contains aggregate results. `occurrences.jsonl` contains installation paths and transcripts, is local-only, and must never be committed. Keep `--out` outside the repository and `--root`.

PowerShell examples:

```powershell
.venv\Scripts\python.exe scripts\validate_installation.py --root <original installation> --out <local output folder> --models-root <models root>
.venv\Scripts\python.exe scripts\validate_installation.py --root <original installation> --out <local output folder> --scan-only
```

Real-installation evidence: pending; see Issue #79.

Synthetic and real scans do not establish loader acceptance, edit safety or release acceptance. Real WAV producer variants beyond the tested ones are unverified.
