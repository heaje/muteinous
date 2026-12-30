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
A SEAD bank with no materials lists no sounds and no problems.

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

SEAD codec 0 sounds are skipped only when both stream and extradata sizes are
zero. Codec 0 with either region present is reported unsupported.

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

## SEAD header variants

A `.sab` or `.mab` file that does not begin with `sabf` or `mabf` is not read as
a SEAD bank and is reported as unsupported ("not a SEAD bank"). The suffix alone
does not make a file SEAD.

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

The same check found 958 other `.sab` files, 36 to 11,016 bytes long, that begin
with a different four-byte identifier. PyAV 19.1.0 and vgmstream r2168 refuse all
of them, and no known audio signature was found inside. That they hold no audio
is inferred, not proven. Their format was not identified.

The same check used the app's own listing on 606 supported ZIP, VPK, BIF, P3A,
pak and IoStore archives and found no `.sab` or `.mab` entries. It could not
check the contents of 578 more files claimed by those readers: 512 pak files
were refused as unsupported and 66 pak and IoStore files were skipped. Archives
the app does not read, including CRAF (#270), were not checked. No file beginning `sabf` or `mabf` was
found under another suffix among 258,157 files.
