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
unsupported. For encrypted pak indexes or entries, Muteinous can use a locally
supplied AES-256 key with AES-256 ECB; see [key entry and storage](diagnostic-command.md#encrypted-pak-and-iostore-keys).
Encrypted IoStore reading is described in the [IoStore guide](unreal-iostore-reading.md#encrypted-containers-404).

Each contained file is claimed like a loose file: content first, then suffix.
Unclaimed entries are ignored. An entry's identity is
`pak:<archive>::<entry path as stored in the index, without the mount point>`;
embedded bank sound identity appends `::<bank sound key>`. Deleted records are
skipped. Patch-pak overrides and deletion records are not applied across
archives. Nested ZIP, VPK and pak entries are unsupported.

## Reported problems and limits

Unsupported versions, frozen V9, missing full-directory indexes, missing or
invalid keys, malformed or truncated indexes and entries, unsafe or duplicate
names, invalid text names, unsupported compression, corrupt blocks and failed
integrity checks are reported. Entries whose data overlaps another entry's data
are refused. Detection decompresses only the start of a Zlib, Gzip or Zstandard
block; LZ4 decodes the first block whole. Blocks that do not decode as declared
are refused. Scan failures distinguish `key_required` from `key_incorrect`; a
wrong key cannot be distinguished from modified data or an unsupported
encryption scheme. Before version 8, the compression method is a flag, not a
name: Zlib, Gzip and custom are recognized. A custom-flagged block is read as
Oodle only when it starts with an Oodle stream header; other custom compression
and other flag values are unsupported. A scan's summary line for unclaimed
entries that could not be read gives their count and the first reason.

A `.pak` file that is not an Unreal pak is recorded as a quiet skipped note,
not a scan failure. Truncated, corrupt, encrypted-without-a-usable-key and
unsupported-version Unreal paks are still reported as failures. A file without
pak footer magic still counts as an Unreal pak when it begins like one: with
eight zero bytes (or is empty or shorter and all zero), or with a
length-prefixed mount point starting `/` or `../` (an archive without files).
The test has limits: another program's `.pak` that begins with eight zero bytes
is reported as a failure, while a truncated archive without files whose index
is encrypted or whose mount point is stored as UTF-16, or an archive damaged at
both its start and its footer, is noted as skipped. See the [#352
amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352).
Entry SHA-1 is checked when an entry is copied or opened, not when it is only
listed.

For an unencrypted entry flagged Zlib, Gzip, or Zstd, intact stored bytes that
lack that format's required header are reported as unsupported rather than
malformed. The reader first confirms that every stored block lacks the header
and that the entry's stored-byte SHA-1 matches its local header. A stored-hash
mismatch, truncation, or a block with the expected header that fails decoding
remains malformed. Encrypted entries keep the existing classification because
incorrect keys can produce bytes without the expected header. LZ4 has no
required header for this check; Oodle and custom methods are unchanged. IoStore
is unchanged because its stored hash covers decoded data, so intactness cannot
be established for an undecodable block in the same way.
Index and entry SHA-1 values are integrity checks, not authenticity guarantees.
An entry hash covers its stored (compressed) bytes, so intact stored data with
incorrect decoder output is not detected by that hash. IoStore's hash covers
decompressed data; see the [IoStore reading guide](unreal-iostore-reading.md).

## Encrypted pak keys and format evidence

Encrypted indexes and entries use AES-256 ECB. An encrypted index is verified
by its footer SHA-1 after decryption. For entry-only encryption, verification
tries up to 32 compressed encrypted entries, then up to 32 uncompressed
encrypted entries selected for likely content (`.uasset`, `.umap`, or a
supported audio/container suffix). A compressed candidate proves the key when
its first complete block decompresses to its declared size. An uncompressed
candidate proves it when decrypted bytes have a recognized content signature.
A key is accepted only when one of these checks succeeds; if no candidate
proves it, the key is reported as unverifiable. An encrypted uncompressed
entry whose stored size differs from its declared size is refused.

Read-only inspection without keys established that encrypted-index paks of
versions 4–6 have footer hashes that do not match the stored encrypted index
bytes, that encrypted compressed entries record padded size, and that entry
hashes match encrypted bytes except for a few unexplained uncompressed-entry
exceptions. A decrypted-byte hash match is also accepted for encrypted
uncompressed entries as an unverified compatibility fallback.

Read-only decryption with a user-supplied key confirmed that a version 4
encrypted index decrypts and its footer SHA-1 matches the decrypted bytes.
Encrypted uncompressed entries decrypted and passed their entry hash checks.
Encrypted compressed entries' ciphertext matched their entry hashes, and each
block decrypted to a valid compressed-stream header.

A later read-only check of version 4 paks with encrypted indexes (#407) used
the optional decoder on samples from three paks of one installed game. Every
sampled custom-flagged block began with an Oodle Kraken stream header, 526 of
530 sampled entry reads decompressed to the declared size with matching entry
hashes (the other four were over 8 MB and only their start was read), and one
pak's 19 cooked SoundWave sounds were listed and decoded. Entry hashes cover
stored bytes, so they do not prove the decoded output is correct. Other Oodle
decoder types and other games were not tried.

Handling for version 10 and later remains inferred, including decryption of
both the primary and full-directory indexes; other versions remain untested on
real data. Tests are synthetic.

The index is limited to 256 MiB and 1,000,000 entries; names are limited to
1024 characters. A decoded block is limited to 16 MiB, a stored block to
32 MiB, total blocks to 4,000,000, and total path characters to 128 Mi.
Shared audio size limits also apply; see [size and time limits](scanning.md#size-and-time-limits).
Reads are read-only and cancellable.

## Writing censored audio back

CLI preparation can censor loose `.ogg` entries, cooked `SoundWave` files with
inline Ogg, and HCA sounds in SEAD banks (see the
[SEAD writing guide](fmod-isact-sead-reading.md#writing-censored-audio-back)).
Changed files go in a sibling
`<name>_muteinous_999_P.pak`; source paks are never changed. A cooked
`SoundWave` includes its `.uasset`, `.uexp`, and `.ubulk`. The mod pak is uncompressed,
unencrypted, uses a legacy index, and uses the source pak version capped at 7.
Restore removes the added mod pak. This is the separate-mod-file route under
the [#449 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449).

Signed paks (`.sig`) and encrypted entries are refused. Encrypted indexes are
refused except for SEAD when the user supplies the key, under the
[D134 amendment](architecture/decisions-amendments-december.md#amendment-2027-01-01-write-an-unencrypted-sead-mod-pak-for-an-encrypted-index-pak-521).
Identical copies that cannot all be changed, and another pak's different
version of the same file (including delete records) are refused. Any unreadable pak or possibly-audio
entry, or IoStore containers (`.utoc`/`.ucas`), blocks every pak line. An
unreadable exported object reported as `<package>::<Class>` also makes its pak
unchecked; bank keys such as `file.uexp::0/1` do not. This can
make a whole game's lines unwritable. Other pak audio, including Opus and
non-SEAD bank formats, and IoStore audio remain unsupported.

The writer relies on, but this project has not verified, `_999_P` patch-pak
override behavior, engine support for the older legacy pak version, or
acceptance of unsigned, unencrypted paks. Tests use synthetic paks only; no
game has been confirmed to accept the output.

## Cooked SoundWave audio (#254)

The reader also handles UE4 cooked packages and levels inside pak archives. It supports
legacy file version `-7` with 104-byte export records, stored as `.uasset` with
a same-stem `.uexp` sibling in the same pak; streamed Opus may also use a
same-stem `.ubulk`. `.umap` levels use the same package handling as `.uasset`.
It reads inline Ogg Vorbis and streamed UE4 Opus. For Opus,
the first chunk is inline and later chunks are in `.ubulk`; only mono or stereo
at 48 kHz is supported. One sound is listed per package, with identity
`pak:<archive>::<path>.uasset` or `pak:<archive>::<path>.umap`; other pak
identities are unchanged.

For the supported layout, the first 1 MiB of the `.uasset` or `.umap` is probed
while listing. Larger entries are read up to 16 MiB only when that first probe
names `SoundWave`, `OGG`, or `OPUS`; entries up to the limit are fully copied
with entry-hash verification, while larger entries are probed to the limit.
The probe checks only the single-byte spellings of `SoundWave`, `OGG`, and
`OPUS`; format knowledge indicates this is the engine's form for plain ASCII
names, but this was not tested on a game. For a package over 1 MiB, at least
one such match must occur in the first 1 MiB; otherwise it is not read further,
listed, or reported.
Supported tables through 16 MiB can therefore be parsed; larger or otherwise
uninterpretable tables are not listed. Then
`.uexp`/`.ubulk` audio data is validated when the sound is opened. More than one
SoundWave export, a name map containing neither `OGG` nor `OPUS`, and
size-limit failures are reported on the package entry. `.uexp` is limited to
128 MiB; `.uexp` plus `.ubulk` count toward the sound and archive audio limits.
Damaged, truncated, or encrypted `.uexp` or `.ubulk` data fails when the sound
is opened; encrypted cooked entries can be read with an applicable pak key. A
damaged supported-layout package that names SoundWave is reported on its
package entry. A package with no SoundWave export is also checked for audio
records in exports whose imported class is from `/Script/CoreUObject` and is a
class; a structurally valid OGG or OPUS record is listed even when that class has
an arbitrary name. When an ordinary SoundWave is present and the package names
OGG or OPUS, other native-class exports are checked too; multiple valid records
are reported as unsupported. If exactly one record is valid but an exported
class ending in `SoundWave` cannot be read, the valid sound remains listed and
the unread object is separately reported. With no valid sound, only unreadable
class names ending in `SoundWave` are reported. Package tables do not record an
imported class's parent, so a differently named subclass with unreadable audio
cannot be identified; this is not reported. More than one sound per package,
arbitrary-class subclass checks when `.uexp` exceeds size limits, and tables
beyond 16 MiB or uninterpretable remain unsupported/not reported. Class-name
hints and these counting choices are agent-session choices, not maintainer
decisions. IoStore behavior is unchanged.

An unread package (#393) is reported as an unsupported scan failure only when its
tables show an export of the engine's SoundWave class or a possible subclass:
for another layout, a missing `.uexp`, or a package over the 16 MiB inspection
limit (only the initial 1 MiB is read unless the name probe matches).
A mere mention or reference is not reported. The table check understands
package header forms `-6` through `-9`, but does not list new sounds. Packages
with uninterpretable tables or tables beyond 16 MiB are not
reported. A subclass with another name whose data cannot be read is not
reported. An extra `*SoundWave` export next to an ordinary SoundWave whose data
cannot be read is reported separately while the readable sound remains listed.
A saved scan reusing an unchanged archive does not list
it again or produce a new report until a fresh scan. No real game with sounds
in levels or SoundWave subclasses has been seen. These reporting choices are
implementation choices by the agent session, not maintainer decisions.

UE4 Opus uses FFmpeg's `libopus` decoder through PyAV. The reader drops the
first eighth of the first packet's decoded frames, following vgmstream r2168.
The trim rule, decoder choice, and scope limits are implementation choices,
not maintainer decisions. Loose cooked files, UE5 cooked packages in legacy
pak, other legacy versions, ADPCM, PCM, Bink, RADA, UE4 Opus with more than
two channels, and UE4 IoStore are outside this slice. Format facts were checked
against vgmstream r2168's ISC-licensed `ue4opus.c` and
`ffmpeg_decoder_custom_opus.c`; no code was copied. The package layout was
checked against installed games; no Unreal Engine source was copied.

## SEAD banks in cooked assets (#408)

The pak reader also recognizes a SEAD bank (`sabf` or `mabf`) inside a `.uexp`
entry when a same-stem `.uasset` is present in that pak. Recognition requires a
little-endian bank whose complete 16-byte header lies within the first 16 KiB
of `.uexp` and which declares that it ends exactly four bytes before the entry
ends. The cooked package tag occupies those final four bytes. The identity is
`pak:<archive>::<path>.uexp::0/<n>`. A bank that does not meet these structural
conditions is silently not listed; assets that only reference audio stored
elsewhere list nothing. IoStore behavior is covered in the [SEAD cooked-assets
section](unreal-iostore-reading.md#sead-banks-in-cooked-assets-408). The whole `.uexp` is copied
once to list and copied again when its sound is read.

No user interface uses this scan yet; `muteinous diagnose` is a diagnostic
command that prints skipped notes. Tests use synthetic archives and do not
establish behavior on every real archive.
