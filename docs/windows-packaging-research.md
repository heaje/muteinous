# Windows packaging, Python runtime and VC++ prerequisite research (#140 tasks 2–4)

Research snapshot: 2026-12-10 UTC. Supports [#140](https://github.com/heaje/muteinous/issues/140) tasks 2–4 and U15/U10 of the [speech runtime provenance evidence record](speech-runtime-provenance-evidence.md).

**Evidence and a recommendation, not legal clearance, not a decision-log entry, and not an admission or distribution decision.** Observer for every fact below: the coordinating session only. Public pages were requested/read on 2026-12-10; no executable or installer URL was fetched, and no binary, installer, toolchain or runtime was downloaded or run. Two license DOCX documents were downloaded for text-only reading. No direct upstream correspondence occurred. Code-signing route is tracked in [#141](https://github.com/heaje/muteinous/issues/141); this record notes signing capabilities only. Tasks 1, 5 and 7 require the exact bundle; effects are noted below. Web pages are dated snapshots.

## Summary and recommendation

| Choice | Coordinator recommendation for maintainer decision |
| --- | --- |
| Freezer | PyInstaller `--onedir` |
| Installer builder | Inno Setup 7 EXE |
| Python runtime | python.org CPython 3.14.x Windows x64 build |
| VC++ prerequisite | Detect, download from Microsoft at install time, and preserve explicit failure paths |

This is the coordinator's recommendation for the maintainer to decide. D166 selects standalone Windows installer packaging to be added when the desktop app exists; it does not select an installer tool. The recorded Inno Setup planning choice below is not a formal decision-log entry or tool adoption.

The coordinator recommendation remains PyInstaller. The maintainer's separate Nuitka planning choice reflects a stated preference for compiled output that is harder to read and copy; this is a preference, not a requirement, and is not a formal tool selection. The maintainer's VC++ planning choice is also install-time download, as recommended. Bundling was briefly considered and then declined; see the planning choices below.

PyInstaller has an explicit bootloader exception, supports Python 3.14, needs no compiler, and offers documented reproducibility controls. Its default dependency-analysis exclusions omit VC14 runtime DLL names, matching the prerequisite approach; the differently named NumPy `msvcp140-<hash>.dll` does not match those exclusions and would still be collected if NumPy's `numpy.libs` directory is collected (source reading/inference; frozen-build behavior UNVERIFIED). Its bundle-directory behavior and existing NumPy/ONNX Runtime collection support give useful control for the separate frozen-layout work; an earlier minimal blake3 smoke build is recorded in [source-validity evidence](source-validity.md#dependency-license-and-packaging-evidence). Inno Setup has a software license that permits use subject to notice conditions (its order page also asks commercial users to purchase licenses; see the Inno Setup section below), a built-in HTTPS download function that accepts an expected SHA-256 and signing capabilities for later #141 work. python.org is the first-party CPython source and publishes per-file hashes, Sigstore artifacts and SBOM links. The VC++ install-time flow follows Microsoft's recommended prerequisite model without Muteinous shipping the redistributable package.

What would change the recommendation:

- If maintainers will not rely on PyInstaller's GPL-with-bootloader-exception arrangement, consider cx_Freeze after resolving its copied-stub terms.
- If MSI is required, consider WiX after the maintainer assesses the Open Source Maintenance Fee and exact bundle behavior.
- The maintainer's stated preference for compiled output is a separate reason for the Nuitka planning choice; compiled output is not a requirement. An acceptable compiler route and rights review remain prerequisites, and no tool is formally selected.
- A different runtime authenticity, VC++ redistribution or interpreter-workflow requirement can change the Python runtime choice.
- Any exact frozen-build evidence in tasks 1, 5 or 7 may change the tool or configuration choice.

## Maintainer planning choices (2026-12-10 discussion)

These are the maintainer's planning choices stated in chat on 2026-12-10 UTC. They are not formal decision-log entries, legal clearance or an admission or distribution decision; the options and trade-offs below still apply, and where a choice differs from the coordinator recommendation that is stated. The maintainer stated in that chat that they were developing Muteinous as an individual and that it was free and open source; these are historical self-reports, not independently verified or assertions of current status.

| Topic | Maintainer planning choice | Coordinator recommendation / note | Conditions and open items |
| --- | --- | --- | --- |
| **How users get the VC++ runtime** | Installer downloads Microsoft's redistributable installer from Microsoft at install time and runs it (option A). The maintainer stated this planning choice twice, the second time after seeing the Visual Studio Community option below. NumPy's renamed `msvcp140-<hash>.dll` is planned to ship as it comes in the wheel, an unreviewed exception, not an approved licensing exception (U10/U13 remain open). | Coordinator recommendation is option A: install-time download from Microsoft, with explicit failure paths. Option D (bundling) was briefly considered and declined by the maintainer. Keep an install-by-hand message for download failure. | Licence text is silent on install-time download; permission remains for legal review (see “Microsoft licence terms read”). Floating `aka.ms` permalink cannot be hash-pinned (inference per WiX/Inno notes). Whether NumPy's renamed copy is covered by any Microsoft grant is not established. Child elevation and exit codes remain UNVERIFIED. |
| **Freezer** | Nuitka. Stated reason: compiled code that is harder to read and copy (a preference; this record does not treat it as a security measure). | Coordinator recommendation was PyInstaller onedir (no compiler, explicit bootloader exception). | Before commitment: (a) AGPL-3.0 and runtime-exception review (the exception covers marked runtime material only); (b) compiler-route review (MSVC via Visual Studio Community / Build Tools versus zig; Windows 3.14 needs one of them); (c) whether CI runners count as “build devices” under the Community terms; (d) frozen-build test of DLL placement, `onnxruntime.dll` resolution and VC++ runtime handling under Nuitka (all UNVERIFIED). |
| **Installer builder and format** | Inno Setup, EXE (no MSI); maintainer's planning default is per-machine. Per-user override remains unresolved. | Coordinator view: Inno has a documented privilege-override setting that allows this (not read in this record; UNVERIFIED); it doubles the paths to test (install folder, user data, updates, runtime elevation). Suggest per-machine default with an override, decided at installer-design time. | Whether Inno's commercial-user order-page request applies to a free and open-source project is for the maintainer and legal review; this record does not conclude. Elevated launch of the redistributable from the installer is UNVERIFIED. |
| **Interpreter source** | python.org official build (the coordinator's weak lean accepted). | Release builds use the python.org interpreter; dev environment parity (uv-managed python-build-standalone today) is a build-design item. | Compatibility of Nuitka with the python.org 3.14 Windows build is UNVERIFIED. The 3.14.10/3.14.11 pin question stays in #145. |
| **VC++ flow details** | (a) Detect first and install the runtime only if it is missing or below the proposed engineering floor; NumPy's vendored `msvcp140` FileVersion 14.40.33810.0 is a basis for investigation, not an established required minimum; (b) download from the floating `https://aka.ms/vc14/vc_redist.x64.exe` link, with no hash pin (the maintainer initially asked about hash comparison, then chose signature-only after the coordinator explained a pin would mean fixing a versioned URL and refreshing it each release); (c) in the 2026-12-10 chat, the maintainer selected “Offer Retry, or Continue anyway” in response to the question, “If the download fails or the user cancels the admin prompt, what should happen?” This selection applies to download failure and elevation-prompt cancellation, not to redistributable execution failure. The coordinator interprets “Continue anyway” as continuing setup without executing the redistributable; this is not a further user quote or separate instruction; (d) separately, the coordinator's security safeguard is to require a trusted Authenticode signature and the intended Microsoft signer under a defined signer policy before execution, and never execute if that cannot be established or verification fails. Retry/Continue offered for a verification failure is a coordinator safeguard, not a separate maintainer decision; the coordinator's interpretation of Continue is to proceed without running the redistributable; (e) if the Microsoft installer reports that a restart is needed, ask the user to restart at the end; (f) re-detect against the proposed floor before declaring installation successful. Exit-code meanings remain UNVERIFIED. | Coordinator note: recommended Stop-with-instructions for failure (maintainer chose Retry/Continue for download failure or elevation-prompt cancellation; the app may then not start, so a launch-time check that explains the missing runtime is advisable (inference)). Coordinator proposed a pinned versioned URL + SHA-256 + signature check; the maintainer declined it. A valid signature alone does not establish that the file is the expected version. | Exact Inno Setup integration, secure check-to-use behavior, intended signer identity and signer policy remain UNVERIFIED. Elevation of the redistributable and applicability of proposed exit codes remain UNVERIFIED. |

## Assumptions and constraints

The maintainer-stated initial scope is a frozen Windows x64 / CPython 3.14 app plus standalone installer bundling the runtime dependencies locked in `uv.lock`: blake3, NumPy 2.5.5, ONNX Runtime 1.32.0, sherpa-onnx 2.0.3 and sherpa-onnx-core 2.0.3, protobuf, flatbuffers and packaging, together with CPython. Models are fetched on demand under D144, not bundled. The VC++ v14 runtime is an install-time prerequisite that Muteinous does not ship. The maintainer stated in 2026-12-10 chat that they held no Visual Studio license; that historical self-report is not independently verified or a statement of current status, and this research does not rely on that grant. UI toolkit remains undecided; legal review is by the maintainer with the AI coordinator and is not clearance. The planned bundle does not admit sherpa-core ORT 1.28.2 for distribution: U5 records development-use only and the unresolved notice blocker; see the [unresolved-items register](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions).

CPython 3.14 support and the decision not to ship Microsoft's redistributable drive the comparison. The repository's [development guide](development.md#local-python-bootstrap) says `.python-version` pins managed Python 3.14.10. On 2026-12-10 the python.org Windows page listed 3.14.11 (released 2026-12-08) as the newest 3.14 patch, and its 3.14.10 release page says 3.14.10 is superseded. This is an observation, not an instruction to change the pin; a patch bump is a deliberate maintainer action. The pin question is tracked separately in [#145](https://github.com/heaje/muteinous/issues/145).

The tool comparison concerns candidate capabilities, not exact configured outputs. No binary, installer, toolchain or candidate runtime was obtained or executed in this pass.

## Freezer comparison (task 2)

| Criterion | PyInstaller | Nuitka | cx_Freeze | Briefcase |
| --- | --- | --- | --- | --- |
| Own license | GPL-2.0-or-later | AGPL-3.0 | PSF-2.0-derived | BSD-3-Clause |
| Injected output code and license | Per the exception text, the authors grant permission to link or embed compiled bootloader and related files into combinations and distribute them without restriction from those files; hooks Apache-2.0, isolated module MIT | Runtime Library Exception applies to marked runtime material; no general compiler exception | Copied launcher/base terms unclear (UNVERIFIED) | Windows stub license not researched (UNVERIFIED) |
| Native DLL / ORT relevance | Preserves site-packages-relative binary directory; contrib hook collects onnxruntime package DLLs; no sherpa hook observed | DLLs need package configuration; DLL handling for this set not tested | `include-msvcr` controls runtime copying; duplicate DLL behavior UNVERIFIED | DLL behavior UNVERIFIED |
| CPython 3.14 support | First documented in 6.15.0 (2025-08-03); latest observed 6.22.3 (2026-09-12) | README says 3.4–3.15; latest 4.4.2 (2026-12-08) | 8.5 (2025-11-24); latest 8.7.4 (2026-10-27) | Classifier includes 3.14; latest 0.4.8 (2026-12-09) |
| Signing capability | No Windows Authenticode integration found in pages read; completeness UNVERIFIED | No Authenticode option found; completeness UNVERIFIED | Windows signing integration not found (UNVERIFIED) | Windows signing options documented; #141 owns route |
| Output type | Default onedir; onefile also available | Standalone `.dist`; compiler output | Frozen application layout | Windows app folder, MSI via WiX or ZIP |
| Maintenance health | Releases observed every 1–2 months; latest about three months before fetch; funding/bus factor UNVERIFIED | Very frequent releases; one primary maintainer is an inference; funding links observed | Monthly-ish releases; funding/bus factor UNVERIFIED | Release 2026-12-09; funding link observed |
| Reproducibility | Not bit-identical by default; `PYTHONHASHSEED`, `SOURCE_DATE_EPOCH` documented; not tested | Report fields mention reproducibility; guarantees UNVERIFIED | UNVERIFIED | UNVERIFIED |
| VC++ handling | Exact CPython runtime collection behavior UNVERIFIED | Runtime handling for this bundle UNVERIFIED | Defaults do not automatically copy redistributable; docs place responsibility on user/installer | Runtime behavior UNVERIFIED |
| Compiler/toolchain | No application compiler required | For Windows 3.14, Visual Studio 2022+ or zig; MinGW64 unsupported for 3.13+ | No compiler route established from pages read | No compiler route established from pages read |

**PyInstaller notes.** PyPI's license description identifies GPLv2-or-later with a special exception. The source exception covers `bootloader/` and `PyInstaller/loader`; it does not make the PyInstaller tool itself permissively licensed. Runtime hooks and fake modules have Apache-2.0 terms; `PyInstaller.isolated` is MIT. PyInstaller's hook documentation lists a helper `collect_delvewheel_libs_directory` for the `.libs` directory of delvewheel-enabled wheels, and its core `hook-numpy.py` calls `collect_dynamic_libs("numpy")` and mentions delvewheel for NumPy 1.26+ Windows wheels ([PyInstaller hooks documentation](https://pyinstaller.org/en/stable/hooks.html) and [`hook-numpy.py`](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/hooks/hook-numpy.py)); whether these collect the locked wheel's `numpy.libs` correctly in a frozen build is UNVERIFIED (task 1). Windows Authenticode integration was not found in the documentation read; external post-build signing is an inference and belongs to #141. No sherpa hook was found in the hooks-contrib tree. How the frozen loader resolves sherpa's by-name `onnxruntime.dll` import is UNVERIFIED and deferred to task 1. AV false-positive reputation and funding/bus factor were not researched.

Further source reading of PyInstaller's default dependency-analysis lists shows `vcruntime140.dll` and `vcruntime140_1.dll` are excluded by basename; the Windows-specific re-inclusion list contains only older VC runtime names, and libraries under the Windows directory are excluded. The matching is case-insensitive against the basename. This implies PyInstaller would normally omit CPython's VC14 DLLs when found by dependency analysis, consistent with the prerequisite design; confirm on the frozen build. NumPy's renamed `msvcp140-<hash>.dll` does not match those exact patterns and would still be collected if NumPy's `numpy.libs` directory is collected; confirm on the frozen build. PyInstaller changelog notes about bundled VCRUNTIME copies concern some onefile+splash configurations and do not establish this bundle's behavior. No Windows code-signing or antivirus statement was found on the PyInstaller pages searched; signing remains external under #141 and AV reputation remains UNVERIFIED.

**Nuitka notes.** It compiles Python sources to C, so application `.py`/`.pyc` files are not shipped. Its runtime exception does not create a general exception for the compiler. Windows 3.14 requires MSVC/Visual Studio or zig; Visual Studio Build Tools terms were not read. In 2026-12-10 chat, the maintainer stated they held no Visual Studio license and were an individual developer; these are historical self-reports, not independently verified or assertions of current status. No licence has been accepted or installed by this record. The zig route was not evaluated. Commercial-edition terms were not studied.

**cx_Freeze notes.** Its FAQ states Python 3.10–3.15 on Windows requires the Microsoft Visual C++ Redistributable and that cx_Freeze does not automatically copy it by default. It offers `include-msvcr` options; its docs place responsibility on the packager to check DLL terms. Application of its PSF-derived terms to launcher/base files in output is UNVERIFIED.

**Briefcase notes.** Briefcase's model uses a stub, Python runtime and app subfolders, and by default creates MSI using WiX. WiX version resolution, stub license, DLL behavior and reproducibility were not researched. This option ties freezer and installer selection together and appears less aligned with freezing this repository's uv.lock set.

### Pros and cons by freezer

**PyInstaller**
- **Pros:** Explicit bootloader exception for combination output; Apache-2.0 runtime hooks; Python 3.14 since 6.15.0 and current 6.22.3; no compiler; onedir default; preserves site-packages-relative DLL directories (source reading); ONNX Runtime and NumPy collection hooks/helpers exist; default VC14 exclusions fit prerequisite approach (source reading; frozen-build behavior UNVERIFIED); documented reproducibility knobs; prior blake3 smoke build.
- **Cons:** Tool itself GPL-2.0-or-later (exception applies to bootloader/related files); no sherpa hook, so custom hook/spec needed; ONNX Runtime hook collects `capi\onnxruntime.dll` (omission requires untested exclusion); frozen by-name DLL resolution unproven; no Windows Authenticode integration found (external signing, #141); AV reputation UNVERIFIED; produces no installer (no installer feature found in the pages read).

**Nuitka**
- **Pros:** Compiled output means application `.py`/`.pyc` files are not shipped; very frequent releases; explicit runtime-library exception for marked runtime material (not a general exception for the compiler).
- **Cons:** AGPL-3.0 compiler; exception is limited to runtime library/Target Code and is not a general compiler exception; Windows 3.14 needs Visual Studio 2022+/clang-cl from Visual Studio or zig (MinGW64 unsupported for 3.13+; the maintainer stated in 2026-12-10 chat they held no Visual Studio license, a historical unverified self-report; Build Tools terms unread, zig untested); DLLs need package configuration; toolchain and compile time add build cost (inference); signing/reproducibility guarantees UNVERIFIED; one main maintainer is an inference.

**cx_Freeze**
- **Pros:** PSF-derived tool license; Python 3.14 since 8.5; built-in `bdist_msi`; `include-msvcr` is opt-in and default does not copy the redistributable.
- **Cons:** Application of terms to copied launcher/base files UNVERIFIED; Windows signing, reproducibility and DLL-collision behavior UNVERIFIED; Windows built-in installer command found is `bdist_msi` (MSI); prerequisite chaining not established; split into `cx_Freeze` and `freeze-core`.

**Briefcase**
- **Pros:** BSD-3-Clause; recent 0.4.8 release (2026-12-09); MSI via WiX or ZIP; documented signing options for digest, timestamp URL and local machine store.
- **Cons:** Couples freezer and installer (WiX/MSI); `[tool.briefcase]` project model likely replaces this repository's uv.lock-based freeze path (inference, UNVERIFIED); stub license, WiX version, DLL behavior and reproducibility UNVERIFIED; signing requires certificate in a Windows certificate store.

### Choosing between the freezers

- Choose PyInstaller if onedir, no compiler, and the explicit bootloader exception are acceptable, and task 1 can verify custom sherpa handling and DLL resolution.
- Choose Nuitka if compiled output is required and maintainers identify a compiler route and terms they can use; accept added toolchain/build work.
- Choose cx_Freeze if its tool license and MSI path fit, after resolving copied-launcher terms and prerequisite chaining.
- Choose Briefcase if its WiX/MSI-or-ZIP project model and certificate-based signing fit better than a direct uv.lock-driven freeze.

### Not shortlisted

- `py2exe` — UNVERIFIED / not researched in this pass; omitted while narrowing to realistic candidates at the maintainer's request.
- PyOxidizer / `pyapp` — UNVERIFIED / not researched in this pass; same scope limitation.
- Bare embeddable-Python layout without a freezer — UNVERIFIED / not researched as a complete packaging candidate in this pass; same scope limitation.

## Installer builder comparison (task 2)

| Criterion | Inno Setup 7 | NSIS | WiX Toolset (MSI/Burn) |
| --- | --- | --- | --- |
| Own license and injected stub code | Software license permits use including commercial use subject to notice conditions; other stub components UNVERIFIED | zlib/libpng except compression modules; LZMA exception text and third-party plugins UNVERIFIED | MS-RL source license; engine/bundle terms and fee regime need maintainer review |
| Installer type | EXE | EXE (UNVERIFIED: not researched in this pass) | MSI; Burn bootstrapper supports EXE packages |
| Per-user/per-machine/elevation | `PrivilegesRequired=lowest` or `admin` (default) | `RequestExecutionLevel` none/user/highest/admin (default admin) | Burn `PerMachine` documented |
| Prerequisite download + hash | HTTPS download function; optional required SHA-256 | NScurl/inetc download plugins; hash verification UNVERIFIED | Burn `DownloadUrl`; remote payload requires SHA-512 hash and metadata |
| Signing capability | Setup, uninstaller, temporary copies and flagged files via SignTool; #141 | `!finalize`/`!uninstfinalize` command hooks documented for Authenticode signing; #141 | Bundle signing details UNVERIFIED; #141 |
| Maintenance | Inno Setup 7.1.1 dated 2026-10-28; two named copyright holders | 3.13 released 2026-09-27; earlier releases listed | v7.0.1 published 2026-10-26 |
| Reproducibility | `notimestamp` helps reproducible builds; exact reproducibility UNVERIFIED | UNVERIFIED | UNVERIFIED |
| GitHub-hosted runner availability | Inno Setup 6.7.1 listed on `windows-2025`; Inno 7 acquisition UNVERIFIED | Not listed in `windows-2025` image README; package-manager availability UNVERIFIED | WiX 3.14.1.8722 listed; WiX 7 not listed |

Inno Setup's license text grants use “for any purpose, including commercial applications,” subject to notice and other conditions. Its order page says: “we request that all commercial users of Inno Setup purchase licenses, regardless of the version being used.” The maintainer must decide whether Muteinous is a “commercial user”; this record does not conclude that it is revenue-generating. Nothing is purchased or authorized here. Licenses of other components embedded in the Setup stub are UNVERIFIED.

WiX's README states: “if you use this project to generate revenue, the Maintenance Fee is required.” Its OSMFEULA says the fee applies to revenue-generating use with annual gross revenue at least US$10,000; the EULA sets a US$10,000 annual-gross-revenue threshold below which the fee does not apply by its terms; applicability to Muteinous is for the maintainer and legal review. Whether Muteinous's use is revenue-generating is for the maintainer, not this research. OSMFEULA states that the fee “is not a license fee”, that it applies to the “Binary Release” only, and that a user “may independently compile binaries from the Software's source code without this Agreement, subject to OSI License terms” (WiX OSMFEULA row in Sources); how this applies to Muteinous is for the maintainer and legal review. WiX's README also lists Visual Studio 2026 among prerequisites for building WiX itself; whether using the released CLI needs Visual Studio was not established (UNVERIFIED). Burn's remote ExePackagePayload documentation requires SHA-512 `Hash`, `Name`, `DownloadUrl` and `Size`; relying on a hash alone is discouraged in favor of optional certificate properties. A floating Microsoft “latest” URL cannot be used as-is with a fixed SHA-512 (inference: the pin would go stale when the payload changes). Engine license, bundle signing procedure and reproducibility remain UNVERIFIED.

### Pros and cons by installer builder

**Inno Setup 7/6**
- **Pros:** License permits use for any purpose including commercial applications, subject to notice retention (its order page also asks commercial users to purchase licenses; see Cons); EXE; HTTPS download with optional SHA-256 and TLS 1.3 when available since 6.6.0; Pascal registry/API scripting; SignTool covers Setup, uninstaller and temporary self-copies; admin/lowest modes; `notimestamp` helps reproducible builds; Inno 6.7.1 preinstalled on `windows-2025`.
- **Cons:** Order page asks commercial users to purchase licenses (applicability is for maintainer); embedded component licenses unenumerated; no built-in Authenticode verification helper found; child elevation from non-elevated Setup UNVERIFIED; EXE only; Pascal scripting to maintain; obtaining Inno 7 in CI UNVERIFIED.

**NSIS**
- **Pros:** Core under zlib/libpng; `RequestExecutionLevel` supports none/user/highest/admin (default admin); `!finalize` and `!uninstfinalize` can run Authenticode signing commands; download plugins exist (NScurl uses libcurl/OpenSSL with TLS 1.3 and HTTP/2; inetc uses WinInet).
- **Cons:** LZMA module is CPL-1.0 with a special exception whose text was not read; plugin licenses differ (NScurl lists OpenSSL dual license, libcurl MIT/X-inspired, nghttp2 and zlib); download hash verification UNVERIFIED; not listed in the runner image README; low-level scripting; fewer capabilities were verified.

**WiX Toolset**
- **Pros:** MSI plus Burn bundles; Burn supports detection conditions, download URLs, per-machine packages, permanence and exit-code mapping; remote payload may carry optional certificate thumbprint/public-key properties; source is MS-RL.
- **Cons:** Open Source Maintenance Fee regime for binary releases (US$10,000 revenue threshold; applicability for maintainer); remote payload requires SHA-512 hash, name, URL and size, so floating “latest” cannot be used as-is (inference; see the WiX paragraph); only WiX 3.14.1 is preinstalled on the cited runner image; heavier toolchain; signing and reproducibility UNVERIFIED.

### Choosing between the installer builders

- Choose Inno Setup when an EXE, scripted prerequisite detection and download flow, and per-user/per-machine modes are preferred; decide the order-page request and Inno 7 CI acquisition.
- Choose WiX when MSI servicing/managed deployment or Burn bundling is required, after resolving fee applicability and pinning remote payload metadata.
- Choose NSIS when its script/plugin model and execution-level choices fit; first establish download hash verification and exact plugin licensing.
- The runner image lists Inno 6 and WiX 3, not the recommended Inno 7 or WiX 7; runner availability alone does not settle version choice.

## Recommendation and trade-offs (task 2)

Coordinator recommendation for the maintainer to decide: PyInstaller `--onedir` plus Inno Setup 7 EXE. The maintainer's distinct Nuitka planning choice is for a separate stated preference for compiled output that is harder to read and copy; this preference is not a requirement and does not alter the coordinator recommendation. It is a planning choice, not a formal decision-log entry or tool selection. Nuitka's license/runtime-exception review and acceptable compiler route remain open. The tool licensing evidence for PyInstaller includes an explicit bootloader exception, which is relevant to the D167 proprietary-derivative goal (whether it satisfies that goal is for legal review); it does not settle all tool or output component obligations. Apache-2.0 runtime hooks, 3.14 support since 6.15.0, and no application compiler requirement fit the scope. PyInstaller documents `PYTHONHASHSEED` and `SOURCE_DATE_EPOCH` reproducibility controls, although D166 does not require bit-identical rebuilds. Relative package directories, the onnxruntime collection hook and documented hook helper (see PyInstaller notes) provide useful controls for the separate DLL-layout investigation. The earlier repository smoke test covered only a minimal Windows PyInstaller one-file blake3 build, not this bundle or installer.

Inno Setup supplies an EXE installer, per-user or elevated installation modes, Pascal scripting for registry detection, HTTPS download and optional SHA-256 verification, plus SignTool capabilities for #141. WiX is a viable MSI/Burn alternative but has a fee regime whose applicability the maintainer must decide. NSIS remains viable, but fewer relevant capabilities were verified.

Risks and unknowns tied to the evidence:

- PyInstaller's own GPL-2.0-or-later license and the precise scope of exception-bearing output need review; the exception does not apply to every component in the output and whether it satisfies the D167 proprietary-derivative goal is for legal review.
- PyInstaller source suggests its default analysis omits CPython VC14 DLLs but not NumPy's renamed `msvcp140-<hash>.dll`; exact collection in this bundle remains UNVERIFIED.
- No sherpa hook was found, and by-name DLL resolution in a frozen layout is UNVERIFIED.
- PyInstaller's Windows Authenticode integration was not found; signing is external post-build work (inference), under #141.
- Inno Setup component notices in its stub are UNVERIFIED; its order page's commercial-license request needs a maintainer disposition.
- AV false-positive reputation remains UNVERIFIED; PyInstaller pages searched do not discuss it. Installer reproducibility and exact runner/version acquisition remain open.
- The installer cannot pin a SHA-256 for a floating “latest” permalink. Microsoft documents the permalink as a current v14 package URL, but its version changes; `RequiredSHA256OfFile` therefore cannot be fixed to one hash for that floating URL. Options are to check Authenticode signer/publisher and file version, or use a specific-version URL if available; specific-version URL availability is UNVERIFIED.

Would change the recommendation if maintainers reject the PyInstaller exception model (cx_Freeze alternative after stub review), require MSI (WiX after fee review), require compiled output (Nuitka only with an acceptable compiler route and rights), or choose a different Python runtime / prerequisite approach.

## Python runtime to bundle (task 3)

| Candidate | Provenance / builder | Authenticity artifacts published | License notices shipped | `vcruntime140` treatment | Relocatability / freezer fit |
| --- | --- | --- | --- | --- | --- |
| python.org installer / embeddable | First-party CPython Windows builds | Release page lists per-file SHA-256, Sigstore and SPDX SBOM | CPython layout adds `LICENSE.txt`; third-party notice contents UNVERIFIED | Layout source finds `vcruntime*.dll` from Visual Studio redistributable directory; published ZIP contents not inspected, so inclusion UNVERIFIED | Embeddable ZIP documented for embedding; default isolated `._pth`; no freezer test |
| python.org install manager | python.org provides manager and release manifest | Manifest available; exact authenticity verification process not established here | Runtime-specific notices UNVERIFIED | UNVERIFIED | Manager-focused install flow; freezer fit not tested |
| python-build-standalone (uv-managed) | Astral-maintained portable builds | No signing/attestation artifacts found on pages read (UNVERIFIED) | Archive license texts and distribution JSON licensing metadata documented | Windows 3.14 CRT feature value and DLL inclusion not inspected (UNVERIFIED) | Portable distributions; expected fit with uv-managed workflow, but uv interpreter's PBS provenance was not fetched and must be confirmed |
| nuget.org Python package | Python docs describe reduced-size environment for CI/build systems | UNVERIFIED | UNVERIFIED | UNVERIFIED | Build-system oriented; freezer fit not tested |
| ActivePython, Anaconda, Enthought, WinPython | Alternative bundles listed by Python docs | UNVERIFIED | UNVERIFIED | UNVERIFIED | Not shortlisted; not researched individually |

### Pros and cons by runtime source

**python.org**
- **Pros:** First-party; release page publishes per-file SHA-256, Sigstore and SPDX SBOM; embeddable ZIP documented for embedding; supports Windows 10+; CPython layout adds `LICENSE.txt`.
- **Cons:** Windows binary Authenticode status UNVERIFIED; ZIP/installer contents and third-party notices not inspected; full installer marked deprecated in favor of install manager; source layout gets `vcruntime*.dll` from a Visual Studio redistributable directory; switching from the current uv-managed interpreter is a workflow change (uv's expected PBS provenance UNVERIFIED); the runner image README lists cached Python 3.14.10 with origin UNVERIFIED, not 3.14.11.

**python-build-standalone**
- **Pros:** Expected to match uv-managed workflow; Astral-maintained; frequent releases, with tag 20261208 carrying 3.14.11; archives carry license texts. PBS documentation reports avoiding GPL-3 components (including by using `libedit` instead of readline and disabling `_gdbm`); this is the documentation's statement, not an independent component audit.
- **Cons:** No signing/attestation found on pages read; CRT linkage and `vcruntime140.dll` inclusion not inspected; third-party CPython build rather than PSF build; longer provenance chain is an inference.

**nuget.org Python package**
- **Pros:** Small and CI-oriented.
- **Cons:** Python docs describe it for CI/build systems, not distribution; authenticity and notices UNVERIFIED.

**Alternative bundles (ActivePython, Anaconda, Enthought, WinPython)**
- **Pros:** Alternative distributions are listed in Python's documentation.
- **Cons:** Python docs say they may not include the latest versions and are not maintained or supported by the core Python team; individual bundle facts not researched.

### Choosing between runtime sources

- Choose python.org if first-party provenance, published file hashes/Sigstore/SBOM links and the documented embeddable package outweigh the CI workflow change and open binary-content questions.
- Choose PBS if preserving the uv-managed workflow is more important, after confirming CRT metadata, runtime contents and artifact authenticity.
- Choose NuGet for a CI/build-system role, not as the recommended end-user distribution runtime based on the pages reviewed.
- Consider an alternative bundle only after individually reviewing version currency, notices and distribution fit.

Recommendation (for the maintainer to decide): python.org CPython 3.14.x (release-page evidence was read for 3.14.10; 3.14.11's page was not separately examined for files) Windows x64 as the interpreter used to build and collected into the freeze. Reasons: first-party source; release-page SHA-256, Sigstore and SBOM links; `LICENSE.txt` in CPython's layout source; and an embeddable package explicitly documented for embedding. This is a runtime-source recommendation, not a patch-pin change. The build interpreter is what PyInstaller bundles, so the choice is also a CI/development-workflow decision. CI would need to obtain python.org CPython instead of, or in addition to, the uv-managed interpreter; this was not tested.

Open items: published embeddable ZIP contents and third-party notices are UNVERIFIED; whether `python314.dll` imports `vcruntime140.dll` is UNVERIFIED; the release page's mention of compromised eMudhra intermediate CA keys does not establish Windows Authenticode status or relevance; python-build-standalone's CRT linkage and signatures are UNVERIFIED; uv's managed interpreter being PBS is an expectation to confirm. The separate patch pin is 3.14.10 in `.python-version`; python.org listed 3.14.11 current on 2026-12-10. Change only deliberately.

## VC++ prerequisite flow (task 4)

### Facts from Microsoft

Microsoft Learn says a redistributable at least as recent as the build tools must be installed and its architecture must match the app. It recommends the latest available v14 Redistributable. The v14 line covers VS 2017, 2019, 2022 and 2026 build tools and is binary-compatible back to 2015; VS 2015 support ended 2025-10-15. The x64 package contains x64 and ARM64 binaries.

Microsoft recommends the Redistributable package as a prerequisite because it installs/registers libraries and enables automatic updates. Microsoft Learn's redistribution page says distribution of the Redistributable package, merge modules and individual binaries “is limited to licensed Visual Studio users and is subject to Microsoft Software License Terms.” Maintainer's stated no-shipping approach avoids relying on that grant. The Redistributable and Runtime license document was re-read on 2026-12-10; its text is silent on install-time downloads, and whether automated downloading from Microsoft's URL for installation is permitted remains for legal review (not a legal conclusion). The earlier coordinator reading is recorded in the [evidence record](speech-runtime-provenance-evidence.md#maintainer-stated-release-scope-and-vc-redistribution-terms-2026-12-10).

### Detection

Proposed detection uses the installed runtime registry data and version: `Installed` / `Version` at or above the proposed floor. Microsoft's page names `HKLM\SOFTWARE\Wow6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\{x86|x64|arm64}` and values `Version`, `Major`, `Minor`, `Bld`, `Rbld`. For a 64-bit view, `HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64` follows the documented pattern; this path is an inference. Reading the correct 64-bit registry view from an installer process needs a test.

### Obtaining the redistributable

1. **Bundle it:** not chosen. Microsoft's page states distribution is limited to licensed Visual Studio users (see Facts from Microsoft); the maintainer stated in 2026-12-10 chat that they held no such license, a historical self-report that is not independently verified or a statement of current status. This record does not rely on that grant.
2. **Download from Microsoft at install time:** proposed. Use `https://aka.ms/vc14/vc_redist.x64.exe`, which Microsoft documents as a floating permalink. Inno Setup supports HTTPS download and optional SHA-256, but a fixed hash cannot be pinned to a changing “latest” target.
3. **Instruct the user:** fallback when download is unavailable or verification/install fails; offer the Microsoft download page and retry.

### Running it and exit codes

Microsoft documents `/install`, `/passive`, `/quiet`, `/norestart`, `/log`; an unelevated caller requires a UAC prompt. Proposed command is `/install /quiet /norestart /log <path>` (or `/passive` to show progress). The Microsoft pages read do not document specific `vc_redist.x64.exe` exit codes. The installer codes 0, 3010, 1641 and 1638 treatment below is a proposed expectation to verify; that the redistributable's installer returns these exact codes is UNVERIFIED.

Treat 0, 3010, and 1641 only as candidate installer outcome signals, not proof that the required runtime is installed: re-detect the installed runtime against the release floor once established and verified before declaring success. 3010 and 1641 may indicate restart-related outcomes; do not infer successful installation without re-detection. Treat 1638 as an indication that another version is already installed, not necessarily a newer one; re-detect against the floor. Applicability of these exit codes to this redistributable is UNVERIFIED. Any outcome that does not pass re-detection remains a failure path. Log exit code and log path. Microsoft's troubleshooting page lists codes including 5, 32, 1603, 1620, 1714, 0x80091007 and 0x80070654.

### Failure and offline handling

The "Continue without running a redistributable" behavior below is the coordinator's fail-closed interpretation of the maintainer's recorded “Continue anyway” response, not an additional user quote or instruction.

| Situation | Behavior | User message intent |
| --- | --- | --- |
| Runtime already meets floor | Continue | Explain prerequisite found |
| Download unavailable/offline | Offer Retry, Continue without running a redistributable, manual instructions/open Microsoft download page, or cancel | Warn runtime may be missing and is needed before app can start |
| User cancels elevation prompt | Offer Retry or Continue without running the redistributable; this is the stated Retry/Continue choice for elevation cancellation | Warn runtime may be missing and is needed before app can start |
| Signature trust, intended Microsoft signer, or verification cannot be established | Do not run file; offer Retry or Continue without running the redistributable, manual instructions/open Microsoft download page, or cancel | Explain file could not be verified and the prerequisite may remain missing |
| Installer fails or returns unexpected code | Re-detect and log; if still below floor, retain failure path. Retry/Continue behavior for installer execution failure is not specified by the maintainer's stated choice. | Include exit code and log path; explain prerequisite was not installed |
| Restart required | Ask the user to restart at the end of installation. Do not imply re-detection is possible before reboot; confirm the installed floor by re-detection after restart before declaring prerequisite success. If re-detection cannot be performed, status remains unconfirmed. | Explain restart is needed and prerequisite success remains subject to re-detection |

### Verification of downloaded file

The floating aka.ms URL means a fixed SHA-256 cannot be pinned for “latest.” Microsoft Learn pages read document no version-specific URL for the v14 x64 redistributable; community-posted URL patterns exist but were not fetched or relied on, so specific-version URL availability is UNVERIFIED. Inno's documented download function can enforce a supplied hash, but that is useful only when the expected artifact is fixed. Source reading found that Inno scripts can call Windows DLLs ([Inno script DLL documentation](https://jrsoftware.org/ishelp/topic_scriptdll.htm)); this is a capability observation, not a tested implementation. The [WinVerifyTrust API](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust) validates trust, but intended signer identity must be checked separately. Inno's [ISSig support](https://jrsoftware.org/files/is6.5-whatsnew.htm) is separate from Authenticode and is not evidence that the downloaded executable has the intended Microsoft Authenticode signer. No downloaded redistributable should be executed unless verification establishes both a trusted signature and the intended Microsoft signer under a defined policy; if that cannot be established, or verification fails, fail closed and do not execute it. The exact authorized signer identity/policy for the actual x64 package is UNVERIFIED; a generic substring match such as “Microsoft” is insufficient, and certificate rotation must be addressed by the policy without assuming a particular signer identity. A file-version check is a proposed check only and remains UNVERIFIED; this record does not establish that installer file version equals registry `Version` or a runtime DLL version. Retry, Continue, manual instructions, and cancel must preserve the verification requirement: Continue proceeds without running the redistributable. Retry/Continue is the maintainer's stated choice for download failure and elevation cancellation; this does not establish a Retry/Continue choice for redistributable execution failure. Secure check-to-use behavior, signer policy, and exact Inno integration remain UNVERIFIED. `GetVersionNumbers` reads file version numbers. `RegQueryDWordValue` takes a root key, but using the 64-bit registry view requires 64-bit install mode; that behavior is UNVERIFIED. `ShellExec` runs using Setup's credentials and accepts a `Verb`; whether its elevation behavior can safely launch the redistributable from non-elevated Setup is UNVERIFIED. Do not treat TLS alone as binary identity evidence.

### Launch-time safeguard options

Options: (1) a small pre-check launcher that reports the prerequisite state; (2) rely on the Windows loader error if `VCRUNTIME140.dll` is missing. That a loader error occurs before Python code runs is an inference; exact dialog wording was not fetched. A dedicated launcher adds another binary and review scope. Decide after task 1 and runtime tests; no launch safeguard is selected.

### Minimum version proposal

Proposed engineering floor to test: registry version tentatively corresponding to NumPy's vendored `msvcp140` (signature per U12) FileVersion 14.40.33810.0, because NumPy's renamed DLL and ONNX Runtime 1.32.0's imports (the sherpa-core 1.28.2 build imports no VC runtime DLL per the evidence record) establish a relevant runtime dependency. This is not an established required minimum or Microsoft's guidance; python.org's required floor was not established. Mapping this DLL FileVersion to registry `Version`, and the bundle's actual minimum including the compiler build, are UNVERIFIED. Validate on a clean Windows machine and have the maintainer decide the release floor.

### Open DLL question: NumPy renamed `msvcp140-<hash>.dll`

| Option | Evidence still needed | For legal review |
| --- | --- | --- |
| Keep the wheel's renamed DLL unchanged (maintainer's planning choice: record and keep in legal-review queue; do not alter wheel; not an approved licensing exception; U10/U13 remain open) | If PyInstaller is used, source reading indicates its renamed basename does not match PyInstaller's VC14 exclusions and would be collected if NumPy's `numpy.libs` directory is collected; confirm actual frozen layout | Whether redistribution grant covers this signed DLL under a new filename; do not rely on Visual Studio grant |
| Omit it | NumPy `.pyd` imports the mangled filename; omission is expected to break NumPy unless build differs | Whether any alternative arrangement changes rights analysis |
| Use another NumPy build | Would change locked dependency and is outside this pass | Review exact alternative artifact and rights |
| Ask Microsoft for a statement | No contact authorized in this task | Maintainer authorization required before contact |

NumPy's public Windows repair script invokes delvewheel (source observation: the NumPy pyproject and `repair_windows.sh` rows in Sources); whether the locked 2.5.5 wheel was built that way is UNVERIFIED (see U10). delvewheel's README says it vendors external DLLs into a `.libs` directory and name-mangles them by default. The [U12 signature check](speech-runtime-provenance-evidence.md#u12-authenticode-signature-check-2026-12-10-utc) reports a Valid Microsoft Authenticode signature for the renamed file (content verifies; the file name is not covered). The evidence record observes the renamed DLL still imports `VCRUNTIME140.dll` and `VCRUNTIME140_1.dll`; presence of the renamed file does not settle the separate runtime prerequisite. The reason `vcruntime140.dll` is not vendored is UNVERIFIED.

### Open DLL question: CPython/python.org `vcruntime140.dll`

| Option | Evidence still needed | For legal review |
| --- | --- | --- |
| Bundle the interpreter's `vcruntime140*.dll` copies | Published embeddable ZIP/installer contents not inspected; default PyInstaller dependency analysis excludes the VC14 basenames (source reading), so bundling these copies would need an explicit include; confirm on the exact build | Whether CPython's runtime copy may be redistributed; python.org docs read are silent |
| Omit from freeze and rely on installed VC++ prerequisite | If PyInstaller is used, source reading indicates VC14 basenames are excluded; confirm collection and startup in that frozen build (not performed) | Confirm exact runtime acquisition/redistribution flow |
| Both interpreter copy and prerequisite | Establish actual versions and loader choice; risk of two versions is an inference | Resolve rights for bundled copy |

The CPython source layout locates runtime DLLs under a Visual Studio redistributable directory and places `vcruntime*.dll` in its layout (source observation). This does not establish published ZIP contents or redistribution rights.

### Pros and cons of the prerequisite approaches

- **Bundle the redistributable (not chosen):** No separate download logic; Microsoft Learn limits redistribution to licensed Visual Studio users and the maintainer stated in 2026-12-10 chat that they held no such license (historical, unverified self-report; not a statement of current status); servicing burden remains.
- **Download from Microsoft at install time (proposed):** Matches Microsoft's recommended prerequisite model and automatic servicing; avoids Muteinous redistributing the package, keeps installer smaller, obtains current v14. Needs network, floating permalink cannot be hash-pinned, requires elevation and installer logic; permission for automated download is for legal review.
- **Instruct the user only:** Simplest and no automated acquisition; worse first-run experience, user must act before app starts, and support burden (inference).
- **App-local runtime DLLs (not recommended by Microsoft):** Microsoft says “For servicing reasons, we don't recommend that you use this installation location”; redistribution question remains the same as bundling individual runtime DLLs.

**Detection methods.** Microsoft documents registry detection and version values, so that is the proposed method, with the correct 64-bit view still to test. Checking the file version of a system `vcruntime140.dll` is an alternative, not documented by Microsoft in the pages read and may miss side-by-side copies (inference).

### Choosing between them

- Choose the install-time Microsoft download if the maintainer accepts its unresolved legal-review question and the user may have network access or use the instruct-and-retry fallback.
- Choose instruct-only if automated acquisition is not acceptable; explain clearly that the app will not start until the prerequisite is installed.
- Do not choose bundling without a rights basis that does not rely on the Visual Studio license the maintainer stated in 2026-12-10 chat they did not hold (historical, unverified self-report; current status not established).
- Do not choose app-local DLLs over the system prerequisite; Microsoft advises against that location for servicing reasons.
- Prefer registry/version detection because Microsoft documents it; test the 64-bit registry view before implementation.

### Proposed installer flow

1. Check the 64-bit VC++ registry view and compare installed version with the proposed floor.
2. If sufficient, continue.
3. If absent/older and online, download the x64 package from Microsoft's permalink.
4. Before launch, verify a trusted Authenticode signature and the intended Microsoft signer under the defined signer policy; if trust or signer identity cannot be established, or verification fails, fail closed and do not launch. The exact authorized signer identity/policy for the actual x64 package is UNVERIFIED; a generic “Microsoft” substring is insufficient, and certificate-rotation handling is not established. A file-version check is a proposed additional check only and is UNVERIFIED; do not assume installer file version equals registry `Version` or runtime DLL version. Exact Inno integration and secure check-to-use behavior are UNVERIFIED. Only after signature and signer checks pass, launch elevated with `/install /quiet /norestart /log` (child elevation from a non-elevated installer UNVERIFIED; see open items).
5. Treat 0, 3010, and 1641 only as candidate outcome signals; 1638 means another version is already installed, not necessarily newer. Re-detect against the release floor once established and verified, and declare success only if that floor is met. Exit-code applicability is UNVERIFIED.
6. On download or verification failure, do not execute the downloaded file. Offer Retry, Continue without running the redistributable, manual instructions/open Microsoft download page, or cancel; warn that the prerequisite may remain missing. Retry/Continue is also the stated choice when the user cancels the elevation prompt. This choice does not specify Retry/Continue behavior after redistributable execution failure.
7. Record detection result, installer result and exact log path for release evidence.

## Effects on tasks 1, 5 and 7

- **Task 1 — frozen DLL layout:** If PyInstaller is used, its source preserves site-packages-relative directories, implying `sherpa_onnx\lib\onnxruntime.dll` and `onnxruntime\capi\onnxruntime.dll` occupy distinct subdirectories. Its default exclusions imply CPython VC14 DLLs are omitted while the renamed NumPy `msvcp140` can still be collected with `numpy.libs`; these are source-based expectations, not build results. The hooks-contrib ONNX Runtime hook collects `capi\onnxruntime.dll`, so omission requires an explicit exclusion. If the maintainer proceeds with the current Nuitka planning choice, verify DLL placement and `onnxruntime.dll` by-name resolution in that exact Nuitka build; its DLL handling and VC++ runtime behavior are UNVERIFIED. Any frozen-layout test requires maintainer authorization.
- **Task 5 — notices:** If PyInstaller is selected, assess its bootloader exception and Apache-2.0 hooks; if Nuitka is selected, review its AGPL-3.0 terms and the limited Runtime Library Exception for the exact output. For either path, assess Inno Setup copyright notice retention in the setup stub, Python runtime `LICENSE.txt` and third-party notices, and delvewheel-vendored DLL notices. PyInstaller's default behavior suggests the CPython VC14 DLLs may be omitted but NumPy's renamed file may remain; confirm only if that freezer is used. For Nuitka, establish and review the exact compiler/toolchain and plugin versions and the notices/components in its actual output. Open notice items that apply regardless of tool choice: U5 (sherpa-core ORT 1.28.2 notices; development-use only and distribution blocked until resolved), U7 (compiled-in sherpa component notices), U9 (missing flatbuffers/sherpa-onnx-core license texts, blake3 crate notices) and U14 (MPL-2.0 components in the ORT notices); see [the register](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions). These are open obligations, not an admission or distribution conclusion; exact obligations remain for legal review.
- **Task 7 — release-time record:** record the exact selected freezer, installer, interpreter, compiler/toolchain and plugin versions and SHA-256 values, installer hash, VC++ floor and detection outcome, final-bundle notice record, and maintainer decisions. If PyInstaller is selected, include its and hooks-contrib's versions; if Nuitka is selected, include Nuitka, compiler/toolchain and plugin versions. Signing is tracked in [#141](https://github.com/heaje/muteinous/issues/141).

## Recorded maintainer planning choices and proposed defaults

| Question | Options | Proposed default | Reason | Why (pros/cons in brief) |
| --- | --- | --- | --- | --- |
| Freezer | PyInstaller, Nuitka, cx_Freeze, Briefcase | Coordinator recommendation: PyInstaller onedir; maintainer's Nuitka planning choice, for a separate compiled-output preference | PyInstaller's 3.14 support, bootloader exception, DLL directory control and no compiler support the coordinator recommendation; Nuitka's compiler route and rights remain to be verified | See freezer pros/cons above and [maintainer planning choices](#maintainer-planning-choices-2026-12-10-discussion) |
| Installer builder | Inno Setup, NSIS, WiX | Coordinator recommendation: Inno Setup 7; maintainer's current Inno Setup planning choice | EXE, download/hash capability, signing capability, per-user/admin modes | See installer-builder pros/cons above and [maintainer planning choices](#maintainer-planning-choices-2026-12-10-discussion); D166 selects standalone Windows installer packaging to be added when the desktop app exists, not a builder |
| EXE vs MSI | EXE or MSI | Maintainer planning choice: EXE, no MSI | Simpler standalone installer path; MSI not required by stated scope | EXE permits scriptable prerequisite logic without Windows Installer servicing/rollback/enterprise-deployment features (inference); MSI provides those managed-install characteristics (inference) but Briefcase/cx_Freeze/WiX default to or provide MSI tooling and Burn remote payloads need pinned hashes |
| Per-user vs per-machine | Per-user or per-machine | Maintainer planning default: per-machine; per-user override remains unresolved | Per-user app install/updates avoid UAC (`PrivilegesRequired=lowest`); per-machine is the stated planning default, not a finalized installer setting. Child elevation and override behavior remain UNVERIFIED. | Per-user app install/updates avoid UAC (`PrivilegesRequired=lowest`); missing runtime still needs elevation/UAC. Per-machine permits one elevation for both (inference), but uses app-wide elevation and Program Files location; see [maintainer planning choices](#maintainer-planning-choices-2026-12-10-discussion) |
| Python interpreter source | python.org, PBS, NuGet, alternative bundles | python.org CPython 3.14.x x64 | First-party source and release-page authenticity artifacts | See runtime-source pros/cons above |
| Redistributable download or instruction only | Download, bundle, instruct | Coordinator recommendation and maintainer planning choice: option A, download at install time; instruct fallback | Matches stated no-shipping scope and Microsoft prerequisite guidance; automated-download terms remain for legal review | See prerequisite-approach pros/cons above and [maintainer planning choices](#maintainer-planning-choices-2026-12-10-discussion) |
| NumPy renamed `msvcp140` | Keep, omit, alternative wheel, seek statement | Maintainer planning choice: ship the wheel copy unchanged, as an unreviewed exception; record in legal-review queue | Current locked wheel imports the mangled name; rights remain open | Preserve locked wheel pending evidence and legal review |
| Inno Setup commercial-license request | Treat as applicable or not; purchase or do not purchase | Maintainer decides applicability; record decision; no purchase without maintainer instruction | Order page request does not determine Muteinous status | No conclusion on applicability |
| `.python-version` patch | Keep 3.14.10 or deliberately bump to 3.14.11 | Separate deliberate maintainer action | 3.14.11 observed current; patch pin is an explicit repository workflow choice. Tracked in [#145](https://github.com/heaje/muteinous/issues/145). | Patch changes remain a deliberate action |

EXE vs MSI pros/cons:
- **EXE:** Simple standalone path and scriptable prerequisite logic; lacks Windows Installer servicing, rollback and enterprise-deployment features (inference).
- **MSI:** Windows Installer servicing and managed deployment (inference); Briefcase/cx_Freeze/WiX default to or provide MSI tooling, and Burn remote payloads require pinned metadata/hash.

Per-user vs per-machine pros/cons:
- **Per-user:** App install and updates need no UAC with Inno `PrivilegesRequired=lowest`; a missing runtime still requires elevation/UAC (Microsoft says a UAC prompt is needed unless already elevated), and child elevation from non-elevated Setup is UNVERIFIED.
- **Per-machine:** One elevation can cover app and prerequisite (inference), simplifying the prerequisite step; app-wide elevation and a Program Files location are trade-offs.

### Microsoft licence terms read (2026-12-10)

**VC++ v14 Redistributable and Runtime licence** (last updated October 1, 2025; [DOCX](https://visualstudio.microsoft.com/wp-content/uploads/2026/07/Visual-C-V14-License-Redistributable_and_Runtime_ENU-2-1.docx)). Installation: “You may install and use any number of copies of the software.” Scope: may not “share, publish, rent, lease, or otherwise distribute the software or any of its code” and may not “provide the software as a stand-alone offering or combined with any of your applications for others to use, or transfer the software or these license terms to any third party”; may not remove, minimize, block or modify Microsoft notices; may not work around technical limitations. The text does not mention install-time download, app-local deployment, or extraction of files. This is not a legal conclusion.

**Visual Studio 2026 Community licence** (full DOCX re-read on 2026-12-10: [licence](https://visualstudio.microsoft.com/wp-content/uploads/2026/07/Visual_Studio_2026-License-Community_ENU-2-1.docx)). Individual License: “If you are an individual working on your own applications, either to sell or for any other purpose, you may use the software to develop and test those applications.” Organizations: any number of users for OSI-approved open-source projects, extensions, drivers, classroom/academic research, certain SQL projects; otherwise up to 5 users if not an enterprise (an enterprise has more than 250 PCs or users or more than one million US dollars annual revenue, including affiliates); enterprises may not use it except for those listed uses. Distributable Code: “You may copy and distribute the object code form of code listed on the Distributable List located at https://aka.ms/vs/18/redistribution.” Distribution requirements for any Distributable Code: add “significant primary functionality” to it in your applications; require distributors and external end users to agree to terms that protect the Distributable Code at least as much as these licence terms; and “indemnify, defend, and hold harmless Microsoft from any claims, including attorneys' fees, related to the distribution or use of your applications, except to the extent that any claim is based solely on the Distributable Code”. Restrictions: no distribution of unreleased/preview components; no use of Microsoft trademarks in application names or to suggest endorsement; no modifying or distributing source of Distributable Code so that it becomes subject to a copyleft-style “Excluded License”. Build Devices clause: files may be installed on build devices that are owned by you, hosted on Microsoft Azure for you, or under day-to-day management of an Authorized Outsourcer and dedicated solely to your use, solely to compile, build and verify applications developed with the software. Whether CI runners qualify is not established here.

**Visual Studio Redistribution page** (Microsoft Learn, updated 2025-11-11; [page](https://aka.ms/VisualStudioRedistTxt), resolving to https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution). Under “Visual C++ Runtime Files”, with a validly licensed copy you may copy and distribute unmodified the listed merge modules “as a part of the installation package of your program” and “any of the files within” `[VisualStudioFolder]\VC\redist` and its subfolders unmodified; the page states distribution of the redistributable package, merge modules and individual binaries obtained from the download pages “is limited to licensed Visual Studio users and is subject to its license terms”. Preview/pre-release components are not licensed for redistribution.

**Visual Studio Community page** ([usage summary](https://visualstudio.microsoft.com/vs/community/)): individual developers create free or paid apps; organization rules are as described above.

**Inference:** NumPy's renamed file is not the unmodified file named on the Distributable List, so those grants do not clearly cover it. The maintainer's planning choice is to ship it unchanged as an unreviewed exception; this is not a formal licensing exception approval.

**Option A:** download Microsoft's redistributable installer from Microsoft during installation and run it, with explicit failure paths; this is the maintainer's stated planning choice and coordinator recommendation, subject to legal review.

**Option D:** bundle the unmodified redistributable installer from a licensed Visual Studio install in the installer and run it silently. It can be fixed/hash-pinned and works offline, subject to the three distribution requirements above. The maintainer briefly considered and declined it.

### Redistributable hash availability (2026-12-10)

The Microsoft Learn page [Latest Supported Visual C++ Redistributable Downloads](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) (updated 2026-08-04) lists the permalinks `https://aka.ms/vc14/vc_redist.x64.exe` and the corresponding architecture links. It says the v14 version number “isn't listed” because the package is updated frequently, advises readers to check the downloaded file's version in File Explorer, and publishes no hash.

The public [`microsoft/winget-pkgs` manifest](https://github.com/microsoft/winget-pkgs/tree/master/manifests/m/Microsoft/VCRedist/2015%2B/x64), specifically `14.52.37029.0/Microsoft.VCRedist.2015+.x64.installer.yaml` read via raw.githubusercontent.com, is community-maintained, not a Microsoft statement. Its header says it was created with a community tool, “YamlCreate.ps1 Dumplings Mod”. For version 14.52.37029.0 (ReleaseDate 2026-11-06), it lists `InstallerUrl: https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe` and `InstallerSha256: 9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9` (the hash also appears in the URL path); `InstallerType: burn`, `Scope: machine`, `InstallerSuccessCodes: 3010`, `ElevationRequirement: elevatesSelf`. Versions listed in the directory when read: 14.44.35208.0, 14.44.35211.0, 14.50.35719.0, 14.51.36231.0, 14.51.36247.0, 14.52.37029.0.

**Inference:** a pinned approach (versioned URL + SHA-256 + signature check, with the hash cross-checked at release time) is possible. The pin must be refreshed per release; the release-time download is a binary acquisition needing separate maintainer authorization; whether Microsoft keeps old versioned URLs is UNVERIFIED; whether a pinned older installer does not lower a newer installed runtime is UNVERIFIED.

The manifest's `elevatesSelf` and 3010 are community-sourced indications, not Microsoft documentation, and do not close the elevation/exit-code UNVERIFIED items.

## Open items and unverified claims

- PyInstaller's actual frozen-build behavior for `vcruntime140*.dll` exclusion and renamed NumPy `msvcp140-<hash>.dll` collection; verify both on the real bundle.
- PyInstaller frozen DLL resolution for sherpa's by-name `onnxruntime.dll`, and explicit exclusion behavior for the onnxruntime wheel copy.
- PyInstaller funding/bus factor and AV false-positive reputation (UNVERIFIED; pages searched do not discuss these topics); completeness of signing documentation search remains UNVERIFIED.
- Nuitka reproducibility report guarantees, DLL placement and VC++ runtime handling for this bundle, signing completeness, zig route, Visual Studio Build Tools terms, and exact compiler/toolchain and plugin versions; commercial edition terms.
- cx_Freeze launcher/base license application, DLL collision behavior, reproducibility, signing and funding/bus factor.
- Briefcase stub license, WiX version/dependency resolution, DLL behavior and reproducibility.
- Not-shortlisted tool capabilities; these were not researched in this pass.
- Inno embedded component licenses, CI acquisition of Inno 7 and AV reputation; Inno reproducibility is partly documented by `notimestamp`, but exact reproducibility remains UNVERIFIED. Inno child-elevation behavior remains UNVERIFIED.
- NSIS download hash verification, plugin license details, installer type and package-manager CI availability (UNVERIFIED); its execution-level and signing hooks are documented, and it is not listed in the runner image README.
- NSIS reproducibility (UNVERIFIED).
- WiX engine license, bundle signing, reproducibility and remote-payload behavior; Burn's required SHA-512 hash is documented, but the floating Microsoft URL cannot be used as-is.
- Python published ZIP contents, third-party notices, Windows binary Authenticode status, `python314.dll` imports, and VC++ runtime floor; python.org install manager authenticity, notices and VC++ handling.
- PBS CRT feature values, DLL inclusion and signing/attestation; whether uv-managed Python is PBS.
- NuGet and alternative runtime authenticity, notices, VC++ handling and freezer fit.
- Whether runtime download through Microsoft's floating URL is permitted by its license; the document is silent on install-time downloads and permission remains for legal review.
- Fixed-version URL for Microsoft's v14 x64 redistributable is not documented on the Learn pages read; community patterns are not relied on (UNVERIFIED).
- 64-bit registry path interpretation and access from a 32-bit installer process.
- Whether `vc_redist.x64.exe` returns the proposed exit codes; version-specific behavior must be tested.
- Inno implementation of Authenticode publisher/file-version checking and 64-bit registry view behavior.
- Elevation behavior for a redistributable child process launched by a non-elevated Inno installer.
- PyInstaller build reproducibility on this bundle; documented knobs are untested here.
- Whether the released WiX CLI needs Visual Studio.
- Origin of the runner image's cached Python 3.14.10.
- Whether the locked NumPy 2.5.5 wheel was built with delvewheel and why `vcruntime140.dll` is not vendored.
- Launch-time missing-runtime dialog behavior and safeguard choice.
- Proposed VC++ minimum version and CPython runtime requirement.
- Mapping NumPy's vendored `msvcp140` FileVersion 14.40.33810.0 to registry `Version`, and the bundle's actual minimum runtime including its compiler build (UNVERIFIED).
- Establishing and verifying the release floor before using it to declare that runtime installation succeeded.
- Exact authorized Authenticode signer identity/policy for the actual x64 redistributable and handling of signer-certificate rotation (UNVERIFIED).
- Rights to redistribute NumPy's renamed Microsoft DLL and CPython's runtime DLL; exact frozen collection/omission behavior.
- U5, U7, U9 and U14 are carried from the evidence record, unchanged by this research.
- NSIS hash verification for downloaded files; WiX engine license and bundle signing; Inno 7 CI acquisition.
- All exact-bundle conclusions, including tasks 1, 5 and 7.
- Nuitka AGPL and runtime-exception review for a free and open-source release (UNVERIFIED).
- Nuitka compiler route (MSVC under Community/Build Tools terms vs zig), exact selected compiler/toolchain and plugin versions, and whether CI runners qualify as build devices (UNVERIFIED).
- Nuitka behavior on this bundle: DLL placement, `onnxruntime.dll` resolution and VC++ runtime handling (UNVERIFIED).
- Nuitka compatibility with the python.org 3.14 Windows build (UNVERIFIED).
- Whether Inno's privilege-override allows install-time per-user/per-machine choice as described (UNVERIFIED).
- Whether Community distribution conditions (indemnity, pass-through terms) are acceptable to the maintainer, only if option D is reconsidered (UNVERIFIED).
- Longevity of versioned redistributable URLs (UNVERIFIED).
- Whether a pinned older installer avoids lowering a newer installed runtime (UNVERIFIED).
- Secure check-to-use behavior, signer policy, and exact Inno Setup integration for trusted Authenticode signature and intended Microsoft signer verification (UNVERIFIED).
- The Winget manifest is community-maintained and is not a Microsoft statement; its elevation and success-code fields do not establish Microsoft behavior (UNVERIFIED).

## Sources

The listed public pages were requested/read 2026-12-10 UTC. The two listed licence DOCX files were downloaded for text-only reading; no executable or installer URL was fetched. Page observations are snapshots; where stated above, behavior or applicability remains UNVERIFIED.

| URL | Page/request date (UTC) | Used for |
| --- | --- | --- |
| [PyInstaller PyPI JSON](https://pypi.org/pypi/pyinstaller/json) | 2026-12-10 | Version, dates, classifiers, license |
| [PyInstaller changelog](https://pyinstaller.org/en/stable/CHANGES.html) | 2026-12-10 | Python 3.14 support, bootloader notes |
| [PyInstaller license](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/COPYING.txt) | 2026-12-10 | GPL and bootloader exception; component licenses |
| [PyInstaller usage](https://pyinstaller.org/en/stable/usage.html) | 2026-12-10 | Onedir default, collection and signing documentation |
| [PyInstaller feature notes](https://pyinstaller.org/en/stable/feature-notes.html) | 2026-12-10 | Signing integration scope |
| [PyInstaller operating mode](https://pyinstaller.org/en/stable/operating-mode.html) | 2026-12-10 | Antivirus/code-signing page-text search |
| [PyInstaller when things go wrong](https://pyinstaller.org/en/stable/when-things-go-wrong.html) | 2026-12-10 | Antivirus/code-signing page-text search |
| [PyInstaller common issues](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html) | 2026-12-10 | Antivirus/code-signing page-text search |
| [PyInstaller advanced topics](https://pyinstaller.org/en/stable/advanced-topics.html) | 2026-12-10 | Reproducible-build controls |
| [PyInstaller hooks documentation](https://pyinstaller.org/en/stable/hooks.html) | 2026-12-10 | `collect_delvewheel_libs_directory` helper |
| [`hook-numpy.py`](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/hooks/hook-numpy.py) | 2026-12-10 | NumPy hook: dynamic libraries and delvewheel note |
| [PyInstaller bindepend source](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/depend/bindepend.py) | 2026-12-10 | Relative binary destination behavior |
| [PyInstaller dylib source](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/depend/dylib.py) | 2026-12-10 | Default DLL exclusion/re-inclusion lists and basename matching |
| [hooks-contrib tree](https://github.com/pyinstaller/pyinstaller-hooks-contrib/tree/master/_pyinstaller_hooks_contrib/stdhooks) | 2026-12-10 | onnxruntime hook observation |
| [Nuitka PyPI JSON](https://pypi.org/pypi/nuitka/json) | 2026-12-10 | Version and license |
| [Nuitka README](https://github.com/Nuitka/Nuitka/blob/main/README.rst) | 2026-12-10 | Python/compiler/DLL/output facts |
| [Nuitka license](https://raw.githubusercontent.com/Nuitka/Nuitka/main/LICENSE.txt) | 2026-12-10 | AGPL terms |
| [Nuitka runtime exception](https://raw.githubusercontent.com/Nuitka/Nuitka/main/LICENSE-RUNTIME.txt) | 2026-12-10 | Runtime exception scope |
| [Nuitka commercial edition](https://nuitka.net/doc/commercial.html) | 2026-12-10 | Commercial edition existence |
| [cx_Freeze PyPI JSON](https://pypi.org/pypi/cx-freeze/json) | 2026-12-10 | Version, classifiers, license |
| [cx_Freeze changelog](https://raw.githubusercontent.com/marcelotduarte/cx_Freeze/main/CHANGELOG.md) | 2026-12-10 | Python 3.14 support, `bdist_msi` support on 3.13/3.14, `freeze-core` package split, release history |
| [cx_Freeze setup script docs](https://cx-freeze.readthedocs.io/en/stable/setup_script.html) | 2026-12-10 | `bdist_msi` and other built-in installer commands; `include-msvcr` options |
| [cx_Freeze license](https://raw.githubusercontent.com/marcelotduarte/cx_Freeze/main/LICENSE.md) | 2026-12-10 | License terms |
| [cx_Freeze FAQ](https://cx-freeze.readthedocs.io/en/stable/faq.html) | 2026-12-10 | VC++ runtime handling |
| [Briefcase PyPI JSON](https://pypi.org/pypi/briefcase/json) | 2026-12-10 | Version and license |
| [Briefcase Windows app docs](https://briefcase.readthedocs.io/en/stable/reference/platforms/windows/app.html) | 2026-12-10 | Windows output, MSI, signing options (`--file-digest`, `--timestamp-url`, `--use-local-machine-stores`) |
| [Briefcase Windows signing docs](https://briefcase.readthedocs.io/en/stable/how-to/code-signing/windows.html) | 2026-12-10 | Certificate store signing capability |
| [Inno Setup download](https://jrsoftware.org/isdl.php) | 2026-12-10 | Recommended version and release date |
| [Inno Setup license](https://jrsoftware.org/files/is/license.txt) | 2026-12-10 | License and notice conditions |
| [Inno Setup order page](https://jrsoftware.org/isorder.php) | 2026-12-10 | Commercial-user license request |
| [Inno privileges docs](https://jrsoftware.org/ishelp/topic_setup_privilegesrequired.htm) | 2026-12-10 | Elevation modes |
| [Inno download function](https://jrsoftware.org/ishelp/topic_isxfunc_downloadtemporaryfile.htm) | 2026-12-10 | HTTPS and optional SHA-256 |
| [Inno SignTool docs](https://jrsoftware.org/ishelp/topic_setup_signtool.htm) | 2026-12-10 | Signing capabilities |
| [Inno ShellExec docs](https://jrsoftware.org/ishelp/topic_isxfunc_shellexec.htm) | 2026-12-10 | Execution credentials and ShellExec verbs |
| [Inno script DLL docs](https://jrsoftware.org/ishelp/topic_scriptdll.htm) | 2026-12-10 | Importing Windows API functions with `external` |
| [WinVerifyTrust API](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust) | 2026-12-10 | Trust validation; signer identity must be checked separately |
| [Inno Setup 6.5 whats-new](https://jrsoftware.org/files/is6.5-whatsnew.htm) | 2026-12-10 | ISSig is separate from Authenticode |
| [Inno GetVersionNumbers docs](https://jrsoftware.org/ishelp/topic_isxfunc_getversionnumbers.htm) | 2026-12-10 | `GetVersionNumbers` reads file version numbers |
| [Inno RegQueryDWordValue docs](https://jrsoftware.org/ishelp/topic_isxfunc_regquerydwordvalue.htm) | 2026-12-10 | `RegQueryDWordValue` takes a root key |
| [Inno Setup 6 whats-new](https://jrsoftware.org/files/is6-whatsnew.htm) | 2026-12-10 | TLS 1.3, `notimestamp`, and commercial-license feature history |
| [Inno Setup 7 whats-new](https://jrsoftware.org/files/is7-whatsnew.htm) | 2026-12-10 | Signing Setup, uninstaller and temporary copies |
| [NSIS download](https://nsis.sourceforge.io/Download) | 2026-12-10 | Release date |
| [NSIS releases](https://sourceforge.net/projects/nsis/files/NSIS%203/) | 2026-12-10 | Release history |
| [NSIS license](https://nsis.sourceforge.io/License) | 2026-12-10 | Core and compression-module licenses |
| [NSIS Chapter 4 docs](https://nsis.sourceforge.io/Docs/Chapter4.html) | 2026-12-10 | `RequestExecutionLevel` choices and default |
| [NSIS Chapter 5 docs](https://nsis.sourceforge.io/Docs/Chapter5.html) | 2026-12-10 | `!finalize` and `!uninstfinalize` hooks |
| [NScurl plugin](https://nsis.sourceforge.io/NScurl_plug-in) | 2026-12-10 | Transport capabilities and listed plugin licenses |
| [inetc plugin](https://nsis.sourceforge.io/Inetc_plug-in) | 2026-12-10 | WinInet download transport |
| [WiX releases API](https://api.github.com/repos/wixtoolset/wix/releases) | 2026-12-10 | Release and MSI asset |
| [WiX repository](https://github.com/wixtoolset/wix) | 2026-12-10 | License, fee notice, build requirements |
| [WiX OSMFEULA](https://raw.githubusercontent.com/wixtoolset/wix/main/OSMFEULA.txt) | 2026-12-10 | Fee threshold and terms |
| [WiX Burn ExePackage docs](https://docs.firegiant.com/wix/schema/wxs/exepackage/) | 2026-12-10 | `DetectCondition`, `DownloadUrl`, `PerMachine`, `Permanent`, exit-code elements |
| [WiX Burn ExePackagePayload docs](https://docs.firegiant.com/wix/schema/wxs/exepackagepayload/) | 2026-12-10 | Required remote payload fields/hash and certificate properties |
| [GitHub Actions Windows 2025 runner image README](https://raw.githubusercontent.com/actions/runner-images/main/images/windows/Windows2025-Readme.md) | 2026-12-10 | Preinstalled Inno Setup, WiX, cached Python 3.14.10 listing and absent NSIS listing |
| [python.org Windows downloads](https://www.python.org/downloads/windows/) | 2026-12-10 | Current CPython patches and Windows files |
| [Python 3.14.10 release](https://www.python.org/downloads/release/python-31410/) | 2026-12-10 | Superseded status, hashes, Sigstore, SBOM, eMudhra intermediate CA statement |
| [Python Windows usage docs](https://docs.python.org/3.14/using/windows.html) | 2026-12-10 | Embeddable, manager, NuGet, alternatives; Windows 10+ support (section 4.5); full installer marked deprecated (section 4.11 heading) |
| [CPython 3.14 layout source](https://raw.githubusercontent.com/python/cpython/3.14/PC/layout/main.py) | 2026-12-10 | Runtime DLL layout and LICENSE.txt |
| [CPython 3.14 pyproject.props](https://raw.githubusercontent.com/python/cpython/3.14/PCbuild/pyproject.props) | 2026-12-10 | Runtime DLL discovery source |
| [python-build-standalone README](https://github.com/astral-sh/python-build-standalone) | 2026-12-10 | Maintainer and distributions |
| [python-build-standalone releases API](https://api.github.com/repos/astral-sh/python-build-standalone/releases) | 2026-12-10 | 3.14.11 release assets |
| [PBS running docs](https://gregoryszorc.com/docs/python-build-standalone/main/running.html) | 2026-12-10 | Platform and license metadata; licensing notes (`libedit` instead of readline; `_gdbm` disabled; GPL-3 components noted) |
| [PBS distributions docs](https://gregoryszorc.com/docs/python-build-standalone/main/distributions.html) | 2026-12-10 | CRT feature metadata |
| [Microsoft latest supported VC Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170) | 2026-12-10 | Architecture, version and permalinks; Visual Studio 2015 end of support (2025-10-15) |
| [Microsoft latest supported VC Redistributable page](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) | 2026-12-10 | Permalinks, no hashes, v14 version not listed; updated 2026-08-04 |
| [Microsoft x64 VC Redistributable permalink](https://aka.ms/vc14/vc_redist.x64.exe) | 2026-12-10 | Documented as the floating x64 permalink on the Microsoft latest-supported page; the URL itself was not fetched |
| [Microsoft redistributing Visual C++ files](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170) | 2026-12-10 | Prerequisite guidance, registry, command line, redistribution terms |
| [Windows Installer error codes](https://learn.microsoft.com/en-us/windows/win32/msi/error-codes) | 2026-12-10 | 1638, 1641, 3010 meanings |
| [Microsoft VC Redistributable troubleshooting](https://learn.microsoft.com/en-us/cpp/windows/troubleshoot-vc-redistributable-installation-issues?view=msvc-170) | 2026-12-10 | Reported failure codes |
| [Microsoft VC Redist license redirect](https://aka.ms/VCRedistLicense) | 2026-12-10 | Redirect destination; license document re-read 2026-12-10; text is silent on install-time downloads |
| [VC++ v14 Redistributable and Runtime licence](https://visualstudio.microsoft.com/wp-content/uploads/2026/07/Visual-C-V14-License-Redistributable_and_Runtime_ENU-2-1.docx) | 2026-12-10 | Licence text, last updated 2025-10-01 |
| [Visual Studio 2026 Community licence](https://visualstudio.microsoft.com/wp-content/uploads/2026/07/Visual_Studio_2026-License-Community_ENU-2-1.docx) | 2026-12-10 | Community usage, distributable code and build devices terms |
| [Visual Studio Redistribution page](https://aka.ms/VisualStudioRedistTxt) (resolves to https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution) | 2026-12-10 | Distributable List, VC runtime files, unmodified files under `VC\\redist`, download-page limitation |
| [Visual Studio Community page](https://visualstudio.microsoft.com/vs/community/) | 2026-12-10 | Community usage summary (individuals; organization limits) |
| [`microsoft/winget-pkgs` VC++ manifest directory](https://github.com/microsoft/winget-pkgs/tree/master/manifests/m/Microsoft/VCRedist/2015%2B/x64) | 2026-12-10 | Community manifest: versioned URL, SHA-256, success code 3010, `elevatesSelf`, version list |
| [Winget VC++ 14.52.37029.0 manifest (raw)](https://raw.githubusercontent.com/microsoft/winget-pkgs/master/manifests/m/Microsoft/VCRedist/2015%2B/x64/14.52.37029.0/Microsoft.VCRedist.2015+.x64.installer.yaml) | 2026-12-10 | Manifest details and community-tool header |
| [VC++ 14.52.37029.0 x64 installer URL](https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe) | Listed in manifest read 2026-12-10; URL not fetched | Versioned URL as listed in community Winget manifest; no binary downloaded |
| [NumPy pyproject](https://raw.githubusercontent.com/numpy/numpy/main/pyproject.toml) | 2026-12-10 | Windows wheel repair command |
| [NumPy repair script](https://raw.githubusercontent.com/numpy/numpy/main/tools/wheels/repair_windows.sh) | 2026-12-10 | Delvewheel invocation |
| [delvewheel README](https://github.com/adang1345/delvewheel) | 2026-12-10 | DLL vendoring, mangling, signature note |
| [Repository development guide](development.md#local-python-bootstrap) | Repository observation | Python patch pin and managed interpreter workflow |
| [Repository source-validity evidence](source-validity.md#dependency-license-and-packaging-evidence) | Repository observation | Prior minimal blake3 smoke build |
| [Repository speech runtime evidence](speech-runtime-provenance-evidence.md) | Repository observation | Locked bundle, DLL facts, U10/U12 and notice evidence |
| [Repository licensing policy](licensing.md#release-time-verification) | Repository observation | Exact-artifact review requirements |
