# Vorbis lossy round-trip evidence

Status: active for synthetic stereo/44.1-kHz feasibility only.
Last verified: 2026-11-25 (reported locked Windows run and independent reviewer reruns).
Related: [#20](https://github.com/heaje/muteinous/issues/20), [#64](https://github.com/heaje/muteinous/issues/64).
Retire/promote when: a production native adapter incorporates these lessons with independent compatibility evidence.

## Finding and limitations

Identity re-encoding with the tested FFmpeg/libvorbis build is measurably lossy (33.020 dB SNR; max error 0.01706610) even with nominal bitrate, comments and frame count preserved. Codec ringing can leak into requested silence; historical unpadded peaks exceeded the specimen's 0.0005 limit. A 224-frame pad (about 5.1 ms per side), clamped to each segment, worked for the tested signal/build; it is not a universal margin. Refuse if segment-bounded padding cannot silence the requested range. Do not widen into another segment. Container final granule alone does not prove decoded length.

Validate actual requested-range peak, outside/guard SNR and maximum error, metadata and independently decoded frame count. Four synthetic edited assets passed the full-precision FFmpeg limits and separate SoX/Xiph decoder checks; SoX reported 16-bit precision even with float output, so its zero result is not exact float silence. Thresholds (guard 18 dB/0.05, outside 24 dB/0.08) are specimen-specific, tolerate some global gain, and do not prove perceptual transparency. Historical padding sweep/negative-control measurements are author-reported, not all reproducible from retained artifacts. No unaffected encoded-byte, game-bank/loader or production compatibility guarantee.

## Evidence and next use

Pinned [experiment README](https://github.com/heaje/muteinous/blob/ccaf315096509037e3784f1d73dca0d25841fdda/experiments/native_ogg/README.md), [historical verification handoff](https://github.com/heaje/muteinous/blob/ccaf315096509037e3784f1d73dca0d25841fdda/.agents/handoffs/issue-20.md), and [full pre-consolidation finding](https://github.com/heaje/muteinous/blob/ad312a045fa74b551c2124dd827d11b494a1812f/.agents/findings/vorbis-lossy-roundtrip.md) preserve parser bounds, test scope, environment, reproduction commands, calibration, decoder independence/linkage and licensing caveats. Native Linux/macOS Ogg reproduction remains open; #20 is branch-only feasibility, not a dependency selection.

Under the [fidelity amendment](../../docs/architecture/decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity), prefer unchanged encoded content, selective reconstruction or verified compatible lossless alternatives. If lossy encoding is necessary, minimize scope and calibrate guard/padding and refusal gates for the actual codec/profile and upstream margin/fade policy. Loader and installation acceptance remain separate.
