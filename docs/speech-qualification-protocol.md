# Human-reference speech qualification — Issue #104

**Status: protocol draft; no thresholds frozen; pilot only (private, unpublished); no held-out data collected**

## Purpose and scope

This protocol specifies a human-reference assessment of natural-speech recognition, word timing, and analysis coverage. It is a design, not evidence or a claim of qualification. It does not establish production readiness, censorship quality, multilingual support, or adoption of another aligner.

SAPI/synthetic fixtures from [`scripts/qualify_speech.py`](../scripts/qualify_speech.py), the earlier 20-line listening check, and the 30-target marks in the [aligner evaluation](aligner-replacement-evaluation.md) are **not human reference**. Completing this work is required by #120's NeMo adoption gate (120-D03 C), but does not itself approve adoption or implementation. #124 remains the owner of censorship-boundary margins, caps, and edit policy; this protocol's listening stage evaluates cut usability without taking over those decisions. #105 provenance/runtime work and #82 throughput work are not taken over.

## Corpus and authorization

The primary corpus may use privately recorded voice lines from any currently installed titles the maintainer authorizes. Record privately; never name titles publicly. No audio downloads or external data access are authorized by this protocol.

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

The sampler stratifies by folder and duration only, so the content strata above are assigned by annotation labels; it cannot guarantee their coverage. Check coverage per stratum after annotation; meeting a minimum may require targeted resampling or a schema extension, and must be resolved before the held-out set.

Pilot and held-out sets must be disjoint by content hash and source path. The held-out set must never be inspected against model output before criteria are frozen.

## Annotation specification v1

Use one annotator, blind to model output, with no pre-filled transcript. Annotate verbatim. Write each spoken word as its own row. Hyphenated compounds such as “well-known” are one row because the recognizer emits them as one word; phrases the recognizer splits into two words, such as “New York” or “forty two”, should be two rows. Each word row must contain at least one letter or digit; punctuation-only rows are rejected for complete English annotations. Transcript rows and clip labels are required; hand-placed word times are optional and may be skipped. Normalize references and hypotheses using casefolded alphanumeric tokens, dropping punctuation and underscores, and permitting an internal apostrophe; compare whole token lists and allow documented name-equivalence alternatives. Tag fillers. Uncertain words are counted (total and number matched) and excluded from the WER denominator; they do not have a separate error rate. Digits are not expanded, so a hypothesis digit string against a spelled-out reference is an error (known v1 limitation). The wav2vec2 aligner's vocabulary rejects accented characters; clips with accented reference words, including proper names, may fail in reference-aligned mode.

Word times may be entered with the annotation page's optional **Show timing tools (optional)** checkbox, which is off by default and not persisted. If any are supplied, the scorer reports timing only for clips where every non-uncertain reference word is timed; other clips are counted under `timing_not_annotated`. If none are eligible, the timing section says “no human timing reference annotated.” Mark overlapping speech with spans and intelligibility. Include an intelligibility flag for each overlap span.

Each clip receives content, language (`english`, `unsupported`, `mixed`, or `unknown`), speaker count, non-speech kind, overlap, and a quality note. Store one `<clip_id>.json` per clip:

```json
{
  "schema": 1,
  "clip_id": "opaque-id",
  "status": "draft",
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

`status` is `draft` or `complete`. Times are clip-relative seconds. A manifest maps opaque clip IDs to private source records and strata; keep the manifest and all annotations private and outside the repository.

### Annotator limitation

There is no second annotator and no retest: the maintainer chose neither in 2026-12. Annotator noise is therefore unmeasured. Per-word hand-placed boundaries are not collected: on 2026-12-11, the maintainer confirmed that listening judgments replace hand-placed boundaries for all words for #104. Afterwards, the maintainer added graphical marks of only the silenced target words on the original waveform, before the cut can be heard. The marks are not blind to the target word or transcript context. Listening judgments and marks are from one annotator, not human consensus. No numeric timing acceptance threshold is justified. #120 reviewers have yet to confirm the whole deviation, including the added marks; the single-annotator caveat still applies.

## Phases and evidence

1. **Pilot (~60 clips across strata):** the sampler, annotation page, hypothesis runner, and scorer have been run once on a private pilot (unpublished). Two private listening pilot sets have also been prepared and judged; their aggregate summaries remain private and unpublished. A later independent review found an inverted pre-cut fade in generated pilot cuts, capable of producing clicks and potentially affecting judgments. The code fix was reviewed, but the impact on existing judgments is unknown; they remain provisional and have not been rerun. This does not establish validation on real audio or significance, and does not select a retest. `--head-ms` and `--tail-ms` are plain parameters (default 0), not recommendations; #124 owns margin choices. Pilot data is burned and not reused for held-out scoring.
2. **Criteria freeze:** date and commit a revision of this document, including numeric gates, before inspecting held-out model output.
3. **Held-out scoring and listening:** score once against the frozen criteria. After pipeline runs, use the implemented prepare, judgment, and summarize workflow on chosen English targets for both model-recognized transcripts and reference-transcript alignment. Record privately the exact protocol revision, model hashes (recorded manually by the maintainer because `run.json` omits file hashes), preparation identity (`numpy-kaiser-polyphase v2`), device, worker/thread settings, and configured cut margins.
4. **Publication:** publish aggregates only after maintainer approval. Describe failure examples by category only; do not publish transcripts, clip IDs, or paths.

## Metrics and decision rules

Report dimensions separately; never combine them into a composite.

Recognition metrics (WER, exact-line rate, and fully-missed English lines) and
ASR timing include only complete annotations for English speech clips whose
ASR-mode hypothesis is assessed `speech-recognized` or
`no-speech-recognized`. Thus headline WER excludes English speech the gate
skipped, returned silent, or failed (as documented); whether to add a
sensitivity figure counting these clips is a maintainer decision before
criteria freeze. Reference-aligned hypotheses contribute to timing only.
`recognition_excluded` counts only complete English-speech clips in ASR mode
that produced no recognition result; these are never silently counted as
deletions. Non-speech, unsupported-language, and reference-aligned outcomes
have their own counters. Report how many English clips produced no recognition
result. Non-speech and unsupported/mixed/unknown-language clips report clip and
hypothesis-word counts (insertions), not WER. A zero reference-word denominator
has a null rate.

Uncertain words are excluded from the proper-noun error rate as well as the WER
denominator. Reference-aligned clips over the aligner's limit are
`not-assessed` and reported under coverage, not as timing errors.

Optional word-boundary timing is computed only for clips where every
non-uncertain reference word has a time, and on edit-matched reference words
within those clips: deleted, inserted, and substituted words are excluded from
boundary metrics. Matched words whose hypothesis times are null use a fixed
uniform fallback. Other clips increment `timing_not_annotated`; if no clip is
eligible, the timing section says “no human timing reference annotated.”

The measurable strata are English speech; clean single speaker (English speech,
one speaker, no overlap); overlap; multi-speaker; bark (under 1 second); long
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
| Timing / cut usability | Primary timing-quality assessment is the implemented listening tool, not per-word hand-placed boundaries or millisecond boundary accuracy. For chosen English targets, judge target residue (`none`, `start`, `end`, `both`, `most`) and neighbor damage (`no`, `before`, `after`, `both`); report clean-cut rate (target not audible and no neighbor damage), residual-word rate, and neighbor-damage rate overall and by target-span duration and clip-duration bucket, with `small_n` flags, separately for model-recognized transcripts and reference-transcript alignment. Per-word hand-placed boundaries are not collected: listening judgments replace them for all words (maintainer-confirmed for #104 on 2026-12-11). Afterwards, the maintainer added graphical human-reference marks of the silenced target words only, on the original waveform and before the cut can be heard. Marks supplement rather than replace listening judgments; the target word and transcript context are visible, so marking is not blind to either. This remains one annotator, and is not human consensus. Cuts use configured fixed margins (default 0), recorded in the output; the parameters are not recommendations. The marks partly address the possible #120 reviewer request for a small hand-marked subset, but only if reviewers accept them. The whole deviation, including marks, still awaits #120 reviewer confirmation. |
| Alignment mode | Report listening cut-usability results for both model-recognized transcripts and reference-transcript forced alignment. The latter isolates the aligner and enables apples-to-apples comparison for #120. |
| Difficult audio | Report overlap/multi-speaker behavior separately. For unsupported language, report the rate of speech-recognized output (expected to be high); a coverage warning is input per D51/D52, not an ASR defect. |
| Non-speech | False-positive rate by kind under the default no-op gate, filler counts, and silence recall. |
| Coverage | Counts per assessment kind, including `not-assessed`, `failed`, `bounded_output`, and unaligned-word share. |
| Resources | RTF by duration bucket and overall peak working set from `run.json` only; per-clip memory is not recorded. Also report production-default workers and audio limit from the [speech guide](speech-recognition.md#scheduled-speech-analysis-job), and thread/worker determinism. |

Recognition, coverage, non-speech, unsupported-language, and listening cut-usability criteria are numeric gates to set after the pilot and freeze before held-out scoring (each: **TBD at freeze**). Optional manual word-time metrics are report-only and provisional. A failed gate is a valid outcome, not grounds to tune on the held-out set.

### Deviation from issue wording

Issue #104 and 120-D03 call for human-reference transcripts and boundaries/timing. On 2026-12-11, the maintainer confirmed that listening judgments replace per-word hand-placed boundaries for all words for #104. Afterwards, the maintainer added graphical marks of only the silenced target words on the original waveform, before the cut can be heard; marks are not blind to the target word or transcript context. These marks partly address the possible #120 reviewer request for a small hand-marked subset, but only if reviewers accept them. #120 reviewers still need to confirm the whole deviation, including the added marks. The single-annotator caveat still applies.

The listening stage overlaps the #124 listening protocol but does not set margins, caps, or edit policy; #124 owns those.

## Privacy and tools

All audio, source paths, manifests, annotations, transcripts, and per-clip outputs remain private and outside the repository. Retain only approved aggregates, with no transcripts, clip IDs, or paths.

The sampler, annotation tool, hypotheses runner, scorer, and cut-usability listening tool are implemented under [`benchmarks/speech_reference/`](../benchmarks/speech_reference/README.md); see the harness instructions for their workflow. The sampler, annotation page, hypothesis runner, and scorer have been run once on a private pilot (unpublished). Two private listening sets were prepared and judged; aggregate summaries remain private and unpublished. A review found and fixed an inverted pre-cut fade that could cause clicks and potentially affect judgments; impact on existing judgments is unknown, and they remain provisional. No rerun or real-audio validation is claimed.

| Tool | Responsibility |
| --- | --- |
| Sampler | Seeded stratification by folder group and duration bucket; `--exclude-manifest` excludes by source path and content hash. |
| Annotation tool | Blind capture of reference labels and verbatim transcript rows; optional word times, no model prefill. |
| Hypothesis runner | ASR or reference-aligned mode using installed models; per-clip output stays private. |
| Scorer | Scores annotations and hypotheses and emits aggregate JSON/optional Markdown reports. |
| Cut-usability listening tool | `listen_cuts.py prepare` creates private cut/original WAVs and `items.json`; `judge.py` serves a localhost judging page and saves judgments under `<items-dir>/judgments/<item>.json`; `listen_cuts.py summarize` reports aggregate clean-cut, residual, and neighbor-damage rates by target-span duration and clip-duration bucket, with `small_n` flags and no words, IDs, or paths. |

## Open items for maintainer

- A further independent review of the post-third-review scorer and listening fixes found bugs; the fixes were reviewed, but the entire harness has not been validated in-browser. No held-out qualification has occurred. Thresholds remain TBD.
- Confirm with #120 reviewers that replacing per-word hand-placed boundaries with listening judgments for all words, plus the subsequently added graphical marks of silenced target words only, is acceptable as a deviation from 120-D03 wording. The maintainer confirmed the listening replacement for #104 on 2026-12-11; reviewers have not confirmed the whole deviation, including the marks.
- Decide before criteria freeze whether to report a sensitivity figure counting English speech excluded from headline WER because the gate skipped it or analysis returned silent/failed.
- Existing listening judgments are provisional after the fade fix; impact is unknown. Any decision about retesting, real-audio validation, and target selection remains open; agree configured margins with #124 (parameters, not recommendations). Thresholds remain TBD.
- Verify AlignBench release and exact terms before any use.
- Confirm the privately authorized installed-title list.
- Confirm held-out-set size.
- Native Linux/macOS inference and other hardware remain unverified.
- Silero is not covered.
