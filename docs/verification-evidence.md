# Retained verification evidence and obligations

> **Retained Phase 1 disposition record:** The exact accepted coordination details are retained here for evidence, limits, blockers, and resumption criteria. For current task assignment and live coordination use the [outstanding verification index](../.agents/current-state.md) and live issues. This is not a second task tracker or a new approval.

> **#82 coordination:** serial queue migration is in [PR #118](https://github.com/heaje/muteinous/pull/118); bounded in-job workers, performance settings and preparation identity version 2 are implemented in [PR #119](https://github.com/heaje/muteinous/pull/119). One real-installation run is recorded in the [speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a); other-hardware performance and word-timing comparison remain unverified. [PR #131](https://github.com/heaje/muteinous/pull/131) implements the revised physical-core worker default and audio-in-flight cap. GPU recognition was removed by the 2026-12-08 decision. Preserve the #105/#116 evidence and applicable restrictions now tracked by #140, #209 and #210 ([2026-12-23 ownership split](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210)) and #161 (#120 closed not planned 2026-12-19; NeMo INT8 not adopted, see [record](speech-boundary-research-2026-12.md)).

M1 (#16–22) and M2 (#50–55, #79) implementation accepted; qualification and release readiness remain incomplete. M3.0 [#91](https://github.com/heaje/muteinous/issues/91) / [PR #106](https://github.com/heaje/muteinous/pull/106) is the documentation checkpoint; verify live acceptance and exact-head CI/review in GitHub.

The following is the retained Phase 1 snapshot of cross-task obligations, not live coordination or a progress log. Reconcile its historical disposition against the current index and tracking issues before acting. See the [decision log](architecture/decisions.md), [coverage ledger](architecture/decision-coverage.md), and the [pinned pre-consolidation register](https://github.com/heaje/muteinous/blob/ad312a045fa74b551c2124dd827d11b494a1812f/.agents/current-state.md#deferred-verification) for historical evidence, exact revisions, commands, and limitations. An unchecked obligation is not a pass or waiver.

## Next

- M3 foundations: effective censorship configuration [#94](https://github.com/heaje/muteinous/issues/94) ([PR #146](https://github.com/heaje/muteinous/pull/146)) and shared language assessment [#96](https://github.com/heaje/muteinous/issues/96) ([PR #148](https://github.com/heaje/muteinous/pull/148)) are merged; their defaults and heuristics are provisional or synthetic-fixture-qualified only (see the #96 row below and the ledger rows D172/D179/D181). Context-model research [#93](https://github.com/heaje/muteinous/issues/93) is complete (summary below). Catalog v1 tracking [#92](https://github.com/heaje/muteinous/issues/92) is complete under the [2026-12-17 clarification](architecture/decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92); WC-D20 pre-shipment checks remain applicable. Current catalog `1.1.0` has 307 entries, 1,170 forms and 1,227 profiles and is loaded by production matching under the [2026-12-23 #95 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95). Validity/regression checks pass; remeasured benign controls show zero unconditional hits, with 13 contextual referrals across 30 synthetic rows and 2 across 401 public-domain rows. Judge outcomes are not established. The catalog remains unqualified. The WC-D20 notices and upstream license copies are required. Regional selection and settings migration were added under [#167](https://github.com/heaje/muteinous/issues/167) / [PR #219](https://github.com/heaje/muteinous/pull/219), tested with synthetic catalogs only; production catalog matching is implemented under #95. Remaining M3 work units #97–102 and dependencies live in their issues. Research, acquisition/adoption and integration are separate approvals. M3.0 planning was accepted in #91/PR #106; consult current open issues for implementation and qualification assignments.
- Audiobook PoC [#72](https://github.com/heaje/muteinous/issues/72)–[#74](https://github.com/heaje/muteinous/issues/74) on hold for further work; [PR #132](https://github.com/heaje/muteinous/pull/132) synchronized accepted main through #131 and [PR #133](https://github.com/heaje/muteinous/pull/133) added AB5 fallback harness/evidence, both on the PoC branch only. Retain evidence; no further synchronization or production adoption without authorization. #86 main-side scope accepted; #74 retains PoC-only import cleanup before any separately approved production adoption.
- [#64](https://github.com/heaje/muteinous/issues/64) bounded multimedia feasibility prioritizes game codecs/reconstruction; [#65](https://github.com/heaje/muteinous/issues/65) Oodle lower priority. Neither authorizes adoption.
- [#93](https://github.com/heaje/muteinous/issues/93) context-model research recommends Phi-4-mini on plain ORT with prefix reuse behind a thin judge interface as the recommended starting point for a separate adoption decision; nothing is adopted. **2026-12-28 (#241):** the maintainer provisionally adopted Phi-4-mini ([record](context-model-decision.md)); nothing is integrated or qualified. **2026-12-29 (#110):** a Windows sizing simulation measured the combined footprint ([record](context-judge-memory.md)); a physical 8 GB PC is unmeasured. The requirement not to hold speech models and the judge loaded together on any PC is decided but not implemented ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-do-not-hold-speech-and-judge-models-together-110)). The judge's role when always-censor is a strong baseline ([#109](https://github.com/heaje/muteinous/issues/109)) and accuracy beyond one transcript and one labeller remain unqualified. See the [protocol](context-model-evaluation.md) and [results](context-model-evaluation-results.md). The phrase-level censoring unit ([#108](https://github.com/heaje/muteinous/issues/108)) is decided but not evaluated or qualified ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108)).

## Deferred verification

### Issue 92 — project-owned regional word catalog (historical disposition, clarified 2026-12-17)

This section preserves the 2026-12-15 bounded-status record as history. The current #92 catalog tracking work is complete; WC-D20 supersedes the prior formal qualification and G1 publication blockers for v1. At that historical point the catalog was version `1.0.0`, had 307 entries and was not production-wired. The current benign-set gate means zero unconditional hits in each retained set; contextual referrals are permitted and reported separately. Current `1.1.0` results are zero unconditional hits, 13 synthetic contextual referrals (30 rows) and 2 public-domain contextual referrals (401 rows). These results do not establish judge outcomes. Catalog text may ship only with the WC-D20 `NOTICES.md` credit and upstream license copies. See the [current clarification](architecture/decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92) and [#95 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95) for production loading.

Historical acknowledgement and review evidence below applies to the earlier `0.8.0-draft` snapshot and its risk-acceptance record only. It is not current v1 qualification evidence, a legal-clearance claim, or a current list of v1 blockers.

The earlier WC-D19 record applied to catalog `0.8.0-draft`, SHA-256 `40f84f07fb358062f799bdb998de943645b81bc4e208c7a813c4acfc2db0aaf5`, at `a4133b2`; approval-time head `f87ddcb8ff45ff51b4bb9d66510629b81cff8634` preceded the documented round-2 changes. The earlier disposition and identities remain in the [WC-D19 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92).

Maintainer acknowledgements at that snapshot: C3-C7 recorded by the maintainer; C8 wording review PASS at 2720f00 by wording-reviewer-2026-12-15; C1 route (iii) rights re-review PASS at 2720f00 by rights-reviewer-2026-12-15. At a4133b2, linguistic re-check `linguistic-reviewer-c-2026-12-15` PASS by inspection (no runtime probe); rights delta re-check `rights-reviewer-c-2026-12-15` REVISE with one finding, retained by maintainer risk acceptance (not clearance). C2 E-R2-01 is covered by that rights re-review for the e0114 record only. Reviews were AI reviews in the authors' model families, not human independence. The old record made no legal-clearance claim. Its E-C03 lineage / AI-assisted GPL label / Chapman non-US / game-derived sub-questions, 21 caveated contextual rationales, local full-suite and exposed-regression metrics for `91fe02b`, role independence, formal recall gap, and manual G7 review were specific to that earlier proposal; these are not reasserted as current v1 blockers or qualification requirements.

Two holdout attempts (1,592 and 537 cases) were unusable as formal TEST. Both attempts and all material exposed to compiled lists are development-only and barred from any future holdout. Raw datasets were deleted 2026-12-15 after preserving a hash-only fingerprint inventory for overlap checks. No formal qualification was performed. macOS portability CI could not run: runner never assigned, three attempts cancelled after 15 minutes; maintainer accepted Windows+Linux results only. This applies to approval-time head f87ddcb; PR heads 9fced3a and a4133b2 passed all three required checks. Record the original macOS result as unavailable, not passing. Full catalog suite run directly passed 230 tests (exit 0); heavy-helper runs stall; CI is the required full check. The current v1 results are recorded in the [2026-12-17 clarification](architecture/decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92).

The later [Windows run 50168925831](https://github.com/heaje/muteinous/actions/runs/50168925831) failed `test_project_catalog_research_contract` because its catalog-suite subprocess exceeded 60 seconds. [PR #177](https://github.com/heaje/muteinous/pull/177) optimized the matcher; [run 50175803186](https://github.com/heaje/muteinous/actions/runs/50175803186) passed the required jobs. The earlier failure remains historical evidence, not a result for the later run.

### M2 qualification and later integration

#### Issue 162 interface evidence

The maintainer accepted PR #166 interface head `74402c33a4a7a96b9752f0762634274dcd578921`; it merged as `ede39781082852af28b8024e82243f03a2717208`. [Run 49205050287](https://github.com/heaje/muteinous/actions/runs/49205050287) passed all three required jobs with generated-speech browser checks. The later [Windows run 49205419556](https://github.com/heaje/muteinous/actions/runs/49205419556/job/151372471207) failed `test_unapproved_host_origin_and_fetch_site_are_refused` with `ConnectionAbortedError: [WinError 10053]`. [PR #181](https://github.com/heaje/muteinous/pull/181) addressed this class of failure by draining the bounded request body and closing the connection; [run 50229559682](https://github.com/heaje/muteinous/actions/runs/50229559682) passed on all three platforms. The original cause was not proven: the original failure reproduced only in a neighboring subcase. The maintainer accepted the independent-review coverage limit, and #162 closed 2026-12-18 ([closure](https://github.com/heaje/muteinous/issues/162#issuecomment-7831163369)). This is not held-out qualification.

#### issue 103

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#103](https://github.com/heaje/muteinous/issues/103) | Verified read-only on one Windows machine (2026-12-09; evidence in the issue comments: [Steam pass](https://github.com/heaje/muteinous/issues/103#issuecomment-7560702126), [GOG and Epic pass](https://github.com/heaje/muteinous/issues/103#issuecomment-7574858101), [scope note](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)): Steam, GOG and Epic discovery (Epic needed the current-launcher fix in [PR #138](https://github.com/heaje/muteinous/pull/138) / [#137](https://github.com/heaje/muteinous/issues/137)), manual selection, bounded probe and cancellation, WAV scan coverage on 11 installs, and scan-only durable restart/reuse on seven Steam originals (harness: [PR #135](https://github.com/heaje/muteinous/pull/135)). Not pursued by maintainer decision: real AST (no known game uses it; synthetic-only), cold-cache timings, stale-source/added/removed on real installs (synthetic-only) and restart/reuse on GOG/Epic installs (no WAV game available). Real speech restart/reuse was deferred to #104/#105 at closure and subsequently accepted in the bounded Windows run tracked by [#159](https://github.com/heaje/muteinous/issues/159) (closed 2026-12-19; [evidence and limits](#issue-159)); #104 qualification and #140 packaging are independent. UNC/network paths in launcher metadata (including mapped drives and links to network targets) are refused by automatic discovery, manual selection unchanged: [#139](https://github.com/heaje/muteinous/issues/139) / [PR #144](https://github.com/heaje/muteinous/pull/144). Blocked OS calls and check/open races remain limits; no atomic source snapshot. Never modify registry/game data. #103 is closed completed; the recorded evidence limits and deferred obligations remain. See [WAV](wav-scanning.md), [AST](ast-scanning.md), [scanning](scanning.md). |

#### issue 104

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#104](https://github.com/heaje/muteinous/issues/104) | Closed completed 2026-12-21 as a limited outcome, not qualification ([study and limitations](speech-boundary-research-2026-12.md#104-limited-study-closure-2026-12-21); [issue and aggregate comment](https://github.com/heaje/muteinous/issues/104#issuecomment-7920019021)). Descriptive listening used 32 English clips against a 60-clip target (28 slots could not be filled), wav2vec2 and production 80/80 ms with an 8 ms cosine fade. ASR/reference-aligned counts out of 32 were clean cut 10/32 and 21/32, any residue 10/32 and 7/32, and neighbor damage 14/32 and 5/32; ASR-mode WER was 11/181 reference words. Modes were judged separately by one judge (maintainer), not blinded (mode order concealed), with separately selected unpaired targets (same target on 10 of 32 clips); mode differences cannot be attributed to recognizer, aligner, or selection. Timing was not assessed; there were no confidence intervals or significance tests. Duplicate check was incomplete (transcript text for only 48 of 300 prior held-out records), overlap with pilot/development/unresolved material is unknown, and there were no non-English or non-speech clips. Reviewer confirmation of listening method was not obtained; some supporting checks reported by reviewers were not independently re-verified. Not pass/fail, no adoption or production change. Remaining #104 scope: #188/#189 per-machine CPU throughput/peak memory (part of #123); #200 overlapping/multiple speakers; #201 unsupported-language and silence/non-speech false positives; coverage not measured; broader human-reference qualification not performed. No further re-run decided. #120 is closed not planned; its NeMo gate and reviewer confirmation are historical. Repeating the headline figures here is part of this reviewed docs change. |

#### issue 159

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#159](https://github.com/heaje/muteinous/issues/159) closed 2026-12-19 | The maintainer accepted the bounded aggregate-only Windows real speech restart/reuse evidence from [PR #187](https://github.com/heaje/muteinous/pull/187). [#103 closure](https://github.com/heaje/muteinous/issues/103#issuecomment-7575986038) transferred this check; #105 closed without it. PR #85 provides synthetic persistence evidence and PR #135 real scan-only evidence. The accepted run and its limits are recorded below. Separate from #104/PR #136 and #140. |

**2026-12-18 bounded real speech restart/reuse experiment:** A research-only
harness is retained in [`benchmarks/speech_restart/`](../benchmarks/speech_restart/README.md).
It follows the PR #135 process-separated scan harness pattern and uses the
video-game plugin's WAV scan job plus the existing installation persistence
composition. The tested harness commit (the run's repository SHA) was
`4a85f8b2ef3b6c55256fd37b7b054a9ad1288511`. Ten shortest fully-decodable WAVs
in voice-like directories were selected from one installation, identified only
as “Installation A.” All three separate processes scanned 10/10 candidates
with zero failures, each produced 10 recognized clips containing 10 recognized
words, and used scan configuration `{"formats":["wav"],"schema":1}`. The
recognizer/aligner signature SHA-256 was
`9c8e6a62c859b3060792055f86349a70dec4813a2b008c3405b6cbaae51122de`.

The baseline ModelStore verified all six files:

| Model identity | Runtime | File SHA-256 |
| --- | --- | --- |
| Parakeet TDT 0.6B v2 int8 recognizer | sherpa-onnx 2.0.3 | `encoder.int8.onnx`: `92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b` |
| same | same | `decoder.int8.onnx`: `4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41` |
| same | same | `joiner.int8.onnx`: `77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428` |
| same | same | `tokens.txt`: `ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d` |
| wav2vec2-base-960h ONNX int8 aligner | ONNX Runtime 1.32.0 | `model.onnx`: `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1` |
| same | same | `vocab.json`: `4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5` |

Run environment and execution settings were Python 3.14.10, NumPy 2.5.5,
Windows 11 (OS version `10.0.26300`), 24 logical / 12 physical CPUs, and RAM
class up to 32 GiB. The run used 10 workers and one thread per worker.

| Phase | Recognized clips / words | Recognizer calls | Aligner calls | Source fingerprints |
| --- | ---: | ---: | ---: | --- |
| A — publish | 10 / 10 | 10 | 10 | 10 |
| B — restart/reuse | 10 / 10 | 0 | 0 | 10 |
| C — independent fresh store and analysis | 10 / 10 | 10 | 10 | 10 |

All three phases required nonempty valid recognized results. Within each phase,
the complete speech source-fingerprint mapping equaled both the current scan
mapping and its persisted/reopened scan mapping; the complete mappings also
matched across A, B, and C (10 entries in each). These full mappings are folded
into the phase result digest; raw keys and values are not retained in this
repository. Thus persisted reuse produced no inference calls, and the reopened
results matched both the published phase and an independent fresh analysis.
The harness bounds each phase to 180 seconds for this run (20 minutes maximum
by default), closes child stdin, redirects output to private log files, marks
progress, and kills a timed-out Windows process tree. The earlier attempt's
captured Phase C failure was a missing fresh-store directory before
`ResultStore` initialization. The original seven-hour idle wait itself cannot
be conclusively attributed: no live process trace or log survived its forced
termination. There is no evidence to identify a pipe or lock as its cause.
No title, source path, clip ID, transcript, or raw result is retained in this
repository.

The independent analysis comparison establishes persisted-result equality only;
it is not timing or recognition-accuracy evidence. This experiment does not
establish atomic source snapshots, power-loss durability, broad game coverage,
or human-reference qualification. The maintainer accepted this bounded evidence
and #159 closed 2026-12-19; that acceptance does not expand these limits or
qualify speech. See [PR #187](https://github.com/heaje/muteinous/pull/187) and
the [closed issue](https://github.com/heaje/muteinous/issues/159).

#### issue 105

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#105](https://github.com/heaje/muteinous/issues/105) (closed evidence task) | Scope: bundled frozen Windows x64 / CPython 3.14 app; models fetched on demand under D144; the first release no longer waits for [#120](https://github.com/heaje/muteinous/issues/120) (maintainer decision 2026-12-19; wav2vec2 remains the aligner; #120 closed not planned, NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)). Evidence only, no legal clearance; affected admission/distribution blocked; all U1-U16 remain open (as of that record; U1–U4 were dispositioned on 2026-12-23 by the [#209 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209)). See the [unresolved-items register](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions), [Appendix D notice map](speech-runtime-provenance-evidence.md#d-exact-binary-notice-map-windows-x64-cpython-314-locked-set-2026-12-10-utc), and [licensing inventory](licensing-inventory.md). Hand-offs: build-dependent checks (frozen layout, packaging tools/U15, Python runtime, exact-bundle notices) in [#140](https://github.com/heaje/muteinous/issues/140); U1–U4 are now tracked under #209 ([2026-12-23 ownership split](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210)) (that split moved ownership only; the U1–U4 disposition noted above came after it), replacement-specific review is not a first-release gate, and [#104](https://github.com/heaje/muteinous/issues/104) the qualification gate for any NeMo adoption; #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](speech-boundary-research-2026-12.md)). Retained runtime and recognizer provenance/admission obligations are tracked under #140, #209 and #210 ([2026-12-23 ownership split](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210)); deferred native Linux/macOS CPU inference and applicable platform artifact review are tracked in [#161](https://github.com/heaje/muteinous/issues/161) without expanding first-release scope. U13 needs an exact-artifact release-time record, not clearance; independent legal review required by accepted decisions remains unresolved. The maintainer's stated VC++ plan is an install-time prerequisite; permission remains for legal review. The maintainer stated in 2026-12-10 chat that they held no Visual Studio license; this historical self-report is not independently verified or an assertion of current status. CPython's `vcruntime140.dll` and NumPy's renamed `msvcp140` remain open. Packaging-tool, Python-runtime and VC++-prerequisite research records a coordinator recommendation and maintainer planning choices, not formal tool selection or adoption. D166 selects standalone Windows installer packaging to be added only when the desktop app exists; it does not select the installer tool: [windows-packaging-research.md](windows-packaging-research.md). |

> **Superseded 2026-12-17:** The #105 snapshot's independent-legal-review requirement and “permission remains for legal review” wording are historical, not current gates. The maintainer decides admission/distribution per exact artifact and records license facts, notices and accepted residual risk under the [per-artifact licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). This does not waive technical, provenance/authenticity, expected-hash or license-imposed obligations.

#### issue 120

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#120](https://github.com/heaje/muteinous/issues/120) | #116 research complete in [PR #117](https://github.com/heaje/muteinous/pull/117); was research/verification first, with no implementation go-ahead. #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](speech-boundary-research-2026-12.md)). The 2026-12 [#104](https://github.com/heaje/muteinous/issues/104) held-out listening did not meet the frozen criteria for NeMo. Aggregate-only 2026-12-19 development listening with margins favored wav2vec2. Wav2vec2 remains baseline; no model adopted. Strict timing/windowing, exact artifact license/provenance, concurrency/memory evidence and other readiness gates remained open for NeMo INT8; the maintainer's per-artifact admission/distribution decision follows the [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). See [adoption plan](aligner-adoption-proposal.md). Wav2vec2 retirement only on separately approved successful adoption; no permanent production fallback. The first release no longer waits for #120 (maintainer decision 2026-12-19). |

#### issue 124

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#124](https://github.com/heaje/muteinous/issues/124) | Required censorship boundary research (fixed cap and adaptive investigation); coordinate #104/#99/#108. Earlier development evidence found 80/80 clean in 87.5% of cuts with neighbor damage in 2.5%; 80/140 left no target audio in 97.5% but caused neighbor damage in 50%. The limited #104 study is not qualification. A [neighbor-bounded-tail round](speech-boundary-research-2026-12.md#predeclared-design-neighbor-bounded-tail-development-round-2026-12-21) is predeclared design. Dated note (2026-12-22): the round was run and listening completed that day; its aggregates are held privately and not published. A later fresh-pool round was run the same day with [published counts](speech-boundary-research-2026-12.md#result-fresh-pool-bounded-cut-round-2026-12-22); no production/default change is in effect; on 2026-12-22 the maintainer recorded the neighbor-bounded tail rule as the decided design for the future censoring step (#99), not implemented ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99)). In-sample development evidence, not qualification or #104 held-out. Its fixed rule and limits are in the linked section. Adaptive caps, head tuning and acoustic quiet-gap evidence remain open; no production/default/margin/aligner change is authorized. A fresh pool and separate decision are needed for qualification. Further dated note (2026-12-22): the remaining #124 research ended by the [end of censorship boundary research amendment](architecture/decisions-amendments-december.md#amendment-2026-12-22-end-of-censorship-boundary-research-124). The fixed 80 ms start, 60 ms extra tail and 40 ms guard are accepted on development evidence with no pass mark and no formal qualification; the adaptive, quiet-gap, head-start and held-out items are dropped. Defaults and production are unchanged. |

#### issue 125

| Tracking | Outstanding scope / resumption |
| --- | --- |
| [#125](https://github.com/heaje/muteinous/issues/125) | Closed completed 2026-12-10 UTC; see the [exact maintainer closure comment](https://github.com/heaje/muteinous/issues/125#issuecomment-7572291117). Retain published sherpa-onnx for Parakeet and separate published onnxruntime for alignment; no consolidation prerequisite, custom build, replacement adapter or alternate export for consolidation now, dependency/admission change or loader authorization. The alternative plain-ORT Parakeet graph appears plausible from read-only evidence, but its execution/transcript equivalence is unproven; earlier studies exercised the current two-runtime configuration. #105's later authorized import and CPU-session tests are recorded in its evidence record; Parakeet/sherpa recognizer execution and both runtimes in one process were later tested under #210 on 2026-12-23 ([2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210)); frozen-layout execution remains unauthorized. #110 combined footprint and #97 judge integration remain separate, and #104 remains the qualification gate for any NeMo adoption (#120 closed not planned 2026-12-19). CPU-only recognizer decision remains in the [2026-12-08 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) / PR #129. |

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
| [#96](https://github.com/heaje/muteinous/issues/96) | M3.5 language assessment ([PR #148](https://github.com/heaje/muteinous/pull/148), [guide](language-assessment.md)): heuristics are qualified only on generic synthetic fixtures; real-installation evaluation [#153](https://github.com/heaje/muteinous/issues/153) requires separate authorization. [#179](https://github.com/heaje/muteinous/issues/179) added D64 scan-metadata evidence persistence and known-unsupported speech-job skipping, tested with synthetic fixtures only; heuristic verdicts can skip English audio until qualified. Plugin-provided hints remain optional and unsupplied. Installed-outcome comparison remains with [#100](https://github.com/heaje/muteinous/issues/100) (closed; now tracked in [#386](https://github.com/heaje/muteinous/issues/386)), and final planned-edit boundary checks with [#99](https://github.com/heaje/muteinous/issues/99). Maintainer choices on hint precedence, tag handling and `LanguagePortion` are in the [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96). |

#### later decisions

| Tracking | Outstanding scope / resumption |
| --- | --- |
| Later decisions | D15 original/backup resolution (M4); D111/D112 reclamation/reader references and historical-cache policy remain deferred; D87 automatic job resumption is deferred and no power-loss durability guarantee is made; see [storage](storage-foundation.md) and PR #85. Native reconstruction/loader/install safety still open: WAV accepted padding variants (missing final pad or pad included in data size), loop metadata, arbitrary AST variants, independent game-facing acceptance; WAV float/other codecs unsupported, discovery probe AST-signature-only. |

Keep real-game evidence local; record exact revisions, environments, methods, results and limits in the tracking issue/PR or permanent evidence docs. Synthetic tests do not establish game compatibility.

### Earlier verification and release gates

**Tracking disposition (#155):** the maintainer/coordinator owns the following retained verification obligations under the [development policy](development.md#work-unit-and-review-policy) (see also the original issues and evidence). Register-only tracking for externally blocked or event-dependent checks does not waive them or authorize execution. The bounded #159 run was accepted and that issue closed 2026-12-19; the separately actionable retained speech obligations are tracked in [#140](https://github.com/heaje/muteinous/issues/140), [#209](https://github.com/heaje/muteinous/issues/209), [#210](https://github.com/heaje/muteinous/issues/210) and [#161](https://github.com/heaje/muteinous/issues/161), under the [2026-12-23 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210). The remaining older obligations are disposed below; create or reopen a focused issue when the maintainer authorizes a concrete verification work unit or evidence reveals a defect. No new milestone or release commitment is implied.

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

- **Redistribution:** audit actual frozen dependency/binary graph, SBOM, crate notices/features and required notices before distribution; earlier audit incomplete. #140 owns exact frozen-bundle checks; retained runtime/recognizer provenance is tracked under #140, #209 and #210 ([2026-12-23 ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210)); #120 owned replacement-specific provenance (closed not planned 2026-12-19; NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)); #161 owns applicable deferred platform variants. [Licensing policy](licensing.md#release-time-verification).

## Evidence boundaries

Required CI, independent review, implementation acceptance, qualification and release readiness are separate gates. Linux/macOS CI is portable-marked tests only; historical M1 tree-equivalent PR checks and exact-main release preflights are distinct evidence, not exact-main PR-event checks or all-platform coverage. See D165–D166 in the coverage ledger. #50 context-model measurements are preliminary research, not admitted-model or held-out real accuracy qualification ([closure evidence](https://github.com/heaje/muteinous/issues/50#issuecomment-7232398264), [retained research](https://github.com/heaje/muteinous/tree/a65a97a9c94ce2243ca498f0ea63599afda0ed24)). Preserve source-validity and initial-release scope restrictions.
