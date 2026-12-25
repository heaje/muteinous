# Oodle-compatible decompression investigation (#65)

**Status: research only. No decoder or package is adopted by #65.** E1, E2, E3,
E4, E5 and E6 were authorized and run. The maintainer authorized E3 although E2
had not cleanly met “bad input is refused”: corrupted input can produce wrong
output silently. This retained evidence informs [#253](https://github.com/heaje/muteinous/issues/253);
it does not change that issue's implementation contract.

## Findings at a glance

| Experiment | Result |
| --- | --- |
| E1 — read-only index survey | 48 installs surveyed; 14 had pak and 8 had IoStore. Oodle appeared in 23,155 PAK entries and 991,508 IoStore chunks; all 12,306 Oodle audio entries were in PAK, with none in IoStore. |
| E2 — pyooz 0.0.8 on public vectors | All 12 standard Silesia vectors per codec matched for Kraken, Mermaid, Selkie, Leviathan, LZNA and BitKnit. None of five extras matched. Malformed data often produced wrong output or crashed. |
| E4 — Rust candidates on public vectors | `lztans` matched standard vectors for Kraken, Mermaid, Selkie and Leviathan, but not LZNA, BitKnit or LZB16; it matched two of five extras. `oozextract` matched all six standard codecs and all five extras, including LZB16; corrupted inputs sometimes produced wrong output or panicked. |
| E3 — installed IoStore sample | On a capped sample, all three decoders matched hashes on all 2,560 sampled Oodle chunks; all outputs were byte-identical. E1 found no audio-suffix IoStore chunk among the 1,027,034 with paths; 15,262 chunks without paths cannot be classified. PAK-stored entries were not decompressed in E3. |
| E5 — replacement compression | Offline writer/reader fidelity and stored-pack byte comparison; see [E5](#e5--replacement-compression-without-oodle) and [`results/e5.json`](results/e5.json). No engine or loader acceptance test. |
| E6 — installed PAK Oodle entries | All 23,155 Oodle entries fit the cap and had stored-byte SHA-1 matches; each decoder returned the declared length and outputs were byte-identical. Audio signatures matched for 11,543 `.wem` and 763 `.bnk` entries. This is weaker than E3: there is no output hash, and length, cross-decoder identity, and signatures do not prove decoded bytes are correct. |

“Wrong” below means a decoder returned data different from the expected bytes
without reporting an error. A “prefix” is a proper prefix of expected output
when the requested output length was too small. Crashes and panics are not
errors/refusals. Counts are outcome counts over test cases, not unique input
files. Four truncation shapes and two random/zlib inputs were tried per vector;
200 seeded mutations were tried for each Dickens vector only.

## E1 — installed archive index survey

The survey read headers and indexes only. It did not decode or decrypt archive
payloads, retain install names, or inspect contents outside index metadata.
It counted 48 discovered installs; 14 had pak and 8 had utoc containers.
Parsed versions: pak 3: 12, 4: 29, 5: 11, 6: 484, 7: 1, 11: 89; utoc 2: 51,
5: 12, 8: 29. 512 pak indexes were encrypted. The version totals are container
counts, not install counts.

| Method | Installs | Entries | Chunks | Blocks | Uncompressed bytes | Audio entries | Package entries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| none | 13 | 294,342 | 50,788 | 157,982 | 7,177,532,525 | 185,265 | 91,125 |
| Oodle | 8 | 23,155 | 991,508 | 9,109,114 | 549,021,777,805 | 12,306 | 966,263 |
| zlib | 3 | 322,109 | 0 | 1,792,232 | 100,142,814,428 | 0 | 9,888 |
| gzip, lz4, zstd, other | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

By container kind, E1 counted 197,571 total audio entries in PAK and zero in
IoStore, and 65,465 package entries in PAK and 1,001,811 in IoStore. The
12,306 Oodle audio entries were in PAK; E1 found zero audio entries in
IoStore. Of 1,042,296 IoStore chunks, 1,027,034 had paths and 15,262 did not.
These are a point-in-time snapshot of the test machine's installs on
2026-12-25, not a representative claim about all installations. Totals can
change as installs change. This revision also corrects the parser's omission
of encoded single-block PAK v10/v11 entries from block and uncompressed-byte
aggregates. Encrypted indexes limit what could be counted.

## E2 — pyooz public-data test

pyooz 0.0.8 was run out-of-process against vectors fetched from the pinned
public corpus. Valid counts give standard vectors first and all vectors second.
All malformed columns include all vectors for that codec; Kraken therefore
includes its three extras, while other rows have no extras. LZB16 is shown
separately because it has two extra vectors and no standard Silesia vector.

| Codec (standard; all valid matches) | Truncated refused | Too-small: error / prefix / wrong | Too-large: error / wrong / crash | Mutations: error / wrong / crash |
| --- | ---: | ---: | ---: | ---: |
| BitKnit (12/12; 12/12) | 48/48 | 0 / 5 / 7 | 23 / 3 / 10 | 79 / 57 / 64 |
| Kraken (12/12; 12/15) | 60/60 | 15 / 0 / 0 | 45 / 0 / 0 | 71 / 128 / 0 |
| Leviathan (12/12; 12/12) | 48/48 | 8 / 4 / 0 | 21 / 15 / 0 | 76 / 124 / 0 |
| LZNA (12/12; 12/12) | 48/48 | 5 / 3 / 4 | 20 / 3 / 13 | 69 / 30 / 101 |
| Mermaid (12/12; 12/12) | 48/48 | 0 / 12 / 0 | 24 / 12 / 0 | 28 / 172 / 0 |
| Selkie (12/12; 12/12) | 48/48 | 0 / 12 / 0 | 14 / 12 / 10 | 6 / 194 / 0 |
| LZB16 (n/a; 0/2) | 8/8 | 2 / 0 / 0 | 6 / 0 / 0 | 0 / 0 / 0 |

For Kraken, all malformed columns total over 15 vectors (12 standard plus
three extras); pyooz decoded 12/15 correctly. Extras were `kraken-restart`,
`kraken-restart-history`, `single-symbol-huffman`, `lzb16-mixed`, and
`lzb16-short`; pyooz matched 0/5. Crashes included 74 access-violation
exits for BitKnit mutations/length probes, 114 for LZNA, and 10 for Selkie
length probes. With identical seeded inputs, pyooz's error/crash split differed
between runs (BitKnit mutations 76/57/67, then 79/57/64); which corrupted
inputs crash is not deterministic, consistent with out-of-bounds access
depending on memory state. One child is reused across bad cases until it dies,
so earlier cases can affect later ones. These counts are one run's observation.
All tested negative/oversize requests were refused by both
parent and worker. Mid-decode cancellation killed the child and a replacement
child decoded successfully. The one-second deadline was demonstrated with an
intentionally stalled protocol stub, not a naturally slow decoder; the stalled
child was killed and a replacement decoder child decoded successfully.

## E4 — Rust decoder comparison

Same Windows/public-vector harness and outcome definitions as E2. Valid cells
show standard matches, then all-vector matches. Malformed counts include
extras; Kraken therefore has 15 vectors, each other codec row has 12, and
LZB16 has two extras only.

| Decoder / codec | Valid (standard; all) | Truncated errors | Too-small: error / prefix / wrong | Too-large: error / wrong / panic | Mutation: error / wrong / panic |
| --- | ---: | ---: | ---: | ---: | ---: |
| oozextract BitKnit | 12/12; 12/12 | 48 | 2 / 3 / 7 | 33 / 3 / 0 | 19 / 57 / 124 |
| oozextract Kraken | 12/12; 15/15 | 60 | 15 / 0 / 0 | 45 / 0 / 0 | 65 / 128 / 6 |
| oozextract Leviathan | 12/12; 12/12 | 48 | 8 / 4 / 0 | 21 / 15 / 0 | 64 / 123 / 13 |
| oozextract LZNA | 12/12; 12/12 | 48 | 5 / 3 / 4 | 33 / 3 / 0 | 42 / 30 / 128 |
| oozextract Mermaid | 12/12; 12/12 | 48 | 0 / 12 / 0 | 22 / 12 / 2 | 19 / 156 / 25 |
| oozextract Selkie | 12/12; 12/12 | 48 | 0 / 12 / 0 | 22 / 12 / 2 | 12 / 174 / 14 |
| oozextract LZB16 | n/a; 2/2 | 8 | 2 / 0 / 0 | 6 / 0 / 0 | 0 / 0 / 0 |
| lztans BitKnit | 0/12; 0/12 | 48 | 12 / 0 / 0 | 36 / 0 / 0 | 200 / 0 / 0 |
| lztans Kraken | 12/12; 14/15 | 60 | 15 / 0 / 0 | 45 / 0 / 0 | 71 / 128 / 0 |
| lztans Leviathan | 12/12; 12/12 | 48 | 12 / 0 / 0 | 36 / 0 / 0 | 130 / 70 / 0 |
| lztans LZNA | 0/12; 0/12 | 48 | 12 / 0 / 0 | 36 / 0 / 0 | 200 / 0 / 0 |
| lztans Mermaid | 12/12; 12/12 | 48 | 12 / 0 / 0 | 36 / 0 / 0 | 57 / 143 / 0 |
| lztans Selkie | 12/12; 12/12 | 48 | 12 / 0 / 0 | 36 / 0 / 0 | 50 / 150 / 0 |
| lztans LZB16 | n/a; 0/2 | 8 | 2 / 0 / 0 | 6 / 0 / 0 | 0 / 0 / 0 |

Each decoder refused all random/zlib cases (24 per standard codec; 4 for
LZB16). Among the five extras, pyooz matched 0/5; `oozextract` matched 5/5;
`lztans` matched the two Kraken restart vectors and failed the Huffman and
both LZB16 vectors (2/5 total). `lztans` had no
crash or panic outcome in this run, but Kraken, Leviathan, Mermaid and Selkie
mutations returned wrong data in 128, 70, 143 and 150 cases respectively.
Neither decoder's result establishes malformed-input safety. The E4
[`results/e4.json`](results/e4.json) records each decoder, including the
additional test vectors, and throughput/memory metrics.

### Throughput and peak working set

Throughput is the child's decode-time timer for valid vectors, with 10
repetitions per successfully decoded vector; the table reports the recorded
mean per codec in decimal MB/s. Peak working set is the codec-total maximum in
bytes, including bad-input exercise. Environment: Windows 11
(`Windows-11-10.0.26300-SP0`), 24 logical CPUs, Python 3.14.11; E4 used rustc
and cargo 1.101.0 with the GNU Windows toolchain. Kraken totals include three
extras and LZB16 totals include two extras; those extra vectors do not have
throughput values in some candidates because decoding failed.

| Codec | pyooz MB/s | pyooz peak bytes | oozextract MB/s | oozextract peak bytes | lztans MB/s | lztans peak bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BitKnit | 593.327 | 181,481,472 | 463.600 | 71,159,808 | n/a | 19,034,112 |
| Kraken | 1,285.710 | 130,441,216 | 1,221.481 | 71,249,920 | 2,971.705 | 70,770,688 |
| Leviathan | 1,045.956 | 180,989,952 | 772.685 | 70,766,592 | 650.536 | 71,696,384 |
| LZNA | 330.453 | 180,748,288 | 335.229 | 70,111,232 | n/a | 18,022,400 |
| Mermaid | 2,150.285 | 183,853,056 | 999.081 | 73,404,416 | 774.148 | 72,560,640 |
| Selkie | 2,905.434 | 185,712,640 | 1,150.706 | 75,358,208 | 978.921 | 74,407,936 |
| LZB16 | n/a | 14,422,016 | 394.602 | 6,197,248 | n/a | 5,361,664 |

These are harness measurements, not comparative product benchmarks: wrappers,
native implementations, child startup, memory measurement and codecs differ.
See the raw per-vector timing and memory fields in E2/E4.

## Candidate and packaging assessment

| Candidate | Licence and provenance | Safety evidence / coverage | Packaging and maintenance |
| --- | --- | --- | --- |
| pyooz 0.0.8 | GPL-3.0-or-later; last release 2023-01. Its sdist matches `zao/pyooz@f27d04f6d9000654b79eb07a251a98e02a7136e3`, `zao/ooz@2480701c664d33efa6c0165ff214cb44b991199f` and unmodified SIMDe `dd0b662fd8cf4b1617dbbb4d08aa053e512b08e4`. No build attestation; some source files have no licence header. Upstream says it is not fuzz safe. | Covers Kraken, Mermaid, Selkie, Leviathan, LZNA and BitKnit in observed valid vectors; E2 showed access-violation crashes and silent wrong output. | Python package and Windows wheel exist (cp38-abi3, win_amd64). A helper process isolates crashes but adds IPC, process lifecycle and per-platform distribution work. |
| oozextract 0.5.8 | Crate SHA-256 `df732fee7a2c1896251517570b2504b4724069397ef83bbf019652b8851e0e53`; commit `f78768845bde41a7c528815e57660d5c5ceec369`. Labelled MIT, but it ports GPL-3.0+ ooz; author declined relicensing ([issue #8](https://github.com/lvlvllvlvllvlvl/oozextract/issues/8)), so treat as GPL. | Covers the six codecs in these vectors, but panics occurred on malformed inputs; source has two lines with `unsafe`. | Rust crate, not a Python package. Muteinous would need a binding and platform wheels. |
| lztans 0.1.1 | Crate SHA-256 `4bad6ebd0a522f78e2889049a78d31ec62cd646a37524215fa00ea548b20bed0`; commit `18939f7b643b6909adf2940f3fa187deb9edbfe2`; MIT OR Apache-2.0. README describes it as written from a prose spec without reading other decoders, using a reference decoder as a black box. That account is unverifiable; patents/trademarks are not addressed. Very new, about two months old, AI-written and single-author. | `#![forbid(unsafe_code)]`; no crash or panic observed. Standard vectors matched Kraken, Mermaid, Selkie and Leviathan, not LZNA or BitKnit. Silent wrong outputs on mutations remain a concern. No LZNA/BitKnit or checksummed blocks. | No Python package; Muteinous would need its own binding and per-platform wheels. |

An independent GPL `ooz` executable could be integrated as a separate tool only
after the D168–D171 evidence, acquisition, wrapper, licensing and adoption
gates are met. It was not built or run here. pyooz compiles the same decoder
sources (`kraken.cpp`, `bitknit.cpp`, `lzna.cpp`), so E2 is the closest
available behavioral evidence, not proof of an independent executable's
behavior. Muteinous would need to build and distribute the executable per
supported platform; compressor sources must be excluded because upstream marks
them not GPL.

Shipping or installing pyooz conveys GPL-3.0-or-later obligations, including
the license and corresponding source. The combined application is already
accepted as GPL v3 for PyAV, but this does not itself approve pyooz; even an
in-process import needs maintainer approval. lztans requires MIT/Apache license
notices and an in-house wheel build. No decoder downloads at runtime are
proposed. These are acquisition/distribution obligations, not legal advice.

Before execution, a targeted dependency/code review found nothing malicious;
this was not a proof. Nine small terminal-colour crates pulled through
`test-log` were checked by pattern search and reading unsafe/FFI portions.
Neither the Rust toolchain nor its prebuilt `windows_x86_64_gnu` import library
was source-reviewed.

Alternatives rejected without running:

- `trumank/repak` CLI and `retoc`: `oodle_loader` can download Epic's DLL
  indirectly. The pinned repak library's Cargo.toml makes its `oodle` feature
  optional and it is not a default feature; if the library were ever used,
  keep `oodle` disabled and inspect the resolved dependency graph to verify
  `oodle_loader` is absent. retoc's build enables the loader path. This
  prevents unauthorized indirect acquisition; it does not approve those
  integrations.
- `ymelois/oodle-rs`: development setup fetches Epic Oodle source from an
  unofficial mirror.
- Game-provided `oo2core` DLLs: no established right for Muteinous to use them;
  Unreal Engine EULA section 4 is relevant (not legal advice).
- Oodle compression: no usable compressor; `zao/ooz` compressor files are
  marked not GPL and educational-use-only.

## E3 — installed IoStore data

The maintainer authorized E3 even though E2 had not cleanly met “bad input is
refused”: corrupted input can produce wrong output silently. E3 read installed
IoStore `.utoc`/`.ucas` data and wrote only aggregate results to
[`results/e3.json`](results/e3.json). It did not use proprietary decoder
binaries, download DLLs, or run a loader.

Sampling used seed 58,213. Per container, the harness randomly sampled without
replacement at most 100 Oodle chunks and separately at most 100 audio-suffix
Oodle chunks, plus at most 100 uncompressed control chunks. The block-format
census used reservoir sampling. It then sampled across the
8 IoStore installs subject to a 64 MiB maximum chunk size, a 1,250,000,000-byte
per-install budget, and a 10,000,000,000-byte global budget. The 92 containers
contained 1,042,296 chunks, including 991,508 Oodle chunks and 9,045,303
Oodle blocks; this was a capped sample, not a test of all 991,508 chunks.
The selected sample was 2,560 Oodle chunks plus 1,678 uncompressed controls;
2,877,806,476 bytes were budgeted. The run skipped 4,188 other Oodle chunks
for the per-install cap and 23 for size, and skipped 388 controls for the cap.

Of 92 readable containers, 84 had a readable directory index. Across those
containers, 1,027,034 chunks had a directory path and 15,262 had none. Among
chunks with a path, none had an audio suffix; the chunks without paths cannot
be classified by suffix.

For each selected chunk, the harness reads the covering blocks, decodes the
blocks, and reconstructs the chunk with its offset within the first block and
the chunk's declared length. It ran pyooz, `oozextract`, and `lztans` on each
Oodle block. The uncompressed chunks were controls: all three outputs were
checked against the chunk meta hash to choose the hash algorithm for that
toc version. The selected algorithm was SHA-1 for toc v2, and BLAKE3 for toc
v5 and v8; comparisons use the first 20 bytes. For v2, the SHA-1 algorithm
rests on one uncompressed control chunk and is corroborated by all 845 sampled
v2 Oodle chunks matching it. The v5/v8 controls numbered 606 and 1,071.

| Decoder | v2 Oodle chunks | v5 Oodle chunks | v8 Oodle chunks | Total hash matches |
| --- | ---: | ---: | ---: | ---: |
| pyooz | 845/845 | 599/599 | 1,116/1,116 | 2,560/2,560 |
| oozextract | 845/845 | 599/599 | 1,116/1,116 | 2,560/2,560 |
| lztans | 845/845 | 599/599 | 1,116/1,116 | 2,560/2,560 |

All 2,560 sampled chunks were byte-identical across the three decoders; each
decoder matched the selected hash for every chunk. Per toc version, the
uncompressed controls also matched for all three decoders: v2 1/1, v5 606/606,
and v8 1,071/1,071. The 33,336-block format census found only Kraken
(decoder id 6), without checksums, across all 8 IoStore installs; all 33,336
headers were valid and readable. All 8 tested installs had sampled chunks
matching, and none had only unverifiable samples.

| Decoder | Round-trip throughput (MB/s) | Peak child memory (bytes) |
| --- | ---: | ---: |
| pyooz | 358.885 | 15,462,400 |
| oozextract | 258.011 | 7,647,232 |
| lztans | 243.464 | 8,740,864 |

Throughput is decoded bytes divided by time spent in harness calls, including
the wrapper round trip; it is not comparable to E2's decoder timer. The sample
covered 2,560 of 991,508 Oodle chunks, not the full population. E1 measured
23,155 Oodle PAK entries, including 12,306 audio entries, and 991,508 Oodle
IoStore chunks, with zero audio-suffix chunks among those with paths. The
15,262 pathless IoStore chunks cannot be classified by suffix. PAK Oodle
entries were not decompressed in E3; E6 tested the PAK Oodle entries with
weaker checks that do not prove decoded correctness. Only Kraken without
checksums was observed; other formats remain
untested on real data. Partition naming with
`_sN` is unverified against the pinned retoc source. This is one Windows
machine's result, not evidence for other machines or platforms.

E3 run counters and decoder outcomes are retained in
[`results/e3.json`](results/e3.json).

## Implications for #253 and provisional recommendation

What #253 can do now: read pak/IoStore indexes, read stored, zlib and zstd
entries, and report Oodle entries as unsupported. Keep future Oodle support
behind one decompression call rather than coupling index parsing to a decoder.
Replacement compression does not require a new package for stored or zlib
entries; zstd is available in Python 3.14. LZ4 needs a dependency. Whether the
game engine accepts repacked data is unverified.

The observed IoStore chunk meta hash is the first 20 bytes of SHA-1 for toc v2
and BLAKE3 for toc v5/v8, over the **decompressed** chunk
([retoc `action_verify`](https://github.com/trumank/retoc/blob/885a8dae740cb1ce1e41ff2e74f67f9f0c118237/retoc_cli/src/main.rs));
it detects wrong decoder output for the whole chunk. Pak entry SHA-1 covers
the **stored** (compressed, if compressed) bytes: repak's
[`data.rs`](https://github.com/trumank/repak/blob/355b5f62f51959c7cc6dd5a51708646ef483065d/repak/src/data.rs)
hashes compressed blocks, with a comment that hashing needs to be
post-compression/encryption. It can detect accidental corruption before
decoding, but does not validate decompressed output. Neither hash protects
against deliberately crafted archives because each hash is stored beside the
data it describes.

**Recommendation; nothing adopted in this issue:** prefer `lztans` as the
candidate to pursue on licence and memory-safety grounds: it matched every
sampled real chunk, and the sampled data was all Kraken without checksums.
This is limited evidence, not broad real-data coverage. Its youth and
AI-written, single-author provenance remain concerns; it also lacks
LZNA/BitKnit and checksum support and requires our own binding and platform
wheels. E6's PAK/audio results are weaker than E3's IoStore hash checks and
do not establish decoded correctness, despite matching lengths, peer outputs,
and audio signatures. Keep pyooz in a helper process as a possible fallback.
Until an adoption decision, #253 should report Oodle
unsupported.
For any decoder, verify output against the container hash where one exists:
corrupted input frequently yields wrong data silently.

Still unresolved for every open decoder: how ooz was reverse-engineered is
unrecorded; patents have not been assessed. Only Windows 11 was tested; Linux
and macOS were not. Public test data is fetched for the run and is not
committed.

## E5 — replacement compression without Oodle

E5 assesses stored/uncompressed, zlib and zstd replacements using
`replacement_fidelity.py` and the standard-library-only `compression.zstd`
available in Python 3.14. The writer emits pak 8b sequential-index entries
without path-hash index; the reader check uses our `unreal_index` parser and
standard-library decompression. It checks every entry's bytes and the pak
entry SHA-1 over stored bytes. zlib and zstd are emitted block-wise, including
a self-generated multi-block entry. The fixture's `zeros.bin` is 2,048 bytes
and is not itself multi-block.

Fixtures are repak's MIT/Apache synthetic test data, downloaded only to
`%LOCALAPPDATA%\Temp\opencode\oodle65\repak-packs`; they are not committed.
The uncompressed repak `pack_v8b.pak` is rebuilt from its contained source
files and compared byte-for-byte. The comparison was identical: 14,086 bytes,
zero differing offsets and therefore no differing fields. The compressed
`pack_v8b_compress.pak` is decompressed block-wise with stdlib zlib and checked
against those source files.

**Evidence boundary:** verified offline by our own writer/reader (and, for
stored, by byte comparison with repak's fixture). Not verified by repak, the
engine or a loader. IoStore rewriting was not attempted. Alternative
compression establishes neither Unreal engine acceptance nor permission to
install rewritten data; those remain separate gates under D05/D24 and D168–
D171.

## E6 — installed PAK Oodle entries

The maintainer authorized this in-memory, aggregate-only PAK experiment. It
read unencrypted PAK indexes only, skipped encrypted indexes and encrypted
entries, and saved no archive data. The 512 encrypted PAK indexes were skipped
(versions 4: 25, 5: 4, 6: 483); no encrypted entries were found in readable
indexes. E1 recorded 58 files with no Unreal PAK footer magic in the last 1 KiB
(`no_pak_magic_in_last_1k`), so they were not read as PAKs. E6 also recorded 58
`ArchiveError` parse failures; that is the same count, not evidence they were
the same files. E6 did not establish what those files are.

All 23,155 Oodle entries fit the 10,000,000,000-byte decompressed cap: the
candidate output total was 2,977,529,920 bytes. None exceeded 64 MiB, and none
was skipped by the cap. All entries were PAK version 11. Each entry's stored
SHA-1 matched the bytes read from its data blocks (23,155/23,155); there were
no read failures, validation failures, or stored-hash mismatches. This validates
the stored-byte read, not the decompressed output. E6 checks each copied data
header against index-provided fields before reading payload bytes, bounds block
counts, sizes, decoded lengths and file ranges, and records any rejected entry
as a validation failure.

| Decoder | Declared-length matches | Audio suffix | Length matches | Audio signature matches |
| --- | ---: | --- | ---: | ---: |
| pyooz | 23,155/23,155 | `.wem` | 11,543/11,543 | 11,543/11,543 |
| pyooz | 23,155/23,155 | `.bnk` | 763/763 | 763/763 |
| oozextract | 23,155/23,155 | `.wem` | 11,543/11,543 | 11,543/11,543 |
| oozextract | 23,155/23,155 | `.bnk` | 763/763 | 763/763 |
| lztans | 23,155/23,155 | `.wem` | 11,543/11,543 | 11,543/11,543 |
| lztans | 23,155/23,155 | `.bnk` | 763/763 | 763/763 |

All 23,155 reconstructed outputs were byte-identical across all three
decoders. The corresponding uncompressed PAK audio signature controls matched
for `.wem` 185,134/185,134 and `.bnk` 131/131. Header census found 63,811
Oodle blocks: Kraken (decoder id 6), checksum flag false, across 8 installs.
No decoder error, length mismatch, signature mismatch, or byte-identity
disagreement was observed.

**Evidence limit:** PAK does not provide an output hash in this experiment.
The stored SHA-1 is over compressed bytes, not decoded bytes. Equal output
lengths, agreement among decoders, and recognized audio signatures are useful
checks but do not prove the decoded content is correct. This evidence is
weaker than E3's IoStore decompressed-chunk hash verification.

## Reproduction

Run E6 after E1 and E3 with:

```powershell
.venv\Scripts\python.exe -I experiments/oodle/e6_pak.py
```

The recorded E1 survey used the project's existing environment, created by
`task setup`. E2/E4 require Windows, Python 3.14.11, rustc/cargo 1.101.0 with
the GNU Windows toolchain, the pinned tool versions below, and public files
downloaded to the user-local temp directory. Parent harnesses run with the
project's existing `.venv\Scripts\python.exe -I`; only pyooz runs from its
separate isolated venv. The harness applies caps, uses seeded malformed cases,
and runs decoders in child processes. `fetch_vectors.py` takes the destination
path as its sole argument; `e2_public.py` takes one of `pyooz`, `oozextract`,
or `lztans`.

```powershell
$tmp = "$env:LOCALAPPDATA/Temp/opencode/oodle65"
.venv\Scripts\python.exe -I experiments/oodle/survey_methods.py
.venv\Scripts\python.exe -I experiments/oodle/fetch_vectors.py "$tmp/vectors"
uv venv --python 3.14.11 "$tmp/venv-pyooz"
uv pip install --python "$tmp/venv-pyooz/Scripts/python.exe" --require-hashes --no-deps --only-binary :all: -r experiments/oodle/pyooz-requirements.txt
$env:OODLE65_VECTORS = "$tmp/vectors"
$env:OODLE65_PYTHON = "$tmp/venv-pyooz/Scripts/python.exe"
.venv\Scripts\python.exe -I experiments/oodle/e2_public.py pyooz
$env:CARGO_TARGET_DIR = "$tmp/rust"
cargo build --release --locked --manifest-path experiments/oodle/rust_compare/Cargo.toml
$env:OODLE65_RUST_COMPARE = "$tmp/rust/target/release/rust_compare.exe"
.venv\Scripts\python.exe -I experiments/oodle/e2_public.py oozextract
.venv\Scripts\python.exe -I experiments/oodle/e2_public.py lztans
.venv\Scripts\python.exe -I experiments/oodle/e3_installed.py
.venv\Scripts\python.exe -I -m pytest experiments/oodle/test_replacement_fidelity.py -q
.venv\Scripts\python.exe -I experiments/oodle/replacement_fidelity.py
```

E3 requires the installed games and reads IoStore data only; it writes aggregate
results to `experiments/oodle/results/e3.json`.

Before E5, download the permitted repak fixtures from pinned commit
`355b5f62f51959c7cc6dd5a51708646ef483065d` into
`$tmp/repak-packs`, preserving these repository paths:
`repak/tests/packs/pack_v8b.pak`, `repak/tests/packs/pack_v8b_compress.pak`,
and `repak/tests/pack/root/` (all source files). This gives `run_e5` the
expected `$tmp/repak-packs/repak/tests/packs` and
`$tmp/repak-packs/repak/tests/pack/root` layout.

The recorded E2/E4 reports are the source of truth for the decoder results.
E2/E4 results below are from Windows 11 (`Windows-11-10.0.26300-SP0`), Python
3.14.11, 24 logical CPUs. Public vectors are the 72 Silesia vectors in the
upstream ooz test corpus plus hand-made extra regression vectors; the latter
were added by oozextract upstream in October 2026 and there is no evidence
Oodle produced them.

| Artifact | SHA-256 |
| --- | --- |
| pyooz 0.0.8 cp38-abi3-win_amd64 wheel | `9c0f22b8bec3277f807215a6256bdc6b77375e4d01067dfb580422c35b1d2d65` |
| pyooz sdist | `98916331773493764483bc6448c9c6166bf2440939abe77cd140509038cc3adf` |
| oozextract 0.5.8 crate | `df732fee7a2c1896251517570b2504b4724069397ef83bbf019652b8851e0e53` |
| lztans 0.1.1 crate | `4bad6ebd0a522f78e2889049a78d31ec62cd646a37524215fa00ea548b20bed0` |
