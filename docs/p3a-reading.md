# Reading audio in P3A archives — Issue #259

This guide covers audio stored in P3A archives. The [installation scanning
guide](scanning.md) describes the bounded, read-only scan contract.

## Recognition, entries, and identity

P3A archives are recognized by the `PH3ARCV\0` content signature, with `.p3a`
as a fallback claim. Scanning reads them in place and does not extract them.
No decryption is provided.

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

## Writing censored sounds

Preparation can censor an Ogg Opus sound stored directly in a P3A archive.
It uses the same Opus writer as loose files. Sounds inside banks and other
encodings in P3A archives are refused.

### Added mod archive

The recognized route remains first choice (D132): `p3a_tool.exe` and the
version-1200 source archive must be files directly in the game folder, and a
usable `mods` folder must exist or be creatable. Changed sounds go into one
added `mods/muteinous.p3a`, using the existing folder's spelling, version 1200,
and stored entries. Unchanged sounds are not copied. The shared installer adds
the file; Restore removes it and removes a folder only when Muteinous created
it. An existing destination is never overwritten.

The route is unavailable when the tool is absent, the archive is in a
subfolder, its version is 1100, or the `mods` folder is a link, not a folder,
unreadable, or ambiguous. Existing refusals remain: a destination not added by
Muteinous, a duplicate name in the source, or an unreadable or same-name
archive in the root or `mods` folder causes `mod-conflict`. The mod-route check
does not inspect archives in subfolders or loose files with the same name,
unlike the rewrite check; this is unchanged.

These are implementation choices under D133 and D135, not new maintainer
decisions. The format author says its archive tool ships with games using the
format and that the file library supports overlay replacement
([format source](https://github.com/ph3at/p3a-format)). Its README spells the
tool name `p3atool.exe`; the accepted `p3a_tool.exe` name is the one the
maintainer's earlier tool recognised. That tool also used this rule and the
`mods` folder. Issue #465 records that an archive made by that tool passed an
in-game check in one game. The folder, filename, and load order are not official
engine documentation. Only `p3a_tool.exe` is accepted.

### Archive rewrite fallback

When no usable mod route exists, an eligible source archive is rewritten and
replaced through the shared installer. The original is saved first and Restore
puts it back byte for byte, following the maintainer's #449 decision and the
D135 amendment: use mod files where the engine loads them, and change the
game's own files only when that is the only way. One plan can add the mod file
for one archive and rewrite other archives.

Rewrite is refused as `mod-conflict` unless no other content in the game folder
could be loaded instead. Every `.p3a` in the folder is read. Refusal applies if
another archive is unreadable or contains the same name, the source contains
that name more than once, a matching loose file exists relative to the game
folder, its `mods` folder, or the source archive's folder, or any folder cannot
be listed or is a link. Name comparison ignores case and slash direction.
Muteinous-managed added files are ignored. The source must be a readable `.p3a`
file; otherwise the block reason is `unusable-archive`, replacing
`no-mod-route`. Route and conflict checks run again immediately before apply.

Only selected entries change. Other entries retain stored bytes, name, table
order, data order, compression, and record fields except offset. The header and
dictionary are copied. A changed entry retains its compression method (stored,
LZ4, zstd, or dictionary-backed zstd); compressed bytes and compression level
may differ from the original tool's output. Sizes, offset, and XXH64 checksums
are rebuilt. Alignment padding is retained when it follows the inferred
alignment rule.

Rewrite refuses layouts it cannot reproduce: entries with read problems,
overlapping or shared data, gaps or trailing bytes other than zero padding
following one power-of-two alignment, and unsupported versions or layouts. The
staged archive is re-read and checked before use. Space for two archive copies
is checked; large archives are copied in chunks rather than loaded into memory,
though one changed sound at a time is in memory.

These are implementation choices under D133, D135 and the existing #449
decision, not a new maintainer decision. The format project's documentation
does not establish this folder, filename, or load order.

Every apply remains experimental. No game has been confirmed to accept a
rewritten archive or a Muteinous mod file. Evidence is synthetic only:
[rewriter tests](../tests/unit/plugins/video_games/formats/containers/test_p3a_rewriter.py),
[mod tests](../tests/unit/plugins/video_games/test_p3a_mods.py), and
[workflow tests](../tests/integration/workflow/test_prepare_p3a.py). Real
archive alignment and packing are unknown. Copies of a sound under a different
name, in another container kind, or outside the game folder are not checked.
The mod route does not inspect subfolder archives. A game that loads mods
through a tool this route does not recognise gets its archive rewritten instead.
Speed and memory on very large archives are unmeasured. Installing is
Windows-only. The `plan` and `apply` commands state how P3A sounds are written
and that no Muteinous output has been confirmed in a game.
