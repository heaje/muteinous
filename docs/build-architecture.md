# Build architecture plan (#277, #276)

**Status: Approved when the maintainer merges the pull request that adds this record ([#277](https://github.com/heaje/muteinous/issues/277)).** This is an architecture plan, not implementation evidence. It narrows #277's original
“Move the build system to Docker” purpose to **Linux builds only**: the
maintainer chose native Windows builds, with Docker used only for Linux.

## Targets and build hosts

| Artifact | Target | Build method and host |
| --- | --- | --- |
| `oozextract` wheel | Windows x64 | Native Windows/MSVC on a Windows runner; same Task target for developers and CI. |
| `oozextract` wheel | Linux x86_64 | Docker manylinux container pinned by digest, used identically locally and in CI. |
| `muteinous` wheel and sdist | Existing supported Python packaging targets | Continue as today; no change to their packaging contract. |
| Frozen Windows app | Windows x64, once the desktop app exists | Native Windows build, never cross-compiled. Nuitka is the maintainer's #140 planning choice only; it is not a formal tool selection or adoption. |
| Windows installer | Windows x64, only once the desktop app exists (D166) | Native Windows. Inno Setup EXE is the current #140 planning choice, not a formal tool selection or adoption. |
| Linux application packages | Linux, later | Docker using an old-glibc base image; package format is not chosen. |

Released compiled-binding wheels in this plan are Windows x64 and Linux x86_64.
Linux distro packages and arm64 are later work. macOS is not a release target:
it remains a portability-check platform only. There are no Windows containers and
no cross-compilation. Development, tests, and Windows builds stay on the host;
Docker is only for Linux builds.

## Developer setup

The following install commands and the clean-machine experience are **not yet
tested on a clean machine**.

| Work | Prerequisites |
| --- | --- |
| Everyone | Git, Go Task, and `uv`. |
| Build `oozextract` on Windows | Rustup and Visual Studio C++ Build Tools. |
| Linux builds | Docker Desktop. |

```powershell
winget install --id Git.Git
winget install --id Task.Task
winget install --id astral-sh.uv
winget install --id Rustlang.Rustup
winget install --id Microsoft.VisualStudio.BuildTools --override "--passive --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
winget install --id Docker.DockerDesktop
```

The Build Tools installation accepts Microsoft's licence; each person must check
whether they qualify to use it. Installation needs administrator approval: run
the command from a PowerShell window opened as administrator, because an
unanswered permission prompt cancels the install with exit code 1602. A WinGet
Configuration file is deliberately not used for now. `task setup` must not
build `oozextract` from source, so Rust is not needed for other work. After
installing, open a new terminal and run `task setup` as today. The `oozextract`
build task checks for Rust and the C++ tools first and names the install command
if either is missing. Build target names are defined by the later
implementation PRs; each build gets one Task target used by both developers and
CI (D163).

## CI and releases

The existing PR workflow has three required jobs: Windows package and tests,
Linux portability, and macOS portability. Keep those jobs and additionally build
the Windows binding wheel in the Windows job, build the Linux wheel in its
container, and run the binding's tests. macOS does not build the binding.
Amendment #340 later made the PR binding checks conditional ([decision amendment](architecture/decisions-amendments-december.md#amendment-2026-12-28-binding-checks-run-only-when-the-binding-changes-340)).
Amendment #353 expands detection to the binding build and test inputs ([decision amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-binding-checks-cover-every-build-and-test-input-353)).

The existing release workflow validates first, then `release.py` chooses a
version and builds `muteinous` wheel and sdist from the validated source in its
Windows preparation job. The helper currently requires exactly one wheel and
one sdist. The revised release flow picks the version first, builds binding
wheels in separate Windows and Linux-container jobs from the same source SHA,
and assembles one draft release with the existing corresponding source and
notices. It remains draft-only and human-published, with no PyPI publication.
The shared `oozextract` and `muteinous` release version (one tag per release),
and inclusion of the Linux x86_64 wheel in this round, are defaults approved by
merging the pull request that adds this record; they were not separately
selected by the maintainer.

## Reproducibility and records

Commit `Cargo.lock`, pin Rust in `rust-toolchain.toml`, and retain the committed
`uv.lock`. Pin the Linux container image by digest and use that same digest for
local and CI builds. Add Dependabot Cargo and Docker updates. Record SHA-256
checksums and toolchain/container-image identity with releases, alongside the
source revision. Cargo, uv, and Docker caches only speed builds up; releases
must be correct without them. These controls improve traceability; they do not
claim byte-for-byte rebuilds.

## Decision fit and scope

This plan leaves D163's Task command interface intact. D164's uv rules remain
unchanged, with Cargo lock/toolchain pins and Cargo/Docker update maintenance
added. D165's existing PR gates remain and gain binding build/test coverage.
D166 keeps Git-tag-derived versions, draft-only releases, human publication,
and no PyPI; release assets gain the two binding wheels and corresponding source
and notices. D160's narrow additional optional compiled package and D168's
pinned GPL exception are recorded in the accompanying amendment. #276 proposed
the separate-package shape subject to confirmation; merging the pull request
that adds this record confirms it.

The Windows installer remains deferred until the desktop application exists.
The current #140 planning choice is Inno Setup EXE; it is not yet a formal
installer-tool decision. #141's code-signing route is unchanged; no signing is
introduced by this plan. Linux distro packaging is later. See [Windows
packaging research](windows-packaging-research.md) and the [decision
log](architecture/decisions.md).

## Evidence for the direction

This is the coordinator's automated survey of public workflow files, with hand
checks of unclear cases, dated 2026-12-26. It is not a rigorous study, and its
dataset is not committed.

- Among Rust-extension packages in the [2,000 most-downloaded PyPI
  packages](https://hugovk.github.io/top-pypi-packages/) that ship `win_amd64`
  wheels, 65 were classified: 64 build Windows wheels on Windows runners, one
  was unknown, and zero were found to cross-compile from Linux only.
- Among Python desktop apps publishing Windows executables (31 from the 1,000
  most-starred Python repositories plus 30 GUI-toolkit-topic apps, with two
  overlaps), 47 of 59 had a packaging job on a Windows CI runner; 12 had none
  in the repository. None built releases in Windows containers or Wine.
- 45 of 47 sampled Rust projects commit `Cargo.lock`.
- Official guidance: [PyInstaller is not a
  cross-compiler](https://pyinstaller.org/en/stable/);
  [maturin](https://www.maturin.rs/distribution.html) says PyPI Linux wheels
  need a manylinux image or Zig; [Docker recommends digest
  pinning](https://docs.docker.com/build/building/best-practices/); Microsoft
  documents [Windows build
  containers](https://learn.microsoft.com/en-us/visualstudio/install/build-tools-container).
  Windows containers are a legitimate route, but are not chosen here.

## Implementation sequence

These are later, separate implementation PRs:

1. Add the optional `oozextract` package (#276), with `Cargo.lock`,
   `rust-toolchain.toml`, and tests, including explicit panic-to-exception
   conversion coverage.
2. Add the Windows build Task target and setup documentation in
   `docs/development.md`.
3. Add the Linux container build.
4. Add PR checks and Dependabot updates.
5. Update the release workflow.
6. Add the installer when the desktop app exists.
7. Add Linux distro packages later.

Steps 1–5 now have implementations in this work. The release implementation
builds the Windows wheel and source/notices during preparation, builds and
tests the Linux wheel on an Ubuntu runner from the same SHA and local version
tag, then validates the complete asset inventory before draft creation. This
status is implementation scope, not evidence that the release workflow has run.

## Windows build trial

On 2026-12-26, a subagent ran a throwaway binding trial on one Windows 11
machine in a temporary directory; it was not committed. A minimal PyO3 0.27.2
binding (no abi3) to `oozextract` 0.5.8 built successfully as a release wheel
with maturin 1.10.1 for `x86_64-pc-windows-msvc` and CPython 3.14.11.

- Toolchain: rustc/cargo 1.101.0, MSVC tools 14.52.37025 (Build Tools 2026),
  and Windows SDK 10.0.26100.0. `Cargo.lock` contained 72 packages; the crate
  SHA-256 matched the expected value.
- The coordinator also ran `cargo build --release --locked` from plain
  PowerShell without the vcvars environment; that Cargo build succeeded. It
  was not a maturin wheel build.
- Seven public test vectors pinned by the #65 investigation matched expected
  output hashes: BitKnit, Kraken, Leviathan, LZNA, Mermaid, Selkie, and LZB16.
- Empty input, truncation by one byte, truncation by half, and changing the
  first payload byte each raised a catchable exception. None triggered a Rust
  panic, so panic-to-exception conversion was not exercised; #276 must test it.
- The `.pyd` imports `python314.dll`, `VCRUNTIME140.dll`, Universal CRT
  `api-ms-win-crt-*` DLLs, `KERNEL32.dll`, `ntdll.dll`, and
  `api-ms-win-core-synch-l1-2-0.dll`. The VC++ runtime dependency remains an
  open #140 runtime/redistribution question; this trial does not clear it.

This trial used PyO3 0.27.2; implementation should choose a current PyO3
release and re-verify. Linux container build, wheel repair/audit, real game
data, a clean machine, and CI were not covered. This throwaway trial is
feasibility evidence, not the #276 binding or implementation evidence.
