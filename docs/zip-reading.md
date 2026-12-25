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
characters), duplicate names, corrupt entries, nested ZIP archives, Wwise
sound banks/packages inside ZIP, and oversized audio entries are reported, not
bypassed. Problems for entries whose names look like audio are reported
individually; other entry problems are summed into one failure keyed
`<archive>::`. Overlapping local entry records make the whole archive
malformed.

The reader limits the central directory to 32 MiB and 200,000 entries, each
audio entry to 512 MiB, and declared audio across one archive to 32 GiB.

Scan and speech fingerprint the archive and verify every block they read
against that fingerprint. A change during a scan makes the archive unstable;
speech reports a changed archive as stale. An entry running past the end of
the archive fails only that entry. Each sound is decompressed into an unnamed
temporary file (memory up to 8 MiB, then disk), with length and CRC checked,
and passed to the existing audio reader. Cancellation is cooperative between
bounded steps. Listing decompresses the first bytes of every entry, so large
archives can take time.

Synthetic tests do not establish behavior on every real archive. The reader
does not write or rebuild archives; that is milestone M4.
