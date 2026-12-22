# Speech runtime provenance evidence — #160 reconciliation (2026-12-21)

[Parent record and current limitations](speech-runtime-provenance-evidence.md) · [Documentation portal](README.md)

Retained evidence for [#160](https://github.com/heaje/muteinous/issues/160), reconciling the #105 evidence with the lock at `bee61cfa9d1ba5e11983d4535324a071fa923797` and read-only public-source observations made 2026-12-21. This is evidence only: no clearance, waiver, artifact admission, distribution decision or authorization is claimed. It changes no manifest, lock or code. Read the parent record, [licensing policy](licensing.md) and current amendments for controlling requirements.

## Scope, ownership and authorization

This reconciliation covers the Windows x64 / CPython 3.14 lock selection, public metadata/source observations collected 2026-12-21, and a static inspection of the locked wheels at 2026-12-22T00:04Z (local date 2026-12-21). It does not replace the retained #105 evidence.

The [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision) removes independent legal review as a gate. The maintainer decides admission/distribution per exact artifact and records identity/hash, license facts, notices, required actions and accepted residual risk at release time. It does not waive license-imposed duties or provenance, authenticity and expected-hash verification. The [2026-12-19 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-19-first-release-gate-and-u1-u4-ownership-120-160) reassigns U1–U4 from #120 to #160 (ownership only; all remain open); #120 is closed not planned.

Ownership is as set out by those amendments: #160 owns retained runtime/recognizer provenance (U1–U7, non-frozen U8, U9, U12–U14 and U16); #140 owns U10, U15, frozen-layout U8, exact-bundle notices/authenticity and the release-time record (including the U13 decision record); #161 owns U11 and native Linux/macOS; #141 owns signing only. The #160 issue body, last edited 2026-12-11, predates both amendments: its #120 ownership claim for U1–U4 and independent legal-review gate for U13 are superseded.

Maintainer approvals on 2026-12-21: public web-page lookups are fine; review targets sherpa-onnx/core 2.0.4; the U4 manifest-label decision is deferred. A separate approval authorized STATIC inspection of the three locked wheels described below. No execution/import/load/install, upstream contact, dependency/lock/manifest changes, artifact admission or distribution was authorized or performed.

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

**Still open:** Which workflow run and inputs produced the archive, build authenticity, and the sherpa-core development-use-only restriction remain open as in the earlier U5 evidence. A matching DLL does not establish recipe or build-run identity.

**Needs approval:** Any further acquisition or inspection beyond the approved static pass, and any distribution decision.

### U7 — compiled-in sherpa components

**Observed:** The v2.0.4 cmake pins changed: kaldi-decoder v0.4.0 → v0.6.5 (`05ff4b0350eb6e18f670d0c78903b3c5dab436e4321dffd90ef14f26ea6d7c85`); kaldi-hmm-gmm v1.2.1 → v1.4.0 (`8bf0e2e13fe9f2a8d24ac6cc8ec74baba2e7d97dbe75da6b2733b0733b02d59b`); kaldi-native-fbank v1.23.1 → v1.23.3 (`1f14b426da8701b6e14acf6c72e7517f42710d7239dc2868e6610b8fc46ae4b0`); kaldifst v1.9.0 → v1.9.2 (`8007cfde794f6c5e287d0e5e22753c1cf3503c9b02512fbcd6dc5d75e5b41fa2`); openfst fork v1.8.5-2026-07-09 → v1.8.5-2026-11-21 (`9ea090fd9b17cf4edfbc47ab49f0645d1b70eb48cd21047c1897509c379a9ef1`). Openfst build options `HAVE_LOOKAHEAD` and `HAVE_NGRAM` changed OFF → ON, adding libraries `sherpa-onnx-fstlookahead` and `sherpa-onnx-fstngram`; source comments cite Vosk. New-pin license-file first-line reads: kaldi-decoder v0.6.5 and kaldi-native-fbank v1.23.3 LICENSE Apache-2.0 (11,358 B); kaldi-hmm-gmm v1.4.0 and kaldifst v1.9.2 LICENSE 11,728 B (Apache-2.0 text with Kaldi “Legal Notices” preamble; identical git blob `ee06cfc7`); openfst COPYING 559 B (Apache-2.0 header only). This was a heuristic read, not component-by-component license review.

**Observed:** The 2.0.4 string scan found component markers and counts in the Appendix. `_deps` source-directory names include kaldi_decoder, kaldi_hmm_gmm, kaldi_native_fbank, kaldi_native_io, kaldifst, openfst and simple-sentencepiece, without version numbers; the binary strings do not confirm the cmake-pin versions. `json_abi_v3_12_0` occurs in sherpa binaries. OpenFst lookahead and ngram class names occur in `_sherpa_onnx.pyd`, `sherpa-onnx-c-api.dll` and `sherpa-onnx-cxx-api.dll`. “vosk” occurs once in the `.pyd`, in a config help string. MPL/GPL hits are short fragments, not license text; no component was identified. `espeak` matches are speaker/wespeaker substrings and deprecation strings stating espeak-ng is no longer used since v2.0.0. Utf8proc, kissfft and Eigen marker counts are zero.

**Inferred/unverified:** The OpenFst class names are consistent with the cmake option change. simple-sentencepiece v0.7, kaldi_native_io v1.23.2, utf8proc v2.12.0, hclust-cpp, kissfft, nlohmann/json v3.12.0 and eigen appear unchanged because they are not in the modified-file list. Zero marker hits do not establish absence.

**Still open:** Component versions are unconfirmed by these binary paths; the MPL/GPL fragments remain unexplained and are not license text. Component license/notice obligations remain open. The 2.0.3 U7 marker table does not transfer; this 2.0.4 scan is the current scan, but remains a string scan, not a component or license review.

**Needs approval:** Further binary inspection beyond this static pass. Public-page source review of new component pins needs no approval.

### U9 — missing license files and blake3 notices

**Observed:** The sherpa-onnx 2.0.4 wheel contains its dist-info LICENSE (11,560 B); the size and SHA-256 match 2.0.3 evidence. The core wheel contains no license or notice-like file, consistent with the 2.0.3 Appendix C inventory. The blake3 1.0.12 wheel contains dist-info LICENSE and a CycloneDX SBOM (details in Appendix).

**Inferred/unverified:** The v2.0.4 core-wheel workflow file is not in the modified-file list; it likely remains unchanged and copies only onnxruntime DLL, sherpa-onnx DLLs/libs and headers, not LICENSE/notices.

**Still open:** Missing core-wheel notices and blake3 Rust-crate notices remain open; the SBOM is not a conclusion about required attribution or notices.

**Needs approval:** Any further acquisition/inspection or distribution decision.

### U12 — authenticity and provenance

**Observed:** PyPI size and SHA-256 metadata for each locked Windows file listed above matches the lock, none is yanked. The blake3 1.0.12 provenance endpoint returned HTTP 200 and its attestation subject digest matches the lock hash; sherpa 2.0.4 and core 2.0.4 returned HTTP 404; onnxruntime 1.32.0 returned HTTP 404 on the 2026-12-21 recheck. Static inspection hash-checked all three downloaded wheels against the lock.

**Inferred/unverified:** Matching public metadata and a matching attestation subject digest do not establish a locally checked binary. The blake3 attestation signature was not cryptographically verified.

**Still open:** Authenticity beyond hash matching; the attestation and Authenticode signatures remain unverified.

**Needs approval:** Read-only Authenticode/signature checks on 2.0.4 / 1.0.12 files and cryptographic verification of the blake3 PyPI attestation.

### U14 — ORT MPL/Eigen mapping

**Observed:** The 2.0.3 notice mapping does not cover Microsoft ORT 1.32.0 wheel binaries; those binaries remain unscanned. The blake3 1.0.12 SBOM lists crate components and license expressions, including the eight registry-path crate identities (see Appendix).

**Inferred/unverified:** No new 1.32.0 component-to-notice mapping is established by this reconciliation.

**Still open:** Full MPL-2.0 covered file set, binary correspondence and corresponding source remain unassessed.

**Needs approval:** Microsoft ORT 1.32.0 wheel download and marker/ThirdPartyNotices MPL/Eigen mapping.

### U1–U4 — wav2vec2 artifact and label

**Observed:** Converted repository pin `729c1a6730fb549c20a1c73a3d3f96f11020225e` remains head of main (2025-08-13T09:05:52Z; two commits); no license field/tag. `onnx/model.onnx` is 377,911,891 B, LFS SHA-256 `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1`, matching the manifest; `vocab.json` is 358 B. Base `facebook/wav2vec2-base-960h` head is `22aad52d435eb6dbaf354bdad9b0da84ce7d6156` (2022-11-14), card metadata says apache-2.0, and its tree has no LICENSE/NOTICE; keyword scan of card found no attribution statement. OpenSLR SLR12 page says “License: CC BY 4.0”. Pinned converted-repo `quantize_config.json` says modes fp16, q8, int8, uint8, q4, q4f16, bnb4; per_channel false; reduce_range false; quant_type 1; is_symmetric true. Converter Space history records migration from transformers.js to optimum at `4c3693cecc` on 2026-04-07, consistent with earlier evidence; candidate pre-upload revision `1c2d5266` was not refetched.

**Inferred/unverified:** The quantize config does not establish which run produced `model.onnx`.

**Still open:** U1 converted-weights license, U2 converter revision/terms and U3 LibriSpeech attribution flow-through remain open; no new license fact was found. For U4, pinned file is FP32 while manifest says `precision="int8"`. Maintainer deferred label decision on 2026-12-21; no code/manifest change. #124 remains open to record exact aligner identity (hash `00b7cc69...`) and runtime versions with evidence and describe “FP32 bytes labeled int8”. #104 closed 2026-12-21, and existing “wav2vec2 base INT8” wording remains in [speech qualification protocol](speech-qualification-protocol.md), [speech-boundary research](speech-boundary-research-2026-12.md) and [verification evidence](verification-evidence.md). Correcting the label changes D46 identity and invalidates compatible stored results; it needs maintainer decision and implementation work.

**Needs approval:** Any label correction, model acquisition or implementation action; none is authorized here.

### U16 — Parakeet model provenance

**Observed:** `csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8` pin `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` remains main head (2026-11-07T05:47:26Z, “first commit”), license cc-by-4.0 in tags/card. Current encoder, decoder and joiner sizes/LFS hashes match manifest (652,282,309 B, `92a10bd9...`; 7,257,753 B, `4d097bae...`; 1,739,080 B, `77a29f3e...`); `tokens.txt` 9,384 B non-LFS. The earlier 2025-08-16 upload had different bytes for all three ONNX files: encoder 652,184,296 B (`a32b12d17bbb...`), decoder 7,257,753 B (`b6bb6496...`), joiner 1,739,080 B (`79461643...`); tokens identical. Public producer script `k2-fsa/sherpa-onnx/scripts/nemo/parakeet-tdt-0.6b-v2/export_onnx.py` exports encoder/decoder/joiner from NVIDIA `.nemo` using NeMo `.export`, then `onnxruntime.quantization.quantize_dynamic`: QUInt8 encoder and QInt8 decoder/joiner. Workflow `.github/workflows/export-nemo-parakeet-tdt-0.6b-v2.yaml` is workflow_dispatch, Python 3.11, and publishes by git commit “first commit”. Script at `d0d6a35d4c` (2026-11-07T05:32:29Z, PR #4167) pins `nemo_toolkit['asr']` unpinned, numpy<2, onnx==1.17.0, onnxruntime==1.17.1. PR #4188 on 2026-11-11 changed workflow afterwards; current master run.sh pins onnx 1.23.2 and onnxruntime 1.31.1. NVIDIA card `nvidia/parakeet-tdt-0.6b-v2` head `c00e3877...`, last modified 2026-11-19T22:38:38Z, license cc-by-4.0 and says “GOVERNING TERMS: Use of this model is governed by the CC-BY-4.0 license”. Pinned conversion README has attribution to NVIDIA's CC BY 4.0 weights, sherpa-onnx Apache-2.0 export code and “NVIDIA does not endorse this package.” `manifest.py` already carries `attribution="NVIDIA parakeet-tdt-0.6b-v2; int8 ONNX conversion by sherpa-onnx/k2-fsa."`

**Inferred/unverified:** The pinned files are a 2026-11-07 re-export rather than the 2025 upload. Their production by the `d0d6a35d4c` script is inferred from timing and commit message only: public Actions run list returned no runs. NeMo/torch versions and exact checkpoint revision are unknown; script downloads floating `nvidia/parakeet-tdt-0.6b-v2` `resolve/main`.

**Still open:** Training-data license flow-through, exact run producing the pinned files, whether app/docs must surface attribution, and redistribution/download terms remain open. Model is not bundled; D144 on-demand download is not a waiver.

**Needs approval:** Any model download, execution or further review beyond public-page observations.

### U8 — loader and sessions

**Observed:** Existing authorized execution/import/session tests cover 2.0.3 / 1.0.11 only. The newly inspected wheels were not executed, imported, loaded or installed.

**Inferred/unverified:** They do not establish 2.0.4 loader behavior or frozen-layout behavior.

**Still open:** Parakeet/sherpa construction and inference remain untested; frozen-layout checks are owned by #140.

**Needs approval:** Frozen-layout and Parakeet/sherpa session tests require separate authorization; no new execution is authorized.

### U13 — release-time record

**Observed:** This page records per-artifact facts only. The maintainer's release-time record belongs with #140.

**Inferred/unverified:** No release-time decision or record is established here.

**Still open:** U13 remains open for exact-artifact identity/facts/notices/actions and the maintainer's release-time decision under the 2026-12-17 amendment; independent legal review is not a gate.

**Needs approval:** Exact-bundle inspection and release-time disposition, owned by #140.

## Coordination notes

The sherpa-onnx v2.0.4 CHANGELOG first 60 lines describe Vosk streaming ASR support in C++/examples, Piper/Vietnamese additions and “Cap ONNX Runtime threads at the CPUs the process may use (#4394)”; no license/notice statement was found. The thread cap is a runtime behavior change relevant to worker/thread settings (#131 limits, #123); it should be checked separately and is not a provenance finding. Cause of the 1.13 MB core-wheel growth was not found in public pages. **Inferred, unverified:** plausible contributors include Vosk and fst lookahead/ngram.

Parakeet/sherpa construction or inference and frozen-layout tests remain unauthorized; #140 owns frozen layout. U13 here supplies per-artifact facts only; #140 owns the maintainer release-time record. The #160 issue-body statements predating the 2026-12-17 and 2026-12-19 amendments are superseded as described above.

## Evidence limits

The three locked wheels (`sherpa_onnx-2.0.4-cp314-cp314-win_amd64`, `sherpa_onnx_core-2.0.4-py3-none-win_amd64`, `blake3-1.0.12-cp314-cp314-win_amd64`) were downloaded from the URLs in `uv.lock` on 2026-12-22T00:04Z (local date 2026-12-21), matched to lock size and SHA-256, and statically inspected using a path-checking standard-library extractor and PE header/string parsing. Nothing was executed, imported, loaded or installed. Authenticode signatures were not verified; only certificate-table presence was observed. Worker scratch outputs are not retained in the repository; the numbers below are the evidence retained here. Public pages do not prove historical build inputs or execution. Earlier 2.0.3 / 1.0.11 binary inventories, notice mapping, 2026-12-10 Authenticode check and U8 tests remain version-specific. First-line license reads and marker/config scans are not component-by-component license, notice or artifact reviews. No legal conclusion is made.

Prioritized next evidence steps:

1. **Needs approval:** Download the Microsoft onnxruntime 1.32.0 wheel and map binary markers to ThirdPartyNotices MPL/Eigen (U6/U14).
2. **Needs separate approval:** Read-only Authenticode/signature checks on 2.0.4 / 1.0.12 files (uses OS code).
3. **Needs separate approval:** Cryptographically verify the blake3 1.0.12 PyPI attestation (requires sigstore tooling).
4. **Needs separate approval:** Frozen-layout and Parakeet/sherpa session tests; #140 owns frozen layout.
5. Public-page source review of new component sources at pinned tags for notices (no approval needed); optionally check public pages for the cause of the 1.13 MB core-wheel growth.

## Static inspection of the locked wheels (2026-12-22Z)

### Appendix: detailed static findings

**Observed:** The three wheel RECORD files were consistent: 13/13 hashed members matched for sherpa_onnx 2.0.4, 17/17 for sherpa_onnx_core 2.0.4, and 8/8 for blake3 1.0.12. METADATA declares sherpa_onnx license “Apache licensed, as found in the LICENSE file”, core Apache-2.0, blake3 `CC0-1.0 OR Apache-2.0`. The sherpa_onnx dist-info LICENSE is 11,560 B, SHA-256 `3ddf9be5c28fe27dad143a5dc76eea25222ad1dd68934a047064e56ed2fa40c5`, same size/hash as 2.0.3 evidence. The core wheel ships no license or notice-like file, also true for 2.0.3 (Appendix C). The blake3 dist-info LICENSE is 19,004 B, SHA-256 `ec0404d8e25af25dda85d3cfd110fe7e758852b84f26fba9f26ee9499b24fc12`, same as 1.0.11; it also ships `blake3-1.0.12.dist-info/sboms/blake3.cyclonedx.json`, 35,265 B, SHA-256 `2174d1512c35e79c50d73253b55b49ea2bf4afd26c3242e3e8f5209f640c9390`.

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
