# Reading and writing Microsoft XACT wave banks — Issues #400, #504

Issue #400 adds support for little-endian `WBND` XACT wave banks using the
supported tool versions 35–46 (with header versions 42–44). Entries are
identified by their zero-based wave index; bank and XSB names are not used.
Compact bank entries are supported. Listing reads the header, bank metadata,
entry table and optional xWMA seek tables, not wave-data payloads. Banks can
be scanned loose or inside supported archives.

PCM 8-bit/16-bit and Microsoft ADPCM entries are presented to the existing
WAV readers. xWMA (WMA v2 and WMA Pro) is decoded in-process with PyAV.
No dependency is added and vgmstream is not required. An xWMA sound
that decodes shorter than the bank says keeps the shorter length
([maintainer decision](architecture/decisions-amendments-december.md#amendment-2026-12-30-keep-short-xwma-audio-at-its-decoded-length-400));
a longer one is trimmed to the bank's length.
XMA/XMA2, big-endian
Xbox 360 banks, original Xbox versions 1–3 (including Xbox ADPCM), other tool
versions, and malformed or over-limit entries are reported rather than
silently skipped. The normal audio-size limits apply.

Testing used synthetic fixtures only; no real game bank was tested. WMA v2
decoding was checked on hand-built silent packets for framing, output format,
and trimming, not audible content. WMA Pro was checked only through decoder
setup; no WMA Pro audio has been decoded.

## Writing censored audio back

The developer install CLI can silence selected entries only in loose
little-endian wave banks, and only when their stored format is PCM 8-bit,
PCM 16-bit, or Microsoft ADPCM. Entries stored as xWMA or XMA, big-endian and
original Xbox banks, and banks inside archives are not writable. The existing
PCM WAV writer handles PCM; the existing ADPCM WAV writer handles Microsoft
ADPCM. ADPCM re-encodes touched blocks and is lossy. No other codec is
introduced.

The bank is staged at its original size. Only selected entries' wave bytes
change; the header, entry table, seek tables, names and loop points remain
untouched. Rate, channels and sample count are preserved. Staging is re-read
and checked for the same size and listing, identical bytes outside patched
entries, and patched bytes matching the verified censored audio. The shared
installer replaces the original bank after saving it for Restore. There is no
mod-file route, so this in-place replacement is experimental.

Before writing, every entry with the same stored format and byte-identical data
in any loose bank in the game folder, including the same bank, must be among
the selected lines. Otherwise the line is blocked as `other-copy`. Partially
overlapping entries are refused. An unreadable file, a bank whose tables cannot
be read, a truncated entry table, a big-endian bank, a PCM or ADPCM entry
pointing outside the bank, or a recognized archive or bundle that could hide a
bank blocks all XWB lines as unchecked. Every other nonempty entry is compared
by its stored format, length, and bytes, whether or not that entry can be
decoded. This does not find the same recording stored differently (including
different encoding, padding or trimming), in loose audio files, or inside
unrecognized file kinds.

The reader revision advanced from 3 to 4 because MS ADPCM entries with more
than 32 samples per block had been reported as damaged due to a fixed block
sample count in the constructed header. Saved results are read again at the
new revision.

Synthetic fixtures only: no real bank was tested and no game has been confirmed
to accept a changed bank. In the one-PC check recorded in #400, no loose `.xwb`
file was found.

Format references (facts only; no code copied):
[DirectXTK WaveBankReader.cpp](https://github.com/microsoft/DirectXTK/blob/main/Audio/WaveBankReader.cpp)
and [vgmstream xwb.c](https://github.com/vgmstream/vgmstream/blob/r2168/src/meta/xwb.c).
