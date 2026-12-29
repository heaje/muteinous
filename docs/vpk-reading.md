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
`vpk:<directory archive path>::<entry path as stored>`; embedded bank sound
identity appends `::<bank sound key>`, with no byte-offset component. A plain
entry beginning with a claimed bank entry name plus `::` is refused. Preload
bytes are part of the entry and may be followed by bytes
from the directory file or one numbered chunk. A sound uses at most one chunk.
Chunk names are derived only from the directory filename and archive index.

## Reported problems and limits

Unsupported versions, malformed or truncated trees, invalid entry
terminators, unsafe or duplicate names, invalid text names, out-of-range
embedded data, corrupt entry CRCs, nested ZIP/VPK archives, and oversized audio
entries are reported. Unity bundles are read like other banks. Other bank entries
use their existing readers; their CRC is checked both when listing and when
copying for scan or speech. Missing decoders are unsupported failures for only
the affected bank or sound.

The tree is limited to 64 MiB and 200,000 entries; entry names are limited to
1024 characters. By default, each plain audio entry is limited to 512 MiB,
Unity bundle entries to 8 GiB (the VPK format itself limits entries to near
4 GiB), other bank entries to 2 GiB, and declared audio across one archive to
32 GiB; see [size and time limits](scanning.md#size-and-time-limits) for
configurable limits. Version 2 MD5 and signature sections are bounded but are
not verified. Reads are read-only and cancellable.

Each claimed bank or bundle entry is copied to a private temporary directory
using a fixed filename, even when it contains no audio;
each scan or speech run copies an entry once to list it and once for its reading
pass (speech lists the archive again). Rescanning an unchanged archive from a
previous scan with no failures reuses its results without copying bank entries.
After a failure, the archive is listed again (copying bank entries as needed for
listing), and only sounds without reusable results are read. A changed chunk
rereads sounds that depend on it, while sounds depending only on unchanged files
are reused. Chunks of audio entries and banks that the scan read but that no
successful sound uses (for example, left-out prefetch sounds or banks with no
sound) are saved and re-checked on rescan. An archive with no successful sound
saves no such record; every rescan reads it again in full. A scan saved without
this record is read again in full once, including every file in the installation,
not only VPK archives. A chunk holding only entries that are not recognized as
audio or a bank is still not re-checked. While a sound is read, temporary disk use can
include the copy of the archive entry, for an LZMA bundle, its unpacked data (up to 4 GiB), the
decoder's own copy of the bank or media, and decoded audio, which is briefly held
twice and is often much larger than the bank. Each speech worker can need this
at the same time.
Advisory temporary-space checks and their limits are described in
[temporary-space policy](storage-foundation.md#temporary-space-for-scan-and-speech-282). Copies are
bounded, cancellable, and cleaned after use.
The directory and each referenced chunk are fingerprinted. Segment
dependencies include the directory plus any used chunk. An inaccessible chunk
fails only sounds that need it; a changing directory or chunk makes the archive
unstable during scanning. Speech re-proves and verifies all dependent files
before reading through concatenated verified slices. Missing and truncated
entry data fails only the affected sound.

Synthetic tests do not establish behavior on every real archive. The reader
does not write or rebuild archives, and no game assets are used.
