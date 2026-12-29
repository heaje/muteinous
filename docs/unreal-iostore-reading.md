# Reading audio in Unreal IoStore containers

This guide covers audio stored as files in Unreal IoStore containers. The
[installation scanning guide](scanning.md) describes the bounded, read-only scan
contract.

## Recognition, entries, and identity

An IoStore container is recognized from its `.utoc` header (versions 2 through
8). Its data is read from matching `.ucas` partitions: `x.ucas`,
`x_s1.ucas`, and subsequent numbered partitions. Chunks with directory paths
are claimed by content first, then suffix, and passed to the existing audio
format readers. Chunks without directory paths are ignored. Identity is
`iostore:<archive>::<path without mount point>`; embedded bank sound identity
appends `::<bank sound key>`.

## Reported problems and limits

Containers without a file-name index (including the engine's global
container) are recorded as quiet skipped notes, not scan failures. This
classification applies only when the indexed flag is unset and the index size
is zero; if only one condition holds, the container is reported as unsupported.
Encrypted containers, newer versions, unsupported compression, and chunks
spanning partitions are reported unsupported. Malformed or truncated
indexes, unsafe or duplicate paths, overlapping blocks, and failed chunk
integrity checks are reported. Signature blocks are skipped, not verified.
Audio embedded inside cooked assets is not read.

The [#352 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352)
records the reporting contract and its limits.

The `.utoc` index is limited to 256 MiB. Entry, block, name, and total path
limits are shared with the pak reader: 1,000,000 entries; names up to 1024
characters; decoded blocks up to 16 MiB, stored blocks up to 32 MiB; 4,000,000
blocks; and 128 Mi characters of total path data.

Chunk hashes are SHA-1 or BLAKE3 (first 20 bytes) of decompressed chunk data.
They are checked whenever a chunk is read or copied, not merely listed. They
are integrity checks, not authenticity guarantees.

Oodle entries in pak and IoStore archives use the optional
`muteinous-oozextract` package, built from source and not a project dependency.
Without it, Oodle entries are reported unsupported. No proprietary Oodle
library is used. For pak entries, the hash covers stored (compressed) bytes,
so intact stored data with incorrect decoder output is not detected by that
hash. IoStore hashes cover decompressed data and detect that mismatch.

No user interface uses this scan; `muteinous diagnose` is a diagnostic command
that prints skipped notes. Tests use synthetic containers and
hand-written Oodle streams; they include no game data. The end-to-end adapter
test with the real decoder runs on Windows only. These tests do not establish
behavior on real containers or all versions and codecs.
