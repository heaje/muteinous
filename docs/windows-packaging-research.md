# Windows packaging, Python runtime and VC++ prerequisite research (#140 tasks 2–4)

Research snapshot: 2026-12-10 UTC. Supports [#140](https://github.com/heaje/muteinous/issues/140) tasks 2–4 and U15/U10 of the [speech runtime provenance evidence record](speech-runtime-provenance-evidence.md).

**Evidence and a recommendation, not legal clearance, not a decision-log entry, and not an admission or distribution decision.** Observer for every fact below: the coordinating session only. Method: public web pages read on 2026-12-10; nothing was downloaded or run; no upstream contact occurred. Code-signing route is tracked in [#141](https://github.com/heaje/muteinous/issues/141); this record notes signing capabilities only. Tasks 1, 5 and 7 require the exact bundle; effects are noted below. Web pages are dated snapshots.

## Summary and recommendation

| Choice | Coordinator recommendation for maintainer decision |
| --- | --- |
| Freezer | PyInstaller `--onedir` |
| Installer builder | Inno Setup 7 EXE |
| Python runtime | python.org CPython 3.14.x Windows x64 build |
| VC++ prerequisite | Detect, download from Microsoft at install time, and preserve explicit failure paths |

This is the coordinator's recommendation for the maintainer to decide; nothing is selected or adopted.

PyInstaller has an explicit bootloader exception, supports Python 3.14, needs no compiler, and offers documented reproducibility controls. Its bundle-directory behavior and existing NumPy/ONNX Runtime collection support give useful control for the separate frozen-layout work; an earlier minimal blake3 smoke build is recorded in [source-validity evidence](source-validity.md#dependency-license-and-packaging-evidence). Inno Setup has a software license that permits use subject to notice conditions (its order page also asks commercial users to purchase licenses; see the Inno Setup section below), a built-in HTTPS download function that accepts an expected SHA-256 and signing capabilities for later #141 work. python.org is the first-party CPython source and publishes per-file hashes, Sigstore artifacts and SBOM links. The VC++ install-time flow follows Microsoft's recommendation to install its redistributable as a prerequisite and avoids shipping the redistributable package.

What would change the recommendation:

- If maintainers will not rely on PyInstaller's GPL-with-bootloader-exception arrangement, consider cx_Freeze after resolving its copied-stub terms.
- If MSI is required, consider WiX after the maintainer assesses the Open Source Maintenance Fee and exact bundle behavior.
- If compiled Python output is required, reconsider Nuitka only with an acceptable compiler route and rights review.
- A different runtime authenticity, VC++ redistribution or interpreter-workflow requirement can change the Python runtime choice.
- Any exact frozen-build evidence in tasks 1, 5 or 7 may change the tool or configuration choice.

## Assumptions and constraints

The maintainer-stated initial scope is a frozen Windows x64 / CPython 3.14 app plus standalone installer bundling the runtime dependencies locked in `uv.lock`: blake3, NumPy 2.5.5, ONNX Runtime 1.32.0, sherpa-onnx 2.0.3 and sherpa-onnx-core 2.0.3, protobuf, flatbuffers and packaging, together with CPython. Models are fetched on demand under D144, not bundled. The VC++ v14 runtime is an install-time prerequisite that Muteinous does not ship. The maintainer holds no Visual Studio license, and this research does not rely on that grant. UI toolkit remains undecided; legal review is by the maintainer with the AI coordinator and is not clearance.

CPython 3.14 support and the decision not to ship Microsoft's redistributable drive the comparison. The repository's [development guide](development.md#local-python-bootstrap) says `.python-version` pins managed Python 3.14.10. On 2026-12-10 the python.org Windows page listed 3.14.11 (released 2026-12-08) as the newest 3.14 patch, and its 3.14.10 release page says 3.14.10 is superseded. This is an observation, not an instruction to change the pin; a patch bump is a deliberate maintainer action.

The tool comparison concerns candidate capabilities, not exact configured outputs. No binary, installer, toolchain or candidate runtime was obtained or executed in this pass.

## Freezer comparison (task 2)

| Criterion | PyInstaller | Nuitka | cx_Freeze | Briefcase |
| --- | --- | --- | --- | --- |
| Own license | GPL-2.0-or-later | AGPL-3.0 | PSF-2.0-derived | BSD-3-Clause |
| Injected output code and license | Bootloader exception allows bootloader/related files in combinations without restriction from those files; hooks Apache-2.0, isolated module MIT | Runtime Library Exception applies to marked runtime material; no general compiler exception | Copied launcher/base terms unclear (UNVERIFIED) | Windows stub license not researched (UNVERIFIED) |
| Native DLL / ORT relevance | Preserves site-packages-relative binary directory; contrib hook collects onnxruntime package DLLs; no sherpa hook observed | DLLs need package configuration; DLL handling for this set not tested | `include-msvcr` controls runtime copying; duplicate DLL behavior UNVERIFIED | DLL behavior UNVERIFIED |
| CPython 3.14 support | First documented in 6.15.0 (2025-08-03); latest observed 6.22.3 (2026-09-12) | README says 3.4–3.15; latest 4.4.2 (2026-12-08) | 8.5 (2025-11-24); latest 8.7.4 (2026-10-27) | Classifier includes 3.14; latest 0.4.8 (2026-12-09) |
| Signing capability | No Windows Authenticode integration found in pages read; completeness UNVERIFIED | No Authenticode option found; completeness UNVERIFIED | Windows signing integration not found (UNVERIFIED) | Windows signing options documented; #141 owns route |
| Output type | Default onedir; onefile also available | Standalone `.dist`; compiler output | Frozen application layout | Windows app folder, MSI via WiX or ZIP |
| Maintenance health | Releases observed every 1–2 months; latest about three months before fetch; funding/bus factor UNVERIFIED | Very frequent releases; one primary maintainer is an inference; funding links observed | Monthly-ish releases; funding/bus factor UNVERIFIED | Release 2026-12-09; funding link observed |
| Reproducibility | Not bit-identical by default; `PYTHONHASHSEED`, `SOURCE_DATE_EPOCH` documented; not tested | Report fields mention reproducibility; guarantees UNVERIFIED | UNVERIFIED | UNVERIFIED |
| VC++ handling | Exact CPython runtime collection behavior UNVERIFIED | Runtime handling for this bundle UNVERIFIED | Defaults do not automatically copy redistributable; docs place responsibility on user/installer | Runtime behavior UNVERIFIED |
| Compiler/toolchain | No application compiler required | For Windows 3.14, Visual Studio 2022+ or zig; MinGW64 unsupported for 3.13+ | No compiler route established from pages read | No compiler route established from pages read |

**PyInstaller notes.** PyPI's license description identifies GPLv2-or-later with a special exception. The source exception covers `bootloader/` and `PyInstaller/loader`; it does not make the PyInstaller tool itself permissively licensed. Runtime hooks and fake modules have Apache-2.0 terms; `PyInstaller.isolated` is MIT. PyInstaller's hook documentation lists a helper `collect_delvewheel_libs_directory` for the `.libs` directory of delvewheel-enabled wheels, and its core `hook-numpy.py` calls `collect_dynamic_libs("numpy")` and mentions delvewheel for NumPy 1.26+ Windows wheels ([PyInstaller hooks documentation](https://pyinstaller.org/en/stable/hooks.html) and [`hook-numpy.py`](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/hooks/hook-numpy.py)); whether these collect the locked wheel's `numpy.libs` correctly in a frozen build is UNVERIFIED (task 1). Windows Authenticode integration was not found in the documentation read; external post-build signing is an inference and belongs to #141. No sherpa hook was found in the hooks-contrib tree. How the frozen loader resolves sherpa's by-name `onnxruntime.dll` import is UNVERIFIED and deferred to task 1. AV false-positive reputation and funding/bus factor were not researched.

**Nuitka notes.** It compiles Python sources to C, so application `.py`/`.pyc` files are not shipped. Its runtime exception does not create a general exception for the compiler. Windows 3.14 requires MSVC/Visual Studio or zig; Visual Studio Build Tools terms were not read, and the maintainer holds no Visual Studio license. The zig route was not evaluated. Commercial-edition terms were not studied.

**cx_Freeze notes.** Its FAQ states Python 3.10–3.15 on Windows requires the Microsoft Visual C++ Redistributable and that cx_Freeze does not automatically copy it by default. It offers `include-msvcr` options; its docs place responsibility on the packager to check DLL terms. Application of its PSF-derived terms to launcher/base files in output is UNVERIFIED.

**Briefcase notes.** Briefcase's model uses a stub, Python runtime and app subfolders, and by default creates MSI using WiX. WiX version resolution, stub license, DLL behavior and reproducibility were not researched. This option ties freezer and installer selection together and appears less aligned with freezing this repository's uv.lock set.

### Not shortlisted

- `py2exe` — UNVERIFIED / not researched in this pass; omitted while narrowing to realistic candidates at the maintainer's request.
- PyOxidizer / `pyapp` — UNVERIFIED / not researched in this pass; same scope limitation.
- Bare embeddable-Python layout without a freezer — UNVERIFIED / not researched as a complete packaging candidate in this pass; same scope limitation.

## Installer builder comparison (task 2)

| Criterion | Inno Setup 7 | NSIS | WiX Toolset (MSI/Burn) |
| --- | --- | --- | --- |
| Own license and injected stub code | Software license permits use including commercial use subject to notice conditions; other stub components UNVERIFIED | zlib/libpng except compression modules; LZMA exception text and third-party plugins UNVERIFIED | MS-RL source license; engine/bundle terms and fee regime need maintainer review |
| Installer type | EXE | EXE (UNVERIFIED: not researched in this pass) | MSI; Burn bootstrapper supports EXE packages |
| Per-user/per-machine/elevation | `PrivilegesRequired=lowest` or `admin` (default) | UNVERIFIED | Burn `PerMachine` documented |
| Prerequisite download + hash | HTTPS download function; optional required SHA-256 | Built-in facilities not researched (UNVERIFIED) | Burn `DownloadUrl` and detection conditions; hash requirements UNVERIFIED |
| Signing capability | Setup, uninstaller, temporary copies and flagged files via SignTool; #141 | UNVERIFIED | Bundle signing details UNVERIFIED; #141 |
| Maintenance | Inno Setup 7.1.1 dated 2026-10-28; two named copyright holders | 3.13 released 2026-09-27; earlier releases listed | v7.0.1 published 2026-10-26 |
| Reproducibility | UNVERIFIED | UNVERIFIED | UNVERIFIED |
| GitHub-hosted runner availability | UNVERIFIED; not researched | UNVERIFIED; not researched | UNVERIFIED; not researched |

Inno Setup's license text grants use “for any purpose, including commercial applications,” subject to notice and other conditions. Its order page says: “we request that all commercial users of Inno Setup purchase licenses, regardless of the version being used.” The maintainer must decide whether Muteinous is a “commercial user”; this record does not conclude that it is revenue-generating. Nothing is purchased or authorized here. Licenses of other components embedded in the Setup stub are UNVERIFIED.

WiX's README states: “if you use this project to generate revenue, the Maintenance Fee is required.” Its OSMFEULA says the fee applies to revenue-generating use with annual gross revenue at least US$10,000; users below that threshold are exempt. Whether Muteinous's use is revenue-generating is for the maintainer, not this research. OSMFEULA states that the fee “is not a license fee”, that it applies to the “Binary Release” only, and that a user “may independently compile binaries from the Software's source code without this Agreement, subject to OSI License terms” (WiX OSMFEULA row in Sources); how this applies to Muteinous is for the maintainer and legal review. WiX's README also lists Visual Studio 2026 among prerequisites for building WiX itself; whether using the released CLI needs Visual Studio was not established (UNVERIFIED). Burn download/hash behavior, engine license and signing details remain UNVERIFIED.

## Recommendation and trade-offs (task 2)

Firm recommendation for maintainer decision: PyInstaller `--onedir` plus Inno Setup 7 EXE. The tool licensing evidence for PyInstaller includes an explicit bootloader exception, which is relevant to the D167 proprietary-derivative goal (whether it satisfies that goal is for legal review); it does not settle all tool or output component obligations. Apache-2.0 runtime hooks, 3.14 support since 6.15.0, and no application compiler requirement fit the scope. PyInstaller documents `PYTHONHASHSEED` and `SOURCE_DATE_EPOCH` reproducibility controls, although D166 does not require bit-identical rebuilds. Relative package directories, the onnxruntime collection hook and documented hook helper (see PyInstaller notes) provide useful controls for the separate DLL-layout investigation. The earlier repository smoke test covered only a minimal Windows PyInstaller one-file blake3 build, not this bundle or installer.

Inno Setup supplies an EXE installer, per-user or elevated installation modes, Pascal scripting for registry detection, HTTPS download and optional SHA-256 verification, plus SignTool capabilities for #141. WiX is a viable MSI/Burn alternative but has a fee regime whose applicability the maintainer must decide. NSIS remains viable, but fewer relevant capabilities were verified.

Risks and unknowns tied to the evidence:

- PyInstaller's own GPL-2.0-or-later license and the precise scope of exception-bearing output need review; the exception does not apply to every component in the output and whether it satisfies the D167 proprietary-derivative goal is for legal review.
- No sherpa hook was found, and by-name DLL resolution in a frozen layout is UNVERIFIED.
- PyInstaller's Windows Authenticode integration was not found; signing is external post-build work (inference), under #141.
- Inno Setup component notices in its stub are UNVERIFIED; its order page's commercial-license request needs a maintainer disposition.
- AV false-positive reputation, reproducibility of installers and runner availability were not researched.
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

Recommendation (for the maintainer to decide): python.org CPython 3.14.x Windows x64 as the interpreter used to build and collected into the freeze. Reasons: first-party source; release-page SHA-256, Sigstore and SBOM links; `LICENSE.txt` in CPython's layout source; and an embeddable package explicitly documented for embedding. This is a runtime-source recommendation, not a patch-pin change. The build interpreter is what PyInstaller bundles, so the choice is also a CI/development-workflow decision. CI would need to obtain python.org CPython instead of, or in addition to, the uv-managed interpreter; this was not tested.

Open items: published embeddable ZIP contents and third-party notices are UNVERIFIED; whether `python314.dll` imports `vcruntime140.dll` is UNVERIFIED; the release page's mention of compromised eMudhra intermediate CA keys does not establish Windows Authenticode status or relevance; python-build-standalone's CRT linkage and signatures are UNVERIFIED; uv's managed interpreter being PBS is an expectation to confirm. The separate patch pin is 3.14.10 in `.python-version`; python.org listed 3.14.11 current on 2026-12-10. Change only deliberately.

## VC++ prerequisite flow (task 4)

### Facts from Microsoft

Microsoft Learn says a redistributable at least as recent as the build tools must be installed and its architecture must match the app. It recommends the latest available v14 Redistributable. The v14 line covers VS 2017, 2019, 2022 and 2026 build tools and is binary-compatible back to 2015; VS 2015 support ended 2025-10-15. The x64 package contains x64 and ARM64 binaries.

Microsoft recommends the Redistributable package as a prerequisite because it installs/registers libraries and enables automatic updates. Microsoft Learn's redistribution page says distribution of the Redistributable package, merge modules and individual binaries “is limited to licensed Visual Studio users and is subject to Microsoft Software License Terms.” Maintainer's stated no-shipping approach avoids relying on that grant, but whether automated downloading from Microsoft's URL for installation is permitted was not established; this is for legal review. The license document at the redirected URL (a downloadable document) was not re-opened in this pass; the earlier coordinator reading of the Redistributable and Runtime license is recorded in the [evidence record](speech-runtime-provenance-evidence.md#maintainer-stated-release-scope-and-vc-redistribution-terms-2026-12-10).

### Detection

Proposed detection uses the installed runtime registry data and version: `Installed` / `Version` at or above the proposed floor. Microsoft's page names `HKLM\SOFTWARE\Wow6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\{x86|x64|arm64}` and values `Version`, `Major`, `Minor`, `Bld`, `Rbld`. For a 64-bit view, `HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64` follows the documented pattern; this path is an inference. Reading the correct 64-bit registry view from an installer process needs a test.

### Obtaining the redistributable

1. **Bundle it:** not chosen. Distribution rights are limited to licensed Visual Studio users; maintainer has no such license, so no reliance on that grant.
2. **Download from Microsoft at install time:** proposed. Use `https://aka.ms/vc14/vc_redist.x64.exe`, which Microsoft documents as a floating permalink. Inno Setup supports HTTPS download and optional SHA-256, but a fixed hash cannot be pinned to a changing “latest” target.
3. **Instruct the user:** fallback when download is unavailable or verification/install fails; offer the Microsoft download page and retry.

### Running it and exit codes

Microsoft documents `/install`, `/passive`, `/quiet`, `/norestart`, `/log`; an unelevated caller requires a UAC prompt. Proposed command is `/install /quiet /norestart /log <path>` (or `/passive` to show progress). Microsoft's pages do not document specific `vc_redist.x64.exe` exit codes. The installer codes 0, 3010, 1641 and 1638 treatment below is a proposed expectation to verify; that the redistributable Burn bundle returns these exact codes is UNVERIFIED.

Treat 0 as success; 3010 as success with restart advice; 1641 as success with restart initiated; 1638 as a possible newer product already present, followed by re-detection. Any other result is failure unless re-detection verifies the floor. Log exit code and log path. Microsoft's troubleshooting page lists codes including 5, 32, 1603, 1620, 1714, 0x80091007 and 0x80070654.

### Failure and offline handling

| Situation | Behavior | User message intent |
| --- | --- | --- |
| Runtime already meets floor | Continue | Explain prerequisite found |
| Download unavailable/offline | Offer Retry, open Microsoft download page, continue installing app files with warning, or cancel | State runtime is needed before app can start |
| Download verification fails | Do not run file; offer retry/open page/cancel | Explain file could not be verified |
| Installer fails or returns unexpected code | Re-detect; if still below floor, retain failure path and log | Include exit code and log path; explain prerequisite was not installed |
| Restart required | Continue installation and advise restart before first launch | Explain restart requirement |

### Verification of downloaded file

The floating aka.ms URL means a fixed SHA-256 cannot be pinned for “latest.” Inno's documented download function can enforce a supplied hash, but that is useful only when the expected artifact is fixed. Proposed options: check Authenticode signature, expected publisher and file version; or pin a specific version URL if one is available. How to implement the signature/publisher/version checks inside Inno is UNVERIFIED and needs a test. Specific-version URL availability is UNVERIFIED. Do not treat TLS alone as binary identity evidence.

### Launch-time safeguard options

Options: (1) a small pre-check launcher that reports the prerequisite state; (2) rely on the Windows loader error if `VCRUNTIME140.dll` is missing. That a loader error occurs before Python code runs is an inference; exact dialog wording was not fetched. A dedicated launcher adds another binary and review scope. Decide after task 1 and runtime tests; no launch safeguard is selected.

### Minimum version proposal

Proposed engineering floor to test: version corresponding to NumPy's Microsoft-signed vendored `msvcp140` FileVersion 14.40.33810.0, because NumPy's renamed DLL and ORT's imports establish a relevant runtime dependency. This is not Microsoft's guidance, and python.org's required floor was not established. Validate on a clean Windows machine and have the maintainer decide the release floor.

### Open DLL question: NumPy renamed `msvcp140-<hash>.dll`

| Option | Evidence still needed | For legal review |
| --- | --- | --- |
| Keep the wheel's renamed DLL unchanged (default proposal: record and keep in legal-review queue; do not alter wheel) | Exact frozen import/layout verification; U12 reports valid Microsoft signature on content | Whether redistribution grant covers this signed DLL under a new filename; do not rely on Visual Studio grant |
| Omit it | NumPy `.pyd` imports the mangled filename; omission is expected to break NumPy unless build differs | Whether any alternative arrangement changes rights analysis |
| Use another NumPy build | Would change locked dependency and is outside this pass | Review exact alternative artifact and rights |
| Ask Microsoft for a statement | No contact authorized in this task | Maintainer authorization required before contact |

NumPy's public Windows repair script invokes delvewheel (source observation: the NumPy pyproject and `repair_windows.sh` rows in Sources); whether the locked 2.5.5 wheel was built that way is UNVERIFIED (see U10). delvewheel's README says it vendors external DLLs into a `.libs` directory and name-mangles them by default. The evidence record observes the renamed DLL still imports `VCRUNTIME140.dll` and `VCRUNTIME140_1.dll`; presence of the renamed file does not settle the separate runtime prerequisite. The reason `vcruntime140.dll` is not vendored is UNVERIFIED.

### Open DLL question: CPython/python.org `vcruntime140.dll`

| Option | Evidence still needed | For legal review |
| --- | --- | --- |
| Bundle the interpreter's `vcruntime140*.dll` copies | Published embeddable ZIP/installer contents not inspected; PyInstaller collection behavior and exclusion method UNVERIFIED | Whether CPython's runtime copy may be redistributed; python.org docs read are silent |
| Omit from freeze and rely on installed VC++ prerequisite | Test frozen app on a machine with only prerequisite installed; not authorized/performed | Confirm exact runtime acquisition/redistribution flow |
| Both interpreter copy and prerequisite | Establish actual versions and loader choice; risk of two versions is an inference | Resolve rights for bundled copy |

The CPython source layout locates runtime DLLs under a Visual Studio redistributable directory and places `vcruntime*.dll` in its layout (source observation). This does not establish published ZIP contents or redistribution rights.

### Proposed installer flow

1. Check the 64-bit VC++ registry view and compare installed version with the proposed floor.
2. If sufficient, continue.
3. If absent/older and online, download the x64 package from Microsoft's permalink.
4. Verify signature/publisher/file version (proposed option; Inno implementation UNVERIFIED), then launch elevated with `/install /quiet /norestart /log`.
5. Interpret result conservatively, re-detect, and treat only a verified installed floor as success.
6. On failure/offline state, offer retry, Microsoft download page, warned continue, or cancel; never silently skip.
7. Record detection result, installer result and exact log path for release evidence.

## Effects on tasks 1, 5 and 7

- **Task 1 — frozen DLL layout:** PyInstaller source preserves site-packages-relative directories, implying `sherpa_onnx\lib\onnxruntime.dll` and `onnxruntime\capi\onnxruntime.dll` occupy distinct subdirectories. This is source reading, not a build result. The hooks-contrib ONNX Runtime hook collects `capi\onnxruntime.dll`, so omission requires an explicit exclusion. By-name import resolution needs a separate test and maintainer authorization.
- **Task 5 — notices:** assess PyInstaller bootloader exception and Apache-2.0 hooks, Inno Setup copyright notice retention in the setup stub, Python runtime `LICENSE.txt` and third-party notices, and delvewheel-vendored DLL notices. Bootloader and installer-stub notices belong in notices/package documentation as appropriate; exact obligations remain for legal review.
- **Task 7 — release-time record:** record exact PyInstaller, hooks-contrib, Inno Setup and interpreter versions and SHA-256 values, installer hash, VC++ floor and detection outcome, and maintainer decisions. Signing is tracked in [#141](https://github.com/heaje/muteinous/issues/141).

## Maintainer decisions and proposed defaults

| Question | Options | Proposed default | Reason |
| --- | --- | --- | --- |
| Freezer | PyInstaller, Nuitka, cx_Freeze, Briefcase | PyInstaller onedir | 3.14 support, bootloader exception, DLL directory control, no compiler |
| Installer builder | Inno Setup, NSIS, WiX | Inno Setup 7 | EXE, download/hash capability, signing capability, per-user/admin modes |
| EXE vs MSI | EXE or MSI | EXE | Simpler standalone installer path; MSI not required by stated scope |
| Per-user vs per-machine | Per-user or per-machine | Per-user app location; request elevation only for redistributable | Avoid app-wide elevation. Launching an elevation-requesting child from a non-elevated Inno installer is UNVERIFIED and needs a test; fallback is per-machine install |
| Python interpreter source | python.org, PBS, NuGet, alternative bundles | python.org CPython 3.14.x x64 | First-party source and release-page authenticity artifacts |
| Redistributable download or instruction only | Download, bundle, instruct | Download at install time; instruct fallback | Matches stated no-shipping scope and Microsoft prerequisite guidance; automated-download terms remain for legal review |
| NumPy renamed `msvcp140` | Keep, omit, alternative wheel, seek statement | Record and keep in legal-review queue; do not alter wheel | Current locked wheel imports the mangled name; rights remain open |
| Inno Setup commercial-license request | Treat as applicable or not; purchase or do not purchase | Maintainer decides applicability; record decision; no purchase without maintainer instruction | Order page request does not determine Muteinous status |
| `.python-version` patch | Keep 3.14.10 or deliberately bump to 3.14.11 | Separate deliberate maintainer action | 3.14.11 observed current; patch pin is an explicit repository workflow choice |

## Open items and unverified claims

- PyInstaller Authenticode documentation completeness; Windows signing integration is not found in pages read.
- PyInstaller frozen DLL resolution for sherpa's by-name `onnxruntime.dll`, and explicit exclusion behavior.
- PyInstaller funding/bus factor and AV false-positive reputation.
- Nuitka reproducibility report guarantees, DLL placement and VC++ runtime handling for this bundle, signing completeness, zig route and Visual Studio Build Tools terms; commercial edition terms.
- cx_Freeze launcher/base license application, DLL collision behavior, reproducibility, signing and funding/bus factor.
- Briefcase stub license, WiX version/dependency resolution, DLL behavior and reproducibility.
- Not-shortlisted tool capabilities; these were not researched in this pass.
- Inno embedded component licenses, reproducibility, CI runner availability and AV reputation; NSIS download/hash/signing/plugin behavior, per-user/per-machine and elevation behavior, and installer type; WiX Burn hash, engine license, bundle signing, reproducibility and runner availability.
- Python published ZIP contents, third-party notices, Windows binary Authenticode status, `python314.dll` imports, and VC++ runtime floor; python.org install manager authenticity, notices and VC++ handling.
- PBS CRT feature values, DLL inclusion and signing/attestation; whether uv-managed Python is PBS.
- NuGet and alternative runtime authenticity, notices, VC++ handling and freezer fit.
- Whether runtime download through Microsoft's floating URL is permitted by its license; license document not re-opened in this pass.
- 64-bit registry path interpretation and access from a 32-bit installer process.
- Whether `vc_redist.x64.exe` returns the proposed exit codes; version-specific behavior must be tested.
- Inno implementation of Authenticode publisher/file-version checking; fixed-version Microsoft URL availability.
- Elevation behavior for a redistributable child process launched by a non-elevated Inno installer.
- Launch-time missing-runtime dialog behavior and safeguard choice.
- Proposed VC++ minimum version and CPython runtime requirement.
- Rights to redistribute NumPy's renamed Microsoft DLL and CPython's runtime DLL; exact frozen collection/omission behavior.
- All exact-bundle conclusions, including tasks 1, 5 and 7.

## Sources

All web pages below were fetched/read 2026-12-10 UTC. Page observations are snapshots; where stated above, behavior or applicability remains UNVERIFIED.

| URL | Fetched | Used for |
| --- | --- | --- |
| [PyInstaller PyPI JSON](https://pypi.org/pypi/pyinstaller/json) | 2026-12-10 | Version, dates, classifiers, license |
| [PyInstaller changelog](https://pyinstaller.org/en/stable/CHANGES.html) | 2026-12-10 | Python 3.14 support, bootloader notes |
| [PyInstaller license](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/COPYING.txt) | 2026-12-10 | GPL and bootloader exception; component licenses |
| [PyInstaller usage](https://pyinstaller.org/en/stable/usage.html) | 2026-12-10 | Onedir default, collection and signing documentation |
| [PyInstaller feature notes](https://pyinstaller.org/en/stable/feature-notes.html) | 2026-12-10 | Signing integration scope |
| [PyInstaller advanced topics](https://pyinstaller.org/en/stable/advanced-topics.html) | 2026-12-10 | Reproducible-build controls |
| [PyInstaller hooks documentation](https://pyinstaller.org/en/stable/hooks.html) | 2026-12-10 | `collect_delvewheel_libs_directory` helper |
| [`hook-numpy.py`](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/hooks/hook-numpy.py) | 2026-12-10 | NumPy hook: dynamic libraries and delvewheel note |
| [PyInstaller bindepend source](https://raw.githubusercontent.com/pyinstaller/pyinstaller/develop/PyInstaller/depend/bindepend.py) | 2026-12-10 | Relative binary destination behavior |
| [hooks-contrib tree](https://github.com/pyinstaller/pyinstaller-hooks-contrib/tree/master/_pyinstaller_hooks_contrib/stdhooks) | 2026-12-10 | onnxruntime hook observation |
| [Nuitka PyPI JSON](https://pypi.org/pypi/nuitka/json) | 2026-12-10 | Version and license |
| [Nuitka README](https://github.com/Nuitka/Nuitka/blob/main/README.rst) | 2026-12-10 | Python/compiler/DLL/output facts |
| [Nuitka license](https://raw.githubusercontent.com/Nuitka/Nuitka/main/LICENSE.txt) | 2026-12-10 | AGPL terms |
| [Nuitka runtime exception](https://raw.githubusercontent.com/Nuitka/Nuitka/main/LICENSE-RUNTIME.txt) | 2026-12-10 | Runtime exception scope |
| [Nuitka commercial edition](https://nuitka.net/doc/commercial.html) | 2026-12-10 | Commercial edition existence |
| [cx_Freeze PyPI JSON](https://pypi.org/pypi/cx-freeze/json) | 2026-12-10 | Version, classifiers, license |
| [cx_Freeze changelog](https://raw.githubusercontent.com/marcelotduarte/cx_Freeze/main/CHANGELOG.md) | 2026-12-10 | Python 3.14 support and release history |
| [cx_Freeze license](https://raw.githubusercontent.com/marcelotduarte/cx_Freeze/main/LICENSE.md) | 2026-12-10 | License terms |
| [cx_Freeze FAQ](https://cx-freeze.readthedocs.io/en/stable/faq.html) | 2026-12-10 | VC++ runtime handling |
| [Briefcase PyPI JSON](https://pypi.org/pypi/briefcase/json) | 2026-12-10 | Version and license |
| [Briefcase Windows app docs](https://briefcase.readthedocs.io/en/stable/reference/platforms/windows/app.html) | 2026-12-10 | Windows output, MSI, signing options |
| [Briefcase Windows signing docs](https://briefcase.readthedocs.io/en/stable/how-to/code-signing/windows.html) | 2026-12-10 | Certificate store signing capability |
| [Inno Setup download](https://jrsoftware.org/isdl.php) | 2026-12-10 | Recommended version and release date |
| [Inno Setup license](https://jrsoftware.org/files/is/license.txt) | 2026-12-10 | License and notice conditions |
| [Inno Setup order page](https://jrsoftware.org/isorder.php) | 2026-12-10 | Commercial-user license request |
| [Inno privileges docs](https://jrsoftware.org/ishelp/topic_setup_privilegesrequired.htm) | 2026-12-10 | Elevation modes |
| [Inno download function](https://jrsoftware.org/ishelp/topic_isxfunc_downloadtemporaryfile.htm) | 2026-12-10 | HTTPS and optional SHA-256 |
| [Inno SignTool docs](https://jrsoftware.org/ishelp/topic_setup_signtool.htm) | 2026-12-10 | Signing capabilities |
| [NSIS download](https://nsis.sourceforge.io/Download) | 2026-12-10 | Release date |
| [NSIS releases](https://sourceforge.net/projects/nsis/files/NSIS%203/) | 2026-12-10 | Release history |
| [NSIS license](https://nsis.sourceforge.io/License) | 2026-12-10 | Core and compression-module licenses |
| [WiX releases API](https://api.github.com/repos/wixtoolset/wix/releases) | 2026-12-10 | Release and MSI asset |
| [WiX repository](https://github.com/wixtoolset/wix) | 2026-12-10 | License, fee notice, build requirements |
| [WiX OSMFEULA](https://raw.githubusercontent.com/wixtoolset/wix/main/OSMFEULA.txt) | 2026-12-10 | Fee threshold and terms |
| [WiX Burn ExePackage docs](https://docs.firegiant.com/wix/schema/wxs/exepackage/) | 2026-12-10 | Detection, download and exit-code elements |
| [python.org Windows downloads](https://www.python.org/downloads/windows/) | 2026-12-10 | Current CPython patches and Windows files |
| [Python 3.14.10 release](https://www.python.org/downloads/release/python-31410/) | 2026-12-10 | Superseded status, hashes, Sigstore, SBOM |
| [Python Windows usage docs](https://docs.python.org/3.14/using/windows.html) | 2026-12-10 | Embeddable, manager, NuGet, alternatives |
| [CPython 3.14 layout source](https://raw.githubusercontent.com/python/cpython/3.14/PC/layout/main.py) | 2026-12-10 | Runtime DLL layout and LICENSE.txt |
| [CPython 3.14 pyproject.props](https://raw.githubusercontent.com/python/cpython/3.14/PCbuild/pyproject.props) | 2026-12-10 | Runtime DLL discovery source |
| [python-build-standalone README](https://github.com/astral-sh/python-build-standalone) | 2026-12-10 | Maintainer and distributions |
| [python-build-standalone releases API](https://api.github.com/repos/astral-sh/python-build-standalone/releases) | 2026-12-10 | 3.14.11 release assets |
| [PBS running docs](https://gregoryszorc.com/docs/python-build-standalone/main/running.html) | 2026-12-10 | Platform and license metadata |
| [PBS distributions docs](https://gregoryszorc.com/docs/python-build-standalone/main/distributions.html) | 2026-12-10 | CRT feature metadata |
| [Microsoft latest supported VC Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170) | 2026-12-10 | Architecture, version and permalinks |
| [Microsoft redistributing Visual C++ files](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170) | 2026-12-10 | Prerequisite guidance, registry, command line, redistribution terms |
| [Windows Installer error codes](https://learn.microsoft.com/en-us/windows/win32/msi/error-codes) | 2026-12-10 | 1638, 1641, 3010 meanings |
| [Microsoft VC Redistributable troubleshooting](https://learn.microsoft.com/en-us/cpp/windows/troubleshoot-vc-redistributable-installation-issues?view=msvc-170) | 2026-12-10 | Reported failure codes |
| [Microsoft VC Redist license redirect](https://aka.ms/VCRedistLicense) | 2026-12-10 | Redirect destination; document not re-opened in this pass |
| [NumPy pyproject](https://raw.githubusercontent.com/numpy/numpy/main/pyproject.toml) | 2026-12-10 | Windows wheel repair command |
| [NumPy repair script](https://raw.githubusercontent.com/numpy/numpy/main/tools/wheels/repair_windows.sh) | 2026-12-10 | Delvewheel invocation |
| [delvewheel README](https://github.com/adang1345/delvewheel) | 2026-12-10 | DLL vendoring, mangling, signature note |
| [Repository development guide](development.md#local-python-bootstrap) | Repository observation | Python patch pin and managed interpreter workflow |
| [Repository source-validity evidence](source-validity.md#dependency-license-and-packaging-evidence) | Repository observation | Prior minimal blake3 smoke build |
| [Repository speech runtime evidence](speech-runtime-provenance-evidence.md) | Repository observation | Locked bundle, DLL facts, U10/U12 and notice evidence |
| [Repository licensing policy](licensing.md#release-time-verification) | Repository observation | Exact-artifact review requirements |
