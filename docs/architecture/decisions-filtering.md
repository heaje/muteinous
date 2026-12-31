# M3 filtering, contextual judgment and coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

Canonical decisions. Original text, status and approvals are retained. Read the applicable later amendments in their stated scope. [Corresponding coverage](decision-coverage-filtering.md).

## Related records

Reference-based navigation, not a determination of amendment scope. Read the [full chronological index](decisions.md#reading-the-records) and original interpretation pointers.

- [Amendment 2026-11-27: Supporting models and replaceability](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability)
- [Amendment 2026-12-06: speech-analysis worker cap, performance settings and resampler activation](decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation)
- [Amendment 2026-12-07: Replacement aligner maintainer interview (#120)](decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120)
- [Amendment 2026-12-08: speech recognition and context judgment run on the CPU](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)
- [Amendment 2026-12-10: language evidence precedence and tag classification (#96)](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96)
- [Amendment 2026-12-23: phrase-level censoring unit (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108)
- [Amendment 2026-12-28: margins, sequence and multiword targets for the censoring step (#243)](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243)
- [Amendment 2026-12-28: asterisk masking is one asterisk per letter (#244)](decisions-amendments-december.md#amendment-2026-12-28-asterisk-masking-is-one-asterisk-per-letter-244)
- [Amendment 2026-12-28: possessives of listed words are matched like the word (#335)](decisions-amendments-december.md#amendment-2026-12-28-possessives-of-listed-words-are-matched-like-the-word-335)
- [Amendment 2026-12-28: custom words and phrases match their possessives (#356)](decisions-amendments-december.md#amendment-2026-12-28-custom-words-and-phrases-match-their-possessives-356)
- [Amendment 2026-12-29: listed phrases containing a possessive match a further possessive (#382)](decisions-amendments-december.md#amendment-2026-12-29-listed-phrases-containing-a-possessive-match-a-further-possessive-382)

- [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92)

- [2026-12-12 catalog policy amendment](decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92)
- [2026-12-23 production word-matcher choices (#95)](decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95)

## Numbered decisions

## Approved M2 exit and M3 filtering decisions (2026-12-02)

**Status: Approved by the maintainer; implementation and qualification evidence are separate.** [M3.0 (#91)](https://github.com/heaje/muteinous/issues/91) records the planning synchronization. The interview identifiers below are provenance, not a second numbering system. These decisions refine the cited earlier decisions; unrelated requirements remain authoritative. No catalog, model, runtime or dependency has been admitted by this approval.

### D172 — Data-driven word catalog and effective preferences

> **Later amendment:** [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) refines this decision in its stated scope; original text below remains historical where superseded.

**Agreed (M3-D01, M3-D05, M3-D06).** Initially support built-in Light, Moderate and Strict presets, individual entry enable/disable, custom entries, global defaults and per-content customization. Use a data-driven catalog and stable entry/preset identities permitting later reusable named custom presets; do not build speculative preset management. Resolve the effective preset, then global explicit entry preferences, then content-specific entry preferences. Each entry can inherit, explicitly enable or explicitly disable; unrelated global changes propagate. Review Hushpatch's catalog as a starting point, not a predetermined selection; compare alternative sources, completeness, categories, severity, regional vocabulary, variants, exclusions, ambiguity, false-positive risks and licensing/provenance. Source comments alone do not establish redistribution rights. Qualify the catalog and obtain explicit adoption approval before production integration (D167–D171, D183).

### D173 — Deterministic matching and contextual classification routing

> **Later amendment:** [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) refines this decision in its stated scope; original text below remains historical where superseded.
>
> **Later amendment:** the [2026-12-23 phrase-level censoring unit amendment (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) sets which words a listed phrase targets, how nested targets combine and how spellings match.
>
> **Later amendment:** [2026-12-28 possessive matching (#335)](decisions-amendments-december.md#amendment-2026-12-28-possessives-of-listed-words-are-matched-like-the-word-335) adds one suffix rule; it is not qualified.
>
> **Later amendment:** [2026-12-28 custom possessive matching (#356)](decisions-amendments-december.md#amendment-2026-12-28-custom-words-and-phrases-match-their-possessives-356) extends the suffix rule to custom words and phrases; it is not qualified.
>
> **Later amendment:** [2026-12-29 listed possessive phrases (#382)](decisions-amendments-december.md#amendment-2026-12-29-listed-phrases-containing-a-possessive-match-a-further-possessive-382) extends the suffix rule to listed phrases containing `'s`; it is not qualified.

**Agreed (M3-D02, M3-D03, M3-D07).** Adapt and harden predecessor whole-word, explicitly designated stem, phrase, explicit-variant and exclusion strategies; do not copy unsafe behavior unchanged. Require Unicode-aware boundaries, exact source-coordinate mapping, deterministic precedence, and qualification of automatic inflection/suffix behavior. Explicitly classify each entry contextual or unconditional; apply effective preferences, qualified exclusions and specific classification/context rules under explicit deterministic precedence. Permit justified variant-level differences. Broad predecessor idioms are not infallible; unresolved contextual conflicts and candidates not reliably deterministically resolved go to the judge. Keep classification confidence distinct from alignment quality (D67).

### D174 — Language evidence and complete edit isolation

> **Current interpretation (2026-12-10):** The [language evidence precedence and tag classification amendment](decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96) refines how known-unsupported content is determined and how conflicting or unclassified language evidence is treated; the requirements below otherwise stand. Original text is retained for history.
>
> **Later amendment:** The [2026-12-23 `jp` directory amendment (#153)](decisions-amendments-december.md#amendment-2026-12-23-treat-a-jp-directory-as-japanese-153) establishes one explicit country-code directory exception; qualification remains open.

**Agreed (M3-D04, M3-D12, M3-D13).** Preserve D51–D65, including D52's attempted English filtering with unverified-coverage warning for unknown language. Prioritize trustworthy applicable explicit occurrence/asset metadata; use qualified generic naming, path and text heuristics second. Weak or conflicting evidence remains unknown; English-looking ASR output alone does not establish source language. For a known mixed-language occurrence, filter only reliably identified English portions with verified source mappings and safe actual edit boundaries; protect unsupported-language portions from the entire edit, including padding, fades and outward sample-frame rounding. If isolation cannot be established, skip and report under D55.

### D175 — Qualify contextual inference and retain valid uncertainty

> **Current interpretation:** [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes the GPU parts: speech recognition and context judgment run on the CPU only.
>
> **Later amendment:** the [2026-12-23 phrase-level censoring unit amendment (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) sets what is marked for the judge.
>
> **Later amendment:** [Amendment 2026-12-28](decisions-amendments-december.md#amendment-2026-12-28-provisionally-adopt-phi-4-mini-as-the-context-judge-model-241) provisionally adopts Phi-4-mini (#241); adoption is not qualification.
>
> **Later amendment:** [2026-12-29 low-confidence limit (#102)](decisions-amendments-december.md#amendment-2026-12-29-context-judge-low-confidence-limit-is-05-102) sets when a decision is flagged for checking.

**Agreed (M3-D08, M3-D09, M3-D10, M3-D11).** Compare Hushpatch's Phi-4-mini approach against suitable local alternatives under D183. Before comparative measurements establish representative held-out evaluation and measurable criteria: accuracy by category, false positives/negatives, uncertainty, throughput, latency, CPU resource use, memory, acquisition size, licensing and provenance. Obtain separate model/runtime adoption approval. Supply exact occurrence identity, bounded relevant sentence/segment context and trustworthy optional metadata; neighboring dialogue only when its relationship is reliably established. Do not conflate repeated occurrences. A valid model's low-confidence best guess is used and visibly flagged, with inspection and applicable overrides under D176. Failed or unavailable inference is unresolved, not a valid uncertain prediction; retain independently valid results and block affected preparation until resolved. Do not fabricate a classification.

### D176 — Required context model and narrow initial contextual review

> **Later amendment:** The [2026-12-30 desktop UI design amendment (#479)](decisions-amendments-december.md#amendment-2026-12-30-desktop-ui-design-479) settles presentation only; per-line Censor/Keep/reset remains limited to valid contextual model decisions, and D159 deferrals stand.

> **Current interpretation:** [Amendment 2026-12-08](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes the GPU parts: speech recognition and context judgment run on the CPU only.
>
> **Later amendment:** [Amendment 2026-12-28: inactive contextual overrides apply again when their inputs return (#98)](decisions-amendments-december.md#amendment-2026-12-28-inactive-contextual-overrides-apply-again-when-their-inputs-return-98) clarifies reactivation when the same source and judge input return.
>
> **Later amendment:** [Amendment 2026-12-28](decisions-amendments-december.md#amendment-2026-12-28-provisionally-adopt-phi-4-mini-as-the-context-judge-model-241) provisionally adopts Phi-4-mini (#241); adoption is not qualification.
>
> **Later amendment:** [2026-12-29 contextual overrides record the model and prompt they overrode (#355)](decisions-amendments-december.md#amendment-2026-12-29-contextual-overrides-record-the-model-and-prompt-they-overrode-355) clarifies retained choices and labels the identity behind the stored original decision.
>
> **Later amendment:** [2026-12-29 speech and judge model lifecycle (#110)](decisions-amendments-december.md#amendment-2026-12-29-do-not-hold-speech-and-judge-models-together-110) requires speech models to be released before the judge loads, on every PC; only the developer diagnostic command does this so far (#102).

**Agreed (M3-D08-SCOPE, M3-D14, M3-D15).** Completing the supported filtering workflow requires a verified available application-managed context model even if no contextual candidate requires inference; do not perform unnecessary inference. Deterministic classification remains supported within this workflow. No model-free filtering mode, automatic fallback or manual substitution for missing/failed inference. Missing, declined, corrupted or incompatible required models are setup blockers; runtime failures remain unresolved until properly resolved. D144–D145 explicit acquisition/activation approval, integrity and offline reuse apply; retain default CPU judge execution from the November 27 amendment unless measured evidence warrants a reviewed change. Preserve independently valid scan, speech and classification results. Unavailability does not prevent unrelated discovery, scanning, speech analysis, settings editing, inspection of existing valid results or restoration.

**Amends D159:** initial release includes individual Censor/Keep/reset controls only for valid contextual model decisions, regardless of confidence. Preserve original model decisions independently from effective user choices. Users may not substitute a manual classification for an occurrence that never received valid inference. Bind choices to verified source and specific contextual occurrence. Preserve across restarts, compatible rescans and model changes when applicability is established; material changes in source, wording, context or match identity make them inactive pending review rather than silently reattaching them. A disabled catalog entry does not become active because an override exists. Existing valid overrides remain subject to normal source-validity rules even when model unavailable. Deterministic occurrence overrides, whole-segment fallback approval controls, manual ranges, transcript corrections, bulk review, Undo/Redo, import/export, and manual speech-role/relationship confirmations remain deferred (D72–D76, D147–D158, D162). No automatic override propagation between independently identified modalities.

### D177 — Separate matching evidence and concrete censorship targets

> **Later amendment:** [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) refines this decision in its stated scope; original text below remains historical where superseded.
>
> **Later amendment:** the [2026-12-23 phrase-level censoring unit amendment (#108)](decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) sets when the whole phrase or only the word is the target, and how nested targets combine.
>
> **Later amendment:** [2026-12-28 #243](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243) specifies phrase, repeated and overlapping target planning and unresolved reporting for untimed phrase words.
>
> **Later amendment:** [2026-12-28 possessive matching (#335)](decisions-amendments-december.md#amendment-2026-12-28-possessives-of-listed-words-are-matched-like-the-word-335) extends listed-word evidence and targets; it is not qualified.
>
> **Later amendment:** [2026-12-28 custom possessive matching (#356)](decisions-amendments-december.md#amendment-2026-12-28-custom-words-and-phrases-match-their-possessives-356) extends possessive evidence and targets to custom entries; it is not qualified.
>
> **Later amendment:** [2026-12-29 listed possessive phrases (#382)](decisions-amendments-december.md#amendment-2026-12-29-listed-phrases-containing-a-possessive-match-a-further-possessive-382) extends possessive evidence and targets to listed phrases containing `'s`; it is not qualified.

**Agreed (M3-D16, M3-D17).** Distinguish contextual evidence from actual censorship targets: a phrase may establish meaning but target one word; an explicitly enabled phrase entry may target the entire phrase. Require valid mappings for every required target; never invent timing. Separate concrete audio and native text instructions (D09, D22–D23) with shared core edit planning. Preserve segment-relative seconds and exact source Unicode ranges. Reuse shared PCM planning/editing for preview and eventual native reconstruction; avoid applying margins twice. Keep evidence and unresolved diagnostics separate from executable instructions. Required-edit completeness, source/coverage freshness and explicit Apply remain unchanged.

### D178 — Detect required unaligned edits and qualify bounded recovery

> **Later amendment:** The [2026-12-28 #243](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243) amendment decides that a phrase with a word that has no timing is reported unresolved instead of guessed.

**Agreed (M3-D18).** Detect and report required unaligned edits. Investigate alternative alignment methods/configurations; integrate bounded D77–D86 recovery only if justified and qualified. Preserve valid initial timings, fill only reliable gaps, and do not require a second provider. Unresolved required edits remain blocked; no whole-segment fallback approval controls or invented times in initial release.

### D179 — Censorship styles, defaults and independent modalities

> **Later amendment:** [2026-12-22 neighbor-bounded tail rule (#99)](decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99) records a maintainer design decision for the future censoring step. It changes no default, style or qualification status; the original text below is retained. The [2026-12-22 end of censorship boundary research amendment](decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124) ends the remaining #124 research and likewise changes no default, style or qualification status.
>
> **Later amendment:** The [2026-12-28 asterisk masking amendment (#244)](decisions-amendments-december.md#amendment-2026-12-28-asterisk-masking-is-one-asterisk-per-letter-244) decides one asterisk per letter, keeping spaces and punctuation; it refines masking length only and does not qualify the style.
>
> **Later amendment:** The [2026-12-28 #243](decisions-amendments-december.md#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243) amendment settles how the tail rule uses the user's margins and applies to multiword targets; defaults, ranges and styles are unchanged.
>
> **Later amendment:** [2026-12-29 a beep that cannot be rendered is reported, not substituted (#354)](decisions-amendments-december.md#amendment-2026-12-29-a-beep-that-cannot-be-rendered-is-reported-not-substituted-354) requires reporting an unavailable beep rendition without substituting another style.

**Agreed (M3-D19, M3-D20, M3-D21, M3-D22).** Audio styles: silence (default), beep and reversed audio. Qualify fidelity, transitions, effectiveness and supported representations independently. Do not silently substitute another style or claim reversal guarantees unintelligibility. Native text styles: asterisks (default), first-letter-visible masking and grawlix. Preserve exact unaffected text, punctuation, applicable structural markup, Unicode grapheme integrity and native-format constraints; inferred transcripts are not native text. Provisional predecessor audio defaults: 80 ms before, 80 ms after, 8 ms fade and existing raised-cosine curve (D34–D41). Qualify representative audio and establish final defaults and permissible adjustment ranges; padding does not correct fundamentally invalid alignment. Independent audio and native-text filtering settings both enabled by default, with global defaults and per-content inheritance; distinguish deliberate user exclusions from unsupported or unverified coverage.

**Future direction, not M3 implementation:** potentially contextually appropriate, non-objectionable natural spoken replacements matching the original speaker, tone, inflection, emotion, cadence, acoustic characteristics and exact available duration. Intended quality is an imperceptible substitution in the original recording, subject to feasibility and appropriate voice-use rights. Preserve extensibility without speech synthesis, voice cloning, replacement-model infrastructure or speculative abstractions now.

### D180 — Immutable filtering results and distinct validity/outcome fingerprints

> **Later amendment:** [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) refines this decision in its stated scope; original text below remains historical where superseded.

**Agreed (M3-D23, M3-D24, M3-D25).** Add separate immutable validated filtering-result bundles using the existing ResultStore/current-version publication architecture (D105–D110, Issue #55 amendment). Keep user-authored settings and overrides independent. Successful evaluation may contain explicit unresolved domain diagnostics; failed/cancelled jobs must not publish partial results as completed filtering. Reuse individually validated occurrence classifications within the same verified content context only with relevant source, context, policy and model-input validity; no cross-content global cache or speculative cache service.

Separate filtering-input validity signatures from fingerprints of actual effective required concrete edits. Include the effective context model identity/revision, prompt identity/version and applicable model-specific answer rule and decision threshold, catalog identity/version and applicable filtering-rule identities in the relevant filtering-input validity signature. Changes to these inputs trigger applicable reassessment; do not by themselves make equivalent installed censorship outdated. Under D19/D42/D44, record and compare actual effective edit outcomes, keyed to applicable content/segment identities without source dialogue; if outcome differs or reliable equivalence cannot be established, mark installed filtering outdated or reject stale preparation as applicable. Preserve independent effective audio-settings, language-outcome and source-validity checks, and required-edit completeness. This supersedes the November 27 supporting-model amendment's wording that placed context model/prompt identity in the effective-edit-outcome fingerprint: those identities belong in the relevant filtering-input signature, not the actual outcome fingerprint. Aligner identity still belongs in speech-analysis signature (D46).

### D181 — Durable user decisions and selective reevaluation

> **Later amendment:** [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) refines this decision in its stated scope; original text below remains historical where superseded.
>
> **Later amendment:** [2026-12-29 contextual overrides record the model and prompt they overrode (#355)](decisions-amendments-december.md#amendment-2026-12-29-contextual-overrides-record-the-model-and-prompt-they-overrode-355) clarifies durable choices across judge changes.

**Agreed (M3-D26, M3-D27).** Persist small versioned global/per-content settings and separate source-bound contextual override records independently of reproducible derived caches. Validate updates safely; preserve stale overrides as inactive when appropriate (D176). Perform inexpensive recalculation immediately with valid available evidence; expensive new inference or processing requires explicit user initiation. Report pending reevaluation and invalidate affected stale previews/plans; never rewrite installed content solely due to configuration change. Reuse otherwise valid scan/speech evidence (D45) and honor D42/D44/D59–D60.

### D182 — Safe preview service and multidimensional coverage

**Agreed (M3-D28, M3-D29, M3-D30, M3-D31, M3-D32).** M3 delivers an application preview service and runnable diagnostic/development demonstration, not full production desktop UI. Select a small bounded deterministic diverse set of useful verified suggestions by generic criteria and current effective settings; no title-specific sample rules, prerecorded game samples or automatic heavy analysis to populate suggestions. Report separate source inspection/capability, speech assessment, language eligibility, classification completion, required-edit validity and user exclusion dimensions with grounded counts/reliable denominators. Never infer total profanity detection/removal or installation readiness from partial evidence. Permit independently valid original/censored previews of fully resolved occurrences when unrelated occurrences remain unresolved. For an affected incomplete occurrence permit safe original-audio inspection, not an incomplete censored rendition presented as valid complete preview. Provide separate original/proposed native text previews and clearly labelled annotated inferred speech transcripts; preserve explicit source evidence and audio/text relationships, with no automatic cross-modality override propagation. D146 and source protection remain in force.

### D183 — M2 exit, M3 scope and separate adoption/acceptance gates

> **Later amendment:** [2026-12-11 word-catalog amendment](decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) refines this decision in its stated scope; original text below remains historical where superseded.

**Agreed (M2-EXIT-D01, M2-EXIT-D02, M2-EXIT-D03; M3-D33, M3-D34, M3-D35, M3-D36, M3-D37).** Accept M2 implementation and begin M3; do not certify complete verification, production admission or release readiness. Preserve deferred-verification register, focus substantial obligations in tracking issues, and never close unfinished implementation or actionable defects as deferred verification. M3 is automated filtering and censorship preview: consume valid scan/speech results, resolve effective preferences, detect candidates, evaluate required context, support contextual overrides, produce validated concrete edits, preserve reusable results and provide safe previews. Native reconstruction, original/backup resolution, installation, restoration and full desktop integration remain subsequent work; bounded native-format feasibility research is separate. No new languages or audiobook support. Hold audiobook PoC; preserve branch/issues/findings, no PoC code or architecture incorporation or main-to-PoC synchronization. #86 main-side closure remains distinct from #74's eventual separately authorized production-adoption cleanup.

Adopt cohesive M3.0–M3.11 work units (see the [coordination snapshot](../../.agents/current-state.md)); justified splits/consolidation must not change requirements. Reconcile canonical architecture, scope, milestone, issues and coordination before feature implementation. Research, explicit maintainer adoption approval and production integration are distinct; establish evaluation protocol and measurable qualification criteria before comparative measurements. Research does not authorize dependencies or downloads. Model-independent work may proceed concurrently after prerequisites, including while Windows hardware is unavailable. Preserve #78 and #82 and all hardware-dependent qualification (historical direction: #78 GPU work is superseded by the [2026-12-08 CPU-only amendment](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); retain applicable CPU qualification, now tracked in #123 and #104); keep native-format investigations bounded and separate. Separate implementation acceptance from qualification and release readiness. Require applicable deterministic tests, independent review, documentation, CI and integrated demonstration; explicitly track externally blocked verification. Require admitted catalog, selected context model and applicable styles/defaults qualified before claiming production-ready filtering. No approval of feature implementation, acquisitions or later work units is implied by M3.0.

