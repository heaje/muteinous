# Reading and writing Wwise media — Issues #232, #469

This guide covers loose Wwise `.wem` media and media indexed by Wwise sound
banks (`.bnk`) and packages (`.pck`). The [installation scanning guide](scanning.md)
describes the bounded, read-only scan contract.

Container formats are recognized from `BKHD` and `AKPK` content, with `.bnk`
and `.pck` used as fallback claims. A suffix claim with another magic is
unsupported. Banks list indexed `DIDX` media in `DATA`; packages list streamed,
external, and bank entries. Media inside package banks is indexed as bank
media. A prefetch copy is not a complete sound. Zero-size entries are ignored.
A malformed container index fails the container, while a bad individual sound
or embedded bank is reported against that sound or bank and does not hide other
package entries. Bank media that is not RIFF audio is reported as unsupported.
An individual streamed or external package sound whose declared range extends
past the end of the container is reported as malformed; the container and its
other entries remain available.

Inside ZIP and VPK archives, Wwise bank/package sounds preserve their reader key
after the entry name (for example, `zip:voices.zip::v.bnk::123` or
`zip:voices.zip::v.pck::bank:English:1:2`). Plain entries beginning with a
claimed bank entry name plus `::` are refused to avoid identity conflicts.
Missing decoders inside an archive fail only the affected bank or sound.

Stable identities do not include offsets: bank media uses its decimal media
ID; package streams and external media use `stream:{language}:{id}` and
`external:{language}:{id}`; package bank media uses
`bank:{language}:{bankid}:{mediaid}`. Package language names are identity
labels only; no language evidence is derived from the package language map,
and event names are not resolved.

## Recognition and reading

Audio candidates are identified by content first and suffix second; `.wem` is
the fallback claim when content does not identify a format. WEM content is
recognized from a RIFF/RIFX WAVE or XWMA header and `fmt ` chunk with a
Wwise-specific codec tag or one of the supported Wwise format-tag/size
combinations. A generic PCM WAV `fmt ` chunk is not enough. The WEM structure
check validates chunk extents, the format tag, and a nonempty data chunk; it
does not validate codec payloads.

The WEM reader stages the exact source bytes privately, observes each source
byte once, and decodes through vgmstream. It returns bounded PCM blocks and
preserves loop metadata when reported. A default WEM format has no decoder:
opening a recognized WEM reports that the decoder is unavailable. Callers can
provide a decoder through `wem_format(decoder)` or use
`audio_formats(decoder=...)`; `audio_formats()` without an argument leaves WEM
decoding unavailable.

Because the decoder is carried by the format list, pass the same
`audio_formats(managed_decoder(store.resolve))` list to `submit_scan`,
`submit_speech_analysis`, and `InstallationPersistence` when used; otherwise
the default list reports WEM as decoder-unavailable.

## vgmstream acquisition

`VgmstreamStore.request()` returns the approval request for vgmstream r2168:
the upstream GitHub release URL, version, licences, unresolved-rights note,
Windows x64 platform, download size (4,574,355 bytes), and unpacked size
(11,001,512 bytes). Approval is explicit; the developer [download command](download-command.md)
can grant it for one invocation. Download is never automatic.

`VgmstreamStore.download(approval)` accepts a matching approval, downloads the
upstream ZIP, verifies the pinned SHA-256
`692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229` before
extraction, and safely extracts only the expected flat archive members:

- `avcodec-vgmstream-63.dll`
- `avformat-vgmstream-63.dll`
- `avutil-vgmstream-61.dll`
- `COPYING`
- `libcelt-0061.dll`
- `libcelt-0110.dll`
- `libmpg123-0.dll`
- `libspeex-1.dll`
- `libvorbis.dll`
- `README.md`
- `swresample-vgmstream-7.dll`
- `USAGE.md`
- `vgmstream-cli.exe`

If the install's staging folder cannot be removed, the install result or failure
is kept, one warning is logged and the folder is left in place.

The binary is not shipped or re-hosted. `resolve()` returns the executable path
when it exists in the managed install; it does not re-verify the installed
files. Muteinous does not verify the identity or version of a copy the user
supplies; the user is responsible for it. Acquisition and resolution are
supported on Windows x64 only.

## Process limits and refusals

`managed_decoder(resolve)` supplies the lazy decoder factory used by a format
descriptor. The wrapper runs vgmstream as a separate process in a private
temporary directory, with no stdin, bounded stdout/stderr reports and decoded
WAV size, a 300-second default timeout, cooperative cancellation, and child termination
on cancellation or timeout. The WAV header and exact PCM data size are checked
before use; PCM is copied into a temporary file and exposed in bounded blocks.
If a temporary directory cannot be removed, the read keeps its result or failure
kind; one warning naming the directory and error is logged to stderr only, not
included in job results, and the `muteinous-decoder-` directory is left in place.

The WEM reader refuses media over 512 MiB by default, malformed or incomplete chunk
structures, including declared audio data extending beyond the available bytes
(as can occur in an incomplete prefetch copy), big-endian RIFX, unsupported
codec tags, and invalid decoder results.
The wrapper also refuses oversized output and reports, unsuccessful process
exit, or invalid WAV/metadata. Reaching the 300-second default time limit or the fixed 2 GiB
decoded-output limit is reported as unsupported, naming the limit, for Wwise
media and banks read through vgmstream. A slow machine can hit the time limit
on valid media. Other decoder failures, including oversized reports, are
reported as unsupported, not malformed. The structure check does not validate
codec payloads. vgmstream can report success for damaged payload data, so damage
inside a structurally complete file may decode to silence or noise without an
error. The wrapper itself does not assume Wwise: the WEM reader rejects media
that vgmstream does not identify as Wwise. See
[size and time limits](scanning.md#size-and-time-limits) for configurable
limits.

Entries saved as malformed by an earlier version keep that record until the
next scan, which decodes failed entries again; there is no migration.

Each sound is decoded in its own decoder process. Large packages, including
those with many thousands of sounds, can therefore take a long time. Container
indexes are read without copying the whole container into memory. Speech
analysis fingerprints the container once per job and verifies each exact sound
range again when opening it.

Archive bank entries are limited to 2 GiB by default (rather than the 512 MiB
default plain-audio limit) and count toward the 32 GiB default archive total. A bank entry is copied to a
private fixed-name temporary file twice in each scan run and each speech run:
once to list and once for that run's reading pass (speech lists the archive
again). Rescanning an unchanged archive with no prior failures reuses its
results without copying bank entries. After a failure, the archive is listed
again (copying bank entries as needed for listing), and only sounds without
reusable results are read. While a sound is read, temporary disk use can
include the copy of the archive entry, the decoder's own copy of the bank or
media, and the decoded audio, which is briefly held twice and is often much
larger than the bank. Each speech worker can need this at the same time.
Temporary-space checks and their advisory limits are described in
[temporary-space policy](storage-foundation.md#temporary-space-for-scan-and-speech-282). Copies are cleaned
on success, error, and cancellation.

Synthetic tests use a stand-in decoder; they do not show that real Wwise audio
decodes correctly. CI never downloads vgmstream.

## Chained streams

A file containing back-to-back complete RIFF/WAVE Wwise streams is listed as
individual sounds when content recognition identifies a chain, regardless of
its suffix. The segment IDs are
`wwise-chain:<path>::<0-based stream number>`. A single-stream file remains an
ordinary WEM sound with its existing `wem:` identity. Every stream must be
complete and the streams (with optional single zero-byte RIFF padding) must
fill the file exactly; otherwise the whole chain is refused. Big-endian RIFX
streams are unsupported. Chains in a context that expects one sound, such as
an archive entry, are refused rather than read as only their first stream.
Each stream is subject to the WEM `max_sound_bytes` limit.

## Writing censored audio back

The developer install CLI can prepare and apply silence censorship to Wwise
sounds that are already uncompressed 16-bit PCM, and—only with
`--experimental-wwise-vorbis`—to supported compressed Vorbis packets. The
compressed path silences packets covering a censored word by zeroing their
contents except the mode number. It does not decode to PCM for editing or
re-encode. File size, offsets, tables, seek data, and all other bytes stay
unchanged. The option is off by default. This is an experimental implementation
direction, not proof that a game accepts the result; the maintainer's decision
is to try in-place silencing first, and a real-game test still needs separate
approval.

Compressed writing is limited to the current RIFF little-endian layout:
format tag `0xFFFF`, a `0x42`-byte `fmt ` chunk, modified packets with 2-byte
size headers, and two different block sizes. Older `vorb`-chunk layouts,
standard-packet layouts, equal-block-size files, RIFX, and other codecs are
refused. Missing vgmstream also refuses the line: byte checks alone cannot show
that the word is silent. Staged output is independently byte-checked; complete
copies are decoded before and after with vgmstream to check silence inside the
word and unchanged sound elsewhere. Prefetch copies are byte-checked only.
Synthetic CI tests use a stand-in decoder; the opt-in real-vgmstream check uses
synthetic files only.

Supported target locations include loose `.wem` files, back-to-back Wwise
stream files, sound-bank media, and streamed, external, or bank media in
`.pck` packages. The already-uncompressed PCM path continues to accept WAVE
format tags `1` and `0xFFFE` with `fmt ` chunk sizes `0x10`, `0x12`, `0x18`, or
`0x28`. Both paths use the shared installer, which saves originals before
replacement; no Wwise mod-file route is established.

Before preparation, the game folder is searched using file headers and sample
data from same-sized candidates; no whole large file is held in memory.
Identical full recordings must all be among the lines being censored, or the
line is blocked as `other-copy`; identical recordings receive the combined
cuts. A short `prefetch` copy in a bank or package that is a byte-for-byte start
of a recording is censored too. A prefetch matching no full recording, or
matching both a censored sound and a different sound where the result would
differ, blocks. Anything that could hide a copy blocks Wwise lines as
`unchecked-copies`: unreadable files or folders, symbolic links or junctions,
unparseable banks or packages (including big-endian banks and unknown package
versions), `.wem`/`.bnk`/`.pck` files with unrecognised contents, and recognised
archives or bundles (ZIP, VPK, BIF, P3A, FBQ, CRAF, Unreal pak/IoStore/packages,
and Unity), which are not searched. Games with such archives beside loose Wwise
files are therefore refused by default. `--ignore-unsearched-archives` is an
implementation option for the planned test, following a test-plan note on
[#469](https://github.com/heaje/muteinous/issues/469#issuecomment-8258806971);
it allows that test to proceed despite recognized archives/bundles not being
searched for copies, with a warning that the game may still play an unchanged
copy. Unreadable or broken-file refusals remain. No user-facing rule for
unsearchable copies has been decided, and the installer's separate confirmation
for unproven loading still applies. Copies inside unrecognised file kinds, and
re-encoded or resampled versions of the same words, are not found. Blocked
lines can be left out with `--leave-out` or `--leave-out-blocked`.

Evidence is synthetic tests only; no real Wwise file, listening test, or game
was used, and no game has been confirmed to accept the result. This is CLI-only;
there is no desktop UI. Copies inside archives, Wwise sounds stored inside
archives, big-endian media, unsupported Vorbis layouts, and real-game
confirmation remain out of scope.

The maintainer decided on 2026-12-29, in chat relayed by the supervising
session, to keep numbered identities for chained-stream (`.afc`) clips.
Refusal of chains where one sound is expected is an implementation choice made
by the implementing AI agent, not a decision made by the maintainer. Synthetic
tests cover chain recognition, padding, refusal, rescan, and speech-analysis
integration. On one installation, 10,620 `.afc`
files listed and contained 450,782 sounds: 9,953 chains and 667 single-stream
files. One randomly selected sound from each of 200 `.afc` files (chains and
single-stream files alike) decoded as Wwise Vorbis using the pinned vgmstream
r2168. No app screen uses this reader yet. These observations do not establish
listening quality or broad compatibility.
