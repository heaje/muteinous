# Audio edit planning (#243)

This guide describes the core planning contract in [`core/filtering/audio_edits.py`](../src/muteinous/core/filtering/audio_edits.py). Nothing in the application calls it yet ([#102](https://github.com/heaje/muteinous/issues/102), [#122](https://github.com/heaje/muteinous/issues/122)); it is not user-facing behavior.

## Inputs and results

`plan_audio_edits(result, classified, *, config, pcm, language) -> AudioPlan` takes one `SpeechAnalysisResult`, the `ClassifiedOccurrence` items for that one segment from the context judge, the `EffectiveConfiguration`, the segment's `PCMFormat`, and its `SegmentLanguageOutcome`.

`AudioPlan(segment_key, status, instruction, blocked)` is an immutable plan value. Status is `disabled`, `no-edit`, `ready`, `blocked`, or `skipped-incomplete-isolation`. A `BlockReason` is `unaligned` or `judgment-unresolved`; each `BlockedTarget(occurrence, reason)` identifies a blocked occurrence. `instruction` is present only when the status is `ready`; `blocked` also lists blocked targets when the status is `skipped-incomplete-isolation`.

`AudioInstruction(segment_key, style, fade, curve, cuts)` contains only plain immutable values. `cuts` are segment-relative `CensorSpan(start, word_start, word_end, end)` values, already padded, sorted and non-touching. Instructions contain no dialogue, words or entry IDs; #248 fingerprints the required edit outcome separately.

Apply an instruction with `render_audio_instruction(info, blocks, instruction)`, which dispatches on the instruction's style. `censor_spans` adds no padding; `censor_blocks` is unchanged.

## Beep and reverse rendering (#245)

The PCM renderer supports silence, a sine tone whose phase starts at each region's first frame, and whole-frame reversal. Fade transitions mix original and replacement samples only in the padded margins; the target core is replacement-only and data outside merged regions remains untouched. Silence and beep stream block by block. Reversal reads mirrored frame ranges through bounded `read_frames` calls, so rendering never needs the whole span or clip in memory; the original provider must supply frame reads consistent with its stream. Output block sizes are preserved. Beep requests are refused unless the tone is below Nyquist; below Nyquist means below half the sample rate. The 1000 Hz and 0.25 level values used by the instruction dispatcher are unqualified placeholders for #246. Reversal does not guarantee unintelligibility: very short or symmetric audio may survive almost unchanged, and a mirrored centre frame equals the original.

## Planning rules

- Required targets are `Unconditional` or `ModelDecision(censor=True)`. `ModelDecision(censor=False)` needs nothing. An `Unresolved` judgment or any untimed covered word blocks the whole segment, returns no instruction and is reported, as required by [D178](architecture/decisions-filtering.md#d178--detect-required-unaligned-edits-and-qualify-bounded-recovery). There is no recovery.
- The [2026-12-28 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243) governs the tail and joins: after margin `A`, last-in-clip tail `A + 60 ms`, or neighbor-bounded `max(0, min(A + 60, next_start - 40 - target_end))`; an untimed, invalid, touching or overlapping immediate successor gives tail `A`. Never skip an untimed word or shorten a target. The next recognized word in the same clip is the sequence neighbor, including across analyzed pieces. Phrase targets are one block including gaps; join overlapping targets before applying margins once; handle repeated words separately. Touching final cuts merge under [D36](architecture/decisions-audio-editing.md#d36--merge-overlapping-or-touching-audio-censorship-intervals-before-pcm-editing). The before margin is the configured setting. Stored timings are unchanged.
- Margins clip to the clip under [D35](architecture/decisions-audio-editing.md#d35--limit-audio-censorship-safety-margins-to-segment-boundaries). Fades use padding only under [D38](architecture/decisions-audio-editing.md#d38--place-censorship-fades-only-within-available-safety-margin-regions).
- Under [D55](architecture/decisions-language.md#d55--safely-isolate-english-portions-within-a-known-mixed-language-occurrence) and [D174](architecture/decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation), a target wholly inside a protected portion is dropped. Check each final extent (raw target with the before margin, per-cut tail, fade and outward frame rounding) with `EditGuard`. A failed extent skips audio only; there is no partial list of cuts. Safely isolated native-text edits remain eligible, and the line still has incomplete coverage. Unsupported-language segments get no edit. The guard reserves `max(margin, fade)` on each side, so when a tail is shorter than the fade it is stricter than the edit itself.
- Disabled audio filtering reports nothing.

## Implementation interpretations and limits

These details describe implementation, not additional maintainer decisions: “overlapping targets” means sharing a recognized word or overlapping in time; touching is not overlapping and merges under D36. A blocked target takes precedence over an isolation failure in the reported status, except mixed audio that cannot be isolated at all, which is skipped. Invalid next-word timing cannot occur in `SpeechAnalysisResult` because construction rejects it.

Core planner tests also verify that effective contextual overrides alter the audio edit plan. This is not integrated or verified as application behavior: no application caller exists, and there has been no real-audio, listening, real-model or real-game check. Other margins, phrases, overlaps and consecutive words were not listened to. Rendering exists for both beep and reverse, but neither is selectable until #246; text is #244; persistence and fingerprinting are #247/#248. Recognition output cut short by the runaway-output bound makes the last kept word look like the clip's last word. The tests are synthetic only.
