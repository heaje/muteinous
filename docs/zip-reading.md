# Reading audio in ZIP archives — Issue #237

This guide covers audio stored in ZIP archives. The [installation scanning
guide](scanning.md) describes the bounded, read-only scan contract.

## Recognition, entries, and identity

Archives are recognized from a local-file or empty-archive signature in their
content; `.zip` is a fallback claim. A ZIP with another extension is recognized
from content. Data prefixed before the first signature is found only when the
file has a `.zip` suffix.

Each entry is claimed like a loose file: content first, then suffix. Unclaimed
entries are ignored. Supported entry audio is AST, WAV, WAVC, Ogg Vorbis/Opus,
MP3, compressed WAV (MS ADPCM, IMA ADPCM, MP3-in-WAV, and ATRAC9), and loose
Wwise WEM (which needs the same optional decoder as loose WEM). Only stored
and deflate-compressed entries are supported. MP3 and compressed WAV entries
are decoded by the same readers as loose files, with the same recognition
order and limits; see [MP3 and compressed WAV reading](mp3-adpcm-reading.md)
for their behavior and limits. An MP3 whose ID3 tag extends beyond the
detection head is recognized only by its `.mp3` entry suffix. Native encoding
names are the same as for loose files.

An entry's identity is `zip:<archive path>::<entry name as stored>`. It has no
offset component: renaming either the archive or an entry changes identity.
Entry names are labels only. Nothing is extracted to a filesystem path, and
directory names inside the archive do not provide language evidence.

## Reported problems and limits

Encrypted entries, unsupported compression methods, unsafe names (absolute,
drive-qualified, containing `..` or control characters, or longer than 1024
characters), duplicate names, corrupt entries, nested ZIP or VPK archives, audio
containers (including Wwise banks/packages, FSB, FMOD, ISACT and SEAD) inside
ZIP, and oversized audio entries are reported, not bypassed. Reading bank
formats inside ZIP is deferred to [issue #267](https://github.com/heaje/muteinous/issues/267).
Problems for entries whose names look like audio are reported
individually; other entry problems are summed into one failure keyed
`<archive>::`. Python's `zipfile` checks each local header's signature, name
and compression method when that entry is opened. Its overlap check is
per-entry, so an overlapping entry fails without rejecting otherwise readable
entries. CRC is checked when `zipfile` reads an entry to its end. The standard
library tolerates trailing bytes after a deflate stream and a stored entry
whose declared compressed and uncompressed sizes differ; those cases are not
rejected here. We do not add stricter checks.

The reader limits the central directory to 32 MiB and 200,000 entries, each
audio entry to 512 MiB, and declared audio across one archive to 32 GiB.

Scan and speech fingerprint the archive and verify every block they read
against that fingerprint. A change during a scan makes the archive unstable;
speech reports a changed archive as stale. An entry running past the end of
the archive fails only that entry. One `zipfile.ZipFile` reads an archive's
directory and serves all its entry reads during that pass. Listing reads the
prefix needed for detection; each sound is later decompressed in full into an
unnamed temporary file (memory up to 8 MiB, then disk) and passed to the
existing audio reader using the number of bytes actually staged. Sounds from
one archive are decompressed one at a time, including during concurrent
speech work. Cancellation is cooperative between bounded steps.

Synthetic tests do not establish behavior on every real archive. The reader
does not write or rebuild archives; that is milestone M4.
