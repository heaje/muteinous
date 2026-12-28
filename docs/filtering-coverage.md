# Filtering coverage counts — Issue #249

`filtering_coverage(scan, *, config, language, speech=None, model=None, effective=None, audio_plans=(), text_plans=(), source_texts=None)` is a pure core service. The caller supplies one scan, its language assessment and effective configuration, and any speech results, classification, plans, and exact native source text it has. Classification must cover the whole content item under the same configuration. `model` is the classifier's unmodified result; `effective` is the user-adjusted view in the same occurrence order. If `effective` is omitted, it is treated as the model view. `model=None` means classification did not run; an empty model result means it ran and found no occurrences. The service performs no I/O, inference, persistence, or application coordination.

The report contains six independent dimensions:

- **Inspection:** inspected segments are the denominator. Failed source assets and enumeration failures have separate counts by failure kind; neither is added to a segment denominator.
- **Speech:** absent if speech analysis was not supplied. Otherwise scanned audio segments are the denominator, with assessment-kind counts, no-assessment count, language-unverified overlap, and bounded-output count. Stale evidence is counted as stale source.
- **Language:** returns the supplied `LanguageCoverage`, whose denominator is the segments in the scan.
- **Classification:** absent until classification ran; otherwise counts matched, unconditional, decided, low-confidence decisions, and unresolved occurrences separately for audio and text. These counts cover only searched text: for audio, segments currently assessed as speech-recognized or no-speech-recognized. Zero matches says nothing about other segments.
- **Required edits:** audio plans use scanned audio segments as denominator, with status, unplanned-segment and blocked-target counts. Text uses supplied source-text segments as denominator; these counts are unknown without `source_texts`. Language-excluded text targets are counted.
- **User exclusion:** reports each modality's effective enabled setting and kept occurrences separately. A kept occurrence is one the effective view keeps although the model decided to censor it or left it unresolved.

For contextual overrides, `model` is `evaluation.classification.occurrences` and `effective` is `apply_overrides(...).classified` ([guide](contextual-overrides.md)); a saved Keep still applied over an unresolved model outcome counts as kept. Nothing in the application calls either service.

There is deliberately no aggregate total, percentage, readiness, clean, or completion claim. The number of uninspected occurrences is unknown; native-text population is unknown without `source_texts`; the audio planner does not report language-excluded targets; and unmatched words leave no occurrence evidence, so word-selection exclusions are not counted. Nothing in the application calls this service (#101/#102/#250). Tests use synthetic data only.

The service raises `ValueError` when supplied language or speech evidence belongs to another content/scan, an occurrence or plan belongs to another content item or unknown segment, an audio occurrence or plan lacks current speech analysis, effective occurrences do not match the model view, plans are duplicated, source-text keys do not match the scan, a text plan has no supplied source text, or plans are supplied without classification (except disabled plans).
