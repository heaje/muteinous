# Licensing inventory and outstanding evidence

Initial repository inspection for [#62](https://github.com/heaje/muteinous/issues/62), based on main `794bcbec448ecb1d9b9e97a536273fcd38f4a560` (2026-11-28). This is an inventory and limited technical review, not legal clearance.

## Source provenance

The GitHub main commit listing returned 38 commits, all attributed to `heaje`, with no Co-authored-by trailers in that listing. The repository previously had no root LICENSE or declared package license. The maintainer confirmed on 2026-11-28 that all repository material (source, documentation, tests and fixtures), including AI-assisted work produced under their direction, is their own work; there is no imported material, other contributions or third-party fixtures, and they have authority to license it all under Apache-2.0. NOTICE uses the collective attribution "The Muteinous Authors"; contributors retain their own copyright.

## Runtime dependencies

At accepted main `dd096b292d893a3a8c8e443e238c44f01850b293`, the [project manifest](../pyproject.toml) declares `blake3`, `numpy`, `onnxruntime` and `sherpa-onnx` as direct runtime dependencies. The [lock](../uv.lock) selects versions and transitive dependencies; see the #54 evidence below. At the original #62 inspection, `blake3` 1.0.11 was the only declared direct runtime dependency and had no Python transitive dependencies in its lock entry. The [existing dependency audit](source-validity.md#dependency-license-and-packaging-evidence) reports the wrapper as CC0-1.0 OR Apache-2.0 and the Rust dependency graph as permissively declared (30 crates). Reuse that evidence without treating it as a complete native-binary review. The audit did not parse the SBOM, inspect every crate license/NOTICE or determine actual per-wheel linked features. The frozen-application review remains open. For distributions that bundle the extension, inspect the exact wheel/binary and determine required notices before redistribution; a Muteinous wheel's dependency declaration is not by itself a bundled copy of BLAKE3.

## Development and build tools

The licence-review exemption approved on 2026-11-28 applies to exclusively development and build tools locked in [uv.lock](../uv.lock) that are not distributed in Muteinous wheels, sdists or releases. Review such a tool's terms if the tool itself, or material copied or generated from it, is redistributed. A package also required at runtime is outside this development-only exemption.

## Name and trademark

A preliminary name search on 2026-11-28 found no conflicts: a Trademarkia search for "muteinous" returned no records, and web searches for "Muteinous", "Muteinous trademark" and "Muteinous software" found no product or mark of that name (results concerned the unrelated biochemistry term "mutein"). This is not legal clearance. Formal clearance and registration are deferred and do not block [#62](https://github.com/heaje/muteinous/issues/62).

## Native-format tools, models and release artifacts

The retained [AST experiment](../.agents/findings/ast-pcm-roundtrip.md) used a GPL-enabled FFmpeg build and vgmstream with third-party components; the [Vorbis experiment](../.agents/findings/vorbis-lossy-roundtrip.md) also documents SoX/Vorbis tools. These were experiments, not production dependencies. Preserve #20's remaining per-binary/third-party review and all other deferred checks. Issue #53's AST reader uses only the standard library and adds no decoder dependency; any later PyAV/FFmpeg selection ([#64](https://github.com/heaje/muteinous/issues/64)) must evaluate the exact proposed distribution configuration.

No model license or redistribution rights are inferred from the selected ASR architecture. Review the actual pinned model/runtime artifacts before admission and redistribution. Proprietary game content is not licensed by this project.

Outstanding: release-time verification of actual wheel/sdist and any future bundled components; existing frozen-app and #20 obligations. Formal trademark clearance is deferred and does not block #62. See the [verification register](../.agents/current-state.md). [#62](https://github.com/heaje/muteinous/issues/62) is closed; [PR #63](https://github.com/heaje/muteinous/pull/63) merged as `e7112cef4f7e8616cc6d6b4247a058d9a9762f2a`. The final head `a5b4fb2` passed all three required checks ([run 46233576350](https://github.com/heaje/muteinous/actions/runs/46233576350)), including wheel/sdist LICENSE/NOTICE validation, as recorded in the [coverage ledger](architecture/decision-coverage.md). Release-time obligations remain open; converted wav2vec2 provenance and native binary admission are tracked by [#105](https://github.com/heaje/muteinous/issues/105); Vulkan acquisition by [#78](https://github.com/heaje/muteinous/issues/78) no longer applies since the 2026-12-08 CPU-only decision removed the Whisper model and whisper.cpp.

## Speech recognition runtime dependencies and models (#54)

The following are the new lock packages versus main `9355c58`, with versions from `uv.lock` and license labels from installed distribution metadata. The entries describe declared package metadata, not a complete transitive or native-binary audit. `packaging` 26.4 was already in the lock and is also a transitive runtime requirement of ONNX Runtime; it is not a new lock package. Its applicable licensing metadata and redistribution obligations remain to be reviewed as part of the runtime graph.

| Package | Version | Installed metadata license |
| --- | ---: | --- |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| onnxruntime | 1.32.0 | MIT License |
| sherpa-onnx (`sherpa_onnx`) | 2.0.3 | Apache licensed, as found in the LICENSE file |
| sherpa-onnx-core | 2.0.3 | Apache-2.0 |
| flatbuffers | 25.12.19 | Apache 2.0 |
| protobuf | 7.36.2 | 3-Clause BSD License |

`sherpa-onnx-core` bundles its own `onnxruntime.dll`, in addition to the separately installed ONNX Runtime package. Static inspection on 2026-12-05 ([evidence](speech-runtime-provenance-evidence.md#the-two-onnx-runtime-builds)) found these are different builds: the `onnxruntime` 1.32.0 wheel carries a 1.32.0 build with a Microsoft Authenticode table (not cryptographically verified) and a pybind module that appears to embed its own ONNX Runtime code, while `sherpa-onnx-core` carries a third-party 1.28.2 rebuild without an Authenticode table and apparently with a static CRT (inferred from imports), no LICENSE/NOTICE in the wheel, and a second copy under the wheel's `Scripts/` data. Both builds were reported to load in the same process in the Windows CPU qualification ([PR #76](https://github.com/heaje/muteinous/pull/76); not re-tested here), but which `onnxruntime.dll` the sherpa modules bind to was not tested. The inventory is not a complete transitive/native binary audit or redistribution clearance; frozen-app and release-time verification remain open.

Model license evidence and qualification manifests:

| Model / use | Upstream repository @ pinned revision | Files (pinned bytes) | Total bytes | License / status |
| --- | --- | --- | ---: | --- |
| Parakeet TDT 0.6B v2 int8 recognizer | [`csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8`](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8/tree/84b478d541cdbf0c296a7ab5f1e20a6f8f998114) @ `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` | `encoder.int8.onnx` 652,282,309 B (SHA-256 `92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b`); `decoder.int8.onnx` 7,257,753 B (`4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41`); `joiner.int8.onnx` 1,739,080 B (`77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428`); `tokens.txt` 9,384 B (`ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d`) | 661,288,526 | CC-BY-4.0; attribution required: “NVIDIA parakeet-tdt-0.6b-v2; int8 ONNX conversion by sherpa-onnx/k2-fsa” |
| wav2vec2-base-960h ONNX CPU aligner | [`onnx-community/wav2vec2-base-960h-ONNX`](https://huggingface.co/onnx-community/wav2vec2-base-960h-ONNX/tree/729c1a6730fb549c20a1c73a3d3f96f11020225e) @ `729c1a6730fb549c20a1c73a3d3f96f11020225e` | `onnx/model.onnx` 377,911,891 B (SHA-256 `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1`); `vocab.json` 358 B (`4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5`) | 377,912,249 | Apache-2.0 reported for the upstream `facebook/wav2vec2-base-960h` model; converted artifact declares no license. Conversion provenance and applicable artifact terms remain open production-admission items ([#105](https://github.com/heaje/muteinous/issues/105)). Recomputed 2026-12-05: size and SHA-256 match the pin; the file is FP32, so the manifest's `precision="int8"` label is inaccurate (not changed); as of the 2026-12-05 fetch the pin is the head of the converted repository; neither the converted nor the base repository ships a LICENSE/NOTICE file; the converter revision is not established. See the [#105 evidence](speech-runtime-provenance-evidence.md). |

The Whisper model and whisper.cpp tool were removed on 2026-12-08 (CPU-only recognition).

Model digests were independently verified on 2026-11-30 against the Hugging Face tree API at each pinned revision: LFS SHA-256 for large files; git-blob SHA-1 verification for `tokens.txt` and `vocab.json`, followed by SHA-256 computation. This supersedes the investigation's trust-on-first-use digests. Users download the pinned models from upstream only after approval; Muteinous does not redistribute or mirror them. See the [implemented speech boundary](speech-recognition.md) for acquisition and runtime behavior.

## Converted-model and native-binary evidence (#105)

[Evidence record, 2026-12-05](speech-runtime-provenance-evidence.md) for [#105](https://github.com/heaje/muteinous/issues/105): all eight locked Windows x64 wheels were hash-verified and statically inspected, and the pinned wav2vec2 files were recomputed and parsed, without executing any downloaded artifact. **This is evidence, not legal clearance.** Affected production admission and distribution remain blocked. Unresolved: converted-weights licence and converter revision/terms (U1–U3); the manifest `int8` label on an FP32 file (U4); provenance and notices of the sherpa-core ONNX Runtime 1.28.2 DLL and of compiled-in sherpa components identified from build paths, linkage not verified (U5, U7); unavailability of the Microsoft ONNX Runtime source repository on the check date (U6) (accessible on 2026-12-09; see [addendum](speech-runtime-provenance-evidence.md#addendum-2026-12-09-source-and-recipe-review-105)); the loader/duplicate-DLL question (U8); missing licence files and bundled-runtime notices (U9–U10); Linux/macOS and other wheel variants, authenticity beyond lock hashes, and legal review (U11–U13), and MPL-2.0-covered components in the ONNX Runtime notices (U14). The 2026-12-09 addendum confirms public availability of ORT 1.32.0 and 1.28.2 sources and scopes U5/U7/U9/U14 from source recipes only; this remains evidence, not clearance. Maintainer decisions of 2026-12-05 (no upstream inquiry, no hosted model for now, aligner replacement research in [#116](https://github.com/heaje/muteinous/issues/116), sherpa runtime development-only) are recorded in the evidence record. Parakeet and whisper.cpp artifacts were not re-audited.
