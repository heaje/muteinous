# Licensing inventory and outstanding evidence

Initial repository inspection for [#62](https://github.com/heaje/muteinous/issues/62), based on main `794bcbec448ecb1d9b9e97a536273fcd38f4a560` (2026-11-28). This is an inventory and limited technical review, not legal clearance.

## Source provenance

The GitHub main commit listing returned 38 commits, all attributed to `heaje`, with no Co-authored-by trailers in that listing. The repository previously had no root LICENSE or declared package license. The maintainer confirmed on 2026-11-28 that all repository material (source, documentation, tests and fixtures), including AI-assisted work produced under their direction, is their own work; there is no imported material, other contributions or third-party fixtures, and they have authority to license it all under Apache-2.0. NOTICE uses the collective attribution "The Muteinous Authors"; contributors retain their own copyright.

## Runtime dependency

`blake3` 1.0.11 is the only declared direct runtime dependency, with no Python transitive dependencies in its lock entry. The [existing dependency audit](source-validity.md#dependency-license-and-packaging-evidence) reports the wrapper as CC0-1.0 OR Apache-2.0 and the Rust dependency graph as permissively declared (30 crates). Reuse that evidence without treating it as a complete native-binary review. The audit did not parse the SBOM, inspect every crate license/NOTICE or determine actual per-wheel linked features. The frozen-application review remains open. For distributions that bundle the extension, inspect the exact wheel/binary and determine required notices before redistribution; a Muteinous wheel's dependency declaration is not by itself a bundled copy of BLAKE3.

## Development and build tools

The development and build tools locked in [uv.lock](../uv.lock) (test, lint, type-check, versioning and packaging tools) are not distributed in Muteinous wheels, sdists or releases, so a licence review of them is not applicable (maintainer decision, 2026-11-28). Review a tool's terms only if the tool itself, or material copied or generated from it, is redistributed.

## Name and trademark

A preliminary name search on 2026-11-28 found no conflicts: a Trademarkia search for "muteinous" returned no records, and web searches for "Muteinous", "Muteinous trademark" and "Muteinous software" found no product or mark of that name (results concerned the unrelated biochemistry term "mutein"). This is not legal clearance. Formal clearance and registration are deferred and do not block [#62](https://github.com/heaje/muteinous/issues/62).

## Native-format tools, models and release artifacts

The retained [AST experiment](../.agents/findings/ast-pcm-roundtrip.md) used a GPL-enabled FFmpeg build and vgmstream with third-party components; the [Vorbis experiment](../.agents/findings/vorbis-lossy-roundtrip.md) also documents SoX/Vorbis tools. These were experiments, not production dependencies. Preserve #20's remaining per-binary/third-party review and all other deferred checks. Issue #53's AST reader uses only the standard library and adds no decoder dependency; any later PyAV/FFmpeg selection ([#64](https://github.com/heaje/muteinous/issues/64)) must evaluate the exact proposed distribution configuration.

No model license or redistribution rights are inferred from the selected ASR architecture. Review the actual pinned model/runtime artifacts before admission and redistribution. Proprietary game content is not licensed by this project.

Outstanding: release-time verification of actual wheel/sdist and any future bundled components; existing frozen-app and #20 obligations. Formal trademark clearance is deferred and does not block #62. See the [verification register](../.agents/current-state.md). Keep [#62](https://github.com/heaje/muteinous/issues/62) open until package/CI evidence and independent review of the licensing change are accepted under the repository's work-unit policy; no unperformed check is a pass.
