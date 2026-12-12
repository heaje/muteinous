# Aligner replacement research - Issue #116 — measurements

[Parent record and current limitations](aligner-replacement-evaluation.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

Read the [method and exact candidate provenance](aligner-replacement-evaluation-method-provenance.md) and the [current remaining gates](aligner-replacement-evaluation.md#current-remaining-gates) with these measurements. Whisper/GPU comparisons are historical limitations, not current requirements. The real-audio publication approval applies only to the recorded aggregates; keep per-clip data local and obtain maintainer approval before publishing further aggregates.

## 5. Results

**A. Synthetic known transcript** (coverage = words with timing; absolute
errors in ms, median/p90/p99; thresholds are percent within stated error):

| Backend | Coverage | Onset bias; abs error; within 50/100/200 ms | End bias; abs error; within 50/100/200 ms | Invented-name coverage | RTF; wall (2 measured passes) |
| --- | --- | --- | --- | --- | --- |
| wav2vec2 baseline | 1.000 | +18.5; 20/68/110; 78.2/98.0/100% | -55; 55/110/130; 43.7/84.7/100% | 1.0 (median onset/end error 29/38.5) | 0.0275; 42.9 s |
| MFA | 0.879 (1123/1278) | -19; 19/28/36; 100/100/100% within 50/100/200 ms | -8; 9/20/39; 100% within 50 ms | 0.0 (118 invented words untimed) | 0.0047; 7.3 s |
| NeMo FP32 | 1.000 | 0; 23/56/140; 86.4/97.2/100% | -104; 104/238/344; 29.5/48.0/82.9% | 1.0 (median onset/end error 24.5/36) | 0.0049; 7.6 s |
| NeMo INT8 | 1.000 | 0; 23/56/140; 86.6/97.3/100% | -104; 104/238/344; 29.5/47.7/82.9% | 1.0 | 0.0046; 7.2 s |

NeMo's 40 ms frame mapping uses the left-edge convention. Synthetic median
onset bias of 0 ms supports the convention for this test construction; it
does not independently calibrate the phase. CTC ends are early because
alignment ends at the last emitted frame, as with the baseline mechanism.

**B. Parakeet word lists.** Parakeet recognized 1,118/1,278 words exactly
(accuracy 0.8748, WER 0.1401, substitutions/deletions/insertions 160/0/19).
On exactly matched words, Parakeet-word-list metrics closely track Table A.
Largest observed differences include NeMo FP32/INT8 onset p99 at 149/149 vs
140 ms and NeMo end bias at -108.5/-110 vs -104 ms (FP32/INT8). Other values: baseline onset
absolute error 20/69/110 and end bias -56 ms; MFA matched-word coverage 0.970,
onset 19/27/36, end 9/20/40. Whisper/whisper.cpp was
not measured; engine independence follows the Aligner contract, not a Whisper
measurement.

**C. Memory and scaling.** MiB; load RSS delta / steady RSS / peak working set
for fresh subprocesses over 180 clips:

| Backend | Load delta / steady / peak | Model artifact footprint |
| --- | --- | --- |
| wav2vec2 | 372.4 / 482.6 / 621.3 | 377,911,891 B |
| MFA | 80.3 / 151.0 / 215.1 | acoustic model 50.1 MB, plus lexicon 1.1 MB and tree 0.47 MB |
| NeMo FP32 | 78.5 / 157.7 / 189.6 | 60.1 MB |
| NeMo INT8 | 52.0 / 131.1 / 158.2 | 27.4 MB |

**Local observation, not reproducible from this PR's harness:** NeMo adapter
peak RSS at 10/30/60/120-second synthetic clips was 166.8/219.7/
384.9/1297.1 MiB FP32 and 158.9/209.5/371.2/1287.6 MiB INT8. This full-
attention growth motivates the 30-second research cap; baseline and MFA have
120-second research caps, not qualified duration claims. NeMo was about 5.6x
faster than baseline for FP32 (RTF 0.0049 vs 0.0275), INT8 about 6x (0.0046);
MFA about 5.9x. A full-run repeat
had identical timings for all four backends; wall-time variation was under 6%.
The duration-series values came from throwaway scripts during adapter
development, not committed harness commands.

**D. Shared-instance equivalence.** One four-thread instance versus sequential,
40 clips: baseline timings identical (1.94x speedup); NeMo FP32 identical
(2.13x), INT8 identical (2.11x); MFA was not identical. MFA diagnostics over
40 clips found fresh-per-clip, two-pass shared-instance and reversed-order
results differed from one another on 10-20 clips (13-28 words), by 10-30 ms
(1-3 frames). Repeating one clip ten times on one instance was stable. Cause
is unverified and not shown to be thread-related; MFA cannot be assumed
deterministic for stored signatures until explained.

**E. Forced words on non-speech.** Seven words (thank you / hello world / oh /
yeah okay) across 30 silence, white-noise and vocal-effort-like-noise clips
gave 210/210 timed words with no failure for baseline and both NeMo variants.
Mean scores were -5.16, -13.0 and -13.3 respectively; scores are neither
comparable across models nor calibrated. MFA timed 0/210 and raised
`ClipAnalysisError` on all 30 clips. CTC candidates and baseline do not
suppress timings on non-speech themselves; that responsibility belongs to
recognition and gating stages.

### F. Local real audio (aggregates published with maintainer approval, 2026-12-06)

The audio comprised a locally installed commercial game's English voice lines
(read-only) and its sound-effect clips: 150 voice clips (seed 1), 333.7 seconds
total, and 60 sound-effect clips (seed 1). The voice clips used production
audio preparation. Parakeet returned words for all 150 voice clips: 842
recognized words and no recognizer failures. Runs used four threads on CPU.
Per-clip data and raw outputs stay local. This section's aggregate runs had no
human-reference timing, so they make no accuracy claim; they report coverage,
failures, speed, and agreement between backends only.

**Table F1. Voice-clip timing, coverage, failures, and speed**

| Backend | Recognized/timed words | Timed fraction | Failed clips | Over-cap (NeMo cap 30 s; baseline/MFA cap 120 s) | Wall (2 measured passes, s) | RTF |
| --- | --- | --- | --- | --- | --- | --- |
| wav2vec2 baseline | 842/842 | 1.000 | 0 | 0 | 19.16 | 0.0287 |
| MFA | 842/700 | 0.831 | 20 (13.3%) | 0 | 3.62 | 0.0054 |
| NeMo FP32 | 842/842 | 1.000 | 0 | 0 | 3.71 | 0.0056 |
| NeMo INT8 | 842/842 | 1.000 | 0 | 0 | 3.48 | 0.0052 |

MFA left 142 words untimed: 28 were classified out-of-lexicon on clips that
aligned, and 114 occurred on the 20 clips that raised `ClipAnalysisError`.
The cause of those whole-clip native failures was not diagnosed.

**Table F2. Pairwise timing agreement on matched timed words**

Differences are absolute milliseconds. Span IoU is median intersection over
union. Each pair is ordered as median/p90.

| Backend pair | Timed word pairs | Onset difference (ms) | End difference (ms) | Median span IoU |
| --- | --- | --- | --- | --- |
| MFA vs wav2vec2 | 700 | 50/140 | 40/160 | 0.61 |
| NeMo FP32 vs wav2vec2 | 842 | 20/80 | 60/220 | 0.33 |
| NeMo INT8 vs wav2vec2 | 842 | 20/80 | 60/220 | 0.33 |
| NeMo FP32 vs MFA | 700 | 60/150 | 110/330 | 0.22 |
| NeMo INT8 vs MFA | 700 | 60/150 | 110/330 | 0.22 |

NeMo INT8 and FP32 were identical to the shown precision. Agreement is not
accuracy: NeMo onset agrees closely with the baseline (median 20 ms), while
ends differ more (median 60 ms; the models use different CTC end-of-spike
conventions). MFA spans agree more with the baseline (median IoU 0.61) than
NeMo's do (0.33); MFA-vs-NeMo agreement is lowest (0.22). The full-word spans
may explain this pattern, but that remains a hypothesis. This real-audio stage did not
reveal a NeMo-candidate failure mode missed by the synthetic corpus, but it
cannot establish accuracy.

**Table F3. Non-speech sound-effect control**

Parakeet returned words for 22 of 60 presumed non-speech sound-effect clips
(36.7%; 25 words). This is recognizer output on presumed non-speech (not
human-verified), not an aligner property.

| Backend | Timed words | Failed clips |
| --- | --- | --- |
| wav2vec2 baseline | 25/25 | 0 |
| NeMo FP32 | 25/25 | 0 |
| NeMo INT8 | 25/25 | 0 |
| MFA | 14/25 (0.56) | 5 of 22 |

The five MFA failures raised `ClipAnalysisError`. In real English voice clips,
MFA left 16.9% of recognized words untimed and failed 13.3% of clips. MFA's
real-audio gaps are consistent with out-of-lexicon words; the 20 whole-clip
native failures are undiagnosed, and their link to invented names is not
established. Aggregates were approved for publication by the maintainer on
2026-12-06. No transcripts or per-clip results are published.

Parakeet-list, memory, non-speech and shared-concurrency evidence also includes
local runs whose raw outputs are not committed; aggregate JSON remains local.

### G. Maintainer listening check (2026-12-06)

One listener, the maintainer, made a blind, per-line comparison of 30 voice
lines from the same local real audio, with one target word per line. Targets
were words of at least four letters, except that profanity was preferred and
exempt from the length rule; only two profanity targets were available.
Selection required at least 250 ms of baseline span, except profanity targets
needed only 150 ms. These thresholds slightly favored the baseline.
Each aligner's exact span was replaced by a beep or silence. No
[D34](architecture/decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins)
safety margins were used. The three versions were current wav2vec2, raw NeMo INT8,
and a research-only NeMo INT8 trial with a 104 ms end extension capped at the
next word's start; the trial is not in production source.

**Correction (2026-12-07):** These figures replace the first recorded version,
which was wrong because the summary used one label-to-aligner map even though
labels were shuffled separately for each line. The saved answers were
recomputed. The figures in sections 5H and 5I are unchanged.

**Table G1. Corrected listening-check totals**

| Total measure | wav2vec2 | NeMo INT8 raw | NeMo INT8 end-extended |
| --- | ---: | ---: | ---: |
| Median muted length (ms; one-off script on saved per-line spans) | 410 | 260 | 332 |
| Target word completely gone | 1 | 0 | 0 |
| Part left at start only | 3 | 1 | 7 |
| Part left at end only | 3 | 1 | 2 |
| Parts left at both ends | 23 | 15 | 10 |
| Most of the word left | 0 | 13 | 11 |
| Neighbouring word damaged (any side; all were the word after) | 1 | 1 | 1 |

The neighboring-word count is a separate flag and can overlap the word-left
categories. The word-left categories total 30 for each version.
The median muted lengths were computed by a one-off script from saved per-line
spans, not by the committed summary command.

| Paired comparison (better / worse / same) | Totals |
| --- | --- |
| NeMo INT8 raw vs wav2vec2 | 1 / 17 / 12 |
| NeMo INT8 end-extended vs wav2vec2 | 5 / 14 / 11 |
| NeMo INT8 end-extended vs NeMo INT8 raw | 8 / 0 / 22 |

For each pair, the counts are how often the first version was judged better,
worse, or the same as the second.

Interpretation is limited. With bare spans and no margins, all three versions
usually left part of the target audible. The current aligner was clearly better
than raw NeMo: NeMo left most of the word on 13 lines, while the current
aligner did so on none. The end extension helped NeMo (better on eight lines
and worse on none compared with raw NeMo), but did not close the gap with the
current aligner. This agrees with the hand marks in section 5H. No
[D34](architecture/decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins)
safety margins were used, so this does not test the product behavior as
designed. [D35](architecture/decisions-audio-editing.md#d35--limit-audio-censorship-safety-margins-to-segment-boundaries)
limits margins at segment boundaries. Neighbor-word damage was rare with bare
spans; damage after applying margins remains unmeasured. The comparison is
limited and is not the hand-marked reference required before switching;
section 5H adds marks for these targets, and section 5I records confirmation
listening on unheard lines.

The maintainer approved recording these totals on 2026-12-06. No individual
line data is recorded. This check led to the hand-marking exercise in section
5H, which can inform the still-open D34 default margins and how they apply
under D35 segment-boundary limits; it does not decide the defaults.

### H. Hand-marked boundaries and cutting rules (2026-12-06)

The maintainer hand-marked the start and end of each of the same 30 target
words while hearing a beep. Marked length had a 637 ms median (321 ms minimum,
1321 ms maximum). Nineteen targets were the last word in their line and 11
were mid-line (not the final word). As in section 5G, selection required at
least 250 ms of baseline span, except profanity targets needed only 150 ms.
These thresholds slightly favored the baseline. One listener and 30 targets
are limited evidence. The hand marks were collected with a throwaway local
page that is not committed.

**Table H1. Raw aligner boundaries compared with the hand marks**

Values are median / p90 milliseconds. Start margin is the amount needed before
the aligner start to reach the hand-marked start, clipped at zero. End-early
error is relative to the hand-marked end.

| Aligner | Start margin needed (ms) | Ends early (ms) | Whole word covered without margins |
| --- | ---: | ---: | ---: |
| wav2vec2 | 55 / 103 | 138 / 264 | 0/30 |
| NeMo INT8 raw | 80 / 120 | 299 / 519 | 0/30 |
| NeMo INT8 end-extended trial | Not measured | 195 / not reported | 1/30 |

The end-extended trial added 104 ms and stopped at the next word's start. It
was research-only. The p90 raw-span values in Table H1 come from local run
outputs. The much earlier raw NeMo ends on these acted voice lines
were not seen to the same degree in the synthetic isolated-word corpus
(NeMo's synthetic median end bias was -104 ms versus -55 ms for the baseline).
That difference may mean acted lines hold words longer; this is a hypothesis,
not a finding about all speech.

Rules in Table H2 were scored by
[`refine.py`](../benchmarks/aligner_replacement/refine.py) against these same
hand marks. Coverage means the marked word was covered within 10 ms. "Extra
audio" is audio removed outside the marked target; values are median / p90
milliseconds. It does not measure damage to a neighboring word. The medians
and margins in Table H1 were calculated with `summarize-marks` in
[`listen.py`](../benchmarks/aligner_replacement/listen.py).

**Table H2. Cutting-rule totals**

| Cutting rule | Aligner | Covered / 30 | Extra audio (median / p90 ms) |
| --- | --- | ---: | ---: |
| Own times, 150 ms before / 300 ms after | wav2vec2 | 27 | 121 / 337 |
| Own times, 150 ms before / 300 ms after | NeMo INT8 | 15 | 109 / 277 |
| End at next word start (or clip end), 100 ms before | wav2vec2 | 27 | 82 / 300 |
| End at next word start (or clip end), 100 ms before | NeMo INT8 | 25 | 84 / 280 |
| End at next word start (or clip end), 150 ms before | wav2vec2 | 29 | 121 / 310 |
| End at next word start (or clip end), 150 ms before | NeMo INT8 | 29 | 133 / 310 |
| From previous word end to next word start, 50 ms before | wav2vec2 | 30 | 121 / 356 |
| From previous word end to next word start, 50 ms before | NeMo INT8 | 30 | 180 / 378 |
| Quiet-point energy extension, 150 ms before / 300 ms after | wav2vec2 | 30 | 262 / 655 |
| Quiet-point energy extension, 150 ms before / 300 ms after | NeMo INT8 | 27 | 254 / 631 |

For the next-word rule with 150 ms before, both aligners covered 18/19 final
words and 11/11 mid-line words (not final words). This rule gave similar
results for both aligners on this sample. It suggests the cutting rule may
matter more than the aligner choice here, but the rules were chosen after
viewing these same 30 marks, not on held-out lines. This is not independent
confirmation.

Long pauses could make a next-word rule mute a large amount of audio, including
in longer movie or audiobook material, unless a maximum length is set. That
maximum and the rule itself need a separate maintainer design decision. The
quiet-point rule had a bug in its first version, fixed before these totals
were produced.

### I. Confirmation listening on unheard lines (2026-12-07)

The maintainer approved recording these aggregate results. One listener (the
maintainer) rated 30 voice lines in the same game audio, not heard in the
earlier rounds. Each line had one target, and the two aligners were presented
blind. For newly selected lines 4-30, targets were mid-line (neither the first
nor the final recognized word), selected from longer content words; two
targets were profanity. The
three retained lines were not re-checked against the selection rules. They
came from a generation with defective target selection, corrected before
rating continued. Those targets were valid words; one was 10 ms below the span
threshold.

The rule started 150 ms before the aligner's word start and ran to the next
timed word's start, but never ended before the target's own timed end. There
was no maximum run-on length.
No rating used the legacy "side not recorded" value. Damage answers were no,
before, or both; the word-after counts therefore come from "both" answers.
There were 60 aligner-line results (30 per aligner) but 58 distinct versions;
on two lines both aligners produced identical cuts, shown once.

| Outcome | wav2vec2 | NeMo INT8 |
| --- | ---: | ---: |
| Target completely gone | 29/30 | 28/30 |
| Word before damaged | 27/30 | 26/30 |
| Word after damaged | 2/30 | 2/30 |
| Clean: target gone and neither neighbor damaged | 3/30 | 3/30 |
| Median muted length | 700 ms | 670 ms |
| Median beyond own timed span | 250 ms | 290 ms |

The target was completely gone on 29 of the 30 wav2vec2 lines and 28 of the
30 NeMo INT8 lines.

For three clean results out of 30, the Wilson 95% interval is about
3.5%-25.6% for each aligner. In the paired comparison, both were clean on one
line, only wav2vec2 was clean on two, only NeMo was clean on two, and neither
was clean on 25. Across the 58 distinct versions rated, the target was gone
in 55 and the preceding word was damaged in 51.

The results are consistent with ending at the next word start for removing the
target; it also removed a median 250-290 ms beyond the aligner's own span, and
adopting it needs separate design approval. The 150 ms head start was too large
and clipped the preceding word almost every time. The marks in
section 5H show that aligner starts are late by varying amounts. A fixed head
start therefore trades leftover target audio against clipping the previous
word. Finding a quiet gap before the word is one possible alternative, but is
untested. The aligners were even under this rule; NeMo's documented license
chain, speed, and size remain advantages, but these results do not establish
equal timing accuracy. The listener, one source, 30 lines, and a rule chosen
from earlier data limit the result.

