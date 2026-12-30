# Licensing inventory and outstanding evidence

Initial repository inspection for [#62](https://github.com/heaje/muteinous/issues/62), based on main `794bcbec448ecb1d9b9e97a536273fcd38f4a560` (2026-11-28). This is an inventory and limited technical review, not legal clearance.

**Status note (2026-12-17; ownership updated 2026-12-23):** Historical references below to independent legal review or a legal-review gate are superseded: the maintainer decides admission/distribution per exact artifact and records license facts, notices and accepted residual risk under the [per-artifact licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). The decision does not establish clearance or waive any license-imposed, provenance, authenticity or expected-hash obligation. Under the [2026-12-23 ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210), #140 owns U5/U7/U9/U12–U15 and frozen-layout/bundle work, #209 owns U1–U4, #210 owns U16 and non-frozen U8 recognizer work, and #161 owns U11 and deferred native platforms. U6 has no separate work; U12 authenticity/correspondence falls under #140.

## Source provenance

The GitHub main commit listing returned 38 commits, all attributed to `heaje`, with no Co-authored-by trailers in that listing. The repository previously had no root LICENSE or declared package license. The maintainer confirmed on 2026-11-28 that all repository material (source, documentation, tests and fixtures), including AI-assisted work produced under their direction, is their own work; there is no imported material, other contributions or third-party fixtures, and they have authority to license it all under Apache-2.0. NOTICE uses the collective attribution "The Muteinous Authors"; contributors retain their own copyright.

## Runtime dependencies

At accepted main `dd096b292d893a3a8c8e443e238c44f01850b293`, the [project manifest](../pyproject.toml) declares `blake3`, `numpy`, `onnxruntime` and `sherpa-onnx` as direct runtime dependencies. The [lock](../uv.lock) selects versions and transitive dependencies; see the #54 evidence below. At the original #62 inspection, `blake3` 1.0.11 was the only declared direct runtime dependency and had no Python transitive dependencies in its lock entry. The [existing dependency audit](source-validity.md#dependency-license-and-packaging-evidence) reports the wrapper as CC0-1.0 OR Apache-2.0 and the Rust dependency graph as permissively declared (30 crates). Reuse that evidence without treating it as a complete native-binary review. The audit did not parse the SBOM, inspect every crate license/NOTICE or determine actual per-wheel linked features. The frozen-application review remains open. For distributions that bundle the extension, inspect the exact wheel/binary and determine required notices before redistribution; a Muteinous wheel's dependency declaration is not by itself a bundled copy of BLAKE3.
**Dated update (2026-12-23):** The current dependency set also includes PyAV `av` 19.1.0. Its wheel metadata says BSD-3-Clause, but it contains GPL components; see the PyAV entry and release gate below. The preceding manifest sentence records the cited accepted-main snapshot, not the current full dependency set.

**Dated update (2026-12-26):** `lz4` 4.4.5 from PyPI (`python-lz4`) is
BSD-3-Clause; its compiled-in liblz4 1.9.4 and xxHash are BSD-2-Clause. It has
no runtime Python dependencies. The Windows cp314 wheel SHA-256 is
`92159782a4502858a21e0079d77cdcaade23e8a5d252ddf46b0652604300d7be` (from
`uv.lock`) and imports only Python and Microsoft runtime DLLs. OSV listed no
advisories for the PyPI package on 2026-12-26. The maintainer approved it for
use. The wheel ships the BSD-3-Clause text but not BSD-2-Clause notices for
liblz4/xxHash; frozen or bundled distributions must add them (#140). This is
not legal clearance.

**Dated update (2026-12-29):** `tokenizers` 1.0.1 is also a direct runtime dependency. The maintainer separately approved `colored` in the `tokenizers` 1.0.1 wheel only; the earlier MPL-2.0 approval covers `tqdm` and `hf-xet`. See [context-judge runtime dependencies](#context-judge-runtime-dependencies-242).

**Dated update (2026-12-29; #262):** `pycryptodome` 4.8.1 is a direct runtime
dependency for AES-256 pak decryption. The installed wheel metadata declares
`BSD-2-Clause AND Unlicense AND MIT` and lists `LICENSE.rst`,
`src/mldsa-native/LICENSE`, and `src/mlkem-native/LICENSE`. `LICENSE.rst`
describes public-domain PyCrypto-origin code, BSD-2-Clause direct
contributions, and mldsa-native/mlkem-native third-party code offered under
Apache-2.0 OR ISC OR MIT. The wheel has no runtime Python requirements per its
metadata. This is installed-wheel metadata and license-file evidence only,
not a complete binary/license-graph review or legal clearance; exact
distribution artifacts and applicable notices remain subject to normal
release-time review.

**Dated update (2026-12-30; #449):** The maintainer approved `PySide6-Essentials` (desktop windows) and `PySide6-Addons` (sound playback) as dependencies for the desktop app ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449)). Neither is in [`pyproject.toml`](../pyproject.toml) or [`uv.lock`](../uv.lock) yet. PyPI metadata for version 6.12.1 of both, and of `shiboken6`, which `PySide6-Essentials` requires, declares `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only` (read 2026-12-30; no package was downloaded or inspected). The installed application is already under GPL v3 because of the PyAV wheel ([#140](https://github.com/heaje/muteinous/issues/140)); no licence option for PySide6 is chosen here. The approval names these two packages, not the `PySide6` meta-package, which also requires `PySide6_WebEngine` and `PySide6_Pdf`. Qt's [licensing page](https://doc.qt.io/qt-6/licensing.html) says some modules are offered under the GPL and not the LGPL, and its [Qt Multimedia page](https://doc.qt.io/qt-6/qtmultimedia-index.html) describes an FFmpeg backend with third-party components. Which Qt modules, FFmpeg libraries and other native files the approved packages' wheels contain was not checked. Review the locked versions, their notices and source obligations when they are added ([dependency admission](licensing.md#dependency-admission-and-changes)) and before distribution ([#140](https://github.com/heaje/muteinous/issues/140)). This is not legal clearance.

## Development and build tools

The licence-review exemption approved on 2026-11-28 applies to exclusively development and build tools locked in [uv.lock](../uv.lock) that are not distributed in Muteinous wheels, sdists or releases. Review such a tool's terms if the tool itself, or material copied or generated from it, is redistributed. A package also required at runtime is outside this development-only exemption.

**Optional `oozextract` binding (#276):** The separate `native/oozextract` package pins `oozextract` 0.5.8 in `Cargo.lock`; its crate manifest declares MIT, and the lockfile checksum is `df732fee7a2c1896251517570b2504b4724069397ef83bbf019652b8851e0e53`. The [2026-12-26 D168 exception](architecture/decisions-amendments-december.md#amendment-2026-12-26-native-windows-and-containerised-linux-builds-and-the-optional-oozextract-package-277-276) records that this crate ports GPL-3.0+ `ooz`, is to be treated as GPL, and that the binding wheel and any distributed application including it are under GPL v3. The exception is for the exact pinned version; it is not legal clearance.

The Linux manylinux build installs the complete `dev` dependency group exported
from [`uv.lock`](../uv.lock), with hashes, into the builder image. This includes
maturin `1.17.1`, pytest `9.2.0`, and the remaining development tools and
transitive dependencies; it is not limited to the two binding tools. Rust is
installed from the pinned `rust-toolchain.toml` channel; the rustup installer
version and SHA-256 are pinned in `native/oozextract/Dockerfile`. The container
image is pinned by digest there as well. These are build identity controls, not
licensing review or release-time artifact evidence.

Regenerate this inventory from `native/oozextract` with these exact commands:

```text
cargo tree --locked --target x86_64-pc-windows-msvc -e "normal,no-proc-macro" --prefix none -f "{p}|{l}"
cargo tree --locked --target x86_64-pc-windows-msvc -e "normal,build" --prefix none -f "{p}|{l}"
cargo tree --locked --target x86_64-unknown-linux-gnu -e "normal,no-proc-macro" --prefix none -f "{p}|{l}"
cargo tree --locked --target x86_64-unknown-linux-gnu -e "normal,build" --prefix none -f "{p}|{l}"
```

The first output is the linked set (35 third-party crates); the second also
shows build-time-only crates. The table's two groups are that first set and
the additional crates in the second output (13 crates). Repeated tree rows
represent repeated dependency paths, not additional crates. Cargo's declared
license expressions are metadata, not clearance. `oozextract` declares MIT
despite the D168 GPL treatment above. No graph row has a missing declared
license. The Unlicense option itself does not require preserving a notice;
other declared alternatives (such as MIT or Apache-2.0) have their own terms.
Zlib, LLVM-exception and Unicode terms are also present in the declarations.
Compared with the Windows linked set (35 crates), the Linux linked set (31
crates) has no additions and lacks `anstyle-wincon` (MIT OR Apache-2.0),
`once_cell_polyfill` 1.70.2 (MIT OR Apache-2.0), `windows-link` (MIT OR
Apache-2.0), and `windows-sys` (MIT OR Apache-2.0). The 13 build-time-only
crates and their declared licenses are the same for both targets.
The two `unsafe` blocks in `oozextract` 0.5.8 must be rechecked on updates.
The official draft release carries the GPL text, generated third-party notices,
and a corresponding-source archive made from the released SHA with all locked
Cargo crates vendored. The generated notice is in both binding wheels and is
checked for staleness in Windows PR CI. This implements packaging controls; it
does not establish legal clearance. Before publication, the maintainer still
reviews the dependency inventory and exact release artifacts and records the
per-artifact licensing decision under the applicable licensing guidance.

| Crate | Version | Declared license | Group |
| --- | ---: | --- | --- |
| anstream | 1.0.1 | MIT OR Apache-2.0 | Linked |
| anstyle | 1.0.15 | MIT OR Apache-2.0 | Linked |
| anstyle-parse | 1.0.1 | MIT OR Apache-2.0 | Linked |
| anstyle-query | 1.1.6 | MIT OR Apache-2.0 | Linked |
| anstyle-wincon | 3.0.12 | MIT OR Apache-2.0 | Linked |
| bytemuck | 1.25.2 | Zlib OR Apache-2.0 OR MIT | Linked |
| bytes | 1.12.2 | MIT | Linked |
| colorchoice | 1.0.6 | MIT OR Apache-2.0 | Linked |
| env_filter | 2.1.0 | MIT OR Apache-2.0 | Linked |
| env_logger | 0.11.13 | MIT OR Apache-2.0 | Linked |
| futures | 0.3.34 | MIT OR Apache-2.0 | Linked |
| futures-channel | 0.3.34 | MIT OR Apache-2.0 | Linked |
| futures-core | 0.3.34 | MIT OR Apache-2.0 | Linked |
| futures-executor | 0.3.34 | MIT OR Apache-2.0 | Linked |
| futures-io | 0.3.34 | MIT OR Apache-2.0 | Linked |
| futures-sink | 0.3.34 | MIT OR Apache-2.0 | Linked |
| futures-task | 0.3.34 | MIT OR Apache-2.0 | Linked |
| futures-util | 0.3.34 | MIT OR Apache-2.0 | Linked |
| is_terminal_polyfill | 1.70.2 | MIT OR Apache-2.0 | Linked |
| libc | 0.2.192 | MIT OR Apache-2.0 | Linked |
| log | 0.4.35 | MIT OR Apache-2.0 | Linked |
| memchr | 2.8.4 | Unlicense OR MIT | Linked |
| once_cell | 1.21.4 | MIT OR Apache-2.0 | Linked |
| once_cell_polyfill | 1.70.2 | MIT OR Apache-2.0 | Linked |
| oozextract | 0.5.8 | MIT (treated as GPL-3.0+; see D168) | Linked |
| pin-project-lite | 0.2.19 | Apache-2.0 OR MIT | Linked |
| pyo3 | 0.30.1 | MIT OR Apache-2.0 | Linked |
| pyo3-ffi | 0.30.1 | MIT OR Apache-2.0 | Linked |
| safe_arch | 0.7.4 | Zlib OR Apache-2.0 OR MIT | Linked |
| slab | 0.4.12 | MIT | Linked |
| test-log | 0.2.21 | Apache-2.0 OR MIT | Linked |
| utf8parse | 0.2.2 | Apache-2.0 OR MIT | Linked |
| wide | 0.7.33 | Zlib OR Apache-2.0 OR MIT | Linked |
| windows-link | 0.101.0 | MIT OR Apache-2.0 | Linked |
| windows-sys | 0.101.0 | MIT OR Apache-2.0 | Linked |
| futures-macro | 0.3.34 | MIT OR Apache-2.0 | Build-time only |
| heck | 0.5.0 | MIT OR Apache-2.0 | Build-time only |
| proc-macro2 | 1.0.112 | MIT OR Apache-2.0 | Build-time only |
| pyo3-build-config | 0.30.1 | MIT OR Apache-2.0 | Build-time only |
| pyo3-macros | 0.30.1 | MIT OR Apache-2.0 | Build-time only |
| pyo3-macros-backend | 0.30.1 | MIT OR Apache-2.0 | Build-time only |
| quote | 1.0.47 | MIT OR Apache-2.0 | Build-time only |
| syn | 2.0.119 | MIT OR Apache-2.0 | Build-time only |
| syn | 3.0.10 | MIT OR Apache-2.0 | Build-time only |
| target-lexicon | 0.13.6 | Apache-2.0 WITH LLVM-exception | Build-time only |
| test-log-core | 0.2.21 | Apache-2.0 OR MIT | Build-time only |
| test-log-macros | 0.2.21 | Apache-2.0 OR MIT | Build-time only |
| unicode-ident | 1.0.27 | (MIT OR Apache-2.0) AND Unicode-3.0 | Build-time only |
## Name and trademark

A preliminary name search on 2026-11-28 found no conflicts: a Trademarkia search for "muteinous" returned no records, and web searches for "Muteinous", "Muteinous trademark" and "Muteinous software" found no product or mark of that name (results concerned the unrelated biochemistry term "mutein"). This is not legal clearance. Formal clearance and registration are deferred and do not block [#62](https://github.com/heaje/muteinous/issues/62).

## Native-format tools, models and release artifacts

The #228 reader uses the published PyAV `av` 19.1.0 dependency from PyPI in process for Ogg and WAVC decoding. Its Windows wheel, `av-19.1.0-cp312-abi3-win_amd64.whl`, has SHA-256 `08f65c244f6101d295d0562d7fccec842322c6835559054408d5a07a47b85bd7`. Metadata declares BSD-3-Clause; the wheel contains FFmpeg libraries and libx264/libx265 DLLs under `av.libs`. Its embedded FFmpeg configure string has `--enable-version3`, `--enable-libx264` and `--enable-libx265`, but no `--enable-gpl` or `--enable-nonfree`; its runtime label says LGPL v3 or later. PyAV v19.1.0 [`ffmpeg-latest.json`](https://github.com/PyAV-Org/PyAV/blob/v19.1.0/scripts/ffmpeg-latest.json) selects pyav-ffmpeg 9.1-2. The [pinned package recipe](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/scripts/pkg.py), [build script](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/scripts/build-ffmpeg.py) and [FFmpeg patch](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/patches/ffmpeg.patch) belong to pyav-ffmpeg. The patch moves x264/x265 from FFmpeg's GPL list into its version3 list; the binaries still contain GPL code. The [PyAV maintainer's statement](https://github.com/PyAV-Org/PyAV/issues/2270) offers the wheel as LGPLv2.1-or-later with commercial exceptions or GPLv2-or-later. The maintainer chose the GPL route for the installed combined application. See the [decision amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-use-the-published-pyav-wheel-for-ogg-and-wavc-228).

| Component (recipe pin) | Licence | Notes |
| --- | --- | --- |
| FFmpeg 9.1 | LGPL-2.1+, used here with version3 | Bundled libraries; corresponding source/build configuration required before distribution. |
| x264 commit `0480cb05`; x265 4.3 | GPL-2.0-or-later | DLLs included; no commercial exception relied upon. |
| LAME as bwlame 4.1.0; FriBidi 1.0.18 | LGPL-2.0-or-later; LGPL-2.1+ | LAME linked statically. |
| Opus 1.6.1; SVT-AV1 4.3.0; libwebp 1.6.0; libvpx 1.17.0 | BSD-3-Clause; BSD-3-Clause-Clear; BSD-3-Clause; BSD-3-Clause | Bundled components. |
| dav1d 1.5.5; libvmaf 3.2.1 | BSD-2-Clause; BSD-2-Clause-Patent | Bundled components. |
| FreeType 2.15.0; HarfBuzz 15.2.0 | FTL or GPL-2.0; Old MIT | Bundled components. |
| libunibreak 8.0.1 | zlib | Bundled component. |
| libass 0.17.5; nv-codec-headers 13.0.19.1; libvpl 2.17.0 | ISC; MIT; MIT | Bundled component/header licences. |
| AMF headers 1.5.3 | MIT-style with standards notice | Preserve applicable notice. |
| MSYS2 libgcc/libstdc++ 16.2.0-7; MinGW-w64 C runtime and libwinpthread/winpthreads 14.0.0.r598.ge3d18511f-1; libiconv 1.19.1-1; zlib 1.4-2 | GPL-3.0 with GCC Runtime Library Exception; BSD-style runtime terms and notices; MIT and BSD-3-Clause; LGPL; zlib | Windows x64 build log from pyav-ffmpeg release 9.1-2, Actions run 47419832853, job 145345299233, identifies the installed packages and copied DLLs. The MinGW-w64 C runtime is statically linked into the MinGW-built DLLs. Its source is in the mingw-w64 git repository carried by the existing, hash-pinned `mingw-winpthreads` source package; the manifest records the relationship by matching the component and source-package versions. No additional archive is required. Winpthreads' COPYING includes its MIT terms and the BSD-3-Clause notice for code derived from the Lockless Inc. Posix Threads library for Microsoft Windows. |

**Prepared release material:** [third_party/pyav-19.1.0-win_amd64/](../third_party/pyav-19.1.0-win_amd64/) retains the pinned wheel/source manifest and the project [NOTICE.txt](../third_party/pyav-19.1.0-win_amd64/NOTICE.txt). `task release-material -- <output-directory>` verifies the manifest's source archives and generates `notices/NOTICE.txt` plus `notices/licenses/...` from hash-pinned archive members and direct HTTPS inputs. The installer can consume that output later; this target is deliberately separate from `task build`, `task check` and `release.yml`. It does not verify an installer. Corresponding source archives must be attached to the same release. Exact-bundle verification still requires a built installer, including inspection of its actual bundled files.

**Compiled vendored-code notices:** The pinned build log shows compiled objects for SVT-AV1, libvmaf, libass, and libvpx. Their applicable vendored notices and file-header notices are generated under `notices/licenses/` from the manifest; upstream source files are not included in the generated notices directory. libwebm, libyuv, and nalloc are excluded because the build log shows no compiled object for them. This is a bounded review of that build log and pinned archives, not a complete upstream source or dependency audit.

**File-header notices:** The release-material target extracts listed file-header notice blocks from hash-pinned source archive members into `notices/licenses/THIRD-PARTY-HEADERS.txt` and verifies its manifest-pinned SHA-256. The listed set is not proven complete. Headers from separately built MSYS2 DLL sources were not audited.

**Still open before distribution:** meet GPL v3 terms for the combined app and ensure the installer and application UI display the licence notice and required interactive legal notices; keep closed non-system libraries out of the same process, including future GPU packages. The accepted risks are the VC++ runtime and other listed GPL v3 questions, and codec patents; see the [2026-12-24 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140). Acceptance does not waive known obligations or establish legal clearance. The [runtime dependencies in `uv.lock`](../uv.lock) directly include `av`, `blake3`, `lz4`, `numpy`, `onnxruntime` and `sherpa-onnx`; this lock/package-name review did not identify a declared closed non-system library. That is limited evidence only: the lock does not establish exact wheel contents, native transitive libraries, what the frozen installer bundles or loads, or future dependencies, so closed-library exclusion remains unverified against the exact process. The project's own wheel and sdist do not contain `av`; it is installed as a dependency.

MP3, MS/IMA ADPCM and ATRAC9 are decoded by the already-approved PyAV `av` 19.1.0 wheel; there is no new dependency. Their patent position is **Unverified** (no patent research was done); the [2026-12-24 residual-risk acceptance](architecture/decisions-amendments-december.md#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140) records acceptance of codec patent risk without resolving or researching it.

vgmstream r2168 (`vgmstream-win64.zip`) is implemented for Wwise, FMOD/FSB, ISACT and SEAD audio, and raw ACM that PyAV cannot decode, and approved provisionally for on-demand Windows x64 download, pinned by SHA-256 under D169. The [2026-12-24 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236) records the permission for formats PyAV cannot read; it does not authorize MP3 or compressed WAV decoding through vgmstream. It is not shipped or re-hosted, and approval still has no user interface or command. Managed downloads retain consent and pinned archive SHA-256 verification; copies the user supplies are their responsibility and are not verified for identity/version under the [2026-12-24 D169 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-user-supplied-tool-identity-238). Accepted decoder rights questions remain unresolved. See [Wwise reading](wwise-reading.md), [FMOD, FSB, ISACT and SEAD reading](fmod-isact-sead-reading.md), and the [2026-12-23 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64).

The retained [AST experiment](../.agents/findings/ast-pcm-roundtrip.md) used a GPL-enabled FFmpeg build and vgmstream with third-party components; the [Vorbis experiment](../.agents/findings/vorbis-lossy-roundtrip.md) also documents SoX/Vorbis tools. These were experiments, not production dependencies. Preserve #20's remaining per-binary/third-party review and all other deferred checks. Issue #53's AST reader uses only the standard library and adds no decoder dependency. The #228 PyAV decision and release gate are detailed above; any later PyAV/FFmpeg selection ([#64](https://github.com/heaje/muteinous/issues/64)) must evaluate the exact proposed distribution configuration.

No model license or redistribution rights are inferred from the selected ASR architecture. Review the actual pinned model/runtime artifacts before admission and redistribution. Proprietary game content is not licensed by this project.

Outstanding: release-time verification of actual wheel/sdist and any future bundled components; existing frozen-app and #20 obligations. Formal trademark clearance is deferred and does not block #62. See the [verification register](../.agents/current-state.md). [#62](https://github.com/heaje/muteinous/issues/62) is closed; [PR #63](https://github.com/heaje/muteinous/pull/63) merged as `e7112cef4f7e8616cc6d6b4247a058d9a9762f2a`. The final head `a5b4fb2` passed all three required checks ([run 46233576350](https://github.com/heaje/muteinous/actions/runs/46233576350)), including wheel/sdist LICENSE/NOTICE validation, as recorded in the [coverage ledger](architecture/decision-coverage.md). Release-time obligations remain open; the evidence task [#105](https://github.com/heaje/muteinous/issues/105) is closed, not cleared. [#120](https://github.com/heaje/muteinous/issues/120) owned replacement-specific admission and, until 2026-12-19, U1–U4 (closed not planned; NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)). The [2026-12-23 ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210) now assigns U1–U4 to #209, U16/non-frozen U8 recognizer work to #210, U5/U7/U9/U12–U15 and frozen-layout/bundle work to #140, and U11/deferred native platforms to #161. U6 has no separate work. Vulkan acquisition by [#78](https://github.com/heaje/muteinous/issues/78) no longer applies since the 2026-12-08 CPU-only decision removed the Whisper model and whisper.cpp.

## Speech recognition runtime dependencies and models (#54)

The following are the new lock packages versus main `9355c58`, with versions from `uv.lock` and license labels from installed distribution metadata. The entries describe declared package metadata, not a complete transitive or native-binary audit. `packaging` 26.4 was already in the lock and is also a transitive runtime requirement of ONNX Runtime; it is not a new lock package. Its applicable licensing metadata and redistribution obligations remain to be reviewed as part of the runtime graph. The `av` row is the 2026-12-23 dependency update; the wheel-component facts are recorded in the preceding section.

| Package | Version | Installed metadata license |
| --- | ---: | --- |
| av | 19.1.0 | BSD-3-Clause metadata; wheel contains GPL components (see above) |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| onnxruntime | 1.32.0 | MIT License |
| sherpa-onnx (`sherpa_onnx`) | 2.0.4 (2.0.3 evidenced in #105; see [reconciliation](speech-runtime-provenance-evidence-160-reconciliation.md)) | Apache licensed, as found in the LICENSE file |
| sherpa-onnx-core | 2.0.4 (2.0.3 evidenced in #105; see [reconciliation](speech-runtime-provenance-evidence-160-reconciliation.md)) | Apache-2.0 |
| flatbuffers | 25.12.19 | Apache 2.0 |
| protobuf | 7.36.2 | 3-Clause BSD License |

`sherpa-onnx-core` bundles its own `onnxruntime.dll`, in addition to the separately installed ONNX Runtime package. Static inspection on 2026-12-05 ([evidence](speech-runtime-provenance-evidence.md#the-two-onnx-runtime-builds)) found these are different builds: the `onnxruntime` 1.32.0 wheel carries a 1.32.0 build with a Microsoft Authenticode table (not cryptographically verified in that pass; see the later [2026-12-10 read-only check](speech-runtime-provenance-evidence.md#u12-authenticode-signature-check-2026-12-10-utc) for three Microsoft-signed files) and a pybind module that appears to embed its own ONNX Runtime code, while `sherpa-onnx-core` carries a third-party 1.28.2 rebuild without an Authenticode table and apparently with a static CRT (inferred from imports), no LICENSE/NOTICE in the wheel, and a second copy under the wheel's `Scripts/` data. Both builds were reported to load in the same process in the Windows CPU qualification ([PR #76](https://github.com/heaje/muteinous/pull/76); not re-tested here), but which `onnxruntime.dll` the sherpa modules bind to was not tested in that 2026-12-05 qualification. Later, separately authorized U8 import and CPU-session tests in an ordinary venv found sherpa loaded its own 1.28.2 DLL; frozen-layout resolution, including whether `capi\onnxruntime.dll` can be omitted, was deferred to build work and is not covered by the recorded authorization ([U8 evidence](speech-runtime-provenance-evidence.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10)). Separately approved 2026-12-23 tests with sherpa-onnx 2.0.4 loaded both runtimes in one process in both orders; only sherpa's DLL was loaded as `onnxruntime.dll` ([2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210)). The inventory is not a complete transitive/native binary audit or redistribution clearance; frozen-app and release-time verification remain open.

Model license evidence and qualification manifests:

| Model / use | Upstream repository @ pinned revision | Files (pinned bytes) | Total bytes | License / status |
| --- | --- | --- | ---: | --- |
| Parakeet TDT 0.6B v2 int8 recognizer | [`csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8`](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8/tree/84b478d541cdbf0c296a7ab5f1e20a6f8f998114) @ `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` | `encoder.int8.onnx` 652,282,309 B (SHA-256 `92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b`); `decoder.int8.onnx` 7,257,753 B (`4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41`); `joiner.int8.onnx` 1,739,080 B (`77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428`); `tokens.txt` 9,384 B (`ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d`) | 661,288,526 | Upstream-declared CC-BY-4.0; declared consistently on the pinned repo and NVIDIA's card (public pages, 2026-12-10 UTC); no LICENSE/NOTICE file in the pinned repo; U16: [maintainer decision 2026-12-23](speech-runtime-provenance-evidence.md#parakeet-u16-maintainer-decision-2026-12-23) accepts on-demand download and use with the existing attribution and stated unknowns; not clearance ([public-page review](speech-runtime-provenance-evidence.md#u16-parakeet-model-artifact-public-page-review-2026-12-10-utc)). |
| wav2vec2-base-960h ONNX CPU aligner | [`onnx-community/wav2vec2-base-960h-ONNX`](https://huggingface.co/onnx-community/wav2vec2-base-960h-ONNX/tree/729c1a6730fb549c20a1c73a3d3f96f11020225e) @ `729c1a6730fb549c20a1c73a3d3f96f11020225e` | `onnx/model.onnx` 377,911,891 B (SHA-256 `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1`); `vocab.json` 358 B (`4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5`) | 377,912,249 | Apache-2.0 reported for the upstream `facebook/wav2vec2-base-960h` model; converted artifact declares no license. Converter revision, converter dependency licenses and LibriSpeech attribution are unverified or unassessed. The maintainer accepted these unknowns for on-demand download and use of the pinned files, not bundled ([2026-12-23 #209 decision](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209)); this is not clearance, and redistribution is not covered. Recomputed 2026-12-05: size and SHA-256 match the pin; the file is FP32; the manifest label was corrected from `int8` to `fp32` on 2026-12-23; as of the 2026-12-05 fetch the pin is the head of the converted repository; neither the converted nor the base repository ships a LICENSE/NOTICE file; the converter revision is not established. See the [#105 evidence](speech-runtime-provenance-evidence.md). |

The Whisper model and whisper.cpp tool were removed on 2026-12-08 (CPU-only recognition).

Model digests were independently verified on 2026-11-30 against the Hugging Face tree API at each pinned revision: LFS SHA-256 for large files; git-blob SHA-1 verification for `tokens.txt` and `vocab.json`, followed by SHA-256 computation. This supersedes the investigation's trust-on-first-use digests. Users download the pinned models from upstream only after approval; Muteinous does not bundle or host the weights. Whether this user-fetch flow makes Muteinous a redistributor, and any app-side attribution, are not assessed here and remain for legal review. See the [implemented speech boundary](speech-recognition.md) for acquisition and runtime behavior.

## Converted-model and native-binary evidence (#105)

**Ownership update (2026-12-23):** The dated ownership statements in the retained evidence below are historical; see the [2026-12-23 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210) for current ownership.

[Evidence record, 2026-12-05](speech-runtime-provenance-evidence.md) for [#105](https://github.com/heaje/muteinous/issues/105): all eight locked Windows x64 wheels were hash-verified and statically inspected, and the pinned wav2vec2 files were recomputed and parsed, without executing any downloaded artifact. **This is evidence, not legal clearance.** Affected production admission and distribution remain blocked except that the exact sherpa-core ONNX Runtime 1.28.2 DLL's distribution restriction was lifted by the maintainer's 2026-12-22 per-artifact decision; its provenance and notice obligations remain open ([decision](https://github.com/heaje/muteinous/issues/140#issuecomment-7940594093)). Since 2026-12-23, U1–U3 (converted-weights licence, converter revision/terms, LibriSpeech attribution) are accepted unknowns for on-demand download and use only, and U4 (the label) is corrected ([#209 decision](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209)); for that use of the wav2vec2 files only, this supersedes the block stated above. Unresolved: provenance and notices of the sherpa-core ONNX Runtime 1.28.2 DLL and of compiled-in sherpa components, first identified from build paths and since observed as markers in the binaries (U5, U7; see the follow-up below); unavailability of the Microsoft ONNX Runtime source repository on the check date (U6) (accessible on 2026-12-09; see [addendum](speech-runtime-provenance-evidence.md#addendum-2026-12-09-source-and-recipe-review-105)); the loader/duplicate-DLL question for frozen layouts (U8; the ordinary-venv case passed the [2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210)); missing licence files and bundled-runtime notices (U9–U10); Linux/macOS and other wheel variants, authenticity beyond lock hashes, and per-artifact records (U11–U13), MPL-2.0-covered components in the ONNX Runtime notices (U14), freezer/installer tooling (U15), and Parakeet model artifact license/provenance (U16; since [decided with accepted unknowns](speech-runtime-provenance-evidence.md#parakeet-u16-maintainer-decision-2026-12-23) on 2026-12-23). The 2026-12-09 [addendum](speech-runtime-provenance-evidence.md#addendum-2026-12-09-source-and-recipe-review-105) confirms public availability of ORT 1.32.0 and 1.28.2 sources and scopes U5/U7/U9/U14 from source recipes; its [authorized static follow-up](speech-runtime-provenance-evidence.md#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries) matched the sherpa-core ONNX Runtime 1.28.2 DLL to its hash-pinned archive byte-for-byte and observed compiled-in sherpa components in the locked sherpa binaries (nothing executed; Microsoft 1.32.0 wheel binaries not re-scanned). This remains evidence, not clearance. Maintainer decisions of 2026-12-05 (no upstream inquiry, no hosted model for now, aligner replacement research in [#116](https://github.com/heaje/muteinous/issues/116), sherpa runtime development-only) are recorded in the evidence record. The sherpa-core ONNX Runtime part of that restriction was superseded for the exact DLL by the maintainer's 2026-12-22 decision (see the [decision](https://github.com/heaje/muteinous/issues/140#issuecomment-7940594093)). Parakeet and whisper.cpp artifacts were not re-audited. Whisper.cpp is historical under the CPU-only amendment. [#120](https://github.com/heaje/muteinous/issues/120) owned replacement-specific admission and, until 2026-12-19, U1–U4 (closed not planned; NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)). U1–U4 were reassigned to [#160](https://github.com/heaje/muteinous/issues/160) on 2026-12-19 (ownership only); retained speech provenance ownership follows the [2026-12-23 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210). See the [current U1–U16 ownership register](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions); closing #105 did not waive any applicable obligation.


## Word-catalog research data (#92)

The v1 catalog and required notices/license copies live under `src/muteinous/core/filtering/data/word_catalog/` and are included in both wheel and sdist; #95 loads the shipped catalog for production matching. Source inventory and two benign regression sets remain under `benchmarks/word_catalog/project_data/` as development-only files. Historical predecessor/upstream overlap review snapshots were retired with their audit tools. [`scripts/check_package.py`](../scripts/check_package.py) validates artifact contents against repository source bytes and verifies the catalog digest and credit. Qualification and legal clearance remain separate. The retained [notice](../src/muteinous/core/filtering/data/word_catalog/NOTICES.md) and [provenance inventory](../benchmarks/word_catalog/project_data/provenance.json) support source attribution.

## Context judge model (#241)

**2026-12-28:** Phi-4-mini (`microsoft/Phi-4-mini-instruct-onnx` @
`fc04c8f93df696602fd9f300a30d1bf2e3081347`) is provisionally adopted for
on-demand use. Export and base model declare MIT. It is not integrated,
downloaded by the application or distributed. Exact files, hashes and open
items: [context model decision record](context-model-decision.md).

**2026-12-29 (#242):** the application code can now acquire `model.onnx`, `model.onnx.data` and `tokenizer.json` after explicit approval. Nothing in the application requests or runs them, and the project does not distribute them.

### Context-judge runtime dependencies (#242)

**The maintainer approved the MPL-2.0 code in `tqdm` and `hf-xet`, with its compiled-in `colored` and `option-ext`, on 2026-12-29.** This approval covers these packages only, under the [licensing policy](licensing.md). Separately, the maintainer approved the `colored` component in the `tokenizers` 1.0.1 wheel only on 2026-12-29, under the [licensing policy](licensing.md). This is not release clearance; distribution obligations below still apply.

`tokenizers==1.0.1` is a direct runtime dependency, used to read the context model's `tokenizer.json`. Adding it added the packages below to [`uv.lock`](../uv.lock); `colorama`, `pyyaml` and `typing-extensions`, previously locked for development, are now runtime dependencies too. `tokenizers` requires `huggingface-hub`, which requires `tqdm` and `hf-xet`. On Windows, loading a local tokenizer file and encoding text with tokenizers 1.0.1 imported none of `huggingface_hub`, `hf_xet`, `tqdm`, `httpx2`, `httpcore2`, `anyio`, `click`, `filelock` or `fsspec`.

Evidence is installed metadata, licence files and wheel SBOMs from the Windows x64 CPython 3.14 environment; other platforms' wheels were not inspected. Hashes are the `uv.lock` wheel hashes. This is not legal clearance or a complete native-binary audit.

| Package | Version | Licence evidence | Wheel SHA-256 | Note |
| --- | --- | --- | --- | --- |
| anyio | 4.16.0 | metadata MIT; licenses/LICENSE | c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026 | |
| click | 8.5.1 | metadata BSD-3-Clause; licenses/LICENSE.txt | 8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37 | |
| colorama | 0.4.6 | BSD classifier; licenses/LICENSE.txt | 4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6 | previously development only |
| filelock | 4.7.0 | metadata MIT; licenses/LICENSE | 4683ff145006a0a568ae9ebcacedab5b7c36974ff1852beb8d24eb543b68769b | |
| fsspec | 2026.9.0 | metadata BSD-3-Clause; licenses/LICENSE | 8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f | |
| h11 | 0.16.0 | metadata MIT; licenses/LICENSE.txt | 63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86 | |
| hf-xet | 1.8.2 | metadata Apache-2.0; licenses/LICENSE; SBOM lists colored 3.1.1 and option-ext 0.2.0 as MPL-2.0 | 314b8ad7f03acfa754cbe42f4e3776da9b5f5e53ee833a5de529ed098cceaaa2 | MPL-2.0 code approved by the maintainer 2026-12-29 |
| httpcore2 | 2.18.4 | metadata BSD-3-Clause; licenses/LICENSE.md | e9f94085143ae194800c2bc0278a4be9e313cab3924ee456471f3fd05145cc4e | |
| httpx2 | 2.18.4 | metadata BSD-3-Clause AND MIT; licenses/LICENSE.md | 4927c24567c854a0dc8b36fdfad0c112145d201b6471da55e033bb12a1a7f689 | |
| httpx2-jsfetch | 1.0 | PyPI metadata BSD-3-Clause; not installed or inspected | cb916b707601e69a07721aabc8f3f6659be3a6893bc1ff5c6f9e02241df2da32 | emscripten only |
| huggingface-hub | 2.8.0 | metadata Apache-2.0; licenses/LICENSE | e70940e7dda7b2c49d5bfe521d380501322ba9b96c33745318ffd902793c5ad6 | |
| idna | 3.22 | metadata BSD-3-Clause; licenses/LICENSE.md | 31a31af1332d71003834bba75d6ace36b5c68932a27e803d745d3fb0e78988e4 | |
| pyyaml | 6.0.4 | metadata MIT; licenses/LICENSE | 1d2f08c122727c86f8303bb1dd45159ca1de1f2d68798e671ec46974e321008e | previously development only |
| tokenizers | 1.0.1 | metadata `License-Expression: Apache-2.0`; `licenses/LICENSE`; SBOM lists 120 components: 18 ICU4X-related crates declare Unicode-3.0 only and `unicode-ident` declares (MIT OR Apache-2.0) AND Unicode-3.0 (permissive; notice required); `colored` 3.1.1 declares MPL-2.0 (file-level copyleft) | 5cd2d899126eb8d1beca378da8d8788ab77b8a1e30d7a00034e987a5aa7066c9 | `colored` approved by maintainer 2026-12-29 (this wheel only) |
| tqdm | 4.70.2 | metadata MPL-2.0 AND MIT; licenses/LICENCE | 5420da0446299e28e4ffacbf567e78f76c304202c830ce2d8333284137ec592e | MPL-2.0 code approved by the maintainer 2026-12-29 |
| truststore | 0.10.5 | metadata MIT; licenses/LICENSE | 9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c | |
| typing-extensions | 4.16.0 | metadata PSF-2.0; licenses/LICENSE | 481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8 | previously development only |

The 1.0.1 wheel's SBOM declares permissive MIT, Apache-2.0, BSD-2-Clause
options, BSL-1.0, Zlib, Unlicense options and Apache-2.0 WITH
LLVM-exception licenses apart from the Unicode-3.0 and MPL-2.0 entries above.
`onig`/`onig_sys` (bundled Oniguruma) and `numpy` are no longer listed. `colored`
comes through non-optional `ptr_hash` 2.1.5, used by `tk-encode` 0.1.1. The
Windows `tokenizers.pyd` contains `ptr_hash` source paths but no `colored`
source paths or its `CLICOLOR`/`NO_COLOR` environment variable names; this does
not show that none of its code is linked. Other platforms' wheels were not
inspected.

MPL-2.0 is file-level copyleft. If Muteinous distributes these files, for example in a frozen application or installer, it must keep their licence notices, make the source of the MPL-covered files available or say where to get it, and not restrict recipients' rights to that source; changes to those files stay under MPL-2.0. Muteinous uses them unmodified, and its wheel and sdist only declare the dependencies. Sources: [tqdm](https://github.com/tqdm/tqdm), [hf-xet](https://github.com/huggingface/xet-core), [colored 3.1.1](https://crates.io/crates/colored/3.1.1), [option-ext 0.2.0](https://crates.io/crates/option-ext/0.2.0). The `tokenizers` wheel ships only its own Apache-2.0 text and no notices for its compiled components; its `colored` MPL-2.0 component was approved by the maintainer on 2026-12-29 for this wheel only. A bundled distribution must add notices for compiled components, including Unicode-3.0 (#140).
