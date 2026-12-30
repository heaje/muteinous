# Microsoft Store / MSIX distribution research (#150)

Research snapshot: sources read 2026-12-29. Supports [#150](https://github.com/heaje/muteinous/issues/150), split out of the [code signing decision](code-signing-decision.md#maintainer-answers-chat-form-2026-12-10-utc) (answer 6: the Store/MSIX channel is worth evaluating).

**Evidence and an agent recommendation only.** This decides and adopts nothing, amends no decision, and is not legal clearance. No account was registered, nothing was bought, submitted, uploaded, installed or downloaded as a binary, and no vendor was contacted. Adopting a Store channel would need a separate maintainer decision and a [D166](architecture/decisions-governance.md#d166--version-and-publish-intentionally-through-git-tags-and-draft-github-releases) amendment.

"Documented" means read on the cited page. "Inference" means this document's reasoning from documented statements. "Unverified" means not found, or only checkable by building, submitting or asking.

## Recommendation (for the maintainer to decide)

**Do not add a Store channel for the first release.** Keep GitHub Releases as the only official channel and do not amend D166 now. Reconsider after an installer or frozen build exists, the installation and backup design (D17–D19) is settled, and the GPL release duties in the [licensing inventory](licensing-inventory.md) are met. This is the research agent's recommendation; the maintainer has not decided it, and merging this document does not approve it.

Why:

- The benefit is real: a free account, a Microsoft signature at no cost, and no SmartScreen download warning for the Store install. It is the only no-cost route found here that avoids the download warning from the start; it still depends on passing Microsoft's certification.
- Nothing can be tested yet. No frozen build, UI or shared installer exists, so MSIX behavior cannot be confirmed for this app.
- MSIX redirects newly created AppData files to private storage that uninstall removes. The app's data root is under `%LOCALAPPDATA%`, so backups and manifests placed there would be lost on uninstall (inference), and the documented exemption is not meant for apps like this.
- The App Developer Agreement makes the publisher defend and indemnify Microsoft, including against claims that the app damaged property. This is a larger personal commitment than publishing on GitHub, for an app that modifies game files.
- It adds a second package format, a certification step, a version-number mapping and a second update path.

If the maintainer wants to keep the option open at little cost: when the D17–D19 storage location is designed, prefer one that MSIX would not redirect or delete, and record that the choice is for this reason.

What would change the recommendation: SmartScreen or Smart App Control blocking the unsigned installer for a material share of users, SignPath declining while users need a signed route, or a trial MSIX build showing that installation, restore and speech work unchanged.

## Comparison

| Aspect | GitHub Releases installer (current plan) | Microsoft Store (MSIX) |
| --- | --- | --- |
| Status | No installer yet; D166 defers it until the desktop app exists | Not designed; needs a maintainer decision and D166 amendment |
| Cost | None | None found for an individual account |
| Identity | GitHub account | Government ID and selfie; personal Microsoft account |
| Signature | Unsigned first release; SignPath Foundation intended later | Microsoft re-signs the package |
| SmartScreen | Warning expected; Smart App Control may block | No download warning |
| Gatekeeper | Maintainer publishes the draft | Certification (up to three business days) and Microsoft's removal rights |
| VC++ runtime | Planned install-time download | Framework package dependency |
| Game files | Ordinary user permissions | Writes outside the package and AppData follow user permissions |
| App data | `%LOCALAPPDATA%\Muteinous` | New AppData files redirected and removed on uninstall |
| Updates | Manual download | Delivered by the Store |
| Publisher terms | Project licences only | App Developer Agreement, including indemnity |

The Store's other package route, a link to an `.msi` or `.exe` installer, does not fit: it requires the installer **and all its PE files** to be signed by a certificate from a Microsoft Trusted Root Program authority, and Microsoft does not re-sign them ([policy 10.2.9](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies); [package requirements](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-package-requirements)). The first release is unsigned, the locked wheels include unsigned binaries, and policy 10.2.9 also expects a silent installer that is not a downloader stub. The rest of this document means MSIX.

## 1. Eligibility and cost

Documented ([open a developer account](https://learn.microsoft.com/en-us/windows/apps/publish/partner-center/open-a-developer-account), page updated 2026-10-29; [free individual registration](https://learn.microsoft.com/en-us/windows/apps/publish/whats-new-individual-developer), updated 2026-04-18):

- Individual and Company accounts. Individual accounts are for publishing under your own name; converting Individual to Company is not supported.
- No registration fee through `https://storedeveloper.microsoft.com`, the only supported entry point for the free individual flow; other paths show the older flow.
- Identity verification uses a government-issued ID and a selfie, with a personal Microsoft account.
- The free individual flow is available in "nearly 200 markets".
- A Company account is required if distribution relates to a business, trade or profession ([App Developer Agreement](https://learn.microsoft.com/en-us/legal/windows/agreements/app-developer-agreement) 8.11, §2; effective 2026-04-17), or if a reasonable consumer would read the publisher name as a business ([policy 10.14](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies)).
- The support email given in Partner Center may be shown publicly (Agreement §2).
- A free app that sells nothing pays no Store fee (the §6(b) fee applies to purchases through Microsoft's commerce engine).

Unverified: the country list and whether the maintainer's country is in it, minimum age, whether the publisher display name may differ from the legal name, and what other personal details the listing shows in any market (including EU trader rules).

## 2. Packaging fit

Documented:

- MSIX packages a directory of application files with a manifest. Package files are installed read-only under `C:\Program Files\WindowsApps` and installed per user ([how packaged desktop apps run](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-behind-the-scenes), updated 2026-10-12).
- A desktop app running at medium integrity declares the restricted capability `runFullTrust` ([capability declarations](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/app-capability-declarations), updated 2026-12-03). Restricted capabilities are explained to certification testers in the submission ([submission options](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/manage-submission-options)).
- Store packages may be up to 25 GB. The manifest's package name, publisher and publisher display name are assigned by the Store ([identity details](https://learn.microsoft.com/en-us/windows/apps/publish/view-app-identity-details)). The version has four numbers: the first cannot be 0 and the fourth must be 0 ([package requirements](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-package-requirements), updated 2026-08-24).
- Apps that require elevation for any part of their functionality are not accepted ([preparing to package](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-prepare), updated 2025-06-10). The capability page says `allowElevation` is approved for Store submissions only under strict criteria.
- A packaged app must not write into its own install directory and does not get a shortcut's working directory (same page).

Inference: a frozen one-folder CPython application with `.pyd` files and DLLs is a plausible input, because MSIX packages ordinary files. The freezer (Nuitka or PyInstaller, see [packaging research](windows-packaging-research.md)) would produce the directory; a separate step would package it (Microsoft documents `MakeAppx.exe` and the WinApp CLI).

Unverified: no Microsoft page found names a Python freezer as supported; no MSIX of this app has been built; whether speech runtimes load and child processes (the isolated inference process and vgmstream) behave the same inside a package; whether anything in the app relies on the working directory a shortcut would set.

## 3. Core behavior under MSIX

Documented ([how packaged desktop apps run](https://learn.microsoft.com/en-us/windows/msix/desktop/desktop-to-uwp-behind-the-scenes); [flexible virtualization](https://learn.microsoft.com/en-us/windows/msix/desktop/flexible-virtualization), updated 2026-01-28):

- Writes to files and folders outside the package are allowed where the user has permission, apart from the AppData rule below.
- On Windows 10 1903 and later, **new** files and folders under AppData go to a private per-user, per-app location and are merged into the app's view. Changes to existing AppData files are made on the real files. Private files are removed on uninstall.
- Writes to `HKEY_CURRENT_USER` are redirected to a private hive. The app's launcher discovery only reads the registry.
- Turning redirection off needs the restricted capability `unvirtualizedResources`, which Microsoft says is designed for certain desktop PC games from Microsoft and partners and for packaging with external location, and "is not intended to be used for other scenarios".
- Custom uninstall actions need the restricted `customInstallActions` capability, limited to particular Xbox Game Pass or classic-installer cases.

What this means for D17–D19 and the data root (inference, none of it tested):

- A game installed in an ordinary user-writable library outside AppData should be modifiable and restorable as in a normal install. A location that needs administrator rights would not, and MSIX elevation is not a practical answer. Whether any supported launcher install needs elevation is not established for either channel.
- The data root is `%LOCALAPPDATA%\Muteinous` ([app_root.py](../src/muteinous/infrastructure/platform/app_root.py)). Models, the vgmstream download, results, and any backups or manifests newly created there would be private to the Store install and removed on uninstall. Losing backups on uninstall would leave modified game files without their originals. D17–D19 have no implementation yet and the backup location is not decided. (Dated note, 2026-12-30: the maintainer has since decided that saved originals are kept in the app's own folder ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449)); nothing is implemented.)
- A Store install and a direct install would not reliably see each other's data: a non-packaged app does not see the private files. Moving between channels could lose access to backups and manifests.
- There is no practical uninstall hook to restore games first, so restore would have to be done in the app before uninstalling, with a warning users may not see.
- A game installed **under** AppData would be a special hazard: files the app newly creates beside the game's files would go to the private location, where the game does not see them.

The shared-installer safety model can probably be kept, but only with a data and backup location chosen for MSIX and tested with a real package. This is not established.

## 4. VC++ runtime

Documented: Store desktop applications that depend on the C++ runtime **must** reference the C++ Runtime framework package (`Microsoft.VCLibs.140.00.UWPDesktop` for v14) instead of using the Visual Studio or VC++ Redistributable libraries; the Store distributes and updates the framework package ([C++ runtime framework packages](https://learn.microsoft.com/en-us/troubleshoot/developer/visualstudio/cpp/libraries/c-runtime-packages-desktop-bridge), updated 2026-01-21).

Inference: a manifest dependency would replace the planned install-time VC++ download for the Store channel only. The GitHub installer would still need its own plan, so this adds a second path rather than replacing one.

Unverified: how that rule applies to the VC++ DLLs that CPython and wheels already carry (`vcruntime140.dll`, NumPy's renamed `msvcp140`), whether they could stay in the package, and whether the framework package satisfies ONNX Runtime. The open [U10 item](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions) stays open for both channels.

## 5. Store policies

[Microsoft Store Policies](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies) version 7.20, published 2026-09-15, effective 2026-10-22. No clause was found that expressly forbids changing another application's files. That is not the same as permission; certification outcome is unverified.

| Policy | Requirement (summarized) | Muteinous point |
| --- | --- | --- |
| 10.2 | Do not compromise security or functionality of the device or related systems | Modifying game installations is the product's function; backups and restore are the answer to give testers |
| 10.2.2 | No dynamic code that changes described functionality or breaks policy | vgmstream is not shipped: [D169](architecture/decisions-governance.md#d169--approved-external-tool-acquisition-selection-and-lifecycle) allows downloading a release pinned by hash after consent (reading support exists; consent has no user interface or command yet). This appears compatible if described; unverified |
| 10.2.3 | No offering secondary software that is not yours and does not enhance the product | vgmstream enhances audio reading |
| 10.2.4 | Disclose dependencies on non-integrated software at the start of the description | Disclose the vgmstream download and the model downloads |
| 10.2.7 | Uninstall must be clear and clean | Restoring games before uninstall must be explained |
| 10.3 | The product must be testable | Testers need a supported game or a substitute in the certification notes |
| 10.5.1 | Win32 products always need a privacy policy URL in Partner Center | The [privacy statement](privacy.md) exists; it would need review for the Store |
| 11.2 | Content must be original, licensed or otherwise permitted | Game names and any listing images need care |
| 11.3.2 | No risk of damage to personal property | A bug that damages a game installation could be judged under this |
| 11.5, 11.9 | No offensive content; no excessive or gratuitous profanity | The app ships a word catalog containing profanity and slurs for filtering, and review screens show words. Outcome unverified |
| 11.11 | IARC age rating questionnaire | Answers must reflect that word content; resulting rating unverified |
| 11.16 | Live generative AI content must be disclosed and reportable | Whether speech-to-text counts is unverified |

On-demand model downloads under [D144](architecture/decisions-speech.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse) are data, not code; no policy found forbids them (inference).

Other documented terms in the [App Developer Agreement](https://learn.microsoft.com/en-us/legal/windows/agreements/app-developer-agreement) 8.11 that bear on this app:

- §10(c): the developer defends and indemnifies Microsoft and its covered parties against third-party claims, including claims of infringement, claims relating to the app's functionality or use, and claims that it contributed to harm or **damage to property**. §10(b) caps Microsoft's own liability at the account fee, or $1 if there is none.
- §3(k): Microsoft may remove the app for any reason and may disable downloaded copies if it believes the app could cause harm.
- §3(f): a third party's claim can lead to removal.
- §5(b): the Store may not be used to carry out, or permit others to carry out, illegal activity "including breach of contract". Whether a game publisher's licence that forbids modification is affected is not assessed.
- §11(b): after removal or termination Microsoft may keep copies and keep providing them to earlier customers.

## 6. Licensing and notices

Project source is Apache-2.0, but the installed application includes GPL components through the PyAV wheel, so the combined application is under GPL v3 ([licensing inventory](licensing-inventory.md)). That matters more here than Apache-2.0.

Documented, App Developer Agreement 8.11:

- §4(b): the licence the developer grants Microsoft excepts material subject to free and open source (FOSS) licences.
- §4(c): the developer alone is responsible for complying with FOSS terms, including source availability, and for ensuring Microsoft has the rights it needs to act as agent.
- §4(i): the developer, not Microsoft, licenses the app to customers and may supply its own terms. Those terms must give download and usage rights no more restrictive than the [Microsoft Usage Rules](https://support.microsoft.com/en-us/windows/apps/usage-rules-for-digital-goods-rules). Without them the Standard Application License Terms (SALT, Exhibit G) apply.
- §5(a): apps containing FOSS must also comply with the Agreement and certification requirements.
- SALT §3 forbids reverse engineering (except as law expressly permits), publishing the app for others to copy, rental or lending and transfer. SALT also says separate terms that come with the app apply instead.

The listing's "Additional license terms" field accepts a URL or up to 10,000 characters; leaving it blank applies SALT. "Copyright and trademark info" is limited to 200 characters ([additional information](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/add-additional-information), updated 2026-08-24).

[GPL v3](https://www.gnu.org/licenses/gpl-3.0.txt) points (this document's reading, not legal clearance):

- §10 forbids further restrictions on the licensed rights, and §12 says conflicting obligations mean the work may not be conveyed. Publishing under default SALT would add restrictions that conflict, so the listing would need to carry the GPL and notices as separate terms. Whether that fully displaces SALT and the Usage Rules (for example their device limit) is **not established**.
- §6(d) lets object code offered from one place have its Corresponding Source on another server, with clear directions next to the object code and equivalent access at no further charge. A Store listing would need those directions, and the source must stay available for the required time, including for copies Microsoft keeps serving after removal.
- §6 Installation Information applies when conveying is part of a transaction transferring a consumer device. A Store download does not appear to be one.
- Public precedent exists: GIMP's [download page](https://www.gimp.org/downloads/) links to its Microsoft Store listing, and Krita [sells a GPL v3 Store version](https://krita.org/en/about/license/). Precedent is not clearance, and their listing terms were not read.

For the provenance items formerly in #105 ([register](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions)): under the [2026-12-23 ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210), U5–U10 and U12–U15 are with #140 (the non-frozen recognizer part of U8 is with #210, and U6 has no separate work left) and U11 is with #161. A Store package distributes the same bundle, so none is resolved or removed by this route.

| Items | Effect of Store distribution (inference) |
| --- | --- |
| U5, U7, U9, U14 (notices and provenance) | Still required in the package; they also fall under the Agreement's warranties and indemnity (§7, §10(c)) |
| U6 | No change; no separate work remains |
| U8 (frozen layout) | Needs testing again inside an MSIX |
| U10 (VC++ and renamed runtime) | The framework-package rule adds a question; not resolved |
| U11 (other platforms) | No change |
| U12 (authenticity) | Microsoft's package signature does not establish where third-party binaries came from |
| U13 (per-artifact record) | The MSIX would be another artifact needing its own record |
| U15 (tooling licences) | Adds the MSIX packaging tool |

The GPL release duties listed as still open in the [licensing inventory](licensing-inventory.md) block this channel as much as the GitHub one.

## 7. Updates and release flow

Documented:

- Certification can take up to three business days and includes security scans, Windows App Certification Kit tests and content compliance ([certification process](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-certification-process), updated 2026-08-24).
- A submission can be held for manual publication or a date ([submission options](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/manage-submission-options)).
- Updates reach existing users through the Store; users may have them installed automatically (Agreement §3(b)). A [gradual rollout](https://learn.microsoft.com/en-us/windows/apps/publish/gradual-package-rollout) can be halted, but users who already have the new package keep it.
- [Package flights](https://learn.microsoft.com/en-us/windows/apps/publish/package-flights) give chosen user groups different packages; flights are certified like other submissions.
- Updates to a **free** app that is already live can be automated from GitHub Actions. That needs a Microsoft Entra tenant linked to Partner Center, an app registration with the Manager role, and tenant ID, client ID, client secret and seller ID stored as repository secrets ([GitHub Actions](https://learn.microsoft.com/en-us/windows/apps/publish/msstore-dev-cli/github-actions), updated 2026-08-30).

Fit with D166 (inference): CI could build the MSIX from the same tag, and a manual publishing hold could keep a human publication step. The first publication would be manual. These would need deciding in an amendment:

- Human publication order between the GitHub draft and the Store submission.
- Version mapping. The project uses `X.Y.Z` with alpha, beta and RC suffixes and is below 1.0; MSIX needs a non-zero first number, a zero fourth number and no suffix.
- Whether alpha, beta and RC go to flights (limited to listed users) or stay GitHub-only.
- Secrets handling for submission.
- "GitHub Releases are the sole official distribution channel" itself.

Unverified: whether an individual account can set up the Entra association for automation, how a Store update behaves while a job or installation is running, and whether updates can be required or deferred.

## 8. Sideloaded MSIX from GitHub Releases

Documented:

- A package must be signed to be distributed, and the manifest publisher must exactly match the certificate subject. A self-signed certificate has to be trusted on each computer first (imported into `LocalMachine\TrustedPeople`, which needs administrator rights) ([sign an MSIX package](https://learn.microsoft.com/en-us/windows/msix/package/sign-msix-package-guide), updated 2026-04-20).
- Windows 11 can install an unsigned package with `Add-AppxPackage -AllowUnsigned`; a package with executable content needs an administrator. Microsoft says it is for testing and not for wide distribution. An unsigned package never has the same identity as a signed one ([unsigned packages](https://learn.microsoft.com/en-us/windows/msix/package/unsigned-package), updated 2026-04-15).
- The package family name is derived from the package name and publisher ([package identity](https://learn.microsoft.com/en-us/windows/apps/desktop/modernize/package-identity-overview), updated 2026-12-16).

Inference: the unsigned first-release decision rules out offering MSIX from GitHub: neither route is suitable for general users. A signed sideload package would have a publisher matching its own certificate, not the Store's assigned one, so it would be a different app with separate private data from the Store install. SignPath documents [MSIX signing support](https://docs.signpath.io/artifact-configuration/reference); the certificate subject a SignPath Foundation package would carry is unverified. Signing decisions stay in [#141](https://github.com/heaje/muteinous/issues/141).

## Unverified items

- Account: country list, minimum age, publisher display name rules, publicly shown personal details.
- Packaging: any MSIX build of this app; freezer compatibility; speech runtime and child-process behavior; VC++ DLLs already in the bundle.
- Core behavior: restore and backup safety in a package; elevation needs; games under AppData.
- Certification: outcome for game-file modification, the word catalog, the vgmstream download, the age rating and the generative AI question.
- Legal: whether listing terms fully displace SALT and the Usage Rules for GPL purposes; game licence terms; the weight of the indemnity for an individual.
- Release: Entra setup for an individual account; update behavior during running work.

Pages change. Re-read the policies, the Agreement and the account page before any decision to proceed.
