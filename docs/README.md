# Muteinous documentation portal

This is a navigation aid, not a source of new requirements. Start from the assigned issue, the exact accepted revision, and the applicable full canonical decisions. Historical experiments, proposals and implementation evidence do not authorize dependencies, model admission, private-data use, execution, production integration or release.

## Normative architecture, scope and policies

| Need | Read |
| --- | --- |
| Canonical requirements and later amendments | [Architecture decision index](architecture/decisions.md); follow the D-number and applicable amendments in full |
| Initial release and deferrals | [Release scope](release-scope.md) |
| Code boundaries and contributor workflow | [Code organization](architecture/code-organization.md); [development policy](development.md); [testing policy](testing.md) |
| Licensing, provenance and notices | [Licensing policy](licensing.md); [licensing inventory](licensing-inventory.md); [brand usage](brand-usage.md) |
| Agent task-start discovery and handoffs | [AGENTS.md](../AGENTS.md); [agent knowledge](../.agents/README.md); [workflows](../.agents/workflows/README.md) |

## Implementation and verification evidence

The [decision coverage index](architecture/decision-coverage.md) records implementation evidence and gaps; it does not define architecture or establish qualification. The [outstanding verification index](../.agents/current-state.md) tracks cross-task gates and resumption conditions, while [retained verification evidence](verification-evidence.md) preserves historical dispositions and limitations. Live issue/PR records govern current task status. The [agent findings and handoffs](../.agents/README.md) are temporary knowledge, not normative requirements.

## Implementation guides

| Area | Guide |
| --- | --- |
| Discovery and native scanning | [Scanning](scanning.md), [AST](ast-scanning.md), [WAV](wav-scanning.md), [Ogg and WAVC](ogg-wavc-scanning.md), [Wwise reading and writing](wwise-reading.md), [MP3 and compressed WAV](mp3-adpcm-reading.md), [Headerless Opus packets](opus-packet-reading.md), [Headerless IMA ADPCM](xbox-adpcm-reading.md), [Microsoft XACT wave-bank reading and writing](xwb-reading.md), [ZIP archives](zip-reading.md), [VPK reading and writing](vpk-reading.md), [Infinity Engine BIF and ACM](infinity-engine-reading.md), [P3A archives](p3a-reading.md), [FBQ archives](fbq-reading.md), [CRAF archives](craf-reading.md), [Unreal pak archives](unreal-pak-reading.md), [Unreal Engine 3 packages](unreal-package-reading.md), [Unreal IoStore containers](unreal-iostore-reading.md), [FMOD, FSB, ISACT and SEAD](fmod-isact-sead-reading.md), [Unity audio](unity-reading.md), [video-game plugin](../src/muteinous/plugins/video_games/README.md) |
| Source identity, validity and persistence | [Source validity](source-validity.md), [storage foundation](storage-foundation.md), [audio storage](audio-storage.md) |
| Speech and job execution | [Speech recognition](speech-recognition.md), [job infrastructure](../src/muteinous/infrastructure/jobs/README.md) |
| Speech memory evidence | [8 GB sizing measurement and recommendation](speech-memory-8gb.md), [combined speech and context-judge measurement and lifecycle decision](context-judge-memory.md) |
| Application workflow composition | [Workflow service](workflow-service.md) |
| Developer diagnostics | [Diagnostic command](diagnostic-command.md) |
| Developer installation | [Install command](install-command.md) |
| Developer model and tool downloads | [Download command](download-command.md) |
| Installation | [Apply and restore](installation.md) |
| Language and filtering configuration | [Language assessment](language-assessment.md), [filtering coverage counts](filtering-coverage.md), [safe preview and suggestions](preview-service.md), [context-judge contract](context-judge.md), [contextual overrides](contextual-overrides.md), [text edit planning](text-edit-planning.md), [audio edit planning](audio-edit-planning.md), [filtering reevaluation](filtering-reevaluation.md), [censorship configuration](censorship-configuration.md), [word catalog requirements](word-catalog-requirements.md), [filtering result bundles](filtering-results.md) |
| Environment and compatibility | [Python compatibility](python-compatibility.md), [development](development.md) |
| Build architecture | [Build architecture plan](build-architecture.md) |
| Desktop UI design reference | [Written design](ui-design/README.md) and [prototype](ui-design/prototype.html); design reference only, and the decisions govern |

## Research, qualification and evidence

Read status and limitations before detailed measurements. Follow the issue and canonical amendments for current obligations; do not treat research recommendations as adoption.

| Area | Status, protocol and retained evidence |
| --- | --- |
| Speech recognition and natural-speech qualification | [Qualification protocol](speech-qualification-protocol.md), [reference harness](../benchmarks/speech_reference/README.md), [local interface design](speech-reference-interface.md), [interface usage](../benchmarks/speech_reference/interface-usage.md), [#104](https://github.com/heaje/muteinous/issues/104), [#162](https://github.com/heaje/muteinous/issues/162) |
| Language-heuristic qualification | [Measurement protocol, count step run, no published results](language-qualification-protocol.md), [language assessment](language-assessment.md), [#153](https://github.com/heaje/muteinous/issues/153) |
| Speech throughput and historical execution research | [Throughput evaluation](speech-throughput-evaluation.md), [harness](../benchmarks/speech_throughput/README.md), [historical GPU evaluation](gpu-speech-evaluation.md), [GPU results](gpu-speech-results.md), [GPU reproduction recipe](gpu-speech-recipe.md), [runtime consolidation research](runtime-consolidation-research.md) |
| Aligner research and separate adoption gates | [Replacement evaluation](aligner-replacement-evaluation.md), [2026-12 speech-boundary development evidence](speech-boundary-research-2026-12.md), [#104 limited-study closure](speech-boundary-research-2026-12.md#104-limited-study-closure-2026-12-21), [#124 predeclared neighbor-bounded-tail round](speech-boundary-research-2026-12.md#predeclared-design-neighbor-bounded-tail-development-round-2026-12-21), [#124 fresh-pool bounded-cuts design](speech-boundary-research-2026-12.md#predeclared-design-fresh-pool-confirmation-of-bounded-cuts-2026-12-22), [#124 fresh-pool bounded-cut result](speech-boundary-research-2026-12.md#result-fresh-pool-bounded-cut-round-2026-12-22), [comparison harness](../benchmarks/aligner_replacement/README.md), [adoption proposal](aligner-adoption-proposal.md), [#120](https://github.com/heaje/muteinous/issues/120) |
| Runtime and model provenance | [Evidence and unresolved restrictions](speech-runtime-provenance-evidence.md), [#160 reconciliation](speech-runtime-provenance-evidence-160-reconciliation.md), [#140](https://github.com/heaje/muteinous/issues/140), [#161](https://github.com/heaje/muteinous/issues/161), [#209](https://github.com/heaje/muteinous/issues/209), [#210](https://github.com/heaje/muteinous/issues/210), [ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210) |
| Context judgment decision and research | [Decision record](context-model-decision.md), [Evaluation protocol](context-model-evaluation.md), [results](context-model-evaluation-results.md), [harness](../benchmarks/context_model/README.md) |
| Word catalog v1 scope and historical research | [WC-D20 and amendments](architecture/decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20), [v1 quality status](word-catalog-qualification.md), [requirements](word-catalog-requirements.md), [development record](word-catalog-development.md), [production handoff](word-catalog-production-handoff.md), [historical results](word-catalog-results.md), [retained harness](../benchmarks/word_catalog/README.md) |
| Packaging and publication | [Windows packaging research](windows-packaging-research.md), [Microsoft Store/MSIX research](microsoft-store-research.md), [code-signing brief](code-signing-decision.md), [code signing policy](code-signing-policy.md), [privacy statement](privacy.md), [unsigned release wording](release-notes-unsigned-windows.md), [#140](https://github.com/heaje/muteinous/issues/140), [#141](https://github.com/heaje/muteinous/issues/141), [#150](https://github.com/heaje/muteinous/issues/150) |
| Audio formats and code reuse | [Issues #64 and #228 comparison](audio-decoder-comparison.md), [Hushpatch format-code reuse screening](format-code-reuse.md), [#228](https://github.com/heaje/muteinous/issues/228), [#64](https://github.com/heaje/muteinous/issues/64) |
| Video for a future movie/TV plugin | [Issue #234 feasibility research](video-feasibility.md), [#234](https://github.com/heaje/muteinous/issues/234) |
| Fingerprinting and native-format experiments | [Fingerprinting harness](../benchmarks/fingerprinting/README.md), [retained experiments and findings](../.agents/README.md) |

## Task-oriented reading paths

- **Implement or review an issue:** complete [task-start discovery](../.agents/README.md#task-start-discovery), then applicable full decision definitions, controlling amendments, coverage, affected guides, code and tests. Follow the [independent-review policy](development.md#delegation-and-independent-review).
- **Speech/aligner/qualification:** start with the [speech guide](speech-recognition.md), [canonical decision index](architecture/decisions.md), [#104 protocol](speech-qualification-protocol.md), [adoption proposal](aligner-adoption-proposal.md) and [provenance limitations](speech-runtime-provenance-evidence.md). Historical GPU evidence is not a current qualification requirement.
- **Filtering and context:** start with [release scope](release-scope.md), [filtering decisions](architecture/decisions-filtering.md), [configuration](censorship-configuration.md), [language assessment](language-assessment.md), and the relevant catalog/context research status.
- **Packaging or release:** start with [release scope](release-scope.md), [licensing policy](licensing.md), [licensing inventory](licensing-inventory.md), [Windows research](windows-packaging-research.md), [signing](code-signing-decision.md) and the [outstanding register](../.agents/current-state.md).
- **Documentation maintenance:** use both canonical indexes, relevant evidence and the [architecture governance](development.md#architecture-documentation-governance) and [work-unit policy](development.md#work-unit-and-review-policy). Preserve exact historical evidence, approvals, outstanding gates and pinned references.

For live status, verify the [open issues](https://github.com/heaje/muteinous/issues) and [pull requests](https://github.com/heaje/muteinous/pulls) rather than treating the portal as a task board.
