# AST PCM round-trip and loop metadata

Status: resolved for the narrow synthetic profile; production reconstruction and arbitrary variants remain unverified.
Last verified: 2026-11-28 (reported locked Windows and native hosted reruns).
Related: [#20](https://github.com/heaje/muteinous/issues/20), D05–D08, [PR #61](https://github.com/heaje/muteinous/pull/61).
Retire/promote when: a production native reconstruction adapter incorporates the findings and has independent evidence.

## Finding and limitations

Canonical synthetic AST (32 kHz stereo PCM16, 8,192 frames, four 2,048-frame blocks, loops 1,024–6,144) preserves unaffected native bytes and decoded samples exactly using shared PCM editing and strict native validation. Independently decoded with vgmstream r2168 (separate AST parser/layout/PCM path); run 2 reconfirmed the result on native hosted Windows/Linux/macOS. The two edited assets preserved 31,736 and 32,448 of 32,960 bytes outside edited sample positions. Grouped reconstruction and atomic refusal/cleanup were demonstrated for this profile.

FFmpeg's AST loop options use integer milliseconds; arbitrary native frame positions may not be representable. AST lacks an explicit speaker mask. A header-only AST can decode successfully to zero bytes in FFmpeg; native structural preparation rejects it first. Neither decoder success nor the current production read-only AST reader proves arbitrary format support, bounded production reconstruction, loader compatibility or installation safety. vgmstream notice-level review is not per-binary redistribution clearance.

## Evidence and next use

Use the pinned [experiment README](https://github.com/heaje/muteinous/blob/ccaf315096509037e3784f1d73dca0d25841fdda/experiments/native_ast/README.md), [historical verification handoff](https://github.com/heaje/muteinous/blob/ccaf315096509037e3784f1d73dca0d25841fdda/.agents/handoffs/issue-20.md), [PR #61](https://github.com/heaje/muteinous/pull/61) and [full pre-consolidation finding](https://github.com/heaje/muteinous/blob/ad312a045fa74b551c2124dd827d11b494a1812f/.agents/findings/ast-pcm-roundtrip.md) for exact commands, reviewed revision, evidence provenance, binary hashes and limits. Run 1 had a macOS dependency failure; run 2 succeeded. Keep experiment outside main/distribution; see [deferred verification](../current-state.md#deferred-verification).

Prefer preservation of unaffected encoded bytes under the [fidelity amendment](../../docs/architecture/decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity). Production adapters need separate format/engine, resource, licensing and loader/install evidence.
