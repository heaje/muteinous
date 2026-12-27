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
suffix. SEAD banks use `sabf`/`mabf` content and `.sab`/`.mab` suffixes.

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
nonzero cipher value is refused; vgmstream may otherwise decrypt or strip it. Big-endian
SEAD is unsupported. A bank is limited to 2 GiB and a bank to 200,000 sounds.
FSB5 data embedded inside other engine data, rather than starting a file, is
not located by these readers; the separate [Unity reader](unity-reading.md)
supports its documented in-bundle streamed FSB5 layout. Other `.sab` header variants are not read by PyAV or vgmstream and
are reported as unsupported.

Each bank is staged once as a private copy, requiring temporary disk space up
to the bank size; speech analysis may stage several banks at once. Each sound
uses one decoder process, so banks with tens of thousands of sounds can take a
long time. Damage inside a codec payload may decode to silence or noise without
an error. These readers are supported on Windows x64 only. There is no approval
UI.

These bank formats remain unsupported inside ZIP archives; the follow-up is
tracked in [issue #267](https://github.com/heaje/muteinous/issues/267). ZIPs
can still contain supported standalone audio entries; see [ZIP reading](zip-reading.md).

Synthetic tests use a stand-in decoder and do not show that real media decodes.
