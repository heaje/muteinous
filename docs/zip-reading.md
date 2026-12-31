# Reading and writing audio in ZIP archives — Issues #237 and #467

This guide covers audio stored in ZIP archives. The [installation scanning
guide](scanning.md) describes the bounded, read-only scan contract. The writer
described below is separate from the reader.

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

Synthetic tests do not establish behavior on every real archive.

## Writing censored audio back

The [ZIP writer](../src/muteinous/plugins/video_games/formats/containers/zip_writer.py)
lets the prepare step censor supported sounds stored directly in a ZIP archive,
recognized by content regardless of suffix: PCM WAV, MS/IMA ADPCM WAV, Ogg
Opus, Ogg Vorbis, and MP3. It uses the same writers and limits as loose
files. Only silence censorship is supported. Sounds inside a bank inside a
ZIP, nested archives, and other encodings are unsupported.

The archive is rebuilt, replacing only changed entries. Every other entry keeps
its stored bytes, name, order in both the local headers and central directory,
method, and metadata. Changed entries keep their method (stored or deflate),
name, and metadata. Offsets, sizes, and CRCs are rebuilt. Data descriptors and
ZIP64 records are kept in their original form. Later stored-entry data
alignment is not preserved when an earlier entry changes size.

An archive with any of these conditions stops the whole preparation; nothing is
installed. The user can leave those lines out and prepare again. Refusals
include encryption, patched data, any method other than stored or deflate
anywhere in the archive, spanned or split archives, duplicate names,
changed entries with general-purpose flag bits other than the deflate options
(`0x2`, `0x4`), data descriptor (`0x8`), and UTF-8 name (`0x800`), changed-entry
names differing from another only by letter case or slash direction, disagreeing
Unicode path fields, mismatched local and central headers, signed archives
(`META-INF/*.SF`), or a rebuild needing ZIP64 records the original lacks.
Refusals also include data before the first entry, between entries, before the
central directory, or after the end record, including self-extracting stubs and
signing blocks; and archives with more than one possible end record.

The staged archive is re-read and checked for structure, names, order, and
metadata. Unchanged entries are checked byte for byte; changed entries are
decompressed and fingerprinted. Only then does the shared installer save the
original and replace the file. Restore puts the original back byte for byte.
Entries and archives are streamed in chunks; only the central directory is
held. Preparation asks for disk space equal to twice the archive size (rewritten
archive plus saved original), plus room for changed entries. The installer
separately checks the app and game volumes. A large archive is rewritten in full
and hashed or read more than once, so preparation takes time.

There is no established ZIP mod route: no engine file has been identified that
shows added ZIP files are loaded, so the archive is replaced and no route is
invented ([D132](architecture/decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase)).
No game has been confirmed to accept a rebuilt archive, and no real game archive
was used. Apply still asks for experimental confirmation. A game that checks
archive checksums may reject the rebuilt archive.
