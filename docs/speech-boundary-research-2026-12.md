# Speech-boundary development research — 2026-12-19

**Status:** Aggregate-only development evidence; no qualification or adoption. Live qualification and task status are tracked in [#104](https://github.com/heaje/muteinous/issues/104) and [#124](https://github.com/heaje/muteinous/issues/124). [#120](https://github.com/heaje/muteinous/issues/120) closed not planned 2026-12-19; NeMo INT8 not adopted. This record changes no decision, model, or margin default.

**Dated note (2026-12-22):** The remaining #124 research is ended by the [end of censorship boundary research amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124). The maintainer accepted the fixed 80 ms start, 60 ms extra tail and 40 ms guard on this development evidence, with no pass mark and no further listening; this is not a formal qualification. No default, model, production behavior or margin changed. Statements in this file that #124 work is pending, open or planned are dated history.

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

## #104 limited-study closure (2026-12-21)

#104 closed completed on 2026-12-21 as a limited scope outcome, not qualification ([issue and aggregate comment](https://github.com/heaje/muteinous/issues/104#issuecomment-7920019021)). Descriptive listening used 32 English clips against a 60-clip target (28 slots could not be filled), a wav2vec2 aligner, and production cut settings 80/80 ms with an 8 ms cosine fade. ASR and reference-aligned target-selection modes were judged separately by one judge (the maintainer), not blinded (mode order concealed). Targets were selected separately per mode and unpaired; the same target occurred on 10 of 32 clips, so mode differences cannot be attributed to recognizer, aligner, or selection.

Counts out of 32 per mode: clean cut, ASR 10/32 and reference-aligned 21/32; any residue, 10/32 and 7/32; neighbor damage, 14/32 and 5/32. ASR-mode WER was 11/181 reference words. Timing was not assessed. There were no confidence intervals or significance tests. The duplicate check was incomplete (transcript text for only 48 of 300 prior held-out records); overlap with pilot/development/unresolved material is unknown. No non-English or non-speech clips were included, reviewer confirmation of the listening method was not obtained, and some supporting checks reported by reviewers were not independently re-verified. This was not a pass/fail decision and adopts no model, aligner, or margin policy; there is no production change. Repeating these headline figures in this repository is part of this reviewed docs change.

Still open: #188/#189 per-machine CPU throughput and peak memory (part of #123); #200 overlapping/multiple speakers; #201 unsupported-language and silence/non-speech false positives; coverage was not measured; broader human-reference qualification was not performed. No further re-run was decided. #120 is closed not planned; its NeMo gate and reviewer confirmation are historical. These limits do not qualify any policy.

## Predeclared design: neighbor-bounded tail development round (2026-12-21)

**Status:** Predeclared design; the run is recorded in the dated note below. This is development evidence, not qualification and not #104 held-out evidence. It takes effect on reviewed merge of this docs change; no listening may start before that. It changes no decision, model, margin default, or production behavior. Implementation is research-only harness code in [`benchmarks/speech_reference/`](../benchmarks/speech_reference/README.md#research-only-production-equivalent-renderer-opt-in), specifically [`listen_cuts.py`](../benchmarks/speech_reference/listen_cuts.py).

**Dated note (2026-12-22):** The round was run, and maintainer listening was completed on 2026-12-22. Its aggregates are held privately and are not published in this file. A later fresh-pool round was run the same day with published counts: [Result: fresh-pool bounded-cut round (2026-12-22)](#result-fresh-pool-bounded-cut-round-2026-12-22). No production, default, or margin change is in effect. On 2026-12-22 the maintainer recorded the neighbor-bounded tail rule as the design for #99, not implemented; see the [2026-12-22 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99).

### Question and interpretation

Does a bounded, neighbor-aware tail reduce end-of-word residue and damage to the following word compared with the production 80/80 cut? The ideal reference is complete muting of the target with no damage to neighboring words, with **no threshold**. The maintainer set no numeric pass/fail criteria and none is introduced. Results are plain counts: no p-values, confidence intervals, composite or pooled rates, and no pass/fail labels.

### Material and fixed arms

Use the 32 clips from the limited #104 study with all targets already selected in both modes, exactly those same targets; identical-target clips are not deduplicated. These clips and earlier judgments are exposed development material, not held-out, and cannot qualify any policy. The rule was chosen after the maintainer saw offline aggregate inspection of earlier judgments on these clips, so evaluation is in-sample for the rule. Confirmation requires a fresh, separately annotated and authorized pool and a separate decision. Private data stays private; nothing leaves the machine; no new inference or model download occurs; stored hypotheses are reused.

Each mode (ASR and reference-aligned) has two arms:

- **A:** unchanged production-censor-blocks 80/80.
- **B:** neighbor-bounded-tail, with X = 60 ms, g = 40 ms, head 80 ms, and 8 ms cosine fade through production `censor_blocks`.

The B rule is exact: the last word of a sequence gets tail `80 + X`; when the immediate next word is timed and valid with `next_start > target_end`, tail is `max(0, min(80 + X, next_start − g − target_end))`. Thus the tail shortens when the next word starts soon and extends up to `80 + X` when there is room. If the next word is untimed, invalid, touching, or overlapping, tail stays 80 ms; never skip past an untimed word. The target interval is never shortened. Production rendering handles clip-edge clamping and fade placement within available margin (D34–D39). X and g are fixed before listening and may not change in response to results; other values require a new dated amendment and round.

### Procedure and reporting

For each mode separately, run one concealed seeded session mixing A and B items in the existing interface (configuration shape: [interface usage](../benchmarks/speech_reference/interface-usage.md)). Prepare B with `listen_cuts.py prepare --paired-with <A dir> --cut-renderer neighbor-bounded-tail` on the same targets. Do not skip identical-cut B items: judge them like any other, giving a descriptive judge-consistency check. There is one judge (the maintainer), not blinded to the target word. Record independent residue answers (`none/start/end/both/most/unknown`) and neighbor-damage answers (`no/before/after/both/unknown`); no retest or repeat rating. Breaks are allowed; there is no data-dependent stopping. Per-arm aggregates use the existing `summarize`; paired A/B outcomes come from a private offline script over the two judgment sets by matched target, not part of the repository, with aggregate-count output only.

Report plain counts with denominators and unknown counts, separately for each mode and never pooled across modes:

- Per arm, clean-cut, residual-word, and neighbor-damage counts/rates with the existing known-answer denominators.
- The same by B rule class (final / shortened / extended / baseline-range) and by whether B's rendered cut differs from A's.
- Paired A/B outcome counts (both clean / A only / B only / neither; likewise residue-free and damage-free).
- Applied-tail distribution; zero-tail and sub-fade (<8 ms) tail counts.
- Number of items whose B cut equals A and agreement between the two judgments on those items.

### Limits, boundaries, and stops

One judge, not blinded to target, and previously heard items; this is in-sample, with small n per class. There are no timing-error distributions because there is no human timing reference. Damage to the preceding word via the head margin is recorded, but head rules are not tested. Repeated-word, multiword/phrase (#108), missing-neighbor-timing, and silence strata are not exercised (counts only). Adaptive caps, head-start tuning, and acoustic quiet-gap evidence were open #124 scope until that research ended on 2026-12-22 ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124)). Earlier development evidence in this file that wav2vec2 may report word starts late is a hypothesis for why g may need to exceed 40 ms, not a finding here. No claim extends to other aligners, games, or populations.

Publishing any aggregate from this round needs separate maintainer approval of exact wording and a separate reviewed docs change. No production/default/margin/aligner change, #99 implementation, or stored-timing change follows. A separate decision follows results: use a fresh pool, make a new amendment with different X/g, or stop. Stops are technical only: harness verification failure, hash/lineage mismatch, private-data leak, or unexpected render failure. Report stops; make no post-hoc exclusions.

## Predeclared design: fresh-pool confirmation of bounded cuts (2026-12-22)

**Status:** The initial design was recorded before the first sampling, annotation, or listening; the dated amendments below record subsequent changes. On 2026-12-22, the maintainer authorized private-data use and drawing a new sample from eligible installed-game roots for a round of about 100 English speech clips total, plus its annotation and listening. Merge of this note is not a precondition. If review changes the pool, sample, or cut rules after work has started, record that as a dated amendment and disclose it. No downloads or other external acquisition are authorized. Results are in [Result: fresh-pool bounded-cut round (2026-12-22)](#result-fresh-pool-bounded-cut-round-2026-12-22). No production/default/margin/model/aligner change, #99 implementation, or stored-timing change is authorized. Refs #124 only.

### Why and fixed arms

The tail round on the 32 limited-study clips was in-sample: its rule was chosen after aggregate inspection on those clips; one judge was not blinded to the target word; and no timing was assessed. Its aggregates are held privately and are not published here. A fresh, separately annotated and authorized pool is required for any confirmation. A head-side rule was not tested in that round; only the tail changed.

For ASR mode, the only judged mode (see the reduced-listening-load amendment), compare:

- **A:** production 80/80 (`production-censor-blocks`).
- **B:** neighbor-bounded-tail (head 80 ms, X = 60 ms, g = 40 ms).
- **C:** neighbor-bounded-head-tail (head rule Z = 60 ms, g = 40 ms; tail as B).

For C, head = 80 + Z for a first word; for a timed valid previous word, head = max(0, min(80 + Z, ts − g − pe)); for an untimed, invalid, touching, or overlapping previous word, head = 80 ms. Never skip an untimed word; the target is never shortened. The renderer refuses without an explicit guard. X, Z, and g are fixed before listening; other values require a new dated amendment.

### Pool, sample, and procedure

Draw from eligible installed-game roots under the protocol; the machine-screened additions are concentrated as stated in the machine speech screen amendment below. Exclude by path and content hash all retained inventories: the 300-clip used held-out pool, the 32 limited-study clips, annotated sessions, and 42-clip boundary-development material. Check normalized transcripts against the used #104 pool. The pilot and margin-development inventories are lost, so overlap with them is unmeasured; disclose this limitation and make no claim of proven independence from them. Counts are held privately.

The fixed target is about 100 English speech clips total, adjusted to eligible inventory yield. Report realized numbers and denominators. Record the seed, draw, and spare list before annotation. No result-dependent stopping; report technical stops without post-hoc exclusions.

The maintainer annotates transcripts and the speech classification required by the interface only, without marking reference word start/end times. Targets are selected automatically by seeded `listen_cuts.py prepare` from eligible words with at least 3 letters, using `--min-letters 3` and `--targets-per-clip 1`; the latter must be passed explicitly because its default is 2. For each mode prepared, arms B and C replay arm A's targets via `--paired-with`. Listening is listening-only; no reference timings are claimed. Use a concealed, seeded, mixed queue of A, B, and C for ASR mode, the only judged mode under the reduced-listening-load amendment; the interface supports three runs. The maintainer is the single judge, with the target word visible. Label results single-judge and target-visible. Include identical-cut items across arms and report a judge-consistency count. No retest.

### Amendment 2026-12-22: machine speech screen

The first unscreened seeded draw was annotated and yielded too few English speech clips. Before any cut preparation or listening, the maintainer approved a local machine speech screen using the already-installed Parakeet speech recognizer over unheard eligible candidates to choose which further clips are transcribed. Screen criteria and seed are fixed and recorded privately before screening. Machine transcripts are not shown to the annotator. Exclusions are unchanged. English clips from the first draw are kept and combined with the screened clips. No downloads.

Before the recognizer runs, candidates are filtered by source path and duration: path segments must look voice- or dialogue-like, other-language and music, sound-effect, or interface-like segments are rejected, and durations outside 0.3 to 30 seconds are rejected. The recognizer gate requires at least 2 recognized words of at least 3 letters; the per-root cap and duplicate-transcript removal also apply. The screen criteria were chosen after comparing them against already-labelled clips, so the estimated precision of the screen is optimistic. The screened clips came from only two installed-game roots, because only those had candidates passing the path rule. The screened sample is therefore concentrated, and results must not be read as representative across games, including for the combined set that also contains the English clips kept from the first draw.

The screen uses Parakeet, which is also the recognizer evaluated in ASR mode. The sample therefore favors speech Parakeet can recognize and does not represent all game speech. This limitation applies equally to all arms within a matched target.

### Amendment 2026-12-22: reduced listening load

After listening to a small part of the ASR-mode queue, and before any answers were examined or summarized, the maintainer reduced the round because the full listening load was excessive. Only ASR mode is judged. Reference-aligned mode is prepared but not judged, so no result exists for it. ASR mode is limited to 50 targets, each judged under all three arms (A, B, and C). The 50 are every target already started, plus further targets taken in the existing seeded queue order, chosen without reference to any answer. Completed judgments are kept. Arms and rule values are unchanged.

Consequences: counts are smaller, especially for rare cases such as start-of-word leftovers and neighbor-bounded classes, so some per-class counts may be very small or zero. No conclusion is possible for reference-aligned mode.

### Descriptive reporting and limits

Report plain counts only: no thresholds, p-values, confidence intervals, pooled or composite rates, or pass/fail labels. For ASR mode, per arm report removed/residue (none/beginning/end/both/most/unknown), neighbor damage (no/before/after/both/unknown), and skipped/uncertain. Include matched-target A/B, A/C, and B/C outcome tables split by identical/differing cut; results by rule class (tail class and head class); applied head/tail millisecond distributions; and equal-cut consistency. Report strata separately: final words, first words, multiword/phrase (if any), repeated words, and untimed/invalid neighbors. Silence is not a target word; exclude it with disclosure. These are descriptive only and cannot qualify a policy; a production-default change is a separate maintainer decision.

Limits: one judge, target-visible; installed-game material only; aligner/model conditional; unmeasured overlap with lost inventories; sample size not powered; rare classes may be small; no timing accuracy.

Private audio, transcripts, and per-line marks stay local. Publishing any aggregate needs separate maintainer approval of exact sanitized wording and a separate reviewed docs change.

## Result: fresh-pool bounded-cut round (2026-12-22)

**Status:** Descriptive aggregate counts only. This is not a qualification, and no production, default, margin, model, or aligner change is in effect or authorized. The maintainer approved publishing these counts on 2026-12-22; the design section also requires a reviewed docs change, so this takes effect on reviewed merge.

**Scope:** ASR mode only, under the [reduced-listening-load amendment](#amendment-2026-12-22-reduced-listening-load). 50 targets, each heard with all three arms: A production 80/80, B neighbor-bounded-tail, and C neighbor-bounded-head-tail; 150 judgments. One judge (the maintainer) with the target word visible. Reference-aligned mode was not judged.

**Counts** (out of 50 targets):

| Outcome | A: production 80/80 | B: neighbor-bounded-tail | C: neighbor-bounded-head-tail |
| --- | ---: | ---: | ---: |
| Target fully removed | 31 | 37 | 33 |
| Residue at the end (end or both ends) | 12 | 7 | 6 |
| Residue at the start (beginning or both ends) | 10 | 8 | 11 |
| No neighbor damage | 46 | 45 | 48 |
| Fully removed and no neighbor damage | 27 | 32 | 31 |

A target with residue at both ends counts in both residue rows.

**Matched observations:**

- From A to B, no target went from residue-free to having residue. Five targets whose cut differs went from residue to residue-free.
- In C, the start margin was shortened below 80 ms for 24 targets, and only 13 of those were residue-free.
- When two arms produced identical audio for a target, the answers differed in 4 of 23 such pairs, so differences of a few targets between arms are not meaningful.

**Limits:** One judge, target word visible. 50 targets, drawn mostly from clips screened by the same recognizer used in ASR mode and concentrated in two installed-game roots; installed-game material only. No timing accuracy was assessed. The pilot and margin-development inventories were lost, so their overlap with this sample is unmeasured. ASR hypotheses used sherpa-onnx 2.0.4 (the earlier #104 provisional run recorded 2.0.3); all three arms share the same hypotheses. Descriptive only: not a qualification, with no thresholds or significance tests.

**Maintainer conclusion** (the maintainer's judgment, not a study result): no further listening rounds of this kind are planned, and current quality is considered good enough. Reading the counts: the tail rule was favorable or neutral in this round; the start rule as designed did not help. On 2026-12-22 the maintainer decided that the future censoring step (#99) will use the tail rule. That design decision is recorded in the [2026-12-22 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99); it is not implemented, and no production, default or margin change is in effect.
