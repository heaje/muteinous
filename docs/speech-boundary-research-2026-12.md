# Speech-boundary development research — 2026-12-19

**Status:** Aggregate-only development evidence; no qualification or adoption. Live qualification and task status are tracked in [#104](https://github.com/heaje/muteinous/issues/104) and [#124](https://github.com/heaje/muteinous/issues/124). [#120](https://github.com/heaje/muteinous/issues/120) closed not planned 2026-12-19; NeMo INT8 not adopted. This record changes no decision, model, or margin default.

This evidence was collected on a private sample and is limited to the conditions below. It is not #104 held-out evidence: no tuning was performed on the #104 held-out pool. The sample's source material and all item-level data remain private.

## Method and limits

On language-screened English clips, the maintainer corrected model-proposed word boundaries in the PR #190 assisted-diagnostic mode with aligner identity concealed. The first round covered 12 clips and 111 words; the second covered 30 clips and 253 words (42 clips, 364 words pooled). Clips the maintainer judged non-English were excluded from all reported counts and measurements. This is development evidence, not qualification. There was one annotator/judge, the maintainer; the language screen was model-based followed by maintainer review. The listening targets were words at least 150 ms long with neighbors, easier than #104 targets.

## Boundary accuracy and correction evidence

Against the corrected boundaries:

| Aligner / method | Word starts | Word ends / other result |
| --- | --- | --- |
| wav2vec2 base INT8, raw | Median about 69 ms late; leave-one-clip-out fold medians ranged 69–71 ms | Median about 11 ms early |
| NeMo INT8, raw | About 74 ms late | About 90 ms early; typical end error 74–91 ms |
| Montreal Forced Aligner 3.4.5, English ARPA model, raw | About 22 ms late; about 74% within 50 ms | About 13 ms late; about 70% within 50 ms |

For comparison, wav2vec2 raw had about 28% of starts and 68% of ends within 50 ms. MFA had the best raw accuracy in this sample. Between-clip variation explained under 10% of start error. Error varied by word: vowel-initial words needed about a 99 ms earlier shift versus about 50 ms for stop-initial words. The final word in a clip ended about 116 ms later than the aligner's placement.

A fixed offset fitted on the first round (12 clips) and applied unchanged to the 30 later clips reduced wav2vec2 median start error from 71 ms to 4 ms; this fixed-offset result is out-of-sample across rounds. Word-aware corrections using first/last sound class, position, and gaps raised the 50 ms tolerance-based muting-pass rate from about 61% to about 73% under leave-one-clip-out evaluation, cross-validated within the pooled development sample. The learning curve flattened after roughly 15 clips; gaining about three further percentage points was estimated to require 80–100 clips. The 70/10 ms margin choice used for the listening comparison was selected from this same development sample (in-sample). These results do not qualify a correction policy. Ensembling wav2vec2 with NeMo or MFA provided no gain over wav2vec2 plus offsets.

MMS_FA (CC-BY-NC), WhisperX alignment, larger wav2vec2/HuBERT/WavLM CTC models, a phoneme CTC model, and Parakeet-derived timestamps were screened on an earlier mixed-language sample. None was clearly better than wav2vec2 base, and these candidates were not re-evaluated on the English-only sample. ASR-verified closed-loop cut widening did not help on the exploratory mixed-language sample.

## Margins and listening

An offline neighbor-overlap metric strongly preferred 70 ms before / 10 ms after to the project's provisional 80/80 ms margins: about 61% versus 22% of words were within 50 ms tolerance. Concealed paired listening on the same 40 words did not support that ranking:

| Measure | 80/80 ms | 70/10 ms |
| --- | ---: | ---: |
| Cuts with no target audio left | 90% | 80% |
| Clean cuts (no target residue or neighbor damage) | 87.5% | 80% |
| Neighbor damage | 1/40 | 0/40 |

Paired exact McNemar p = 0.375; four words were better with 80/80 and one with 70/10. Residue under 70/10 was mostly at the word end (7 of 8). The offline neighbor-overlap metric is not a reliable proxy for audible neighbor damage.

On the same 40 words and with 80/80 margins, NeMo INT8 cuts had no target audio left in 47.5% and were clean in 40%, versus 87.5% clean for wav2vec2. In paired outcomes, 19 were clean only for wav2vec2 and none only for NeMo (exact McNemar p about 4×10⁻⁶); NeMo residue was mostly at the word end.

The 2026-12 #104 held-out listening, cut with 0 ms margins, did not meet the frozen criteria for NeMo (clean about 9% vs about 22% for wav2vec2). These rates therefore describe raw aligner spans, not margin-cut output. The development listening results do not replace or qualify #104.

## Third listening result: wav2vec2 with 80/140 ms margins (2026-12-19)

A separate later development session used one judge, who had already heard the target words. It listened to wav2vec2 cuts of the same 40 words with 80 ms before and 140 ms after margins and compared them with the 80/80 cuts above.

| Measure | 80/80 ms | 80/140 ms |
| --- | ---: | ---: |
| Cuts with no target audio left | 90% | 97.5% (39/40) |
| No neighbor damage | 97.5% (39/40) | 50% (20/40) |
| Clean cuts | 87.5% | 47.5% (19/40) |

On the same words, 18 cuts were clean only at 80/80, 2 only at 80/140, 17 at both, and 3 at neither (exact McNemar p about 4e-4, favoring 80/80). Target audio remained in 1 cut at 80/140 versus 4 at 80/80; with so few cases this difference is not significant. Of the 17 cuts with known neighbor damage at 80/140, 15 were damaged on the "after" side (3 cuts had unknown damage). All 15 were words whose tail reached the next word's human-marked start; at 140 ms, 34 of 40 targets overlap that start.

The 80/80 default therefore remains the best-tested setting. No margin was changed, #124 defaults are unchanged, and no decision changed. This is one judge in a development session, not qualification and not #104 held-out evidence.

## Status implications and boundaries

- #120 closed not planned 2026-12-19; NeMo INT8 not adopted. The 2026-12 [#104](https://github.com/heaje/muteinous/issues/104) held-out listening did not meet the frozen criteria for NeMo. This development evidence with margins also favors wav2vec2. No model is adopted.
- #124 margin defaults are unchanged. The provisional 80/80 default left no target audio in 90% and caused neighbor damage in 2.5% of development cuts; the remaining weakness is end-of-word residue. No margin numbers or models are adopted.
- The 2026-12-19 wav2vec2 80/140 ms listening result left the 80/80 default as the best-tested setting: target audio remained in fewer cuts (1 versus 4), but neighbor damage rose to 50% of cuts, mostly from tails reaching the next word's start. No margin is changed.
- Qualification under the final margin policy requires a fresh pool, not the used held-out pool.
- Limits include one annotator/judge, 42 clips, easier listening targets than #104, cross-validated word-aware corrections within this pooled development sample, and model-based language screening plus maintainer review. The fixed-offset result was out-of-sample across rounds, while the 70/10 ms margin choice was in-sample. None of these measurements establishes general accuracy, qualification, or a production policy.

The assisted-diagnostic boundary-correction mode is described in [the reference-interface usage guide](../benchmarks/speech_reference/interface-usage.md); implementation is in [PR #190](https://github.com/heaje/muteinous/pull/190). See the [qualification protocol](speech-qualification-protocol.md), [aligner adoption plan](aligner-adoption-proposal.md), and the live issues above for their respective scope and gates.
