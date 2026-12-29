# Testing policy — D160–D161 and D165

## Contract-based testing

**Windows Registry:** Tests must never create, modify or delete actual Windows Registry keys or values, even temporarily or on CI runners. Use simulated registry records and controlled native API responses instead. Read-only integration verification, when needed, must not require registry changes.

Test approved architecture decisions, acceptance criteria, supported application behavior, meaningful internal contracts/invariants, reachable operational failures and material regressions. Each test should establish a useful guarantee; prefer representative observable outcomes over implementation details. Use the [engineering principles](development.md#engineering-principles) to distinguish trusted caller contracts from external inputs and realistic failures.

Avoid asserting private algorithms, data structures, identity where equivalent values suffice, exact callback counts, exact diagnostic text, or particular thread interleavings unless the contract requires them. Avoid unsupported internal settings, arbitrary trusted-caller misuse and redundant combinations of equivalent cases. Test actual boundary validation and meaningful invariants, including required rejection and cleanup behavior. Synthetic fixtures, controlled workers, fake clocks, synchronization and fault injection are appropriate when they demonstrate a real guarantee; artificial setup alone is not grounds for rejection.

Mutation testing is optional diagnostic evidence. A surviving mutation alone is neither a defect nor a reason to expand behavior or coverage. Do not set arbitrary mutation scores, test-count or coverage targets. When an assertion imposes an unsupported guarantee, correct the test rather than add unnecessary production behavior.

Test project-owned code, configuration, and integration contracts, not the correctness of third-party tools themselves. Use representative real-tool checks where they establish that our configuration and boundary calls work; use controlled results for project-owned handling of external outcomes. Do not reproduce a dependency's own test suite or assert its incidental behavior. Simplify tests without losing meaningful coverage, including D160–D165 requirements and the safety-critical, CI and release checks below. For cleanup, use the [test cleanup workflow](../.agents/workflows/cleanup-tests.md); map retained coverage to applicable requirements and report unavailable checks.

For external-tool integrations, follow [D168–D171](architecture/decisions-governance.md#approved-external-tool-architecture-2026-11-28). Use deterministic tests for project-owned acquisition/verification, selection, cancellation, failure and staging contracts as they are implemented; qualify actual approved builds separately with representative real-tool evidence. Keep investigative benchmarks and native artifacts out of routine CI and release packages. A passing functional test is not licensing or redistribution evidence.

## Required pull-request validation

On the baseline **four-vCPU Windows runner** (`windows-2025` for this public repository), target **five minutes or less of pytest session time**, excluding Task readiness checks, process startup/teardown, and packaging/setup outside pytest. The required-test plugin reports this session duration in the terminal and GitHub step summary. The workflow separately reports test-step wall time, which includes Task readiness checks and process overhead. Report the actual Windows runner CPU count and warn when it differs from the four-vCPU baseline; still run all required checks. Timing from a different CPU count is not directly comparable to the baseline and does not establish four-vCPU performance. Investigate overruns without weakening or skipping coverage. Enforce an independent **approximately ten-minute test-step timeout** that fails CI on timeout, test failure, or an incomplete run; a whole-job timeout is not a substitute. Track slow tests with `pytest --durations`, and benchmark serial execution, two workers, and the runner's logical CPU count when selecting or revisiting worker counts. Runner-size or repository-visibility changes require reviewed re-baselining.

Run fast unit and plugin-contract tests plus representative **deterministic safety-critical integration tests** for implemented capabilities, covering as applicable:
- Source identity/freshness and stale-edit/configuration rejection.
- Required-edit completeness and selected-scope or deferred-manual-resolution refusals (D24/D143/D159).
- PCM sample/timing/fade fidelity outside intended edits, and lossless intermediate audio round-trip fidelity for supported representations and properties (D05–D06), including bounded frame processing and safe failure/cleanup. Keep reproducible codec-selection benchmarks separate from routine checks where their runtime warrants it.
- Shared installation ownership, backup, replacement/removal, and recovery safeguards.
- Result-bundle integrity, invalidation, and protected cleanup.

Use small generic synthetic fixtures and controlled inference fakes; required PR checks must not depend on heavy model downloads, GPUs, or real game installations. The root [`tests/conftest.py`](../tests/conftest.py) guard fails the pytest session and lists test IDs if any test is skipped, including runtime skips and collection-time skips such as `pytest.importorskip`; xdist worker skips are collected on the controller. It only changes an otherwise-successful exit status, preserving existing nonzero statuses. Expected xfails are a separate pytest outcome and are not treated as skips; this project does not add xfail or strict-xfail policy. Empty selections retain pytest's nonzero exit status. Do not claim skipped, timed-out, unrun, or unimplemented coverage as passed.

The optional native binding tests live under `native/oozextract/tests/`, outside the required pytest collection. The binding checks (pinned Rust toolchain, cargo-about, `task notices-check`, and Windows and Linux wheel build/test) run on a PR only when it changes `native/**`, `scripts/oozextract*.py`, `Taskfile.yml`, or `.github/workflows/pr.yml`. Runs without a PR base (`workflow_dispatch`, including the release workflow preflight) always run them. Step-level conditions preserve all three required check names. The `muteinous` wheel/sdist build and import check remains unconditional on every PR. A break caused by a change outside those paths does not show until a later PR that touches them or a release build. cargo-about 0.8.4 is installed from the upstream release binary and checked against a pinned SHA-256 in both PR and release workflows. The release workflow tests both binding wheels before assembly.
Its release-helper tests cover refusal of missing, extra and version-mismatched
binding assets and per-asset checksum/provenance validation. The release
workflow itself needs to be exercised only after its changes are on `main`;
local disposable-clone preflight does not verify GitHub Actions artifact
transfer or live draft behavior.

**Timeout failure-path verification:** A configured test-step timeout is not, by itself, proof that a timeout fails the required CI check. In a separately scheduled negative-control run, deliberately overrun the test step, verify that the step and job fail independently of the whole-job timeout, and record the run URL and diagnostic logs in the relevant Issue/PR. Keep this deliberately failing check out of routine PR validation. The historical negative control in [PR #44](https://github.com/heaje/muteinous/pull/44) ([run 45868334827](https://github.com/heaje/muteinous/actions/runs/45868334827)) failed the Windows pytest step and Windows job while both portable jobs passed; it is not a normal successful PR run. See the ledger for its revision and timing. For a configuration without applicable negative-control evidence, report timeout behavior as configured but **not verified**; record verification status in the [coverage ledger](architecture/decision-coverage.md), relevant Issue/PR, and [deferred verification register](../.agents/current-state.md#deferred-verification) if externally blocked.

## Mandatory portability checks — D165

The [PR workflow](../.github/workflows/pr.yml) runs the D161 Windows comprehensive suite **and** lightweight Linux/macOS checks on explicit versioned runner images. All three named checks must be required in repository settings. Linux/macOS scope is Go Task and uv environment setup, locked installation, wheel/sdist build/import and selected portability-sensitive tests registered as `@pytest.mark.portable`. Keep portable tests alongside their functional tests; only mark cases whose real dependencies and behavior work on all supported CI platforms. A skipped or failing case must not be quietly hidden to satisfy the gate. Windows retains linting, typing and all required tests; Linux/macOS do not duplicate Windows lint/type checks.

The stable check names and runner labels are:

| Required check | Runner | Scope |
| --- | --- | --- |
| Windows package and tests | `windows-2025` | Full suite, lint, format, strict typing, decision IDs, commit range and PR title, version preview, packaging and imports |
| Linux portability | `ubuntu-26.04` | Locked setup, packaging and imports, portable tests |
| macOS portability | `macos-26` | Locked setup, packaging and imports, portable tests |

Select portability-sensitive tests for platform-dependent paths, subprocesses, package metadata, builds, and other behavior that works on all supported CI platforms. Reevaluate markers as dependencies and functionality evolve. The portable jobs use two workers to avoid unnecessary worker startup; Windows uses `-n logical` and runs every test. Tooling portability does not establish non-Windows application compatibility.

## Local validation commands

After [explicit setup](development.md#local-python-bootstrap), run from the repository root on Windows, Linux or macOS (no activation required):

~~~shell
task check
~~~

For focused checks use `task lint`, `task format-check`, `task typecheck`, `task decisions`, `task test`, `task speech-reference-check`, `task build`, or `task version-preview`. CI does not run the speech-reference harness contracts, the generated-speech browser verification, or the speech-restart harness tests. These development tools under `benchmarks/` are run manually: see the [speech-reference interface usage guide](../benchmarks/speech_reference/interface-usage.md#technical-verification) and the [speech-restart README](../benchmarks/speech_restart/README.md#manual-tests). Word-catalog production behavior is covered in `tests/unit/core/filtering/`. Manual browser verification does not establish human-audible fidelity or held-out qualification. Use `task test -- -m portable` for portability-sensitive tests. The default `-n logical` uses pytest-xdist with psutil to select logical CPU workers; override with `task test -- -n 2` for a modest local worker count. In Windows PowerShell, use `task.cmd test -- -m portable -n 2` when forwarding pytest options; the npm-provided `task.ps1` shim can pass `-m` to Task's own flag parser instead. The Windows job in the [PR workflow](../.github/workflows/pr.yml) validates the editable import, wheel/sdist build and isolated wheel import, commit range and PR title, and runs individual checks with pytest session timing, separately labeled test-step wall time, and an independent ten-minute test-step timeout. The [decision-ID checker](../scripts/check_decision_ids.py) rejects mismatched, duplicate or malformed decision identifiers. Release unit tests use controlled external-command responses; real version preview and packaging run in CI.

## Other validation tiers

Longer native-format, hardware, real-model, recovery/failure-injection, and end-to-end tests may run on main, scheduled, or release workflows when appropriate. **Release validation must cover all applicable supported behavior**; do not defer all safety coverage outside PR checks. The [manual official release workflow](../.github/workflows/release.yml) reuses all three required checks against its triggering SHA, then builds from its proposed local Git tag. Release unit tests use controlled Git, Commitizen, setuptools-scm and build responses to verify project-owned source and history guards, proposal forwarding, tag cleanup, release-note requests, version consistency, artifact provenance and checksums. Configuration checks cover the pre-1.0 policy and build requirements. The real version preview and conventional commit checks run in PR CI; actual prerelease calculation, same-SHA tag selection and generated notes are validated in the official release workflow. Actual distribution builds, metadata validation and isolated wheel installation/import belong to the required CI `task build` on all three platforms and the actual release workflow, not to pytest. The release workflow must build from the selected channel's own tag and validate the resulting distributions before drafting. This avoids duplicate external-tool execution in routine pytest; failures specific to actual release-tool integration may first surface during release validation. The pytest policy unit tests exercise project-owned hooks with controlled reports, clocks and session objects. One representative real xdist integration test verifies registration, collection-skip delivery and the resulting failure exit status. Retain inexpensive installed-package import and build-requirement configuration checks in pytest. Controlled API fakes cover draft-only creation, transferred checksums, remote-tag drift, inventory and draft refusal, and digest/target validation. Tests do not publish to GitHub or move repository tags. Live workflow dispatch and artifact transfer require separate release acceptance evidence; see the [coverage ledger](architecture/decision-coverage.md) and [manual release procedures](development.md#manual-builds-and-official-releases).

## Test layout

Use `tests/unit/`, `tests/contracts/`, `tests/integration/`, `tests/e2e/`, `tests/fixtures/`, and `tests/support/` as needed. Mirror production modules only when helpful.

## Introducing CI and early coverage

Retain meaningful package-install/import smoke tests; do not fabricate safety tests. Add representative deterministic integration coverage with each new safety-critical capability. Keep CI failures and incomplete runs visible; changes to runtime budgets or required checks need explicit review under [D161](architecture/decisions.md).
