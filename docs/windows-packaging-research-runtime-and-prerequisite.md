# Windows packaging, Python runtime and VC++ prerequisite research (#140 tasks 2–4) — runtime and prerequisite

[Parent record and current limitations](windows-packaging-research.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

**Superseded 2026-12-17:** Historical “for legal review” questions below are not requirements for a separate/independent reviewer. The maintainer decides per-artifact admission/distribution under the [per-artifact licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision), recording license facts, notices and accepted residual risk. No license-imposed obligation or technical/provenance/authenticity/hash check is waived.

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

Open items: published embeddable ZIP contents and third-party notices are UNVERIFIED; whether `python314.dll` imports `vcruntime140.dll` is UNVERIFIED; the release page's mention of compromised eMudhra intermediate CA keys does not establish Windows Authenticode status or relevance; python-build-standalone's CRT linkage and signatures are UNVERIFIED; uv's managed interpreter being PBS is an expectation to confirm. The separate patch pin in `.python-version` was 3.14.10 at this snapshot, when python.org listed 3.14.11 current (2026-12-10); it moved to 3.14.11 on 2026-12-22 ([#145](https://github.com/heaje/muteinous/issues/145)). Change only deliberately.

## VC++ prerequisite flow (task 4)

### Facts from Microsoft

Microsoft Learn says a redistributable at least as recent as the build tools must be installed and its architecture must match the app. It recommends the latest available v14 Redistributable. The v14 line covers VS 2017, 2019, 2022 and 2026 build tools and is binary-compatible back to 2015; VS 2015 support ended 2025-10-15. The x64 package contains x64 and ARM64 binaries.

Microsoft recommends the Redistributable package as a prerequisite because it installs/registers libraries and enables automatic updates. Microsoft Learn's redistribution page says distribution of the Redistributable package, merge modules and individual binaries “is limited to licensed Visual Studio users and is subject to Microsoft Software License Terms.” Maintainer's stated no-shipping approach avoids relying on that grant. The Redistributable and Runtime license document was re-read on 2026-12-10; its text is silent on install-time downloads, and whether automated downloading from Microsoft's URL for installation is permitted remains for legal review (not a legal conclusion). The earlier coordinator reading is recorded in the [evidence record](speech-runtime-provenance-evidence-release-and-provenance-followups.md#maintainer-stated-release-scope-and-vc-redistribution-terms-2026-12-10).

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

NumPy's public Windows repair script invokes delvewheel (source observation: the NumPy pyproject and `repair_windows.sh` rows in Sources); whether the locked 2.5.5 wheel was built that way is UNVERIFIED (see U10). delvewheel's README says it vendors external DLLs into a `.libs` directory and name-mangles them by default. The [U12 signature check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) reports a Valid Microsoft Authenticode signature for the renamed file (content verifies; the file name is not covered). The evidence record observes the renamed DLL still imports `VCRUNTIME140.dll` and `VCRUNTIME140_1.dll`; presence of the renamed file does not settle the separate runtime prerequisite. The reason `vcruntime140.dll` is not vendored is UNVERIFIED.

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

