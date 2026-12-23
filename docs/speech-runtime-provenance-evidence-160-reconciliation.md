# Speech runtime provenance evidence — #160 reconciliation (2026-12-22Z)

[Parent record and current limitations](speech-runtime-provenance-evidence.md) · [Documentation portal](README.md)

Retained evidence for [#160](https://github.com/heaje/muteinous/issues/160), reconciling the #105 evidence with the lock at `bee61cfa9d1ba5e11983d4535324a071fa923797` and read-only observations through 2026-12-22Z (local date 2026-12-21). This is evidence only: no clearance, waiver, artifact admission, distribution decision or authorization is claimed. It changes no manifest, lock or code. Read the parent record, [licensing policy](licensing.md) and current amendments for controlling requirements.

**Ownership update (2026-12-23):** This dated evidence retains its historical ownership statements; current ownership is set by the [2026-12-23 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210).

## Scope, ownership and authorization

This reconciliation covers the Windows x64 / CPython 3.14 lock selection, public metadata/source observations collected 2026-12-21, and a static inspection of the locked wheels at 2026-12-22T00:04Z (local date 2026-12-21). It does not replace the retained #105 evidence.

The [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision) removes independent legal review as a gate. The maintainer decides admission/distribution per exact artifact and records identity/hash, license facts, notices, required actions and accepted residual risk at release time. It does not waive license-imposed duties or provenance, authenticity and expected-hash verification. The [2026-12-19 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-19-first-release-gate-and-u1-u4-ownership-120-160) reassigns U1–U4 from #120 to #160 (ownership only; all remain open); #120 is closed not planned.

Ownership is as set out by those amendments: #160 owns retained runtime/recognizer provenance (U1–U7, non-frozen U8, U9, U12–U14 and U16); #140 owns U10, U15, frozen-layout U8, exact-bundle notices/authenticity and the release-time record (including the U13 decision record); #161 owns U11 and native Linux/macOS; #141 owns signing only. The #160 issue body, last edited 2026-12-11, predates both amendments: its #120 ownership claim for U1–U4 and independent legal-review gate for U13 are superseded.

Maintainer approvals on 2026-12-21 covered: (a) public web-page reads; (b) downloading the three locked wheels (sherpa-onnx 2.0.4, sherpa-onnx-core 2.0.4 and blake3 1.0.12) and locked Microsoft onnxruntime 1.32.0 wheel into new empty directories outside the repository, for static inspection only; (c) read-only Windows `Get-AuthenticodeSignature` checks of native files in those wheels (running the Windows signature checker, not the files); and (d) verification of the blake3 1.0.12 PyPI attestation with `pypi-attestations` installed in a throwaway virtual environment outside the repository (the wheel itself was not executed, imported or installed). Not approved: running/importing any wheel code, constructing the recognizer or running the model, frozen-layout tests (#140), upstream contact, or changes to manifest, lock, code or labels. The 2026-12-05 restrictions stand. The U4 label decision remains deferred; no admission or distribution decision is made here.

## Lock reconciliation

The `uv.lock` at `bee61cf` selects the versions below. PR #169, merged 2026-12-18T15:11:33Z, bumped three packages. PyPI JSON metadata was read 2026-12-21T23:57Z. Sizes and SHA-256 values of locked Windows files match PyPI metadata; none is yanked.

| Package | #105 evidence → lock | Locked file; size; SHA-256 | PyPI metadata / provenance |
| --- | --- | --- | --- |
| blake3 | 1.0.11 → 1.0.12 | `blake3-1.0.12-cp314-cp314-win_amd64.whl`; 219,406 B; `5ffa7f81af17a79e6dfdd0fc6e55390ad17a0b1bd09d053f09c306a9ceb6ad53` | Uploaded 2026-12-06T22:11:12Z; declared `CC0-1.0 OR Apache-2.0`. Provenance endpoint returns HTTP 200 for 1.0.12 Windows wheels cp311–cp315, including free-threaded variants. For cp314, attestation metadata names GitHub publisher, repository `oconnor663/blake3-py`, workflow `dists.yml`, environment null, and subject digest equal to the lock hash. Signature was not cryptographically verified. |
| sherpa-onnx | 2.0.3 → 2.0.4 | `sherpa_onnx-2.0.4-cp314-cp314-win_amd64.whl`; 2,920,803 B (was 2,548,384); `750c9ebaddfb3de27e27dd78385d8a0dea9f8c333f4678e8aa05f959150983f5` | Uploaded 2026-12-09T11:21:01Z; license metadata “Apache licensed, as found in the LICENSE file”; provenance endpoint HTTP 404. |
| sherpa-onnx-core | 2.0.3 → 2.0.4 | `sherpa_onnx_core-2.0.4-py3-none-win_amd64.whl`; 18,346,926 B (was 17,216,593; +1,130,333); `c4ae7a06bedc35b52f1278c2dbddd5d33758ae0573a11357bcf87577c8502574` | Uploaded 2026-12-09T10:31:36Z; license metadata Apache-2.0; provenance endpoint HTTP 404. |
| onnxruntime | 1.32.0 unchanged | `cp314 win_amd64`; 17,123,630 B; `2b08ee990d00ab2ee129c5e039f7339963335a4d76f5bd22bfb4f896ae1cec0a` | Provenance endpoint HTTP 404, rechecked 2026-12-21. |

numpy 2.5.5, protobuf 7.36.2, flatbuffers 25.12.19 and packaging 26.4 are unchanged in the lock versus Appendix A by local comparison; their PyPI metadata was not rechecked today. The 2.0.3 / 1.0.11 historical evidence remains version-specific; current static findings for the three new locked wheels are retained below and in the Appendix.

**Observed:** `parakeet_identity` embeds `sherpa_onnx.__version__`; `wav2vec2_identity` embeds `onnxruntime.__version__` and `manifest.settings.precision` (`int8`). These are source reads, not execution. **Inferred:** parakeet recognizer identity reports 2.0.4 and therefore changes with the sherpa version bump. The wav2vec2 identity's stated inputs are unchanged. [Speech-recognition documentation](speech-recognition.md) says the speech-analysis validity signature includes recognizer identity.

## Findings by item

### U5 — sherpa-core ORT provenance and notices

**Observed:** sherpa-onnx v2.0.4 is tag commit `4d40f91e0ddedf4bc7937aee5a2ca5862785a745` (2026-12-09T09:28:34Z, “Release v2.0.4 (#4455)”), compared with v2.0.3 commit `38016c6e0622e90bf417c35e8b47e0eb805af417`. The compare API returned its 300-file cap across 123 commits. `cmake/onnxruntime-win-x64.cmake` still fetches `csukuangfj/onnxruntime-libs` v1.28.2 with the v2.0.3 pins: MT Release `cd7f757f7a38ce14238bc9198bee197a9430b42ec3ecadea3408dd2e832eb02e`; MD Release `cdb3c68e317db991f85504e0f0ce5959528fba2c240b6c22e93366e80b3d2d58`.

**Observed:** Static inspection found the 2.0.4 core wheel's `onnxruntime.dll` byte-identical to the DLL evidenced for 2.0.3: 17,799,168 B, SHA-256 `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25`. It has build string `git-commit-id=33ca962, build type=Release`, exports `OrtGetApiBase` and `OrtSessionOptionsAppendExecutionProvider_CPU`, and observed PE version-resource strings FileVersion/ProductVersion 1.28.2, CompanyName “Microsoft Corporation”, ProductName “Microsoft® Windows® Operating System”. The string observations do not prove who built it. Embedded nlohmann JSON ABI namespace is `json_abi_v3_11_3`.

**Inferred/unverified:** The DLL binary-side identity facts therefore carry over from the 2.0.3 evidence for this exact DLL. The compare file list may be incomplete; because `cmake/` and `.github/` sort first, the cmake list is likely complete.

**Still open:** Which workflow run and inputs produced the archive and build authenticity remain unknown; public pages cannot answer the exact run/inputs without upstream contact, which is barred by the 2026-12-05 maintainer decision. The 2026-12-05 development-use-only restriction is superseded only for the exact DLL by the 2026-12-22 decision; U5 provenance and notice obligations remain open.

**Needs approval:** Any further acquisition or inspection beyond the approved static pass, and any distribution decision.

### U6 — Microsoft ORT source and notice mapping

**Observed:** The ORT 1.32.0 wheel's ThirdPartyNotices has 70 component entries, including Eigen with Mozilla Public License text and no LGPL/GPL entry headings. The ORT DLL marker counts and notice-file string counts are in the Appendix. The DLL differs in size/hash/build id from sherpa-core ORT 1.28.2.

**Inferred/unverified:** Whether the ORT 1.32.0 notices are sufficient is undetermined. Replacement of the sherpa-core DLL is untested; it is a different build/ABI, and #125 bars alternate builds without maintainer authorization.

**Still open:** Binary-to-notice mapping and source/notice obligations remain open.

**Needs approval:** Any alternate runtime/build experiment or distribution action.

### U7 — compiled-in sherpa components

**Observed:** Public-page pin and component-root license evidence is summarized in the Appendix. OpenFST lookahead/ngram source directories and sampled headers are documented there; CMake comments attribute both options to Vosk. Root license-file blob hashes for kaldi-decoder, kaldi-hmm-gmm, kaldi-native-fbank, kaldifst and openfst are unchanged from the 2.0.3 pins.

**Observed:** The 2.0.4 string scan found component markers and counts in the Appendix. `_deps` source-directory names include kaldi_decoder, kaldi_hmm_gmm, kaldi_native_fbank, kaldi_native_io, kaldifst, openfst and simple-sentencepiece, without version numbers; the binary strings do not confirm the cmake-pin versions. `json_abi_v3_12_0` occurs in sherpa binaries. OpenFst lookahead and ngram class names occur in `_sherpa_onnx.pyd`, `sherpa-onnx-c-api.dll` and `sherpa-onnx-cxx-api.dll`. “vosk” occurs once in the `.pyd`, in a config help string. MPL/GPL hits are short fragments, not license text; no component was identified. `espeak` matches are speaker/wespeaker substrings and deprecation strings stating espeak-ng is no longer used since v2.0.0. Utf8proc, kissfft and Eigen marker counts are zero.

**Inferred/unverified:** The OpenFst class names are consistent with the cmake option change. simple-sentencepiece v0.7, kaldi_native_io v1.23.2, utf8proc v2.12.0, hclust-cpp, kissfft, nlohmann/json v3.12.0 and eigen appear unchanged because they are not in the modified-file list. Zero marker hits do not establish absence.

**Still open:** Binary paths do not confirm component versions; MPL/GPL fragments remain unexplained and are not license text. Component license/notice obligations remain open. The 2.0.4 scan remains a string scan, not a component/license review. Tag-unpinned code-search results do not prove absence.

**Needs approval:** Further binary inspection beyond this static pass. Public-page source review of new component pins needs no approval.

### U9 — missing license files and blake3 notices

**Observed:** The sherpa-onnx 2.0.4 wheel contains its dist-info LICENSE (11,560 B); the size and SHA-256 match 2.0.3 evidence. The core wheel contains no license or notice-like file, consistent with the 2.0.3 Appendix C inventory. The blake3 1.0.12 wheel contains dist-info LICENSE and a CycloneDX SBOM (details in Appendix).

**Observed:** The v2.0.4 core-wheel workflow is byte-identical to v2.0.3 (blob `71f421187bffdffd34db0439633e2ca677675ab4`); it copies ORT/sherpa DLLs/libs and headers and has no LICENSE/NOTICE copy step. The core wheel setup/manifest specifies no license file.

**Inferred/unverified:** These source observations are consistent with the inspected core wheel's lack of license/notice file; they do not establish any legal conclusion.

**Still open:** Missing core-wheel notices and blake3 third-party Rust crate notice texts remain open; the SBOM is not a conclusion about required attribution or notices.

**Needs approval:** Any further acquisition/inspection or distribution decision.

### U12 — authenticity and provenance

**Observed:** PyPI size and SHA-256 metadata for each locked Windows file listed above matches the lock, none is yanked. The blake3 attestation was cryptographically verified with `pypi-attestations` 0.0.32 and its subject digest matches the lock hash; details and limits are in the Appendix. Authenticode reports Valid for the three ORT 1.32.0 native files and NotSigned for the eight sherpa/blake3 native wheel files.

**Inferred/unverified:** Signature status is a point-in-time OS result. The attestation identifies the workflow/publisher association, not artifact behavior; its exit code was not recorded.

**Still open:** Authenticity beyond the recorded OS and attestation checks remains open.

**Needs approval:** Further authenticity checks or artifact admission/distribution decisions.

### U14 — ORT MPL/Eigen mapping

**Observed:** ORT 1.32.0 wheel binaries were scanned; the notices include an Eigen entry with MPL text, while the ORT DLL has Eigen/MPL/Mozilla/GNU/GPL marker counts 2/5/0/0/4. The MPL/GPL fragment context was not examined. The blake3 SBOM and embedded crate identities are summarized in the Appendix.

**Inferred/unverified:** No new 1.32.0 component-to-notice mapping is established by this reconciliation.

**Still open:** Full MPL-2.0 covered file set, binary correspondence and corresponding source remain unassessed.

**Needs approval:** Further exact-binary/notice mapping or distribution action.

### U1–U4 — wav2vec2 artifact and label

**Observed:** Converted repository pin `729c1a6730fb549c20a1c73a3d3f96f11020225e` remains head of main (2025-08-13T09:05:52Z; two commits); no license field/tag. `onnx/model.onnx` is 377,911,891 B, LFS SHA-256 `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1`, matching the manifest; `vocab.json` is 358 B. Base `facebook/wav2vec2-base-960h` head is `22aad52d435eb6dbaf354bdad9b0da84ce7d6156` (2022-11-14), card metadata says apache-2.0, and its tree has no LICENSE/NOTICE; keyword scan of card found no attribution statement. OpenSLR SLR12 page says “License: CC BY 4.0”. Pinned converted-repo `quantize_config.json` says modes fp16, q8, int8, uint8, q4, q4f16, bnb4; per_channel false; reduce_range false; quant_type 1; is_symmetric true. Converter Space history records migration from transformers.js to optimum at `4c3693cecc` on 2026-04-07, consistent with earlier evidence; candidate pre-upload revision `1c2d5266` was not refetched.

**Inferred/unverified:** The quantize config does not establish which run produced `model.onnx`.

**Still open:** U1 converted-weights license, U2 converter revision/terms and U3 LibriSpeech attribution flow-through remain unanswerable without upstream contact; no such contact is authorized and no new license fact was found. For U4, pinned file is FP32 while manifest says `precision="int8"`. Maintainer deferred label decision on 2026-12-21; no code/manifest change. #124 remains open to record exact aligner identity (hash `00b7cc69...`) and runtime versions with evidence and describe “FP32 bytes labeled int8”. #104 closed 2026-12-21, and existing “wav2vec2 base INT8” wording remains in [speech qualification protocol](speech-qualification-protocol.md), [speech-boundary research](speech-boundary-research-2026-12.md) and [verification evidence](verification-evidence.md). Correcting the label changes D46 identity and invalidates compatible stored results; it needs maintainer decision and implementation work. Dated note (2026-12-22): the #124 research ended, so the identity and runtime-version record above is not discharged or waived and has no assigned owner. The [2026-12-23 ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210) moves only the U4 label item, to #209; the maintainer must assign an owner for the record. Later dated note (2026-12-22): the maintainer moved this record, formerly assigned to #124 (research ended 2026-12-22), to [#209](https://github.com/heaje/muteinous/issues/209). This moves ownership only: nothing is done, cleared or waived, and the record remains open. The statements in this paragraph that it has no assigned owner and that the maintainer must assign one are superseded by this note.

**Needs approval:** Upstream contact, any label correction, model acquisition or implementation action; none is authorized here.

Dated note (2026-12-23): the [#209 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209) dispositions U1–U4. It supersedes the “still open” and “needs approval” statements in this section, and next steps 3 and 4 below, only as to that disposition; no new license fact was established and no upstream contact is authorized.

### U16 — Parakeet model provenance

**Observed:** `csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8` pin `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` remains main head (2026-11-07T05:47:26Z, “first commit”), license cc-by-4.0 in tags/card. Current encoder, decoder and joiner sizes/LFS hashes match manifest (652,282,309 B, `92a10bd9...`; 7,257,753 B, `4d097bae...`; 1,739,080 B, `77a29f3e...`); `tokens.txt` 9,384 B non-LFS. The earlier 2025-08-16 upload had different bytes for all three ONNX files: encoder 652,184,296 B (`a32b12d17bbb...`), decoder 7,257,753 B (`b6bb6496...`), joiner 1,739,080 B (`79461643...`); tokens identical. Public producer script `k2-fsa/sherpa-onnx/scripts/nemo/parakeet-tdt-0.6b-v2/export_onnx.py` exports encoder/decoder/joiner from NVIDIA `.nemo` using NeMo `.export`, then `onnxruntime.quantization.quantize_dynamic`: QUInt8 encoder and QInt8 decoder/joiner. Workflow `.github/workflows/export-nemo-parakeet-tdt-0.6b-v2.yaml` is workflow_dispatch, Python 3.11, and publishes by git commit “first commit”. Script at `d0d6a35d4c` (2026-11-07T05:32:29Z, PR #4167) pins `nemo_toolkit['asr']` unpinned, numpy<2, onnx==1.17.0, onnxruntime==1.17.1. PR #4188 on 2026-11-11 changed workflow afterwards; current master run.sh pins onnx 1.23.2 and onnxruntime 1.31.1. NVIDIA card `nvidia/parakeet-tdt-0.6b-v2` head `c00e3877...`, last modified 2026-11-19T22:38:38Z, license cc-by-4.0 and says “GOVERNING TERMS: Use of this model is governed by the CC-BY-4.0 license”. Pinned conversion README has attribution to NVIDIA's CC BY 4.0 weights, sherpa-onnx Apache-2.0 export code and “NVIDIA does not endorse this package.” `manifest.py` already carries `attribution="NVIDIA parakeet-tdt-0.6b-v2; int8 ONNX conversion by sherpa-onnx/k2-fsa."`

**Inferred/unverified:** The pinned files are a 2026-11-07 re-export rather than the 2025 upload. Their production by the `d0d6a35d4c` script is inferred from timing and commit message only: public Actions run list returned no runs. NeMo/torch versions and exact checkpoint revision are unknown; script downloads floating `nvidia/parakeet-tdt-0.6b-v2` `resolve/main`.

**Still open:** Training-data license flow-through, exact run producing the pinned files, whether app/docs must surface attribution, and redistribution/download terms remain open. Model is not bundled; D144 on-demand download is not a waiver.

Dated note (2026-12-23): the [maintainer decision](speech-runtime-provenance-evidence.md#parakeet-u16-maintainer-decision-2026-12-23) records the disposition of these items, mostly as accepted unknowns; it is not clearance. It supersedes the "still open" and "needs approval" statements in this section only as to disposition and the one approved run.

**Needs approval:** Any model download, execution or further review beyond public-page observations.

### U8 — loader and sessions

**Observed:** Existing authorized execution/import/session tests cover 2.0.3 / 1.0.11 only. The newly inspected wheels were not executed, imported, loaded or installed.

**Inferred/unverified:** They do not establish 2.0.4 loader behavior or frozen-layout behavior.

**Still open:** Parakeet/sherpa construction and inference remain untested; frozen-layout checks are owned by #140.

**Needs approval:** Frozen-layout and Parakeet/sherpa session tests require separate authorization; no new execution is authorized.

Dated note (2026-12-23): a separately approved [2.0.4 recognizer test](speech-runtime-provenance-evidence-binary-review.md#parakeet-recognizer-load-and-inference-test-2026-12-23-utc-210) under [#210](https://github.com/heaje/muteinous/issues/210) covered Parakeet construction, inference and loading, and the [2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210) covered both runtimes in one process. Frozen-layout checks remain unauthorized and open.

### U13 — release-time record

**Observed:** This page records per-artifact facts only. The maintainer's release-time record belongs with #140.

**Inferred/unverified:** No release-time decision or record is established here.

**Still open:** U13 remains open for the #140 release-time record of exact-artifact identity/facts/notices/actions and accepted residual risk under the 2026-12-17 amendment. The 2026-12-22 per-artifact decision for the exact DLL does not complete that record or close U13; independent legal review is not a gate.

**Needs approval:** Exact-bundle inspection and release-time disposition, owned by #140.

## Follow-up evidence (2026-12-22Z)

**Observed:** The locked Microsoft onnxruntime 1.32.0 wheel was statically inspected; size/hash match the lock and RECORD is consistent across 324 members. It declares MIT License and ships LICENSE, Privacy.md, and a 70-entry ThirdPartyNotices.txt. The Eigen entry includes Mozilla Public License text; no LGPL/GPL entry headings were observed. Mbed TLS names an Apache-or-GNU-General-Public-License choice without including the full text of that choice. Native binary details and notice string counts are in the Appendix.

**Observed:** Windows Get-AuthenticodeSignature reported Valid for the three ORT 1.32.0 native files and NotSigned for the eight native wheel files from the sherpa-onnx 2.0.4, sherpa-onnx-core 2.0.4 and blake3 1.0.12 wheels. These are point-in-time OS results; certificates were not independently examined for revocation beyond the OS check.

**Observed:** `pypi-attestations` 0.0.32 printed OK verifying the blake3 1.0.12 wheel and PyPI provenance file for the expected repository. The attested subject hash equals the lock hash. The verifier exit code was not recorded; Sigstore trust roots came from the public Sigstore service. This identifies an attested workflow, not what the wheel does.

**Observed:** Public GitHub pages reviewed 2026-12-22T00:39Z–00:48Z documented nine sherpa v2.0.4 component pins and root license-file evidence (Appendix). Sampled OpenFST lookahead/ngram files have Apache-2.0 headers. The core-wheel workflow/setup contains no license-copy step or license-file setting. **Inferred, unverified:** Added Vosk/Kaldi decoder code is consistent with, but does not prove, a cause of core-wheel growth. The release notes have no licensing/notice statement.

## Coordination notes

### 2026-12-22 maintainer decision

The maintainer chose option 2 for the first release: accept the exact sherpa-core 2.0.4 `onnxruntime.dll` (17,799,168 B; SHA-256 `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25`; ORT 1.28.2 rebuild; `git-commit-id=33ca962`) and lift the 2026-12-05 development-use-only distribution restriction for that file only. A different DLL/hash needs a new decision. This per-artifact decision under the [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision) is [recorded in #140](https://github.com/heaje/muteinous/issues/140#issuecomment-7940594093); it is not coordinator clearance and establishes no license, provenance or notice conclusion. License-imposed duties and provenance/authenticity/expected-hash verification are not waived. Accepted residual risks are the builder repository's lack of a declared license; unknown/unobtainable build run and inputs (upstream contact remains barred); the unsigned DLL; no license/notice file in the core wheel; and unassessed sufficiency of archive notices. #140 owns release-time identity/hash, license facts, notices to ship and the residual-risk statement. Open items include U5 provenance/notices; U14/U15 notices, including MPL-2.0/Eigen and any corresponding-source offer; U7/U9 other sherpa binaries; blake3 notices; frozen-layout tests; and load order with Microsoft's separate `onnxruntime.dll`.

The sherpa-onnx v2.0.4 CHANGELOG first 60 lines describe Vosk streaming ASR support in C++/examples, Piper/Vietnamese additions and “Cap ONNX Runtime threads at the CPUs the process may use (#4394)”; no license/notice statement was found. The thread cap is a runtime behavior change relevant to worker/thread settings (#131 limits, #123); it should be checked separately and is not a provenance finding. Cause of the 1.13 MB core-wheel growth was not found in public pages. **Inferred, unverified:** plausible contributors include Vosk and fst lookahead/ngram.

Parakeet/sherpa construction or inference and frozen-layout tests remain unauthorized; #140 owns frozen layout. U13 here supplies per-artifact facts only; #140 owns the maintainer release-time record. The #160 issue-body statements predating the 2026-12-17 and 2026-12-19 amendments are superseded as described above.

Dated note (2026-12-23): the statements that Parakeet/sherpa construction, inference or session tests are unauthorized or unapproved (the paragraph above, [evidence limits](#evidence-limits) and next step 1) are superseded only for the separately approved [2.0.4 recognizer test](speech-runtime-provenance-evidence-binary-review.md#parakeet-recognizer-load-and-inference-test-2026-12-23-utc-210) under [#210](https://github.com/heaje/muteinous/issues/210). A second approval covered the [2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210), which also supersedes the load-order item in the 2026-12-22 decision above for an ordinary venv. Those approvals cover nothing further; frozen layout remains untested.

## Evidence limits

The approved activity was limited to public-page reads; downloading the four locked wheels into new empty directories outside the repository for static inspection; read-only Windows `Get-AuthenticodeSignature` checks of native files; and blake3 PyPI attestation verification in a throwaway virtual environment outside the repository. No wheel code was executed, imported, loaded or installed. Running/importing wheel code, recognizer/model execution, frozen-layout tests (#140), upstream contact, or manifest/lock/code/label changes remain unapproved; the 2026-12-05 restrictions stand. Public-page observations do not prove historical build inputs or execution. Authenticode results are point-in-time OS results; the blake3 attestation verifier exit code is unavailable. The scratch directory is not retained. Marker scans, first-line license reads and sampled source headers are not component-by-component license, notice or artifact reviews. No legal conclusion is made.

Prioritized next evidence steps:

1. **Needs separate approval:** Frozen-layout and Parakeet/sherpa session tests; #140 owns frozen layout.
2. **Decision recorded 2026-12-22:** Option 2 accepts the exact sherpa-core ORT DLL and lifts its distribution restriction only for that artifact. #140 still owns the release-time identity/hash, license facts, notices and residual-risk record; see the dated decision subsection above.
3. **Still open:** U4 label decision remains deferred.
4. **Still open:** U1–U3 wav2vec2 license/attribution items remain unanswerable without upstream contact.

## Static inspection of the locked wheels (2026-12-22Z)

### Appendix: detailed static findings

**Observed:** The three wheel RECORD files were consistent: 13/13 hashed members matched for sherpa_onnx 2.0.4, 17/17 for sherpa_onnx_core 2.0.4, and 8/8 for blake3 1.0.12. METADATA declares sherpa_onnx license “Apache licensed, as found in the LICENSE file”, core Apache-2.0, blake3 `CC0-1.0 OR Apache-2.0`. The sherpa_onnx dist-info LICENSE is 11,560 B, SHA-256 `3ddf9be5c28fe27dad143a5dc76eea25222ad1dd68934a047064e56ed2fa40c5`, same size/hash as 2.0.3 evidence. The core wheel ships no license or notice-like file, also true for 2.0.3 (Appendix C). The blake3 dist-info LICENSE is 19,004 B, SHA-256 `ec0404d8e25af25dda85d3cfd110fe7e758852b84f26fba9f26ee9499b24fc12`, same as 1.0.11; it also ships `blake3-1.0.12.dist-info/sboms/blake3.cyclonedx.json`, 35,265 B, SHA-256 `2174d1512c35e79c50d73253b55b49ea2bf4afd26c3242e3e8f5209f640c9390`.

### ORT 1.32.0 wheel

**Observed:** Wheel `onnxruntime-1.32.0-cp314-cp314-win_amd64.whl` is 17,123,630 B with SHA-256 `2b08ee990d00ab2ee129c5e039f7339963335a4d76f5bd22bfb4f896ae1cec0a`, matching the lock; RECORD is consistent across 324 members. METADATA License is `MIT License`. `ThirdPartyNotices.txt` has 70 component entries. Its literal case-sensitive string counts are Mozilla Public License 2, MPL-2.0 0, Eigen 1, LGPL 0, GPL 0. Eigen's entry includes MPL text at lines 374–755. Mbed TLS lines 5524–5533 state the Apache License 2.0 OR GNU General Public... choice, without the full text of that choice.

| Wheel member | Size (B) | SHA-256 |
| --- | ---: | --- |
| `onnxruntime/LICENSE` | 1,094 | `c250d6278f0b47a6439fb7592b08b58a55eb9f535aa49a1db63211c3f982b674` |
| `onnxruntime/Privacy.md` | 6,635 | `8c26e1fc8581d9553e475250fe014e3d1e5ea4ae9f1cb084a068ff8601703dc9` |
| `onnxruntime/ThirdPartyNotices.txt` | 341,120 | `bf8073fd6a112ac2a656bb60799652127e881689e51d37ad20df446cd5188b2d` |
| `onnxruntime/capi/onnxruntime.dll` | 22,668,600 | `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9` |
| `onnxruntime/capi/onnxruntime_providers_shared.dll` | 21,856 | `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1` |
| `onnxruntime/capi/onnxruntime_pybind11_state.pyd` | 23,518,520 | `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba` |

The ORT DLL PE timestamp is 2026-11-13T06:35:14Z; its build string is `git-commit-id=fab30a4`, version resource `1.32.0.20261112.6.fab30a4`, and CompanyName “Microsoft Corporation”. Its marker counts (Eigen/MPL/Mozilla/GNU/GPL) are 2/5/0/0/4; the context of the MPL/GPL fragments was not examined. It is not byte-identical to sherpa-core ORT 1.28.2 (size/hash differ; build ids fab30a4 and 33ca962).

### Authenticode and blake3 attestation

**Observed:** Authenticode statuses below are from Windows Get-AuthenticodeSignature. The three ORT files report Valid; signer CN=Microsoft Corporation (Redmond), issuer CN=Microsoft Code Signing PCA 2024, certificate validity 2026-04-16 to 2027-04-15 (local times as printed), and Microsoft Time-Stamp Service countersignature. The two thumbprints are shown by hash.

| SHA-256 | File name(s) | Status | Signer thumbprint |
| --- | --- | --- | --- |
| `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9` | `onnxruntime.dll` | Valid | `AB172913A2960A224809EE8A0C371CD47A079B72` |
| `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1` | `onnxruntime_providers_shared.dll` | Valid | `1D77A9B9E8FE2075D9AD15123257FB90DB0DA4A1` |
| `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba` | `onnxruntime_pybind11_state.pyd` | Valid | `AB172913A2960A224809EE8A0C371CD47A079B72` |
| `2fc9e3939354e87ca7ba58e6a50238ce65e60ceabfb50170b723d86f08220171` | `_sherpa_onnx.cp314-win_amd64.pyd` | NotSigned | — |
| `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25` | `onnxruntime.dll` (sherpa core) | NotSigned | — |
| `ed3560d8abd22766f97c873c00e51701fa92be2a2b9a20646e21a8cde681fb6a` | `sherpa-onnx-c-api.dll` | NotSigned | — |
| `37e70596b71bcd733b4ae40013042c475ad21d96af6112e59961b628504206c9` | `sherpa-onnx-cxx-api.dll` | NotSigned | — |
| `c524824a9daddf0467d91daccc34fa58fd2ffb1f21a21a874ce7e7edcbf8040f` | `blake3.cp314-win_amd64.pyd` | NotSigned | — |

The groups above cover three signed ORT files and eight NotSigned wheel files; duplicate wheel paths with identical hashes are grouped. Certificate/revocation status was not independently examined beyond the OS check.

**Observed:** `pypi-attestations` 0.0.32 `verify pypi --repository https://github.com/oconnor663/blake3-py` printed OK against the downloaded blake3 wheel and PyPI provenance file. Attested subject SHA-256 `5ffa7f81af17a79e6dfdd0fc6e55390ad17a0b1bd09d053f09c306a9ceb6ad53` equals the lock hash. Certificate identity is `https://github.com/oconnor663/blake3-py/.github/workflows/dists.yml@refs/tags/1.0.12`; issuer `CN=sigstore-intermediate,O=sigstore.dev`; commit `ec231df8692c2fb03ecf023dd9c6f1b8d9744d79`; Rekor log index `4284495870`, integrated time `2026-12-06T22:09:17Z`. Verifier exit code unavailable; trust roots came from the public Sigstore service. This indicates the attested workflow, not artifact behavior.

### Sherpa component pins and public-page license evidence

**Observed:** Public GitHub API pages for sherpa-onnx v2.0.4 documented these CMake pins and root file blob SHAs. The SHA is GitHub Contents API blob identity, not a locally computed file hash.

| Component | Pin | Root license file; bytes; blob SHA |
| --- | --- | --- |
| kaldi-decoder | v0.6.5 | `LICENSE`; 11,358; `d645695673349e3947e8e5ae42332d0ac3164cd7` |
| kaldi-hmm-gmm | v1.4.0 | `LICENSE`; 11,728; `ee06cfc772ef1c8ed22f28527fe4cee5aa06b246` |
| kaldi-native-fbank | v1.23.3 | `LICENSE`; 11,358; `d645695673349e3947e8e5ae42332d0ac3164cd7` |
| kaldifst | v1.9.2 | `LICENSE`; 11,728; `ee06cfc772ef1c8ed22f28527fe4cee5aa06b246` |
| openfst | v1.8.5-2026-11-21 | `COPYING`; 559; `d0d7ee0b8011b1a38155219ba1497e03238c5faa` |
| simple-sentencepiece | v0.7 | `LICENSE`; 11,357; `261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64` |
| kaldi_native_io | v1.23.2 | `LICENSE`; 11,728; `ee06cfc772ef1c8ed22f28527fe4cee5aa06b246` |
| utf8proc | v2.12.0 | `LICENSE.md`; 5,125; `f18b1f3abdcb55e82ecdd84f476e7f366b00183b` |
| nlohmann/json | v3.12.0 | `LICENSE.MIT`; 1,076; `a1dacc8dbbd907c4b622ff1f08e279c27465dcbc` |

**Observed:** The v2.0.4 CMake source URLs for those pins are:

| Component | CMake source URL |
| --- | --- |
| kaldi-decoder | `https://github.com/k2-fsa/kaldi-decoder/archive/refs/tags/v0.6.5.tar.gz` |
| kaldi-hmm-gmm | `https://github.com/csukuangfj/kaldi-hmm-gmm/archive/refs/tags/v1.4.0.tar.gz` |
| kaldi-native-fbank | `https://github.com/csukuangfj/kaldi-native-fbank/archive/refs/tags/v1.23.3.tar.gz` |
| kaldifst | `https://github.com/k2-fsa/kaldifst/archive/refs/tags/v1.9.2.tar.gz` |
| openfst | `https://github.com/csukuangfj/openfst/archive/refs/tags/v1.8.5-2026-11-21.tar.gz` |
| simple-sentencepiece | `https://github.com/pkufool/simple-sentencepiece/archive/refs/tags/v0.7.tar.gz` |
| kaldi_native_io | `https://github.com/csukuangfj/kaldi_native_io/archive/refs/tags/v1.23.2.tar.gz` |
| utf8proc | `https://github.com/JuliaStrings/utf8proc/archive/refs/tags/v2.12.0.tar.gz` |
| nlohmann/json | `https://github.com/nlohmann/json/archive/refs/tags/v3.12.0.tar.gz` |

The kaldi-hmm-gmm, kaldifst and kaldi_native_io files begin with a “Legal Notices” contribution-ownership preamble, followed by Apache-2.0 text. utf8proc states MIT “expat”. nlohmann/json also has a `LICENSES/` directory containing Apache-2.0, BSD-3-Clause, GPL-3.0-only and MIT text; this does not establish that GPL applies to any included component. Its root license is MIT. OpenFST enables lookahead and ngram directories; 11 sampled files (all source files in those directories and relevant headers) have Apache-2.0 headers, Copyright 2005-2024 Google LLC; this is not a review of every file. The 2.0.4 compare result was capped at 300 files; completeness was cross-checked against tagged trees. New Vosk/Kaldi decoder code includes `kaldi-decoder.cc` (+244 in PR #4368) and `online-recognizer-kaldi-impl.h` (+362 in PR #4432), consistent with but not proof of core-wheel growth. GitHub code search is not tag-specific, so no matching MPL/GPL/Mozilla results do not prove absence. The core-wheel workflow blob is unchanged from v2.0.3 and its setup/manifest specifies no license-file inclusion.

### Unique native binaries

The DLL/lib copies under `sherpa_onnx_core-2.0.4.data/data/Scripts` are byte-identical to their counterparts in `sherpa_onnx/lib`; table rows therefore list unique binaries only. PE timestamps are UTC; `.lib` files have no PE values.

| Binary | Size (B) | SHA-256 | 2.0.3 evidence size / SHA-256 | Changed? | PE time UTC | Imports | Exports | Cert table |
| --- | ---: | --- | --- | --- | --- | --- | ---: | --- |
| sherpa `_sherpa_onnx.cp314-win_amd64.pyd` | 7,156,736 | `2fc9e3939354e87ca7ba58e6a50238ce65e60ceabfb50170b723d86f08220171` | 6,073,856 / `3b0763ed9e42456454209e6ff8f431ea117a57acfb155dbbd138245ece18b712` | Yes | 2026-12-09T11:20:41Z | python314.dll, onnxruntime.dll, KERNEL32.dll | 1 | No |
| sherpa `onnxruntime.dll` | 17,799,168 | `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25` | 17,799,168 / same | No | 2026-09-07T03:43:19Z | KERNEL32.dll, ADVAPI32.dll, api-ms-win-core-path-l1-1-0.dll, dbghelp.dll, SETUPAPI.dll, dxgi.dll | 2 | No |
| sherpa `sherpa-onnx-c-api.dll` | 5,864,960 | `ed3560d8abd22766f97c873c00e51701fa92be2a2b9a20646e21a8cde681fb6a` | 4,795,392 / `7e68a48e07aec932f19193e9a6e11edf3b7de6ee80b5275c61ae2e1a59df99f6` | Yes | 2026-12-09T10:12:10Z | onnxruntime.dll, KERNEL32.dll | 195 | No |
| sherpa `sherpa-onnx-c-api.lib` | 64,054 | `083bfed40e39b9ba9809c74a0d37101af0727875135624e3af8495a39e333cba` | Not listed | New / no baseline | n/a | n/a | n/a | n/a |
| sherpa `sherpa-onnx-cxx-api.dll` | 846,848 | `37e70596b71bcd733b4ae40013042c475ad21d96af6112e59961b628504206c9` | 271,360 / `d4095d10dd1a170086337d9845276022bcf0a559aec71b3254629a6498baddf4` | Yes | 2026-12-09T10:12:18Z | sherpa-onnx-c-api.dll, KERNEL32.dll | 381 | No |
| sherpa `sherpa-onnx-cxx-api.lib` | 237,416 | `d825e3b737d0a81a63495c6373d998268c3a3af5d7b0fc5abeb97add789ab6f9` | Not listed | New / no baseline | n/a | n/a | n/a | n/a |
| blake3 `blake3.cp314-win_amd64.pyd` | 491,520 | `c524824a9daddf0467d91daccc34fa58fd2ffb1f21a21a874ce7e7edcbf8040f` | 489,472 / `8c3b4b7d5912b018cf7370746a89cc084b800aebbb351e1c3053d1790594a82d` | Yes | 2026-12-06T22:07:38Z | python314.dll, bcryptprimitives.dll, KERNEL32.dll, ntdll.dll, api-ms-win-core-synch-l1-2-0.dll, VCRUNTIME140.dll, api-ms-win-crt-string-l1-1-0.dll, api-ms-win-crt-runtime-l1-1-0.dll, api-ms-win-crt-heap-l1-1-0.dll | 1 | No |

The blake3 `.pyd` exports `PyInit_blake3`, has PDB path string `blake3.pdb`, and build-path prefix `C:\Users\runneradmin\.cargo\...`. Eight embedded Cargo registry crate identities were observed: blake3 1.8.9, crossbeam-deque 0.8.8, crossbeam-epoch 0.9.21, memmap2 0.9.12, once_cell 1.21.4, pyo3 0.30.1, pyo3-ffi 0.30.1 and rayon-core 1.13.0. Rust std paths contain rustc commit `20ddd01716a87c0fcf06ae4752d85a4abc15bcdf`.

### ORT and sherpa string markers

The core wheel's `onnxruntime.dll` build string is `git-commit-id=33ca962, build type=Release`; exports are `OrtGetApiBase` and `OrtSessionOptionsAppendExecutionProvider_CPU`. Its PE version resource contains FileVersion/ProductVersion 1.28.2, CompanyName “Microsoft Corporation” and ProductName “Microsoft® Windows® Operating System”; these are observed strings only, not proof of builder identity. Its embedded nlohmann ABI namespace is `json_abi_v3_11_3`.

| Binary | fbank | kaldifst | decoder | hmm-gmm | native-io | sentencepiece | openfst | fastcluster | json | utf8proc | kissfft | Eigen | lookahead | ngram | vosk | espeak | MPL | GPL |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `_sherpa_onnx.cp314-win_amd64.pyd` | 6 | 47 | 12 | 16 | 7 | 10 | 5 | 2 | 6 | 0 | 0 | 0 | 12 | 1 | 1 | 8 | 2 | 1 |
| `sherpa-onnx-c-api.dll` | 6 | 47 | 12 | 16 | 7 | 10 | 5 | 2 | 9 | 0 | 0 | 0 | 12 | 1 | 0 | 6 | 2 | 1 |
| `sherpa-onnx-cxx-api.dll` | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 | 5 | 0 | 0 | 0 | 12 | 1 | 0 | 0 | 0 | 0 |

The `.pyd` and c-api DLL show `json_abi_v3_12_0`; the cxx API has 5 JSON marker hits in the scan. `_deps` paths identify source-directory names listed in U7 but contain no version numbers. OpenFst lookahead and ngram class names also occur in the cxx API (inferred consistent with the cmake option change). The “vosk” match is one `.pyd` configuration help string: “Config for an exported kaldi nnet3 (vosk ONNX) model.” MPL/GPL substring hits are only `(MPL`, `(MpL`, `MPL;`, `MpL+MhI` and `GPL#`; none is license text and no component was identified. `espeak` matches include `Speaker`/`wespeaker` substrings and deprecation strings stating espeak-ng is no longer used since v2.0.0. Zero utf8proc/kissfft/Eigen hits do not establish absence. These are marker/string-scan results, not a component or license review.

### blake3 wheel SBOM

The SBOM lists the following recorded expressions; all listed Rust/build components except the four below have `MIT OR Apache-2.0`:

| Component | Version | Recorded license expression |
| --- | --- | --- |
| blake3 | 1.8.9 | `CC0-1.0 OR Apache-2.0 OR Apache-2.0 WITH LLVM-exception` |
| constant_time_eq | 0.6.2 | `CC0-1.0 OR MIT-0 OR Apache-2.0` |
| target-lexicon | 0.13.6 | `Apache-2.0 WITH LLVM-exception` |
| unicode-ident | 1.0.27 | `(MIT OR Apache-2.0) AND Unicode-3.0` |

The remaining SBOM components (with recorded versions) are arrayvec 0.7.9; cc 1.13.0; cfg-if 1.0.5; cpufeatures 0.3.1; crossbeam-deque 0.8.8; crossbeam-epoch 0.9.21; crossbeam-utils 0.8.23; either 1.19.0; find-msvc-tools 0.1.17; heck 0.5.0; hex 0.4.3; libc 0.2.191; memmap2 0.9.12; once_cell 1.21.4; proc-macro2 1.0.107; pyo3-build-config 0.30.1; pyo3-ffi 0.30.1; pyo3-macros-backend 0.30.1; pyo3-macros 0.30.1; pyo3 0.30.1; quote 1.0.47; rayon-core 1.13.0; rayon 1.12.0; rustversion 1.0.23; shlex 2.0.1; syn 3.0.10. The SBOM also has a blake3 1.0.12 package entry with `CC0-1.0 OR Apache-2.0` and another blake3 1.0.12 entry with a null license field. The wheel ships no separate third-party Rust crate notice texts (only its LICENSE and SBOM). SBOM license strings are package-recorded, not independently verified; whether any attribution/notice duty arises is not concluded here.
