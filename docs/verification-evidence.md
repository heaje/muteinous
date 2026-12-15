# Retained verification evidence and obligations

> **Retained Phase 1 disposition record:** The exact accepted coordination details are retained here for evidence, limits, blockers, and resumption criteria. For current task assignment and live coordination use the [outstanding verification index](../.agents/current-state.md) and live issues. This is not a second task tracker or a new approval.

> **#82 coordination:** serial queue migration is in [PR #118](https://github.com/heaje/muteinous/pull/118); bounded in-job workers, performance settings and preparation identity version 2 are implemented in [PR #119](https://github.com/heaje/muteinous/pull/119). One real-installation run is recorded in the [speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a); other-hardware performance and word-timing comparison remain unverified. [PR #131](https://github.com/heaje/muteinous/pull/131) implements the revised physical-core worker default and audio-in-flight cap. GPU recognition was removed by the 2026-12-08 decision. Preserve the #105/#116 evidence and applicable restrictions now tracked by #120/#160/#140/#161.

M1 (#16–22) and M2 (#50–55, #79) implementation accepted; qualification and release readiness remain incomplete. M3.0 [#91](https://github.com/heaje/muteinous/issues/91) / [PR #106](https://github.com/heaje/muteinous/pull/106) is the documentation checkpoint; verify live acceptance and exact-head CI/review in GitHub.

The following is the retained Phase 1 snapshot of cross-task obligations, not live coordination or a progress log. Reconcile its historical disposition against the current index and tracking issues before acting. See the [decision log](architecture/decisions.md), [coverage ledger](architecture/decision-coverage.md), and the [pinned pre-consolidation register](https://github.com/heaje/muteinous/blob/ad312a045fa74b551c2124dd827d11b494a1812f/.agents/current-state.md#deferred-verification) for historical evidence, exact revisions, commands, and limitations. An unchecked obligation is not a pass or waiver.

## Next

- M3 foundations: effective censorship configuration [#94](https://github.com/heaje/muteinous/issues/94) ([PR #146](https://github.com/heaje/muteinous/pull/146)) and shared language assessment [#96](https://github.com/heaje/muteinous/issues/96) ([PR #148](https://github.com/heaje/muteinous/pull/148)) are merged; their defaults and heuristics are provisional or synthetic-fixture-qualified only (see the #96 row below and the ledger rows D172/D179/D181). Context-model research [#93](https://github.com/heaje/muteinous/issues/93) is complete (summary below). Catalog research [#92](https://github.com/heaje/muteinous/issues/92) reports its results and recommendation in the [results report](word-catalog-results.md) ([PR #149](https://github.com/heaje/muteinous/pull/149)); the maintainer has approved the project-owned catalog and revised qualification direction ([decision record](https://github.com/heaje/muteinous/issues/92#issuecomment-7643096459)); implementation, independent qualification, upstream rights and explicit catalog adoption remain outstanding, with regional configuration tracked separately in [#167](https://github.com/heaje/muteinous/issues/167), and #92 stays open until the maintainer closes it. Remaining M3 work units #95, #97–102 and dependencies live in their issues. Research, acquisition/adoption and integration are separate approvals. M3.0 planning was accepted in #91/PR #106; consult current open issues for implementation and qualification assignments.
- Audiobook PoC [#72](https://github.com/heaje/muteinous/issues/72)–[#74](https://github.com/heaje/muteinous/issues/74) on hold for further work; [PR #132](https://github.com/heaje/muteinous/pull/132) synchronized accepted main through #131 and [PR #133](https://github.com/heaje/muteinous/pull/133) added AB5 fallback harness/evidence, both on the PoC branch only. Retain evidence; no further synchronization or production adoption without authorization. #86 main-side scope accepted; #74 retains PoC-only import cleanup before any separately approved production adoption.
- [#64](https://github.com/heaje/muteinous/issues/64) bounded multimedia feasibility prioritizes game codecs/reconstruction; [#65](https://github.com/heaje/muteinous/issues/65) Oodle lower priority. Neither authorizes adoption.
- [#93](https://github.com/heaje/muteinous/issues/93) context-model research recommends Phi-4-mini on plain ORT with prefix reuse behind a thin judge interface as the recommended starting point for a separate adoption decision; nothing is adopted. Open: combined footprint with ASR/aligner ([#110](https://github.com/heaje/muteinous/issues/110)), phrase-level censoring ([#108](https://github.com/heaje/muteinous/issues/108)), and the judge's role when always-censor is a strong baseline ([#109](https://github.com/heaje/muteinous/issues/109)); accuracy beyond one transcript and one labeller also remains unqualified. See the [protocol](context-model-evaluation.md) and [results](context-model-evaluation-results.md).

## Deferred verification

### Issue 92 — project-owned regional word catalog (2026-12-15)

Maintainer-approved option A records bounded status **adopted with documented limitations**, effective only on maintainer merge of draft [PR #168](https://github.com/heaje/muteinous/pull/168). Exact identity: catalog `0.8.0-draft`, SHA-256 `a602bf57923566380a6c7aa2568b9735e60c6b989d07e3294aa0efb3afb8b174`; approval-time branch head `f87ddcb8ff45ff51b4bb9d66510629b81cff8634`; subsequent commits documentation-only. #92 remains open. This is not qualification: G1/G7 unmet; no other gate passes; thresholds unchanged/not waived. Stage 2/3, production integration, final acceptance and any independent holdout remain separate. Do not publish/redistribute catalog text until G1 closes for the exact content.

Maintainer acknowledgements recorded: C3-C7 recorded by the maintainer; C8 wording review PASS at 2720f00 by wording-reviewer-2026-12-15; C1 route (iii) rights re-review PASS at 2720f00 by rights-reviewer-2026-12-15. C2 E-R2-01 is covered by that rights re-review for the e0114 record only. Reviews are AI reviews in the authors' model families, not human independence. No legal clearance or G1 pass. Remaining: E-C03 lineage / AI-assisted GPL label / Chapman non-US / game-derived sub-questions; 21 caveated contextual rationales; local full-suite and exposed-regression metrics for `91fe02b` unverified; role independence absent; formal recall gap and no target established/met; manual G7 target/identity review incomplete.

Two holdout attempts (1,592 and 537 cases) were unusable as formal TEST. Both attempts and all material exposed to compiled lists are development-only and barred from any future holdout. Raw datasets were deleted 2026-12-15 after preserving a hash-only fingerprint inventory for overlap checks. No formal qualification was performed. macOS portability CI could not run: runner never assigned, three attempts cancelled after 15 minutes; maintainer accepted Windows+Linux results only. Record this as unavailable, not passing. [Amendment](architecture/decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92) · [proposal and gate table](word-catalog-limited-evidence-decision-proposal.md#2-gate-status-against-the-approved-criteria) · [development guide](word-catalog-development.md).

### M2 qualification and later integration

#### issue 103

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#103](https://github.com/heaje/muteinous/issues/103) | Verified read-only on one Windows machine (2026-12-09; evidence in the issue comments: [Steam pass](https://github.com/heaje/muteinous/issues/103#issuecomment-7560702126), [GOG and Epic pass](https://github.com/heaje/muteinous/issues/103#issuecomment-7574858101), [scope note](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)): Steam, GOG and Epic discovery (Epic needed the current-launcher fix in [PR #138](https://github.com/heaje/muteinous/pull/138) / [#137](https://github.com/heaje/muteinous/issues/137)), manual selection, bounded probe and cancellation, WAV scan coverage on 11 installs, and scan-only durable restart/reuse on seven Steam originals (harness: [PR #135](https://github.com/heaje/muteinous/pull/135)). Not pursued by maintainer decision: real AST (no known game uses it; synthetic-only), cold-cache timings, stale-source/added/removed on real installs (synthetic-only) and restart/reuse on GOG/Epic installs (no WAV game available). Real speech restart/reuse was deferred to #104/#105 at closure; it now has a separate explicit owner [#159](https://github.com/heaje/muteinous/issues/159), with #104 qualification and #140 packaging independent; UNC/network paths in launcher metadata (including mapped drives and links to network targets) are refused by automatic discovery, manual selection unchanged: [#139](https://github.com/heaje/muteinous/issues/139) / [PR #144](https://github.com/heaje/muteinous/pull/144). Blocked OS calls and check/open races remain limits; no atomic source snapshot. Never modify registry/game data. #103 is closed completed; the recorded evidence limits and deferred speech obligations remain. See [WAV](wav-scanning.md), [AST](ast-scanning.md), [scanning](scanning.md). |

#### issue 104

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#104](https://github.com/heaje/muteinous/issues/104) | On authorized real speech/audio: human transcripts, recognition and overlap/multi-speaker performance, unsupported-language behavior, non-speech filler false positives, memory and coverage; optional Silero qualification/acquisition not approved. Native Linux/macOS inference unverified; other languages later. See [speech evidence](speech-recognition.md), [protocol](speech-qualification-protocol.md), and [`benchmarks/speech_reference/`](../benchmarks/speech_reference/README.md). [PR #136](https://github.com/heaje/muteinous/pull/136): protocol, sampler, runner, scorer and listening-cut preparation/summary tools merged; the [#162 interface](speech-reference-interface.md) is tracked in [PR #166](https://github.com/heaje/muteinous/pull/166); its technical verification, independent review and maintainer acceptance status are recorded there, separate from speech qualification; one private pilot done with throwaway local pages, aggregates unpublished and provisional because of the fixed pre-cut fade defect. Held-out evaluation requires #162 acceptance and separate authorization; criteria and thresholds remain unfrozen, NeMo runner support unverified; #104 remains open. Pilot listening judgments are from one annotator, not model-identity-concealed, and not retested; the #162 interface is designed to conceal model identity, not the audible cut/edit; they measure cut usability rather than millisecond boundary accuracy; the maintainer confirmed on 2026-12-11 that listening replaces hand-placed boundaries; [#120 reviewer confirmation](https://github.com/heaje/muteinous/issues/120#issuecomment-7625978571) remains outstanding; #124 owns margins. #104 remains mandatory before #120. |

#### issue 159

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#159](https://github.com/heaje/muteinous/issues/159) | Real speech restart/reuse: [#103 closure](https://github.com/heaje/muteinous/issues/103#issuecomment-7575986038) transferred this check; #105 closed without it. PR #85 provides synthetic persistence evidence and PR #135 real scan-only evidence. Pending: separately authorized real installation and current CPU runtime; independent processes, signature/source validity, observed reuse without inference, aggregate-only evidence and independent acceptance. Separate from #104/PR #136 and #140; maintainer/coordinator owns scheduling. |

#### issue 105

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#105](https://github.com/heaje/muteinous/issues/105) (closed evidence task) | Scope: bundled frozen Windows x64 / CPython 3.14 app; models fetched on demand under D144; first release waits for [#120](https://github.com/heaje/muteinous/issues/120). Evidence only, no legal clearance; affected admission/distribution blocked; all U1-U16 remain open. See the [unresolved-items register](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions), [Appendix D notice map](speech-runtime-provenance-evidence.md#d-exact-binary-notice-map-windows-x64-cpython-314-locked-set-2026-12-10-utc), and [licensing inventory](licensing-inventory.md). Hand-offs: build-dependent checks (frozen layout, packaging tools/U15, Python runtime, exact-bundle notices) in [#140](https://github.com/heaje/muteinous/issues/140); code signing route recorded ([#141](https://github.com/heaje/muteinous/issues/141); [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-windows-code-signing-route-141)); U1–U4 and replacement model/runtime review are tied to #120, with [#104](https://github.com/heaje/muteinous/issues/104) required before adoption. Retained runtime and recognizer provenance/admission obligations now have an explicit owner [#160](https://github.com/heaje/muteinous/issues/160); deferred native Linux/macOS CPU inference and applicable platform artifact review are tracked in [#161](https://github.com/heaje/muteinous/issues/161) without expanding first-release scope. U13 needs an exact-artifact release-time record, not clearance; independent legal review required by accepted decisions remains unresolved. The maintainer's stated VC++ plan is an install-time prerequisite; permission remains for legal review. The maintainer stated in 2026-12-10 chat that they held no Visual Studio license; this historical self-report is not independently verified or an assertion of current status. CPython's `vcruntime140.dll` and NumPy's renamed `msvcp140` remain open. Packaging-tool, Python-runtime and VC++-prerequisite research records a coordinator recommendation and maintainer planning choices, not formal tool selection or adoption. D166 selects standalone Windows installer packaging to be added only when the desktop app exists; it does not select the installer tool: [windows-packaging-research.md](windows-packaging-research.md). |

#### issue 120

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#120](https://github.com/heaje/muteinous/issues/120) | #116 research complete in [PR #117](https://github.com/heaje/muteinous/pull/117); 2026-12-07 interview chooses research/verification first, no implementation go-ahead. #104 mandatory, strict timing/windowing, exact artifact/legal and concurrency/memory qualification pending. See [adoption plan](aligner-adoption-proposal.md). Wav2vec2 retirement only on successful separately approved adoption; no permanent production fallback. | 

#### issue 124

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#124](https://github.com/heaje/muteinous/issues/124) | Required censorship boundary research (fixed cap and adaptive investigation); coordinate #104/#99/#108. No edit defaults adopted. |

#### issue 125

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#125](https://github.com/heaje/muteinous/issues/125) | Closed completed 2026-12-10 UTC; see the [exact maintainer closure comment](https://github.com/heaje/muteinous/issues/125#issuecomment-7572291117). Retain published sherpa-onnx for Parakeet and separate published onnxruntime for alignment; no consolidation prerequisite, custom build, replacement adapter or alternate export for consolidation now, dependency/admission change or loader authorization. The alternative plain-ORT Parakeet graph appears plausible from read-only evidence, but its execution/transcript equivalence is unproven; earlier studies exercised the current two-runtime configuration. #105's later authorized import and CPU-session tests are recorded in its evidence record; Parakeet/sherpa recognizer and frozen-layout execution remain unauthorized. #110 combined footprint and #97 judge integration remain separate, and #104 remains independently required before #120 adoption. CPU-only recognizer decision remains in the [2026-12-08 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) / PR #129. |

#### issues 78 and 82

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#78](https://github.com/heaje/muteinous/issues/78), [#82](https://github.com/heaje/muteinous/issues/82) | The Vulkan/Whisper path was removed by the 2026-12-08 CPU-only decision ([Amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)); do not treat GPU acquisition or qualification as pending. Throughput/memory/concurrency measurement on other hardware remains open in [#123](https://github.com/heaje/muteinous/issues/123), using the current PR #131 policy. One PR #119 real-installation run is recorded in the [speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a); its word timings were not compared. |

#### issue 68

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#68](https://github.com/heaje/muteinous/issues/68) | Evidence-based cross-context occurrence namespace compatibility; durable allocations already implemented, not equivalence evidence. |

#### issue 96

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#96](https://github.com/heaje/muteinous/issues/96) | M3.5 language assessment ([PR #148](https://github.com/heaje/muteinous/pull/148), [guide](language-assessment.md)): path and script heuristics, tag tables and thresholds are qualified only on generic synthetic fixtures; no real-installation evaluation (tracked in [#153](https://github.com/heaje/muteinous/issues/153); needs separate authorization; private data stays local). Not implemented: persisted evidence in scan metadata (D64), plugin-supplied hints, the speech job skipping known-unsupported audio, installed-outcome comparison (D59–D62), and the final planned-edit boundary check (M3.8, [#99](https://github.com/heaje/muteinous/issues/99)). Maintainer choices 2026-12-10 (segment-scoped evidence overrides asset-scoped, three-letter language tags other than English count as unsupported, `LanguagePortion` is the single value type) are recorded in the [decision-log amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96). |

#### later decisions

| Tracking | Outstanding scope / resumption |
| --- | --- |
| Later decisions | D15 original/backup resolution (M4); D111/D112 reclamation/reader references and historical-cache policy remain deferred; D87 automatic job resumption is deferred and no power-loss durability guarantee is made; see [storage](storage-foundation.md) and PR #85. Native reconstruction/loader/install safety still open: WAV accepted padding variants (missing final pad or pad included in data size), loop metadata, arbitrary AST variants, independent game-facing acceptance; WAV float/other codecs unsupported, discovery probe AST-signature-only. |

Keep real-game evidence local; record exact revisions, environments, methods, results and limits in the tracking issue/PR or permanent evidence docs. Synthetic tests do not establish game compatibility.

### Earlier verification and release gates

**Tracking disposition (#155):** the maintainer/coordinator owns the following retained verification obligations under the [development policy](development.md#work-unit-and-review-policy) (see also the original issues and evidence). Register-only tracking for externally blocked or event-dependent checks does not waive them or authorize execution. The separately actionable speech obligations have focused open issues (#159–#161). The remaining older obligations are disposed below; create or reopen a focused issue when the maintainer authorizes a concrete verification work unit or evidence reveals a defect. No new milestone or release commitment is implied.

#### blake3

- **BLAKE3 (register-only; resume on authorized hardware/cache-eviction access; #52 / [PR #59](https://github.com/heaje/muteinous/pull/59)):** native Linux/macOS measurements deferred indefinitely (no maintainer hardware; no macOS runner/job planned). Native Windows genuine cold-cache measurements remain open; native Linux/macOS cold-cache measurements if resumed. Use the existing harness with separately authorized documented eviction and evidence of effectiveness; retain the full workload/concurrency matrix, locked production implementation, environment/repeats and actual results. Historical warm-cache Windows/WSL2 runs are not cold-cache/native-Linux evidence. Former interim two-job source-I/O default superseded by the serial job amendment; no universal heuristic/calibration required. [Benchmark evidence and method](source-validity.md#follow-up-benchmark-and-advisory-recheck-2026-11-26).

#### native-format-20

- **Native-format #20 (register-only; resume on authorized platform, tool, packaging or loader work):** retain `poc/native-formats-issue-20` ([pinned experiment](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda), [PR #61](https://github.com/heaje/muteinous/pull/61)). Outstanding native Linux/macOS POSIX `killpg` timeout control and Ogg reproduction, Linux/macOS-built and official-release package exclusion checks, per-binary/bundled vgmstream licensing audit, arbitrary AST variants and loader/install safety. Hosted canonical AST reruns passed on all three OSes in run 2, not general compatibility or repeatable timing; controlled/dedicated or repeated-instance timing needed for repeatability. See [AST](../.agents/findings/ast-pcm-roundtrip.md) and [Vorbis](../.agents/findings/vorbis-lossy-roundtrip.md).

#### d164-d165

- **D164–D165 (register-only; D164 depends on scheduled events/compatible update evidence, D165 remediation explicitly deferred pending maintainer authorization; originating #7/#4 closed):** [PR #128](https://github.com/heaje/muteinous/pull/128) is merged evidence of a grouped GitHub Actions update PR title; scheduled recurrence, other group behavior and bundled uv compatibility remain unverified; alerts/security updates verified. D165 no-bypass discrepancy deferred by maintainer, not an M3.0 acceptance blocker; no policy amendment or settings change. Revisit removal or explicit policy amendment and reverification when authorized.

#### code-signing

- **Code signing ([#141](https://github.com/heaje/muteinous/issues/141)):** maintainer answers recorded 2026-12-10 in the [decision brief](code-signing-decision.md): first release (all channels) may ship unsigned; intended later route SignPath Foundation after an unsigned installer release; no paid route; no application or inquiry authorized yet; recorded as [Amendment 2026-12-10](architecture/decisions-amendments-december.md#amendment-2026-12-10-windows-code-signing-route-141); workflow changes not written; all signing work is tracked in #141 and Store/MSIX research in [#150](https://github.com/heaje/muteinous/issues/150). Nothing has been applied for, purchased or signed. Signing does not resolve any license, notice or provenance item (U12/U13).

#### d166

- **D166 (register-only; resume before official publication under separate maintainer authorization; originating #8/#4 closed):** before official publication, perform refusal drills (existing draft/tag/inventory conflicts), failed-run recovery beyond deletion, and human publication-gate walkthrough. Five historical exact-main release preflights passed; detailed checksums/permissions/metadata are executor-reported, nothing published. See D166 coverage for exact runs.

#### redistribution

- **Redistribution:** audit actual frozen dependency/binary graph, SBOM, crate notices/features and required notices before distribution; earlier audit incomplete. #140 owns exact frozen-bundle checks; #160 owns retained CPU runtime/recognizer provenance; #120 owns replacement-specific provenance and #161 applicable deferred platform variants. [Licensing policy](licensing.md#release-time-verification).

## Evidence boundaries

Required CI, independent review, implementation acceptance, qualification and release readiness are separate gates. Linux/macOS CI is portable-marked tests only; historical M1 tree-equivalent PR checks and exact-main release preflights are distinct evidence, not exact-main PR-event checks or all-platform coverage. See D165–D166 in the coverage ledger. #50 context-model measurements are preliminary research, not admitted-model or held-out real accuracy qualification ([closure evidence](https://github.com/heaje/muteinous/issues/50#issuecomment-7232398264), [retained research](https://github.com/heaje/muteinous/tree/a65a97a9c94ce2243ca498f0ea63599afda0ed24)). Preserve source-validity and initial-release scope restrictions.
