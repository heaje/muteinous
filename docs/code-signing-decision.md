# Windows code signing: decision brief

Status: **maintainer answers to the eight questions are recorded below (2026-12-10 UTC chat form) and recorded in the decision log as the [2026-12-10 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-windows-code-signing-route-141).** All signing work is tracked in [#141](https://github.com/heaje/muteinous/issues/141); Microsoft Store/MSIX research is tracked separately in [#150](https://github.com/heaje/muteinous/issues/150). Sources were read on 2026-12-10 and are listed with a verified/unverified flag in [Sources](code-signing-decision-route-evidence.md#sources). Packaging tool, installer builder, Python runtime and VC++ prerequisite comparisons (including each tool's signing *capabilities*) belong to [#140](https://github.com/heaje/muteinous/issues/140); this brief does not duplicate them; the per-tool comparison is in [Windows packaging research](windows-packaging-research.md).

> **Navigation:** Current status, recommendations and unresolved gates remain here. Detailed methods, measurements, provenance and historical records are preserved in linked pages. Original headings are retained for compatibility; the linked sections contain the full evidence, not new approvals.

## Limits

- This is research and documentation. Nothing here authorizes buying a certificate or service, applying to a program, contacting an upstream or vendor, signing anything, or building an installer.
- It is not legal clearance and not an admission or distribution decision. Signing is orthogonal to the license, notice and provenance work ([U5–U15 and U13](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions), [licensing](licensing.md#release-time-verification)): a signature does not change any license or notice obligation and does not prove that the bytes match the public source (SignPath's origin verification is an exception, covered below).
- "Verified" below means a statement was read on the cited page. "Unverified" means inferred, taken from a secondary or search-engine summary, or not checkable without applying or contacting a vendor.

## What exists today

- [D166](architecture/decisions-governance.md#d166--version-and-publish-intentionally-through-git-tags-and-draft-github-releases): a manual workflow builds wheel and sdist from the validated SHA, then creates a **draft** GitHub Release; a human publishes. Standalone Windows installer packaging is selected only once the desktop app exists, so no installer exists yet and nothing can be signed or tested today. See [release.yml](../.github/workflows/release.yml), [release.py](../scripts/release.py) and the [release procedure](development.md#manual-builds-and-official-releases).
- Maintainer-stated context recorded in [#140](https://github.com/heaje/muteinous/issues/140) and the [evidence record](speech-runtime-provenance-evidence-release-and-provenance-followups.md#maintainer-stated-release-scope-and-vc-redistribution-terms-2026-12-10) (chat, not decision-log entries): the first release is a frozen Windows x64 / CPython 3.14 app and installer that bundles the whole locked dependency set; models are fetched on demand ([D144](architecture/decisions-speech.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse)); the first release was stated to wait for the #120 aligner replacement. Superseded 2026-12-19: the first release no longer waits for #120 (closed not planned; NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)); see the [2026-12-19 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-19-first-release-gate-and-u1-u4-ownership-120-160).
- License: Apache-2.0 for project source ([D167](architecture/decisions-governance.md#d167--license-muteinous-under-apache-20)); the installed application includes GPL components and the combined application is under GPL v3 ([#228 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-use-the-published-pyav-wheel-for-ogg-and-wavc-228)). Publisher/brand rules: [brand usage](brand-usage.md).
- Bundled-binary signature state, from the [evidence record](speech-runtime-provenance-evidence.md). The original static pass only detected signature-table presence; the [2026-12-10 read-only Authenticode check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) reports results for eleven locked-set binaries. That check reported no chain or revocation problem text and did not observe network use; it was run by a prior session and not re-run here, and U12 stays open:

| Binary | Reported state (2026-12-10) |
| --- | --- |
| Microsoft `onnxruntime.dll`, `onnxruntime_providers_shared.dll`, `onnxruntime_pybind11_state.pyd` | Valid; signer Microsoft Corporation (issuer Microsoft Code Signing PCA 2024); timestamped |
| numpy's renamed `msvcp140-<hash>.dll` | Valid; signer Microsoft Windows Software Compatibility Publisher; its signing certificate's validity ended 2024-10-16 but a Microsoft timestamp is present; the file name is not covered by the signature |
| `sherpa-onnx-core` `onnxruntime.dll` (1.28.2), `sherpa-onnx-c-api.dll`, `sherpa-onnx-cxx-api.dll`, and `_sherpa_onnx` `.pyd` | NotSigned |
| numpy `libscipy_openblas64_*.dll`, blake3 `.pyd`, protobuf `_message.pyd` | NotSigned |
| numpy's 19 `.pyd` files, CPython runtime and standard-library binaries, other wheels' binaries | Not queried |

delvewheel clears an Authenticode signature when a DLL's dependencies are name-mangled or it was linked with a non-zero `/DEPENDENTLOADFLAG` ([README, "Digital Signatures"](https://github.com/adang1345/delvewheel), verified). The evidence record infers, without establishing it, that numpy's renamed `msvcp140` name pattern suggests delvewheel use; that file still reports Valid.

Consequence: whatever route is chosen, a Muteinous bundle will contain Microsoft-signed and unsigned third-party binaries (plus CPython and standard-library binaries not yet examined). Re-signing someone else's binary with the project's certificate would make the project the vouching publisher for code it does not build; this brief assumes **only first-party binaries are signed** (installer, uninstaller, launcher executable and any compiled first-party module) and third-party files are left byte-identical so existing Microsoft signatures stay valid.

## Decision 1: sign the first release, or ship unsigned first

[Read the full retained section](code-signing-decision-route-evidence.md#decision-1-sign-the-first-release-or-ship-unsigned-first).

## Decision 2: route comparison

[Read the full retained section](code-signing-decision-route-evidence.md#decision-2-route-comparison).

## Who appears as publisher

[Read the full retained section](code-signing-decision-route-evidence.md#who-appears-as-publisher).

## SignPath Foundation eligibility check (published sources only)

[Read the full retained section](code-signing-decision-route-evidence.md#signpath-foundation-eligibility-check-published-sources-only).

## SmartScreen reputation implications by route

[Read the full retained section](code-signing-decision-route-evidence.md#smartscreen-reputation-implications-by-route).

## Fit with the D166 release workflow

[Read the full retained section](code-signing-decision-route-evidence.md#fit-with-the-d166-release-workflow).

## Recommendation

Recommendation as written before the maintainer's answers; the answers in [Maintainer answers](#maintainer-answers-chat-form-2026-12-10-utc) govern where they differ (item 3).

For a free-only budget, an individual maintainer in the US or Canada, and a first release that was gated on the #120 replacement (historical; superseded 2026-12-19, so the first release no longer waits for #120; #120 closed not planned; NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)) and the open provenance/notice items:

1. **Ship the first release unsigned**, clearly labeled, with the existing SHA-256 checksums and release-note guidance on the SmartScreen prompt. This is the route found here that stays free and could satisfy SignPath's "already released" condition (that reading is unverified, see Decision 1), and it avoids building signing infrastructure before the installer and freezer exist.
2. **Target SignPath Foundation for the first signed release**, applied for only after an unsigned installer release exists and only with explicit maintainer authorization. Prepare first, at no cost: the "Code signing policy" page, privacy statement, MFA on GitHub, installer version-resource stamping from the release tag, and a working uninstaller.
3. **Fallback if SignPath declines or later requires signed upstream DLLs**: Azure Artifact Signing, about $120 per year, which also needs the maintainer to drop the free-only constraint and accept their legal name as publisher. Do **not** buy EV (no SmartScreen advantage) or a token-based OV certificate (poor fit for hosted CI). Superseded by the maintainer's answers above: no paid fallback; releases stay unsigned if SignPath declines.
4. Sign first-party binaries only; leave third-party binaries byte-identical.
5. Reassess when the packaging tool is selected in #140 and after the first frozen build can be observed under SmartScreen and Smart App Control. The first frozen build must be tested on a Windows 11 machine with Smart App Control enabled, for the installer as well as the bundled DLLs and `.pyd` files.

What would change this: a requirement that stable releases be signed (then pay for Azure now), SignPath rejecting the unsigned-DLL bundle, or evidence that unsigned installers are blocked for a material share of users, including by Smart App Control.

## Questions only the maintainer can answer

Answered in [Maintainer answers](#maintainer-answers-chat-form-2026-12-10-utc); kept as asked.

1. Is an unsigned first release acceptable for all channels, or only alpha/beta with stable required to be signed?
2. Is spending about $120 per year acceptable as a fallback if SignPath declines? If not, is "unsigned indefinitely" acceptable?
3. Is "SignPath Foundation" acceptable as the publisher users see, rather than your own legal name?
4. Will you act as author, reviewer and approver under SignPath's role model, publish those names on a public code signing policy page and enable MFA? Is a single-person team acceptable to you if SignPath accepts it?
5. When, and under what authorization, may an application to SignPath (a separate counterparty from the #105 upstream-inquiry decision) be made?
6. Should the Microsoft Store/MSIX channel be considered at all (needs a D166 amendment)?
7. How much risk is acceptable that SignPath later requires signed third-party DLLs, given the unsigned sherpa-onnx, OpenBLAS, blake3 and protobuf binaries (U5, U7, U12)?
8. Do you want to wait for #140 outcomes before recording any decision, or record the route now and the workflow amendment later?

## Maintainer answers (chat form, 2026-12-10 UTC)

| # | Answer | Implication recorded here |
| --- | --- | --- |
| 1 | Unsigned for all channels, including stable | No signing work is required before the first release; the first stable release may ship unsigned. Release notes must explain the SmartScreen prompt, and the Smart App Control test on the first frozen build stays a required check |
| 2 | No spend; unsigned indefinitely if SignPath declines | Azure Artifact Signing and paid commercial routes are out of consideration for now. If SignPath declines, releases stay unsigned |
| 3 | SignPath Foundation as publisher is acceptable | Users would see "SignPath Foundation" rather than the maintainer's name |
| 4 | Need to know whether SignPath accepts a one-person team first | Open. Published sources do not answer it; learning it requires an inquiry to SignPath, which answer 5 does not yet authorize. It blocks only the application step |
| 5 | Not authorized yet; revisit after an unsigned installer release exists | No application or inquiry to SignPath may be made now |
| 6 | Worth evaluating the Microsoft Store/MSIX channel (needs a D166 amendment) | Not researched in this brief. Tracked as research-only issue [#150](https://github.com/heaje/muteinous/issues/150); any adoption needs a separate decision and a D166 amendment |
| 7 | Accept the risk that SignPath later requires signed third-party DLLs; fall back then | Fallback is answer 2 (unsigned), not a paid route |
| 8 | Record the route now; amend D166 and the workflow later | The route is recorded as the 2026-12-10 amendment in the decision log. Workflow changes are not written; they are tracked in [#141](https://github.com/heaje/muteinous/issues/141) |

## Preparation status (2026-12-23)

Written, with no application, contact, signing, purchase or workflow change: the [code signing policy](code-signing-policy.md), the [privacy statement](privacy.md) and the [unsigned release wording](release-notes-unsigned-windows.md). The [SignPath Foundation conditions](https://signpath.org/terms) were re-read on 2026-12-23; the page labels its code of conduct a draft.

**Telemetry finding.** The hash-pinned Windows x64 wheels in [uv.lock](../uv.lock) (`onnxruntime` 1.32.0, `sherpa-onnx` and `sherpa-onnx-core` 2.0.4) were downloaded and inspected without executing them. Their `onnxruntime.dll` files and `onnxruntime_pybind11_state.pyd` contain ONNX Runtime's Windows (ETW) telemetry support; no wheel binary showed a networking library import. The 1.32.0 [privacy notice](https://github.com/microsoft/onnxruntime/blob/v1.32.0/docs/Privacy.md) says official releases use the 1DS SDK over HTTPS, but the inspected binaries showed no collector address or `ORT_DISABLE_TELEMETRY` string. Network traffic was not captured. The "Respect privacy" row in the [route evidence](code-signing-decision-route-evidence.md#signpath-foundation-eligibility-check-published-sources-only) predates this finding.

SignPath's conditions require software that transfers collected user data to systems the user did not specify to describe this in a privacy policy, show the policy during installation and offer installation options to disable it. Whether this telemetry counts is SignPath's interpretation and is unverified. The maintainer decided on 2026-12-23 that it is to be turned off, and [PR #225](https://github.com/heaje/muteinous/pull/225) does so: the runtime's disable call on both copies, plus the internal `ORT_RUNNING_UNIT_TESTS=1` setting for the `onnxruntime` package, which a new version could silently ignore. A local trace showed no events. A trace session started while the app is running can still turn the `sherpa-onnx` copy's telemetry back on until the next model load.

Still open before any application, none of it authorized here:

- An unsigned installer release, including an uninstaller and consistent product name and version metadata.
- MFA on GitHub (maintainer action), and whether SignPath accepts a one-person team.
- The attribution SignPath asks for on the policy page, "Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org)". It is deliberately not on that page while nothing is signed or accepted; when SignPath expects it to appear is unverified.
- The Smart App Control test on the first frozen build.

## Draft decision record (superseded by the decision-log amendment; kept for history)

> **Draft decision: Windows code signing route (number assigned on adoption).** The first Windows release, including stable, may ship unsigned and is labeled as such; the SHA-256 checksums are the integrity evidence, and release notes explain the SmartScreen and Smart App Control behavior. The maintainer's intended route for later signed releases is SignPath Foundation (publisher shown: SignPath Foundation), pursued only after an unsigned installer release exists and only with separate explicit authorization to apply or inquire; no paid route is adopted, and if SignPath declines or later requires signed third-party binaries, releases stay unsigned. Only first-party binaries would be signed; third-party binaries are left unmodified. Signing, if adopted, happens in CI after the installer build and before the draft release is created, is approved by a human, and does not replace the D166 human publication gate. Checksums are computed over signed artifacts. Signing is orthogonal to license, notice and provenance obligations (U5–U15). A signed artifact remains subject to the release-time verification in docs/licensing.md: unresolved obligations for that artifact still block redistribution. Adopting this requires amending D166 and the release workflow; no purchase, application, inquiry or signing is authorized by this record. Open: whether SignPath accepts a one-person team, and whether to evaluate a Microsoft Store/MSIX channel (now [#150](https://github.com/heaje/muteinous/issues/150)).

## Sources

[Read the full retained section](code-signing-decision-route-evidence.md#sources).

