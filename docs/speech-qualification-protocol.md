# Human-reference speech qualification — Issue #104

**Status: criteria freeze recorded below; see [#104](https://github.com/heaje/muteinous/issues/104) for live qualification status. The 2026-12-19 speech-boundary development evidence is aggregate-only, not #104 held-out evidence or qualification ([record](speech-boundary-research-2026-12.md)). The #162 interface was accepted in [PR #166](https://github.com/heaje/muteinous/pull/166), and #162 closed 2026-12-18 after CI remediation in [PR #181](https://github.com/heaje/muteinous/pull/181) and maintainer acceptance of the independent-review coverage limit ([closure](https://github.com/heaje/muteinous/issues/162#issuecomment-7831163369)). Acceptance is not qualification.**

> **Amendment (2026-12-19), effective from merge of [PR #195](https://github.com/heaje/muteinous/pull/195):** upon that merge, the fresh #104 wav2vec2 listening study uses a descriptive single-arm design with no pass/fail gates. Upon that merge it governs over conflicting frozen text for that study only; before the merge the frozen rules remain in effect. See [Amendment (2026-12-19)](#amendment-2026-12-19-descriptive-single-arm-listening-design). The 2026-12-17 freeze below is preserved as history and is not deleted or rewritten. No held-out selection or inference may begin until that merge and every precondition in section 7 is met.

> **Amendment (2026-12-20), effective only from the reviewed merge of its docs change:** upon that merge, and for the 2026-12-19 single-arm study only, it supersedes two pilot rules of the 2026-12-19 amendment (the pilot-inventory hard stop and guaranteed pilot disjointness) and records a limitation on pilot overlap. The maintainer reported that the pilot exclusion inventory is lost, so pilot overlap is possible and not ruled out. See [Amendment (2026-12-20)](#amendment-2026-12-20-pilot-inventory-limit). Until that merge, the 2026-12-19 and frozen texts govern unchanged. Disjointness from the used held-out pool and the boundary/margin development material, the English-only screen, and every other precondition remain required. **Conditional note (2026-12-20 boundary-margin amendment, effective only on its reviewed merge):** upon that merge, the boundary/margin development material disjointness in this sentence is limited for the 2026-12-19 single-arm study as that amendment states; before that merge it remains required in full. The used held-out pool disjointness and the other preconditions are unchanged.

> **Amendment (2026-12-20), boundary-margin inventory limit, effective only from the reviewed merge of its docs change:** upon that merge, and for the 2026-12-19 single-arm study only, it supersedes the boundary-development and margin-development inventory stop and disjointness requirements of the 2026-12-19 amendment and, where applicable, the matching frozen text, limits the normalized-transcript comparison for the pilot clips and that material as their missing inventories require, and records limitations on overlap and transcript comparison. On 2026-12-20 the requester reported that those inventories are unavailable. See [Amendment (2026-12-20): boundary-margin inventory limit](#amendment-2026-12-20-boundary-margin-inventory-limit). Until that merge, the 2026-12-19 and frozen texts govern unchanged. The used #104 held-out pool exclusion, the English-only screen, and every other precondition remain required.

> **Amendment (2026-12-20), unresolved-provenance validation outputs, effective only from the reviewed merge of its docs change:** upon that merge, and for the 2026-12-19 single-arm study only, it supersedes the listed stops, path-and-hash exclusion, normalized-transcript, disjointness and section 7 item 4 texts, only for previously exposed #104 validation outputs that lack an established source mapping. It does not limit the used #104 held-out pool requirements. See [Amendment (2026-12-20): unresolved-provenance validation outputs](#amendment-2026-12-20-unresolved-provenance-validation-outputs).

> **Amendment (2026-12-20), unsupported-file discovery, effective only from the reviewed merge of its docs change:** upon that merge, and for the 2026-12-19 single-arm study only, it clarifies how known unsupported-format files and reader-unclassifiable or invalid files found during root discovery and inventory probing are omitted without a technical stop, while an unsupported or unknown PCM format reaching screening or later study remains a technical stop. It takes explicit precedence over the Stops bullet only as stated there. See [Amendment (2026-12-20): unsupported-file discovery](#amendment-2026-12-20-unsupported-file-discovery). Until that merge, the 2026-12-19 and frozen texts, including the Stops bullet, govern unchanged.

## Purpose and scope

This protocol specifies a human-reference assessment of natural-speech recognition, word timing, and analysis coverage. It is a design, not evidence or a claim of qualification. It does not establish production readiness, censorship quality, multilingual support, or adoption of another aligner.

SAPI/synthetic fixtures from [`scripts/qualify_speech.py`](../scripts/qualify_speech.py), an earlier synthetic listening check, and marks in the [aligner evaluation](aligner-replacement-evaluation.md) are **not human reference**. Completing this work was required by #120's NeMo adoption gate (120-D03 C), but does not itself approve adoption or implementation. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](speech-boundary-research-2026-12.md)). #124 remains the owner of censorship-boundary margins, caps, and edit policy; this protocol's listening stage evaluates cut usability without taking over those decisions. #105 provenance/runtime work and #82 throughput work are not taken over.

## Corpus and authorization

The maintainer's 2026-12-17 standing authorization covers local qualification runs using privately recorded voice lines from installed games. Record privately; never name titles publicly. No audio downloads or external data access are authorized by this protocol.

**Dated note (2026-12-19; not part of the 2026-12-17 text above):** the maintainer's 2026-12-19 #104 direction authorizes audio from any installed game for #104 study work. It is not a new general authorization and does not authorize publication. The amendment's Games bullet applies it to the study; the amendment takes effect on merge of [PR #195](https://github.com/heaje/muteinous/pull/195).

An optional open-corpus candidate is AlignBench from the [FuseAlign preprint](https://arxiv.org/abs/2609.33650), described in the paper as CC BY 4.0 and using audio from People's Speech, VoxPopuli, and AMI. The paper's Appendix E.1 lists 73 clips (0.83 h, median 53 s) from People's Speech (CC BY only), VoxPopuli (CC0), and AMI (CC BY 4.0); the audio is not relicensed. The paper says “We will release,” but no actual release was found, so availability and terms remain unverified; it must not be used until verified and authorized. TED-LIUM 3 is rejected (CC BY-NC-ND; segment-level only). LibriSpeech and MLS are recognition-only and do not supply the required word-boundary reference.

Use seeded stratified sampling across:

| Stratum | Scope |
| --- | --- |
| Clean single speaker | Ordinary clear speech |
| Short barks | Under 1 second |
| Long lines | Varied longer speech |
| Proper names | Names and unusual vocabulary |
| Vocal effort | Whispering and shouting |
| Overlap/crowd | Concurrent or group speech |
| Multiple speakers | More than one distinct speaker |
| Sound under speech | Speech with effects/music/noise underneath |
| Unsupported language | Speech outside supported English |
| Non-speech/silence | Vocal and non-vocal non-speech, plus silence |
| Over 120 seconds | Not assessed; retain as an explicit coverage category, not a scored recognizer sample |

Use multiple authorized games, with opaque roots representing games and balanced root allocation where possible. Assess game-level representation and folder/duration coverage privately; consider varied characters, pitch, accents, delivery, recording/compression, background sounds, and target word length/position. The sampler has no quotas of its own; clip allocation and numerical gates are specified in the criteria freeze below. The sampler stratifies by root, folder and duration, so content strata require annotation and private coverage review; it cannot guarantee their coverage. Check coverage per stratum after annotation; meeting a minimum may require targeted resampling or a schema extension, and must be resolved before the held-out set.

Pilot and held-out sets must be disjoint by content hash and source path. The held-out set must never be inspected against model output before criteria are frozen. **Dated note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, for the 2026-12-19 single-arm study, the pilot-disjointness requirement in this paragraph is limited as that amendment states. Before that merge, the frozen pilot-disjointness requirement remains in force. Disjointness from the used held-out pool is unchanged either way. For the boundary/margin development material, the [2026-12-20 boundary-margin amendment](#amendment-2026-12-20-boundary-margin-inventory-limit) governs upon its merge; before that merge this requirement applies in full. **Dated note (2026-12-20; effective only on the reviewed merge of the [unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs)):** upon that merge, for the 2026-12-19 study, this disjointness requirement does not apply to unresolved outputs as that amendment defines them. It applies in full to every other material and to the used held-out pool, and before that merge it applies in full to all material.

### Held-out design preferences (recorded 2026-12-11)

The maintainer's recorded preferences are about 60 English clips and about 140 clips total, with English clips selected by source root and a slice of non-speech and unsupported-language clips. Recognition and coverage gates should be expressed as “no worse than the current setup,” comparing today's pipeline with the candidate on the same held-out clips; the runner supports selecting the NeMo CTC INT8 candidate, but as of 2026-12-17 this support was unverified on real models. Listening should cover both model-recognized and reference-aligned modes. A sensitivity WER including English speech the gate skipped, returned silent, or failed was also recorded as a preference; its frozen definition is below. One judge is preferred; #162 requires seeded mixed ordering concealing model identity. This is not a fully blinded timing experiment; #120 reviewer confirmation was outstanding as of 2026-12-17. The frozen comparative gates and metric rules are in the [criteria freeze](#criteria-freeze-maintainer-approved-plan-2026-12-17). The maintainer's 2026-12-17 standing authorization covers qualification runs using audio from installed games; publication still requires separate approval. Pilot clips are not reused. **Dated note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, for the 2026-12-19 study, the sentence "Pilot clips are not reused" is superseded to the extent it conflicts with the pilot rules in that amendment, which permit pilot overlap as an unmeasured, disclosed limitation. Before that merge it stands as written.

## Criteria freeze (maintainer-approved plan, 2026-12-17)

The maintainer approved this plan in chat on 2026-12-17. This freeze is in effect from the revision that introduced this section; amend it only through a dated, reviewed change. As of 2026-12-17, no held-out model output had been inspected; later status lives in [#104](https://github.com/heaje/muteinous/issues/104) and the [evidence record](verification-evidence.md#issue-104).

> **Note (2026-12-19):** the gates and rules in this freeze are superseded for the fresh single-arm listening study by the [2026-12-19 amendment](#amendment-2026-12-19-descriptive-single-arm-listening-design) upon its merge in [PR #195](https://github.com/heaje/muteinous/pull/195). Before that merge, this freeze remains in effect, and it is also the record of the 2026-12-17 plan.
>
> **Note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, for the 2026-12-19 study, the pilot-disjointness requirement in this freeze is limited as that amendment states; before that merge it remains in force. The other frozen rules are not changed by that amendment.

- Use approximately 60 English clips and approximately 140 clips total, including non-speech/silence and unsupported-language examples. Use all eligible separately authorized game roots available, with a minimum of 3; distribute clips across roots as evenly as possible. If fewer than 3 eligible roots are available, stop and ask the maintainer. Stratify where available and report unrepresented strata; do not claim coverage for them.
- Keep pilot and held-out sets disjoint by both content hash and source path; burned pilot clips are not reused. **Dated note (2026-12-20; effective only on the reviewed merge of the [unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs)):** upon that merge, for the 2026-12-19 study, this disjointness requirement does not apply to unresolved outputs as that amendment defines them; it applies in full to every other material, including the used held-out pool. Before that merge it applies in full.
- Compare the current setup and candidate on the same held-out clips and annotations. Use the same Parakeet recognizer in both arms: this comparison changes alignment/listening only, not the recognizer. For recognition, report headline WER, sensitivity WER, and exact-line rate; for coverage, report English recognition and assessment-kind coverage; and for listening, compare clean-cut rate in both model-recognized-transcript and reference-transcript-alignment modes. The candidate must be no worse on each gate. Report residual-word and neighbor-damage rates separately; they are not composite components.
- Select listening targets with at least 3 letters in both modes, document exclusions, and retain the accepted seeded mixed-order, model-identity-concealed judging procedure. One annotator is used; results are not consensus and retain the single-annotator limitations above.
- Keep source material, paths, annotations, transcripts, and per-clip outputs private. The maintainer's 2026-12-17 standing authorization covers use of audio from installed games for these local qualification runs; publication of any result still needs separate approval, and model artifact file hashes are recorded manually for each run.
- No composite score is used. This freeze does not authorize publication or model adoption.

### Operational rules (confirmed by the maintainer 2026-12-17)

The maintainer confirmed these rules on 2026-12-17:

- **Ties and “no worse”:** equality passes. Compare point estimates on the same eligible clips: candidate headline and sensitivity WER must be less than or equal to current WER; candidate exact-line rate, coverage rates, and clean-cut rates must be greater than or equal to current rates.
- **Sensitivity WER:** include all complete English-speech clips; treat a skipped, silent, or failed ASR result as deletions of its certain reference tokens; retain the ordinary normalization and exclude uncertain words from the denominator as in headline WER.
- **Uncertainty:** report plain numbers only, without inferential uncertainty estimates or claims.
- **Per-game quotas:** use all eligible separately authorized games available (at least 3); distribute clips as evenly as possible across them and report actual counts. If fewer than 3 eligible games are available, stop and ask the maintainer.
- **Small-n rate gates:** apply the point-estimate rule even for small denominators; report the denominator and existing `small_n` flag. A pass with a small denominator is not evidence of equivalence.

## Amendment (2026-12-19): descriptive single-arm listening design

**Status: dated amendment, effective from merge of [PR #195](https://github.com/heaje/muteinous/pull/195).** It records the maintainer's 2026-12-19 direction for the fresh #104 study together with the maintainer's explicit choice to report listening results without pass/fail. Methodology is maintainer direction plus that descriptive choice. Review and merge are required before any held-out selection or inference. The scorer and adapter code and tests are in PR #195 and take effect with that merge. This amendment records no held-out qualification, no successful result, no adoption or activation, no release, no production change, and no publication approval. Each of those requires a separate decision. [#104](https://github.com/heaje/muteinous/issues/104) remains open.

### Scope and precedence

- The amendment applies only to the fresh #104 wav2vec2 listening study (the "2026-12-19 study").
- Upon merge of PR #195, where it conflicts with the frozen 2026-12-17 criteria, the Phases list, or the gate language in Metrics and decision rules, this amendment governs for that study. Before that merge, the frozen text remains in effect, and no held-out work may proceed under this amendment. The frozen text stays above unchanged as history.
- Frozen text that stays in force: privacy and no-publication rules; disjointness by source path and content hash; blind model-free transcript annotation; the annotation schema; metric definitions and known-answer denominators, including the schema-2 scorer corrections; the single-judge limitation; and the no-composite rule. **Dated note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, the disjointness item in this list applies to pilot clips only as that amendment states; before that merge it applies in full. Disjointness from the used held-out pool remains in force either way. For the boundary/margin development material, the [2026-12-20 boundary-margin amendment](#amendment-2026-12-20-boundary-margin-inventory-limit) governs upon its merge; before that merge this requirement applies in full. **Dated note (2026-12-20; effective only on the reviewed merge of the [unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs)):** upon that merge, the disjointness item in this list does not apply to unresolved outputs as that amendment defines them. It applies in full to every other material, including the used held-out pool.

### What is replaced

- **Comparative gates.** The frozen "no worse than current" rule compared the current setup with a candidate on the same clips. This study has one arm, wav2vec2 with the existing Parakeet recognizer, so there is no comparison pair. The frozen point-estimate "no worse" rule is retained only as history and is not applied. Its tie rule does not apply to single-arm reporting.
- **Pass/fail gates.** No recognition, coverage, sensitivity-WER, or listening result is compared with a threshold, and no result is labelled as passing or failing. The frozen plain-numbers rule remains in force: no confidence interval, p-value, power statement, or other inferential uncertainty estimate is reported.
- **Sample composition.** The frozen "about 140 total, including non-speech and unsupported-language clips" design is replaced by the design in section 1 below.
- **Paired selection.** No paired comparison is made, so paired restriction does not apply.
- **Mixed order across modes.** Each mode is a separate listening session with its own concealed, seeded order. This separation is a design decision of this study; this amendment does not rely on an interface requirement for it.

### 1. Study design

- **Model.** One aligner arm: the installed wav2vec2 base INT8 model through the default `--aligner-backend wav2vec2`. The installed Parakeet recognizer supplies ASR-mode words, as in the frozen design. No other aligner or recognizer is used. NeMo is not used (#120 closed not planned, 2026-12-19). No model is downloaded.
- **Language.** English only. Non-English and mixed-language speech is not part of the study data. Unsupported-language behaviour is not measured (section 5).
- **Clips.** 60 selected English speech clips. "60" is the number of clips selected, not a guarantee of 60 valid cuts or 60 judged items in either mode. Realized counts are reported.
- **Games.** Audio from any installed game is authorized for this study by the maintainer's 2026-12-19 #104 direction. That direction is limited to #104 study work; it is not a new general authorization and does not authorize publication. The 2026-12-17 standing authorization, which covered privately recorded voice lines from installed games, is retained as history. This amendment requires no reapproval of individual titles. Before selection, a private inventory of all eligible installed-game roots is built; titles and paths stay private. All eligible roots are used, and at least three must be available. If fewer than three eligible roots exist, the study stops and the maintainer is asked. Clips are allocated across eligible roots as evenly as possible, and the allocation is recorded privately. Sampling is stratified by root, folder, and duration bucket. A folder is not treated as a game. Shortfalls, such as a root with too few eligible clips, are documented with reasons. Before finalization, a private content-stratum coverage review is performed after annotation. Before held-out selection, the private preparation record predeclares the content-stratum procedure. It states which strata are reviewed; that strata are determined only from pre-inference annotation and metadata, never from model output or judgments; and what action a shortfall triggers, either a targeted resample from the preordered spare clip list or no action. Stratum shortfalls and any targeted resampling are resolved before the finalized pool and before inference, as the frozen rules require. Neither the frozen protocol nor this amendment sets a numeric stratum quota. Strata that remain unavailable are reported as unavailable, and no coverage is claimed for them.
- **Targets.** One target per selected clip per mode. An eligible target is a word that: (a) contains no normalized token in the scorer's filler list (`FILLERS`), applied in both modes; (b) has at least three alphabetic letters, with digits and punctuation not counted; (c) has start and end times that are finite, non-boolean numbers with `0 <= start < end <= clip duration`, as `listen_cuts` validates them; and (d) in reference-aligned mode, is a word of the reference transcript at the same index that is neither a filler nor uncertain. Reference-aligned preparation also requires that the hypothesis's normalized token sequence equal the complete English annotation's normalized token sequence. A clip that fails this check is skipped, reported as coverage, and not replaced. In ASR mode the target is the recognized word itself. It is not required to match the reference transcript, and no human target or reference matching is applied. The 150 ms and neighbor-length restriction of the development study is not applied. Target selection is seeded, is made separately for each mode after that mode's inference, and draws only from eligible targets as defined above (see section 2). ASR-mode and reference-aligned target lists may differ, and they are not a paired comparison. Each mode is prepared unpaired: `listen_cuts prepare` is run without `--paired-with` and without `--paired-hypotheses`, so no counterpart inputs are used and the paired-selection restriction does not apply.
- **Exclusions.** The pool excludes all previously exposed #104 material by source path and content hash. This includes the pilot clips, the used held-out pool and its 0 ms cut evidence, the 2026-12 boundary-development sample, and the margin-development material. A missing exclusion inventory stops the study; disjointness may not be asserted from memory or from changed file names. The study also excludes clips whose transcript matches an excluded clip after a private, predeclared normalized-text check. This may detect identical dialogue, but exact transcript normalization cannot establish that all re-encoded or trimmed variants of excluded material are caught. No comprehensive duplicate detection is claimed, and this residual limitation is reported. Match counts are reported only as aggregates. **Dated note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, for pilot clips only, the missing-inventory stop and the guaranteed pilot exclusion in this bullet are limited as that amendment states; before that merge both apply in full. The used held-out pool inventory remains required and complete either way. For the boundary/margin development inventories, the [2026-12-20 boundary-margin amendment](#amendment-2026-12-20-boundary-margin-inventory-limit) governs upon its merge; before that merge they remain required and complete. **Dated note (2026-12-20; effective only on the reviewed merge of the [unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs)):** upon that merge, for unresolved outputs only, the path-and-hash exclusion requirement of this bullet and its normalized-transcript sentence do not apply as that amendment states. The used held-out pool exclusion, its inventory and its normalized-transcript check are unchanged. Before that merge this bullet applies in full.
- **Language screen.** Before a candidate enters the study manifest, a local language-identification screen runs on transient candidate audio in a separate private area. The language-identification model is separate from the ASR recognizer (Parakeet) and from the aligner. It must already be installed locally; no download is permitted. Its local availability is verified before the screen runs, and the study stops if it is absent. The screen model, version, threshold, and handling of short or ambiguous clips are recorded privately before any held-out quality is inspected. Only likely-English candidates reach maintainer confirmation. The maintainer confirms that the whole clip is English before transcription. When the maintainer hears non-English or mixed speech, the interface's **Not English** skip reason (value `non-english`) is used, and the clip is left out of every final dataset, analysis, and metric. Clips the maintainer cannot confidently judge as English are excluded without guessing, and that category is recorded privately. If the interface requires a manifest to present a candidate, that screening-only manifest is quarantined: it is not the study manifest or the study dataset, and the clip is removed from eligibility without destructive deletion of user data. A clip is not deleted merely because it was excluded. Screening-only audit records remain private and outside the repository, and they are not study data. No non-English or mixed clip reaches model inference or final copied clips. All 60 final clips are audited for English before inference. The screen can produce false negatives, which exclude some English clips, and false positives, which human confirmation must remove. The sample is therefore biased toward clips the screen accepts. Screen attrition and this bias are reported only as aggregates, and no coverage claim is made for excluded audio.
- **Annotation.** Blind, model-free transcription and classification in schema 2, with no model prefill and no boundary marks required. Unusable, skipped, and unknown clips are counted by aggregate reason. Clips over 120 seconds identified before inference are excluded from eligibility and reported separately as a coverage count, not as scored recognizer samples.
- **Cut rendering.** Each target is cut by the production PCM renderer `pcm.censor_blocks`, called through the opt-in research adapter of `benchmarks/speech_reference/listen_cuts.py prepare`, on original-quality PCM. This #104 research adapter is a prerequisite for the study. It is implemented and tested in PR #195 and available upon that merge; no held-out work may begin before that merge. Settings: 80 ms before, 80 ms after, 8 ms cosine fade, one target range per clip. The adapter must pass byte-for-byte equivalence tests against direct `censor_blocks` output for clip edges, very short margins, sample rates, channel counts, and supported sample representations. Equivalence alone is not sufficient. The implementation in [`pcm.py`](../src/muteinous/core/audio/pcm.py) (`_regions` and `censor_blocks`) is the definitive frame convention, including outward frame rounding and fade length, and it is not restated here. Where a leading margin has a fade of positive length, its pre-mute fade-out decreases monotonically from the original level at its outer edge toward silence. Where a trailing margin has a fade of positive length, its post-mute fade-in increases monotonically away from silence, from a nonzero level just after the exact muted core back to the original level at its outer edge. Where a side has a fade of positive length, the exact muted core is adjacent to that fade: silence starts at the first muted frame, immediately after the last pre-mute fade frame, and ends immediately before the first post-mute fade frame. No fade frame on such a side has zero gain. Where the available margin on a side is zero, for example when the target starts or ends at a clip edge, no fade is applied on that side, and the muted core extends to that clip edge. The tests must include synthetic known-answer assertions of the frame geometry, the gain endpoints on each side with a fade, both boundaries of the exact muted core, and the zero-margin clip-edge case, in which no fade is applied on that side. These expected values are computed independently from the specification, not by calling `censor_blocks` or its primitives. The adapter rejects unsupported inputs rather than converting them. The default `listen_cuts prepare` renderer (`_write_cut`, with 5 ms linear ramps outside the silent interval) is not used for this study; only the opt-in adapter is. This is PCM-rendering equivalence only. The #124 margin policy, neighbor caps, missing-neighbor refusal, phrase targets, and final edit policy remain unqualified, and no production default changes.
- **Cut commands.** Run `listen_cuts.py prepare` once per mode, ASR and reference-aligned, with the same research renderer settings. Command shape (paths and seed are private): `.venv\Scripts\python.exe benchmarks\speech_reference\listen_cuts.py prepare --manifest <private>\manifest.json --clips-dir <private>\clips --hypotheses <private>\hypotheses.jsonl --annotations <private>\annotations --mode <asr|reference-aligned> --out <private>\cuts-<mode> --seed <seed> --cut-renderer production-censor-blocks --head-ms 80 --tail-ms 80 --targets-per-clip 1`. Do not pass `--paired-with` or `--paired-hypotheses`. The 80 ms settings are fixed research parameters, not #124 policy. Available margin is clipped at clip edges: a target within 80 ms of an edge keeps only the audio that exists on that side. A side with less than 8 ms of available audio gets a shorter fade, and a side with none gets no fade, so its muted core reaches the edge.
- **Inference.** The wav2vec2 arm runs once per mode on the finalized pool: ASR mode (Parakeet recognition with wav2vec2 timings) and reference-aligned mode (wav2vec2 alignment of the complete English reference transcripts). Each run is bound to the manifest, annotations, and `run.json`. The runner's bindings are used as-is. Failed or skipped outcomes stay in coverage. A failed run is reported, not re-run to change the result.
- **Listening.** The maintainer is the single judge. Each mode is a separate concealed session with its own seeded opaque order. Run identity, model mapping, interim results, and aggregates are not shown to the judge. Original and censored switching is allowed; the cut is audible, so this is concealed ordering, not blinding. Each item gets independent answers for residue (`none`, `start`, `end`, `both`, `most`, `unknown`) and neighbor damage (`no`, `before`, `after`, `both`, `unknown`). There is no separate retest and no repeat rating of an item. Normal replay within a judgment is allowed.

### 2. Selection, replacement, and stopping

- **Preordered clip list.** The seeded list of eligible clips and the preordered list of spare eligible clips are fixed before any model output is seen and recorded privately. The lists contain clips, not word targets. Word targets are chosen only after the corresponding mode's inference, from eligible targets as defined in section 1, using the predeclared seed. No target is chosen before ASR inference, and reference-aligned targets are chosen only after reference-aligned inference. A clip with no eligible target in a mode stays in that mode's coverage and is not replaced.
- **Pre-inference replacement.** Allowed only for either (a) a predeclared ineligibility identified before inference: not English, unusable audio, over 120 seconds, excluded by inventory or duplicate check, or failing the English audit; or (b) a content-stratum shortfall resolved under the predeclared stratum procedure (section 1, Games). A stratum-shortfall replacement is drawn from the spare clip list only and is resolved before any model output is seen. Replacement clips come from the same preordered clip list and are counted in aggregate.
- **Post-inference replacement is not allowed.** Clips with no eligible target, recognition failure, alignment failure, or failed run remain in coverage. They are not replaced.
- **Post-judgment replacement is not allowed.**
- **Shortfall.** If fewer than 60 clips are available, the study reports the realized count and reason. Eligibility is not relaxed. This amendment sets no minimum sample and no sample-size gate.
- **Stops.** No data-dependent early stop is permitted. No stop may rest on interim judgments, trends, or partial results. Breaks are allowed. Technical stops are limited to: an absent language-identification model; fewer than three eligible installed-game roots; a missing exclusion inventory; a model or artifact hash mismatch; an unknown or unsupported PCM format; a provenance or lineage failure; a private-data leak; a timeout; or an unexpected inference failure. A technical stop ends the affected phase and is reported without any pass claim. **Dated note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, for this study, "a missing exclusion inventory" does not cover the pilot inventory, as that amendment states; before that merge it covers the pilot inventory too. It remains a stop for the used held-out pool inventory either way. For the boundary/margin development inventories, the [2026-12-20 boundary-margin amendment](#amendment-2026-12-20-boundary-margin-inventory-limit) applies upon its merge; before that merge they are a stop too. **Dated note (2026-12-20; effective only on the reviewed merge of the [unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs)):** upon that merge, for unresolved outputs only, "a missing exclusion inventory" and "a provenance or lineage failure" do not stop the study, as that amendment states. Both stops remain in full for every other material, including the used held-out pool inventory. **Dated note (2026-12-20; effective only on the reviewed merge of the [unsupported-file discovery amendment](#amendment-2026-12-20-unsupported-file-discovery)):** upon that merge, for root discovery and inventory probing only, the item "an unknown or unsupported PCM format" does not become a technical stop by reason of a known unsupported-format file, or a reader-unclassifiable or invalid file, that is omitted under that amendment. The item continues to apply as written to any unknown or unsupported PCM that reaches screening or later study, and that amendment does not govern it there. Every other item in this list is unchanged. Before that merge this bullet applies in full.

### 3. Metrics (descriptive, plain numbers)

Recognition and coverage (ASR-mode run):

- Headline WER with substitutions, deletions, and insertions, by stratum; proper-noun error rate; exact-line rate; fully missed lines; uncertain-word total and matched counts (uncertain words are excluded from the WER denominator and have no separate error rate); English recognition; assessment kinds, including `not-assessed`, `failed`, and `bounded_output`; unaligned-word share per mode; and every denominator (`n_clips`, `n_words`, `wer_applicable`).
- Sensitivity WER uses the frozen definition: all complete English-speech clips, with skipped, silent, or failed ASR results treated as deletions of their certain reference tokens, and ordinary normalization. It must be implemented and verified with synthetic tests before the study. This amendment provides no "not measured" fallback. The scorer is implemented and tested in [PR #195](https://github.com/heaje/muteinous/pull/195) (the sensitivity WER scorer in [`score.py`](../benchmarks/speech_reference/score.py)) and is available upon that merge; no held-out work may begin before that merge.

Listening (each mode reported separately):

- **Clean-cut rate** = clean judgments / judgments with both residue and neighbor damage known. Clean means residue `none` and damage `no`.
- **Residual-word rate** = residue `start`, `end`, `both`, or `most` / judgments with residue known.
- **Neighbor-damage rate** = damage `before`, `after`, or `both` / judgments with damage known.
- **Unknown handling.** No unknown is counted as clean. Each metric uses its frozen known-answer denominator, and the unknown count for each question is reported.
- Each metric is reported by target-span duration and clip-duration bucket, with `n` and `small_n` (`n` below 5). A zero denominator gives a null rate.
- No composite rate, no pooled rate across modes, and no paired comparison.

Resources are descriptive, taken from `run.json` where present: real-time factor (RTF) by duration bucket and overall peak working set. Per-clip memory is not recorded. Also record the preparation identity `numpy-kaiser-polyphase v2`, the device (recorded manually in private metadata), worker and thread settings, and the production-default workers and audio limit from the [speech guide](speech-recognition.md#scheduled-speech-analysis-job). Worker and thread determinism is not verified by this study and is reported as unverified. No new hardware testing is performed here; per-machine testing remains owned by #188 and #189.

### 4. Reporting requirements

For each mode and the recognition run, report:

- selected clips, usable clips, selected targets, and judged completed items; drafts separately;
- unknown counts for each question, and each metric's denominator;
- exclusion counts by reason, including pre-inference replacements;
- the shortfall against 60 and its reason;
- per-game and per-root counts (taken from the private manifest and inventory), stratum counts, and unrepresented strata; the exact protocol revision and `pcm.py` code revision; and the configured cut margins (80 ms before, 80 ms after);
- coverage failures: failed records, recognition excluded, alignment failures, `not-assessed`, and over-120-second clips;
- unmeasured strata: vocal effort and sound under speech are not measurable under the v1 annotation schema and are reported as unmeasured.

Use plain numbers only. Do not present confidence intervals, p-values, power, pass or fail labels, or any statement that a result meets or misses a criterion. Results are from one judge and are conditional on the selected clips and targets. They describe this sample, not the population of game audio, and they do not establish production readiness.

### 5. Original #104 obligations preserved as unmeasured

This study does not measure, and does not close, the following original #104 obligations. Each remains open:

- **Unsupported-language and mixed-language behaviour**, including the unsupported-language stratum and the speech-recognized rate for such content. No unsupported-language clip is in the study.
- **Non-speech and silence**, including false-positive rate by kind, silence recall, and vocal non-speech. No non-speech slice is sampled. Non-speech results are not produced.
- **Overlap and multi-speaker behaviour.** Counts may be reported descriptively as strata. They are not a result.
- **Target-level outcomes for missed or unaligned words.** Selection conditions on eligible targets, so no performance is inferred for words without one.
- **The overall #104 qualification** and any frozen gate not restated here.
- **Hardware and per-machine behaviour** (#188 and #189) and **production margin, cap, and edit-policy decisions** (#124).

[#104](https://github.com/heaje/muteinous/issues/104) remains open. No issue may be closed on the basis of this study.

### 6. Approvals and boundaries

- **Publication** requires a separate maintainer approval of the exact sanitized aggregates and wording, followed by a separate reviewed docs change. This amendment does not approve it.
- **Adoption or activation** of any aligner, recognizer, or margin requires separate decisions and is not approved here.
- **Release** and **production changes** to defaults, margins, caps, or edit policy require separate decisions and are not approved here.
- Audio, source paths, manifests, annotations, transcripts, hypotheses, run metadata, and per-clip outputs stay private and outside the repository. Only approved aggregates may be published.

### 7. Preconditions before held-out selection or inference

This section is a checklist of eight prerequisites. Items 2 and 3 are implemented in [PR #195](https://github.com/heaje/muteinous/pull/195) and take effect on its merge. This document does not claim that any other item is complete.

1. This amendment is effective only after PR #195 is reviewed and merged.
2. Sensitivity WER, per the frozen definition, must be implemented and tested with synthetic cases before the study. Implemented in PR #195; effective on that merge.
3. The #104 research adapter (the opt-in mode of `benchmarks/speech_reference/listen_cuts.py prepare`, which calls `pcm.censor_blocks`) must be implemented and tested with the equivalence and known-answer tests above. It is implemented and tested in PR #195 (equivalence and known-answer tests in `test_production_cuts.py`) and is available upon that merge. No `src/` production change is made.
4. Every required exclusion inventory is verified complete, including handling of multiple inventories. **Dated note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, for pilot material, this item is limited as that amendment states, so a missing pilot inventory does not block the study; before that merge it applies in full. The used held-out pool inventory remains required and complete either way. For the boundary/margin development inventories, the [2026-12-20 boundary-margin amendment](#amendment-2026-12-20-boundary-margin-inventory-limit) applies upon its merge; before that merge they remain required and complete. **Dated note (2026-12-20; effective only on the reviewed merge of the [unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs)):** upon that merge, for unresolved outputs only, this item is not a precondition, because no exclusion inventory is required for them, as that amendment states. It applies in full to all other material, including the used held-out pool.
5. The language-screen model, version, and threshold, and the seeded lists, are recorded privately before any held-out quality is inspected.
6. Model artifact file hashes are recorded manually, since `run.json` omits them.
7. The private preparation record is kept outside the repository and records the exact protocol revision and the exact `src/muteinous/core/audio/pcm.py` code revision.
8. The predeclared content-stratum procedure (section 1, Games) is recorded in the private preparation record before held-out selection and is not changed afterward.

Until all eight items are met, this amendment authorizes no held-out selection, inference, listening, scoring, or publication.

Separate from this study: cut margins, caps and edit policy remain with [#124](https://github.com/heaje/muteinous/issues/124) and are not set here. This study descriptively reports recognition, coverage, and `run.json` resource dimensions on its own sample, as specified above. That reporting does not close broader #104 qualification. The following remain open in #104 and are not established by this study: unsupported and mixed-language behavior (no such clips are in the study); non-speech and silence (no non-speech slice is sampled); overlap and multi-speaker qualification; memory generalization to other hardware (this run reports overall peak working set and RTF from `run.json`; per-clip memory is not recorded; per-machine testing is tracked in #188 and #189); native Linux/macOS inference; and the NeMo runner. Nothing in this paragraph waives any of these obligations.

## Amendment (2026-12-20): pilot-inventory limit

**Status: dated amendment, effective only from the reviewed merge of the docs change that records it.** The maintainer reported on 2026-12-20 that the pilot exclusion inventory for #104 is lost. The maintainer chose to proceed with the 2026-12-19 descriptive single-arm study as a limited measurement, and accepts that its pool may include an earlier pilot clip. This amendment supersedes two pilot rules of the 2026-12-19 amendment for that study only, and records the limitation below. It records no held-out selection, inference, listening, scoring, result, qualification, clearance, model adoption or activation, release, production change, or publication approval. Each of those requires its own decision. [#104](https://github.com/heaje/muteinous/issues/104) remains open. Before this amendment merges, the 2026-12-19 and frozen texts, including the pilot-inventory stop and pilot disjointness, apply in full, and no held-out selection or inference may begin.

### Scope and precedence

- This amendment applies only to the 2026-12-19 descriptive single-arm study. It supersedes two pilot rules and adds only the limitation below; it changes nothing else.
- Upon its merge, it governs over the conflicting pilot text in the 2026-12-19 amendment's Exclusions bullet, Stops list, and section 7 item 4; over the frozen pilot-disjointness requirement and its freeze bullet; and over the held-out design preference sentence "Pilot clips are not reused". Those texts stay above unchanged as history, with dated notes.
- Everything else in the 2026-12-19 amendment and the frozen protocol stays in force. This includes disjointness from the used held-out pool and the boundary/margin development material, the English-only language screen, the privacy and no-publication rules, the single-judge limitation, and the no-composite rule.

### Superseded pilot rules

1. **Pilot-inventory hard stop.** A missing pilot inventory does not stop the study. The stop for a missing exclusion inventory continues to apply to the inventories of the used #104 held-out pool, with its 0 ms cut evidence, and of the 2026-12 boundary-development sample and the margin-development material.
2. **Guaranteed pilot disjointness.** The study does not require its pool to be disjoint from pilot clips. No pilot item is required to be sought or excluded, and no disjointness from the pilot is asserted.

### Limitation for the limited measurement

- **Overlap is unmeasured.** Without the inventory, the number of pool clips that overlap the pilot cannot be determined or bounded. The results may therefore include pilot material.
- **No independence and not qualification.** No independence from the pilot is claimed. It is not a guaranteed-disjoint held-out result, and it is not full #104 qualification. Its results describe its own sample only.
- **Prospective rule for pilot material.** For this measurement, pilot material is not intentionally selected, and pilot judgments, outputs, and cuts are not used to select clips or to tune the study design, targets, margins, sample rules, or metrics. This imposes no tracing, exclusion workflow, or proof of pilot disjointness, and incidental pilot overlap is accepted. This rule makes no assertion about how earlier pilot work was designed or tuned.
- **No tuning on the new pool.** No parameter, selection rule, target rule, cut setting, or metric definition may change in response to pool inference, listening, or aggregate results. Any later change requires its own dated, reviewed amendment and does not alter the reported study.
- **Descriptive only.** This amendment adds no numerical gate, threshold, sample-size requirement, or pass/fail label. The 2026-12-19 plain-number rules still apply.
- **Reporting and privacy.** Pilot overlap is stated as unmeasured and not ruled out. If a possible pilot overlap is later learned, it is disclosed as a limitation without changing completed data. Pilot identities, paths, hashes, and other private details stay private and outside the repository. Results are published only after the separate publication approval required by the 2026-12-19 amendment.

### Still required

**Conditional note (2026-12-20 boundary-margin amendment, effective only on its reviewed merge):** upon that merge, the boundary-development and margin-development items below are limited for this study as that amendment states, and its limited normalized-transcript supersession applies to the pilot clips; before that merge they remain required in full.

This amendment waives none of the following:

- Hash and source-path disjointness from the used #104 held-out pool and its 0 ms cut evidence, and from the 2026-12 boundary-development sample and the margin-development material, with a complete inventory for each. A missing inventory for any of them remains a technical stop.
- The predeclared normalized-transcript check against excluded clips, with its residual limitation. **Dated note (2026-12-20; effective only on the reviewed merge of the [unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs)):** upon that merge, and insofar as it concerns unresolved outputs only, this check is not performed against them, as that amendment states. It is unchanged for all other material, and a demonstrated contradiction is not waived.
- The English-only language screen and the pre-inference English audit.
- Section 7 items 1, 2, 3, 5, 6, 7 and 8, and the reviewed-merge condition.
- Every obligation in section 5 of the 2026-12-19 amendment, which stays open.

### Effective on reviewed merge

Before the reviewed merge of this amendment, the 2026-12-19 pilot-inventory stop and pilot-disjointness rules and the frozen rules apply in full. No held-out selection, inference, listening, scoring, or publication may begin under this amendment.

Upon that merge, the two superseded pilot rules no longer apply, the limitation above applies, and the 2026-12-19 study may proceed only if every section 7 precondition is met, with item 4 read as amended here for pilot material.

## Amendment (2026-12-20): boundary-margin inventory limit

**Status: dated amendment, effective only from the reviewed merge of the docs change that records it.** On 2026-12-20 the requester reported that the #104 exclusion inventories for the 2026-12 boundary-development sample and the margin-development material are unavailable, and asked for a way forward despite the protocol stop. This amendment is proposed as that way forward for the 2026-12-19 descriptive single-arm study, as a limited measurement. It supersedes the rules listed below of the 2026-12-19 amendment and, where applicable, the matching frozen text, for that study only, takes effect only on its reviewed merge, and records the limitations below. It records no acceptance of overlap by any party. It records no held-out selection, inference, listening, scoring, result, qualification, clearance, model adoption or activation, release, production change, or publication approval. Each of those requires its own decision. [#104](https://github.com/heaje/muteinous/issues/104) remains open. Before this amendment merges, the 2026-12-19 and frozen texts, including the boundary and margin inventory requirements, apply in full, and no held-out selection or inference may begin.

### Scope and precedence

- This amendment applies only to the 2026-12-19 descriptive single-arm study. It changes only the boundary-development and margin-development inventory stop, disjointness and normalized-transcript comparison requirements, and the pilot normalized-transcript comparison requirement, as listed below. It adds the limitations below.
- Upon its merge, it governs over the conflicting boundary and margin text in the 2026-12-19 amendment's Exclusions bullet, Stops list and section 7 item 4, and over the Exclusions bullet's sentence "The study also excludes clips whose transcript matches an excluded clip after a private, predeclared normalized-text check." That sentence is limited for the pilot clips and the boundary-development and margin-development material as superseded rule 3 states, and is unchanged for the used #104 held-out pool; in the frozen text's pilot-disjointness paragraph and in-force list; in the 2026-12-20 pilot amendment's "Everything else" bullet, superseded-rule item 1 and "Still required" bullet; and in the boundary/margin wording of the interface and benchmark README notes. Where those texts are not edited, they stay as written, and this amendment governs over them for that material.
- Everything else stays in force, including the used #104 held-out pool exclusion by source path and content hash, with its 0 ms cut evidence and a complete inventory; the pilot limitation in the [2026-12-20 pilot amendment](#amendment-2026-12-20-pilot-inventory-limit); the predeclared normalized-transcript check for the used #104 held-out pool; the English-only language screen and pre-inference English audit; the privacy and no-publication rules; the single-judge limitation; and the no-composite rule.

### Superseded rules for the unavailable materials

1. **Boundary and margin inventory stop.** A missing inventory of the 2026-12 boundary-development sample or the margin-development material does not stop the study. No search for, tracing of, or reconstruction of those missing inventories is required or performed under this amendment, and no substitute exclusion list is invented. This does not limit verification or use of the used #104 held-out pool inventory and its evidence.
2. **Guaranteed boundary and margin disjointness.** The study does not require its pool to be disjoint from the boundary-development sample or the margin-development material, and no disjointness from them is asserted.
3. **Limited normalized-transcript comparison.** For the pilot clips and the 2026-12-19 boundary-development and margin-development material, the normalized-transcript comparison required by the 2026-12-19 Exclusions bullet is limited: it is not performed under this amendment, because their exclusion inventories are missing. This limited supersession applies to those materials only and does not change the used #104 held-out pool check.

### Limitation for the limited measurement

- **Overlap is unknown and unmeasured.** Without those inventories, overlap between the pool and the boundary-development sample or the margin-development material cannot be determined or bounded, and the results may include such material.
- **Transcript-level overlap unknown.** Because the normalized-transcript comparison is limited for the pilot clips and the boundary-development and margin-development material, transcript-level overlap with those materials is an additional unknown: unmeasured and not ruled out. This amendment does not assert that their transcripts are unavailable; their exclusion inventories are missing.
- **Not demonstrably independent; not qualification.** The sample is not demonstrably independent of that development material, and no independence is claimed. This is not full #104 qualification, and its results describe its own sample only.
- **Prospective rule for development material.** For this measurement, boundary-development and margin-development material is not intentionally selected. Judgments, outputs, cuts and results from that development work are not used to select clips or to tune the study design, targets, margins, sample rules or metrics. The cut settings remain those fixed in the 2026-12-19 amendment (80 ms before, 80 ms after, 8 ms fade) and do not change in response to the development record. This imposes no requirement to prove independence from that material and no exclusion workflow for it; any overlap identified incidentally is disclosed accurately. It makes no assertion about how the earlier development work was designed or tuned.
- **No tuning on the new pool.** No parameter, selection rule, target rule, cut setting or metric definition may change in response to pool inference, listening or aggregate results. Any later change requires its own dated, reviewed amendment and does not alter the reported study.
- **Descriptive only.** This amendment adds no numerical gate, threshold, sample-size requirement or pass/fail label. The 2026-12-19 plain-number rules still apply.
- **Reporting and privacy.** Overlap with the boundary-development and margin-development material is stated as unknown, unmeasured and not ruled out. If overlap is later identified, it is disclosed accurately as a limitation. Inventory contents, identities, paths, hashes and other private details stay private and outside the repository. Results are published only after the separate publication approval required by the 2026-12-19 amendment.

### Still required

This amendment waives none of the following:

- Hash and source-path disjointness from the used #104 held-out pool and its 0 ms cut evidence. Verification and use of that inventory and of its evidence are unchanged. A missing inventory for it remains a technical stop.
- The predeclared normalized-transcript duplicate check for the used #104 held-out pool, with its residual limitation, as the 2026-12-19 Exclusions bullet states it. This amendment does not assert that the pool's transcripts are available or established, and it adds no stop, interpretation or precondition for them. **Dated note (2026-12-20; effective only on the reviewed merge of the [unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs)):** upon that merge, and insofar as it concerns unresolved outputs only, the transcript comparison is not performed against them, as that amendment states. The used-pool check above is unchanged, and a demonstrated contradiction is not waived.
- The English-only language screen and the pre-inference English audit.
- Section 7 items 1, 2, 3, 5, 6, 7 and 8, and the reviewed-merge condition.
- Every obligation in section 5 of the 2026-12-19 amendment, which stays open.

### Effective on reviewed merge

Before the reviewed merge of this amendment, the 2026-12-19 and frozen boundary, margin and normalized-transcript rules apply in full, and no held-out selection or inference may begin under this amendment. Upon that merge, the superseded rules listed above no longer apply, the limitations above apply, and the 2026-12-19 study may proceed only if every section 7 precondition is met, with item 4 read as amended here for the boundary and margin material and as amended by the 2026-12-20 pilot amendment for pilot material.

## Amendment (2026-12-20): unresolved-provenance validation outputs

**Status: dated amendment, effective only from the reviewed merge of the docs change that records it.** Some previously exposed #104 validation outputs lack an established mapping to source identities. This amendment defines that condition, states how the 2026-12-19 descriptive single-arm study treats such outputs, and supersedes the listed texts only for them. It records no held-out selection, inference, listening, scoring, result, qualification, clearance, model adoption or activation, release, production change, or publication approval. Each of those requires its own decision. [#104](https://github.com/heaje/muteinous/issues/104) remains open. Before this amendment merges, every text it names applies in full, and no held-out selection or inference may begin.

### Definition

- **Unresolved output.** A previously exposed #104 validation output is unresolved when no established mapping links it to a source identity (source path and content hash) recorded in an inventory available to the study. A missing identity alone is covered by this amendment. Nothing here requires reconstructing an identity or provenance.
- **Demonstrated contradiction.** An output is not an unresolved output if a demonstrated conflict exists between its recorded identity or provenance and an available inventory entry, or between two of its recorded identity or provenance records. Such a contradictory identity or provenance failure is not waived. The existing stops and rules apply to it as written, including the provenance or lineage failure stop and the used-pool requirements.
- Unresolved is a statement about mapping, not about matching. The absence of a hash or path match in available material is not an established mapping and does not establish that an output is or is not derived from excluded material. This amendment draws no such conclusion.
- An output with an established mapping is not unresolved. It is governed by the text for its established category: the used #104 held-out pool, pilot clips, or boundary-development or margin-development material.

### Scope and precedence

- This amendment applies only to the 2026-12-19 descriptive single-arm study and only to unresolved outputs. It does not apply to the used #104 held-out pool, to any output with an established mapping, or to any output with a demonstrated contradiction.
- It waives no exclusion of audio. Nothing here waives exclusion of a clip that matches, by source path or content hash, an entry in the used #104 held-out pool inventory or in any other available exclusion inventory that the existing text requires. A clip is not excluded or retained on the basis of an unresolved output alone. This amendment does not assert that any audio is absent from every inventory.
- Upon its merge, and only for unresolved outputs, it supersedes these texts as stated in "Superseded rules" below: the Exclusions bullet of the 2026-12-19 amendment (its path-and-hash exclusion requirement and its normalized-transcript sentence); the "a missing exclusion inventory" and "a provenance or lineage failure" stops in its Stops list; its section 7 item 4; the frozen sentence "Pilot and held-out sets must be disjoint by content hash and source path"; the freeze bullet "Keep pilot and held-out sets disjoint by both content hash and source path"; and the disjointness item in the 2026-12-19 amendment's list of frozen text that stays in force. Each of those texts carries a dated note pointing here. Where the README or interface notes restate any of them, this amendment governs for unresolved outputs.
- Nothing here limits, waives or reinterprets the used #104 held-out pool requirements, which apply in full under "Still in force" below.

### Superseded rules for unresolved outputs

1. **Stops.** A missing identity alone does not stop the study. A missing exclusion inventory and a provenance or lineage failure do not stop the study when the only affected material is unresolved outputs. A demonstrated contradiction is not covered by this rule. No inventory is required for unresolved outputs, none is searched for or reconstructed, and no substitute exclusion list is created.
2. **Path-and-hash exclusion and disjointness.** The requirement to exclude previously exposed material by source path and content hash does not apply to unresolved outputs. No disjointness from them, or from the source audio they might derive from, is asserted or required. Exclusion of a pool candidate that matches, by source path or content hash, an entry in any available exclusion inventory that the existing text requires remains required under the existing rules.
3. **Normalized-transcript comparison.** The predeclared normalized-transcript comparison is not performed against unresolved outputs. Transcript-level overlap with them is unknown and unmeasured. This does not change the normalized-transcript check that the 2026-12-19 and 2026-12-20 texts require for any other material.
4. **Frozen disjointness.** The frozen pilot-and-held-out disjointness sentence, the freeze bullet, and the in-force disjointness item do not apply to unresolved outputs.
5. **Section 7 item 4.** For unresolved outputs, verification that every required exclusion inventory is complete is not a precondition, because no exclusion inventory is required for them. Item 4 applies in full to all other material.

### Still in force

- **Used #104 held-out pool:** exclusion by source path and content hash; its 0 ms cut evidence; its complete inventory; its normalized-transcript check; its disjointness; the technical stop for its missing inventory; and section 7 item 4 for it. None is limited, waived or reinterpreted here.
- **Pilot and boundary/margin material:** the 2026-12-20 pilot and boundary-margin amendments, as written.
- The English-only language screen and pre-inference English audit; the privacy and no-publication rules; the single-judge limitation; the no-composite rule; section 7 items 1, 2, 3, 5, 6, 7 and 8; the reviewed-merge condition; and every obligation in section 5 of the 2026-12-19 amendment.

### Later identification

- If an unresolved output is later established to be used #104 held-out pool material, the used-pool requirements above apply as written. This amendment adds no new rule for that case.
- If it is later established to be pilot, boundary-development or margin-development material, the 2026-12-20 amendment for that material applies as written.
- This amendment creates no rule for completed studies, reports or re-analysis. The existing reporting rules apply, and this amendment adds none.

### Limitations and constraints

- **Unknown overlap.** Overlap between the pool and the source material of unresolved outputs, if any, is unknown and unmeasured. This amendment does not claim that such material is absent from the pool or from any inventory. The sample is not demonstrably independent of that material, and no independence is claimed.
- **No tuning.** Unresolved outputs are not used to select clips, or to tune the study design, targets, margins, cut settings, sample rules or metrics. No parameter changes in response to them, and the no-tuning rule of the 2026-12-20 amendments applies to them. This amendment makes no assertion about how the outputs were produced or tuned.
- **Descriptive only.** This amendment adds no numerical gate, threshold, sample-size requirement, pass/fail label or qualification criterion. The 2026-12-19 plain-number rules apply.
- **Private data.** Output identities, paths, hashes, transcripts, judgments, outputs and inventory contents stay private and outside the repository. Results are published only after the separate publication approval required by the 2026-12-19 amendment.

### Effective on reviewed merge

Before the reviewed merge of this amendment, every text it names applies in full, and no held-out selection or inference may begin under this amendment. Upon that merge, the superseded rules above apply to unresolved outputs only. The 2026-12-19 study may proceed only if every section 7 precondition is met, with item 4 read as amended here for unresolved outputs and as amended by the 2026-12-20 amendments for their material.

## Amendment (2026-12-20): unsupported-file discovery

**Status: dated amendment, effective only from the reviewed merge of the docs change that records it.** It clarifies how the 2026-12-19 descriptive single-arm study treats known unsupported-format audio files and reader-unclassifiable or invalid files found while building the installed-game inventory. It also states how that differs from an unsupported or unknown PCM format that reaches screening or later study. The maintainer approved omitting known unsupported-format files during root discovery, and approved a provisional root probe. The provisional probe is complete, having run in parallel with the review of this docs change. It is inventory only and is not held-out selection or inference. Its seeded candidate list, which records order only, and its pre-screen gate are privately staged. Their root eligibility and allocation are superseded by the root methodology below. No clips have been selected, no model has been run, and no language-screen output or quality output has been inspected. Private details stay outside the repository. This amendment records no held-out selection, inference, listening, scoring, result, qualification, clearance, model adoption or activation, release, production change, or publication approval. Each of those requires its own decision. [#104](https://github.com/heaje/muteinous/issues/104) remains open. Before this amendment merges, the 2026-12-19 and frozen texts apply in full, and no held-out selection or inference may begin.

### Scope and precedence

- This amendment applies only to the 2026-12-19 descriptive single-arm study. It clarifies the unsupported-PCM item of the Stops list for root discovery and inventory probing, as stated below. It also states the root-eligibility and allocation methodology in its root section. It changes nothing else.
- **Explicit precedence with the Stops bullet (section 2 of the 2026-12-19 amendment).** Upon its merge, for root discovery and inventory probing only, this amendment governs over the item "an unknown or unsupported PCM format" to the extent stated in discovery rule 2: omitting a known unsupported-format file, or a reader-unclassifiable or invalid file, under these rules is not, by that omission alone, a technical stop. This precedence does not extend to any other Stops item. Discovery ineligibility under rule 2 is a separate discovery rule. This amendment does not govern that item for any unknown or unsupported PCM that reaches screening or later study, where the item applies exactly as written.
- Every other item in the Stops bullet, and its rules that no stop may rest on interim judgments, trends or partial results, stay in force unchanged. Nothing here weakens any other stop.
- **Closed stop list.** The enumerated technical stops in the Stops bullet are a closed list, and this amendment neither adds to nor removes an item from it. An operator refusal, meaning an operator's decision not to perform a step, and an operator cancellation are operator actions. They are not enumerated technical stops and are not counted as them.
- Nothing here changes the exclusion, disjointness, English-only language screen, privacy or publication requirements of the 2026-12-19 amendment or the frozen text.

### Discovery rules

1. **Known unsupported format and supported candidate.** A file is a known unsupported format when the existing project WAV reader, [`WAVReader`](../src/muteinous/plugins/video_games/formats/audio/wav.py), classifies it as unsupported (its `UnsupportedFormat` outcome), whether that outcome arises while parsing the header or during full decode validation. Malformed, truncated and other failed reads are not known unsupported formats; they are handled under rule 2. A read that is cancelled is an operator action under rule 5. Integer PCM at 8, 16, 24 or 32 bits per sample is the supported candidate class for discovery, as the project WAV reader classifies it. The input check of the production research cut path (the opt-in adapter in [`listen_cuts.py`](../benchmarks/speech_reference/listen_cuts.py)) accepts uncompressed integer PCM of 1 to 4 bytes per sample. This amendment does not test or claim compatibility of that path with any header variant, including WAVE_FORMAT_EXTENSIBLE headers, and does not change either reader.
2. **Validation, counting and ineligibility.** Root discovery may fully decode a candidate with the project WAV reader to validate it. Validation writes no output and converts nothing. A file that the reader fully validates as integer PCM at 8, 16, 24 or 32 bits is a validated PCM file. A validated PCM file that is over 120 seconds or contains no audio frames is ineligible under count (c) below; any other validated PCM file is a structurally valid candidate. Discovery cannot identify every invalid header in advance; such files are found by the reader's validation. Every file that is not a structurally valid candidate is ineligible for discovery and is omitted from the candidate inventory. Omitted files are counted in aggregate under three distinct counts: (a) known unsupported-format files, meaning files the reader classifies as unsupported under rule 1; (b) reader-unclassifiable or invalid files, meaning files the reader classifies neither as a validated PCM file nor as a known unsupported format, including headers rejected at parse time, structural or content failures, and unreadable files; and (c) validated PCM files that are over 120 seconds or contain no audio frames. The 120-second limit is the same predeclared pre-inference ineligibility rule of the 2026-12-19 amendment. Omitted files are never sampled and do not count as eligible content for per-root allocation or for the eligible-root count. Ineligibility under this rule is a discovery outcome; it engages a Stops item only where that item applies as written to the outcome.
3. **No conversion.** Discovery must not convert, transcode or repair any file to make it usable. Decoding is for validation only.
4. **No quality inspection or tuning.** Omission and ineligibility are decided only by the format, header, decode, readability, emptiness and limit classifications in rules 1 and 2. Discovery does not judge decoded audio for quality, content, language, loudness, clipping, noise or speech, and counts and omitted files are not used to tune selection, sampling, targets, cut settings, margins or metrics. The later English-only language screen is unchanged and is not part of discovery. The path and content-hash exclusions and the 120-second limit are identity and duration checks, and they are quality-neutral.
5. **Operator actions and enumerated stops.** An operator refusal or cancellation is an operator action, not an enumerated technical stop, and this amendment does not change what it does. A timeout, a provenance or lineage failure, and the other enumerated items of the Stops bullet continue as written during discovery. This amendment neither adds to nor removes items from that closed list.
6. **Unsupported or unknown PCM reaching study remains a stop.** An unsupported or unknown PCM file that reaches screening or any later study stage triggers the unknown or unsupported PCM item of the Stops bullet, which ends the affected phase as that bullet states. An earlier omission does not waive that stop, and this amendment does not permit an unsupported file to be sent to screening or study.
7. **Disclosure.** Private per-root information may stay private. Public reporting is aggregate only, for example one total each for known unsupported-format files, reader-unclassifiable or invalid files, and validated PCM files over 120 seconds or containing no audio frames. No file names, titles, paths, roots, hashes, or per-root or per-file lists appear in the repository or in any published output. Omitted files are not treated as covered, censored, qualified or measured, and the study makes no coverage claim about them. Any finer private record stays outside the repository.

### Root eligibility and allocation (superseded provisional methodology)

- **Superseded.** The earlier provisional probe used a predeclared private minimum of 20 validated candidates per root, together with a seeded candidate list and a pre-screen gate that were privately staged. That minimum, that list and that gate are provisional and are superseded for root eligibility and allocation by the methodology below. None is a study rule, and none is used to select clips. The historical seeded list contains an allocation superseded by the methodology below; no clips were finalized from it.
- **Eligible root.** For the Games bullet of the 2026-12-19 amendment and the Stops bullet, an eligible root is one with at least one structurally valid candidate after exclusions. Exclusions here means the path and content-hash exclusions, the 120-second limit, and the omissions in discovery rule 2. No per-root minimum above one applies.
- **Allocation.** The 60 selected English speech clips are allocated across eligible roots as evenly as possible, limited by each root's capacity. Where a root cannot supply its share, the shortfall is documented with reasons, as the Games bullet requires. The allocation is recorded privately, as that bullet also requires. The new allocation must be privately recorded before selection.
- **Decision timing.** This methodology was decided after the structural counts were available and before any model output, language-screen output or quality output was inspected. No clips have been selected and no model has been run. This amendment records no approval beyond those stated above.
- **Stops and limits unchanged.** The closed Stops list is unchanged, and its stop for fewer than three eligible installed-game roots applies to roots as defined above. The path and content-hash exclusions and the 120-second limit apply to every candidate, including validated candidates. They are quality-neutral identity and duration checks that do not depend on audio quality, language, content or model output. Nothing here alters them.
- **Before selection.** The corrected root set, allocation and staged candidates must be regenerated, or independently verified, under the merged rules of this amendment before selection. Artifacts produced only under the superseded 20-candidate minimum do not qualify. This requirement does not require the provisional runs already authorized in parallel to start after the merge.

### Limitations

- **Classification-only omission.** Omitted known unsupported-format files may contain speech or other audio. This amendment makes no claim about their content, and the omission is not a finding about them.
- **Not a study gate.** The superseded 20-candidate minimum of the earlier provisional probe is not a numerical pass/fail gate for the study. This amendment adds none. The 2026-12-19 plain-number and privacy rules still apply.
- **No silent recharacterization.** This amendment does not recharacterize the earlier probe, its seeded list, its pre-screen gate or its minimum as study rules. Any change in how they are read must be stated in a dated, reviewed change.

### Still required

This amendment waives none of the following:

- The Stops bullet for every stage other than the root-discovery omission in discovery rule 2, including the unknown or unsupported PCM item for screening and later study, and every other Stops item.
- The closed Stops list during discovery, as governed by discovery rule 5, including timeout and provenance or lineage failure. Operator refusals and cancellations are operator actions under that rule.
- The path and content-hash exclusions and the 120-second limit, for every candidate, including validated candidates; they are quality-neutral.
- The Stops item for fewer than three eligible installed-game roots, applied to roots as defined in the root methodology above.
- The English-only language screen and pre-inference English audit.
- The exclusion and disjointness requirements, as amended by the 2026-12-20 amendments for their material.
- Section 7 items 1 to 8 and the reviewed-merge condition.
- The privacy and no-publication rules, the single-judge limitation, the no-composite rule, and every obligation in section 5 of the 2026-12-19 amendment.

### Effective on reviewed merge

Before the reviewed merge of this amendment, the Stops bullet applies in full at every stage, including root discovery. The completed provisional root probe remains provisional until that merge, and before the merge its results do not establish omission or ineligibility under this amendment. No held-out selection or inference may begin under this amendment. Upon that merge, the discovery rules above apply, with discovery rule 5 and the Stops item for screening and later study unchanged. Upon that merge, confirmation of the structural discovery counts and of the root methodology above under the merged wording is permitted before any further study step. The earlier provisional probe, seeded list, pre-screen gate and 20-candidate minimum are superseded for root eligibility and allocation and are not confirmed as study rules. The 2026-12-19 study may proceed only if every section 7 precondition is met.

## Annotation specification (historical v1 and approved v2)

Use one annotator, blind to model output, with no pre-filled transcript. Annotate verbatim using natural transcript entry; the tool derives word records. See the [approved interface design and v2 contract](speech-reference-interface.md). The example below describes historical v1 records, not the required interface. Hyphenated compounds such as “well-known” are one row because the recognizer emits them as one word; phrases the recognizer splits into two words, such as “New York” or “forty two”, should be two rows. Each word row must contain at least one letter or digit; punctuation-only rows are rejected for complete English annotations. Transcript rows and clip labels are required; hand-placed word times are optional and may be skipped. Normalize references and hypotheses using casefolded alphanumeric tokens, dropping punctuation and underscores, and permitting an internal apostrophe; compare whole token lists and allow documented name-equivalence alternatives. Tag fillers. Uncertain words are counted (total and number matched) and excluded from the WER denominator; they do not have a separate error rate. Digits are not expanded, so a hypothesis digit string against a spelled-out reference is an error (known v1 limitation). The wav2vec2 aligner's vocabulary rejects accented characters; clips with accented reference words, including proper names, may fail in reference-aligned mode.

Word times are optional. If any are supplied, the scorer reports timing only for clips where every non-uncertain reference word is timed; other clips are counted under `timing_not_annotated`. If none are eligible, the timing section says “no human timing reference annotated.” Historical v1 supports optional overlap spans with intelligibility; v2 does not require marking overlap spans or identifying individual speakers.

Each clip receives applicable content, language (`english`, `unsupported`, `mixed`, or `unknown`), one/multiple/unknown speaker classification, yes/no/unknown overlap, non-speech kind, and a quality note. No exact speaker count or overlap spans are required. The following schema 1 example is historical; schema 2 is used by the new interface.

```json
{
  "schema": 1,
  "clip_id": "opaque-id",
  "status": "complete",
  "content": "speech",
  "language": "english",
  "non_speech_kind": null,
  "speaker_count": 1,
  "overlap": false,
  "overlap_spans": [{"start": 0.0, "end": 0.5, "intelligible": true}],
  "quality_note": "",
  "words": [
    {
      "text": "example",
      "start": 0.2,
      "end": 0.7,
      "uncertain": false,
      "filler": false,
      "alternatives": []
    }
  ],
  "annotated_at": "ISO-8601 timestamp"
}
```

Only complete annotations are scored. Times are clip-relative seconds. A manifest maps opaque clip IDs to private source records and strata; keep the manifest and all annotations private and outside the repository.

### Annotator limitation

The maintainer chose neither a second annotator nor a retest in 2026-12. Annotator noise is therefore unmeasured. Optional manually entered timing results are provisional differences from one annotator's marks, not human consensus. Listening judgments are also from one annotator. No numeric timing acceptance threshold is justified. On 2026-12-11, the maintainer confirmed that listening judgments replace hand-placed boundaries for #104; #120 reviewer confirmation was outstanding as of 2026-12-17. The single-annotator caveat still applies.

## Phases and evidence

1. **Pilot:** the sampler, runner, scorer, and listening-cut preparation/summary tools were used on private pilot data; its aggregates remain unpublished. This is separate from the 2026-12-19 boundary-development evidence ([record](speech-boundary-research-2026-12.md)), which is not #104 qualification or held-out evidence. Local pages used for the pilot are not part of this repository. An inverted pre-cut fade in generated pilot cuts could produce clicks and potentially affect judgments; the defect is fixed, but impact on existing judgments is unknown, so they remain provisional. This does not establish validation on real audio or significance, and does not select a retest. `--head-ms` and `--tail-ms` are plain parameters (default 0), not recommendations; #124 owns margin choices. Pilot data is burned and not reused for held-out scoring. **Dated note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, for the 2026-12-19 study, pilot overlap is possible and unmeasured as that amendment states; this statement is not a disjointness claim for that pool.
2. **Criteria freeze:** the dated criteria freeze is recorded above; amend it only by a dated, reviewed change before inspecting held-out model output.
3. **Held-out scoring and listening:** score once against the frozen criteria. Use the maintainer's 2026-12-17 standing authorization for local qualification runs on installed-game audio. Use the implemented prepare and summarize tools with the accepted local judging interface on chosen English targets for both model-recognized transcripts and reference-transcript alignment. Record privately the exact protocol revision, model artifact file hashes (recorded manually by the maintainer because `run.json` omits artifact file hashes), preparation identity (`numpy-kaiser-polyphase v2`), device, worker/thread settings, and configured cut margins. `run.json` records the dataset fingerprint and hypothesis-file hash. Paired selection is restricted to clips where all compared runs produced the same normalized full word sequence; this conditions the sample and paired results do not represent the unrestricted clip population.

   **Dated note (2026-12-19; not part of the 2026-12-17 text above):** for the 2026-12-19 single-arm study, this phase is governed by the [2026-12-19 amendment](#amendment-2026-12-19-descriptive-single-arm-listening-design), effective on merge of [PR #195](https://github.com/heaje/muteinous/pull/195). The maintainer's 2026-12-19 #104 direction authorizes audio from any installed game for #104 study work; it is not a new general authorization and does not authorize publication, which still requires separate approval. The 2026-12-17 standing authorization above is retained as history.

4. **Publication:** publish aggregates only after maintainer approval. Describe failure examples by category only; do not publish transcripts, clip IDs, or paths.

## Metrics and decision rules

Report dimensions separately; never combine them into a composite.

Recognition metrics (headline and sensitivity WER, exact-line rate, and fully-missed English lines) and
ASR timing include only complete annotations for English speech clips whose
ASR-mode hypothesis is assessed `speech-recognized` or
`no-speech-recognized`. Thus headline WER excludes English speech the gate
skipped, returned silent, or failed (as documented). The criteria freeze defines
sensitivity WER for these clips; as of 2026-12-17 the scorer did not implement
that metric. Reference-aligned hypotheses contribute to timing only.
`recognition_excluded` counts only complete English-speech clips in ASR mode
that produced no recognition result; these are never silently counted as
deletions. Non-speech, unsupported-language, and reference-aligned outcomes
have their own counters. Report how many English clips produced no recognition
result. `nonrecognition_insertions` counts hypothesis words from non-speech and
unsupported/mixed/unknown-language clips, separately from clip counts; these
words do not enter WER. A zero reference-word denominator
has a null rate.

Implemented WER stratum fields: `insertions` is the recognition alignment insertion count only, the same term that enters the WER numerator; it does not include non-recognition hypothesis words. `nonrecognition_insertions` is a separate count of hypothesis words from non-speech or non-English scored clips in ASR mode; non-failed reference-aligned records for such clips are rejected. The scorer permits a failed reference-aligned record for a non-applicable clip as coverage, but failed records carry no words and therefore add zero. Counted nonrecognition words never enter `wer`, `n_words`, or the numerator. The top-level `metrics.wer.nonrecognition_insertions` equals the `all-scored` stratum's value. Stratum `n_clips` and `small_n` (`true` when `n_clips` is below 5) count every scored record in the stratum, including `not-assessed` and `failed` records; they do not measure the recognition-eligible sample, which is reflected in `n_words` and `wer_applicable`. A stratum with no recognition-eligible clips has zero `n_words`, `wer_applicable` false, and a null `wer`; a zero `n_words` also gives a null `wer`. Counters default to zero. The non-speech and unsupported-language rates and silence recall exclude `not-assessed` records; WER excludes them as well. Those records remain in coverage counts (`assessment_kinds`, `non_speech_records`, `unsupported_language_records`, and stratum `n_clips`). Non-speech kinds appear only when at least one assessed ASR clip exists for them, so their rates are never null; `silence_recall`, `speech_recognized_rate`, and `mean_words` are null when their denominators are zero. The `nonrecognition_insertions` count is not filtered by assessment kind; the runner emits no hypothesis words for `not-assessed` or `failed` records, so in practice these contribute zero.

Corrections in the scorer mean aggregates produced before them may differ from earlier pilot reports: stratum `insertions` previously included non-recognition hypothesis words, and non-speech, silence-recall, filler, and unsupported-language counts and rates previously included `not-assessed` records. Do not compare earlier pilot reports field-for-field without re-scoring. Because these corrections change the meaning of existing fields (`insertions` is alignment-only, and `not-assessed` records are excluded from the non-speech, unsupported-language, and silence-recall denominators), the score aggregate output is `schema` 2. Historical schema 1 aggregates remain on disk; distinguish them by their `schema` value (1 or 2) before comparison, and do not re-label them. The sibling listening cut-usability aggregate is also `schema` 2; there is no in-repo consumer of either aggregate. This is an implementation correction with a schema bump; it does not alter the methodology, thresholds, or qualification status.

Uncertain words are excluded from the proper-noun error rate as well as the WER
denominator. Reference-aligned clips over the aligner's limit are
`not-assessed` and reported under coverage, not as timing errors.

Optional word-boundary timing is computed only for clips where every
non-uncertain reference word has a time, and on edit-matched reference words
within those clips: deleted, inserted, and substituted words are excluded from
boundary metrics. For matched words whose hypothesis times are null, the scorer
evenly interpolates imputed times between neighboring matched reference
boundaries, using clip edges when no neighboring matched reference is present.
These imputed times contribute to timing-error summaries; `unplaced_matched_words`
and `unplaced_share` report their count and share among matched words. Other
clips increment `timing_not_annotated`; if no clip is eligible, the timing
section says “no human timing reference annotated.”

The measurable strata are English speech; clean single speaker (English speech,
one confirmed speaker, confirmed no overlap); overlap; multi-speaker; unknown speaker and unknown overlap; bark (under 1 second); long
(at least 10 seconds); over 120 seconds; unsupported/mixed/unknown language;
non-speech by kind; and `has-alternatives` (a proxy for proper names that also
includes any spelling variant). Vocal effort in speech and sound under speech
are not measurable in v1 because the annotation schema has no field for them;
`vocal-effort` is a non-speech kind only. The sampler cannot guarantee stratum
coverage. Check each stratum after annotation; targeted resampling or a schema
extension may be needed before selecting/finalizing the held-out set.

| Dimension | Report |
| --- | --- |
| Recognition | WER with substitutions/deletions/insertions from edit-distance alignment, by stratum; proper-noun error rate; exact-line rate; fully-missed lines; uncertain-word total and matched counts (uncertain words are excluded from the WER denominator and have no separate error rate). |
| Timing / cut usability | Primary timing-quality assessment is listening to cuts, not millisecond boundary accuracy. For chosen English targets, choose words with at least three letters (both modes/all aligners), and judge target residue (`none`, `start`, `end`, `both`, `most`, `unknown`) and neighbor damage (`no`, `before`, `after`, `both`, `unknown`); report clean-cut rate (target not audible and no neighbor damage), residual-word rate, and neighbor-damage rate overall and by target-span duration and clip-duration bucket, with `small_n` flags, separately for model-recognized transcripts and reference-transcript alignment. Cuts use configured fixed margins (default 0), recorded in the output; the parameters are not recommendations. Each metric uses its own known-answer denominator (both known for clean cut); unknowns and denominator counts are reported. Optional selectively collected human boundaries are supplementary diagnostics. The approved #162 design conceals model identity during listening, but not the audible cut, and listening measures cut usability, not boundary accuracy. Judgments are from one annotator; existing pilot judgments additionally remain provisional because of the fixed pre-cut fade defect. The scorer's optional word-boundary metrics are reported only when every non-uncertain reference word on a clip has a time; otherwise count the clip under `timing_not_annotated`. If no clips are eligible, the timing section says “no human timing reference annotated.” |
| Alignment mode | Report listening cut-usability results for both model-recognized transcripts and reference-transcript forced alignment. The latter isolates the aligner given equivalent input/targets; select paired targets with `--paired-with`, refusing non-equivalent occurrences. |
| Difficult audio | Report overlap/multi-speaker behavior separately. For unsupported language, report the rate of speech-recognized output (expected to be high); a coverage warning is input per D51/D52, not an ASR defect. |
| Non-speech | False-positive rate by kind under the default no-op gate, filler counts, and silence recall. |
| Coverage | Counts per assessment kind, including `not-assessed`, `failed`, and `bounded_output`; report unaligned hypothesis-word share separately for each timing mode. |
| Resources | RTF by duration bucket and overall peak working set from `run.json` only; per-clip memory is not recorded. Also report production-default workers and audio limit from the [speech guide](speech-recognition.md#scheduled-speech-analysis-job), and thread/worker determinism. |

Recognition, coverage, non-speech, unsupported-language, and listening cut-usability results remain separate dimensions; the comparative recognition, coverage, and listening gates are defined in the criteria freeze above. Optional manual word-time metrics are report-only and provisional. A failed gate is a valid outcome, not grounds to tune on the held-out set.

### Deviation from issue wording

Issue #104 calls for human-reference transcripts and timing/boundary evaluation. 120-D03 C requires completing #104 before NeMo adoption; it does not itself specify hand-placed boundaries. On 2026-12-11, the maintainer confirmed that listening judgments replace hand-placed boundaries for #104; #120 reviewer confirmation was outstanding as of 2026-12-17. The single-annotator caveat still applies.

The listening stage overlaps the #124 listening protocol but does not set margins, caps, or edit policy; #124 owns those.

## Privacy and tools

All audio, source paths, manifests, annotations, transcripts, and per-clip outputs remain private and outside the repository. Retain only approved aggregates, with no transcripts, clip IDs, or paths.

The sampler, runner, scorer, and listening-cut preparation/summary tools are implemented under [`benchmarks/speech_reference/`](../benchmarks/speech_reference/README.md); see the harness instructions for their workflow. The local interface was accepted and merged in [PR #166](https://github.com/heaje/muteinous/pull/166); #162 closed 2026-12-18 after its CI failure was addressed in [PR #181](https://github.com/heaje/muteinous/pull/181) and the maintainer accepted the independent-review coverage limit ([closure](https://github.com/heaje/muteinous/issues/162#issuecomment-7831163369)). This protocol does not itself establish held-out qualification; see [#104](https://github.com/heaje/muteinous/issues/104) and the evidence record for qualification status. The pilot used throwaway local pages, not part of this repository. A fixed inverted pre-cut fade defect could have affected pilot listening judgments; impact on existing judgments is unknown, and they remain provisional. This protocol does not establish held-out qualification or real-audio validation.

| Tool | Responsibility |
| --- | --- |
| Sampler | Seeded stratification by folder group and duration bucket; `--exclude-manifest` excludes by source path and content hash. |
| Annotation data | Private schema 1 historical and schema 2 interface records; draft records are excluded. |
| Hypothesis runner | ASR or reference-aligned mode using installed models; per-clip output stays private. |
| Scorer | Scores annotations and hypotheses and emits aggregate JSON/optional Markdown reports. |
| Cut-usability listening tools | `listen_cuts.py prepare` creates private cut/original WAVs and `items.json` for the local judging interface; `listen_cuts.py summarize` reads historical judgments or separate `--judgments-dir` and reports aggregate clean-cut, residual, and neighbor-damage rates by target-span duration and clip-duration bucket, with `small_n` flags and no words, IDs, or paths. |

## Open items for maintainer

- #162 interface acceptance and independent verification remain separate from held-out qualification. The 2026-12-19 development study used no #104 held-out pool; qualification status is tracked in #104 and the evidence record.
- #120 reviewer confirmation that replacing hand-placed boundaries with listening cut-usability judgments was tracked in #120; the maintainer confirmed this approach on 2026-12-11. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](speech-boundary-research-2026-12.md)).
- Existing listening judgments remain provisional because of the fade fix; its impact is unknown. No retest was chosen as of 2026-12-17; any reconsideration, further real-audio validation, and target selection require separate decisions; agree configured margins with #124 (parameters, not recommendations).
- Verify AlignBench release and exact terms before any use.
- Confirm the privately authorized installed-title list.
- Note: the item above is superseded for the 2026-12-19 study by the maintainer's 2026-12-19 #104 direction, which authorizes audio from any installed game for #104 study work; see the amendment's Games bullet. The original item is retained as history.
- NeMo CTC INT8 runner selection was implemented but unverified on real models as of 2026-12-17. Criteria are frozen in the dated section above; current qualification and held-out inspection status is tracked in #104 and the evidence record.
- Native Linux/macOS inference and other hardware were unverified as of 2026-12-17; see #104 for live verification status.
- Silero is not covered.
- The 2026-12-19 descriptive single-arm amendment takes effect on merge of [PR #195](https://github.com/heaje/muteinous/pull/195) and requires every section 7 precondition before held-out selection or inference. #104 remains open. The [2026-12-20 amendment](#amendment-2026-12-20-pilot-inventory-limit), once merged, limits the pilot-inventory stop and pilot disjointness for that study only; its section 7 item 4 is read as amended for pilot material. The [2026-12-20 boundary-margin amendment](#amendment-2026-12-20-boundary-margin-inventory-limit), once merged, likewise limits the boundary-development and margin-development inventory stop and disjointness for that study only; section 7 item 4 is read as amended for that material. The [2026-12-20 unresolved-provenance amendment](#amendment-2026-12-20-unresolved-provenance-validation-outputs), once merged, governs only unresolved validation outputs as it defines them, supersedes the listed texts only for them, and leaves the used held-out pool requirements unchanged.
