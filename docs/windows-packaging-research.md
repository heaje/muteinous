# Windows packaging, Python runtime and VC++ prerequisite research (#140 tasks 2–4)

Research snapshot: 2026-12-10 UTC. Supports [#140](https://github.com/heaje/muteinous/issues/140) tasks 2–4 and U15/U10 of the [speech runtime provenance evidence record](speech-runtime-provenance-evidence.md).

**Status note (2026-12-17):** This dated research retains historical “for legal review” language. It is superseded as a review gate by the [per-artifact maintainer licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision): the maintainer decides admission/distribution per exact artifact and records license facts, notices and accepted residual risk. The decision does not waive license-imposed obligations, technical evidence, provenance/authenticity or expected-hash verification. Live packaging work is tracked in [#140](https://github.com/heaje/muteinous/issues/140) and [#141](https://github.com/heaje/muteinous/issues/141).

**Evidence and a recommendation, not legal clearance, not a decision-log entry, and not an admission or distribution decision.** Observer for every fact below: the coordinating session only. Public pages were requested/read on 2026-12-10; no executable or installer URL was fetched, and no binary, installer, toolchain or runtime was downloaded or run. Two license DOCX documents were downloaded for text-only reading. No direct upstream correspondence occurred. Code-signing route is tracked in [#141](https://github.com/heaje/muteinous/issues/141); this record notes signing capabilities only. Tasks 1, 5 and 7 require the exact bundle; effects are noted below. Web pages are dated snapshots.

> **Navigation:** Current status, recommendations and unresolved gates remain here. Detailed methods, measurements, provenance and historical records are preserved in linked pages. Original headings are retained for compatibility; the linked sections contain the full evidence, not new approvals.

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
| **Interpreter source** | python.org official build (the coordinator's weak lean accepted). | Release builds use the python.org interpreter; dev environment parity (uv-managed python-build-standalone today) is a build-design item. | Compatibility of Nuitka with the python.org 3.14 Windows build is UNVERIFIED. The dev pin moved from 3.14.10 to 3.14.11 on 2026-12-22 (#145). |
| **VC++ flow details** | (a) Detect first and install the runtime only if it is missing or below the proposed engineering floor; NumPy's vendored `msvcp140` FileVersion 14.40.33810.0 is a basis for investigation, not an established required minimum; (b) download from the floating `https://aka.ms/vc14/vc_redist.x64.exe` link, with no hash pin (the maintainer initially asked about hash comparison, then chose signature-only after the coordinator explained a pin would mean fixing a versioned URL and refreshing it each release); (c) in the 2026-12-10 chat, the maintainer selected “Offer Retry, or Continue anyway” in response to the question, “If the download fails or the user cancels the admin prompt, what should happen?” This selection applies to download failure and elevation-prompt cancellation, not to redistributable execution failure. The coordinator interprets “Continue anyway” as continuing setup without executing the redistributable; this is not a further user quote or separate instruction; (d) separately, the coordinator's security safeguard is to require a trusted Authenticode signature and the intended Microsoft signer under a defined signer policy before execution, and never execute if that cannot be established or verification fails. Retry/Continue offered for a verification failure is a coordinator safeguard, not a separate maintainer decision; the coordinator's interpretation of Continue is to proceed without running the redistributable; (e) if the Microsoft installer reports that a restart is needed, ask the user to restart at the end; (f) re-detect against the proposed floor before declaring installation successful. Exit-code meanings remain UNVERIFIED. | Coordinator note: recommended Stop-with-instructions for failure (maintainer chose Retry/Continue for download failure or elevation-prompt cancellation; the app may then not start, so a launch-time check that explains the missing runtime is advisable (inference)). Coordinator proposed a pinned versioned URL + SHA-256 + signature check; the maintainer declined it. A valid signature alone does not establish that the file is the expected version. | Exact Inno Setup integration, secure check-to-use behavior, intended signer identity and signer policy remain UNVERIFIED. Elevation of the redistributable and applicability of proposed exit codes remain UNVERIFIED. |

## Assumptions and constraints

The maintainer-stated initial scope is a frozen Windows x64 / CPython 3.14 app plus standalone installer bundling the runtime dependencies locked in `uv.lock`: blake3, NumPy 2.5.5, ONNX Runtime 1.32.0, sherpa-onnx 2.0.4 and sherpa-onnx-core 2.0.4, protobuf, flatbuffers and packaging, together with CPython. Models are fetched on demand under D144, not bundled. The VC++ v14 runtime is an install-time prerequisite that Muteinous does not ship. The maintainer stated in 2026-12-10 chat that they held no Visual Studio license; that historical self-report is not independently verified or a statement of current status, and this research does not rely on that grant. The UI toolkit was undecided when this was written; the [2026-12-30 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449) later chose PySide6; legal review is by the maintainer with the AI coordinator and is not clearance. The planned bundle includes sherpa-onnx-core and its ONNX Runtime 1.28.2 DLL for the exact artifact accepted by the maintainer on 2026-12-22 ([#140 comment](https://github.com/heaje/muteinous/issues/140#issuecomment-7940594093); see the [#160 reconciliation](speech-runtime-provenance-evidence-160-reconciliation.md#2026-12-22-maintainer-decision)). #140 owns notice assembly and the release-time record; U5 provenance/notices and U14/U15 obligations remain open.

CPython 3.14 support and the decision not to ship Microsoft's redistributable drive the comparison. The repository's [development guide](development.md#local-python-bootstrap) says `.python-version` pins managed Python 3.14.10. On 2026-12-10 the python.org Windows page listed 3.14.11 (released 2026-12-08) as the newest 3.14 patch, and its 3.14.10 release page says 3.14.10 is superseded. This is an observation, not an instruction to change the pin; a patch bump is a deliberate maintainer action. The pin question was tracked separately in [#145](https://github.com/heaje/muteinous/issues/145). **Update (2026-12-22):** the maintainer approved the bump, and the pin is now 3.14.11.

The tool comparison concerns candidate capabilities, not exact configured outputs. No binary, installer, toolchain or candidate runtime was obtained or executed in this pass.

## Freezer comparison (task 2)

[Read the full retained section](windows-packaging-research-tool-comparison.md#freezer-comparison-task-2).

### Pros and cons by freezer

[Read the full retained section](windows-packaging-research-tool-comparison.md#pros-and-cons-by-freezer).

### Choosing between the freezers

[Read the full retained section](windows-packaging-research-tool-comparison.md#choosing-between-the-freezers).

### Not shortlisted

[Read the full retained section](windows-packaging-research-tool-comparison.md#not-shortlisted).

## Installer builder comparison (task 2)

[Read the full retained section](windows-packaging-research-tool-comparison.md#installer-builder-comparison-task-2).

### Pros and cons by installer builder

[Read the full retained section](windows-packaging-research-tool-comparison.md#pros-and-cons-by-installer-builder).

### Choosing between the installer builders

[Read the full retained section](windows-packaging-research-tool-comparison.md#choosing-between-the-installer-builders).

## Recommendation and trade-offs (task 2)

[Read the full retained section](windows-packaging-research-tool-comparison.md#recommendation-and-trade-offs-task-2).

## Python runtime to bundle (task 3)

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#python-runtime-to-bundle-task-3).

### Pros and cons by runtime source

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#pros-and-cons-by-runtime-source).

### Choosing between runtime sources

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#choosing-between-runtime-sources).

## VC++ prerequisite flow (task 4)

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#vc-prerequisite-flow-task-4).

### Facts from Microsoft

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#facts-from-microsoft).

### Detection

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#detection).

### Obtaining the redistributable

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#obtaining-the-redistributable).

### Running it and exit codes

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#running-it-and-exit-codes).

### Failure and offline handling

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#failure-and-offline-handling).

### Verification of downloaded file

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#verification-of-downloaded-file).

### Launch-time safeguard options

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#launch-time-safeguard-options).

### Minimum version proposal

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#minimum-version-proposal).

### Open DLL question: NumPy renamed `msvcp140-<hash>.dll`

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#open-dll-question-numpy-renamed-msvcp140-hashdll).

### Open DLL question: CPython/python.org `vcruntime140.dll`

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#open-dll-question-cpythonpythonorg-vcruntime140dll).

### Pros and cons of the prerequisite approaches

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#pros-and-cons-of-the-prerequisite-approaches).

### Choosing between them

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#choosing-between-them).

### Proposed installer flow

[Read the full retained section](windows-packaging-research-runtime-and-prerequisite.md#proposed-installer-flow).

## Effects on tasks 1, 5 and 7

- **Task 1 — frozen DLL layout:** If PyInstaller is used, its source preserves site-packages-relative directories, implying `sherpa_onnx\lib\onnxruntime.dll` and `onnxruntime\capi\onnxruntime.dll` occupy distinct subdirectories. Its default exclusions imply CPython VC14 DLLs are omitted while the renamed NumPy `msvcp140` can still be collected with `numpy.libs`; these are source-based expectations, not build results. The hooks-contrib ONNX Runtime hook collects `capi\onnxruntime.dll`, so omission requires an explicit exclusion. If the maintainer proceeds with the current Nuitka planning choice, verify DLL placement and `onnxruntime.dll` by-name resolution in that exact Nuitka build; its DLL handling and VC++ runtime behavior are UNVERIFIED. Any frozen-layout test requires maintainer authorization.
- **Task 5 — notices:** If PyInstaller is selected, assess its bootloader exception and Apache-2.0 hooks; if Nuitka is selected, review its AGPL-3.0 terms and the limited Runtime Library Exception for the exact output. For either path, assess Inno Setup copyright notice retention in the setup stub, Python runtime `LICENSE.txt` and third-party notices, and delvewheel-vendored DLL notices. PyInstaller's default behavior suggests the CPython VC14 DLLs may be omitted but NumPy's renamed file may remain; confirm only if that freezer is used. For Nuitka, establish and review the exact compiler/toolchain and plugin versions and the notices/components in its actual output. Open notice items that apply regardless of tool choice: U5 (sherpa-core ORT 1.28.2 notices; development-use only and distribution blocked until resolved under the 2026-12-05 maintainer decision; superseded for the exact artifact by the 2026-12-22 decision, with provenance/notices still open), U7 (compiled-in sherpa component notices), U9 (missing flatbuffers/sherpa-onnx-core license texts, blake3 crate notices) and U14 (MPL-2.0 components in the ORT notices); see [the register](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions). These are open obligations, not an admission or distribution conclusion; exact obligations remain for the maintainer's per-artifact record.
- **Task 7 — release-time record:** record the exact selected freezer, installer, interpreter, compiler/toolchain and plugin versions and SHA-256 values, installer hash, VC++ floor and detection outcome, final-bundle notice record, and maintainer decisions. If PyInstaller is selected, include its and hooks-contrib's versions; if Nuitka is selected, include Nuitka, compiler/toolchain and plugin versions. Signing is tracked in [#141](https://github.com/heaje/muteinous/issues/141).

## Recorded maintainer planning choices and proposed defaults

| Question | Options | Proposed default | Reason | Why (pros/cons in brief) |
| --- | --- | --- | --- | --- |
| Freezer | PyInstaller, Nuitka, cx_Freeze, Briefcase | Coordinator recommendation: PyInstaller onedir; maintainer's Nuitka planning choice, for a separate compiled-output preference | PyInstaller's 3.14 support, bootloader exception, DLL directory control and no compiler support the coordinator recommendation; Nuitka's compiler route and rights remain to be verified | See [freezer pros/cons](windows-packaging-research-tool-comparison.md#pros-and-cons-by-freezer) and [maintainer planning choices](#maintainer-planning-choices-2026-12-10-discussion) |
| Installer builder | Inno Setup, NSIS, WiX | Coordinator recommendation: Inno Setup 7; maintainer's current Inno Setup planning choice | EXE, download/hash capability, signing capability, per-user/admin modes | See [installer-builder pros/cons](windows-packaging-research-tool-comparison.md#pros-and-cons-by-installer-builder) and [maintainer planning choices](#maintainer-planning-choices-2026-12-10-discussion); D166 selects standalone Windows installer packaging to be added when the desktop app exists, not a builder |
| EXE vs MSI | EXE or MSI | Maintainer planning choice: EXE, no MSI | Simpler standalone installer path; MSI not required by stated scope | EXE permits scriptable prerequisite logic without Windows Installer servicing/rollback/enterprise-deployment features (inference); MSI provides those managed-install characteristics (inference) but Briefcase/cx_Freeze/WiX default to or provide MSI tooling and Burn remote payloads need pinned hashes |
| Per-user vs per-machine | Per-user or per-machine | Maintainer planning default: per-machine; per-user override remains unresolved | Per-user app install/updates avoid UAC (`PrivilegesRequired=lowest`); per-machine is the stated planning default, not a finalized installer setting. Child elevation and override behavior remain UNVERIFIED. | Per-user app install/updates avoid UAC (`PrivilegesRequired=lowest`); missing runtime still needs elevation/UAC. Per-machine permits one elevation for both (inference), but uses app-wide elevation and Program Files location; see [maintainer planning choices](#maintainer-planning-choices-2026-12-10-discussion) |
| Python interpreter source | python.org, PBS, NuGet, alternative bundles | python.org CPython 3.14.x x64 | First-party source and release-page authenticity artifacts | See [runtime-source pros/cons](windows-packaging-research-runtime-and-prerequisite.md#pros-and-cons-by-runtime-source) |
| Redistributable download or instruction only | Download, bundle, instruct | Coordinator recommendation and maintainer planning choice: option A, download at install time; instruct fallback | Matches stated no-shipping scope and Microsoft prerequisite guidance; automated-download terms remain for legal review | See [prerequisite-approach pros/cons](windows-packaging-research-runtime-and-prerequisite.md#pros-and-cons-of-the-prerequisite-approaches) and [maintainer planning choices](#maintainer-planning-choices-2026-12-10-discussion) |
| NumPy renamed `msvcp140` | Keep, omit, alternative wheel, seek statement | Maintainer planning choice: ship the wheel copy unchanged, as an unreviewed exception; record in legal-review queue | Current locked wheel imports the mangled name; rights remain open | Preserve locked wheel pending evidence and legal review |
| Inno Setup commercial-license request | Treat as applicable or not; purchase or do not purchase | Maintainer decides applicability; record decision; no purchase without maintainer instruction | Order page request does not determine Muteinous status | No conclusion on applicability |
| `.python-version` patch | Keep 3.14.10 or deliberately bump to 3.14.11 | Separate deliberate maintainer action | 3.14.11 observed current; patch pin is an explicit repository workflow choice. Tracked in [#145](https://github.com/heaje/muteinous/issues/145). **Update (2026-12-22):** bumped to 3.14.11. | Patch changes remain a deliberate action |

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

[Read the full retained section](windows-packaging-research-sources.md#sources).

