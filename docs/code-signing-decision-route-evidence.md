# Windows code signing: decision brief — route evidence

[Parent record and current limitations](code-signing-decision.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

The options below are the historical comparison preceding the maintainer's answers. The [controlling amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-windows-code-signing-route-141) permits an unsigned first release and records SignPath as the intended later route, with separate authorization required for any application or inquiry; no paid fallback is approved. See the [parent brief](code-signing-decision.md) for the complete answers and restrictions.

## Decision 1: sign the first release, or ship unsigned first

| | Unsigned first release | Signed first release |
| --- | --- | --- |
| Cost | None | Free only through SignPath (which requires a prior release, see below); otherwise paid |
| Windows behavior | SmartScreen "Windows protected your PC" with "Run anyway"; enterprise policy can block outright (Microsoft Learn, verified). Reputation starts at zero **for every new version** because it cannot carry over between unsigned files. On Windows 11, Smart App Control "will block execution of unsigned files unless the file has a positive reputation" (Microsoft Learn, verified) | A valid OV/EV signature shows the publisher name but still warns "until reputation accumulates"; Microsoft says this can take "several weeks and hundreds of clean installs" (verified). Reputation can carry across versions signed with the same identity |
| Fits current gates | Yes. No workflow change; D166 checksums remain the integrity evidence | Only routes that can sign before any release exists (paid cloud or CA) |
| Route to free signing later | Yes: SignPath requires the project to be "already released in the form that should be signed" (verified), so an unsigned first installer release is what makes a later application possible (interpretation that an unsigned prerelease satisfies this: **unverified**) | Not available for free |
| User-facing risk | Higher friction and some blocked installs for first users. Release-note guidance and published SHA-256 checksums help with the SmartScreen "Run anyway" path but not with a Smart App Control block, which offers no such path | Lower friction after reputation builds, but not zero |

Microsoft states EV certificates "no longer bypass SmartScreen" and that paying for EV solely to avoid warnings "is no longer justified" (verified). A self-signed certificate behaves like no signature (verified). Publishing through the Microsoft Store avoids SmartScreen (verified) but D166 designates GitHub Releases the sole official channel for wheels and sdists and defers installer packaging, so a Store channel would need a D166 amendment; it is out of scope here and is researched separately in [#150](https://github.com/heaje/muteinous/issues/150).

## Decision 2: route comparison

Prices are list prices read on 2026-12-10, in USD, and change; secondary figures are flagged.

| Route | Cost | Identity validation | Key storage / CI fit | Publisher shown | Fit for a single individual maintainer |
| --- | --- | --- | --- | --- | --- |
| **SignPath Foundation** (free OSS program) | Free for qualifying OSS | Project vetting: reputation, control, verified build from source; no personal ID (SignPath site, verified) | Key in SignPath HSM; GitHub Actions connector with origin verification; manual approval per release (verified) | **SignPath Foundation** (verified) | Possible, subject to eligibility below. Acceptance is discretionary |
| **Azure Artifact Signing** (formerly Trusted Signing) | Basic $9.99/month for 5,000 signatures; Premium $99.99/month; $0.005 per extra signature; billed in full from account creation, not pro-rated; paid Azure subscription required (list prices from Azure's pricing/product page as shown in a search excerpt (page not fetched, treat as unverified); the Microsoft FAQ, read directly, confirms billing is not pro-rated and a paid subscription is required) | Individuals only in the US or Canada, from a government photo ID plus selfie/face check via Entra Verified ID; billing account of type Individual; Microsoft says 1 to 30 business days (Microsoft quickstart as shown in a search excerpt; page not fetched; unverified) | Microsoft-managed keys in FIPS 140-3 Level 3 HSMs; certificates are short-lived (three days) with required RFC 3161 timestamping; official GitHub Action with OIDC (verified) | The validated **legal name** (individual) or legal entity name; custom CN/O not possible; city/state/country appear, street and email do not (verified) | Technically open to a US/Canada individual. Needs identity renewal before expiry or signing stops; never issues EV (verified) |
| **Commercial CA, cloud-signing** (for example SSL.com eSigner IV/OV) | eSigner subscription from $180/year (tier 1, 240 signings, annual billing) plus the certificate itself; certificate price **unverified**; EV tier 1 $900/year | CA validates the individual (IV) or organization (OV/EV) | Key must be in a FIPS-compliant HSM or token since 2023-06-01 (CSBR, verified); eSigner is a cloud HSM with API automation (SSL.com page, verified) | Individual or organization legal name | Works with CI; costs more than Azure; individual availability varies by CA |
| **Commercial CA, hardware token** (Sectigo, DigiCert, Certum and others) | Reseller price for a Sectigo OV/individual of about $219/year was seen in a search summary: **unverified** | As above | USB token: awkward for hosted CI runners and for a human-approval step unless a cloud HSM or self-hosted signing node is added | Individual or organization legal name | Poor CI fit for GitHub-hosted runners |
| **Own HSM or cloud KMS** (for example Azure Key Vault or Google Cloud KMS holding a CA-issued key) | Service fees plus the certificate | CA validation | Self-managed; not researched in depth | Certificate subject | Extra operational burden; no advantage over Artifact Signing for one maintainer |
| **Self-signed / project-issued** | Free | None | Any | Unknown publisher | No benefit for public users (behaves like unsigned, verified) |
| **Unsigned** | Free | None | None | "Unknown publisher" | Baseline |

Rules that apply to every public-trust route (CA/Browser Forum Code Signing Baseline Requirements 3.11.0, verified): subscriber private keys must live in a hardware crypto module since 2023-06-01, so downloadable `.pfx` files are no longer issued; certificates issued on or after 2026-03-01 may not exceed 460 days (SSL.com reports enforcing 458). Plan for annual re-issuance and, for token or cloud-HSM routes, a CI secret or hardware dependency.

Timestamping is needed in practice (general PKI practice, not separately sourced here): without a trusted RFC 3161 timestamp a signature stops validating when the certificate expires (Artifact Signing certificates last three days, verified).

## Who appears as publisher

- **SignPath Foundation**: users see "SignPath Foundation", not Muteinous or the maintainer (verified). The project name appears only in product metadata, which SignPath requires to be set and enforced.
- **Azure Artifact Signing or a CA individual certificate**: the maintainer's legal name as validated, visible to every user and in the public certificate. Moving to an organization name later needs a legal entity.
- **Reputation continuity**: Microsoft advises "a consistent signing identity" because changing the certificate "affects the publisher trust signal" (verified). Starting under SignPath Foundation and later switching to an own certificate likely resets publisher reputation (inference, unverified).
- Hypothesis (unverified): SignPath Foundation signs many projects with the same publisher identity; SmartScreen's publisher reputation may therefore be shared across them, which could help a new project or be harmed by another project's bad signing. Not established by any source read.
- [Brand usage](brand-usage.md) identifies official releases by their GitHub Release, not by publisher name; a "SignPath Foundation" publisher string would need a sentence in release notes or the README so users can reconcile it.

## SignPath Foundation eligibility check (published sources only)

Source: [SignPath Foundation conditions](https://signpath.org/terms) (verified 2026-12-10); the [GitHub trusted build system documentation](https://about.signpath.io/documentation/trusted-build-systems/github) (verified). The conditions are the foundation's to interpret; some "are soft and fuzzy" by its own statement and acceptance is at its sole discretion. Applying is not authorized by this brief.

| Published condition | Muteinous today | Assessment |
| --- | --- | --- |
| No malware or potentially unwanted programs | A tool that edits game audio only on explicit user approval (through the shared installer's explicit-approval flow); no known issue | Likely meets; third-party review **unverified**. A program that modifies other programs' files may draw extra scrutiny (unverified) |
| OSI-approved license, no commercial dual-licensing, "for all components" | Apache-2.0 project (D167). Bundled third parties are MIT/BSD/Apache-style in the main, with open items: the installed `sherpa-onnx-core` wheel ships no LICENSE/NOTICE and the builder repository declares no license, while the hash-pinned 1.28.2 archive ships LICENSE and ThirdPartyNotices whose sufficiency is unassessed (U5, U9); MPL-2.0 components inside ORT notices unassessed (U14); OpenBLAS/GCC-runtime exception text (U10); blake3 is "CC0-1.0 OR Apache-2.0", which is not commercial dual-licensing | Own code meets. Whether "all components" extends to bundled upstreams is **unclear** |
| No proprietary, non-open-source component (system libraries allowed) | Microsoft VC++ runtime pieces (CPython `vcruntime140.dll`; numpy's renamed `msvcp140-<hash>.dll`, which numpy's extensions import and which therefore cannot simply be omitted, per the [evidence record](speech-runtime-provenance-evidence-release-and-provenance-followups.md#maintainer-stated-release-scope-and-vc-redistribution-terms-2026-12-10)) are Microsoft redistributables whose bundling grant is unverified (U10); maintainer-stated plan (chat, not a decision-log entry) is for the installer to obtain Microsoft's VC++ redistributable from Microsoft at install time and not ship it. Models are not bundled (D144); the converted wav2vec2 weights have unresolved terms (U1) but are downloaded on demand, not part of the signed package | Not assessed as meeting until U10 is resolved: numpy's renamed copy ships inside the wheel and cannot simply be omitted, and CPython's runtime needs #140's disposition; only the installer-prerequisite VC++ package would be outside the signed bundle. SignPath points to the GPLv3 "System Libraries" definition; that text was not re-read here and its application to compiler runtimes is **unverified** |
| Actively maintained | Recent commits and open milestones | Meets |
| **Already released in the form to be signed** | No release and no installer yet | **Does not meet today.** Satisfiable after an unsigned installer release (interpretation unverified) |
| Functionality documented on the download/store page | Release notes and README must exist for the installer | Pending; required before application |
| Sign your own binaries only; may include unsigned upstream OSS DLLs in a signed package, but SignPath "reserve[s] the right to require that signed packages only include signed program and library files in the future" | Own: installer, uninstaller, launcher. Third-party: Microsoft-signed ORT files and numpy's renamed `msvcp140`; unsigned sherpa-onnx, OpenBLAS, blake3 and protobuf binaries (checked 2026-12-10); numpy `.pyd` files, CPython and standard-library binaries not yet checked | Allowed today by the text. The future-tightening clause is a standing risk for the unsigned third-party binaries, which are not limited to sherpa. Whether a freezer's bootloader stub compiled into the launcher counts as "your own binary" is **unverified** ([Windows packaging research](windows-packaging-research.md) records the freezer planning choice, not a selection) |
| Binaries built from source in a verifiable way; connector checks the build ran on GitHub-hosted runners for OSS projects | `release.yml` builds on `windows-2025` (GitHub-hosted) from a validated SHA | Fits |
| Every release manually approved | D166 already requires a human to publish | Fits, but adds a second human gate (see workflow section) |
| MFA for all team members on SignPath and the source host | Single maintainer | Maintainer action; not verifiable here |
| Team roles: authors, reviewers, approvers; public "Code signing policy" on the project home and release pages naming roles and members, privacy statement, "Free code signing provided by SignPath.io, certificate by SignPath Foundation" | One maintainer; no such page | Whether one person may hold all three roles is **unverified**; roles and names would be public. Page must be written |
| Metadata restrictions: product name equal to the project name and product version consistent across each build on all signed binaries | Version comes from setuptools-scm and release tags (D166) | Installer and launcher version resources must be generated from the release tag; depends on #140's installer builder |
| "Verifiable reputation" for executable programs (published sources: "we cannot sign binaries based on source code that nobody knows") | New project; star count, users and history unknown here | **Largest uncertainty.** Cannot be assessed from repository evidence |
| Respect privacy; announce system changes; provide uninstallation | Model download only after explicit approval and sends no local data (D144); game-file changes only through the approved install/restore flow; installer will need a working uninstaller | Likely meets; the privacy statement must mention model downloads, and an uninstaller is required |
| No hacking tools | Not applicable | Meets |

Context (verified): the SignPath Foundation project list on 2026-12-10 includes game-mod managers and launchers and several Python desktop applications (for example Balatro Mod Manager, Satisfactory Modding, NUSGet, sticker-convert, Murmure), so the category itself is not excluded. That list does not show how those projects package unsigned third-party DLLs.

Overall: **plausibly eligible after a first release exists, with real uncertainty about reputation, the unsigned third-party binaries and the roles requirement.** Nothing here confirms acceptance, and no inquiry has been made (the 2026-12-05 maintainer decision against upstream inquiry on #105 is unaffected; SignPath is a separate counterparty needing its own authorization).

## SmartScreen reputation implications by route

- Reputation is built from signals on the publisher certificate and the file hash; "even when signed, a newly created binary could still show a SmartScreen warning" (verified). No route gives instant clearance, including EV (verified).
- Unsigned: restarts at zero for each release. Signed with a stable identity: later releases can inherit publisher reputation (verified).
- Artifact Signing: certificates are short-lived (three days per Microsoft's integration page; daily renewal was seen only in a secondary article, unverified). Microsoft states reputation "accumulates over time based on download volume and behavior" without saying how rotation interacts with it; the interaction is **unverified**.
- Smart App Control (Windows 11) may supersede SmartScreen and applies to all executables, not only downloaded ones (verified). How it treats unsigned third-party DLLs and `.pyd` files loaded by a signed app is **unverified** and worth testing on the first frozen build.
- Do not sign potentially unwanted software and do not modify files after signing (verified).

## Fit with the D166 release workflow

Current shape ([release.yml](../.github/workflows/release.yml)): `source` → `validation` → `prepare` (Windows, builds artifacts, uploads one workflow artifact) → `draft` (Linux, verifies checksums and metadata, creates the draft, `contents: write` only here). The draft job's [asset check](../scripts/release.py) currently accepts only the wheel, sdist and `build-metadata.json` plus notes and `SHA256SUMS`.

A signing step would slot in between building the unsigned installer and creating the draft:

1. `prepare` (or a new job) builds the unsigned installer from the validated SHA and tag, and uploads it as a workflow artifact (SignPath requires `actions/upload-artifact`; its documentation notes an open upstream bug about the `name` input).
2. New `sign` job: **SignPath** via `signpath/github-action-submit-signing-request` with an API token secret and `wait-for-completion`; or **Azure** via `azure/artifact-signing-action` with `id-token: write` and a federated credential, no stored secret (OIDC is Microsoft's recommended method, verified). For SignPath the approver acts in SignPath's UI, so the wait must be long (default 600 s per SignPath's action documentation) or the stages split into two runs. An approval wait inside the release workflow would hold the `muteinous-official-release` concurrency group (`cancel-in-progress: false`) for its whole duration, and the new job needs its own `timeout-minutes` like the existing jobs.
3. A post-sign verification step on a Windows runner checks the signature chain and timestamp (for example `signtool verify /pa`) before anything is drafted.
4. `draft` verifies **checksums over the signed bytes** (signing changes the file), adds the installer to the permitted asset set, and records route, signer subject and timestamp status in `build-metadata.json`. `SHA256SUMS` must be generated after signing.
5. Publication stays the existing human action. Signing approval is a **second, earlier human gate**; a refused or failed signing request means no draft, consistent with D166's "at most a draft remains" failure model.

Changes this would need in [release.py](../scripts/release.py), which today globs exactly one wheel and one sdist, writes `build-metadata.json` and `SHA256SUMS` during `prepare`, and requires an exact asset set and an `artifacts` map covering only the wheel and sdist: add the installer to the build and asset expectations, regenerate or finalize metadata and checksums after signing (signing changes the bytes), and extend `validate_artifacts` and the draft-time digest checks to the signed installer.

Other implications:

- Both secrets and signing identity live outside the repository. Grant `id-token: write` or the API token only to the signing job, keep `draft` as the only `contents: write` job.
- Development builds ([development-build.yml](../.github/workflows/development-build.yml)) stay unsigned and are labeled as such.
- Signing does not satisfy or waive [release-time verification](licensing.md#release-time-verification); unresolved notice or license obligations for the exact artifact still block redistribution of a signed installer.
- SignPath can enforce pipeline policies such as no re-runs, GitHub-hosted runners only and repository ruleset constraints. A constraint that forbids ruleset bypass actors would currently fail, because the 2026-12-02 reinspection recorded in the coverage ledger found a bypass actor configured on the `main` ruleset and remediation is outstanding ([D165 row](architecture/decision-coverage.md)); choose policies deliberately.
- The release flow needs a documented refusal-drill and failed-run recovery for the signing step in the same way D166 still owes them for the draft step ([register](../.agents/current-state.md)).
- A D166 amendment would be required to add the installer and signing job to the official release procedure; D166 today only promises that installer packaging is selected later.
- Installer-builder and freezer choice (#140) must support signing the installer and uninstaller, and must be able to stamp consistent product name and version resources. Capabilities per tool are recorded in [Windows packaging research](windows-packaging-research.md). Its maintainer planning choices (chat, not decision-log entries or tool adoptions) are Nuitka as freezer and Inno Setup as installer builder; it reports that Inno Setup can run SignTool over the setup and uninstaller (details partly unverified there) and that signing completeness for Nuitka and PyInstaller is unverified (PyInstaller has no Authenticode integration found, so signing a frozen launcher would be external post-build work, an inference).

## Sources

All fetched 2026-12-10 unless noted. "Search excerpt" means the page itself was not fetched.

| Source | Used for | Flag |
| --- | --- | --- |
| [SignPath Foundation conditions](https://signpath.org/terms) | Eligibility, publisher, constraints | Verified |
| [SignPath Foundation home](https://signpath.org/), [about](https://signpath.org/about), [projects](https://signpath.org/projects) | Process, operator, accepted projects | Verified |
| [SignPath GitHub trusted build system](https://about.signpath.io/documentation/trusted-build-systems/github) | Connector checks, action inputs, pipeline policies | Verified |
| [SmartScreen reputation for Windows app developers](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) | SmartScreen, EV, Smart App Control | Verified |
| [Artifact Signing FAQ](https://learn.microsoft.com/en-us/azure/artifact-signing/faq) | Billing, no EV, custom CN/O, identity renewal | Verified |
| [Artifact Signing overview](https://learn.microsoft.com/en-us/azure/artifact-signing/overview) | FIPS 140-3 Level 3 HSMs | Verified |
| [Artifact Signing signing integrations](https://learn.microsoft.com/en-us/azure/artifact-signing/how-to-signing-integrations) | Timestamp server, three-day certificates, integrations | Verified |
| [Azure artifact-signing-action](https://github.com/Azure/artifact-signing-action) | GitHub Action, OIDC, runners | Verified |
| Artifact Signing [quickstart](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart) | Individuals in US/Canada only; 1 to 30 business days | Search excerpt |
| Artifact Signing [pricing](https://azure.microsoft.com/pricing/details/artifact-signing/) | $9.99 / $99.99 per month | Search excerpt (corroborated by the FAQ's billing statements) |
| [CA/Browser Forum Code Signing Baseline Requirements 3.11.0](https://cabforum.org/working-groups/code-signing/requirements/) | Hardware keys 2023-06-01; 460-day maximum from 2026-03-01 | Verified |
| [SSL.com eSigner pricing](https://ssl.com/guide/esigner-pricing-for-code-signing/) | Cloud-signing price tiers; 458-day enforcement | Verified (vendor price page; certificate price not shown) |
| [delvewheel README](https://github.com/adang1345/delvewheel) | Signature clearing on rewritten DLLs | Verified |
| Repository [evidence record](speech-runtime-provenance-evidence.md), U12 Authenticode check and Appendix B/D | Signature states of bundled binaries | Repository evidence run by a prior session; not re-run here |
| devclass, 2026-01-14, Artifact Signing general availability | Region and individual eligibility | Secondary; consistent with Microsoft's quickstart excerpt |
| my-ssl.com Artifact Signing pricing page (vendor sells Certum certificates) | Cross-check of price and individual restriction | Secondary; interested party |
| Sectigo reseller price (about $219/year) | Hardware-token OV price | Unverified (search summary, reseller) |
