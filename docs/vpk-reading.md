# Reading audio in VPK archives — Issue #257

This guide covers audio stored in Source VPK archives. The [installation
scanning guide](scanning.md) describes the bounded, read-only scan contract.

## Recognition, entries, and identity

VPK archives are recognized from the little-endian signature `34 12 AA 55`;
`.vpk` is a fallback claim. Version 1 and version 2 directory files are
supported. A directory is a nested NUL-terminated extension, directory, and
file-stem tree. A root directory or extension is represented by one space.
Version 2 embedded data and numbered sibling volumes are read without
extracting files.

Each entry is claimed like a loose file: content first, then suffix. Unclaimed
entries are ignored. Supported entry audio uses the same readers as loose
files. An entry's identity is
`vpk:<directory archive path>::<entry path as stored>`; it has no offset
component. Preload bytes are part of the entry and may be followed by bytes
from the directory file or one numbered chunk. A sound uses at most one chunk.
Chunk names are derived only from the directory filename and archive index.

## Reported problems and limits

Unsupported versions, malformed or truncated trees, invalid entry
terminators, unsafe or duplicate names, invalid text names, out-of-range
embedded data, corrupt entry CRCs, nested ZIP/VPK archives, audio containers
(including banks and packages), and oversized audio entries are reported.
Bank formats inside VPK are refused; [issue #267](https://github.com/heaje/muteinous/issues/267)
tracks bank-format reading inside ZIP, not VPK.

The tree is limited to 64 MiB and 200,000 entries; entry names are limited to
1024 characters. Each audio entry is limited to 512 MiB and declared audio
across one archive to 32 GiB. Version 2 MD5 and signature sections are bounded
but are not verified. Reads are read-only and cancellable.

The directory and each referenced chunk are fingerprinted. Segment
dependencies include the directory plus any used chunk. An inaccessible chunk
fails only sounds that need it; a changing directory or chunk makes the archive
unstable during scanning. Speech re-proves and verifies all dependent files
before reading through concatenated verified slices. Missing and truncated
entry data fails only the affected sound.

Synthetic tests do not establish behavior on every real archive. The reader
does not write or rebuild archives, and no game assets are used.
