# Reading FMOD, FSB, ISACT and SEAD audio — Issue #238

This guide covers FSB banks, FMOD `.bank` files, ISACT `.isb` banks and SEAD
`.sab`/`.mab` banks. The [installation scanning guide](scanning.md) describes
the bounded, read-only scan contract. See [Wwise reading](wwise-reading.md) for
vgmstream acquisition, approval, archive verification and process limits shared
with these readers. A tool copy the user supplies is their responsibility; see
the [D169 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-user-supplied-tool-identity-238).

## Formats and recognition

FSB1–FSB5 banks are recognized by their `FSB1` through `FSB5` content, normally
with an `.fsb` suffix. FSB5 banks may be chained from offset zero, with zero
padding between banks; this is recognized from content regardless of suffix.
An FMOD `.bank` is a RIFF `FEV ` file containing FSB5 payloads in `SND ` chunks.
Project code locates those payloads because vgmstream r2168 did not directly
open the sampled banks. ISACT banks are RIFF `isbf` files with an `.isb`
suffix. SEAD banks use `sabf`/`mabf` content and `.sab`/`.mab` suffixes. SEAD
banks inside CRAF archives are also read; see the
[CRAF reading guide](craf-reading.md).
SEAD banks inside cooked Unreal pak assets are also supported; see the
[cooked-asset section](unreal-pak-reading.md#sead-banks-in-cooked-assets-408).
SEAD banks in IoStore `.uasset` chunks are supported as well; see the
[IoStore cooked-assets section](unreal-iostore-reading.md#sead-banks-in-cooked-assets-408).
SEAD banks with no material entry inside the file, and ISACT banks whose
well-formed chunks contain no sample list, list no sounds and are not failures;
they are remembered like other empty files on rescan. Damaged banks are still
reported. These rules are checked with synthetic files only.

The [approved decoder order](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236)
is PyAV first, followed by vgmstream and then other decoders. PyAV does not
read these containers: its FSB demuxer exposes
only one stream of a multi-sound FSB. The current implementation uses
vgmstream r2168. vgmstream counts and decodes subsongs; project code parses
only enough bank structure to locate slices and refuse encrypted input.

Sound identity is `bank/index`, where `bank` is the 0-based ordinal of the FSB
bank found in the file (0 for FSB1–FSB4, ISACT and SEAD), and `index` is the
decoder's 1-based sound number within it. Identity uses no byte offsets. Names
stored in banks are not used.

## Refusals and limits

The reader refuses encrypted or non-FSB5 FMOD bank payloads, and the encrypted
data flag in FSB3/FSB4. SEAD HCA material with its encryption flag or any
nonzero cipher value is refused; vgmstream may otherwise decrypt or strip it. A bank is
limited to 2 GiB by default and a bank to 200,000 sounds;
see [size and time limits](scanning.md#size-and-time-limits) for configurable
limits.

SEAD codec 0 sounds with zero stream and extradata sizes are left out, not
listed or treated as failures; their count is logged at DEBUG, with no
application logging output configured. Codec 0 with either region present is
reported unsupported. See the
[#374 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-log-empty-sead-placeholder-sounds-at-debug-level-374).

FSB5 data embedded inside other engine data, rather than starting a file, is
not located by these readers; the separate [Unity reader](unity-reading.md)
supports its documented in-bundle streamed FSB5 layout.

Each bank is staged once as a private copy, requiring temporary disk space up
to the bank size for that staged copy; decoded audio needs additional space.
When the first sound is needed, its decode supplies the bank count and is reused
for that sound. Sequential reads may decode a range of up to 32 sounds in one
process; its decoded files can take up to 256 MiB of temporary space, and a
range is only used when that much space is free.
nonsequential reads and any missing or failed range result use the single-sound
path. Speech analysis may stage several banks at once. Damage inside a codec
payload may decode to silence or noise without an error. These readers are
supported on Windows x64 only. There is no approval UI.

ZIP and VPK bank entries use these same bank readers and preserve each reader's
sound key after the stored entry name (for example,
`zip:voices.zip::v.fsb::0/1`). Plain entries whose names begin with a claimed
bank entry name plus `::` are refused to avoid identity collisions. A missing
decoder inside an archive is an unsupported failure for that bank/sound only;
loose bank behavior is unchanged. Each scan run and each speech run copies an
archive bank entry twice in private temporary directories with fixed filenames:
once to list and once for the reading pass (speech lists the archive again).
Rescanning an unchanged archive with no prior failures reuses its results
without copying bank entries. After a failure, the archive is listed again
(copying bank entries as needed for listing), and only sounds without reusable
results are read. While a sound is read, temporary disk use can include the copy
of the archive entry, the decoder's own copy of the bank or media, and the
decoded audio, which is briefly held twice and is often much larger than the
bank. Each speech worker can need this at the same time. Advisory
temporary-space checks and their limits are described in
[temporary-space policy](storage-foundation.md#temporary-space-for-scan-and-speech-282). Copies are cleaned
on all exits.

Synthetic tests use a stand-in decoder and do not show that real media decodes.

## Writing censored audio back

SEAD writing is experimental and supports HCA sounds in little-endian
`sabf`/`mabf` banks (`.sab`/`.mab`): codec 7, HCA versions `0x0101`–`0x0103`
or `0x0200`, constant bit rate, no cipher, and SEAD encryption flag 0. Material
channels, sample rate and length must agree with the HCA header. Ogg Vorbis,
PCM, ADPCM, encrypted, big-endian and v3 HCA are refused. Eligible loose banks
are replaced in place; eligible banks in Unreal paks, whether cooked `.uexp`
assets or direct entries, use the sibling mod-pak route. SEAD banks inside
CRAF, IoStore, ZIP, VPK, P3A or other non-pak archives are not writable.

The writer silences in place; it does not encode or re-encode, use an encoder,
or add a dependency. HCA frames contain 1024 samples. Frames under a censored
span are replaced by silent frames with sync, zero payload and CRC. This may
silence up to about 30 ms on either side of the word. Bank size, codec, rate,
channels, sample count and metadata remain unchanged. The staged bank is
reread: bytes outside replaced frames must match, PyAV's FFmpeg HCA decoder
must decode the replaced frames, censored spans must be exactly zero, and
audio away from the spans must be identical.

Identical frame data found in another bank, loose or in a pak, must be included
among the censored lines or the line is refused. Unreadable files or archives
that could hide a bank refuse the lines; differently stored copies are not
found. A loose bank is refused when the installation also has a pak or another
recognized archive. Many banks are still unwritable because they are inside
archives this writer cannot change. For a writable loose bank, the original is
saved and the bank replaced in place by the shared installer; there is no mod
route for loose banks. Restore puts it back.

For eligible SEAD banks in Unreal paks, whether cooked `.uexp` assets or direct
`.sab`/`.mab` entries, a sibling `<name>_muteinous_999_P.pak` carries the
changed entry. Cooked assets include their `.uasset` and `.ubulk`; source paks
are unchanged. This is the Ogg pak-mod route and one mod pak can hold both
formats. The route is selected from engine files, never a game name.

For SEAD only, a pak with an encrypted index is accepted when the user supplies
the archive key. The generated mod pak is unencrypted and uses a legacy
index. Encrypted entries and signed paks remain refused; Ogg lines still refuse
encrypted indexes. The maintainer allowed this exception on 2027-01-01; see the
[D134 amendment](architecture/decisions-amendments-december.md#amendment-2027-01-01-write-an-unencrypted-sead-mod-pak-for-an-encrypted-index-pak-521).
An earlier maintainer tool's SEAD mod passed an in-game test (#471), and that
tool's unencrypted legacy-index mod pak loaded there. Loading is unproven
elsewhere; the installer asks for confirmation when mod loading is unproven.

**EXPERIMENTAL:** no game has been confirmed to accept Muteinous output. The
earlier maintainer tool's in-game success (#471) was not Muteinous output, and
the in-game test remains open. A small read-only sample held unencrypted HCA
2.0 (mono 48 kHz, stereo 44.1 kHz) and empty placeholders; frame silencing in
memory on 60 streams decoded to exact silence with unchanged audio outside the
margin. No game was changed or run. See the [#521 decision record](architecture/decisions-amendments-december.md#amendment-2026-12-31-silence-sead-hca-frames-in-place-521).

## SEAD header variants

A `.sab` or `.mab` file that does not begin with `sabf` or `mabf` is not read as
a SEAD bank and is reported as unsupported ("not a SEAD bank"). The suffix alone
does not make a file SEAD. A file with either suffix that matches the observed
`YS7_SAI` table layout below is recorded as a quiet skipped note instead; it
remains uninspected.
This exception is described in the [#384 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-quiet-skipped-notes-for-ys7_sai-tables-384).

Big-endian SEAD banks are refused: this reader reads the SEAD bank structure as
little-endian only, so its encryption check cannot inspect them. The pinned
[vgmstream r2168 source](https://github.com/vgmstream/vgmstream/blob/r2168/src/meta/sqex_sead.c)
has a big-endian path; it was not run here.

A read-only check of loose files on one Windows PC (2026-12-29,
[issue #266](https://github.com/heaje/muteinous/issues/266)) ran this reader's
listing, staging, sound counting, encryption check and decoding with vgmstream
r2168 (not a full scan or speech job). It found 731 SEAD banks, all little-endian:
366 `sabf` and 363 `mabf` banks with header version 2, and 2 `sabf` banks with
header version 1. All were listed and counted, and all 805 sounds decoded without
an error: 803 HCA and 2 Ogg Vorbis (the Ogg Vorbis ones in the version 1 banks).
No listening check was made.

The same check found 958 other `.sab` files, 36 to 11,016 bytes long. PyAV
19.1.0 and vgmstream r2168 refuse all of them. A later read-only check examined
these files; see [Other files with a `.sab` suffix](#other-files-with-a-sab-suffix).

The same check used the app's own listing on 606 supported ZIP, VPK, BIF, P3A,
pak and IoStore archives and found no `.sab` or `.mab` entries. It could not
check the contents of 578 more files claimed by those readers: 512 pak files
were refused as unsupported and 66 pak and IoStore files were skipped. Archives
the app does not read, including CRAF (#270), were not checked. No file beginning `sabf` or `mabf` was
found under another suffix among 258,157 files.

## Other files with a `.sab` suffix

A read-only check on the same PC (2026-12-30,
[issue #384](https://github.com/heaje/muteinous/issues/384)) looked at the 958
`.sab` files that are not SEAD banks (699 distinct contents, from four installed
games, all in text folders). Their structure and readable fields show tables of
character behaviour ("AI") rules, not sound banks. The follow-up check below
records what could and could not be established about the unreadable bytes.

- A seven-letter identifier and a zero byte are followed by a four-byte
  big-endian version number: 1 (353 files) or 5 (605 files).
- A header of 36, 40 or 72 bytes is followed by 0, 1, 8 or 9 records of 1,024
  bytes (version 1) or 1,216 bytes (version 5). All 958 file sizes fit this
  exactly. Eight bytes after the version number also look random and were not
  explained (recorded in [issue #384](https://github.com/heaje/muteinous/issues/384)).
- Records hold rule rows with values such as angles and distances. 84% of the
  bytes after the first 16 are zero.
- 694 of the 707 per-game file names match the name of a character model file
  in the same game. One game keeps a copy per language; the copies of all its
  126 names are byte-identical.
- Readable text: none in version 5. In version 1: skill identifiers, condition
  and action names, and developers' notes in Japanese about behaviour. No line
  of dialogue was found.
- Two files also hold, in their last records, part of a list of battle-voice
  clip names and numbers. They do not hold the text of those lines.
- Three files (those two and one more) hold bytes in text fields, and two of
  them also one whole 1,024-byte record, that could not be read as text or as
  rule values. They look random. They may be leftover memory from the tool that
  wrote the files (an inference); this was not established. No decoding of them
  was attempted.

### Follow-up read-only check of the three files

On 2026-12-30, with the maintainer's permission, the three files were read again.
Among the 163 version-1 tables of the one game concerned, exactly three have,
from byte 20 on, a 16-byte aligned window with no zero byte and at least 12
different values that is neither printable ASCII nor decodable as code page
932 (Shift-JIS), even after dropping up to one leading and two trailing bytes.
One is 1,064 bytes (one record); two are 9,256 bytes (nine records).

Outside the two records described next, the odd bytes counted (211 rows across
the three files) fill the last 24 bytes of 32-byte rows. Those rows start with
one of only four 8-byte values (195 of the 211 with the same one). 101 other
rows with those starts hold no such bytes.

The whole record is the seventh of nine and is byte-identical in the two large
files. It has 11 runs of three or more equal bytes, far more than random data
would, so it does not look like well-compressed or well-encrypted data. What it
is was not established. The eighth record's first 640 bytes are also mostly not
readable as text or rule values. Six values that look like memory addresses
follow them. The eighth and ninth records hold 29 distinct voice clip names (8
and 21). This supports, but does not prove, that the unexplained bytes are
leftover memory of the tool that wrote the files.

No Japanese kana text was found anywhere in the three files. 54 samples of
16 bytes from the unexplained bytes were not found in any of the game's 2,774
voice, music, sound-effect and movie files (1.24 GB). A raw byte search would
not find the same content stored differently, for example compressed.

Nothing was decoded or decrypted, no program was examined, nothing was written
to the game folder and no bytes were copied to disk. The bytes remain
unexplained. Nothing found shows sound, dialogue or a text-to-voice link beyond
the known clip-name list, so under the maintainer's decision all tables that
fit the layout are quiet.

### Scan behavior

Scans record a file that fits the layout above as a quiet skipped note; it
stays uninspected. Recognition uses only the identifier, version and size, not
the content and not the game. Real files have not been run through the new
check. A file that does not fit, and any such entry inside an archive, is still
reported. The three files with unexplained bytes are treated the same way as
the others.
