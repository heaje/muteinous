# Speech runtime and converted-model provenance evidence (#105)

Evidence record for [#105](https://github.com/heaje/muteinous/issues/105), collected 2026-12-05 against main `f535dde` (Windows x64, CPython 3.14 wheel set locked in [uv.lock](../uv.lock)). It supplements the [licensing inventory](licensing-inventory.md) and the [metadata-only checkpoint](https://github.com/heaje/muteinous/blob/b4b44a3cefff63ee6a9bd060b19d277d8190d7a7/.agents/handoffs/issue-105.md).

**This is evidence, not legal clearance.** No clearance, waiver or admission is claimed. Affected production admission and distribution stay blocked until the unresolved items below are resolved by the maintainer under [D167–D171](architecture/decisions-governance.md#d167--license-muteinous-under-apache-20) and the [licensing policy](licensing.md#release-time-verification). This record does not change the manifest, lock or decision log; the [coordination register](../.agents/current-state.md) and [decision-coverage](architecture/decision-coverage.md) rows point to it and summarize its findings.

**Status clarification (2026-12-17):** The preceding historical statement does not impose independent legal review. No artifact admission/distribution decision is made by this evidence record; the maintainer decides per exact artifact and records license facts, notices and accepted residual risk under the [per-artifact licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). Technical and provenance/authenticity/hash evidence and license-imposed duties remain applicable.

Where the unresolved-item register below or its retained appendices use “legal review” or “for legal review,” read this as outstanding license facts/obligations for the maintainer's per-artifact decision, not a requirement for independent legal review. Current ownership is recorded in the [2026-12-23 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210); the listed owners are #140, #161, #209 and #210. The 2026-12-19 U1–U4 assignment to #160 is superseded as to ownership only.

In this record, “coordinator” means the AI agent session that ran the work, and “maintainer” means the repository owner.

> **Navigation:** Current status, recommendations and unresolved gates remain here. Detailed methods, measurements, provenance and historical records are preserved in linked pages. Original headings are retained for compatibility; the linked sections contain the full evidence, not new approvals.

## Method and limits

- **Authorized acquisition only:** the eight Windows x64 wheels already pinned in `uv.lock`, and the two pinned wav2vec2 files from the exact pinned revision. Each was checked against its pinned SHA-256 (and size) and staged outside the repository. No other download, install or dependency/manifest change (2026-12-05 scope; later acquisitions are recorded in the addendum and U8 sections).
- **No downloaded artifact was executed** (only local parsing scripts were run, with `python -I`; 2026-12-05 scope; later maintainer-authorized import/session tests are recorded in [U8 tests](speech-runtime-provenance-evidence-binary-review.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10)). No third-party binary, ONNX Runtime session, or downloaded module was executed/imported in this 2026-12-05 work. Wheels were extracted by a path-validating extractor into empty directories and parsed statically with a small standard-library PE parser (machine, timestamps, import/delay-import/export tables, CodeView path, version-resource strings, Authenticode table presence, string scans). The ONNX file was parsed with a minimal protobuf wire reader (no `onnx` package).
- **Observer:** every item in the original evidence pass was observed directly by the coordinator on 2026-12-05 (downloads, hashes, parsing, web fetches). No subagent-reported evidence is included in that 2026-12-05 scope; the later U8 tests and static-follow-up section include worker-run evidence reviewed by the coordinator. Independent review history is in the pull request, not in this file.
- **Not covered in the 2026-12-05 scope:** Linux/macOS wheels and any other Python/ABI variant; runtime loader behavior (the later, separately authorized U8 tests are recorded [here](speech-runtime-provenance-evidence-binary-review.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10)); the Parakeet and whisper.cpp artifacts; Authenticode signatures were detected by table presence and issuer strings, **not** cryptographically verified in that pass (see the later [2026-12-10 read-only signature check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) for four Microsoft-signed files); license-text scans are keyword heuristics, not a component-by-component license review.
- Web pages are dated snapshots. A current upstream page does not prove what ran historically.

## Findings and discrepancies at a glance

| # | Finding | Basis |
| --- | --- | --- |
| F1 | The pinned wav2vec2 `onnx/model.onnx` is **FP32**, not int8. The manifest label `precision="int8"` for `wav2vec2-base-960h-onnx` is inaccurate. Corrected to `fp32` on 2026-12-23 (U4). | Static parse: 219 FLOAT initializers (94,396,454 parameters), 10 INT64, no INT8/UINT8 initializers, no quantize ops. The upstream converted repository separately contains an unpinned `onnx/model_int8.onnx`. |
| F2 | The converted repository declares **no license** and ships no LICENSE/NOTICE; the base card declares Apache-2.0 in metadata only. | Pinned README, API metadata, tree listing. |
| F3 | The exact converter revision and run are **not established**. A candidate Space revision is recorded. | Space commit history; the converted repo records no revision. |
| F4 | The two ONNX Runtime builds are **different versions from different builders**: 1.32.0 carrying a Microsoft Authenticode table (`onnxruntime` wheel; not cryptographically verified in the original pass; a later [2026-12-10 check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) reports the signature valid) versus a third-party rebuild of 1.28.2 without an Authenticode table (`sherpa-onnx-core` wheel). | PE version resources, hashes, signature table, embedded build paths. |
| F5 | The Python `onnxruntime` pybind module appears to **embed its own ORT implementation** and does not import `onnxruntime.dll`; the sherpa module and C API DLL **import `onnxruntime.dll` by name**. Which DLL the loader binds at runtime was not tested in the 2026-12-05 scope; later U8 tests are recorded [here](speech-runtime-provenance-evidence-binary-review.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10) and in the [2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210). | Import tables and string scans. |
| F6 | The `sherpa-onnx-core` wheel contains a Microsoft-derived `onnxruntime.dll` and build-path references to third-party source trees (linkage not verified) but ships **no LICENSE, NOTICE or ThirdPartyNotices**. It also installs three DLLs a second time under `Scripts/`. | Wheel listing and RECORD. |
| F7 | `flatbuffers` ships no license file in its wheel. `blake3`, `protobuf`, `packaging`, `numpy`, `onnxruntime`, `sherpa-onnx` ship license files. | Wheel listings (Appendix C). |
| F8 | No espeak-ng source paths, `espeak_ng` symbols or exported symbols were found by string scan in the sherpa-onnx 2.0.3 Windows binaries (the only espeak-ng strings are deprecation messages saying it is no longer used), and upstream removed espeak-ng in the 2.0 line; absence of statically linked stripped code is not proven. | CHANGELOG, `CMakeLists.txt` at the tag, binary strings. Static evidence only. |
| F9 | `github.com/microsoft/onnxruntime` (repo, tags, raw files, API) returned 404 on 2026-12-05, so the source for Microsoft build `fab30a4` could not be inspected. Cause unknown. Source availability was re-checked on 2026-12-09 (see the addendum, U6); the cause of the 2026-12-05 404 remains unknown. | Direct fetches; also `microsoft/onnxruntime-genai`. |
| F10 | `numpy` bundles an OpenBLAS DLL whose license file lists a GPL-3.0-or-later WITH GCC-exception-3.1 runtime component, and a renamed Microsoft VC++ runtime DLL. | numpy LICENSE.txt, PE version resource. |

## wav2vec2 converted model

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#wav2vec2-converted-model).

### Pinned identity (manifest versus recomputed)

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#pinned-identity-manifest-versus-recomputed).

### Repository state at the pin (fetched 2026-12-05)

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#repository-state-at-the-pin-fetched-2026-12-05).

### Static ONNX parse of the pinned `model.onnx`

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#static-onnx-parse-of-the-pinned-modelonnx).

### Base model and training data

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#base-model-and-training-data).

### Converter evidence (candidate only)

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#converter-evidence-candidate-only).

### Apache-2.0 obligations that would apply if the base weights are redistributed (§4, fetched from [apache.org](https://www.apache.org/licenses/LICENSE-2.0.txt))

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#apache-20-obligations-that-would-apply-if-the-base-weights-are-redistributed-4-fetched-from-apacheorg).

### wav2vec2 aligner identity and runtime record (2026-12-23, #209)

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#wav2vec2-aligner-identity-and-runtime-record-2026-12-23-209).

## Runtime Python dependency graph

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#runtime-python-dependency-graph).

### Lock verification and declared licenses

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#lock-verification-and-declared-licenses).

## The two ONNX Runtime builds

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#the-two-onnx-runtime-builds).

## sherpa-onnx 2.0.3 native code

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#sherpa-onnx-203-native-code).

## Other native components

[Read the full retained section](speech-runtime-provenance-evidence-artifact-details.md#other-native-components).

## Unresolved items and restrictions

**Tracking after #105 closure:** U1–U4 were with [#120](https://github.com/heaje/muteinous/issues/120) (closed not planned 2026-12-19; NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)), then assigned to #160 by the [2026-12-19 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-19-first-release-gate-and-u1-u4-ownership-120-160). The [2026-12-23 ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210) now assigns U1–U4 to [#209](https://github.com/heaje/muteinous/issues/209); U16 and non-frozen U8 recognizer construction, inference and loader work to [#210](https://github.com/heaje/muteinous/issues/210); U5, U7, U9, U12, U13 and U14 to [#140](https://github.com/heaje/muteinous/issues/140). U6 has no separate work remaining after source access confirmation on 2026-12-09; binary authenticity/correspondence is U12 work under #140. U10, U15, frozen U8, exact-bundle notices/authenticity and release-time disposition remain with #140. [#161](https://github.com/heaje/muteinous/issues/161) tracks applicable later-platform U11 and native CPU inference without expanding first-release scope. [#141](https://github.com/heaje/muteinous/issues/141) tracks signing only, not provenance clearance. Replacement-specific admission is not a first-release gate. **Superseded:** U13's separate/independent legal-review requirement is removed by the [2026-12-17 per-artifact maintainer licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision). U13 remains open for exact-artifact license facts, notices, provenance/authenticity and the maintainer's release-time decision; no clearance, waiver or admission is established. All technical and license-imposed obligations below remain controlling, and issue closure is not an admission decision.

**2026-12-21 reconciliation:** See [retained #160 reconciliation](speech-runtime-provenance-evidence-160-reconciliation.md). All U-rows remain open. Binary-level evidence in this record covers sherpa-onnx/core 2.0.3 and blake3 1.0.11, while the lock now selects 2.0.4 / 1.0.12.

**2026-12-22 maintainer decision:** Under the [2026-12-17 per-artifact amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision), the maintainer chose option 2 for the first release: accept only the exact `onnxruntime.dll` from `sherpa-onnx-core` 2.0.4 (17,799,168 B; SHA-256 `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25`; ORT 1.28.2 rebuild; `git-commit-id=33ca962`). The 2026-12-05 development-use-only distribution restriction is lifted for that file only; a different DLL/hash requires a new decision. This is not coordinator clearance and establishes no license, provenance or notice conclusion. License-imposed duties and provenance/authenticity/expected-hash verification are not waived. Accepted residual risks include the builder repository's lack of a declared license, unknown/unobtainable build run and inputs (upstream contact remains barred), unsigned DLL, no license/notice file in the core wheel, and unassessed sufficiency of archive notices. #140 owns assembling the release-time identity/hash, license facts, notices to ship and residual-risk statement. U5 remains open for provenance and notices; U14/U15 notices (including MPL-2.0/Eigen and any corresponding-source offer), U7/U9 for other sherpa binaries, blake3 notices, frozen-layout tests and DLL load order with Microsoft's separate `onnxruntime.dll` remain open.

**2026-12-23 maintainer decision (U16):** on-demand download and use of the exact pinned Parakeet files is accepted with stated unknowns; see the [verbatim decision and dispositions](#parakeet-u16-maintainer-decision-2026-12-23).

**2026-12-23 maintainer decision (#209):** For the pinned wav2vec2 files, the maintainer accepted on-demand download and use, not bundling, with the unknowns in U1–U3, and approved the U4 label correction. The exact wording, scope and limits are in the [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209); identity and runtime versions are in the [record](speech-runtime-provenance-evidence-artifact-details.md#wav2vec2-aligner-identity-and-runtime-record-2026-12-23-209). This is not legal clearance and waives no license duty.

**2026-12-23 load-order test (#210):** both runtimes were loaded in one process in both orders and passed ([record](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210)). Only the accepted sherpa-core `onnxruntime.dll` was loaded. For an ordinary venv this supersedes the statement above that DLL load order with Microsoft's `onnxruntime.dll` remains open; frozen layouts stay open with #140.

Nothing below is resolved, waived or cleared by this document beyond the dated maintainer decisions it records. The earlier production-admission block on the wav2vec2 artifact is superseded only for on-demand download and use of the exact pinned files; bundling, mirroring and redistribution are not covered. Redistribution of the sherpa-onnx-core ONNX Runtime build remains **blocked** except for the exact artifact accepted by the 2026-12-22 maintainer decision above (SHA-256 `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25`); U5 provenance/notices and applicable obligations remain open. Any other bundled/frozen distribution of the wheel set remains **blocked**. For the Parakeet model files (U16), see the [2026-12-23 maintainer decision](#parakeet-u16-maintainer-decision-2026-12-23); it is an acceptance with stated unknowns, not clearance.

Maintainer decisions of 2026-12-05 are recorded in U1, U4, U5 and U8 and in the [#105 comment](https://github.com/heaje/muteinous/issues/105#issuecomment-7449834035). They narrow the next steps; they do not resolve any item.

| ID | Unresolved item | Why unresolved / what would resolve it |
| --- | --- | --- |
| U1 | License and terms of the **converted weights** | Converted repo has no license metadata/file; base license is card metadata only. Maintainer decision 2026-12-05: no upstream inquiry and no hosted or self-converted model for now; the aligner is to be replaced, starting with research in [#116](https://github.com/heaje/muteinous/issues/116). The pinned artifact stays blocked for production admission. The manifest's `license_id="Apache-2.0"` records the base model's declaration, not a verified license of the converted bytes. **Disposition 2026-12-23:** unknown accepted for on-demand download and use of the exact files, not bundled ([#209 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209)); no license was established. For that use only, this supersedes the production-admission block stated earlier in this row. |
| U2 | **Converter revision and terms for the actual run** | Candidate Space revision `1c2d5266b0…` recorded, not proven; converter dependency licenses (transformers.js 3.7.1 script, optimum, torch, onnx, onnxslim) unexamined. **Disposition 2026-12-23:** unknown accepted with the same scope ([#209 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209)); nothing further was verified. |
| U3 | **LibriSpeech (CC BY 4.0) attribution** flow-through to the weights | Not assessed; base card gives no attribution statement. **Disposition 2026-12-23:** unassessed status accepted with the same scope ([#209 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209)). |
| U4 | Manifest label `precision="int8"` for an FP32 file (F1) | Maintainer decision 2026-12-05: leave the label and document the discrepancy (this record); revisit with an aligner replacement (research in [#116](https://github.com/heaje/muteinous/issues/116); implementation not authorized). 120-D15 (2026-12-07; [replacement-aligner interview amendment](architecture/decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120)) says to coordinate baseline FP32 label disposition with the replacement transition; it does not decide a correction. The label is unchanged and U4 remains open. Correcting it would require widening the `Precision` literal in `manifest.py` and changes the identity/signature under D46. Not changed here. **Resolved 2026-12-23:** the maintainer approved the correction; the manifest now says `fp32` ([#209 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209), [record](speech-runtime-provenance-evidence-artifact-details.md#wav2vec2-aligner-identity-and-runtime-record-2026-12-23-209)). This supersedes the preceding history of leaving the label. |
| U5 | **Provenance and notices of the sherpa-core ORT 1.28.2 DLL** | Third-party rebuild; the wheel DLL is byte-identical to the DLL in the hash-pinned archive, and the archive notices were read (see [Addendum U5](speech-runtime-provenance-evidence-source-review.md#u5--sherpa-onnx-core-ort-1282-source-and-recipe-facts-only) and the [authorized static follow-up](speech-runtime-provenance-evidence-binary-review.md#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries)). No Authenticode table; no LICENSE/ThirdPartyNotices in the wheel; builder repo has no declared license. Which workflow run and inputs produced the archive, build authenticity, and whether notices satisfy distribution obligations remain open. Maintainer decision 2026-12-05: development use only; distribution stays blocked until notices are resolved. Superseded for the exact artifact (SHA-256 `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25`) by the maintainer's 2026-12-22 decision (see the dated paragraph above); U5 remains open for provenance and notices. The [Appendix D exact-binary notice map](speech-runtime-provenance-evidence-inventory.md#d-exact-binary-notice-map-windows-x64-cpython-314-locked-set-2026-12-10-utc) records the installed-vs-archive notice comparison. |
| U6 | **Microsoft ORT 1.32.0 source/tag/commit accessibility** (F9 records a prior 404) | Source availability was confirmed 2026-12-09 (see [Addendum U6](speech-runtime-provenance-evidence-source-review.md#u6--microsoft-ort-1320-source-accessibility)); no separate work remains. Binary authenticity and build correspondence remain open under U12 with [#140](https://github.com/heaje/muteinous/issues/140). The wheel's own LICENSE and ThirdPartyNotices are present. |
| U7 | Licenses/notices of **compiled-in sherpa components** (including kaldifst, kaldi-decoder, kaldi-hmm-gmm, kaldi-native-fbank, kaldi_native_io, simple-sentencepiece, openfst, fastcluster and nlohmann/json) | [Addendum U7](speech-runtime-provenance-evidence-source-review.md#u7--compiled-in-sherpa-components-source-recipe-disposition) and the [authorized static follow-up](speech-runtime-provenance-evidence-binary-review.md#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries) record binary-tied component markers; utf8proc, kissfft and Eigen presence remains undetermined. Component licensing/notices remain open, and no notice file ships with either sherpa wheel. The [Appendix D exact-binary notice map](speech-runtime-provenance-evidence-inventory.md#d-exact-binary-notice-map-windows-x64-cpython-314-locked-set-2026-12-10-utc) summarizes marker and notice evidence; U7 remains open. |
| U8 | **Loader/DLL duplicate** (F5, F6) | Maintainer-authorized import and CPU-session tests in an ordinary venv are recorded in [U8 loader and session tests (2026-12-10)](speech-runtime-provenance-evidence-binary-review.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10): imports succeeded, sherpa loaded its own 1.28.2 `onnxruntime.dll`, and synthetic plus pinned wav2vec2 ONNX sessions ran without loading the onnxruntime wheel's `capi\onnxruntime.dll`. This does not establish other providers/options, Parakeet/sherpa recognizer behavior, or loader behavior in a frozen layout; omitting `capi\onnxruntime.dll` from a bundle is not established beyond these tests. Consolidation options are in the [105-D05 research](https://github.com/heaje/muteinous/blob/4e9d85c2648254dd1ef63c3bd08de2938e3f767b/.agents/handoffs/issue-105.md#105-d05--consolidation-feasibility-maintainer-authorized-research-only); none is adopted. Maintainer decision 2026-12-05 restricted then-unauthorized execution; the later authorization covered only the specific import and session tests recorded here. The frozen-layout check, including whether `capi\onnxruntime.dll` can be omitted and how sherpa's by-name import resolves, is deferred to build work tracked in [#140](https://github.com/heaje/muteinous/issues/140), is not covered by the recorded authorization, and requires separate maintainer authorization. Parakeet/sherpa recognizer and broader tests also remain outside the recorded authorization. **2026-12-23 ([#210](https://github.com/heaje/muteinous/issues/210)):** under a separately approved plan, recognizer construction and one inference on sherpa-onnx 2.0.4 [passed](#parakeet-recognizer-load-and-inference-test-2026-12-23-utc-210); the [2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210) then passed with both runtimes in one process in both orders. The non-frozen portion is recorded; frozen layouts, including the duplicate-DLL question there, remain open under [#140](https://github.com/heaje/muteinous/issues/140). |
| U9 | Missing license files in `flatbuffers` and `sherpa-onnx-core`; blake3 Rust-crate notices | [Addendum U9](speech-runtime-provenance-evidence-source-review.md#u9--where-missing-license-text-can-be-obtained-source-only) identifies public license sources; the authorized [static follow-up](speech-runtime-provenance-evidence-binary-review.md#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries) confirms the core wheel still ships no LICENSE or notices. Whether the archive’s LICENSE and notices satisfy any obligation is unassessed, and blake3 notices remain open. The [Appendix D exact-binary notice map](speech-runtime-provenance-evidence-inventory.md#d-exact-binary-notice-map-windows-x64-cpython-314-locked-set-2026-12-10-utc) summarizes installed license-text gaps; U9 remains open. |
| U10 | numpy OpenBLAS/GCC-runtime notices and the renamed MSVC runtime; VC++ runtime requirement of ORT | [Maintainer-stated scope and VC++ terms (2026-12-10)](speech-runtime-provenance-evidence-release-and-provenance-followups.md#maintainer-stated-release-scope-and-vc-redistribution-terms-2026-12-10) records the stated frozen Windows x64/CPython 3.14 bundle scope and coordinator review of the Microsoft Learn redistribution pages, the VS 2022/2026 REDIST lists, and the VC++ v14 Redistributable and Runtime license. The Visual Studio Community edition terms, not read in the earlier evidence pass, were re-read on 2026-12-10. The VC++ license text is silent on install-time downloads; whether permission extends to this flow remains for legal review. In 2026-12-10 UTC chat, the maintainer stated an install-time prerequisite plan, not shipping Microsoft's redistributable package; this is not a D-numbered design. The maintainer stated in 2026-12-10 chat that they held no Visual Studio license; this historical self-report is not independently verified or an assertion of current status, and this record does not rely on that grant. CPython's `vcruntime140.dll` provenance/right to bundle and the renamed NumPy DLL remain open for build design and legal review; the [U12 read-only signature check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) reports the renamed DLL's Authenticode signature as Valid, indicating signed content integrity and signer, but does not cover the new filename or resolve whether renaming matters under any redistribution grant. The [U10 public-source review](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u10-microsoft-runtime-dlls-public-source-review-2026-12-10-utc) is recorded; U10 stays open. The Python runtime options, the install-time VC++ flow and options for the NumPy `msvcp140` and CPython `vcruntime140.dll` questions are compared in [windows-packaging-research.md](windows-packaging-research.md); both DLL questions remain open. |
| U11 | **Linux/macOS binaries**, other Python versions, free-threaded wheels, other Windows ABIs | Not audited; first stated release pass is Windows x64 / CPython 3.14 only. |
| U12 | Authenticity beyond hash-matching the lock; the [2026-12-10 read-only signature check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) reports Authenticode Valid for `onnxruntime.dll`, `onnxruntime_providers_shared.dll`, `onnxruntime_pybind11_state.pyd`, and NumPy's renamed `msvcp140-<hash>.dll`; the other seven queried binaries are NotSigned. The PyPI provenance endpoint returned HTTP 404 for each exact filename rechecked 2026-12-10 UTC: `onnxruntime-1.32.0-cp314-cp314-win_amd64.whl`, `sherpa_onnx-2.0.3-cp314-cp314-win_amd64.whl`, and `sherpa_onnx_core-2.0.3-py3-none-win_amd64.whl` (see [U12 recheck](speech-runtime-provenance-evidence-source-review.md#u12--2026-12-10-pypi-file-provenance-endpoint-recheck)). U12 stays open. The code-signing route is recorded in the [2026-12-10 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-windows-code-signing-route-141) and tracked in [#141](https://github.com/heaje/muteinous/issues/141); see the [decision brief](code-signing-decision.md). | Independent verification if distribution is planned. |
| U13 | **Artifact-specific licensing decision and release record** | **Superseded as to independent review:** the 2026-12-17 amendment removes the separate/independent legal-review requirement. The maintainer decides admission/distribution for the exact artifact and intended use, and records artifact identity/version/hash, available license facts/evidence, required notices/actions and accepted residual risk in the release-time record. No such record or admission is established here. The amendment does not waive license-imposed duties or provenance, authenticity and expected-hash verification; U13 remains open for the exact-artifact record and decision. |
| U14 | **MPL-2.0-covered components** in the ONNX Runtime wheel's `ThirdPartyNotices.txt` | [Addendum U14](speech-runtime-provenance-evidence-source-review.md#u14--mpl-20-components-in-the-ort-notices), [authorized static follow-up](speech-runtime-provenance-evidence-binary-review.md#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries), and [2026-12-10 source-header follow-up](speech-runtime-provenance-evidence-binary-review.md#u14-source-header-follow-up-2026-12-10-observed) record the 1.28.2 Eigen notice/source pin, Eigen DLL marker, and explicit MPL-2.0 headers in two cited source files. Full covered file set, binary correspondence, corresponding source and legal/distribution implications remain unassessed; the Microsoft 1.32.0 wheel binaries were not scanned. The [Appendix D exact-binary notice map](speech-runtime-provenance-evidence-inventory.md#d-exact-binary-notice-map-windows-x64-cpython-314-locked-set-2026-12-10-utc) summarizes the installed notice and binary-mapping limits; U14 remains open. |
| U15 | Freezer/installer tooling (including bootloader and installer-builder) licenses | Compared in [Windows packaging, Python runtime and VC++ prerequisite research](windows-packaging-research.md) (2026-12-10 UTC; public-page review, no binary obtained or run), which records a coordinator recommendation and the maintainer's planning choices, not formal decision-log entries. D166 selects standalone Windows installer packaging to be added only when the desktop app exists; it does not select a tool. Exact tool, bootloader/stub, compiler/toolchain and plugin versions, hashes and injected-code notices for the final build remain open in build-dependent work tracked in [#140](https://github.com/heaje/muteinous/issues/140). |
| U16 | Parakeet model artifact license and provenance | The [2026-12-10 UTC public-page review](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u16-parakeet-model-artifact-public-page-review-2026-12-10-utc) narrows the item: the pinned conversion repository and NVIDIA model card both declare CC BY 4.0, but the exact-file lineage and quantization method, training-data license flow-through, and attribution/redistribution analysis remain open for legal review. U16 remains open under [#210](https://github.com/heaje/muteinous/issues/210). **Superseded as to disposition by the [2026-12-23 maintainer decision](#parakeet-u16-maintainer-decision-2026-12-23):** on-demand download and use accepted with the existing attribution; the remaining questions are accepted unknowns, not verified or cleared. |

### Parakeet U16 maintainer decision (2026-12-23)

The maintainer's decision under the [per-artifact licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision), recorded verbatim for [#210](https://github.com/heaje/muteinous/issues/210):

> I accept downloading on demand and using the pinned Parakeet files under their declared CC BY 4.0 licence, with the existing attribution. Accepted unknowns: how exactly the files were produced, whether training-data licences carry through, and whether attribution and redistribution duties are fully met.

**Exact artifact.** `csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8` at revision `84b478d541cdbf0c296a7ab5f1e20a6f8f998114`: `encoder.int8.onnx` (652,282,309 B; SHA-256 `92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b`), `decoder.int8.onnx` (7,257,753 B; `4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41`), `joiner.int8.onnx` (1,739,080 B; `77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428`) and `tokens.txt` (9,384 B; `ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d`). A different file or revision needs a new review; this evidence does not carry over.

**Existing attribution** (the manifest's `attribution` string, also in the [speech guide](speech-recognition.md#pinned-model-artifacts-and-provenance)): "NVIDIA parakeet-tdt-0.6b-v2; int8 ONNX conversion by sherpa-onnx/k2-fsa." Application code does not currently display this string; no display was added.

**Limits.** A recorded acceptance is not legal clearance and waives no license duty, and no provenance, authenticity or expected-hash check. The accepted wording covers downloading on demand and using the files. Muteinous still does not bundle or host them (D144), and this record decides nothing about doing so.

| #210 item | Disposition |
| --- | --- |
| U16: training-data license flow-through | Accepted unknown. |
| U16: exact run, NeMo/torch versions and checkpoint revision that produced the files | Accepted unknown (how exactly the files were produced); the [public-source observations](speech-runtime-provenance-evidence-160-reconciliation.md#u16--parakeet-model-provenance) stay inferences. |
| U16: whether the app or docs must show attribution | Existing attribution kept; whether attribution duties are fully met is an accepted unknown. |
| U16: redistribution and download terms | On-demand download and use accepted under the declared CC BY 4.0; whether redistribution duties are fully met is an accepted unknown. |
| U8 (non-frozen): recognizer construction, inference and loading on sherpa-onnx 2.0.4 | [Tested 2026-12-23](#parakeet-recognizer-load-and-inference-test-2026-12-23-utc-210): passed on one Windows x64 machine, CPU. Frozen layout stays with [#140](https://github.com/heaje/muteinous/issues/140). |
| U8 (non-frozen): both ONNX Runtime packages in one process and DLL load order | [Tested 2026-12-23](#two-runtime-load-order-test-2026-12-23-utc-210) in both orders: passed, and only the accepted sherpa-core `onnxruntime.dll` was loaded. One Windows x64 venv, CPU; frozen layout stays with [#140](https://github.com/heaje/muteinous/issues/140). |

## Addendum 2026-12-09: source and recipe review (#105)

[Read the full retained section](speech-runtime-provenance-evidence-source-review.md#addendum-2026-12-09-source-and-recipe-review-105).

### U6 — Microsoft ORT 1.32.0 source accessibility

[Read the full retained section](speech-runtime-provenance-evidence-source-review.md#u6--microsoft-ort-1320-source-accessibility).

### U5 — sherpa-onnx-core ORT 1.28.2 source and recipe facts only

[Read the full retained section](speech-runtime-provenance-evidence-source-review.md#u5--sherpa-onnx-core-ort-1282-source-and-recipe-facts-only).

### U7 — compiled-in sherpa components: source-recipe disposition

[Read the full retained section](speech-runtime-provenance-evidence-source-review.md#u7--compiled-in-sherpa-components-source-recipe-disposition).

### U14 — MPL-2.0 components in the ORT notices

[Read the full retained section](speech-runtime-provenance-evidence-source-review.md#u14--mpl-20-components-in-the-ort-notices).

### U9 — where missing license text can be obtained (source only)

[Read the full retained section](speech-runtime-provenance-evidence-source-review.md#u9--where-missing-license-text-can-be-obtained-source-only).

### U12 — 2026-12-10 PyPI file provenance endpoint recheck

[Read the full retained section](speech-runtime-provenance-evidence-source-review.md#u12--2026-12-10-pypi-file-provenance-endpoint-recheck).

### Follow-up 2026-12-09: authorized static review of the 1.28.2 archive and sherpa binaries

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries).

#### U5 result (observed)

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#u5-result-observed).

#### U7 result: binary-tied observations (observed)

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#u7-result-binary-tied-observations-observed).

#### U14 result

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#u14-result).

#### U14 source-header follow-up (2026-12-10; observed)

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#u14-source-header-follow-up-2026-12-10-observed).

### Not changed / still needs authorization

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#not-changed--still-needs-authorization).

### U8 maintainer-authorized loader and session tests (2026-12-10)

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10).

### Parakeet recognizer load and inference test (2026-12-23 UTC, #210)

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#parakeet-recognizer-load-and-inference-test-2026-12-23-utc-210).

### Two-runtime load-order test (2026-12-23 UTC, #210)

[Read the full retained section](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210).

### Maintainer-stated release scope and VC++ redistribution terms (2026-12-10)

[Read the full retained section](speech-runtime-provenance-evidence-release-and-provenance-followups.md#maintainer-stated-release-scope-and-vc-redistribution-terms-2026-12-10).

### U16 Parakeet model artifact: public-page review (2026-12-10 UTC)

[Read the full retained section](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u16-parakeet-model-artifact-public-page-review-2026-12-10-utc).

### U10 Microsoft runtime DLLs: public-source review (2026-12-10 UTC)

[Read the full retained section](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u10-microsoft-runtime-dlls-public-source-review-2026-12-10-utc).

### U12 Authenticode signature check (2026-12-10 UTC)

[Read the full retained section](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc).

## Reproduction notes

[Read the full retained section](speech-runtime-provenance-evidence-inventory.md#reproduction-notes).

## Appendix: hashes and file inventory

[Read the full retained section](speech-runtime-provenance-evidence-inventory.md#appendix-hashes-and-file-inventory).

### A. Wheel archives (all eight verified against `uv.lock` size and SHA-256)

[Read the full retained section](speech-runtime-provenance-evidence-inventory.md#a-wheel-archives-all-eight-verified-against-uvlock-size-and-sha-256).

### B. Every native binary (`.dll`, `.pyd`) in the eight wheels

[Read the full retained section](speech-runtime-provenance-evidence-inventory.md#b-every-native-binary-dll-pyd-in-the-eight-wheels).

### C. License and notice files shipped in each wheel (file members; directory entries excluded)

[Read the full retained section](speech-runtime-provenance-evidence-inventory.md#c-license-and-notice-files-shipped-in-each-wheel-file-members-directory-entries-excluded).

### D. Exact-binary notice map: Windows x64, CPython 3.14 locked set, 2026-12-10 UTC

[Read the full retained section](speech-runtime-provenance-evidence-inventory.md#d-exact-binary-notice-map-windows-x64-cpython-314-locked-set-2026-12-10-utc).

