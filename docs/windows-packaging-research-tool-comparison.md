# Windows packaging, Python runtime and VC++ prerequisite research (#140 tasks 2–4) — tool comparison

[Parent record and current limitations](windows-packaging-research.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

**Superseded 2026-12-17:** Historical “for legal review” statements below do not require independent legal review. The maintainer decides per-artifact admission/distribution and records the license facts, notices and accepted residual risk under the [per-artifact licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). Applicable license obligations and technical artifact evidence remain.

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

