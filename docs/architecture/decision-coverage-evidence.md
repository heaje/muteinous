# Shared implementation and verification evidence

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

## Current M1 CI evidence and limits

PR #43 [run 45863237303](https://github.com/heaje/muteinous/actions/runs/45863237303) passed on a synthetic merge whose tree equals baseline `a46bada`; exact-main release preflights [45868348785](https://github.com/heaje/muteinous/actions/runs/45868348785), [45868511441](https://github.com/heaje/muteinous/actions/runs/45868511441), [45868860528](https://github.com/heaje/muteinous/actions/runs/45868860528), [45869170684](https://github.com/heaje/muteinous/actions/runs/45869170684), and [45869538943](https://github.com/heaje/muteinous/actions/runs/45869538943) succeeded, but exact-main PR-event required checks did not run. Linux/macOS execute only `pytest.mark.portable` tests; unmarked tests, native-format experiments, and platform-specific integration remain unverified unless a row says otherwise. Do not upgrade historical/local reports or executor-reported details into independently verified evidence. See the [outstanding register](../../.agents/current-state.md#deferred-verification).


## Issue 52 PR 59 accepted evidence

Issue #52 / PR #59 merged on 2026-11-28 as merge/squash commit `3db77b9bb8b6db38bd62d42910f50d19ec5a9d51`. The reviewed implementation head `27ea843f4d0a945edeacd414be0856893c5c6e87` passed PR-event synthetic-merge [run 46112095723](https://github.com/heaje/muteinous/actions/runs/46112095723): Windows full suite 628 passed and Linux/macOS portable subsets 573 passed each. The final docs-only PR head `6bddd948c43b8cf4564cd45dc83e43bdb88c7e9c` also passed all three required checks in [run 46118025267](https://github.com/heaje/muteinous/actions/runs/46118025267): Windows package and tests, Linux portability, and macOS portability. Linux/macOS CI runs only `pytest.mark.portable` tests. The optional [benchmark methodology tests](../../benchmarks/fingerprinting/test_benchmark_methodology.py) are outside required CI; these CI runs are not benchmark evidence.

## Issue 53 PR 67 evidence

Issue #53 / PR #67 delivered the standalone AST reader and format-neutral installation scan. Revision-specific required CI (Windows full suite, Linux/macOS portable subsets) and independent review history for the accepted head are recorded in [PR #67](https://github.com/heaje/muteinous/pull/67) and [issue #53](https://github.com/heaje/muteinous/issues/53). Evidence is synthetic only; Linux/macOS run only `pytest.mark.portable` tests. Outstanding obligations are in the [register](../../.agents/current-state.md#deferred-verification).

## Issue 54 PR 76 evidence

Issue #54 / [PR #76](https://github.com/heaje/muteinous/pull/76) was squash-merged 2026-12-01 as `b1a6d6f`. The PR records base `9355c58`, final reviewed head `49b9c15`, required CI run [46528975319](https://github.com/heaje/muteinous/actions/runs/46528975319) (Windows package/tests and Linux/macOS portability), and independent review: approval at `2ef1a5c` after a per-clip failure finding was fixed; later evaluation-tool findings were fixed by `49b9c15`; a symlink concern at that final head was reviewed and judged non-actionable under the documented scope. PR #76 reports locked local Windows checks with 734 passing tests, synthetic SAPI CPU qualification and local CPU evaluation on 500 WAV clips from one installation. Synthetic timing uses SAPI references, not acoustic ground truth; human spot-checks did not verify word timing. This historical evidence did not qualify the then-existing GPU/Vulkan path; that requirement was superseded by PR #129 and the [CPU-only amendment](decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu). Native Linux/macOS inference, natural-speech timing, other CPU hardware, language/gate errors, memory and external dependency/binary licensing remain open. Concrete code/tests and row-level limits are in the [D46–D50, D66–D72, D139, D144–D145 and D168–D171 rows](decision-coverage.md#architecture-decision-implementation-and-verification-coverage); outstanding requirements remain in the [register](../../.agents/current-state.md#deferred-verification).

## Issue 79 PR 80 evidence

Issue #79 / [PR #80](https://github.com/heaje/muteinous/pull/80) was squash-merged 2026-12-01 as `722858c`. PR #80 records rebased head `903e21a` (tree-identical to reviewed `786d104`), required CI run [46583951617](https://github.com/heaje/muteinous/actions/runs/46583951617), and independent review ready for `49b9c15..786d104` after two script findings were fixed; the reviewer did not have raw local run outputs. Local locked checks reported 808 passing tests. Evidence includes synthetic WAV reader/scan/speech-job tests and read-only CPU scans/speech validation on four maintainer-confirmed installations on one Windows machine; the WAV doc gives local-only aggregate measurements, and no game titles or paths are published here. These are not loader-acceptance, reconstruction, edit-safety, atomic-snapshot or release evidence; producer variants beyond those observed, speech timing/transcripts (not human-verified), other platforms, and broad compatibility remain unverified. Linux/macOS required CI jobs run portable subsets only. See the [D03, D12–D13, D16, D20, D29, D132–D133 and D138–D139 rows](decision-coverage.md#architecture-decision-implementation-and-verification-coverage) and the [register](../../.agents/current-state.md#deferred-verification).

## Issue 55 PR 85 evidence

Issue #55 / [PR #85](https://github.com/heaje/muteinous/pull/85) was squash-merged 2026-12-02 at `1a9d21d4940766f2b5fd8985164b08ffb4857a59` (base `bba7ab03b7ef07d6d665719ccf920ab32668f57c`). The reviewed implementation head was `8ddd3ed6c5cc82fc1948cfdd03bddcf00cbcca10`; final PR head `ff333260713d9117c47aa2c2d63ec9d62d055efa` has tree `e11c88af648d9c8f25d5b3f63634d4539f557202`, identical to the merge commit's tree. The final-head changes after `8ddd3ed` were documentation-staleness corrections/acceptance preparation, as described in [PR comment 7332804003](https://github.com/heaje/muteinous/pull/85#issuecomment-7332804003); the supervisor describes the preceding acceptance-preparation changes in [comment 7332614868](https://github.com/heaje/muteinous/pull/85#issuecomment-7332614868). Required CI passed at [run 46789704746](https://github.com/heaje/muteinous/actions/runs/46789704746) on `8ddd3ed`: Windows 819 tests, Linux 764 portable tests, and macOS 764 portable tests; and at [run 46794640089](https://github.com/heaje/muteinous/actions/runs/46794640089) on `ff33326`: Windows package and tests 819 passed, Linux portability 764 portable passed, and macOS portability 764 portable passed. Independent review history: changes-required [review comment 7331871545](https://github.com/heaje/muteinous/pull/85#issuecomment-7331871545) raised test-only findings P55-R01/P55-R02; maintainer-authorized corrections were recorded in [comment 7332070784](https://github.com/heaje/muteinous/pull/85#issuecomment-7332070784); repeat review passed with both resolved at `8ddd3ed` in [comment 7332215121](https://github.com/heaje/muteinous/pull/85#issuecomment-7332215121). No review of the post-`8ddd3ed` documentation-only delta is implied; final-head CI is not a review. Evidence remains synthetic/portable only: no real-installation restart/reuse or loader safety; D15 original/backup resolution (M4), cross-context namespace compatibility (#68), D111/D112 reclamation and reader references, historical-cache policy, automatic job resumption, and power-loss durability remain open. Linux/macOS CI runs only the portable subset. Issue #55 is closed as completed at baseline `dd096b292d893a3a8c8e443e238c44f01850b293`; M2 implementation accepted, outstanding verification retained. No decision is marked fully verified.

## Issues 276/277 and PRs 278, 281, 284, 285 evidence

PR #278 was squash-merged as `8a9d9bb459d0088f8f5a356b94f9be93b80cca0e` and records the build-architecture plan and the 2026-12-26 native-build amendment. PR #281 was squash-merged as `ce4acfc9f31da2c8566f5fd09369effb578f125b`; its earlier PR head `ee537bc` is the head at which the evidence below was gathered. It added the optional `muteinous-oozextract` binding, Windows Task targets and dependency inventory. Its 8 binding tests passed on Windows and Linux in subsequent CI; 77 public vectors from the #65 investigation matched locally, but those local vectors are not committed test evidence. An agent's independent review verdict was APPROVE.

PR #284 was squash-merged as `83d9694696a0792d0ca6e5027dfad756f71500e9`; its earlier PR head `b267ef7` is the head at which the evidence below was gathered. It added the manylinux_2_28 Docker build, PR checks and Dependabot ecosystems. [CI run 52047110183](https://github.com/heaje/muteinous/actions/runs/52047110183) passed, including 8 binding tests on Windows and Linux. PR #285 was squash-merged as `28e1c08df5a518a47006fe0df6f0adaccba411ad`; its earlier PR head `a2ef17b` is the head at which the evidence below was gathered. It made draft releases carry both binding wheels, their source and notices. [CI run 52055694793](https://github.com/heaje/muteinous/actions/runs/52055694793) passed (1,421 pytest tests, notices check and binding tests); an agent's independent review verdict was APPROVE. The source archive's offline build passed locally on Windows and Linux. A release dry run passed in a disposable clone only after disabling the history check there; it is not evidence that the real history check or GitHub release workflow passed.

The not-yet-merged [PR #288](https://github.com/heaje/muteinous/pull/288) was the last PR of this stack when this was written; it adds the exact-commit release-history exemption authorized for #277. Its contract tests distinguish the exempt commit from other earlier and later nonconventional commits. In a disposable clone, the real `release.check_history()` and `release.propose("alpha")` passed with the exemption; the proposal was `v0.1.0a1`. At the time this paragraph was written, the GitHub release workflow had not yet run. Dependabot behavior for Cargo and Docker, and the documented setup commands on a clean machine, remain unverified. CI and notices are not legal clearance: dependency review and the maintainer's per-artifact licensing decision remain required before publication. These limits do not change the existing partial statuses in the [D160, D163-D168 and D171 rows](decision-coverage-governance.md).

On 2026-12-27, the "Manual official draft release" alpha run [52146914722](https://github.com/heaje/muteinous/actions/runs/52146914722) succeeded in every job. It ran from temporary branch `release/test-no-macos` at `ca6f62360e64b9d6ef38457bb7fcd42057739741`: main `963ddc70bfc1d7befb8f1a927896fe3761492f76` plus removal of only the macOS entry from the PR workflow matrix, at the maintainer's request because macOS jobs were not starting. The branch was deleted afterwards. Thus this run did not include macOS portability and was not dispatched from main itself. It created draft prerelease `v0.1.0a1` with nine assets. All eight SHA256SUMS entries matched downloaded files; both Windows wheels installed into a fresh environment and imported; the source archive contained vendored oozextract and pyo3 crates; and `THIRD-PARTY-NOTICES.txt` listed both. The draft was then deleted; no tag was created and nothing was published. Earlier run [52145468604](https://github.com/heaje/muteinous/actions/runs/52145468604) on main was cancelled while its macOS job was queued, after Windows and Linux passed. Dependabot on 2026-12-27 succeeded for Cargo run [52132103432](https://github.com/heaje/muteinous/actions/runs/52132103432) and Docker run [52132104232](https://github.com/heaje/muteinous/actions/runs/52132104232), read pyo3 0.30.1, oozextract 0.5.8 and the `manylinux_2_28_x86_64` image, and found all current; no Cargo or Docker update PR has been observed. Documented setup commands on a clean machine, Dependabot opening a Cargo/Docker update PR, a release run including macOS for this workflow version, and publication remain unverified (publication is tracked by D166).

## Game-audio reading evidence (PRs 233 to 295)

This reconciles evidence that twelve merged PRs recorded in their descriptions; the runs were not repeated for this entry. All required checks succeeded on each final PR head (Windows full suite, Linux and macOS portable subsets). Committed tests use synthetic media and, for vgmstream, a stand-in decoder, so they do not show that real media decodes. Real-media runs below were one-off local runs that are not in the repository. Each PR reports an independent agent review, not always of the final head; see the linked PR. No decision status changes.

| PR (issue) | Adds | Real-media evidence and limits as recorded |
| --- | --- | --- |
| [#233](https://github.com/heaje/muteinous/pull/233) (#228), `28bf25f` | Ogg Vorbis, Ogg Opus and WAVC through PyAV | WAVC matched the removed project decoder and Ogg matched FFmpeg's reader on local samples. |
| [#251](https://github.com/heaje/muteinous/pull/251) (#232), `1e74770` | Loose Wwise WEM through on-demand vgmstream | Real Wwise Vorbis decoded; other Wwise codecs not confirmed. Damaged payloads may decode as noise without an error. |
| [#252](https://github.com/heaje/muteinous/pull/252) (#236), `b829d45` | MP3 and compressed WAV | Synthetic only. ATRAC9 sample correctness and the codecs' patent position are unverified. |
| [#263](https://github.com/heaje/muteinous/pull/263) (#232), `d0a0c0a` | Wwise sound banks and packages | A few real banks and a package, on a revision before block verification; no dialogue recognition from a container was shown. |
| [#264](https://github.com/heaje/muteinous/pull/264) (#237), `76f203b` | Audio inside ZIP | Installed archives gave the same results before and after the `zipfile` refactor. Real WEM inside ZIP unverified. |
| [#265](https://github.com/heaje/muteinous/pull/265) (#238), `2740ef6` | FSB, FMOD, ISACT and SEAD banks; simpler vgmstream install checks | Real banks of all four formats decoded on earlier revisions; no speech result for SEAD or FMOD. Encrypted and big-endian banks are refused. |
| [#268](https://github.com/heaje/muteinous/pull/268) (#257), `4a93d44` | Audio inside Source VPK | Two installations scanned; 400 sampled sounds gave the same speech results as loose files. VPK MD5 and signature sections are not verified. |
| [#273](https://github.com/heaje/muteinous/pull/273) (#269), `7b8d0c2` | Uncompressed WAV through PyAV | Matched the old reader on two installed games and read files it had refused. Playback was not checked by ear. |
| [#280](https://github.com/heaje/muteinous/pull/280) (#267), `f5c47a6` | Sound banks inside ZIP and VPK | Real banks repackaged into archives matched loose files, on a revision before later test and documentation commits; SEAD `.sab` speech unverified. |
| [#283](https://github.com/heaje/muteinous/pull/283) (#256), `cb7d36c` | Audio inside UnityFS bundles (stored and LZ4) | Full scan and speech analysis on three installed games (bundle versions 6 and 8). Rescan reuse and transcript accuracy unverified. |
| [#293](https://github.com/heaje/muteinous/pull/293) (#279), `46c40cb` | LZMA UnityFS bundles | Synthetic only; no real LZMA bundle was available. |
| [#295](https://github.com/heaje/muteinous/pull/295) (#290), `72db0a9` | UnityFS bundles inside ZIP and VPK | Synthetic only; no multi-gigabyte bundle tried. Failure cleanup and multi-worker speech have no committed test; the implementing session's later one-off fault-injection run on Windows found no leftovers or wrong bytes, and is not an independent review. |

Still open across these readers: the temporary-space checks added by [#282](https://github.com/heaje/muteinous/issues/282) ([PR #323](https://github.com/heaje/muteinous/pull/323)) reserve nothing and have not been verified with a real decoder or a real full disk, and temporary files made inside third-party libraries are unchecked; nested archives are refused; there is no vgmstream approval UI; and release-time licensing duties remain ([#140](https://github.com/heaje/muteinous/issues/140)). This entry is not loader-acceptance, edit-safety or release evidence.

## Unreal pak reading (#342)

2026-12-30 reporting update (#375): [pak reader](../../src/muteinous/plugins/video_games/formats/containers/pak.py),
[audio listing](../../src/muteinous/plugins/video_games/formats/audio/pak.py), [synthetic
tests](../../tests/unit/plugins/video_games/formats/test_pak.py) and [listing
tests](../../tests/unit/plugins/video_games/formats/test_pak_audio.py) cover intact foreign
compression reporting; the [guide](../unreal-pak-reading.md) and
[amendment](decisions-amendments-december.md#amendment-2026-12-30-report-intact-pak-data-that-is-not-its-flagged-compression-as-unsupported-375)
record the rule. Committed tests are synthetic. A read-only sample check on 2026-12-30 (one
Windows PC, one installed game with such entries, counts only) took 208 entries from its two
paks: 11 read normally and 197 had blocks that are not Zlib; all 197 had matching stored
hashes and are reported unsupported, as were the 21 of them also copied. No full listing or
scan of that game was run.

Later changes supersede parts of the description below: Oodle entries are read when
the optional package is installed
([#343](https://github.com/heaje/muteinous/issues/343), and
[#407](https://github.com/heaje/muteinous/issues/407) / [PR
#412](https://github.com/heaje/muteinous/pull/412) for pre-version-8 paks), encrypted
paks are read with a user-supplied key
([#262](https://github.com/heaje/muteinous/issues/262) / [PR
#405](https://github.com/heaje/muteinous/pull/405)), and real pak audio has since been
decoded ([#254](https://github.com/heaje/muteinous/issues/254) below;
[#407](https://github.com/heaje/muteinous/issues/407) / [PR
#412](https://github.com/heaje/muteinous/pull/412)).

Implemented a bounded, read-only reader for standard Unreal pak archives,
versions 1–11 except frozen V9, with stored, Zlib, Gzip, Zstandard and LZ4
entries feeding existing audio readers and the installation scan. Oodle and
other compression methods, encrypted indexes and encrypted entries are reported
unsupported. See the [container reader](../../src/muteinous/plugins/video_games/formats/containers/pak.py),
[audio adapter](../../src/muteinous/plugins/video_games/formats/audio/pak.py),
[reading guide](../unreal-pak-reading.md), [unit container tests](../../tests/unit/plugins/video_games/formats/test_pak.py),
[unit audio tests](../../tests/unit/plugins/video_games/formats/test_pak_audio.py),
and [scan integration tests](../../tests/integration/plugins/video_games/scanning/test_pak.py).
Committed tests use synthetic archives only.

A local read-only check on installed games was also run. Its results are not
published; it led to two parser fixes.

Not verified: no real pak audio was decoded, no full scan was run on a real
installation, and real-file coverage of versions and codecs is not established.
Linux or macOS behaviour on real files and any user-interface use are also not
verified.

## Unreal IoStore reading (#343)

Issue #343 adds a bounded, read-only Unreal IoStore reader for `.utoc` indexes
(versions 2–8) and matching `.ucas` data partitions. Chunks with directory paths
feed existing audio readers; pathless chunks are ignored. Identity is
`iostore:<archive>::<path without mount point>`, with `::<key>` appended for
bank sounds. Chunk SHA-1 or BLAKE3 (first 20 bytes) is checked against
decompressed data whenever a chunk is read or copied. See the [IoStore
container reader](../../src/muteinous/plugins/video_games/formats/containers/iostore.py),
[audio adapter](../../src/muteinous/plugins/video_games/formats/audio/iostore.py),
[shared block decoder](../../src/muteinous/plugins/video_games/formats/containers/compression.py),
[reading guide](../unreal-iostore-reading.md), [unit tests](../../tests/unit/plugins/video_games/formats/test_iostore.py),
and [scan integration tests](../../tests/integration/plugins/video_games/scanning/test_iostore.py).

Containers without file-name indexes (including the engine's global container)
are usually quiet skipped notes. Encrypted containers without an index are
reported unsupported; other encrypted containers use the per-installation key.
See the
[encrypted-container guide](../unreal-iostore-reading.md#encrypted-containers-404).
Newer versions remain unsupported. Signature blocks are
skipped, not verified; chunks spanning partitions are unsupported and overlapping
chunks are rejected. Cooked assets are not opened. Pak and IoStore Oodle entries
use optional source-built `muteinous-oozextract`, not a project dependency or a
proprietary Oodle library. With no package installed, Oodle is unsupported.
Pak entry hashes cover stored bytes and therefore do not detect incorrect
decoder output from intact compressed data; IoStore hashes cover decompressed
data and do detect it.

Committed tests use synthetic containers and hand-written Oodle streams; no
game data is in the tests. The end-to-end adapter test with the real decoder
runs on Windows only. No user-facing feature uses these readers. A local
read-only check was run; its results are not recorded here. The committed
evidence does not establish real container behavior, broad version and codec
coverage, or non-Windows real-decoder integration.

## Cooked Unreal SoundWave reading (#254)

Adds bounded, read-only reading of UE5 streamed Bink Audio SoundWave exports
inside IoStore packages. Identity follows the `.uasset` entry; matching
`.ubulk` data must be in the same container and partition. Both supported
package layouts are covered, including SEEK blocks and the optional bulk-map
pad.
The [container parser](../../src/muteinous/plugins/video_games/formats/containers/cooked.py),
[Bink Audio reader](../../src/muteinous/plugins/video_games/formats/audio/cooked.py),
[IoStore integration](../../src/muteinous/plugins/video_games/formats/audio/iostore.py),
[synthetic package builder](../../tests/support/iostore.py),
[parser tests](../../tests/unit/plugins/video_games/formats/test_cooked.py),
[decoder tests](../../tests/unit/plugins/video_games/formats/audio/test_binka_cooked.py),
and [scan integration tests](../../tests/integration/plugins/video_games/scanning/test_iostore.py)
provide implementation evidence. Committed tests are synthetic.

The 1 MiB package limit, two-channel limit, and IoStore-only slice are
implementation choices by the agent, not maintainer decisions. Legacy pak
`.uasset`/`.uexp`, loose cooked files, other codecs, more than two channels,
and UE4 IoStore packages are not supported.

The coordinator performed a read-only inspection of installed games on one
Windows PC, with the maintainer's approval on 2026-12-29. Nothing was written
to game folders and no decryption was used. Of 14 installed games with Unreal
content, 3 had legacy pak `.uasset` packages; they held 3,483 SoundWaves with
inline Ogg and 27 with streamed Opus. This change reads none of those legacy
packages.

Executable version strings identified UE 5.1 in 3 games (IoStore container
version 5 and 44-byte package summaries) and UE 5.3 in 3 games (version 5 and
52-byte summaries). One game had IoStore container version 8 and a 52-byte
summary, but no engine version string was found. One game was UE 4.26
(container version 2); UE4 packages are not read. UE 5.0, 5.2, and 5.4 or
later were not verified by version.

All seven measured UE5 games stored their IoStore blocks with Oodle, plus
uncompressed blocks. The real-data results were obtained with the optional
Oodle binding built locally; without it these sounds are not read because
Oodle entries are reported unsupported (see the [guide](../unreal-iostore-reading.md#cooked-soundwave-audio-254)).

Across the seven UE5 games, all 6,079 measured SoundWaves were streamed Bink
Audio. The reader listed and fully decoded 6,073; the other 6 have more than
two channels and are reported unsupported. On a sample of 296 sounds, reader
PCM was identical to FFmpeg's own `binka` demuxer output. Because both use the
same decoder library, this checks framing and trimming, not decoder output
independently. One end-to-end scan job over one installation's containers
returned 228 sounds and 1 unsupported failure; file sizes and modification
times were unchanged.

Compared with base commit `e09002f` across all eight games with IoStore
containers, previously listed sounds and reported problems were unchanged.
Listing times below are medians of repeated warm runs on one Windows PC (three
runs, or two for the largest installation), comparing main's IoStore adapter
at `5fe889d` with this change.

| Packages probed | main | this change |
| ---: | ---: | ---: |
| 895 | 0.36 s | 0.47 s |
| 919 | 0.35 s | 0.49 s |
| 1,310 | 0.41 s | 0.59 s |
| 1,737 | 0.59 s | 0.92 s |
| 2,022 | 0.73 s | 1.04 s |
| 6,152 | 1.28 s | 2.03 s |
| 27,939 | 14.54 s | 20.90 s |
| 112,871 | 91.31 s | 98.62 s |

The added time is because each candidate package is read to identify it. An
earlier revision also checked free temporary disk space before reading each
package into memory; removing that needless check recovered most of the added
time (120.89 s to 98.62 s on the largest installation; 27.76 s to 20.90 s;
3.17 s to 2.03 s). Searching the export body for the codec marker with
`bytes.find` instead of a per-byte loop made no material difference. Listing
output was identical before and after both changes on all eight installations.

Not verified: real data on Linux or macOS; listening to the output; speech
analysis of real cooked sounds; and Zlib or other compression methods beyond
those used by the installed games.

**Legacy pak slice.**

An AI agent session added the legacy-pak slice. Its scope and implementation
choices are described in the [pak reading guide](../unreal-pak-reading.md#cooked-soundwave-audio-254).
Evidence is in the [legacy package parser](../../src/muteinous/plugins/video_games/formats/containers/legacy_package.py),
[UE4 Opus reader](../../src/muteinous/plugins/video_games/formats/audio/ue4_opus.py),
[pak adapter](../../src/muteinous/plugins/video_games/formats/audio/pak.py),
[synthetic builder](../../tests/support/legacy_package.py),
[pak integration tests](../../tests/integration/plugins/video_games/scanning/test_pak.py),
[parser tests](../../tests/unit/plugins/video_games/formats/test_legacy_package.py),
[pak refusal tests](../../tests/unit/plugins/video_games/formats/test_pak_cooked.py),
and [reader tests](../../tests/unit/plugins/video_games/formats/test_ue4_opus.py).
Committed tests are synthetic.

With the maintainer's approval on 2026-12-29, the coordinator made read-only
observations on one Windows PC. Nothing was written to game folders, no
decryption was used, and temporary copies were removed. Three games had
readable paks with `.uasset` entries (25 paks). All 3,510 cooked sounds were
listed and fully decoded: 3,483 Ogg Vorbis and 27 UE4 Opus, totaling 7.52 hours.
The 27 Opus sounds matched vgmstream r2168 in frame counts, with at most one
16-bit sample step of difference. Ogg was not compared with an independent
decoder. On a sample of listed sounds, 699 repeated opens across 8 threads
produced identical output.

Other pak sounds and reported problems were unchanged compared with main's pak
adapter; file sizes and modification times were unchanged. Listing-time medians
of five warm runs, main to this
change, were 2.62 to 2.75 seconds with no cooked sounds, 0.52 to 0.63 seconds
with 2 sounds, and 0.32 to 0.53 seconds with 3,508 sounds. The no-sound case
now reads each small `.uasset` to look for SoundWave. Cold-cache time was not
measured.

One end-to-end run through the app's scan and speech jobs on the installation
with 3,508 cooked sounds: the scan listed all 3,508 with no failures, and
speech analysis with 8 workers, using the test fake recognizer and a fake
aligner, completed all 3,508 without a failed assessment. This checks the
reading path, not recognition.

An uncommitted damaged-input run of 30,000 mutated synthetic packages raised
only the reader's own refusal errors. This was not a committed test. Linux and
macOS with real data, listening to output, real speech recognition on these
sounds, and other games, engine versions, or package layouts were not verified.

The statement above that "This change reads none of those legacy packages" is
about the earlier IoStore change, not this slice.

**Unread cooked pak sounds are reported (#393).**

Unread cooked SoundWave packages are reported as unsupported scan failures only
when interpreted package tables show an export of the engine's SoundWave class.
This is an agent-session implementation choice: quiet skipped notes are approved
only for the two #352 cases. No new sounds are read; no schema, scan job, or
decision changed. See the [pak reader](../../src/muteinous/plugins/video_games/formats/audio/pak.py),
[package table probe](../../src/muteinous/plugins/video_games/formats/containers/legacy_package.py),
[synthetic builder](../../tests/support/legacy_package.py),
[unit tests](../../tests/unit/plugins/video_games/formats/test_pak_cooked.py),
[scan integration test](../../tests/integration/plugins/video_games/scanning/test_pak.py),
and [reading guide](../unreal-pak-reading.md#cooked-soundwave-audio-254).

Tests are synthetic only: holding packages for `-7` with another export record
size, `-8`, and `-9` (unversioned, at and below the UE5 1016 saved-hash
threshold); reference-only `-7` and `-9` packages; missing `.uexp`; and over
1 MiB. There is no `-6` test.

A read-only survey on one Windows PC used random bounded samples and recorded
counts only, without names. Only two installed games had readable `.uasset`
entries in pak files; the others with Unreal paks used IoStore or had encrypted
indexes. In one game 5 of 2,107 sampled packages named SoundWave: 2 held one in
the supported layout and 3 only referenced it. In the other, none of 10,352
sampled packages named it. The new table check agreed with the existing parser
on all 3,408 sampled packages (1,858 and 1,550) and located the tables in every
one. Listing one game's single pak (12,580 `.uasset`) gave 2 cooked sounds, 764
other sounds and no problem; four paks of the other (1,075 `.uasset`) gave no
sound and no problem.

Not verified: no real package in another layout, without `.uexp`, or over 1 MiB
was found, so the new reports have not been seen on real data. The `-6`, `-8`,
and `-9` headers are from public format references (CUE4Parse's
`FPackageFileSummary`; no code copied) and synthetic fixtures only. Added
listing time for archives with many unsplit or oversized packages was not
measured; other games and engine versions; macOS; and Linux beyond CI.

**Level files and SoundWave subclasses (#402).** [PR
#427](https://github.com/heaje/muteinous/pull/427) makes the legacy pak reader also
read sounds in `.umap` level files and in SoundWave subclasses whose audio is in an
already supported layout (Ogg Vorbis or UE4 Opus), and report a subclass whose class
name ends in `SoundWave` whose audio cannot be read. This supersedes the statement
above that unread packages are reported only when the tables show an export of the
engine's SoundWave class. [PR #512](https://github.com/heaje/muteinous/pull/512)
raises the inspection limit to 16 MiB after
the initial 1 MiB name probe, checks other native-class exports beside an ordinary
SoundWave, and preserves a listed sound while separately reporting an unreadable
`*SoundWave` export. The `<package>::<Class>` failure key makes the archive
unchecked for copy-safe writing. Codec name indices are computed once per package,
and #512 raised the shared reader revision to 6. How subclasses are identified and the counting
rules are agent-session choices. Still not covered: a differently named subclass
whose audio cannot be read; more than one sound per package; arbitrary-class
subclass checks when `.uexp` exceeds applicable limits; and tables beyond 16 MiB
or uninterpretable. IoStore is unchanged. The earlier PR #427 read-only samples
of installed games found no real example; **no installed game was checked
for PR #512**. The probe checks only the single-byte spellings of `SoundWave`,
`OGG`, and `OPUS`; format knowledge indicates this is the engine's form for
plain ASCII names, but this was not tested on a game. For packages over 1 MiB,
at least one such match must occur in the first 1 MiB; otherwise the package is
not read further, listed, or reported.

Synthetic listing-only timing on one Windows PC, median of three runs, baseline
source extracted from `git archive 2f18c9f src` and current source explicitly
selected by `PYTHONPATH` (both imported source paths were printed and verified):

| Synthetic workload | Baseline seconds (sounds/problems) | Current seconds (sounds/problems) |
| --- | ---: | ---: |
| 500 ordinary cooked SoundWave packages | 0.018303 (500/0) | 0.017930 (500/0) |
| 200 SoundWave packages with one extra non-audio export | 0.007730 (200/0) | 0.010567 (200/0) |
| 20 reference-only levels with 4 MiB headers | 0.019419 (0/0) | 0.092470 (0/0) |
| One level with 5,000 non-audio exports and 5,000 names, with OGG name and no ordinary SoundWave | 0.811159 (0/0) | 0.011613 (0/0) |

These timings cover listing only on synthetic archives; they do not measure disk
reads or whole scans. The large reference-only case is slower because the
matching initial name probe causes the supported second read up to the table
limit. All new cases use synthetic files. See
the [audio pak
reader](../../src/muteinous/plugins/video_games/formats/audio/pak.py), [legacy package
parser](../../src/muteinous/plugins/video_games/formats/containers/legacy_package.py),
[pak tests](../../tests/unit/plugins/video_games/formats/test_pak_cooked.py), and
[legacy package
tests](../../tests/unit/plugins/video_games/formats/test_legacy_package.py).

## Encrypted Unreal IoStore containers (#404)

The implementation and public-reader research are documented in the
[IoStore guide](../unreal-iostore-reading.md#encrypted-containers-404). Tests
are synthetic only; no encrypted IoStore container was read from real data.

## Unreal quiet skips and listing cost (#352)

Issue #352 adds quiet scan notes for the two expected Unreal cases in the
[amendment](decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352).
Container classification is in the [pak reader](../../src/muteinous/plugins/video_games/formats/containers/pak.py)
and [IoStore reader](../../src/muteinous/plugins/video_games/formats/containers/iostore.py);
the IoStore temporary-space preflight is in the [audio adapter](../../src/muteinous/plugins/video_games/formats/audio/iostore.py).
The [scan result](../../src/muteinous/core/scan.py) and
[scan job](../../src/muteinous/plugins/video_games/scanning/job.py) carry skipped
notes separately from failures. Synthetic unit and integration coverage is in
[pak tests](../../tests/unit/plugins/video_games/formats/test_pak.py),
[IoStore tests](../../tests/unit/plugins/video_games/formats/test_iostore.py),
[scan tests](../../tests/integration/plugins/video_games/scanning/test_pak.py),
[diagnose tests](../../tests/integration/cli/test_diagnose.py), and
[coverage tests](../../tests/unit/core/filtering/test_coverage.py). The
[benchmark README](../../benchmarks/unreal_listing/README.md) documents its
scope and invocation.

**Affected decisions:** D133's conservative-failure reporting is refined for
these two cases. D134's encrypted-content requirements are unchanged. D139 and
D143 still require uninspected content to remain visible as uninspected.

**Listing cost.** Synthetic archives with 100,000 entries; each figure is the
median of three runs on one Windows 11 machine with Python 3.14.11. “Preflight”
is `minimum_temporary`; “listing” is `sounds` on a fingerprint-verified slice.
The before run imported source from base commit `64502a9`; the after run
imported the current source tree.
Timings vary between runs; one base IoStore listing run measured 2.07 s against about 1.5 s in two others.

| Synthetic archive | Before preflight (s) | Before listing (s) | After preflight (s) | After listing (s) |
| --- | ---: | ---: | ---: | ---: |
| pak v8 stored | 0.463 | 1.321 | 0.345 | 0.956 |
| pak v8 Zlib | 0.577 | 1.724 | 0.473 | 1.340 |
| pak v11 stored | 0.756 | 1.636 | 0.648 | 1.281 |
| IoStore stored | 0.412 | 1.512 | 0.010 | 1.158 |
| IoStore Zlib | 0.413 | 1.555 | 0.010 | 1.240 |
| IoStore stored with a chunk larger than 8 MiB | 0.571 | 1.674 | 0.391 | 1.342 |

The changes reduce name-safety and suffix-checking costs and parse fields more
efficiently, bulk-read IoStore directory records, and avoid parsing an IoStore
directory index during the temporary-space check when no chunk exceeds 8 MiB.
Every entry's start is still read. The index is still parsed twice for pak
archives and for IoStore containers with a chunk over 8 MiB. The benchmark
measures per-entry CPU cost on small synthetic files, not disk reading,
whole-file fingerprinting, or the listing share of a full scan.

A local read-only check of installed games, observed by the implementing
session, found 744 `.pak` files: 686 carried Unreal footer magic and 58 did not;
none of those 58 began like an Unreal pak. Of the 686, 561 began with eight zero
bytes, 120 were archives without files and began with a mount point, and 5 were
fileless with an encrypted index. Of 148 IoStore containers, 8 had no file-name
index, all of them the global container. Of the 140 named containers, 107 had
at least one chunk over 8 MiB, so the preflight shortcut did not apply to most
of them on this machine. These aggregate observations are not committed game
data or a compatibility qualification.

A second read-only run by the implementing session compared base commit
`64502a9` with the changed code on the files then installed: 737 `.pak` and
148 `.utoc` (the first check counted 744 `.pak`; the reason for the difference
was not checked). The parsed index, temporary-space result and listing were
identical for all 679 Unreal `.pak` files and all 140 named IoStore containers.
The only differences were the 58 non-Unreal `.pak` files and the 8 unindexed
containers changing from failure to skipped note; for those 8 the
temporary-space check also now returns zero where it raised before, which the
scan job already treated as no requirement. The new suffix function matched
`PurePosixPath` on 1,657,398 entry names. No IoStore container listed any
supported audio. With each of the 679 Unreal paks cut short in memory (at most
64 KiB kept), 674 were still reported as failures and 5 were noted as skipped;
that is the same number as the fileless encrypted-index archives in the first
check, but their identity was not compared.

**Not verified:** timing on real installations or disks; the share of a full
end-to-end scan spent listing; Linux/macOS timing; peak memory; real decoding of
audio from these containers; a file actually truncated or damaged in a real
installation (truncation was only synthetic or simulated in memory); other
engine versions or producers; or any user interface.

## Infinity Engine BIF and raw ACM reading (#258)

This change adds part of Issue #258: read-only BIF V1 entry listing with generic
content-based audio classification, and raw ACM decoding with PyAV first and a
structurally checked vgmstream fallback. Synthetic tests cover parsing, entry
identity, decoder fallback and rejection.

KEY V1 display-name behavior is tracked separately in
[#387](#infinity-engine-key-resource-names-387).

Implementation choices in this change, not decided by the maintainer: raw ACM
output follows the header channel count. Following the header count can halve
the decoded length of mono tagged stereo or double
the length of stereo tagged mono. The header's channel field is unreliable in
both directions in format references, and no other header field identifies
mono; the [reading guide](../infinity-engine-reading.md) links the references.

The coordinator ran this change's code read-only on one installation
(aggregates only), on Windows, using a local copy of vgmstream r2168 whose
download hash was not re-checked. The scan job listed and decoded 33,548 sounds
in 216 uncompressed BIFF V1 archives with no failures; 17,877 are in the 192
archives its KEY lists, the same number as the KEY's audio resources, and
15,671 are in 24 archives the KEY does not list. Of 546 loose `.acm` files, 79
were Ogg and decoded, 376 were raw ACM decoded by PyAV, 58 were raw ACM decoded
by vgmstream (level 7, 22050 Hz), and 33 were refused because they end before
their declared sample count. All 467 raw ACM files declare two channels. The
[2026-12-31 #446 amendment](decisions-amendments-december.md#amendment-2026-12-31-read-raw-acm-sounds-that-end-early-as-far-as-they-go-446)
changed short raw ACM to be read through its complete blocks; this was verified
with synthetic fixtures only. The 33 refused files were not re-run.

Not verified: compressed BIF variants (superseded by
the [compressed BIF evidence](#infinity-engine-compressed-bif-reading-387)),
BIF files from other games,
speech analysis of these real sounds, listening to the decoded audio, and
vgmstream on Linux or macOS. No game assets are committed.

**[Issue #373](https://github.com/heaje/muteinous/issues/373) check.** In one
installation of one Infinity Engine game, for decoded values read as
interleaved two-channel audio, the survey compared the mean absolute
difference between adjacent values (average of within-frame and between-frame
differences) with the mean absolute difference between values two apart (same
channel). The ratio of those measures is well above 1 for different channels
and about 1 or lower for mono read as two channels. The within-frame /
between-frame difference ratio was used as a second indication (near 1 for
mono). This is a survey measure only; the application does not use it, and it
cannot prove a file is mono (similar or identical stereo channels, and
noise-like mono, are ambiguous). The survey scripts are not committed.

Loose files: 546 loose `.acm` files, 79 Ogg, 467 raw ACM, all declaring two
channels. 465 had enough non-silent audio at the start to measure; 2 did not.
463 scored above 2, one between 1.3 and 2, and one 1.04; that last file's
within/between-frame ratio was 0.65, which points to two similar channels, not
mono. Only the start of each file was read: the first 64 KiB for the level-8
group, and the first 32,768 sample values (from at most 128 KiB) for the 98
level-7 files. The level-7 files were decoded with a throwaway decoder
following libacm's block layout because PyAV could not decode most of them
from the start; on three level-8 files its output was identical to PyAV's over
the overlapping length. The two unmeasured files are in the level-8 group.

Comparison (to show the measure separates known mono): 149 WAVC entries
declaring one channel, sampled from the archives below, scored 0.51 to 1.04,
median 0.61; 148 were below 1.0. This comparison relies on the WAVC channel
field being right and is not a mislabelled-file test.

Archives: 27 of 216 BIF archives (every eighth in path order) were classified
by the first bytes of each entry: 1,696 Ogg, 2,602 WAVC declaring one channel,
18 WAVC declaring two, and no raw ACM.

Conclusion: in what was sampled, no raw ACM file declaring two channels looked
mono; the statement in #373 that some files are mono was not reproduced, and
no record of which files were meant was found in the #258 pull request (#363)
or these notes. Decoding is unchanged, so decoded lengths, segment identity
and stored results are unaffected.

Not ruled out / not verified: other Infinity Engine games, including other
releases of the same game; the other 189 BIF archives and therefore any raw ACM
inside them; mod or user-added files; anything past the measured start of each
file; listening to the audio; Fallout or other non-Infinity Engine games whose
loose `.acm` files the scanner would also read.

## Infinity Engine KEY resource names (#387)

KEY V1 tables provide display-only names for matching BIF file indices; segment
identity and source dependencies are unchanged. Matching checks nearby KEY files
using exact relative paths and then the longest component-boundary path suffix.
These are implementation choices not decided by the maintainer. A damaged KEY
V1 is recorded as a scan failure, making the scan incomplete. Tests use
synthetic fixtures only and cover parsing, path matching, type agreement,
conflicting and damaged KEY files, rescans, saved results and the diagnostic
line. The coordinator ran only the name lookup (not a scan, speech or
diagnostic run) read-only on one installation of one Infinity Engine game, on
Windows (aggregates only): all 33,548 WAV entries of its 216 BIF archives got
a name with no failures, 17,877 in archives at the paths its KEY lists and
15,671 in localized copies under another folder, matched by path suffix. Not
verified: that the names are the ones dialogue text refers to, other games or
releases, per-disc layouts, and real installations on Linux or macOS.
Compressed BIF name lookup is superseded by the
[compressed BIF evidence](#infinity-engine-compressed-bif-reading-387).

## Infinity Engine compressed BIF reading (#387)

This change reads compressed `BIF V1.0` and `BIFCV1.0` archives with the
standard library, preserving ordinary BIF sound listing, scanning, speech
analysis, and identity. Synthetic tests built from the public format
description cover the compressed readers; no real compressed BIF file was
tested.

Implementation choices not decided by the maintainer: use `max_bank_bytes` as
the decompressed archive limit; report damaged input as malformed for the whole
archive; ignore bytes after the declared compressed data, but reject unused
bytes inside a declared compressed length; and try the KEY's `.bif` name for
a `.cbf` archive.

Not verified: real compressed BIF files, real installations, Linux/macOS beyond
CI, or listening to audio. Dialogue text is not read or linked to clips.

## P3A archive reading (#259)

Issue #259 adds a bounded, read-only P3A reader for versions 1100 and 1200,
supporting stored, LZ4 block, zstd, and dictionary-backed zstd entries. Generic
content-first audio classification feeds existing readers, including bank
sounds. Nested P3A, ZIP, and VPK archives are refused. See the [container
reader](../../src/muteinous/plugins/video_games/formats/containers/p3a.py),
[audio adapter](../../src/muteinous/plugins/video_games/formats/audio/p3a.py),
[reading guide](../p3a-reading.md), and [container
tests](../../tests/unit/plugins/video_games/formats/containers/test_p3a_container.py).
Synthetic tests cover both versions and all four compression methods, raw and
trained dictionaries, empty entries, corruption, truncation and unsupported
refusals, identities, rescan, speech analysis with fake models, a compressed
Wwise bank with a stand-in decoder, and container-level cancellation.

Format layout, compression identifiers, hashes, and the dictionary block were
based on the format author's MIT-licensed
[AdmiralCurtiss/SenPatcher at commit
`60de31b0f3593ff4068e9286a5e8e2e7de178bb5`](https://github.com/AdmiralCurtiss/SenPatcher/tree/60de31b0f3593ff4068e9286a5e8e2e7de178bb5/native/p3a)
and cross-checked against MIT-licensed
[amadare42/atmt](https://github.com/amadare42/atmt). No code was copied and no
GPL source was used for the implementation. The low-32-bit checksum comparison
uses zstd frame content-checksum behavior from RFC 8878, not an XXH64 library.

Implementation choices, not maintainer decisions: compare only the low 32 bits
of each stored XXH64; verify checksums only on full reads and never for
unclaimed entries; cap archives at 200,000 entries and dictionaries at 16 MiB;
apply the single-sound limit to every compressed entry, including banks; refuse
other record or extended-header sizes that the format author's tool tolerates;
and do not reject overlapping entries (each read is independently
checksum-verified). No architecture decision or amendment is added or changed.

The coordinator ran the reader read-only on Windows against 23 archives in two
installations, reporting aggregates only, before the two fixes from independent
review: a compressed-entry limit on zstd prefix reads and the temporary-space
estimate's use of a format's own bank limit. No real entry exceeds 100 MB, so
neither limit is reached by that data. All were version 1200, with 222,266
entries: 26,861 stored, 42,797 LZ4, and 152,608 dictionary-backed zstd; no plain
zstd entries. Every entry was fully read, decompressed, and checksum-verified
with no refusals. Five archives contained 68,551 sounds, all Ogg Opus at 48 kHz
(41,710 LZ4 and 26,841 stored). A scan restricted to P3A listed and decoded all
68,551, about 62 hours of audio, with no failures. An earlier run showed that
real archives can store empty entries without a zstd frame; the reader was fixed
and the check rerun. A listing rerun on the fixed code found the same 68,551
sounds.

Not verified: version 1100, plain zstd entries, and banks inside P3A beyond
synthetic tests; speech analysis or listening with real sounds; a full
installation scan with all formats; `muteinous diagnose` on real archives;
other games or producers; real damaged archives; peak memory; or behavior on
Linux/macOS beyond CI.

**P3A writing (#465, 2026-12-31).** Preparation censors eligible direct P3A
Ogg Opus entries through the existing Opus writer. The recognized mod route
remains first choice: `p3a_tool.exe`, a root-level version-1200 archive, and a
usable `mods` folder add changed entries to one stored version-1200
`mods/muteinous.p3a`. Existing conflicts remain refusals. Without a usable mod
route (missing tool, subfolder archive, version 1100, or unusable `mods`
folder), a safe rewrite may replace the source through the shared installer.
The original is saved first and Restore returns it byte for byte. This applies
the maintainer's #449 choice and D135 amendment; it adds no maintainer decision.
One plan may mix additions and rewrites.

Rewrite requires every possible competing `.p3a` and relevant folder to be
checkable, no duplicate source name, no other archive or loose file with the
same name, and a readable source. Names compare case-insensitively with slash
direction normalized; Muteinous-managed additions are ignored. Conflicts are
rechecked immediately before apply. Only selected entries change; unchanged
stored data and record fields (except offset), table and data order, header, and
dictionary are preserved. Changed entries keep their compression method, with
sizes, offset and XXH64 checksums rebuilt. Layouts with unreadable entries,
overlap/shared data, unsupported gaps or trailing data, or unsupported
version/layout are refused. Staged output is re-read and checked; two-copy
space is checked, and large archives are copied in chunks.

Synthetic evidence is in the [rewriter tests](../../tests/unit/plugins/video_games/formats/containers/test_p3a_rewriter.py),
[mod tests](../../tests/unit/plugins/video_games/test_p3a_mods.py), and
[workflow tests](../../tests/integration/workflow/test_prepare_p3a.py). These
are implementation choices under D133/D135 and #449, not new decisions. No game
has been confirmed to accept a rewritten archive or a Muteinous mod file. Real
archive alignment/packing, very-large-archive speed and memory are unverified.
Copies under another name, in other container kinds, or outside the game folder
are not checked. Issue #503 aligns both routes' copy checks; evidence is
synthetic only.
Installation is Windows-only. The format author's [P3A format
project](https://github.com/ph3at/p3a-format) describes shipped tooling and
overlay replacement support, but does not document this folder, filename, or
load order. Only `p3a_tool.exe` is accepted; the format author's README spells
the tool `p3atool.exe`, which is not accepted.

## SEAD header variant survey (#266)

Docs-only; no code or behavior change and no decision status change. The
2026-12-24 decoder order was followed (PyAV, then vgmstream); no other tool,
download or newer release was used. vgmstream r2168 was the newest release on
2026-12-29. A one-off local script, not in the repository, found 731 little-endian
SEAD banks (366 `sabf` and 363 `mabf` version 2, plus 2 `sabf` version 1) and
decoded 805 sounds (803 HCA and 2 Ogg Vorbis). No unsupported SEAD header variant
was found among the loose files; the 958 unsupported `.sab` files seen there are
not SEAD banks. See the [SEAD reading guide](../fmod-isact-sead-reading.md) and
[reader](../../src/muteinous/plugins/video_games/formats/audio/sead.py) for
details.

The same check used the app's listing on 606 supported ZIP, VPK, BIF, P3A, pak
and IoStore archives and found no `.sab` or `.mab` entries. Contents of 578 more
files claimed by those readers were not checked (512 pak files refused as
unsupported and 66 pak and IoStore files were skipped); archives the app does not
read, including CRAF (#270), were not checked. No `sabf` or `mabf` file was found under another suffix
among 258,157 files. Issue #266's reading scope is not met or changed by this
survey; the issue is referenced, not closed.

Not verified: contents of archives that could not be listed or that the app does
not read; big-endian banks; codecs other than HCA and Ogg Vorbis on real data;
speech recognition on SEAD; listening to decoded audio; other PCs or platforms;
refusal of real encrypted files (none were seen); or what the other 958 files are
(examined later under #384, below).

## Non-SEAD `.sab` files (#384)

**History:** docs-only; no code, behavior or decision status change. One-off local read-only
scripts, not in the repository, examined 958 files / 699 distinct contents /
four installed games on one Windows PC on 2026-12-30. They are not SEAD banks;
their structure and readable fields show fixed-size behaviour-rule tables, not
sound banks. No dialogue was found in readable text. Two files carry part of a
voice clip name list and three files hold unreadable bytes, so the current
report was kept at that time. See the
[reading guide](../fmod-isact-sead-reading.md#other-files-with-a-sab-suffix).

Not verified: what the unreadable bytes are; the meaning of the individual
record fields; how the games use the files (no program code was examined); other
games, PCs or releases; files inside archives that could not be listed or that
the app does not read.

On 2026-12-30, the maintainer answered “All of them”: all files fitting the
layout may be quiet, including the three with unexplained bytes if those bytes
stay unexplained. In the permitted follow-up check, real data was read for the
three files; the other tables of that one game only to locate them; and that
game's voice, music, sound-effect and movie files only to search for byte
samples. The code was verified with synthetic tests only and was not run on
real files. No
decoding or decryption was done, no program was examined, nothing was written
to the game folder, and no bytes were copied to disk. The bytes remain
unexplained; nothing found shows sound, dialogue or a text-to-voice link beyond
the known clip-name list. Header-size/version pairing, entries in archives,
and whether a real install no longer reads as partial are not verified.

## CRAF SEAD reading (#270)

Issue #270 adds bounded, read-only discovery of raw and zlib-compressed SEAD
banks in CRAF archives. See the [container search](../../src/muteinous/plugins/video_games/formats/containers/craf.py),
[audio adapter](../../src/muteinous/plugins/video_games/formats/audio/craf.py),
[reading guide](../craf-reading.md), [synthetic builder](../../tests/support/craf.py),
[unit tests](../../tests/unit/plugins/video_games/formats/audio/test_craf_contract.py),
and [scan integration test](../../tests/integration/plugins/video_games/scanning/test_craf.py).
Synthetic tests cover raw and multi-chunk banks, ignored non-bank data,
incomplete and oversized banks, search-block boundaries, cancellation, and
scan/rescan/speech with stand-in models and decoder, including encrypted-bank
refusal while other banks succeed.

Implementation choices made by the agent session, not maintainer decisions:
every-offset search without an alignment assumption; byte position rather than
ordinal identity; silent rejection of uncompressed candidates failing the SEAD
structure check; a 100,000-bank cap; archive audio accounting by declared bank
bytes; no temporary-space estimate contribution; `.earc` fallback claiming;
and no reading CRAF nested in another archive. No architecture decision or
amendment was added or changed.

The implementing session reports a read-only listing on one Windows PC on
2026-12-29 using a local vgmstream r2168 copy accepted by the app's check.
Listing (excluding fingerprinting and decoding) covered 42,465 archives and
65.4 GiB in 284 seconds: 2,662 archives held 127,733 banks (541 uncompressed),
with 5.83 GiB of declared bank data, no listing problems, at most 3,847 banks
in an archive, and a largest bank of 22.2 MiB. Cache state was uncontrolled.
In a 1,236-archive, 1.44-GiB sound-folder subset, 38,388 banks matched a
separate probe. Its 84,131 materials passed the encryption check; the check was
not run on the other approximately 89,000 banks. A decode sample and a
two-archive scan/rescan/speech run are detailed in the [guide](../craf-reading.md).
The guide labels the projection of hours for a full scan as inference, not a
measurement.

Not verified: a full scan or speech job over the whole installation;
fingerprint time; cold-cache listing time; speech recognition with real models;
listening to decoded audio; encryption checking and decoding outside the
sound-folder subset; real `mabf` decoding from CRAF; other games, producers, or
CRAF versions; refusal of real encrypted or big-endian banks (none were seen);
real damaged archives; peak memory; temporary-space behavior on a full disk;
`muteinous diagnose` on real archives; and Linux/macOS behavior beyond CI.
The #266 survey's remark that CRAF was not checked refers to that survey.

## Empty SEAD placeholder sounds logged, not noted (#374)

Empty codec-0 SEAD placeholders remain unlisted and are not failures, but no
longer enter scan skipped notes or skipped totals; files and counts are logged
at DEBUG without configured application output. See the
[#374 amendment](decisions-amendments-december.md#amendment-2026-12-30-log-empty-sead-placeholder-sounds-at-debug-level-374),
[scan job](../../src/muteinous/plugins/video_games/scanning/job.py), and
[integration tests](../../tests/integration/plugins/video_games/scanning/test_craf.py).
Tests are synthetic only; this was not run on a real installation. No D-number
status changed.

## SEAD banks in cooked pak assets (#408)

The pak adapter probes `.uexp` entries only when a same-pak, same-stem
`.uasset` exists and SEAD is enabled. It recognizes `sabf`/`mabf` from structure:
the little-endian declaration at bank offset `0x0C` must equal the `.uexp`
length minus the bank offset and the four-byte cooked package tag. Identity is
`pak:<archive>::<path>.uexp::0/<n>`. A zero material count produces no sounds
and no listing problem. Synthetic scan/rescan tests cover a nonzero bank offset,
decoded metadata, structural non-matches, and empty banks. No architecture
decision or status changed.

The implementing session reports a read-only check of one installed game on
one Windows PC on 2026-12-29, using throwaway scripts that are not in the
repository. In one sound pak of 36,107 `.uexp` files, it found 1,503 banks
(1,129 `sabf`, 374 `mabf`), all little-endian, starting at most 4,087 bytes in
and ending exactly four bytes before the entry end. The banks contained 68,084
materials: 39,172 HCA with the encryption flag clear and 28,912 codec value 0,
each with no stream and no extradata (empty). Ninety `sabf` banks had no
materials. A sample of 600 `.uexp` files in a voice pak had 574 banks, all HCA.

The 16 KiB probe window, strict end position, same-pak `.uasset` sibling
requirement, and `.uexp` identity are implementation choices made by the agent
session, not the maintainer. Not verified: listening, speech recognition, other
games, or big-endian banks. See the following section for IoStore evidence.

A later full scan of the same game with the merged pak code (2026-12-30)
finished with 196,284 sounds (196,265 SEAD HCA and 19 Ogg Vorbis), 38,356 empty
sounds skipped, and no sound failures. Fourteen archive links pointing outside
the game folder were not followed; see [the report](https://github.com/heaje/muteinous/issues/408#issuecomment-8217595723).

## SEAD banks in IoStore assets (#408)

The IoStore adapter probes `.uasset` chunks when SEAD is enabled. The structural
recognition rule is documented in the [IoStore reading guide](../unreal-iostore-reading.md#sead-banks-in-cooked-assets-408).
Listing holds an embedded bank in an in-memory spool (8 MiB before spilling to
disk), as the pak adapter does. No architecture decision or status changed.
Synthetic tests cover scan/rescan with a bank past 16 KiB followed by other
data, a reference-only asset, and the temporary-space estimate.

The implementing session reports a read-only check of one installed game on
one Windows PC on 2026-12-30, using throwaway scripts not in the repository.
Among 719,452 `.uasset` chunks, a sample of 4,000 (half random, half with
sound-like paths) contained 1,901 banks (1,889 `sabf`, 12 `mabf`). All were
little-endian version 2, accepted by the SEAD parser, followed by 48 bytes, and
started 720 to 22,432 bytes in (median 848). Most had one material; the maximum
was 64.

On a fixed random sample of 6,000 `.uasset` chunks with warm file cache, listing
took 0.6 seconds before and 1.1 seconds after the change. It listed 1,218 banks
(95 MB of chunks) with no problems. Linear projections to all chunks are roughly
70 seconds before and 130 seconds after; these are estimates, not measurements.
From samples in eight containers, 96 banks were opened through the scan's
staged reading path with approved vgmstream: 119 sounds decoded, one empty
sound was skipped as usual, and 24 banks held more than one sound. One container
without a file-name index is not read.

The 64 KiB window, allowing trailing data without a required length, `.uasset`
scope, and identity are implementation choices made by the agent session, not
the maintainer. Not verified: a full scan of that game, listening, speech
recognition, cold-cache listing time, other games, or big-endian banks.

## FBQ archive reading (#260)

Issue #260 adds bounded, read-only FBQ archive reading for versions 2 and 3.
The content-first audio adapter passes supported entries, including Wwise
banks, to existing readers. The format has no magic number; `.fbq` is a suffix
fallback. Unsupported nested archives are refused. See the [reading
guide](../fbq-reading.md), [container reader](../../src/muteinous/plugins/video_games/formats/containers/fbq.py),
[audio adapter](../../src/muteinous/plugins/video_games/formats/audio/fbq.py),
[container tests](../../tests/unit/plugins/video_games/formats/containers/test_fbq_container.py),
[audio tests](../../tests/unit/plugins/video_games/formats/audio/test_fbq.py),
and [scan integration test](../../tests/integration/plugins/video_games/scanning/test_fbq.py).
Synthetic tests cover compression round trips, malformed data, nested refusal,
bank listing, stable scan/rescan identities, and speech-job integration with
stand-in models.

The implementing session reports read-only inspection of installed files, with
maintainer approval on 2026-12-29, on one Windows PC; results are aggregate
only. Across three installations, 70 archives (47 version 2, 23 version 3)
and 384,822 entries were observed. All archives were recognized by content and
satisfied the contiguity rule; the app listed 40,966 sounds without listing
problems. All 354,460 compressed entries decoded to their declared sizes
(215,090 version 2 LZF and 139,370 version 3 LZ4). The audio included Wwise
media under `.wem` and `.ogg` names and Wwise banks versions 56, 88, and 112.

A 362-sound sample decoded all 182 non-bank entries, including both compressed
entries. Of 180 bank sounds, 105 decoded and 75 were refused as truncated
audio; all 75 were marked prefetch media, which the app skips when incomplete.
One installation's scan produced 5,809 FBQ segments, 4,182 from banks, without
FBQ-file failures; rescan identities were identical. The reader listed 6,869
sounds there; the difference is inferred to be incomplete prefetch media
skipped by the scan. A content-recognition check read 78,906 installed files
before its time budget ran out and found no non-FBQ match.

Implementation choices made by the agent session, not maintainer decisions,
include the supported versions and compression flags, strict contiguity and
end-boundary rules, index and entry caps, expansion-ratio bounds, and size-limit
application, and the 1024-character entry-name limit. Synthetic tests cover
listing cancellation and the name limit. No architecture decision or amendment
was added or changed. The only maintainer approval was the read-only inspection
on 2026-12-29.

Not verified: speech recognition on real FBQ audio; listening to decoded
audio; scanning the other two installations; remaining installed files for
false recognition; other games or producers; versions other than 2 and 3;
real damaged or encrypted archives; the unidentified, unverified checksum;
peak memory; full-disk behavior; `muteinous diagnose` on real archives; and
Linux/macOS beyond CI.

## Headerless Opus packet reading (#271)

Issue #271, updated by #385, provides
bounded reading of headerless Opus clips and detected mono/stereo IMA ADPCM in
loose files recognized by the Opus reader. Recognition uses eight loose packets at offset zero or a
32-packet strict run at any head offset; confirmation requires a complete strict
clip at zero, two aligned complete clips in the first MiB, or one aligned clip
plus a separate varied eight-packet chain with its exact TOC. Otherwise-unclaimed
loose files at least 256 MiB also receive that confirmation when the head check
fails. Only strict, complete aligned clips are listed. Recognized files also
search uncovered gaps for ADPCM; both types count toward coverage. Later not-read
searches skip both. Recognized files report complete aligned variant clips,
varied single-frame chains of at least 32 packets, varied chains of at least
eight packets in a configuration used by a read clip, and complete aligned
clips of three to seven packets with an exact TOC byte used by a read
clip. Short clips whose TOC byte changes within the clip, or whose exact TOC
byte is not used by a read clip, remain unreported.
Packet-chain intervals are merged. Identical-packet runs are ignored. A
recognized file with less than half of its bytes covered by Opus clips, ADPCM
sounds and padding is also reported as a scan failure. Fragments under eight
packets that are not complete aligned short clips, single- and two-packet
clips, short clips with a changing TOC byte or an exact TOC not used by a read
clip, all-byte-identical runs, unaligned short clips, unknown
configurations under 32 packets, and invalid packet lengths remain unreported.
Identical-packet short clips are reported. Runs of eight or more identical
packets are ignored because repeated-value tables can resemble them. A repeated
packet can carry sound, so an identical-packet damaged run is a known limit,
not proof of silence.
`READER_REVISION` was raised to 7, so saved scans are not reused and unchanged
files are listed again. See the
[reading guide](../opus-packet-reading.md),
[reader](../../src/muteinous/plugins/video_games/formats/audio/opus_packets.py),
[synthetic packet builder](../../tests/support/opus_packets.py), [unit
tests](../../tests/unit/plugins/video_games/formats/audio/test_opus_packets.py),
and [scan integration tests](../../tests/integration/plugins/video_games/scanning/test_opus_packets.py).

On 64 MiB synthetic cases, 32-packet and eight-packet rules each had zero
false reports across 74 input families/configurations per read-TOC setting
(`0xF8` and `0xE8`). The exact-TOC short rule had two false reports at a
two-packet minimum, both for `0xE8`, and zero at three or four packets; three
was selected. The inputs covered seeded random bytes, an int16 table, and PCM
Gaussian noise at three channel counts, eight standard deviations, and three
DC offsets, with 256-byte silence gaps every 4 KiB. Full measurements are in
the [reading guide](../opus-packet-reading.md#synthetic-skipped-data-measurements).

Segment IDs for both formats are `opus-packets:<path>::<offset>`; Opus IDs are
unchanged. The data has no IDs, and offsets do not depend on discovery order. A
rebuilt file that moves clips changes their IDs. Decoding uses PyAV at 48 kHz
to float32. The TOC stereo bit selects
one or two output channels, but it is not a declared channel layout. Multistream
surround packets cannot be identified reliably from the packet data. The
original source rate, pre-skip, and end padding are not stored. The scan job,
speech-analysis job, and `muteinous diagnose` use the reader; no app screen does.

The maintainer decided in chat on 2026-12-29 to read detected ADPCM sounds.
Their boundary rule, thresholds, assumed 44.1 kHz rate, byte-offset IDs and
reuse of scan reports are implementation choices. The Opus recognition rules
and limits, offset identity, channel rule, coverage calculation and message
wording are also implementation choices. The displayed percentage is rounded
down to a whole number and remains at least 50% when reported. The 256 MiB
floor and ignoring identical-packet runs are implementation choices. The
below-half failure is decided in the [#385 amendment](decisions-amendments-december.md#amendment-2026-12-29-report-a-voice-file-mostly-not-turned-into-clips-385).
No real files were inspected for the 2026-12-31 change. The only maintainer
approval for earlier real-file inspection was on 2026-12-29, for installed
games on one PC, read-only.
No D-number changed. D13 and D28 are touched for segment identity; no decision
rows changed.

**ADPCM evidence (2026-12-29).**

On one Windows PC, Opus offsets and sizes matched the prior listing in all
seven inspected files. ADPCM coverage rose to 96.4–96.9% in language files,
99.2% in the 926 MB file and 29.1% in the 1.55 GB file, which remains mostly
unread; all 4,197 sounds in the 926 MB file decoded without error. The bounded
speech check had zero failures. A later read-only check of the source index gave
44.1 kHz for every ADPCM entry in these files; the rate remains an assumption
elsewhere. Detailed coverage, index comparison, timing,
false-detection and speech counts, plus remaining limits, are in the
[Opus/ADPCM reading evidence](../opus-packet-reading.md#adpcm-integration-evidence).

**Earlier Opus-only measurements (superseded for coverage).**

Aggregate read-only evidence was measured by the coordinating agent on one
Windows PC on 2026-12-29. A prototype checked every byte offset in the other
data of five language files and two larger related files (about 2.3 GB). It
reported no strict run of 32 or more: 19 was the longest in language files and
31 the maximum elsewhere. That result was wrong for one larger file, where the
main reader reported 35 identical two-byte packets in a small-integer table;
the finished code ignores that identical-packet run. No complete multi-frame
or changing-TOC clip lay wholly in unread data.

The finished reader listed all seven related files. The five language files
had 14,279 to 14,615 clips each and no problem. The two larger files had 9,130
clips (86% not turned into clips) and 5,537 clips (95% not turned into clips);
each had only the mostly-unread failure. Listing took about 3 seconds per
language file, 19 seconds for one larger file, and 38 seconds for the other.
Clips and their padding covered 95.0% to 95.6% of the five language files and 4.1% and 13.7% of the two larger files; no measured file lay between 14% and 95%.
Because they have a report, the two larger files are listed again on every
rescan.

On 2,855 installed files of at least 32 MiB, the coordinating agent's
read-only confirmation-function measurement on main (not the finished code)
found 1,534 unclaimed by any format. Confirmation claimed exactly one: the
related file with 9,130 clips. Median time was 8.5 ms per file and maximum 11
ms. Unclaimed-file counts and total time were 378 at least 256 MiB (3.2 s), 669
at least 128 MiB (5.6 s), and 176 at least 512 MiB (1.5 s). The finished
reader's enumeration of the one game folder holding the seven files (4,823
files, 135 at least 256 MiB, warm cache, two runs each) took 2.5–2.6 seconds
without deeper confirmation and 3.2 seconds with it; it added exactly one
selection and removed none. Both measurements were read-only on one Windows
PC; cache state for the earlier confirmation measurement was uncontrolled.

A sample of 600 clips from three files decoded without error to the exact
frame count implied by their packets. A scan job over one language file
produced 14,615 segments and 6.8 hours of audio, with no failures. Median
duration was 1.5 seconds, with a range of 0.17 to 5.46 seconds. The scan took
56 seconds and reached a process peak working set of 65 MiB. A rescan returned
identical IDs and reopened no clip.
A repeat after the later selection changes gave the same segment count with no
failures (54 s, 64 MiB).

Speech recognition, run locally on the same PC with the app's CPU recognizer and
aligner models: of a random sample of 300 of the 14,615 clips from one language
file, decoded by this reader, 291 returned words and 9 returned none; of the
225 clips at least 1 s long, 217 returned words; 201 returned three or more
words (median 4). None failed. Of the 7 stereo-flagged clips, 1 returned words.
Transcripts were not read or saved, so their accuracy is not known. This called
the analysis step directly, not the speech-analysis job.

In 572 sampled clips of at least 0.5 seconds, the first and last 20 ms were
below one tenth of the clip's RMS level in 95% and 98% of clips, respectively.
A window from the middle met that threshold in 16%. This supports the split
points; it does not prove that each clip is one utterance.

False recognition, measured with this reader on the same PC: the head check ran
on all 235,128 files of the installed Steam games other than the eight related
sound files. The first version of the head check examined eight packets only.
With that version, 24 files began with four conforming packets and one with
eight; the one unrelated 368-byte file passed the check and listed no clips.
Selection now also requires the complete first clip, so it accepts a subset of
what that version accepted; only the files that had passed were checked again:
the 368-byte file is no longer selected, and the seven related files that
passed still are. The clip rule was also applied at every aligned offset of a
random sample of 3.0 GiB from 2,065 of those files (25.5 million offsets): no
clip was found. 617 offsets had at least eight conforming packets and were
refused only by the ending rules. This covers one PC's games and a small sample
of their bytes.

A prototype of the revised recognition rule was run over all 235,136 installed
files: 522 passed the any-offset head check, no unrelated file had even one
later clip in the first MiB, and the same seven related files were claimed. The
implemented reader has not had that full run: its run was interrupted after the
first of two drives (claiming nothing there). It was later run, read-only, on
one of the five language files only: the file was recognized, 14,615 clips were
listed (the same count as before), no problem was reported, and listing took
2.6 s. It has not been run on the other related files. On a sample of 3,508
installed files the head check took about 0.064 ms per file, against 0.0002 ms
before this change; 34 passed it and none was then claimed. Cold-cache read time
was not measured.

Not verified: listening to decoded audio; a scan of the whole installation; a
speech job on real files; `muteinous diagnose` on real files; transcript
accuracy; other games, producers, frame sizes, or modes; peak memory near the
limits; damaged real files; and Linux/macOS beyond CI.

## Unreal Engine 3 packages and chained Wwise streams (#255)

2026-12-31 modified-engine update (#436): the
[package reader](../../src/muteinous/plugins/video_games/formats/audio/upk.py),
[container reader](../../src/muteinous/plugins/video_games/formats/containers/upk.py),
[package tests](../../tests/unit/plugins/video_games/formats/test_upk.py),
[audio tests](../../tests/integration/plugins/video_games/scanning/test_upk.py),
and [guide](../unreal-package-reading.md) document structural modified-layout
recognition, embedded Wwise and ISACT bank listing, bank references, Oodle via
the existing optional package, and conservative writer refusal. Synthetic tests
cover header variants, Oodle with a stand-in module, damage, banks, references,
writer refusal, scan/rescan, and speech-analysis integration. On one Windows
PC, samples from one modified-engine installation listed 609 packages with no
refusals; sampled bank media and a standard-engine comparison are summarized in
the guide. Real embedded-bank decoding, full modified-installation scanning and
speech analysis, complete reference resolution, listening, and Linux/macOS
real-data behavior are not verified. These are implementation choices, not a
new maintainer decision or amendment.

2026-12-30 reporting update (#411): [package reader](../../src/muteinous/plugins/video_games/formats/containers/upk.py),
[synthetic tests](../../tests/unit/plugins/video_games/formats/test_upk.py), [guide](../unreal-package-reading.md)
and [amendment](decisions-amendments-december.md#amendment-2026-12-30-report-a-cut-off-modified-engine-unreal-package-as-damaged-411)
record cut-off reporting. Committed tests are synthetic. A read-only check on 2026-12-30
(one Windows PC, counts only): 609 evenly spaced packages of 19,478 from one modified-engine
installation were unsupported both before and after. On 80 packages from two installations
the reader handles, whole-file results were identical before and after; of 399 cuts of those
packages made in memory, 353 were reported cut off and 46 unsupported. Not verified: a
really damaged or truncated file from disk, a full scan, or the other modified-engine
packages.

Issue #255 adds read-only UE3 package audio for supported `SoundNodeWave` PC
Ogg Vorbis exports, and listing of concatenated Wwise RIFF/WAVE streams as
separate sounds. See the [UE3 package reader](../../src/muteinous/plugins/video_games/formats/audio/upk.py),
[package tables](../../src/muteinous/plugins/video_games/formats/containers/upk.py),
[LZO decoder](../../src/muteinous/plugins/video_games/formats/containers/lzo.py),
[Wwise chain reader](../../src/muteinous/plugins/video_games/formats/audio/wwise_chain.py),
[UE3 guide](../unreal-package-reading.md), and [Wwise guide](../wwise-reading.md).
Synthetic tests cover package parsing, uncompressed/zlib/LZO package access,
sound listing and reading, duplicate and invalid packages, chain boundary and
padding behavior, content recognition, scan/rescan, and speech analysis.

UE3 package versions 491–900 are accepted. The reader supports uncompressed,
zlib, and LZO chunk compression; it refuses fully compressed packages, LZX and
unknown compression, big-endian data, unsupported PC bulk data, and structural
layouts it cannot parse. Package `.upk` and `.pcc` suffixes are claims; other
suffixes can match by package content. Audio stored in another file is not
followed; the current reader reports one per-package unsupported problem with a
count. For this change, a package whose sounds keep audio elsewhere continues
to report that unsupported failure. The maintainer's decision, given in chat
on 2026-12-29 and relayed by the supervising session as “Merge now, add the
check next,” is to retain this behavior here. A post-scan check is follow-up
work on issue #255: it will report only referenced sounds not actually listed
from another package. That check is not implemented here.

Names, imports, and exports are each limited to 500,000 entries; decoded name
text to 16 Mi characters; compressed block entries to 65,536; sound identities
to 1,024 characters; and sound or unclassifiable exports to 65,536. Exceeding
either sound limit refuses the whole package.
Package audio identity is `upk:<package path>::<export path>`. Chained Wwise
identity is `wwise-chain:<path>::<0-based stream number>`; a one-stream file
retains ordinary WEM identity. A malformed or non-filling chain is refused as
a whole. Chained streams are refused in a context requiring one sound rather
than silently treated as their first stream.

Maintainer decisions, shared in chat and relayed by the supervising session on
2026-12-29: keep the project's own LZO decompressor rather than use a library;
keep numbered identities for chained-stream (`.afc`) clips.

Implementation choices made by the implementing AI agent, not decisions made
by the maintainer: the UE3 layout approach, based on general format knowledge
checked against installed files (no code copied from other projects); not
following references to sounds stored in another file; the UE3 export-path
identity; and refusal of chained streams in contexts requiring one sound.

Observed read-only aggregate data on one Windows machine (2026-12-29): across
five installations, 26,638 files had `.upk`, `.pcc`, `.u`, or `.umap` suffixes
and listing took 218 seconds. Three installations had version 832 packages
with no `SoundNodeWave` exports; 40 fully compressed packages were refused.
One version 594 installation had 3,272 packages listed and 159,437 sounds
listed from 1,268 packages. The reader reported 145,276 references to audio in
another file as unsupported across 716 packages. There were no per-sound errors;
400 randomly sampled sounds decoded to completion. A separate earlier
export count was 304,714, one more than the count after excluding a default
object. In that version 594 installation, all 145,276 references to audio in
another file (3,947 distinct sounds) had an inline copy, listed by this reader,
in the package named by the reference's outermost outer; none were missing.
This is evidence from one installation only: the reader does not follow
references and still reports them per package, so such audio may be unread in
another installation. In a modified-engine installation, all 19,478 version
684/685 packages were refused: 16,259 as unsupported and 3,219 as malformed.
Modified-engine layouts are not supported and may be reported as either
unsupported or malformed. Following references to audio stored in another
package, the post-scan check to report only referenced sounds not actually
listed from another package, and support for modified-engine layouts remain
Issue #255 work. The post-scan check is follow-up work and is not implemented
here.

On one installation, 10,620 `.afc` files listed as 450,782 sounds: 9,953
chains and 667 single-stream files. Two hundred randomly sampled chain sounds
decoded as Wwise Vorbis using pinned vgmstream r2168. Counts are observations,
not compatibility qualification.

Not verified: real zlib-compressed packages; real packages with sounds outside
version 594 (version 832 observations had no `SoundNodeWave`); standard
ByteProperty layout for version 633 and later on real data; full scan jobs or
speech analysis on a real installation; Linux real-data behavior; perceived
audio quality; peak memory; or full-scan duration.

**Later reporting changes (2026-12-30).** The statement above that modified-engine
packages may be reported as either unsupported or malformed, and the 16,259/3,219
split, describe the reader on 2026-12-29.
[#411](https://github.com/heaje/muteinous/issues/411) / [PR
#415](https://github.com/heaje/muteinous/pull/415) then reported every unreadable
package with a nonzero licensee version as unsupported (the PR reports that all 609
sampled packages of the 19,478, including 118 previously reported malformed, were
unsupported after it), and [PR #432](https://github.com/heaje/muteinous/pull/432) made
clearly cut-off packages malformed again (see the reporting update at the top of this
section). The current rule is in the [package guide](../unreal-package-reading.md).

## Saved results on Linux and macOS (#473)

Saved results, saved originals, and the installation manifest now share a
platform-specific local-volume rule. Synthetic tests in
[platform unit tests](../../tests/unit/infrastructure/platform/) cover the
volume checks; portability CI exercises the Linux ext4 and macOS APFS hosted
runners. The Linux portability job remounts the hosted runner's root with
barriers on, because the runner image turns them off and the check refuses
that. macOS installer file and folder flushes fail rather than falling back
to weaker flushes, and the app folder's parent is flushed. Portability CI
results are recorded on the PR.

Not verified: behavior on a real Linux or macOS computer, removable, network,
or LUKS disk, power loss, or a real installation. The saved-results guarantee
still excludes power-loss durability (D125); results are rehashed before reuse.
Extended attributes and resource forks remain outside the integrity guarantee.

2026-12-31 (#473): this adds volume-boundary evidence for [D01](decision-coverage-native-boundaries.md#d01), [D19](decision-coverage-native-boundaries.md#d19), [D108](decision-coverage-storage.md#d108), [D109](decision-coverage-storage.md#d109), and portability-job coverage for [D165](decision-coverage-governance.md#d165).

## Shared archive verification (#440)

Container-backed segment opens can share one verification block. The first
source use is fully fingerprinted against scan evidence; later uses check
metadata and consumed bytes against block-local digests, and sources used more
than once are fully checked again at successful block close. Listings are
shared within the block, with at most one unused temporary-data listing kept;
compressed BIF sounds are read from their decompressed copy. Failed or
interrupted preview runs remove files written during that run, while a killed
process can leave files unchecked. This is not an atomic snapshot: same-size,
same-mtime changes to unread bytes in a source used at least twice can be
noticed only at close, and an undone change is not detected. For a single-use
source, such a change is not detected, as before.

Synthetic [original-provider unit tests](../../tests/unit/plugins/video_games/test_originals.py)
cover loose-source verification and scratch cleanup, shared listing reuse and
release, metadata changes, changed consumed bytes, changed unused bytes found
at close for a repeated source, and compressed-BIF listing release. Synthetic
[preview-writer unit tests](../../tests/unit/cli/test_filtering_report.py)
cover refusal of partial output, cleanup after a final source-check failure or
interruption, and preservation of existing files. Existing
[speech integration tests](../../tests/integration/plugins/video_games/scanning/test_speech.py)
cover stale-source outcomes after container range, block-boundary, and header
changes, alongside successful speech processing.

Not verified: real installations, native Linux/macOS behavior outside CI, or
real-world speed. This evidence does not establish an atomic source snapshot or
detect an unread-byte change in a repeated source that is reverted before block
close.

**ZIP archive writing (#467, 2026-12-31).**

The prepare step can censor supported audio stored directly in ZIP archives
using the existing loose-file writers. The archive is rebuilt with changed
entries replaced; unchanged entry bytes and archive ordering, methods, names,
and metadata are retained. The staged archive is re-read and checked before the
shared installer replaces the original, which is saved for byte-for-byte
restore. Unsupported archive structures refuse preparation. No ZIP mod route
was invented because no engine file establishes that added ZIP files are
loaded.

Synthetic evidence is in the [ZIP writer tests](../../tests/unit/plugins/video_games/formats/containers/test_zip_writer.py)
and [prepare ZIP integration tests](../../tests/integration/workflow/test_prepare_zip.py).
Memory is streamed in chunks with only the central directory held; preparation
requires twice the archive size plus room for changed entries, and large
archives are rewritten and read more than once. Later stored-entry alignment is
not preserved after an earlier entry changes size.

No real game archive was used, and no game has been confirmed to accept a
rebuilt archive. Apply still asks for experimental confirmation; a game that
checks archive checksums may reject it. Real-game acceptance and performance on
large archives remain unverified.

**Decoder failures are reported as unsupported (#444, 2026-12-31).**

Only app-detected invalid structure is reported as damaged; decoder refusal,
failure, or mismatching output is unsupported because it alone does not prove
damage. The category is the maintainer's decision ([2027-01-01 #444 amendment](decisions-amendments-december.md#amendment-2027-01-01-report-audio-decoder-failures-as-unsupported-444));
the other classification details are implementation choices, not maintainer
decisions. It adds no scan category; D132 still applies. Evidence is synthetic
tests only: [decoder failure tests](../../tests/unit/plugins/video_games/formats/audio/test_decoder_limits.py),
[ACM fallback test](../../tests/unit/plugins/video_games/formats/audio/test_acm.py),
and [scan failure mapping test](../../tests/integration/plugins/video_games/scanning/test_scan_decoder_limits.py).
The rule also covers decoded output that disagrees with what the file declares
(frame, sample, channel counts, or sample format), such as a lowered Ogg final
granule or a short ACM stream seen only while decoding, previously reported as
damaged; a failure while vgmstream counts sounds in a bank is included.
The reader revision was raised to 10, so saved scans and speech from an earlier
revision are not reused and failures get the new label on the next scan.
Not verified with real game files or a real vgmstream binary; no healthy real
file reported this way has been confirmed. A genuinely damaged payload noticed
only by the decoder is now reported as unsupported rather than damaged. Writers
are unchanged.
