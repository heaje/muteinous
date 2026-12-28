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
Wwise WEM (which needs the same optional decoder as loose WEM), banks
(`.bnk`, `.pck`, `.fsb`, `.bank`, `.isb`, `.sab`, `.mab`), and Unity bundles. Only stored
and deflate-compressed entries are supported. MP3 and compressed WAV entries
are decoded by the same readers as loose files, with the same recognition
order and limits; see [MP3 and compressed WAV reading](mp3-adpcm-reading.md)
for their behavior and limits. An MP3 whose ID3 tag extends beyond the
detection head is recognized only by its `.mp3` entry suffix. Native encoding
names are the same as for loose files.

An ordinary entry's identity is `zip:<archive path>::<entry name as stored>`.
An embedded sound adds the bank reader's own key:
`zip:<archive path>::<entry name as stored>::<bank sound key>`. Identities have
no byte-offset component. A plain entry whose name begins with a claimed bank
entry name plus `::` is refused because it conflicts with embedded identity.
Entry names are labels only. Nothing is extracted to a filesystem path, and
directory names inside the archive do not provide language evidence.

## Reported problems and limits

Encrypted entries, unsupported compression methods, unsafe names (absolute,
drive-qualified, containing `..` or control characters, or longer than 1024
characters), duplicate names, corrupt entries, nested ZIP or VPK archives,
or oversized audio entries are reported, not bypassed. Unity bundles are listed
like other banks. Other bank entries are listed with their existing readers; an
unavailable decoder is an unsupported failure for that bank or sound, not the
whole archive.
Problems for entries whose names look like audio are reported
individually; other entry problems are summed into one failure keyed
`<archive>::`. Python's `zipfile` checks each local header's signature, name
and compression method when that entry is opened. Its overlap check is
per-entry, so an overlapping entry fails without rejecting otherwise readable
entries. CRC is checked when `zipfile` reads an entry to its end. The standard
library tolerates trailing bytes after a deflate stream and a stored entry
whose declared compressed and uncompressed sizes differ; those cases are not
rejected here. We do not add stricter checks.

The reader limits the central directory to 32 MiB and 200,000 entries. By
default, each plain audio entry is limited to 512 MiB, Unity bundle entries to
8 GiB, other bank entries to 2 GiB, and declared audio across one archive
(including banks) to 32 GiB; see [size and time limits](scanning.md#size-and-time-limits)
for configurable limits.

Scan and speech fingerprint the archive and verify every block they read
against that fingerprint. A change during a scan makes the archive unstable;
speech reports a changed archive as stale. An entry running past the end of
the archive fails only that entry. One `zipfile.ZipFile` reads an archive's
directory and serves all its entry reads during that pass. Listing reads the
prefix needed for detection. Each scan run and each speech run copies a bank
entry twice to a private temporary directory with a fixed filename: once to
list it and once for that run's reading pass (speech lists the archive again).
Rescanning an unchanged archive with no prior failures reuses its results
without copying bank entries. After a failure, the archive is listed again
(copying bank entries as needed for listing), and only sounds without reusable
results are read. Bank readers stage their own sound data as needed. While a
sound is read, temporary disk use can include the copy of the archive entry,
for an LZMA bundle, its unpacked data (up to 4 GiB), the decoder's own copy of
the bank or media, and decoded audio, which is briefly held twice and is often
much larger than the bank. Each speech worker can need this at the same time.
Advisory temporary-space checks and their limits are described in
[temporary-space policy](storage-foundation.md#temporary-space-for-scan-and-speech-282). Plain audio retains
its prior staging behavior. Copies are cleaned on success, error, or
cancellation, and cancellation is checked between blocks.

Synthetic tests do not establish behavior on every real archive. The reader
does not write or rebuild archives; that is milestone M4.
