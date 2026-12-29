# Reading audio in Unreal `.pak` archives

This guide covers audio stored in Unreal pak archives. The [installation
scanning guide](scanning.md) describes the bounded, read-only scan contract.

## Recognition, entries, and identity

Unreal pak archives are recognized from footer magic near the end of the file;
the `.pak` suffix is a fallback claim. Versions 1 through 11 are supported,
except frozen V9. V10 and V11 require the full-directory index; a path-hash
index is not used. Stored entries and Zlib, Gzip, Zstandard and LZ4 compression
are supported. Oodle entries are supported through the optional
`muteinous-oozextract` package, which is built from source and is not a project
dependency; without it they are unsupported. Other compression methods are
unsupported. Encrypted indexes and entries are unsupported because no keys are
available.

Each contained file is claimed like a loose file: content first, then suffix.
Unclaimed entries are ignored. An entry's identity is
`pak:<archive>::<entry path as stored in the index, without the mount point>`;
embedded bank sound identity appends `::<bank sound key>`. Deleted records are
skipped. Patch-pak overrides and deletion records are not applied across
archives. Nested ZIP, VPK and pak entries are unsupported.

## Reported problems and limits

Unsupported versions, frozen V9, missing full-directory indexes, encrypted
content, malformed or truncated indexes and entries, unsafe or duplicate names,
invalid text names, unsupported compression, corrupt blocks and failed
integrity checks are reported. Entries whose data overlaps another entry's data
are refused. Detection decompresses only the start of a Zlib, Gzip or Zstandard
block; LZ4 decodes the first block whole. Blocks that do not decode as declared
are refused. A `.pak` file that is not an Unreal pak is recorded as a quiet skipped note, not a scan failure. Truncated, corrupt, encrypted and unsupported-version Unreal paks are still reported as failures. A file without pak footer magic still counts as an Unreal pak when it begins like one: with eight zero bytes (or is empty or shorter and all zero), or with a length-prefixed mount point starting `/` or `../` (an archive without files). The test has limits: another program's `.pak` that begins with eight zero bytes is reported as a failure, while a truncated archive without files whose index is encrypted or whose mount point is stored as UTF-16, or an archive damaged at both its start and its footer, is noted as skipped. See the [#352 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352). Entry SHA-1 is checked when an entry is copied or opened, not when it is only listed.
Index and entry SHA-1 values are integrity checks, not authenticity guarantees.
An entry hash covers its stored (compressed) bytes, so intact stored data with
incorrect decoder output is not detected by that hash. IoStore's hash covers
decompressed data; see the [IoStore reading guide](unreal-iostore-reading.md).

The index is limited to 256 MiB and 1,000,000 entries; names are limited to
1024 characters. A decoded block is limited to 16 MiB, a stored block to
32 MiB, total blocks to 4,000,000, and total path characters to 128 Mi.
Shared audio size limits also apply; see [size and time limits](scanning.md#size-and-time-limits).
Reads are read-only and cancellable.

Audio in cooked assets, and writing or rebuilding archives are outside this
reader's scope. No user interface uses this scan yet; `muteinous diagnose` is a
diagnostic command that prints skipped notes. Tests use synthetic
archives and do not establish behavior on every real archive.
