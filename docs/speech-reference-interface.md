# Human-reference interface — approved design (#162)

Design approved by the maintainer on 2026-12-11. This specification controls the
replacement for the rejected pilot pages. It is a research tool, not the
production desktop application. The 2026-12-11 approval covers this design only;
it was not implementation acceptance or held-out qualification. The maintainer
subsequently accepted implementation head `74402c33`, merged in
[PR #166](https://github.com/heaje/muteinous/pull/166). [#162](https://github.com/heaje/muteinous/issues/162)
closed 2026-12-18 after the Windows CI failure was addressed in [PR #181](https://github.com/heaje/muteinous/pull/181) and the maintainer accepted the independent-review coverage limit ([closure](https://github.com/heaje/muteinous/issues/162#issuecomment-7831163369)).
Interface acceptance is separate from speech qualification; held-out work also requires frozen criteria and separate authorization.

| Decision | Approved behavior |
| --- | --- |
| UI-D01 | Loopback Python HTTP server; ordinary HTML/CSS/JS; no external services, dependencies, telemetry, or production integration. |
| UI-D02 | Focused single-item annotation and listening workspaces, separate progress/session dashboard, previous/next navigation. Final selection is Option B. |
| UI-D03 | Play/pause, restart, two-second jumps, position/duration, volume, pitch-preserving speed, waveform seek, region selection/play/loop/reset, zoom/fit/navigation, synchronized switching and sequential comparison. Stop on navigation; handle playback failures. |
| UI-D04 | Natural transcript entry, derived word records, independently editable uncertainty/filler flags and alternatives; preserve unrelated annotations, including repeated-word edits, without model transcripts or required timings. |
| UI-D05 | No preselected answers; conditional English/other/mixed/unknown, one/multiple/unknown speaker, yes/no/unknown overlap, non-speech kinds and optional notes. No exact speaker count or timed overlap requirement. English transcripts required only where applicable. |
| UI-D06 | Prominent target, free original/censored switching at same position, sequential comparison; independent residue and neighbor-damage answers including unknown, optional notes, no forced order. |
| UI-D07 | Optional initially hidden human boundary marking on original waveform, independent of predicted boundaries, draggable/resettable/removable, zoom and region playback; never required. Supplementary selective diagnostics only. |
| UI-D08 | Mouse-first; basic convenient keyboard shortcuts without typing/browser interference; no customizable system. |
| UI-D09 | Automatic validated draft persistence, explicit completion, skip/revisit/correct/resume, atomic publication, visible save state, stale-update refusal; corrections invalidate stale completed results. |
| UI-D10 | Separate dashboard with counts, progress, status filters, uncertain results, direct navigation and resume; isolate annotation/listening sessions; no model or performance disclosure. |
| UI-D11 | Seeded persistent mixed-model queue, private run/item mapping, opaque public UI identifiers, original waveform only (no model-derived overlays); equivalent targets needed for paired comparison. |
| UI-D12 | No practice mode or separate maintainer practice session. Technical verification on authorized or generated real-speech fixtures and available desktop browsers remains required; maintainer acceptance separate. |

## Data and interpretation

New interface annotations and runner hypotheses preserve the private manifest
and source-audio identities, with reference-aligned hypotheses bound to the
exact annotation used. Run metadata binds the hypothesis file. Mismatched
bindings are refused, and unbound historical records remain pilot-only; the
scorer and listening preparation/summary distinguish bound evidence from
historical unbound evidence without publishing private fingerprints.

Schema 1 annotations retain their historical integer counts and boolean overlap.
Schema 2 represents speech speakers as `speaker: "one" | "multiple" | "unknown"`
and overlap as `"yes" | "no" | "unknown"`; non-applicable classifications
are null. Drafts can contain unanswered fields. No invented counts. Known
historical counts map to their corresponding strata only at scoring time.
Unknown classifications have explicit strata and never qualify as clean
single-speaker speech.

Schema 1 judgments remain historical complete judgments. Schema 2 judgments
have an explicit draft/complete status, mandatory matching run ID, independently
nullable answers in drafts, and an additional `unknown` choice on each
question. Optional `human_boundary` is null or a finite ordered start/end
pair within clip duration, not an edit interval or a prediction. Aggregate
schema 2 reports the number of completed judgments, counts of unknown answers,
and separate denominators: clean-cut requires both answers known; residue and
neighbor damage use their respective known answers. Empty denominators yield
null. Drafts are excluded. Human marks are counted, not used as a representative
boundary-accuracy sample.

## Related research constraints

All edited listening target words must contain at least three letters in
both modes and for all aligners. Do not use digits or punctuation to meet the
minimum. This is not a production catalog constraint. Draw held-out clips from
multiple separately authorized games, balancing game-level representation
and folder/duration coverage. Review voice diversity, recording conditions,
word lengths, and annotation strata privately; no exact quotas or thresholds
are adopted here. The sampler cannot guarantee all desired characteristics.
Preserve pilot/held-out disjointness and equivalent comparison targets;
independently selected targets are not a fair paired comparison.

**Dated note (2026-12-20; effective only on the reviewed merge of the [2026-12-20 amendment](speech-qualification-protocol.md#amendment-2026-12-20-pilot-inventory-limit)):** upon that merge, the pilot-disjointness part of the sentence above is limited for the 2026-12-19 single-arm study only, as that amendment states: the study may contain pilot clips; pilot overlap is unmeasured and, if a possible overlap is later learned, it is disclosed as a limitation without changing completed data. Before that merge, the sentence applies unchanged. Either way, disjointness from the used #104 held-out pool remains required. For the 2026-12 boundary-development and margin-development material, the [2026-12-20 boundary-margin amendment](speech-qualification-protocol.md#amendment-2026-12-20-boundary-margin-inventory-limit) governs upon its merge; before that merge that disjointness applies in full. Upon the boundary-margin amendment's merge, the normalized-transcript comparison is also not performed for that material or for the pilot clips, so transcript-level overlap with them is unknown and unmeasured; before the boundary-margin amendment's merge, it applies in full. No other design in this document is changed.

**Historical authorization statement (2026-12-11):** when this design was approved, no
private audio access or execution, acquisition, production adapter, margin policy, or
publication was authorized, and the #104 criteria freeze and qualification were
outstanding. That statement is historical only. Current authorization and criteria are
governed by the [qualification protocol](speech-qualification-protocol.md): the criteria
were frozen 2026-12-17, and the 2026-12-19 single-arm amendment takes effect on merge of
[PR #195](https://github.com/heaje/muteinous/pull/195). The research-only
`--cut-renderer production-censor-blocks` option is not a production adapter. This
document authorizes no production adapter, adoption, margin policy, or publication.
#120 closed not planned 2026-12-19 (NeMo INT8 not adopted, see [record](speech-boundary-research-2026-12.md)); #124 owned cut margins and caps until its research ended on 2026-12-22.

## Amendment (2026-12-18): separate assisted diagnostic mode

**Maintainer-approved scope:** add a separately configured, separately persisted
assisted diagnostic mode that presents local model-proposed words and timings
as optional starting points for human review. The reviewer may retain, change,
or replace all suggested words and boundaries. The existing annotation
workspace remains model-free, and the existing model-blind listening queue
continues to show only original audio without model-derived overlays.

The assisted mode uses its own dedicated state directory and consumes bound,
precomputed local hypotheses plus their run metadata. The interface identifies
the proposal source and preserves the original proposal separately from every
human correction. Human reviewers may correct words and adjust each proposed
start or end boundary independently on the original waveform, with audibly
replayable intervals. Skipping remains available for unsuitable or
non-speech clips. It does not modify annotation, boundary-study, or
model-blind-listening records.

The diagnostic UI identifies the suggested starting positions as visible, the
aligner identity as concealed, and final marks as the reviewer's decision.
Proposal and model identities remain privately recorded with the proposal.
Proposed values and human corrections are stored separately. This amendment
makes no determination about whether resulting
records satisfy any frozen qualification gate: that use remains governed by the
applicable protocol and requires a separate methodological decision where the
protocol does not already decide it. This amendment does not qualify a model,
authorize held-out evaluation, or authorize publication. Any use of private
audio remains subject to the harness's authorization and privacy requirements.
