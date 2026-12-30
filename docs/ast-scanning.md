# Native AST format — Issue #53

This AST format slice follows the [approved decisions](architecture/decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29). The [installation scanning guide](scanning.md) describes the scheduled scan, provisional namespace and results.

## Supported native structure

A file without the STRM signature is not AST audio and is reported as unsupported rather than malformed; the `.ast` suffix is also used by other files, such as plain text. A file with the signature that is truncated is still malformed.

Evidence: [Issue #20 retained checkpoint](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda), [experiment finding](../.agents/findings/ast-pcm-roundtrip.md), and the corroborating independently documented [AST field layout](https://pikmintkb.com/w/index.php?title=AST_file&oldid=5281) (format facts only, no third-party implementation code). The retained synthetic fixture was looped; the field reference documents the non-loop flag and end-frame convention. No real-game or arbitrary-variant claim follows.

- 64-byte STRM header, body length exactly equal to file size less the header.
- Encoding 1, 16-bit, two channel planes; each sample is signed big-endian PCM. Decode to original-quality interleaved little-endian PCM with channel order retained and the stereo layout used by the retained experiment.
- Nonzero rate, nonzero declared frame count, even nonzero first block width in bytes per channel. Allow the file to choose its block width, with a shorter final block. The declared first width must fit the stream; each block must match its expected partition and the actual decoded frame count.
- Native loop flag 0xFFFF with ordered frame bounds inside the stream, or flag zero with the canonical non-loop fields (start zero, end frame count). Non-loop metadata is represented by None.
- Support the demonstrated header extension (zero reserved bytes, 0x7F volume marker), zero BLCK extension, exact declared extent, and 32-byte BLCK headers. Unknown extension contents, other loop conventions, encodings and channel counts are unsupported. Invalid/truncated lengths, tags, partitions and active loop bounds are malformed. No claim that other layouts are inherently invalid AST.
- Every supported standalone file is one occurrence, with actual decoded frames validated by the shared PCM block checker. No segmentation, reconstruction, signal or speech analysis, source modification, or decoded cache.

Native plane widths are not allocation sizes. The decoder seeks within a block and reads at most BLOCK_FRAMES samples per channel per window; output uses the shared 4096-frame PCM block limit. Even a larger native block does not require materializing the whole plane. To compute the existing physical-file BLAKE3 fingerprint in native file order, the observer hashes headers and first-plane windows, then the second plane. A temporary SHA-256 equality check compares the second-plane bytes used to decode with the reread bytes sent to the BLAKE3 observer; SHA-256 is not a source identity or persisted fingerprint algorithm. The observer sees exactly the verified raw stream or the asset fails. No whole-file buffers or temporary audio files. There is additional source I/O from rereading the second plane; no performance claims or new benchmark system.

`AST_FORMAT` describes the AST reader in the built-in audio formats. AST raises the shared format errors defined for format readers; a second-plane reread mismatch raises `UnstableSourceError`.

## Verification

Synthetic tests: [AST reader unit test](../tests/unit/plugins/video_games/formats/audio/test_ast.py) and [scheduled scan integration test](../tests/integration/plugins/video_games/scanning/test_scan.py). They exercise AST byte-exact samples, metadata, loops, malformed/unsupported structures, bounded windows and source observation. No new real-game verification is asserted.

Preserve every open item in the [outstanding verification register](../.agents/current-state.md#deferred-verification), particularly retained #20 arbitrary AST variants, loader/game acceptance and installation safety, POSIX process-tree control, native Ogg reproduction, artifact and third-party licensing checks. A successful synthetic AST scan does not establish game compatibility, speech coverage, edit safety or release acceptance.
