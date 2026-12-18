# Outstanding verification register

This is the cross-task coordination index, not a progress log. Verify live issue status, assigned owner and exact accepted revision before work. Read the [decision index](../docs/architecture/decisions.md), [coverage index](../docs/architecture/decision-coverage.md), and [retained verification details](../docs/verification-evidence.md) for the full evidence, restrictions, resumption conditions and historical source links. An unchecked obligation is not a pass or waiver.

## Next

M1/M2 implementation is accepted; qualification and release readiness remain incomplete. M3 foundations #94/#96 are accepted but provisional or synthetic-fixture qualified only. Follow the [M3 work units](https://github.com/heaje/muteinous/issues?q=is%3Aissue+is%3Aopen+milestone%3A%22M3+%E2%80%94+Automated+Filtering+and+Censorship+Preview%22), not this index for live task assignment. #92 is closed with catalog v1 included in wheel/sdist, but not production-wired, qualified, or legally cleared; matching belongs to #95 and regional configuration to #167. #93 context-model research does not authorize adoption. Audiobook PoC #72–#74 is on hold and branch-only; no synchronization or production adoption without authorization. #64 multimedia feasibility prioritizes codecs/reconstruction; #65 Oodle lower priority. [Full coordination context](../docs/verification-evidence.md#next).

## Deferred verification

### Word catalog #92

Catalog v1 (`1.0.0`) is "expected to improve," not qualified; #92 is closed. The [development status](../docs/word-catalog-development.md) records the five-region reference catalog. Retained benign sets have zero unconditional hits, with 13 synthetic and 2 public-domain contextual referrals; downstream judgment outcomes are unverified. Previous qualification gates and evidence are historical. [WC-D20](../docs/architecture/decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20) permits v1 publication with required notices; [#178](https://github.com/heaje/muteinous/issues/178) owns artifact inclusion and tests.

The wheel and sdist include catalog v1 and required notices/license copies, but the catalog is not wired into production, not qualified, and has no legal-clearance claim. PR #177 addressed the catalog-suite timeout and passed CI; earlier failures remain historical.

### M2 qualification and later integration

| Tracking | Current gate / resumption |
| --- | --- |
| [#103](https://github.com/heaje/muteinous/issues/103) closed | One Windows read-only discovery/scan/reuse result; not real speech reuse, native AST or general game compatibility. Retain all exclusions and blocked OS/race limits. [Evidence and limits](../docs/verification-evidence.md#issue-103). |
| [#104](https://github.com/heaje/muteinous/issues/104), [#162](https://github.com/heaje/muteinous/issues/162) | #104 remains mandatory before #120. #162 closed 2026-12-18 after acceptance of the interface at head `74402c33`, CI remediation in PR #181, and maintainer acceptance of the independent-review coverage limit ([closure](https://github.com/heaje/muteinous/issues/162#issuecomment-7831163369)). Held-out evaluation still requires frozen criteria and separate authorization; NeMo runner, human transcript/recognition/coverage, language, overlap and memory checks remain unverified. Listening measures cut usability, not millisecond timing; #120 reviewer confirmation outstanding. Pilot unpublished and provisional; #124 owns margins. [Evidence and limits](../docs/verification-evidence.md#issue-104). |
| [#159](https://github.com/heaje/muteinous/issues/159) | Maintainer/coordinator schedules separately authorized real speech reuse across processes with current CPU runtime, source/signature validation, observed reuse without inference, aggregate-only evidence and independent acceptance. [Evidence and limits](../docs/verification-evidence.md#issue-159). |
| [#105](https://github.com/heaje/muteinous/issues/105) closed evidence task; [#140](https://github.com/heaje/muteinous/issues/140), [#160](https://github.com/heaje/muteinous/issues/160), [#161](https://github.com/heaje/muteinous/issues/161) | U1–U16 remain open; no legal clearance or waiver. #140 owns frozen bundle/tool/runtime/notices; #160 retained CPU runtime/recognizer provenance; #161 deferred native Linux/macOS CPU inference and platform artifact review; #120 replacement-specific legal/admission gates. First release waits for #120; legal review, exact artifact and VC++/Python/NumPy obligations remain. [Evidence and limits](../docs/verification-evidence.md#issue-105). |
| [#120](https://github.com/heaje/muteinous/issues/120) | NeMo INT8 candidate only; wav2vec2 remains baseline until separately approved successful adoption. Research-first, #104 mandatory, strict D68 timing/windowing, exact artifact/legal, CPU concurrency/memory and other readiness gates; no automatic FP32 fallback. [Evidence and limits](../docs/verification-evidence.md#issue-120). |
| [#124](https://github.com/heaje/muteinous/issues/124) | Fixed-cap/adaptive censorship boundary research; coordinate #104/#99/#108. No edit defaults adopted. [Evidence and limits](../docs/verification-evidence.md#issue-124). |
| [#125](https://github.com/heaje/muteinous/issues/125) closed | No consolidation adoption; retain published sherpa-onnx and separate published onnxruntime. No custom build, alternate export, dependency/admission or execution authorization. #110 and #97 separate; #104 mandatory. [Evidence and limits](../docs/verification-evidence.md#issue-125). |
| [#123](https://github.com/heaje/muteinous/issues/123), [#78](https://github.com/heaje/muteinous/issues/78)/[#82](https://github.com/heaje/muteinous/issues/82) historical | CPU-only; GPU/Vulkan/Whisper removed. Other-hardware CPU throughput/memory/concurrency and word timing comparison outstanding; PR #131 worker/thread and audio-in-flight limits control. [Evidence and limits](../docs/verification-evidence.md#issues-78-and-82). |
| [#68](https://github.com/heaje/muteinous/issues/68) | Evidence-backed occurrence namespace equivalence remains open; durable allocations are not equivalence evidence. [Evidence and limits](../docs/verification-evidence.md#issue-68). |
| [#96](https://github.com/heaje/muteinous/issues/96), [#179](https://github.com/heaje/muteinous/issues/179), [#153](https://github.com/heaje/muteinous/issues/153), [#99](https://github.com/heaje/muteinous/issues/99) | Synthetic-only language heuristics; separately authorized real-installation qualification #153. #179 owns persisted D64 hints/evidence and known-unsupported speech-job skipping; plugin hints remain optional. Installed-outcome comparison belongs to #100 and final boundary checks to #99. [Evidence and limits](../docs/verification-evidence.md#issue-96). |
| Later decisions | D15 originals, D111/D112 reclamation/reader references/cache, D87 auto-resumption deferred; no power-loss durability guarantee. Native reconstruction/loader/install safety and format acceptance outstanding. [Evidence and limits](../docs/verification-evidence.md#later-decisions). |

Keep real-game evidence local; record exact revisions, environments, methods, results and limits in the issue/PR or permanent evidence docs. Synthetic tests do not establish game compatibility.

### Earlier verification and release gates

The maintainer/coordinator owns register-only obligations under the [work-unit policy](../docs/development.md#work-unit-and-review-policy). Resume only on the stated trigger/authorization, create or reopen a focused issue when concrete work is authorized or a defect is found. No waiver or new milestone commitment.

| Tracking | Resumption / blocker |
| --- | --- |
| #52 BLAKE3 | Authorized hardware/cache eviction; native Windows genuine cold-cache outstanding, native Linux/macOS deferred indefinitely; no macOS runner/hardware. [Evidence and limits](../docs/verification-evidence.md#blake3). |
| #20 native-format | Authorized platform/tool/package/loader work; POSIX timeout/Ogg reproduction, package exclusions, notices/licensing, arbitrary AST and loader/install safety; synthetic AST does not establish general compatibility. [Evidence and limits](../docs/verification-evidence.md#native-format-20). |
| D164/D165 (#7/#4 closed) | Scheduled group recurrence/compatible update evidence; no-bypass discrepancy intentionally deferred pending maintainer authorization, not waived. [Evidence and limits](../docs/verification-evidence.md#d164-d165). |
| [#141](https://github.com/heaje/muteinous/issues/141), [#150](https://github.com/heaje/muteinous/issues/150) | Unsigned first release permitted; intended later SignPath route after installer release; no paid route/application/inquiry/signing authorized. Store/MSIX separate research. [Evidence and limits](../docs/verification-evidence.md#code-signing). |
| D166 (#8/#4 closed) | Before official publication, separately authorized refusal drills, failed-run recovery and human publication-gate walkthrough. Prior preflights not publication. [Evidence and limits](../docs/verification-evidence.md#d166). |
| Redistribution | #140 exact frozen-bundle graph/SBOM/notices, #160 retained runtime/recognizer, #120 replacement, #161 platform variants; prior audit incomplete. [Evidence and limits](../docs/verification-evidence.md#redistribution). |

## Evidence boundaries

Required CI, independent review, implementation acceptance, qualification and release readiness are separate. Portable Linux/macOS CI is not native inference or comprehensive platform qualification. Historical tree-equivalent and release preflight checks are not exact-main PR-event checks. #50 research is preliminary, not model admission or held-out accuracy. [Full evidence boundaries](../docs/verification-evidence.md#evidence-boundaries).
