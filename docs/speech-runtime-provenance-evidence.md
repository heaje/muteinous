# Speech runtime and converted-model provenance evidence (#105)

Evidence record for [#105](https://github.com/heaje/muteinous/issues/105), collected 2026-12-05 against main `f535dde` (Windows x64, CPython 3.14 wheel set locked in [uv.lock](../uv.lock)). It supplements the [licensing inventory](licensing-inventory.md) and the [metadata-only checkpoint](https://github.com/heaje/muteinous/blob/b4b44a3cefff63ee6a9bd060b19d277d8190d7a7/.agents/handoffs/issue-105.md).

**This is evidence, not legal clearance.** No clearance, waiver or admission is claimed. Affected production admission and distribution stay blocked until the unresolved items below are resolved by the maintainer under [D167–D171](architecture/decisions.md#d167--license-muteinous-under-apache-20) and the [licensing policy](licensing.md#release-time-verification). This record does not change the manifest, lock or decision log; the [coordination register](../.agents/current-state.md) and [decision-coverage](architecture/decision-coverage.md) rows point to it and summarize its findings.

## Method and limits

- **Authorized acquisition only:** the eight Windows x64 wheels already pinned in `uv.lock`, and the two pinned wav2vec2 files from the exact pinned revision. Each was checked against its pinned SHA-256 (and size) and staged outside the repository. No other download, install or dependency/manifest change.
- **No downloaded artifact was executed** (only local parsing scripts were run, with `python -I`). No third-party binary, no ONNX Runtime session, no `import` of any downloaded module. Wheels were extracted by a path-validating extractor into empty directories and parsed statically with a small standard-library PE parser (machine, timestamps, import/delay-import/export tables, CodeView path, version-resource strings, Authenticode table presence, string scans). The ONNX file was parsed with a minimal protobuf wire reader (no `onnx` package).
- **Observer:** every item below was observed directly by the coordinating session on 2026-12-05 (downloads, hashes, parsing, web fetches). No subagent-reported evidence is included. Independent review history is in the pull request, not in this file.
- **Not covered:** Linux/macOS wheels and any other Python/ABI variant; runtime loader behavior (no downloaded artifact was executed); the Parakeet and whisper.cpp artifacts; Authenticode signatures were detected by table presence and issuer strings, **not** cryptographically verified; license-text scans are keyword heuristics, not a component-by-component license review.
- Web pages are dated snapshots. A current upstream page does not prove what ran historically.

## Findings and discrepancies at a glance

| # | Finding | Basis |
| --- | --- | --- |
| F1 | The pinned wav2vec2 `onnx/model.onnx` is **FP32**, not int8. The manifest label `precision="int8"` for `wav2vec2-base-960h-onnx` is inaccurate. | Static parse: 219 FLOAT initializers (94,396,454 parameters), 10 INT64, no INT8/UINT8 initializers, no quantize ops. The upstream converted repository separately contains an unpinned `onnx/model_int8.onnx`. |
| F2 | The converted repository declares **no license** and ships no LICENSE/NOTICE; the base card declares Apache-2.0 in metadata only. | Pinned README, API metadata, tree listing. |
| F3 | The exact converter revision and run are **not established**. A candidate Space revision is recorded. | Space commit history; the converted repo records no revision. |
| F4 | The two ONNX Runtime builds are **different versions from different builders**: 1.32.0 carrying a Microsoft Authenticode table (`onnxruntime` wheel; not cryptographically verified) versus a third-party rebuild of 1.28.2 without an Authenticode table (`sherpa-onnx-core` wheel). | PE version resources, hashes, signature table, embedded build paths. |
| F5 | The Python `onnxruntime` pybind module appears to **embed its own ORT implementation** and does not import `onnxruntime.dll`; the sherpa module and C API DLL **import `onnxruntime.dll` by name**. Which DLL the loader binds at runtime was not tested. | Import tables and string scans. |
| F6 | The `sherpa-onnx-core` wheel contains a Microsoft-derived `onnxruntime.dll` and build-path references to third-party source trees (linkage not verified) but ships **no LICENSE, NOTICE or ThirdPartyNotices**. It also installs three DLLs a second time under `Scripts/`. | Wheel listing and RECORD. |
| F7 | `flatbuffers` ships no license file in its wheel. `blake3`, `protobuf`, `packaging`, `numpy`, `onnxruntime`, `sherpa-onnx` ship license files. | Wheel listings (Appendix C). |
| F8 | No espeak-ng source paths, `espeak_ng` symbols or exported symbols were found by string scan in the sherpa-onnx 2.0.3 Windows binaries (the only espeak-ng strings are deprecation messages saying it is no longer used), and upstream removed espeak-ng in the 2.0 line; absence of statically linked stripped code is not proven. | CHANGELOG, `CMakeLists.txt` at the tag, binary strings. Static evidence only. |
| F9 | `github.com/microsoft/onnxruntime` (repo, tags, raw files, API) returned 404 on 2026-12-05, so the source for Microsoft build `fab30a4` could not be inspected. Cause unknown. Source availability was re-checked on 2026-12-09 (see the addendum, U6); the cause of the 2026-12-05 404 remains unknown. | Direct fetches; also `microsoft/onnxruntime-genai`. |
| F10 | `numpy` bundles an OpenBLAS DLL whose license file lists a GPL-3.0-or-later WITH GCC-exception-3.1 runtime component, and a renamed Microsoft VC++ runtime DLL. | numpy LICENSE.txt, PE version resource. |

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
| Authenticode | Signature table present, issuer strings Microsoft Corporation / Microsoft Code Signing PCA 2024 (not cryptographically verified) | **No signature table** |
| CRT | Imports `MSVCP140.dll`, `MSVCP140_1.dll`, `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll` (needs the VC++ runtime on the machine) | No VC runtime or UCRT DLL imports (static CRT inferred) |
| Exports | `OrtGetApiBase`, `OrtSessionOptionsAppendExecutionProvider_CPU` | same two exports |
| Third-party source trees referenced by build paths (linkage not verified) | not enumerated | protobuf, onnx, re2, abseil_cpp, microsoft_wil |
| Notices shipped in wheel | `LICENSE` (MIT) + `ThirdPartyNotices.txt` | **none** |

Additional observations:

- `onnxruntime_pybind11_state.pyd` (23,518,520 B, SHA-256 `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba`) carries `git-commit-id=fab30a4`, 3,227 `onnxruntime` namespace/path strings, **no import of and no string reference to `onnxruntime.dll`** (complete import table: `python314.dll`, `KERNEL32.dll`, `ADVAPI32.dll`, `MSVCP140.dll`, `MSVCP140_1.dll`, `api-ms-win-core-path-l1-1-0.dll`, `dbghelp.dll`, `SETUPAPI.dll`, `dxgi.dll`, `VCRUNTIME140_1.dll`, `VCRUNTIME140.dll`, ten `api-ms-win-crt-*` DLLs; delay-load `SHELL32.dll`). It appears to contain its own ORT implementation, so a Python environment holds ORT code in three places: `onnxruntime/capi/onnxruntime.dll`, the code embedded in the pybind module, and the sherpa-core 1.28.2 `onnxruntime.dll` (plus its byte-identical copy under `Scripts/`). `onnxruntime_providers_shared.dll` (21,856 B) is separate and carries a Microsoft Authenticode table (not cryptographically verified).
- `_sherpa_onnx.cp314-win_amd64.pyd` and `sherpa-onnx-c-api.dll` both import `onnxruntime.dll` by base name (no path). Which file the Windows loader satisfies that import with depends on DLL search/directory state and modules already loaded in the process. **That was not tested** (no downloaded artifact executed); [PR #76](https://github.com/heaje/muteinous/pull/76) reported both builds worked together on Windows CPU. Whether sharing a process is safe across the 1.28.2/1.32.0 API versions is therefore evidence-free here, not a finding of a defect.
- Sherpa recipe at tag [v2.0.3](https://github.com/k2-fsa/sherpa-onnx/tree/38016c6e0622e90bf417c35e8b47e0eb805af417) (`38016c6e0622e90bf417c35e8b47e0eb805af417`): [`cmake/onnxruntime-win-x64.cmake`](https://github.com/k2-fsa/sherpa-onnx/blob/38016c6e0622e90bf417c35e8b47e0eb805af417/cmake/onnxruntime-win-x64.cmake) fetches `csukuangfj/onnxruntime-libs` release `v1.28.2` and hash-pins `onnxruntime-win-x64-MT-Release-1.28.2.tar.bz2` at SHA-256 `cd7f757f7a38ce14238bc9198bee197a9430b42ec3ecadea3408dd2e832eb02e` (static CRT) or the `MD` archive `cdb3c68e317db991f85504e0f0ce5959528fba2c240b6c22e93366e80b3d2d58`. The GitHub release API reports those digests for assets of 6,272,151 B (MT Release) and 5,936,487 B (MD Release), published 2026-09-03. The wheel DLL's static-CRT shape matches the MT archive, but **the archive was not downloaded (it is not a lock pin), so correspondence between the archive contents and the wheel DLL is unverified.** **Superseded by the [2026-12-09 follow-up](#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries):** the archive was downloaded under maintainer authorization and its `onnxruntime.dll` is byte-identical to the wheel DLL.
- [`build-wheels-win-x64.yaml`](https://github.com/k2-fsa/sherpa-onnx/blob/38016c6e0622e90bf417c35e8b47e0eb805af417/.github/workflows/build-wheels-win-x64.yaml) builds the core wheel with `SHERPA_ONNX_ENABLE_TTS=ON` and `BUILD_SHARED_LIBS=ON` and copies only `onnxruntime.dll`, `sherpa-onnx-*.dll/.lib` and C-API headers into the wheel tree; no license or notice file is copied. The `csukuangfj/onnxruntime-libs` [`windows-x64.yaml`](https://github.com/csukuangfj/onnxruntime-libs/blob/master/.github/workflows/windows-x64.yaml) checks out `microsoft/onnxruntime` at the release tag, builds `--build_shared_lib` (optionally `--enable_msvc_static_runtime`), and copies `LICENSE`, `ThirdPartyNotices.txt`, `Privacy.md`, `GIT_COMMIT_ID` from Microsoft's official release zip into its archive. The repository's GitHub license field is empty.
- `microsoft/onnxruntime` (repository page, REST API, `raw.githubusercontent.com`, tag `v1.32.0`, commit `fab30a4`) and `microsoft/onnxruntime-genai` returned HTTP 404 on 2026-12-05, including through authenticated `gh`. A web search found no announcement of a move or removal. The PyPI project links point to that location (Download: `https://github.com/microsoft/onnxruntime/tags`; Homepage `https://onnxruntime.ai`). Consequently the source for build `fab30a4`, and the upstream source of the 1.28.2 rebuild, could not be inspected here. The cause is unknown and may be transient. On 2026-12-09 the repository was reachable and the tags resolved (see [Addendum U6](#u6--microsoft-ort-1320-source-accessibility)); the cause of the 2026-12-05 404 remains unknown.
- ORT `ThirdPartyNotices.txt` keyword scan (heuristic, full file read for GNU/LGPL/GPL/AGPL terms): four matching lines in three contexts. (a) The Microsoft preamble (line 17) permits reverse engineering "to the extent required to debug changes to any libraries licensed under the GNU Lesser General Public License" (no LGPL component is named there). (b) The MPL-2.0 text's "Secondary License" definition (lines 446–447) lists GPL-2.0, LGPL-2.1 and AGPL-3.0. (c) Mbed TLS (line 5529) is "available under the Apache License 2.0 OR the GNU General Public License, version 2 or later. This distribution uses Mbed TLS under the Apache License 2.0." MPL-2.0 text and notices are present and Apache-2.0 and BSD notices are numerous; no unconditional GPL/LGPL/AGPL-licensed component notice was found. The MPL-2.0-covered components were not identified and their source-availability obligations were not assessed. The 2026-12-09 addendum (U14) found one MPL-2.0 text under the heading Eigen; obligations remain unassessed.

## sherpa-onnx 2.0.3 native code

- `sherpa-onnx-core` ships `sherpa-onnx-c-api.dll` (4,795,392 B), `sherpa-onnx-cxx-api.dll` (271,360 B), `onnxruntime.dll`, import libraries and C headers, plus the same three DLLs and `.lib` files again under `.data/data/Scripts/` (installed into the environment's `Scripts` directory). `sherpa-onnx` ships the 6,073,856 B `_sherpa_onnx.cp314-win_amd64.pyd` (the wheel ships an Apache-2.0 LICENSE in its dist-info). None of the sherpa binaries carries an Authenticode table; only the bundled `onnxruntime.dll` has a version resource.
- Build-path strings show source trees compiled into the binaries (linkage itself not verified): `kaldifst`, `kaldi_decoder`, `kaldi_hmm_gmm`, `kaldi_native_fbank`, `kaldi_native_io`, `simple-sentencepiece` and `openfst` (all seven were identified from `_deps` build-path strings). Their licenses and required notices were **not verified** and **no third-party notice file ships** with either sherpa wheel.
- **espeak-ng / GPL check (F8):** [CHANGELOG at the tag](https://github.com/k2-fsa/sherpa-onnx/blob/38016c6e0622e90bf417c35e8b47e0eb805af417/CHANGELOG.md) lists "Remove espeak-ng and piper-phonemize from sherpa-onnx (#4055)" under the `2.0.0` heading; the tag's `CMakeLists.txt` includes `openfst`, `kaldifst`, `kaldi-hmm-gmm` and `simple-sentencepiece` but no espeak; the `.pyd` strings say "espeak-ng is no longer used"; no `espeak_ng` symbol or source-path string was found. No GNU license text was found in the sherpa binaries.

## Other native components

- **numpy:** 19 `.pyd` files plus `libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll` (20,589,568 B; GNU-ld-style linker version 2.36, UCRT imports only) and a renamed Microsoft C++ runtime `msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll` (FileVersion `14.40.33810.0`, carries a Microsoft Authenticode table, not cryptographically verified). NumPy's own `LICENSE.txt` lists the GCC runtime library as `GPL-3.0-or-later WITH GCC-exception-3.1` for the OpenBLAS DLL. This is license-file text; the DLL's strings reference `libgfortran` (3 occurrences), but whether GCC runtime code is statically linked into it was not established. [Microsoft Learn, "Redistribute Visual C++ files"](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170) (fetched 2026-12-05): "Distribution of the Visual C++ Runtime Redistributable package, merge modules, and individual binaries is limited to licensed Visual Studio users and is subject to Microsoft Software License Terms." Obligations for a frozen Muteinous bundle were not assessed.
- **blake3:** one 489,472 B `.pyd`, dynamic VC runtime, license file present. Rust crate notices are not shipped in the wheel (consistent with the existing [dependency audit](source-validity.md#dependency-license-and-packaging-evidence)).
- **protobuf:** one `.pyd` (745,134 B) importing `msvcrt.dll` and `python3.dll`; wheel METADATA `License: 3-Clause BSD License`, description "UNKNOWN"; BSD license file present.
- **onnxruntime wheel VC++ dependency:** the Python `onnxruntime` wheel's DLLs and pybind module import system `MSVCP140*.dll`/`VCRUNTIME140*.dll`; they are not bundled in that wheel (the sherpa-core ORT build does not import them), and the wheel's own `_pybind_state.py` warns the user to install the 2019+ Visual C++ runtime.

## Unresolved items and restrictions

Nothing below is resolved, waived or cleared by this document. Admission of the wav2vec2 artifact for production use, redistribution of the sherpa-onnx-core ONNX Runtime build, and any bundled/frozen distribution of the wheel set remain **blocked** until the maintainer resolves them.

Maintainer decisions of 2026-12-05 are recorded in U1, U4, U5 and U8 and in the [#105 comment](https://github.com/heaje/muteinous/issues/105#issuecomment-7449834035). They narrow the next steps; they do not resolve any item.

| ID | Unresolved item | Why unresolved / what would resolve it |
| --- | --- | --- |
| U1 | License and terms of the **converted weights** | Converted repo has no license metadata/file; base license is card metadata only. Maintainer decision 2026-12-05: no upstream inquiry and no hosted or self-converted model for now; the aligner is to be replaced, starting with research in [#116](https://github.com/heaje/muteinous/issues/116). The pinned artifact stays blocked for production admission. The manifest's `license_id="Apache-2.0"` records the base model's declaration, not a verified license of the converted bytes. |
| U2 | **Converter revision and terms for the actual run** | Candidate Space revision `1c2d5266b0…` recorded, not proven; converter dependency licenses (transformers.js 3.7.1 script, optimum, torch, onnx, onnxslim) unexamined. |
| U3 | **LibriSpeech (CC BY 4.0) attribution** flow-through to the weights | Not assessed; base card gives no attribution statement. |
| U4 | Manifest label `precision="int8"` for an FP32 file (F1) | Maintainer decision 2026-12-05: leave the label and document the discrepancy (this record); revisit with an aligner replacement (research in [#116](https://github.com/heaje/muteinous/issues/116); implementation not authorized). 120-D15 (2026-12-07; [replacement-aligner interview amendment](architecture/decisions.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120)) says to coordinate baseline FP32 label disposition with the replacement transition; it does not decide a correction. The label is unchanged and U4 remains open. Correcting it would require widening the `Precision` literal in `manifest.py` and changes the identity/signature under D46. Not changed here. |
| U5 | **Provenance and notices of the sherpa-core ORT 1.28.2 DLL** | Third-party rebuild; the wheel DLL is byte-identical to the DLL in the hash-pinned archive, and the archive notices were read (see [Addendum U5](#u5--sherpa-onnx-core-ort-1282-source-and-recipe-facts-only) and the [authorized static follow-up](#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries)). No Authenticode table; no LICENSE/ThirdPartyNotices in the wheel; builder repo has no declared license. Which workflow run and inputs produced the archive, build authenticity, and whether notices satisfy distribution obligations remain open. Maintainer decision 2026-12-05: development use only; distribution stays blocked until notices are resolved. |
| U6 | **Microsoft ORT 1.32.0 source/tag/commit accessibility** (F9 records a prior 404) | Source availability was confirmed 2026-12-09 (see [Addendum U6](#u6--microsoft-ort-1320-source-accessibility)); binary authenticity and build correspondence remain open under U12. The wheel's own LICENSE and ThirdPartyNotices are present. |
| U7 | Licenses/notices of **compiled-in sherpa components** (including kaldifst, kaldi-decoder, kaldi-hmm-gmm, kaldi-native-fbank, kaldi_native_io, simple-sentencepiece, openfst, fastcluster and nlohmann/json) | [Addendum U7](#u7--compiled-in-sherpa-components-source-recipe-disposition) and the [authorized static follow-up](#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries) record binary-tied component markers; utf8proc, kissfft and Eigen presence remains undetermined. Component licensing/notices remain open, and no notice file ships with either sherpa wheel. |
| U8 | **Loader/DLL duplicate** (F5, F6) | Which `onnxruntime.dll` the sherpa modules bind to in a real process, and the effect of three at-rest ORT copies, were not tested; requires separately authorized execution. Consolidation options are in the [105-D05 research](https://github.com/heaje/muteinous/blob/4e9d85c2648254dd1ef63c3bd08de2938e3f767b/.agents/handoffs/issue-105.md#105-d05--consolidation-feasibility-maintainer-authorized-research-only); none is adopted. Maintainer decision 2026-12-05: the loader test is not authorized for now; revisit after the aligner ([#116](https://github.com/heaje/muteinous/issues/116)) and context-judge runtime ([#97](https://github.com/heaje/muteinous/issues/97)) choices. The #125 closure does not authorize this test or change that revisit trigger. |
| U9 | Missing license files in `flatbuffers` and `sherpa-onnx-core`; blake3 Rust-crate notices | [Addendum U9](#u9--where-missing-license-text-can-be-obtained-source-only) identifies public license sources; the authorized [static follow-up](#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries) confirms the core wheel still ships no LICENSE or notices. Whether the archive’s LICENSE and notices satisfy any obligation is unassessed, and blake3 notices remain open. |
| U10 | numpy OpenBLAS/GCC-runtime notices and the renamed MSVC runtime; VC++ runtime requirement of ORT | Assess against the actual frozen layout and Microsoft redistribution terms before bundling. |
| U11 | **Linux/macOS binaries**, other Python versions, free-threaded wheels, other Windows ABIs | Not audited. |
| U12 | Authenticity beyond hash-matching the lock; Authenticode not cryptographically verified; the PyPI provenance endpoint returned HTTP 404 for each exact filename rechecked 2026-12-10: `onnxruntime-1.32.0-cp314-cp314-win_amd64.whl`, `sherpa_onnx-2.0.3-cp314-cp314-win_amd64.whl`, and `sherpa_onnx_core-2.0.3-py3-none-win_amd64.whl` (see [U12 recheck](#u12--2026-12-10-pypi-file-provenance-endpoint-recheck)). | Independent verification if distribution is planned. |
| U13 | **Legal review** | Not performed. |
| U14 | **MPL-2.0-covered components** in the ONNX Runtime wheel's `ThirdPartyNotices.txt` | [Addendum U14](#u14--mpl-20-components-in-the-ort-notices), [authorized static follow-up](#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries), and [2026-12-10 source-header follow-up](#u14-source-header-follow-up-2026-12-10-observed) record the 1.28.2 Eigen notice/source pin, Eigen DLL marker, and explicit MPL-2.0 headers in two cited source files. Full covered file set, binary correspondence, corresponding source and legal/distribution implications remain unassessed; the Microsoft 1.32.0 wheel binaries were not scanned. |

## Addendum 2026-12-09: source and recipe review (#105)

The 2026-12-09 work comprised public source/metadata review and the separately authorized static acquisition and inspection of the ORT archive and two locked sherpa wheels; no model was acquired and no native binary was executed, imported or loaded. On 2026-12-10 UTC, later public GETs checked PyPI file metadata for U12 and raw source headers for U14. Issue #125's closure comment was created at 2026-12-10T01:58:51Z, and the issue was verified closed at 2026-12-10T01:58:54Z. The [PR #134 review](https://github.com/heaje/muteinous/pull/134) is linked as the review location, not as a claim that approval is complete. This remains evidence only: no clearance, waiver, admission, or status change is claimed, and every U-row remains unresolved. Distinguish facts tied to exact inspected binaries from source-recipe observations and hypotheses; build-path strings do not prove linkage, and candidate archives do not prove wheel contents.

### U6 — Microsoft ORT 1.32.0 source accessibility

The [`microsoft/onnxruntime` repository](https://github.com/microsoft/onnxruntime) is reachable, has a GitHub MIT license field, and is not archived. Thus the 2026-12-05 404 in F9 was transient or has since been fixed; its cause is unknown.

Tag [`v1.32.0`](https://github.com/microsoft/onnxruntime/tree/v1.32.0) is a lightweight tag pointing to commit [`fab30a46491a40f5e4c968b80e8a59acbbb91b53`](https://github.com/microsoft/onnxruntime/commit/fab30a46491a40f5e4c968b80e8a59acbbb91b53), type `commit`. The committer date is `2026-11-13T06:12:11Z`; the message is “ORT 1.32.0 release cherry pick round 1 (#34174)”; GitHub reports the commit signature verified. That signature observation says nothing about binary authenticity. The `fab30a4` prefix matches the build id embedded in the inspected Microsoft DLL and pybind module. The DLL PE timestamp `2026-11-13T06:35:14Z` is 23 minutes after the commit: consistent, not proof of build correspondence.

The GitHub release [“ONNX Runtime v1.32.0”](https://github.com/microsoft/onnxruntime/releases/tag/v1.32.0) was published `2026-11-13T09:36:22Z`, is not draft or prerelease, and targets `rel-1.32.0`. Published assets include `onnxruntime-win-x64-1.32.0.zip`, 96,945,131 B, with GitHub-reported digest `sha256:aaa1d04fcf86bd31e84b90bc0cbde80e632bd0720dcc5d8ba05c4fe45c09d127`. This asset was not downloaded and is not the PyPI wheel; this is published metadata only.

The tag’s `ThirdPartyNotices.txt` (682,242 B as served by the GitHub contents API; UTF-16LE with BOM `FFFE`; 6,325 CRLF line breaks) contains mojibake box-drawing/accent characters. The served UTF-16LE bytes are not byte-identical to the wheel file. Re-encoding the decoded text with codepage 437 yields 341,120 bytes, SHA-256 `bf8073fd6a112ac2a656bb60799652127e881689e51d37ad20df446cd5188b2d`; the re-encoded text is byte-identical to `onnxruntime/ThirdPartyNotices.txt` in the locked onnxruntime 1.32.0 wheel (Appendix C: 341,120 B, same SHA-256). The codepage 437 transcoding was inferred by trial because it reproduces the wheel file’s SHA-256; re-encoding as UTF-8, ASCII, or Windows-1252 did not match. The tag’s `LICENSE` is 2,190 B, SHA-256 `10fbe915ee02a0a110489a2727ba2e6c7cf130fee5245b4a74e4bac173574bb7` as served; the wheel’s `onnxruntime/LICENSE` is 1,094 B, SHA-256 `c250d6278f0b47a6439fb7592b08b58a55eb9f535aa49a1db63211c3f982b674`. These LICENSE files were not shown identical. Their size difference is consistent with UTF-16 versus ASCII encoding of the same short file, but that is a hypothesis and was not checked.

This ties the shipped notices text to public source only under the inferred codepage 437 transcoding, and ties the build commit prefix to public source. It does **not** establish that the wheel DLL was built from this source or binary authenticity (U12), and does not change F4/F5/F6. U6 remains unresolved.

### U5 — sherpa-onnx-core ORT 1.28.2 source and recipe facts only

Microsoft ORT tag [`v1.28.2`](https://github.com/microsoft/onnxruntime/tree/v1.28.2) is a lightweight tag at commit [`33ca9628233dc8f002435e868d4c2e9f82766ca1`](https://github.com/microsoft/onnxruntime/commit/33ca9628233dc8f002435e868d4c2e9f82766ca1). Its `33ca962` prefix equals the `git-commit-id=33ca962` string embedded in the sherpa-core `onnxruntime.dll` recorded in F4. The previously unreachable upstream source for that build is publicly available at this tag; this establishes source availability only.

The [`csukuangfj/onnxruntime-libs`](https://github.com/csukuangfj/onnxruntime-libs) tag `v1.28.2` is a lightweight tag at commit [`5cc3d2e84d9eade2562cf29a93fa3a520a75ca57`](https://github.com/csukuangfj/onnxruntime-libs/commit/5cc3d2e84d9eade2562cf29a93fa3a520a75ca57); its GitHub license field is null and default branch is `master`. The workflow file at that tag is `.github/workflows/windows-x64.yaml`, whose defaults and trigger still say 1.27.1 (`release-v1.27.1-2` push branch; default version `1.27.1`). Version is supplied by workflow-dispatch input or release tag, so the file at that tag does not itself prove which input produced the 1.28.2 archive.

That workflow checks out `microsoft/onnxruntime` with `ref: v${ONNXRUNTIME_VERSION}` and submodules. It builds with `tools/ci_build/build.py --config <type> --compile_no_warning_as_error --skip_tests --build_shared_lib --disable_memleak_checker --cmake_generator "Visual Studio 17 2022"` and adds `--enable_msvc_static_runtime` when `use_static_crt=ON` (MT archives). It then downloads Microsoft’s official release zip `onnxruntime-win-x64-$version.zip` and copies `GIT_COMMIT_ID`, `LICENSE`, `Privacy.md`, `README.md`, `ThirdPartyNotices.txt`, and `VERSION_NUMBER` from it into the archive alongside the built `onnxruntime.dll/.lib/.exp`, `onnxruntime_providers_shared.*`, and headers. Thus the intermediate `onnxruntime-win-x64-MT-Release-1.28.2.tar.bz2` is designed to carry Microsoft LICENSE and ThirdPartyNotices; the sherpa wheel workflow already recorded above copies only DLL/lib/header files and drops them.

The hash-pinned MT archive contains the wheel’s DLL byte-for-byte, and the archive’s 1.28.2 `ThirdPartyNotices.txt` was read (see the [authorized static follow-up](#follow-up-2026-12-09-authorized-static-review-of-the-1282-archive-and-sherpa-binaries)). Still not established: that the recipe ran with these inputs, or the Microsoft-official-zip notice text versus what the built DLL contains. Maintainer decision remains: sherpa-core ORT is development-use only; distribution blocked until notices are resolved.

### U7 — compiled-in sherpa components: source-recipe disposition

The basis is the root CMakeLists.txt at sherpa-onnx tag [`v2.0.3`](https://github.com/k2-fsa/sherpa-onnx/tree/38016c6e0622e90bf417c35e8b47e0eb805af417), commit `38016c6e0622e90bf417c35e8b47e0eb805af417`: it includes kaldi-native-fbank, kaldi-native-io, kissfft, openfst, utf8proc, kaldifst, kaldi-decoder, kaldi-hmm-gmm, onnxruntime, simple-sentencepiece, portaudio, googletest, websocketpp, asio, json, and (when `SHERPA_ONNX_ENABLE_SPEAKER_DIARIZATION`, default ON and not overridden by the wheel workflow) hclust-cpp. `sherpa-onnx/csrc/CMakeLists.txt` links `sherpa-onnx-core` against `kaldi-native-fbank-core`, `utf8proc`, `kaldi-decoder-core`, `kaldi-hmm-gmm-core`, `ssentencepiece_core`, and (around line 484) `fstfar fst`. The `build-wheels-win-x64.yaml` core-wheel workflow passes `SHERPA_ONNX_ENABLE_TTS=ON`, `BUILD_SHARED_LIBS=ON`, and `SHERPA_ONNX_BUILD_C_API_EXAMPLES=OFF`, and does not set the diarization option; it stays at default ON. At this tag, `cmake/hclust-cpp.cmake` states that hclust-cpp is header-only and has no `CMakeLists.txt`; it fetches the source and calls `include_directories(${hclust_cpp_SOURCE_DIR})`, with no explicit link target. The `sherpa-onnx/csrc/CMakeLists.txt` lists `fast-clustering.cc` among speaker-diarization sources; whether it includes hclust headers was not examined.

**Source-recipe columns; binary observations are in the follow-up subsection.** These pins are from `cmake/*.cmake` at the tag; license-file descriptions are for files served at each pinned ref:

| Component | Pin | Pinned archive SHA-256 (from cmake) | License file at pin |
| --- | --- | --- | --- |
| kaldifst | v1.9.0 (`k2-fsa/kaldifst`) | `225d8377d1d262e3aedab23558fead106b4cbc83462fb29f1c5e7d9e3b0c14dd` | `LICENSE`: Apache-2.0 text with a Kaldi “Legal Notices” preamble |
| kaldi-decoder | v0.4.0 (`k2-fsa`) | `078f2ebb9927c19445096549f880b4ac6db14b7eeb263062f50697873901c955` | `LICENSE`: Apache-2.0 |
| kaldi-hmm-gmm | v1.2.1 (`csukuangfj`) | `8344681ef464373bab54d548877ffa1cc82c16097e4f0975ce7b497c2e5b6e33` | `LICENSE`: Apache-2.0 with Kaldi “Legal Notices” preamble |
| kaldi-native-fbank | v1.23.1 (`csukuangfj`) | `c9722d55bf791d591baf6f79c8db8c66b7eeacf3bec59a4ac37864eacf2e8f37` | `LICENSE`: Apache-2.0 |
| kaldi_native_io | v1.23.2 (`csukuangfj`) | `8c0eadd3aa2d9cafe62e82c2e3075a57bc41cac7e83f9553671413f07b070426` | `LICENSE`: Apache-2.0 with Kaldi “Legal Notices” preamble |
| simple-sentencepiece | v0.7 (`pkufool`) | `1748a822060a35baa9f6609f84efc8eb54dc0e74b9ece3d82367b7119fdc75af` | `LICENSE`: Apache-2.0 |
| openfst | v1.8.5-2026-07-09 (csukuangfj fork) | `2ff712a32952fcb01d351121a6bc8ccf4fdc6b2aa06ce8df2b3095dedd518c0e` | `COPYING`: short Apache-2.0 license header only |
| utf8proc | v2.12.0 (`JuliaStrings`) | `f564011d38b2888d583d510b08e69ffa15aa117155db1b9b49ef1dfe1fa25111` | `LICENSE.md` (utf8proc license, MIT-style plus Unicode data terms; terms not read in full) |
| hclust-cpp | tag 2026-02-25 (`csukuangfj`) | `8f14e024c709d73afb40ae69cb22de4b73dba67cbce40f2e518813da8139ab56` | `LICENSE`: BSD-style 2-clause notice with fastcluster (Mullner, Dalitz) copyrights; served bytes contain a non-UTF-8 character in the author name |
| kissfft | commit `febd4caeed32e33ad8b2e0bb5ea77542c40f18ec` (`mborgerding`) | `497103e664168ebe39580b757adbe616f6cf85a16572af581ca7bc42d0ab13fd` | `COPYING`: BSD-3-Clause (SPDX header) |
| nlohmann/json | v3.12.0 | `4b92eb0c06d10683f7447ce9406cb97cd4b453be18d7279320f7b2f025c10187` | `LICENSE.MIT` (MIT) |

utf8proc (linked per CMake) and hclust-cpp (header-only; its source directory is added to the include path when diarization is ON, which the wheel workflow leaves at default; compiled code from it is observed in the `.pyd` and C API DLL in the follow-up) are not in PR #113’s list of seven build-path-identified components; this extends that list. For kissfft, json, hclust-cpp, and all other components, binary observations and their limits are recorded in the follow-up; static or header-only code can leave no path strings, and a build-path string is not proof of linkage. `cmake/eigen.cmake` (Eigen 5.0.1, tarball SHA-256 `e9c326dc8c05cd1e044c71f30f1b2e34a6161a3b6ecf445d56b53ff1669e3dec`, from `gitlab.com/libeigen/eigen`) exists at the tag, but no `include(eigen)` was found in the root CMakeLists.txt, sherpa-onnx/csrc/CMakeLists.txt, or the kaldi-decoder, kaldifst, kaldi-hmm-gmm, hclust-cpp and onnxruntime cmake files (an incomplete search, not proof that nothing includes it); this record does not claim sherpa links Eigen. None of these components’ notices ship in either sherpa wheel (as recorded above).

Still unverified: utf8proc, kissfft and Eigen presence in the sherpa binaries (no markers were found; presence/absence is undetermined as detailed in the follow-up); component license/notice obligations for a distribution.

### U14 — MPL-2.0 components in the ORT notices

In the tag’s `ThirdPartyNotices.txt`—and, given the codepage 437 transcoding described under U6, in the wheel’s identical notices text—a case-sensitive keyword scan for `MPL` and `Mozilla Public` found exactly one MPL-2.0 license text, under the heading `Eigen` (heading at line 373; “MPL v2.0 / Mozilla Public License Version 2.0” at lines 375–376; Exhibit A/B around lines 739–754). No other entry cites MPL. This is a heuristic scan, not a component-by-component review.

ORT 1.32.0 (`fab30a4`) `cmake/deps.txt` pins `eigen` to the Eigen 5.0.1 release tag, archive URL [`https://github.com/eigen-mirror/eigen/archive/bc3b39870ecb690a623a3f49149a358b95c5781d/eigen-bc3b39870ecb690a623a3f49149a358b95c5781d.zip`](https://github.com/eigen-mirror/eigen/archive/bc3b39870ecb690a623a3f49149a358b95c5781d/eigen-bc3b39870ecb690a623a3f49149a358b95c5781d.zip), SHA1 `18eca78e961ac5e9123ccdff5035ab340dcc5e11`. `cmake/external/eigen.cmake` applies two local patches: `cmake/patches/eigen/s390x-build-werror.patch` and `cmake/patches/eigen/sse2-pcmp-lt-int64-sign.patch`; the latter is described in the CMake comment as a backport of [merge request 2831](https://gitlab.com/eigen/eigen/-/merge_requests/2831). Both patch files are in the public ORT repository at that commit. These patches Eigen source; the license of the patched files was not checked.

Eigen 5.0.1 at that commit has root files `COPYING.APACHE`, `COPYING.BSD`, `COPYING.MINPACK`, `COPYING.MPL2`, `COPYING.README`, and `LICENSE`; Eigen contains files under several licenses, and which Eigen files ORT compiles was not examined. Whether `EIGEN_MPL2_ONLY` is defined in ORT was not checked and is not asserted here.

The follow-up records the 1.28.2 notices and Eigen source version. The cited path-matched ORT thread-pool header is the 1.28.2 source header and explicitly carries an MPL-2.0 header (see the [2026-12-10 source-header follow-up](#u14-source-header-follow-up-2026-12-10-observed)); the full Eigen file set in the DLL, binary/source correspondence, and any distribution obligations remain unknown. The Microsoft 1.32.0 wheel binaries were not scanned.

### U9 — where missing license text can be obtained (source only)

- **flatbuffers 25.12.19:** upstream [`google/flatbuffers`](https://github.com/google/flatbuffers/tree/v25.12.19) tag `v25.12.19` has a root `LICENSE`; the locked wheel ships none.
- **sherpa-onnx-core 2.0.3:** [`k2-fsa/sherpa-onnx`](https://github.com/k2-fsa/sherpa-onnx/tree/38016c6e0622e90bf417c35e8b47e0eb805af417) tag `v2.0.3` has a root `LICENSE`. The sherpa-onnx wheel ships its own `LICENSE` at `sherpa_onnx-2.0.3.dist-info/licenses/LICENSE` (11,560 B per Appendix C); the upstream repository’s root `LICENSE` at tag `v2.0.3` is 11,358 B per GitHub metadata, and the two files were not compared. The core wheel ships none. This is a packaging gap, not a statement about the license; the declared license is Apache-2.0.
- **blake3 Rust-crate notices:** not examined in this addendum; remain open.

### U12 — 2026-12-10 PyPI file provenance endpoint recheck

The coordinator's public metadata GETs on 2026-12-10 UTC checked PyPI release JSON for `onnxruntime` 1.32.0, `sherpa-onnx` 2.0.3 and `sherpa-onnx-core` 2.0.3. Each returned the exact Windows x64 filename listed in [Appendix A](#a-wheel-archives-all-eight-verified-against-uvlock-size-and-sha-256), with size and SHA-256 matching `uv.lock`; each file entry was not yanked. For each exact filename, `GET https://pypi.org/integrity/<project>/<version>/<filename>/provenance` returned HTTP 404. The [PyPI Integrity API](https://docs.pypi.org/api/integrity/#get-provenance-for-file) documents this as no provenance available through that endpoint.

This was metadata-only; no binary was newly downloaded. It covers only those exact files, not other file variants, Authenticode verification, other attestation channels or authenticity. U12 remains open.

### Follow-up 2026-12-09: authorized static review of the 1.28.2 archive and sherpa binaries

**Method and limits.** The maintainer authorized acquisition of the archive and two locked sherpa wheels only. Each file's size and SHA-256 was verified before extraction; extraction rejected absolute/drive/traversal paths and links (`tar filter="data"`). Nothing was executed, imported or loaded. ASCII and UTF-16LE strings (minimum length 4) and PE import tables were parsed with standard-library Python. A string marker or source path specific to a library is evidence that code from it is compiled in; absence of a marker is **not** evidence of absence, since C libraries and header-only code can leave no path or RTTI strings. Microsoft `onnxruntime` 1.32.0 wheel binaries were not re-scanned. Downloaded files and scripts are not committed.

**Acquisitions (all verified):**

| Artifact | URL | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| ORT MT archive | [v1.28.2 release asset](https://github.com/csukuangfj/onnxruntime-libs/releases/download/v1.28.2/onnxruntime-win-x64-MT-Release-1.28.2.tar.bz2) | 6,272,151 B | `cd7f757f7a38ce14238bc9198bee197a9430b42ec3ecadea3408dd2e832eb02e` (sherpa recipe pin) |
| sherpa-onnx wheel (cp314 win_amd64) | [PyPI file](https://files.pythonhosted.org/packages/5b/b7/3e4bb810d0cd2f59be838bcd7ed8241e485d67ce3143596380cfb13318d1/sherpa_onnx-2.0.3-cp314-cp314-win_amd64.whl) | 2,548,384 B | `8fd88f9758ff544095a0eed8a991acbf8ae97b696afcd4de453d1db810c4c733` (uv.lock) |
| sherpa-onnx-core wheel | [PyPI file](https://files.pythonhosted.org/packages/86/60/267823e104a5856b38601784ae6ca388cd00f219b49c8e78de380ceb63b0/sherpa_onnx_core-2.0.3-py3-none-win_amd64.whl) | 17,216,593 B | `798ba3803b6461bac9eca5a7f3927f04e7a54173155e3f0479e6abd89bb4bc59` (uv.lock) |

The extracted binaries match Appendix B: `sherpa-onnx-c-api.dll`, 4,795,392 B, SHA-256 `7e68a48e07aec932f19193e9a6e11edf3b7de6ee80b5275c61ae2e1a59df99f6`; `sherpa-onnx-cxx-api.dll`, 271,360 B, SHA-256 `d4095d10dd1a170086337d9845276022bcf0a559aec71b3254629a6498baddf4`; `_sherpa_onnx.cp314-win_amd64.pyd`, 6,073,856 B, SHA-256 `3b0763ed9e42456454209e6ff8f431ea117a57acfb155dbbd138245ece18b712`. The `Scripts/` copies are byte-identical to the corresponding files in `sherpa_onnx/lib/`.

#### U5 result (observed)

The archive's `lib/onnxruntime.dll` (17,799,168 B, SHA-256 `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25`) is byte-for-byte identical to the sherpa-onnx-core wheel's `sherpa_onnx/lib/onnxruntime.dll` and its `Scripts/` copy. The wheel DLL is therefore the DLL in the hash-pinned archive. It contains `ORT Build Info: git-branch=HEAD, git-commit-id=33ca962, fp8-kv-cache=1, build type=Release` and version string `1.28.2`; imports KERNEL32.dll, ADVAPI32.dll, api-ms-win-core-path-l1-1-0.dll, dbghelp.dll, SETUPAPI.dll, and dxgi.dll; and exports `OrtGetApiBase` and `OrtSessionOptionsAppendExecutionProvider_CPU`, matching the 2026-12-05 record. Build-path strings name `_deps` trees for abseil_cpp, microsoft_wil, onnx, protobuf and re2.

Extracted archive contents include `lib/onnxruntime.dll`; `lib/onnxruntime_providers_shared.dll` (104,960 B, SHA-256 `551d0e1fe4c227d8542314ba718d52f4379e0c7bfe729a37c59833a884e27b4d`, not shipped in the sherpa wheel); `.lib`/`.exp` files and headers; `LICENSE` (1,094 B, SHA-256 `c250d6278f0b47a6439fb7592b08b58a55eb9f535aa49a1db63211c3f982b674`, equal to the LICENSE hash in the Microsoft onnxruntime 1.32.0 wheel); `ThirdPartyNotices.txt` (331,175 B, SHA-256 `fb0af774b4d7cffc5b9d046f2aaeade2f37df2f80abf8033c95dfffcc77a8866`); `Privacy.md` (2,490 B); `README.md` (3,164 B); `GIT_COMMIT_ID` (43 B; content `33ca9628233dc8f002435e868d4c2e9f82766ca1` followed by a space and CRLF); and `VERSION_NUMBER` (8 B; `1.28.2`).

The archive's `ThirdPartyNotices.txt` is byte-identical to the codepage-437 re-encoded text from Microsoft ORT commit `33ca9628233dc8f002435e868d4c2e9f82766ca1` (tag `v1.28.2`); the original served UTF-16LE bytes are not byte-identical to the archive file. As served, that file is UTF-16LE with BOM `FFFE` (662,352 B); decoding and re-encoding as codepage 437 yields 331,175 bytes and SHA-256 `fb0af774b4d7cffc5b9d046f2aaeade2f37df2f80abf8033c95dfffcc77a8866`. UTF-8 re-encoding gives 331,242 B and does not match; Windows-1252, Latin-1 and ASCII cannot encode the text.

The builder workflow copies `GIT_COMMIT_ID`, `LICENSE`, `ThirdPartyNotices.txt`, `Privacy.md`, `README.md` and `VERSION_NUMBER` from Microsoft's official release zip, so these files are not independent evidence of how this DLL was built. The DLL's embedded id `33ca962` (a prefix of the tag commit) is the evidence tying it to v1.28.2 source. Which workflow run produced the archive, and with which inputs, was not established; the build is third-party, has no Authenticode table, and its authenticity is unverified (U12). Whether the shipped DLL actually contains each component listed in the notices was not examined. The sherpa-onnx-core wheel still ships no LICENSE or notices; shipping the archive's LICENSE and ThirdPartyNotices.txt is a candidate remedy, but whether that satisfies any obligation is a maintainer/legal question. Maintainer decision stands: development use only, distribution blocked until notices are resolved. U5 stays open.

#### U7 result: binary-tied observations (observed)

Counts are numbers of extracted strings containing the marker:

| Marker | `_sherpa_onnx` .pyd | `sherpa-onnx-c-api.dll` | `sherpa-onnx-cxx-api.dll` |
| --- | ---: | ---: | ---: |
| kaldi_native_fbank source paths | 6 | 6 | 0 |
| kaldifst source paths | 47 | 47 | 0 |
| kaldi_decoder source paths / RTTI | 5 | 5 | 0 |
| kaldi_hmm_gmm source paths | 13 | 13 | 0 |
| kaldi_native_io source paths | 7 | 7 | 0 |
| simple-sentencepiece (`ssentencepiece`) source paths | 10 | 10 | 0 |
| openfst source paths | 4 | 4 | 0 |
| fastcluster RTTI (`fastclustercpp` nan_error/fenv_error) | 2 | 2 | 0 |
| nlohmann/json RTTI, ABI namespace `json_abi_v3_12_0` | 6 | 9 | 5 |
| utf8proc | 0 | 0 | 0 |
| kissfft / kiss_fft | 0 | 0 | 0 |
| Eigen | 0 | 0 | 0 |

The seven components previously identified from build paths (PR #113) are observed in both the `.pyd` and C API DLL, with different build-path roots: `D:\a\sherpa-onnx\sherpa-onnx\build\temp.win-amd64-cpython-314\Release\_deps\...` in the `.pyd`, and `D:\a\sherpa-onnx\sherpa-onnx\build\_deps\...` in the C API DLL (84 `_deps` path strings in each). This is evidence that each binary carries its own compiled copy. The C++ API DLL carries none of those seven; its imports are the C API DLL and KERNEL32.

fastcluster RTTI names occur in the `.pyd` and C API DLL, evidence that hclust-cpp code is compiled into those binaries. The `json_abi_v3_12_0` namespace matches the v3.12.0 pin and appears in all three sherpa binaries; the ORT DLL carries its own nlohmann copy, `json_abi_v3_11_3`.

No utf8proc, kissfft or Eigen marker appears in any sherpa binary. This is **not** evidence that they are absent: utf8proc and kissfft are C code that leaves no path or RTTI strings in a stripped release build, so their presence or absence is undetermined. Eigen has no marker in the sherpa binaries. The PE imports are: `.pyd` imports python314.dll, onnxruntime.dll and KERNEL32.dll; C API DLL imports onnxruntime.dll and KERNEL32.dll; C++ API DLL imports sherpa-onnx-c-api.dll and KERNEL32.dll (consistent with F5).

Short fragments such as `)MPL`, `MPL;` and `GPL#` occur in the `.pyd` and C API DLL; no whole-word MPL/GNU/GPL license text was found. These fragments were not examined and are probably incidental byte sequences (hypothesis). Strings containing `espeak` are deprecation messages saying espeak-ng is no longer used, the field names `has_espeak` and `use_espeak`, and strings for the unrelated `wespeaker` speaker model (including a metadata-script URL); no espeak-ng source path or `espeak_ng` symbol was found (as in F8). Licenses of the observed components remain as recorded in the U7 source-recipe table above; no notice file ships with either wheel.

#### U14 result

The 1.28.2 notices (the 331,175 B text above) have 67 separator-delimited entries. The 1.32.0 notices have 70. Present only in 1.28.2: `Intel Math Kernel Library (Intel MKL)`. Present only in 1.32.0: `DeepSeek DeepGEMM (https://github.com/deepseek-ai/DeepGEMM)`, `Mbed TLS`, `ggml-org/ggml`, and `microsoft/cpp_client_telemetry, https://github.com/microsoft/cpp_client_telemetry/`.

Exactly one MPL-2.0 license text (word-boundary `MPL` or `Mozilla Public`) occurs under the heading `Eigen` (heading line 417; `MPL v2.0` line 419; `Mozilla Public License Version 2.0` line 420; Exhibit A text lines 783–785 and 798; line numbers from splitting decoded text on CRLF). GNU/GPL/LGPL/AGPL word matches occur only at line 17 (Microsoft preamble about debugging LGPL libraries) and lines 490–491 (the MPL “Secondary License” definition). The Mbed TLS dual-license context exists only in the 1.32.0 notices.

Eigen source pins differ between the ORT versions. ORT v1.28.2 (commit `33ca9628233dc8f002435e868d4c2e9f82766ca1`) `cmake/deps.txt` pins Eigen to [`https://github.com/eigen-mirror/eigen/archive/1d8b82b0740839c0de7f1242a3585e3390ff5f33/eigen-1d8b82b0740839c0de7f1242a3585e3390ff5f33.zip`](https://github.com/eigen-mirror/eigen/archive/1d8b82b0740839c0de7f1242a3585e3390ff5f33/eigen-1d8b82b0740839c0de7f1242a3585e3390ff5f33.zip), SHA1 `05b19b49e6fbb91246be711d801160528c135e34`. Its own comment says this commit matches the eigen-3.4 branch archive and “contains changes on top of 3.4.0 which are required to fix build issues”; the Eigen commit is dated `2025-02-15T21:56:47Z` (“Fix power builds for no VSX and no POWER8.”). `cmake/external/eigen.cmake` applies `s390x-build.patch` (17,794 B) and `s390x-build-werror.patch` (610 B); there is no sse2 patch at that commit. ORT v1.32.0 pins Eigen 5.0.1 (commit `bc3b39870ecb690a623a3f49149a358b95c5781d`) with `s390x-build-werror.patch` and `sse2-pcmp-lt-int64-sign.patch` (recorded above).

The sherpa-core ORT DLL, identical to the archive DLL, contains RTTI name `.?AVThreadPoolInterface@Eigen@@` and path `D:\a\onnxruntime-libs\onnxruntime-libs\include\onnxruntime\core/platform/EigenNonBlockingThreadPool.h`. This is evidence that code in the Eigen namespace (ORT's thread-pool header) is compiled into the 1.28.2 DLL. The cited source header explicitly carries MPL-2.0 (see the [2026-12-10 source-header follow-up](#u14-source-header-follow-up-2026-12-10-observed)); the full Eigen file set, binary/source correspondence and any distribution obligations remain unknown. No Eigen marker is present in the sherpa binaries themselves. The 1.32.0 Microsoft wheel binaries were not scanned. U14 stays open.

#### U14 source-header follow-up (2026-12-10; observed)

Public GitHub raw-source GETs by the coordinator found an explicit MPL-2.0 header and Microsoft modification copyright in ORT 1.28.2's [`EigenNonBlockingThreadPool.h`](https://github.com/microsoft/onnxruntime/blob/33ca9628233dc8f002435e868d4c2e9f82766ca1/include/onnxruntime/core/platform/EigenNonBlockingThreadPool.h). It includes `unsupported/Eigen/CXX11/ThreadPool` and derives `ExtendedThreadPoolInterface` from `Eigen::ThreadPoolInterface`. The recipe-pinned Eigen [`ThreadPoolInterface.h`](https://github.com/eigen-mirror/eigen/blob/1d8b82b0740839c0de7f1242a3585e3390ff5f33/Eigen/src/ThreadPool/ThreadPoolInterface.h) also explicitly carries an MPL-2.0 header. This is source-header evidence only; it does not establish full component coverage or an exact build recipe, and is not a legal conclusion.

[MPL-2.0 §3.2](https://www.mozilla.org/en-US/MPL/2.0/#distribution-of-executable-form) calls for making covered source available and informing recipients how to obtain it when distributing covered executable form. The pinned sources and patches are inputs, not a complete source offer or clearance. U14 remains open: legal applicability, the full covered file set, corresponding source, and the intended distribution remain to be reviewed. No new artifact was acquired.

### Not changed / still needs authorization

U8 (loader/duplicate DLL execution) remains unauthorized; [#125's 2026-12-10 closure](https://github.com/heaje/muteinous/issues/125#issuecomment-7572291117) neither authorizes the loader test nor changes its stated revisit trigger. U1–U4 await a reviewed #120 baseline-specific disposition; #125 retains both published CPU runtimes and does not change those obligations. U10–U13 depend on what ships. #110 owns combined footprint. None of those are changed. The Parakeet recognizer in [`parakeet.py`](../src/muteinous/infrastructure/inference/parakeet.py), via `sherpa_onnx.OfflineRecognizer.from_transducer`, and dependency `sherpa-onnx>=2,<3` in `pyproject.toml` are present at `ca0b8f0` (this branch's base; main's head was `ca0b8f0` when checked on 2026-12-09), so U5/U7/U9 apply to the current CPU runtime. [`mfa.py`](../src/muteinous/infrastructure/inference/mfa.py) is a research-only adapter and is not wired into `pipeline.py`.

**Next #105 evidence gates:** U5/U7/U9/U14 need candidate notices mapped to exact inspected binaries; U10/U11 need the exact intended release layout and platform artifacts; U12 needs authenticity evidence beyond hashes; U13 needs independent legal review once the exact intended distribution is known. These are next evidence steps, not new verification or clearance. U8 loader execution remains unauthorized. Any further acquisition, execution or legal review requires relevant maintainer authorization. All U-rows remain unresolved.

## Reproduction notes

Evidence was produced in a session scratch directory outside the repository: wheels downloaded from the `uv.lock` URLs and checked with SHA-256/size comparisons; extraction with path validation into per-wheel empty directories; a standard-library PE/ONNX parser run with `python -I`. The analysis scripts are not committed (no code changes are in scope). To reproduce: download the listed URLs, verify the Appendix A hashes, then recompute the Appendix B hashes of the extracted binaries; the ONNX facts above can be re-derived with any ONNX reader (`producer_name`, initializer dtypes).

The 2026-12-09 follow-up can be reproduced the same way: download the three URLs in its acquisition table, verify the listed sizes and SHA-256 values before extracting, compare the archive's `lib/onnxruntime.dll` with the wheel's `sherpa_onnx/lib/onnxruntime.dll` byte for byte, decode the v1.28.2 and v1.32.0 `ThirdPartyNotices.txt` files from the GitHub tags as UTF-16LE and re-encode them as codepage 437 to compare them with the archive and wheel copies, and scan the extracted binaries for the listed markers (ASCII and UTF-16LE strings of at least 4 characters) and PE import tables with a standard-library parser run with `python -I`. The scripts are not committed; no downloaded file may be executed, imported or loaded.

## Appendix: hashes and file inventory

### A. Wheel archives (all eight verified against `uv.lock` size and SHA-256)

| Wheel | Bytes | SHA-256 | Entries |
| --- | ---: | --- | ---: |
| `blake3-1.0.11-cp314-cp314-win_amd64.whl` | 219,046 | `9cad8fbd9a1634205adccb91663354dc148fdc4f18a0ef033a2ccc6b3ab61d4d` | 9 |
| `flatbuffers-25.12.19-py2.py3-none-any.whl` | 26,661 | `7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4` | 14 |
| `numpy-2.5.5-cp314-cp314-win_amd64.whl` | 12,710,543 | `20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710` | 1062 |
| `onnxruntime-1.32.0-cp314-cp314-win_amd64.whl` | 17,123,630 | `2b08ee990d00ab2ee129c5e039f7339963335a4d76f5bd22bfb4f896ae1cec0a` | 324 |
| `packaging-26.4-py3-none-any.whl` | 140,049 | `81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2` | 29 |
| `protobuf-7.36.2-cp310-abi3-win_amd64.whl` | 456,514 | `a300819d441e078a5608c0d3c709796bb548136058fda017ae51d425b44fd353` | 63 |
| `sherpa_onnx-2.0.3-cp314-cp314-win_amd64.whl` | 2,548,384 | `8fd88f9758ff544095a0eed8a991acbf8ae97b696afcd4de453d1db810c4c733` | 14 |
| `sherpa_onnx_core-2.0.3-py3-none-win_amd64.whl` | 17,216,593 | `798ba3803b6461bac9eca5a7f3927f04e7a54173155e3f0479e6abd89bb4bc59` | 18 |

### B. Every native binary (`.dll`, `.pyd`) in the eight wheels

PE fields are parsed statically (no execution). The first word of "Imports (summary)" is the CRT observation from the import table: `dyn-CRT` = imports `VCRUNTIME140*.dll`/`MSVCP140*.dll`; `UCRT-only` = imports only `api-ms-win-crt-*` and `KERNEL32` (no VC runtime DLL); `no-CRT-DLL-import` = no VC runtime or UCRT DLL imported (consistent with a static CRT for the sherpa binaries; the protobuf module imports the legacy `msvcrt.dll` instead). Timestamps are PE header values and are build-controlled, not trusted dates.

| Wheel | Path in wheel | Bytes | SHA-256 | PE timestamp (UTC) | Authenticode table | Imports (summary) |
| --- | --- | ---: | --- | --- | --- | --- |
| blake3 | `blake3/blake3.cp314-win_amd64.pyd` | 489,472 | `8c3b4b7d5912b018cf7370746a89cc084b800aebbb351e1c3053d1790594a82d` | 2026-10-08T08:53:29Z | not checked | dyn-CRT: python314.dll, api-ms-win-core-synch-l1-2-0.dll, bcryptprimitives.dll, ntdll.dll, VCRUNTIME140.dll |
| numpy | `numpy.libs/libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll` | 20,589,568 | `4e39871015dc1470c682dc512497ee22cc0dd189fc35aac1d6767605843f2a7a` | 2026-10-17T16:48:11Z | not checked | UCRT-only (no other imports) |
| numpy | `numpy.libs/msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll` | 575,056 | `a4c2229bdc2a2a630acdc095b4d86008e5c3e3bc7773174354f3da4f5beb9cde` | 2065-08-17T15:25:23Z (future-dated; not trusted) | present (Microsoft issuer strings; not verified) | dyn-CRT: VCRUNTIME140.dll, VCRUNTIME140_1.dll |
| numpy | `numpy/_core/_multiarray_tests.cp314-win_amd64.pyd` | 66,048 | `980d123aac29bae022933cb6121569d19f5b934a58641e018cdc0c6d2da8a755` | 2026-11-15T20:11:23Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/_core/_multiarray_umath.cp314-win_amd64.pyd` | 3,865,600 | `9ce47bc6e10314e94e5e8c07e11e16297a7b43d24d14c0a5c81d0c91649a9c2e` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll, python314.dll, msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll, VCRUNTIME140.dll, VCRUNTIME140_1.dll |
| numpy | `numpy/_core/_operand_flag_tests.cp314-win_amd64.pyd` | 12,288 | `a0ffd1efb7ddc01c4d037805b6cbc333f58cdc6f43bc1f7b257af7e39048490e` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/_core/_rational_tests.cp314-win_amd64.pyd` | 43,520 | `2fcee4a4432c670064723fc0d80a1a5573ea1d221c84d55548e2e0f23a973f5d` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/_core/_simd.cp314-win_amd64.pyd` | 831,488 | `ff84212d9062047ece23cebbf28fdfca08866896517f1f2e8d49edf9ef3538c6` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/_core/_struct_ufunc_tests.cp314-win_amd64.pyd` | 14,336 | `618f4c2f188883bd9f0548a28625091fae9a38491cadad5314411cbed1ace0e5` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/_core/_umath_tests.cp314-win_amd64.pyd` | 34,304 | `33d77d60d4e18aa0f90c2ba4646ee54dc11439ff2f3747a6c6e17a64efce5650` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/fft/_pocketfft_umath.cp314-win_amd64.pyd` | 276,480 | `5c8ceac911dd4bdac732613e30bdf3ccb94cd2c2a147e33797b0525639390af6` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: python314.dll, msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll, VCRUNTIME140.dll, VCRUNTIME140_1.dll |
| numpy | `numpy/linalg/_umath_linalg.cp314-win_amd64.pyd` | 113,152 | `67415292ec9f9b94c4ed04f229d27191c32ed69befd2d59fa9621bcd7240bc9f` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll, python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/linalg/lapack_lite.cp314-win_amd64.pyd` | 18,944 | `4e311eb72eb7428c2dbb29e74e8b4e97f8c83b4c2b729163cc453c9b2a3246d3` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll, python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/_bounded_integers.cp314-win_amd64.pyd` | 215,552 | `ebfc564e7894926148556327cdd29b54898888028bb6b06ce605046ef2a6d11e` | 2026-11-15T20:11:24Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/_common.cp314-win_amd64.pyd` | 182,272 | `22a8c7dd82b30f2d6641903dd91954c7cf2838db464a5581e69555fbbcbb60c6` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/_generator.cp314-win_amd64.pyd` | 636,928 | `240427da5374cc1d7a22b6a03f6ccdf6aa09ffabcb12b16f6baa0c8649bc58a4` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/_mt19937.cp314-win_amd64.pyd` | 93,696 | `74a472dd332c6be785caab08008c6deffd75ec6abbd83e05cf9be0b6d3b021a7` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/_pcg64.cp314-win_amd64.pyd` | 105,472 | `a0dfae06110b27a3390ee0e69c72dd028c295409164f14c494ef06b690b91fc4` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/_philox.cp314-win_amd64.pyd` | 93,696 | `d127960babc709d50bbfa182ba28190fec21a71c47dd46ef5f37ae268328e128` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/_sfc64.cp314-win_amd64.pyd` | 62,976 | `0c5992e8e108e92d05abccc26391bdf6907b223167f735cf71bcce25d2b305f7` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/bit_generator.cp314-win_amd64.pyd` | 175,616 | `2030deea9289e4210314f609e579047d585cd2a3fcd91bcaa8326972f06933c1` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| numpy | `numpy/random/mtrand.cp314-win_amd64.pyd` | 530,944 | `b36455e0ab6a4812237f3c33060161f8a5509092d7f191f87571b6f2d6ab985d` | 2026-11-15T20:11:25Z | not checked | dyn-CRT: python314.dll, VCRUNTIME140.dll |
| onnxruntime | `onnxruntime/capi/onnxruntime.dll` | 22,668,600 | `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9` | 2026-11-13T06:35:14Z | present (Microsoft issuer strings; not verified) | dyn-CRT: ADVAPI32.dll, MSVCP140.dll, MSVCP140_1.dll, api-ms-win-core-path-l1-1-0.dll, dbghelp.dll, SETUPAPI.dll, dxgi.dll, VCRUNTIME140_1.dll (+more) |
| onnxruntime | `onnxruntime/capi/onnxruntime_providers_shared.dll` | 21,856 | `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1` | 2026-11-13T06:32:27Z | present (Microsoft issuer strings; not verified) | dyn-CRT: VCRUNTIME140.dll |
| onnxruntime | `onnxruntime/capi/onnxruntime_pybind11_state.pyd` | 23,518,520 | `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba` | 2026-11-13T06:37:02Z | present (Microsoft issuer strings; not verified) | dyn-CRT: python314.dll, ADVAPI32.dll, MSVCP140.dll, MSVCP140_1.dll, api-ms-win-core-path-l1-1-0.dll, dbghelp.dll, SETUPAPI.dll, dxgi.dll (+more) |
| protobuf | `google/_upb/_message.pyd` | 745,134 | `58a206771b73f129d45dd2cda625bd4f7d6347b5f2d6dd76b4dbf4d2c6e3ac59` | 2026-09-17T08:18:31Z | not checked | no-CRT-DLL-import: msvcrt.dll, python3.dll |
| sherpa_onnx | `sherpa_onnx/lib/_sherpa_onnx.cp314-win_amd64.pyd` | 6,073,856 | `3b0763ed9e42456454209e6ff8f431ea117a57acfb155dbbd138245ece18b712` | 2026-11-22T12:00:39Z | absent | no-CRT-DLL-import: python314.dll, onnxruntime.dll |
| sherpa_onnx_core | `sherpa_onnx/lib/onnxruntime.dll` | 17,799,168 | `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25` | 2026-09-07T03:43:19Z | absent | no-CRT-DLL-import: ADVAPI32.dll, api-ms-win-core-path-l1-1-0.dll, dbghelp.dll, SETUPAPI.dll, dxgi.dll |
| sherpa_onnx_core | `sherpa_onnx/lib/sherpa-onnx-c-api.dll` | 4,795,392 | `7e68a48e07aec932f19193e9a6e11edf3b7de6ee80b5275c61ae2e1a59df99f6` | 2026-11-22T11:02:02Z | absent | no-CRT-DLL-import: onnxruntime.dll |
| sherpa_onnx_core | `sherpa_onnx/lib/sherpa-onnx-cxx-api.dll` | 271,360 | `d4095d10dd1a170086337d9845276022bcf0a559aec71b3254629a6498baddf4` | 2026-11-22T11:02:14Z | absent | no-CRT-DLL-import: sherpa-onnx-c-api.dll |
| sherpa_onnx_core | `sherpa_onnx_core-2.0.3.data/data/Scripts/onnxruntime.dll` | 17,799,168 | `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25` | 2026-09-07T03:43:19Z | absent | no-CRT-DLL-import: ADVAPI32.dll, api-ms-win-core-path-l1-1-0.dll, dbghelp.dll, SETUPAPI.dll, dxgi.dll |
| sherpa_onnx_core | `sherpa_onnx_core-2.0.3.data/data/Scripts/sherpa-onnx-c-api.dll` | 4,795,392 | `7e68a48e07aec932f19193e9a6e11edf3b7de6ee80b5275c61ae2e1a59df99f6` | 2026-11-22T11:02:02Z | absent | no-CRT-DLL-import: onnxruntime.dll |
| sherpa_onnx_core | `sherpa_onnx_core-2.0.3.data/data/Scripts/sherpa-onnx-cxx-api.dll` | 271,360 | `d4095d10dd1a170086337d9845276022bcf0a559aec71b3254629a6498baddf4` | 2026-11-22T11:02:14Z | absent | no-CRT-DLL-import: sherpa-onnx-c-api.dll |

### C. License and notice files shipped in each wheel (file members; directory entries excluded)

| Wheel | File | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| blake3 | `blake3-1.0.11.dist-info/licenses/LICENSE` | 19,004 | `ec0404d8e25af25dda85d3cfd110fe7e758852b84f26fba9f26ee9499b24fc12` |
| flatbuffers | **none** (METADATA only) | | |
| numpy | `numpy/ma/LICENSE` | 1,616 | `d78dbb208b80d92b4d333e41a4baae50d12444f46e53199fa7726a91de6e2da7` |
| numpy | `numpy/random/LICENSE.md` | 3,582 | `b4bc2f4fa1c95778f1ed3dd8f14706bece399475b978f9f34b5d3cd72521b48a` |
| numpy | `numpy/_core/include/numpy/random/LICENSE.txt` | 1,039 | `d544761558b510866c21f7e8a2d5716fca76e0b98117e3b6b86314db7244d150` |
| numpy | `numpy-2.5.5.dist-info/licenses/LICENSE.txt` | 45,831 | `a804dff0ead9fadc5293456410bcbfc32bf024be9c4513459663fb7b442d2341` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/fft/pocketfft/LICENSE.md` | 1,523 | `8db000e158c162e7249787852d8c69764706502ccee725c06641b31c1e95c8af` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/linalg/lapack_lite/LICENSE.txt` | 2,314 | `19060ef465e1797d682ee0fc3081bd25ab1395e995e43d25c9d13c95d9a3cd6b` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/ma/LICENSE` | 1,616 | `d78dbb208b80d92b4d333e41a4baae50d12444f46e53199fa7726a91de6e2da7` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/random/LICENSE.md` | 3,582 | `b4bc2f4fa1c95778f1ed3dd8f14706bece399475b978f9f34b5d3cd72521b48a` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/random/src/distributions/LICENSE.md` | 2,805 | `cf5619f25b112d5ce7c896efffc8e610bcb345dfadcc19f2c1460aa48fff2c9e` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/random/src/mt19937/LICENSE.md` | 2,986 | `92c10699884321f1c2947fe2a70ab23b0fbf1507f756d89dd08f38c61fc3d4fa` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/random/src/pcg64/LICENSE.md` | 1,176 | `41190663b77bee5302386495a07b7eabfbfa571aa0ae2f11da6764162062fc4f` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/random/src/philox/LICENSE.md` | 1,540 | `322ac46d870c8aeead6c53adcccc839296fb3c8e456eae155081297daf7f8013` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/random/src/sfc64/LICENSE.md` | 1,253 | `28cad82ce1379dc529df30da78ec012d7d0d1d576b03ddcb93388aee53659f59` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/random/src/splitmix64/LICENSE.md` | 340 | `454ec7350e478e037061850b67395753b425b1cb0a34bbc26290b020bf89d763` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/_core/include/numpy/libdivide/LICENSE.txt` | 1,039 | `d544761558b510866c21f7e8a2d5716fca76e0b98117e3b6b86314db7244d150` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/_core/src/common/pythoncapi-compat/COPYING` | 704 | `aea41976c720f91bd19725c16916a1ace40eb1ea42620d340e587a5de4bbcea0` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/_core/src/highway/LICENSE` | 21,155 | `d208152e2777ffd0126eacc1bd21c0320d69e4e6b622d21a2a12a47e8ef73763` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/_core/src/multiarray/dragon4_LICENSE.txt` | 1,441 | `b0fd592d4ead563148e3977e7b589169d46a5ef2ff133c755a81af880a3fc919` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/_core/src/npysort/x86-simd-sort/LICENSE.md` | 1,542 | `a732977853530066790c42817087f4829b518dd98d340c916acbfd227e39d3cb` |
| numpy | `numpy-2.5.5.dist-info/licenses/numpy/_core/src/umath/svml/LICENSE` | 1,573 | `585483905b13d4b42f800c55ba99e89d6e2e33ccd5f503e201c07531d148ff41` |
| onnxruntime | `onnxruntime/LICENSE` | 1,094 | `c250d6278f0b47a6439fb7592b08b58a55eb9f535aa49a1db63211c3f982b674` |
| onnxruntime | `onnxruntime/ThirdPartyNotices.txt` | 341,120 | `bf8073fd6a112ac2a656bb60799652127e881689e51d37ad20df446cd5188b2d` |
| packaging | `packaging-26.4.dist-info/licenses/LICENSE` | 197 | `cad1ef5bd340d73e074ba614d26f7deaca5c7940c3d8c34852e65c4909686c48` |
| packaging | `packaging-26.4.dist-info/licenses/LICENSE.APACHE` | 10,174 | `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594` |
| packaging | `packaging-26.4.dist-info/licenses/LICENSE.BSD` | 1,344 | `b70e7e9b742f1cc6f948b34c16aa39ffece94196364bc88ff0d2180f0028fac5` |
| protobuf | `protobuf-7.36.2.dist-info/LICENSE` | 1,732 | `6e5e117324afd944dcf67f36cf329843bc1a92229a8cd9bb573d7a83130fea7d` |
| sherpa_onnx | `sherpa_onnx-2.0.3.dist-info/licenses/LICENSE` | 11,560 | `3ddf9be5c28fe27dad143a5dc76eea25222ad1dd68934a047064e56ed2fa40c5` |
| sherpa_onnx_core | **none** (METADATA only) | | |
