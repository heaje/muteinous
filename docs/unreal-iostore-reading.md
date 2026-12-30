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
integrity checks are reported. A scan's summary line for unclaimed entries
that could not be read gives their count and the first reason. Signature blocks
are skipped, not verified.

## Cooked SoundWave audio (#254)

The reader recognizes UE5 SoundWave exports in IoStore `.uasset` chunks and
reads streamed Bink Audio from a matching `.ubulk` in the same container and
partition; mono and stereo, SEEK blocks, and the optional bulk-map pad are
covered. The
`.uasset` path is the asset identity, and listing reads/verifies only the
`.uasset` without reading `.ubulk` or decoding audio. A missing `.ubulk`
sibling or package over 1 MiB skips only the cooked probe: entries still get
the normal head read and format claim, so other recognized formats in
`.uasset` entries behave as before; both chunks are verified when opened.
Oodle-compressed containers require the optional `muteinous-oozextract`
binding described below.
Legacy pak cooked audio is covered by the [Unreal pak reading
guide](unreal-pak-reading.md); loose cooked files, other codecs, more than two
channels, and UE4 IoStore packages are unsupported. The 1 MiB limit and scope
of this IoStore slice are implementation choices, not maintainer decisions.
Committed tests are synthetic. Read-only observations on installed games,
their scope, results, and limits are recorded in the
[decision-coverage evidence](architecture/decision-coverage-evidence.md#cooked-unreal-soundwave-reading-254).

The [#352 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352)
records the reporting contract and its limits.

## SEAD banks in cooked assets (#408)

The reader recognizes a complete little-endian SEAD bank (`sabf` or `mabf`)
inside an IoStore `.uasset` chunk when its start is within the first 64 KiB
and its complete 16-byte header lies within that probe, and its declared size
fits inside the chunk. Trailing serialized asset data is allowed; the bank need
not end at the chunk boundary. A bank whose header begins later is not listed.
A `.uasset` that only references a sound and contains no complete
bank lists nothing. Sound identities append the bank sound key to the asset
identity, for example `iostore:<archive>::<path>.uasset::0/1`.

Listing copies and verifies the whole chunk once per bank-holding asset, and
the whole chunk is copied and verified again when a sound is read. Oodle
containers require the optional Oodle package described below; unread entries
are reported. Tests are synthetic.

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
