# Speech runtime and converted-model provenance evidence (#105) — artifact details

[Parent record and current limitations](speech-runtime-provenance-evidence.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

## wav2vec2 converted model

### Pinned identity (manifest versus recomputed)

| File | Bytes | SHA-256 | Result |
| --- | ---: | --- | --- |
| `onnx/model.onnx` @ `729c1a6730fb549c20a1c73a3d3f96f11020225e` | 377,911,891 | `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1` | Recomputed from the downloaded file; matches [manifest](../src/muteinous/infrastructure/inference/manifest.py), the Hugging Face LFS pointer and the tree API. |
| `vocab.json` @ same revision | 358 | `4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5` | Recomputed; matches manifest. |

### Repository state at the pin (fetched 2026-12-05)

- Pinned README ([raw](https://huggingface.co/onnx-community/wav2vec2-base-960h-ONNX/raw/729c1a6730fb549c20a1c73a3d3f96f11020225e/README.md)): front matter `library_name: transformers.js`, `base_model: [facebook/wav2vec2-base-960h]`; body: "This is an ONNX version of facebook/wav2vec2-base-960h. It was automatically converted and uploaded using this space." linking the `onnx-community/convert-to-onnx` Space. There is **no `license` field**.
- [Model API](https://huggingface.co/api/models/onnx-community/wav2vec2-base-960h-ONNX/revision/729c1a6730fb549c20a1c73a3d3f96f11020225e): tags `transformers.js`, `onnx`, `wav2vec2`, `automatic-speech-recognition`, `base_model:facebook/wav2vec2-base-960h`, `base_model:quantized:facebook/wav2vec2-base-960h`; **no `license:` tag**; created 2025-08-13T09:05:45Z.
- [Tree at the pin](https://huggingface.co/api/models/onnx-community/wav2vec2-base-960h-ONNX/tree/729c1a6730fb549c20a1c73a3d3f96f11020225e?recursive=true): `.gitattributes`, `README.md`, `config.json`, `preprocessor_config.json`, `quantize_config.json`, `special_tokens_map.json`, `tokenizer.json`, `tokenizer_config.json`, `vocab.json`, and `onnx/` with `model.onnx`, `model_bnb4.onnx`, `model_fp16.onnx`, `model_int8.onnx` (95,212,776 B, SHA-256 `2aa77535eea4282df0374ff011c330e7abd84010f5d0cc079e5ed6c8ede2b6c5`), `model_q4.onnx`, `model_q4f16.onnx`, `model_quantized.onnx` and `model_uint8.onnx` (both 95,212,816 B, SHA-256 `1d9a366c27b2966625cd5035ac3db8847c53bba617169912bb251b42975a3a22`). **No LICENSE or NOTICE file.**
- [Commit history](https://huggingface.co/api/models/onnx-community/wav2vec2-base-960h-ONNX/commits/main): two commits, both by `Felladrin` on 2025-08-13: `c93f6a8893405c5208d9a808a8e95c8098cc7226` "initial commit" (09:05:45Z) and `729c1a6730fb549c20a1c73a3d3f96f11020225e` "Upload folder using huggingface_hub" (09:05:52Z). **As of the 2026-12-05 fetch, the pin is the `main` head and no newer revision exists.**

### Static ONNX parse of the pinned `model.onnx`

| Field | Observed |
| --- | --- |
| `producer_name` / `producer_version` | `pytorch` / `2.7.1` |
| `ir_version`, opset | IR 7; one opset import, default domain, version 14 |
| `domain`, `doc_string`, `metadata_props`, `model_version` | empty / empty / none / unset (no embedded converter provenance) |
| Graph | `main_graph`, 775 nodes, all in the default `ai.onnx` domain |
| Op histogram | Add 172, MatMul 98, Mul 91, ReduceMean 52, Transpose 51, Reshape 48, Div 46, Concat 36, Sub 26, Pow 26, Sqrt 26, Unsqueeze 25, Gather 24, Erf 20, Shape 12, Softmax 12, Conv 8, InstanceNormalization 1, Slice 1. No `QuantizeLinear`, `DequantizeLinear`, `ConvInteger`, `MatMulInteger` or custom-domain ops. |
| Initializers | 229 total: FLOAT 219 (94,396,454 elements, 377,585,816 raw bytes); INT64 10. No external-data initializers. |
| Inputs / outputs | `input_values` FLOAT `[batch_size, sequence_length]`; `logits` FLOAT `[batch_size, <derived length>, 32]` |

Conclusion F1: 94,396,454 × 4 B ≈ 377.6 MB, i.e. the file is the full-precision export. The manifest `ModelSettings(precision="int8")` for this artifact is a label discrepancy. The label flows into the weight-free identity (`wav2vec2_identity` in [identities.py](../src/muteinous/infrastructure/inference/identities.py)), which is part of the speech-analysis validity signature (D46). **The manifest was not changed here:** correcting it alters identities and invalidates compatible stored results, so it is a maintainer decision (separately from the license questions). The unpinned `model_int8.onnx` sibling is a different file with a different hash; nothing here qualifies it.

### Base model and training data

- [`facebook/wav2vec2-base-960h`](https://huggingface.co/api/models/facebook/wav2vec2-base-960h): `sha` `22aad52d435eb6dbaf354bdad9b0da84ce7d6156`, last modified 2022-11-14, card front matter `license: apache-2.0`, `datasets: librispeech_asr`. Its file list has **no LICENSE or NOTICE file**; the declaration is card metadata only. No commit exists after 2022-11-14, so a 2025 conversion of its `main` could only have read that revision (inferred; the converted repo records no source revision).
- Training data: the card names `librispeech_asr` (960 hours). [OpenSLR SLR12](https://www.openslr.org/12/) lists LibriSpeech under **CC BY 4.0**. Whether attribution obligations of the data license pass to the weights was not assessed and the base card gives no attribution statement.

### Converter evidence (candidate only)

- Current [Space](https://huggingface.co/spaces/onnx-community/convert-to-onnx): head `cf11c4db186d67e0da4bd01665c783cba5dd5af7` (2026-11-16); README front matter `license: apache-2.0`; contains `license.txt` (Apache-2.0 text). Since 2026-04-07 it uses `optimum` instead of the earlier `transformers.js` conversion script, so **the current Space is not the tool that ran in 2025**.
- Last Space commit before the 2025-08-13 upload: `1c2d5266b0cdd1bed3d85268c5fa5cc7d77f607b` (2025-08-08, "Update `transformers_version` to `3.7.1`"; next commit `ab9a0fe01b…` on 2025-08-19). At that revision `requirements.txt` pinned `transformers[torch]==4.49.0`, `onnxruntime==1.20.1`, `optimum@git+https://github.com/huggingface/optimum.git@b04feaea78cda58d79b8da67dca3fd0c4ab33435`, `onnx==1.17.0`, `onnxslim==0.1.48`, `numpy==2.2.6`, `tqdm==4.67.1` (unpinned: `huggingface_hub`, `streamlit`, and the `torch` extra's version); `app.py` set `transformers_version = "3.7.1"`, fetched that transformers.js tag archive and ran `python -m scripts.convert --quantize --model_id <model>`, then uploaded with `HfApi.upload_folder`. The README has `license: apache-2.0` and the repository includes `license.txt` (11,357 B).
- This is **consistent with** the observed artifact (PyTorch exporter, opset 14, `model_int8`/`q4`/`bnb4` siblings, "Upload folder using huggingface_hub") but **does not prove** it: torch 2.7.1 (observed in the ONNX) is not pinned by that requirements file, the transformers.js `scripts/convert` source at that tag was not examined, and the licenses of the converter's own dependencies (transformers.js, optimum, onnx, onnxslim, torch) were not examined.

### Apache-2.0 obligations that would apply if the base weights are redistributed (§4, fetched from [apache.org](https://www.apache.org/licenses/LICENSE-2.0.txt))

Redistribution of the Work or Derivative Works requires: (a) giving recipients a copy of the License; (b) prominent notices on modified files; (c) retaining copyright, patent, trademark and attribution notices from the Source form; (d) reproducing the attribution content of any `NOTICE` file the Work includes. Neither the base nor the converted repository ships a NOTICE file. Muteinous does not redistribute or mirror the model (it downloads the pinned artifact from upstream after user approval, per D144), so these obligations would attach to any future bundling/mirroring decision; whether a format conversion is a "Derivative Work", and who the licensor of the converted bytes is, are legal questions not resolved here.

### wav2vec2 aligner identity and runtime record (2026-12-23, #209)

Recorded 2026-12-23T04:45–04:47Z on Windows 11 x64 (10.0.26300), at base commit `69964c8b50909e00afbe578ea2103a4658f43b29`, with the [U4 label correction](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209). The environment was set up from the committed `uv.lock` with `task setup` in uv offline mode. Previously cached model files were used; nothing was downloaded.

**Files.** Recomputed with `Get-FileHash`; both match the manifest. The application's `ModelStore.resolve_active` also accepted them.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `onnx/model.onnx` (cached as `model.onnx`) | 377,911,891 | `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1` |
| `vocab.json` | 358 | `4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5` |

The model file is **FP32**. This rests on the F1 static parse of the same bytes above; the file was not parsed again. Before this change the manifest labeled these FP32 bytes `int8`, and earlier records that say “wav2vec2 base INT8” follow that label.

**Runtime.** CPython 3.14.11; `onnxruntime` 1.32.0 (build `git-commit-id=fab30a4`, CPU execution provider); `numpy` 2.5.5. The recognizer side of the signature used `sherpa-onnx` and `sherpa-onnx-core` 2.0.4. Installed ONNX Runtime binaries, hashed from the environment, match those in the [locked-wheel inspection](speech-runtime-provenance-evidence-160-reconciliation.md#ort-1320-wheel):

| Binary | SHA-256 |
| --- | --- |
| `onnxruntime.dll` | `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9` |
| `onnxruntime_providers_shared.dll` | `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1` |
| `onnxruntime_pybind11_state.pyd` | `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba` |

**Identity.** The aligner identity is now:

```json
{"engine": "onnxruntime", "model": "wav2vec2-base-960h-onnx", "precision": "fp32",
 "revision": "729c1a6730fb549c20a1c73a3d3f96f11020225e", "version": "1.32.0"}
```

In this environment the planned speech-analysis signature SHA-256 was `4a6c4782204d35ea559d3da2a74a71d851c39dc7d873aef7b19894c220163c23` with the `int8` label (measured before the edit) and `53c5686acba443fc4069e8d0106d20a5c7216413457cb647f0527077b32d3ead` with `fp32`. The recognizer identity, including `int8`, did not change.

**Smoke check and limits.** The wav2vec2 aligner was constructed from the cached files, its identity equaled the planned one, and it returned one timing entry for one word over synthetic noise. This is not a timing or quality measurement. The Parakeet recognizer was not constructed. One Windows machine only; no Linux or macOS run, and no authenticity check beyond the hashes.

## Runtime Python dependency graph

From wheel `METADATA` `Requires-Dist` (default extras) and [uv.lock](../uv.lock):

- Muteinous → `blake3` 1.0.11, `numpy` 2.5.5, `onnxruntime` 1.32.0, `sherpa-onnx` 2.0.3.
- `onnxruntime` 1.32.0 → `flatbuffers`, `numpy>=1.21.6`, `packaging`, `protobuf>=4.25.8` (locked: 25.12.19, 2.5.5, 26.4, 7.36.2).
- `sherpa-onnx` 2.0.3 → `sherpa-onnx-core==2.0.3`.
- `blake3`, `flatbuffers`, `packaging`, `protobuf`, `sherpa-onnx-core` declare no further runtime requirements.

### Lock verification and declared licenses

All eight wheels were downloaded from their `uv.lock` URLs; SHA-256 **and** byte size matched the lock for each (Appendix A). One earlier partial `numpy` file in a scratch directory was detected as truncated by this check and re-downloaded before use.

| Package | Locked version | PyPI upload (win wheel / sole file) | Declared license (wheel METADATA / PyPI) | License files in wheel |
| --- | --- | --- | --- | --- |
| blake3 | 1.0.11 | 2026-10-08 | `CC0-1.0 OR Apache-2.0` | `LICENSE` (CC0 text + Apache-2.0 alternative) |
| numpy | 2.5.5 | 2026-11-15 | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` | `LICENSE.txt` plus component license files (Appendix C); LICENSE.txt also lists bundled OpenBLAS (BSD-3-Clause), LAPACK (BSD-3-Clause-Open-MPI) and GCC runtime (GPL-3.0-or-later WITH GCC-exception-3.1) |
| onnxruntime | 1.32.0 | 2026-11-13 | `MIT License` | `LICENSE` (MIT, Microsoft) and `ThirdPartyNotices.txt` (341,120 B, 6,325 lines) |
| sherpa-onnx | 2.0.3 | 2026-11-22 | "Apache licensed, as found in the LICENSE file" | `LICENSE` (Apache-2.0) |
| sherpa-onnx-core | 2.0.3 | 2026-11-22 | `Apache-2.0` | **none** |
| flatbuffers | 25.12.19 | 2025-12-19 | `Apache 2.0` | **none** |
| packaging | 26.4 | 2026-11-23 | `Apache-2.0 OR BSD-2-Clause` | `LICENSE`, `LICENSE.APACHE`, `LICENSE.BSD` |
| protobuf | 7.36.2 | 2026-09-17 | `3-Clause BSD License` | `LICENSE` (BSD-3-Clause, Google) |

PyPI upload times are from the PyPI JSON API on 2026-12-05. None of the eight releases is yanked.

## The two ONNX Runtime builds

| | Python `onnxruntime` wheel | `sherpa-onnx-core` wheel |
| --- | --- | --- |
| DLL path | `onnxruntime/capi/onnxruntime.dll` | `sherpa_onnx/lib/onnxruntime.dll` (byte-identical copy at `sherpa_onnx_core-2.0.3.data/data/Scripts/onnxruntime.dll`) |
| Bytes | 22,668,600 | 17,799,168 |
| SHA-256 | `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9` | `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25` |
| FileVersion / ProductVersion | `1.32.0.20261112.6.fab30a4` | `1.28.2` |
| Embedded build id string | `git-commit-id=fab30a4, fp8-kv-cache=1, build type=Release` | `git-commit-id=33ca962, fp8-kv-cache=1, build type=Release` |
| Builder evidence | CodeView path `N:\_work\1\s\build\Release\Release\onnxruntime.pdb` (path suggests a Microsoft build pipeline); company string "Microsoft Corporation" | No CodeView record; 482 source-path strings under `D:\a\onnxruntime-libs\onnxruntime-libs\onnxruntime\` (GitHub Actions layout of `csukuangfj/onnxruntime-libs`); version resource carries the same Microsoft company/product strings as the Microsoft build |
| Authenticode | Signature table present, issuer strings Microsoft Corporation / Microsoft Code Signing PCA 2024 (not cryptographically verified in the original pass; later [2026-12-10 check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) reports signature Valid) | **No signature table** |
| CRT | Imports `MSVCP140.dll`, `MSVCP140_1.dll`, `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll` (needs the VC++ runtime on the machine) | No VC runtime or UCRT DLL imports (static CRT inferred) |
| Exports | `OrtGetApiBase`, `OrtSessionOptionsAppendExecutionProvider_CPU` | same two exports |
| Third-party source trees referenced by build paths (linkage not verified) | not enumerated | protobuf, onnx, re2, abseil_cpp, microsoft_wil |
| Notices shipped in wheel | `LICENSE` (MIT) + `ThirdPartyNotices.txt` | **none** |

Additional observations:

- `onnxruntime_pybind11_state.pyd` (23,518,520 B, SHA-256 `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba`) carries `git-commit-id=fab30a4`, 3,227 `onnxruntime` namespace/path strings, **no import of and no string reference to `onnxruntime.dll`** (complete import table: `python314.dll`, `KERNEL32.dll`, `ADVAPI32.dll`, `MSVCP140.dll`, `MSVCP140_1.dll`, `api-ms-win-core-path-l1-1-0.dll`, `dbghelp.dll`, `SETUPAPI.dll`, `dxgi.dll`, `VCRUNTIME140_1.dll`, `VCRUNTIME140.dll`, ten `api-ms-win-crt-*` DLLs; delay-load `SHELL32.dll`). It appears to contain its own ORT implementation, so a Python environment holds ORT code in three places: `onnxruntime/capi/onnxruntime.dll`, the code embedded in the pybind module, and the sherpa-core 1.28.2 `onnxruntime.dll` (plus its byte-identical copy under `Scripts/`). `onnxruntime_providers_shared.dll` (21,856 B) is separate and carries a Microsoft Authenticode table (not cryptographically verified in the original pass; later [2026-12-10 check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) reports it Valid).
- `_sherpa_onnx.cp314-win_amd64.pyd` and `sherpa-onnx-c-api.dll` both import `onnxruntime.dll` by base name (no path). Which file the Windows loader satisfies that import with depends on DLL search/directory state and modules already loaded in the process. **That was not tested in the 2026-12-05 scope** (later U8 import/session tests are recorded [here](speech-runtime-provenance-evidence-binary-review.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10), and the [2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210)); [PR #76](https://github.com/heaje/muteinous/pull/76) reported both builds worked together on Windows CPU. Whether sharing a process is safe across the 1.28.2/1.32.0 API versions is therefore evidence-free here, not a finding of a defect.
- Sherpa recipe at tag [v2.0.3](https://github.com/k2-fsa/sherpa-onnx/tree/38016c6e0622e90bf417c35e8b47e0eb805af417) (`38016c6e0622e90bf417c35e8b47e0eb805af417`): [`cmake/onnxruntime-win-x64.cmake`](https://github.com/k2-fsa/sherpa-onnx/blob/38016c6e0622e90bf417c35e8b47e0eb805af417/cmake/onnxruntime-win-x64.cmake) fetches `csukuangfj/onnxruntime-libs` release `v1.28.2` and hash-pins `onnxruntime-win-x64-MT-Release-1.28.2.tar.bz2` at SHA-256 `cd7f757f7a38ce14238bc9198bee197a9430b42ec3ecadea3408dd2e832eb02e` (static CRT) or the `MD` archive `cdb3c68e317db991f85504e0f0ce5959528fba2c240b6c22e93366e80b3d2d58`. The GitHub release API reports those digests for assets of 6,272,151 B (MT Release) and 5,936,487 B (MD Release), published 2026-09-03. The wheel DLL's static-CRT shape matches the MT archive, but **the archive was not downloaded (it is not a lock pin), so correspondence between the archive contents and the wheel DLL is unverified.** **Superseded by the [2026-12-09 follow-up](speech-runtime-provenance-evidence-binary-review.md#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries):** the archive was downloaded under maintainer authorization and its `onnxruntime.dll` is byte-identical to the wheel DLL.
- [`build-wheels-win-x64.yaml`](https://github.com/k2-fsa/sherpa-onnx/blob/38016c6e0622e90bf417c35e8b47e0eb805af417/.github/workflows/build-wheels-win-x64.yaml) builds the core wheel with `SHERPA_ONNX_ENABLE_TTS=ON` and `BUILD_SHARED_LIBS=ON` and copies only `onnxruntime.dll`, `sherpa-onnx-*.dll/.lib` and C-API headers into the wheel tree; no license or notice file is copied. The `csukuangfj/onnxruntime-libs` [`windows-x64.yaml`](https://github.com/csukuangfj/onnxruntime-libs/blob/master/.github/workflows/windows-x64.yaml) checks out `microsoft/onnxruntime` at the release tag, builds `--build_shared_lib` (optionally `--enable_msvc_static_runtime`), and copies `LICENSE`, `ThirdPartyNotices.txt`, `Privacy.md`, `GIT_COMMIT_ID` from Microsoft's official release zip into its archive. The repository's GitHub license field is empty.
- `microsoft/onnxruntime` (repository page, REST API, `raw.githubusercontent.com`, tag `v1.32.0`, commit `fab30a4`) and `microsoft/onnxruntime-genai` returned HTTP 404 on 2026-12-05, including through authenticated `gh`. A web search found no announcement of a move or removal. The PyPI project links point to that location (Download: `https://github.com/microsoft/onnxruntime/tags`; Homepage `https://onnxruntime.ai`). Consequently the source for build `fab30a4`, and the upstream source of the 1.28.2 rebuild, could not be inspected here. The cause is unknown and may be transient. On 2026-12-09 the repository was reachable and the tags resolved (see [Addendum U6](speech-runtime-provenance-evidence-source-review.md#u6--microsoft-ort-1320-source-accessibility)); the cause of the 2026-12-05 404 remains unknown.
- ORT `ThirdPartyNotices.txt` keyword scan (heuristic, full file read for GNU/LGPL/GPL/AGPL terms): four matching lines in three contexts. (a) The Microsoft preamble (line 17) permits reverse engineering "to the extent required to debug changes to any libraries licensed under the GNU Lesser General Public License" (no LGPL component is named there). (b) The MPL-2.0 text's "Secondary License" definition (lines 446–447) lists GPL-2.0, LGPL-2.1 and AGPL-3.0. (c) Mbed TLS (line 5529) is "available under the Apache License 2.0 OR the GNU General Public License, version 2 or later. This distribution uses Mbed TLS under the Apache License 2.0." MPL-2.0 text and notices are present and Apache-2.0 and BSD notices are numerous; no unconditional GPL/LGPL/AGPL-licensed component notice was found. The MPL-2.0-covered components were not identified and their source-availability obligations were not assessed. The 2026-12-09 addendum (U14) found one MPL-2.0 text under the heading Eigen; obligations remain unassessed.

## sherpa-onnx 2.0.3 native code

- `sherpa-onnx-core` ships `sherpa-onnx-c-api.dll` (4,795,392 B), `sherpa-onnx-cxx-api.dll` (271,360 B), `onnxruntime.dll`, import libraries and C headers, plus the same three DLLs and `.lib` files again under `.data/data/Scripts/` (installed into the environment's `Scripts` directory). `sherpa-onnx` ships the 6,073,856 B `_sherpa_onnx.cp314-win_amd64.pyd` (the wheel ships an Apache-2.0 LICENSE in its dist-info). None of the sherpa binaries carries an Authenticode table; only the bundled `onnxruntime.dll` has a version resource.
- Build-path strings show source trees compiled into the binaries (linkage itself not verified): `kaldifst`, `kaldi_decoder`, `kaldi_hmm_gmm`, `kaldi_native_fbank`, `kaldi_native_io`, `simple-sentencepiece` and `openfst` (all seven were identified from `_deps` build-path strings). Their licenses and required notices were **not verified** and **no third-party notice file ships** with either sherpa wheel.
- **espeak-ng / GPL check (F8):** [CHANGELOG at the tag](https://github.com/k2-fsa/sherpa-onnx/blob/38016c6e0622e90bf417c35e8b47e0eb805af417/CHANGELOG.md) lists "Remove espeak-ng and piper-phonemize from sherpa-onnx (#4055)" under the `2.0.0` heading; the tag's `CMakeLists.txt` includes `openfst`, `kaldifst`, `kaldi-hmm-gmm` and `simple-sentencepiece` but no espeak; the `.pyd` strings say "espeak-ng is no longer used"; no `espeak_ng` symbol or source-path string was found. No GNU license text was found in the sherpa binaries.

## Other native components

- **numpy:** 19 `.pyd` files plus `libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll` (20,589,568 B; GNU-ld-style linker version 2.36, UCRT imports only) and a renamed Microsoft C++ runtime `msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll` (FileVersion `14.40.33810.0`, carries a Microsoft Authenticode table, not cryptographically verified in the original pass; later [2026-12-10 check](speech-runtime-provenance-evidence-release-and-provenance-followups.md#u12-authenticode-signature-check-2026-12-10-utc) reports it Valid). NumPy's own `LICENSE.txt` lists the GCC runtime library as `GPL-3.0-or-later WITH GCC-exception-3.1` for the OpenBLAS DLL. This is license-file text; the DLL's strings reference `libgfortran` (3 occurrences), but whether GCC runtime code is statically linked into it was not established. [Microsoft Learn, "Redistribute Visual C++ files"](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170) (fetched 2026-12-05): "Distribution of the Visual C++ Runtime Redistributable package, merge modules, and individual binaries is limited to licensed Visual Studio users and is subject to Microsoft Software License Terms." Obligations for a frozen Muteinous bundle were not assessed.
- **blake3:** one 489,472 B `.pyd`, dynamic VC runtime, license file present. Rust crate notices are not shipped in the wheel (consistent with the existing [dependency audit](source-validity.md#dependency-license-and-packaging-evidence)).
- **protobuf:** one `.pyd` (745,134 B) importing `msvcrt.dll` and `python3.dll`; wheel METADATA `License: 3-Clause BSD License`, description "UNKNOWN"; BSD license file present.
- **onnxruntime wheel VC++ dependency:** the Python `onnxruntime` wheel's DLLs and pybind module import system `MSVCP140*.dll`/`VCRUNTIME140*.dll`; they are not bundled in that wheel (the sherpa-core ORT build does not import them), and the wheel's own `_pybind_state.py` warns the user to install the 2019+ Visual C++ runtime.

