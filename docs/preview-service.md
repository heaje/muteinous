# Safe preview and suggestions

`PreviewService(scan, language, matcher, *, speech=None, classified=(), source_texts=None, markup=None)` is a pure core coordinator. `classified` must be the effective classification view from `apply_overrides` or `recalculate_filtering` for the current content; do not pass only raw saved judgments. `source_texts` contains source-backed native text and `markup` contains its protected spans. Inferred transcript text is annotation-only and never supplies native edit text or offsets.

Public calls are `line(segment_id)`, `is_current(preview)`, `open_audio(preview, open_original, *, censored=False)`, and `suggestions(limit=5)`. The immutable `LinePreview` exposes coverage, source fingerprints, PCM, current speech assessment, audio plan, transcript, and native-text preview. `OriginalAudio` providers expose `info: PCMFormat`, `fingerprints: Mapping[SourceAssetId, SourceFingerprint]`, and `blocks() -> Iterator[bytes]`. The provider verifies source bytes and stability; the consumer must stream within the context and discard output on context failure. The service never writes.

Censored audio is unavailable for every audio status except `READY` (including `DISABLED`, `NO_EDIT`, `BLOCKED`, and `SKIPPED_INCOMPLETE_ISOLATION`), when current speech analysis is absent/stale, when output is bounded, or when a censoring occurrence is unresolved/unclassified or unaligned. `BLOCKED` is the plan status for unresolved/unclassified and unaligned censoring targets. Censor cuts already include configured margins, fades, and rounding; rendering must apply the cuts as planned, not add margins again. Original audio remains available independently when its PCM and source fingerprints are complete. Native text planning is independently usable when complete, including when the other modality is blocked by D55 isolation.

`PreviewUnavailableError` means the requested rendition is not safe/available. `StalePreviewError` means the preview or opened provider no longer matches current source or plan values. `is_current` rebuilds only that line; opening audio also checks provider PCM and fingerprints.

Audio settings are recorded only on lines that have an audio plan, so an audio setting change makes those previews stale and leaves original-only previews without a plan current.

Suggestions default to five lines. A candidate must contribute a ready censored-audio plan or complete native-text edits; a blocked audio plan or unresolved/unmaskable required text plan excludes the line. Greedy selection orders candidates by most new feature diversity (contributing side, censoring word, category), then text not already shown, then censored audio available, then segment ID. It fills up to the limit even when no new feature remains.

Nothing in the application calls this service (#102). Tests are synthetic only: no runnable demonstration, UI, real provider/source-byte verification, real audio/listening, model, game data, or native text reader.
