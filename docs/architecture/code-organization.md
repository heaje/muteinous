# Python and test organization — D160

**Normative decision:** [D160](decisions.md) (with D159 release phasing). One installable Python distribution under `src/muteinous/`, not multiple applications or a speculative plugin framework. Names below indicate **responsibility**, not frozen APIs or instructions to add empty directories.

```text
pyproject.toml
src/muteinous/
  models/                    # small, content-neutral shared values/invariants
  core/
    filtering/               # policy, matching, language, effective censorship settings (settings.py, effective.py), catalog interface (catalog.py), concrete edit planning
    speech/                  # ASR/alignment coordination and result validation
    temporary_space.py      # shared scan and speech temporary-space policy
    audio/                   # time interval/PCM editing, fades, lossless scratch audio
    ...                      # scan/results/preview/apply/settings coordination
  plugins/
    contracts.py             # smallest justified content-plugin contract
    video_games/             # ONE video-game content plugin
      ...                    # discovery, probing, scanning, reconstruction
      formats/
        errors.py            # shared format reader errors
        audio/               # decode to PCM; rebuild when supported
          base.py            # AudioReader protocol, AudioFormat descriptor
          supported.py       # explicit built-in AUDIO_FORMATS
          ast.py             # AST reader and descriptor
          wav.py             # standalone PCM WAV reader and descriptor
        text/                # documented, not yet created: source-backed D30 text
        containers/          # locate inner assets for readers; do not extract to paths
      scanning/
        inventory.py         # safe installation walk and candidate detection
        job.py               # single installation scan across supported formats and plan validation
        readers.py           # the one path from a sound to its reader, for both jobs
        speech.py            # scheduled speech analysis and bounded in-job workers
  infrastructure/
    sources/                 # verified-original source access and shared path checks
      paths.py               # ordinary source path validation and scan cancellation
    jobs/                    # serial in-process jobs, cancellation/progress
    storage/                 # result bundles, staging, integrity, optional cache
      scan_persistence.py    # durable scan data and provisional namespace allocation
    installation/            # SHARED game-facing writes, ownership, recovery
    inference/               # real model/backends/devices
    persistence/             # user settings and result persistence
      performance_settings.py # persisted speech worker/thread recommendations and overrides
      censorship_settings.py # durable global and per-content censorship settings
    platform/                # platform-specific implementations only as needed
      hardware.py            # standard-library hardware detection
  workflow/                   # composition layer wiring plugins and infrastructure into user operations; shared by cli/ and ui/
  ui/desktop/                # initial desktop presentation
  cli/                       # OPTIONAL minimal developer/diagnostic interface

tests/
  unit/                      # models/core/plugins/infrastructure/ui as useful
  contracts/                 # real public plugin contract obligations
  integration/               # safety-critical component boundaries
  e2e/                       # Scan -> Review -> Preview -> Apply -> Restore
  fixtures/                  # tiny generic synthetic data, NOT real games
  support/                   # reusable fakes/factories
```

Create directories and modules only as functionality arrives; this tree is illustrative.

## Dependency direction and ownership

- **`models/`** owns simple shared representations (`Segment` is identity-only; `SpeechAnalysisResult` and recognized-word sequence are immutable). No OS, game, plugin or UI code.
- **`core/`** owns reusable policy and user-workflow coordination: scan/results, filtering, language, speech alignment, safe PCM editing, preview, effective settings and Apply orchestration. Do not move generic censorship algorithms into native adapters. Keep scan validity and immutable speech-result validation aligned with the [source validity](decisions-amendments-m1-m2.md#amendment-2026-11-25-source-validity) and [speech results](decisions-amendments-m1-m2.md#amendment-2026-11-25-speech-analysis-results) amendments. Keep PCM editing independent of temporary storage encoding through the narrow internal boundary in [D06](decisions-native-boundaries.md#d06--bounded-temporary-wav-workflow); select the initial lossless backend from benchmark evidence, not a speculative codec framework.
- **Core boundary:** `core/` still must not import plugins or infrastructure wiring; pure policy stays in core ([workflow service](../workflow-service.md)).
- **`plugins/video_games/`** discovers actual installations and source capabilities, identifies assets/occurrences/dependencies, extracts/decodes/reconstructs/validates native formats and **proposes staged declarative installation changes**. Its adapter knowledge is format/engine-capability based, not game-title based. Select reconstruction techniques according to the [native reconstruction fidelity amendment](decisions-amendments-m1-m2.md#amendment-2026-11-25-native-reconstruction-fidelity), not the convenience of a particular experimental codec. Plugin-native code never claims installation authorization.
- **`infrastructure/`** implements verified originals, job scheduling, immutable results/caches, local inference, persistence and the **only shared installer authorized to write/replace/remove game-facing files**. Not all infrastructure is OS-specific: isolate Windows/Linux/macOS divergences under `platform/` only when necessary (D02, D17–D19).
- **`ui/desktop/`** provides presentation, using PySide6 ([2026-12-30 amendment](decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449)). A fully user-facing `cli/` is **not** in initial-release scope. A small composition entry point wires real components when needed.

In general, models must not import infrastructure, UI or game adapters; core must not depend on concrete game formats or OS internals; plugins use only necessary shared models/contracts/core functions; the installer validates independently rather than trusting plugin paths or plans. See D160 for finer responsibility and exception details.

## M3 filtering responsibilities

Filtering reuse and saved outcomes are defined in [`core/filtering/results.py`](../../src/muteinous/core/filtering/results.py) and the [filtering result bundle guide](../filtering-results.md).
Core audio edit planning is documented in the [audio edit planning guide](../audio-edit-planning.md); the developer diagnostic uses it for current-run plans and previews, not durable outcomes.
The pure [filtering coverage service](../filtering-coverage.md) summarizes supplied evidence; the developer diagnostic reports its current-run result.

Shared language assessment lives in `core/filtering/language/` ([guide](../language-assessment.md)).
The context-judge boundary and its input/outcome contract live in [`core/filtering/judgment.py`](../../src/muteinous/core/filtering/judgment.py) ([guide](../context-judge.md)). Under the [2026-12-28 amendment (#241)](decisions-amendments-december.md#amendment-2026-12-28-provisionally-adopt-phi-4-mini-as-the-context-judge-model-241), everything specific to one model belongs in that model's adapter, so that adding or swapping a model does not change filtering code. The model-independent provider is [`infrastructure/inference/context_judge.py`](../../src/muteinous/infrastructure/inference/context_judge.py) and Phi-4-mini's adapter is [`infrastructure/inference/phi4_mini.py`](../../src/muteinous/infrastructure/inference/phi4_mini.py); the developer diagnostic calls the judge.
Native text edit planning lives in [`core/filtering/text_edits.py`](../../src/muteinous/core/filtering/text_edits.py) ([guide](../text-edit-planning.md)); no application entry point or native text reader calls it yet.
Contextual override application lives in [`core/filtering/overrides.py`](../../src/muteinous/core/filtering/overrides.py) ([guide](../contextual-overrides.md)); its effective classifications are the seam consumed by edit planners.
Edit-outcome bases and inference-free selective reevaluation live in [`core/filtering/reevaluation.py`](../../src/muteinous/core/filtering/reevaluation.py) ([guide](../filtering-reevaluation.md)); the workflow service calls `recalculate_filtering`, and the developer diagnostic command compares and saves edit bases.
Preview and suggestion coordination lives in [`core/preview.py`](../../src/muteinous/core/preview.py) ([guide](../preview-service.md)); the developer diagnostic calls it for current-run plans and optional previews.

Under D172–D183, shared core owns effective settings, catalog/matching, language and context policy, concrete edit planning, selective reevaluation and preview/coverage coordination. Keep occurrence evidence separate from executable audio/native text instructions and reuse the PCM editor. Infrastructure owns approved context-model acquisition/activation/inference and immutable filtering-result publication through the existing ResultStore, plus separate durable user settings and source-bound contextual choices. Do not introduce a second result store, global classification cache, model-free judge or speculative replacement-speech abstractions. A small runnable diagnostic composition entry point exercises the application preview service; the production desktop interface remains later work. Native adapters retain format ownership; no plugin-specific policy or installer authority changes.

See the [censorship configuration guide](../censorship-configuration.md) for the effective-settings and persistence boundary.

## External tools

Follow [D168–D171](decisions-governance.md#approved-external-tool-architecture-2026-11-28). Add shared infrastructure for actual acquisition/resolution/execution needs and narrow tool-specific wrappers only as supported operations arrive. Native adapters retain format interpretation and output validation; use the existing shared job and installer boundaries. Do not add speculative tool registries, codec APIs or movie scaffolding.

## Video-game plugin growth

Use `formats/` grouped by what a format holds: `audio/` decodes to PCM and may later rebuild; `text/` covers source-backed D30 subtitles, dialogue scripts and string tables; and `containers/` locates inner assets for audio/text readers without extracting them to paths. `text/` remains a documented responsibility, not a yet-created package. `scanning/` contains `inventory` (safe installation walk and candidate detection), `job` (scheduled scan and plan validation), `readers` (the one path from a sound to its reader for both jobs), and `speech` (scheduled speech analysis and bounded in-job workers). Format-neutral ordinary-path checks and scan cancellation live in `infrastructure/sources/paths.py`; `ProvisionalNamespace` and its durable allocation live in `infrastructure/storage/scan_persistence.py`. Persisted speech performance settings live in `infrastructure/persistence/performance_settings.py`, using standard-library detection in `infrastructure/platform/hardware.py`. The helper moves were accepted on main in [#86](https://github.com/heaje/muteinous/issues/86) / [PR #89](https://github.com/heaje/muteinous/pull/89); the retained audiobook PoC exception and eventual adoption cleanup (#74) are not part of that closure. This refines the [D160](decisions-governance.md#d160--organize-the-python-implementation-around-models-core-plugins-infrastructure-and-presentation) layout in line with the [maintainer-approved D160/D16 layout amendment](decisions-amendments-m1-m2.md#amendment-2026-11-29-video-game-plugin-format-and-scanning-layout). Multiple formats are evidenced on real installed games, so the “start flat” guidance is superseded for these packages. Create subpackages only when their first module arrives. “Native” remains an adjective for game-defined formats; adapters remain internal implementation pieces, **not** independent content plugins or second SDKs.

Audio readers share a small internal format contract, while the scheduled scan job stays format-neutral.

No curated game list, per-title exception, hardcoded mod path, real-game fixture or game adapter copied from the earlier [Hushpatch implementation](https://github.com/heaje/hushpatch) (D132–D133). General file-format, container and codec code may be reused under the [2026-12-23 permission amendment](decisions-amendments-december.md#amendment-2026-12-23-reuse-general-format-code-from-hushpatch-under-apache-20-64); this does not cover game adapters, per-title knowledge, fixtures or game data. A real-world validation target may inform generic support but must not become a runtime dependency.

## Testing boundaries

Unit tests can mirror component responsibilities; contract tests validate actual public contracts; deterministic integration tests protect source validity, edit completeness, PCM fidelity, storage, jobs and installation; e2e tests cover the initial-release user flow. Tests need not duplicate the exact code folder hierarchy. See [testing policy](../testing.md). Do not scaffold [deferred capabilities](../release-scope.md) in the initial release.
