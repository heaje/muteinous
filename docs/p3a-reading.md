# Reading audio in P3A archives — Issue #259

This guide covers audio stored in P3A archives. The [installation scanning
guide](scanning.md) describes the bounded, read-only scan contract.

## Recognition, entries, and identity

P3A archives are recognized by the `PH3ARCV\0` content signature, with `.p3a`
as a fallback claim. They are read in place: nothing is extracted or written,
and archives are not rebuilt (that is milestone M4). No decryption is provided.

The reader supports versions 1100 and 1200 with their standard 296-byte and
304-byte entry records; version 1200 has a 16-byte extended header. Supported
entry compression is stored, LZ4 block, zstd, and zstd using the archive
dictionary. The `P3ADICT` block follows the entry table. Other versions,
layouts, and compression methods are refused.

Each entry is claimed like a loose file: content first, then suffix. Supported
audio entries use the existing readers, including banks. Unclaimed entries are
ignored. Nested P3A, ZIP, and VPK archives are refused. An ordinary entry's
identity is `p3a:<archive path>::<entry name>`; a bank sound adds
`::<bank sound key>`. Entry names are labels only; directory names are not
language evidence.

## Refusals, integrity, and limits

A header checksum mismatch or truncated header, table, or dictionary rejects
the archive. Unsafe, non-UTF-8, or duplicate names, unknown compression,
out-of-range data, and size mismatches fail the affected entry.

Listed entries' stored-byte XXH64 is checked when an entry is read in full. For
version 1200 compressed entries, the content XXH64 is checked too. Listing reads
only the start needed to classify each entry and does not verify checksums;
unclaimed entries' checksums are never checked by a scan. There is no XXH64
library dependency: verification uses zstd's frame content checksum
([RFC 8878 §3.1.1](https://www.rfc-editor.org/rfc/rfc8878#section-3.1.1)),
comparing only the low 32 bits of each stored XXH64.

The reader limits archives to 200,000 entries and dictionaries to 16 MiB.
Compressed entries of any kind, including banks, are limited to `max_sound_bytes`
(512 MiB by default) because they are decompressed in memory. Other applicable
limits are listed in [scanning](scanning.md#size-and-time-limits).

The scan job, speech-analysis job, and `muteinous diagnose` use this reader; no
app screen does yet. These are implementation choices, not maintainer decisions:
low-32-bit checksum comparison; checksum verification only on full reads and
never for unclaimed entries; the entry-count and dictionary limits; the single
sound limit for all compressed entries, including banks; refusal of other
record and extended-header sizes that the format author's tool tolerates; and
no rejection of overlapping entries (each entry read is independently
checksum-verified).

## Format sources

Format layout, compression identifiers, hashes, and the dictionary block were
based on the format author's MIT-licensed
[AdmiralCurtiss/SenPatcher source at commit
`60de31b0f3593ff4068e9286a5e8e2e7de178bb5`](https://github.com/AdmiralCurtiss/SenPatcher/tree/60de31b0f3593ff4068e9286a5e8e2e7de178bb5/native/p3a),
and cross-checked against MIT-licensed
[amadare42/atmt](https://github.com/amadare42/atmt). Only format facts were
relied on; no code was copied and no GPL source was used for the implementation.
Checksum behavior uses RFC 8878.
