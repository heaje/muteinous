# Ogg and WAVC scanning — Issue #228

This format slice follows the [Issue #228 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-use-the-published-pyav-wheel-for-ogg-and-wavc-228). The [installation scanning guide](scanning.md) describes the bounded, read-only scan contract.

## Supported formats

Audio is identified by content first and suffix second. The WAVC reader validates the 28-byte wrapper and ACM header, including matching fields and lengths, and accepts mono or stereo. PyAV's `av` 19.1.0 decodes ACM in process to 16-bit PCM, whose output length must match the header. One zero byte followed by `0xFF` filler is appended for the decoder; most real files decode, while truncated data is refused. Raw ACM is described in the [Infinity Engine reading guide](infinity-engine-reading.md); the limitations below still apply.

The Ogg reader checks every page, including CRC, sequence, single-stream structure, first/last-page flags and exact end-of-file. PyAV decodes Vorbis or Opus packets in process to mono or stereo 32-bit float PCM. Output length is the final granule, minus Opus pre-skip. An excess shorter than one packet is trimmed; short output is refused. Chained or multiplexed streams and other codecs are unsupported.

These readers do not use FFmpeg's file readers, which lose or mistrim the end of some files.

## Limits and verification

ACM has no checksum, so corrupted data can still decode to the expected length. If wrapper lengths are rewritten to match, a payload shortened by a few bytes can pass with incorrect final samples. FFmpeg may misdecode an ACM block when its compressed byte size exceeds its value count. Decoding is in process: a native decoder crash ends the application and job queue, and the job cannot catch it. Originals are read only, and results publish only when a job finishes.

Ogg files whose final-page granule claims more samples than their packets decode to are refused; FFmpeg's experimental native Vorbis encoder can produce such files. The reader assumes the stream starts at sample position zero. If it instead requests start trimming, the reader applies that trim at the end (less than one packet), shifting timing by that amount.

Synthetic fixtures verify the readers. WAVC output was compared with an earlier project decoder on installed files. Ogg output was compared sample for sample with FFmpeg's own Ogg reader when that reader produced the expected length; this is not an independent-decoder comparison.
