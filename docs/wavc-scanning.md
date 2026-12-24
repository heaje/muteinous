# WAVC / Interplay ACM scanning — Issue #228

The [installation scanning guide](scanning.md) describes the bounded read-only scan contract. The WAVC reader handles a WAVC wrapper around an Interplay ACM bitstream; raw ACM without the wrapper is not supported. It returns signed 16-bit mono or stereo PCM with native encoding `wavc-acm`.

## Supported structure and refusals

The wrapper and ACM headers must agree on channel count and sample rate, and the wrapped lengths, bit depth, version and offset must be valid. The sample count must match the decoded stream and align to complete channel frames. The reader refuses zero channels or rate, more than two channels, empty streams, oversized blocks, invalid filler codes, truncation, unused trailing bytes and inconsistent lengths. A single zero byte is supplied at the end of the bitstream, as required by the decoder; a stream that needs more is truncated.

The header fields agreed in the installed files checked. This limited observation does not settle which header is authoritative generally. Raw ACM, Ogg Vorbis and Opus are not decoded by this reader; Ogg Vorbis and Opus are recognized and reported unsupported.

## Verification

Synthetic fixtures check format behavior, refusal cases and bounded scanning. Installed files were decoded to check completeness and plausibility. Results were not compared sample by sample with a reference decoder; decoder equivalence is therefore unverified.

The ACM bitstream decoder is derived from [libacm](https://github.com/markokr/libacm) under the ISC license; see the [licensing inventory](licensing-inventory.md).
