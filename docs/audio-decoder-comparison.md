# Audio format and codec comparison — Issues #64 and #228

**Status:** Research updated 2026-12-23. A narrow in-game PCM replacement test is recorded below. WAVC/ACM reading and content-first audio detection use project code; Ogg Vorbis and Opus decoding use the published PyAV `av` 19.1.0 wheel in process. The maintainer approved this dependency and accepted GPL v3 for the combined installed application; release obligations remain open in the [licensing inventory](licensing-inventory.md). vgmstream r2168 is approved provisionally for on-demand use; the [2026-12-24 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236) widens the existing provisional permission beyond Wwise to formats PyAV cannot read. Hushpatch source was inspected read-only at commit `62c55c4d91fcef3f14a592698acd07e5666fb890`; see the [reuse screening](format-code-reuse.md). Issues [#64](https://github.com/heaje/muteinous/issues/64) and [#228](https://github.com/heaje/muteinous/issues/228) remain open.

## Recommendation and maintainer choices

**Direction — maintainer, 2026-12-23:** #228 uses PyAV `av` 19.1.0, the published PyPI wheel, in process for Ogg/WAVC decoding, under the GPL route for the combined application ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-use-the-published-pyav-wheel-for-ogg-and-wavc-228)). This supersedes the [ready-made LGPL FFmpeg amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-use-a-ready-made-lgpl-ffmpeg-build-64). Wwise reading uses official vgmstream r2168 on demand; general Hushpatch format code may be reused ([permission](architecture/decisions-amendments-december.md#amendment-2026-12-23-reuse-general-format-code-from-hushpatch-under-apache-20-64)). Writing Wwise audio as PCM with a bank patch remains intended, not adopted.

**Recommendation — Inferred:**

1. Read Wwise audio with vgmstream as a separate executable.
2. Write censored Wwise lines as PCM `.wem` plus a bank patch, only after the gate below.
3. Port general format code under the reuse permission.
4. Use the same PyAV wheel for MP3, AAC, FLAC and WMA decoding when needed; PyAV now decodes MP3 (#236), while AAC, FLAC and WMA remain recommendations, not implemented. It supplies Ogg Vorbis/Opus decoding for #228. The separate ready-made LGPL FFmpeg direction is superseded for #228.
5. Project code owns containers and PCM, retaining original block size and custom chunks, plus content detection and WAVC wrapper validation. For MS/IMA ADPCM WAV reading, project code parses the container and PyAV decodes the audio (#236); ADPCM writing is not implemented and remains a recommendation. PyAV handles the audio decode; no project ACM decoder is retained.
6. Add a narrow extra library only when a real requirement shows a gap. Keep project-owned Ogg page validation for strict refusal.

**First gate (partly verified; narrow test only):** on 2026-12-23 the maintainer ran an authorized test on one installed Wwise Vorbis title and heard replacement audio in game. The test covered streamed media only, with a PCM extensible (`0xFFFE`) header and the soundbank plugin id patched to PCM; a temporary script was used, not Hushpatch's Apply. This is evidence only for that tested case, not general native or engine compatibility. An unpatched bank, a plain (non-extensible) header, prefetched or in-bank media, full-length replacements, and other titles were not tested. Hushpatch's Apply still refuses before changing anything, because the role verification its Apply step requires is never recorded (**Verified** by source reading; the refusal was also observed on a real install). Loader/engine compatibility remains open outside the tested case, and D135 requires fresh approval for each further test attempt.

**Limits on that direction:**

1. **Rights:** the G.719 and Wwise-codebook questions are accepted for this provisional use, not resolved (see the release section).
2. **Bank media writing:** most observed Wwise Vorbis is in banks and packages. Hushpatch has AKPK v1 read/rebuild and BKHD/HIRC read, but no general BKHD writer, and two of its three Wwise paths skip bank-stored or prefetched voices. Rewriting bank audio is new work.
3. **Same-codec silence:** silence is D179's default, and packet silencing keeps the codec, matching D05's preference to avoid extra loss. Vorbis packets can produce zero output when the floor “nonzero” bit is 0 (**Verified**; [floor 1](https://github.com/xiph/vorbis/blob/v1.3.7/doc/07-floor1.tex), [codec](https://github.com/xiph/vorbis/blob/v1.3.7/doc/04-codec.tex)). Limits: block precision and neighbour overlap; floor-0 streams differ; silence only, not a beep. Wwise needs separate work.
4. **Encoders:** Wwise Vorbis and Opus candidates exist but are new and untested, so “only Audiokinetic can encode” is not established. See the tooling table.

**Write policy — Inferred:** write the same codec only where an encoder with clear rights exists; otherwise refuse. A per-engine substitute such as PCM for middleware Vorbis remains a possible approach, not generally verified by the narrow test above, and requires applicable native and engine compatibility. Encrypted banks, streams and packages remain unsupported; do not circumvent encryption.

**Suggested order — Inferred:** port the Wwise reader and bank-patch code; write the still-missing bank media writer; then Wwise Vorbis packet silencing, FSB5 parsing and silencing, the larger security-sensitive Unreal archive reader, and the remaining container parsers with their attribution notices. The narrow in-game PCM test is recorded above; broader acceptance remains unverified.

**Open maintainer choices:**

- Whether and how to run further in-game tests; authorize each attempt under D135.
- Whether to try Wwise Vorbis packet silencing.
- The ready-made LGPL FFmpeg direction is superseded for #228. Whether PyAV is bundled in a future frozen app or installed as a dependency remains subject to the release gate; other tool delivery remains open.
- Which formats must be writable first.
- Later encoder candidates and patent-encumbered encoders.
- Authorize synthetic-fixture candidate runs under #64; execution needs separate authorization.

**Coordinator's reading of the #232 addendum (not the maintainer's words):** It extends the provisional rights-question acceptance for the pinned vgmstream r2168 binary and on-demand Wwise reading to its ATRAC9, G.722.1 and Bink Audio decoders. The questions remain unresolved; the acceptance does not cover shipping, re-hosting or porting decoder code.

## What the earlier project already does

- Reads Wwise Vorbis through pinned vgmstream-cli r2117; PCM and bank-patch writing exists in code, but Apply currently refuses and cannot install a result.
- Reads and rebuilds AKPK v1; reads BKHD/HIRC but has no bank media writer.
- Reads some Unreal pak archives; IoStore uses an external tool.
- Silences Ogg Vorbis, FSB5 Vorbis and CELT, raw Opus and Bink Audio packets; evidence is decoder/synthetic checks only.

The only Wwise edit heard working in a game is the narrow PCM test above; no broader acceptance is established.
The only brief in-game “OK” note that may involve packet silencing gives no mechanism, date or commit and most likely refers to raw Opus (**Inferred**).

## vgmstream r2168 release

The [r2168 release](https://github.com/vgmstream/vgmstream/releases/tag/r2168) was latest on 2026-12-23. Its Windows x64 zip is approved provisionally for on-demand use for Wwise reading. The [2026-12-24 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236) widens the existing provisional permission beyond Wwise to formats PyAV cannot read. The release is not immutable; verify the published digest before extraction.

| Zip entries | Notes |
| --- | --- |
| `vgmstream-cli.exe` | vgmstream CLI; own `COPYING` is ISC-style. |
| `avcodec-vgmstream-63.dll`, `avformat-vgmstream-63.dll`, `avutil-vgmstream-61.dll`, `swresample-vgmstream-7.dll` | FFmpeg; LGPL 2.1 default. GPL is disabled and no nonfree option is enabled. `libopus` is enabled without a separate Opus DLL; static linking is **Inferred**. |
| `libvorbis.dll`, `libmpg123-0.dll`, `libcelt-0061.dll`, `libcelt-0110.dll`, `libspeex-1.dll` | BSD-style libvorbis/CELT/Speex; LGPL mpg123. |
| `COPYING`, `README.md`, `USAGE.md` | Zip has no third-party licence texts or source. |

**Verified:** exactly 13 entries, matching [`msvc-build.ps1`](https://github.com/vgmstream/vgmstream/blob/r2168/msvc-build.ps1). No `libg719_decode.dll` or LibAtrac9 DLL. G.719 is now source inside vgmstream; the header of [`g719_dec.c`](https://github.com/vgmstream/vgmstream/blob/r2168/src/coding/libs/g719_dec.c) says it follows a version decompiled from game executables that is very similar to the ITU reference decoder; its compilation into the CLI is **Inferred**. The Wwise codebooks are mentioned in [`vorbis_codebooks_wwise.h`](https://github.com/vgmstream/vgmstream/blob/r2168/src/coding/libs/vorbis_codebooks_wwise.h), which says they were extracted from the Wwise SDK by ww2ogg. **Coordinator's reading of the #232 addendum (not the maintainer's words):** it extends acceptance of the rights questions for this use to the ATRAC9, G.722.1 and Bink Audio decoders. Those questions remain unresolved, and the same binary/on-demand/Wwise/Windows-x64-only scope applies. The response does not cover shipping, re-hosting or porting decoder code. Third-party licence files are in [`ext_libs/licenses/`](https://github.com/vgmstream/vgmstream/tree/r2168/ext_libs/licenses), not the zip. **Later amendment:** the [2026-12-24 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236) widens the existing provisional permission beyond Wwise.

**Pin:** `vgmstream-win64.zip`, SHA-256 `692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229` (GitHub-published digest), 4,574,355 bytes. Windows x64 only; other platforms undecided. D169 consent must state licences and approximate 4.6 MB download / 11 MB unpacked size. Download from upstream after consent, verify the pin, and do not ship or re-host. Shipping or re-hosting is outside this exception.

## Wwise tooling online

| Tool | Does | Licence | Usable here |
| --- | --- | --- | --- |
| vgmstream r2168 | Decode; see release review above. | ISC-style notice and bundled terms | Provisionally approved and implemented for on-demand Windows x64 Wwise reading; the [2026-12-24 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236) widens permitted use to formats PyAV cannot read; not shipped or re-hosted. |
| [ww2ogg](https://github.com/hcs64/ww2ogg) | Wwise Vorbis to Ogg. | BSD-3-Clause | Codebook provenance **Unverified**. |
| [wwiser](https://github.com/bnnm/wwiser) and [wwiser-utils](https://github.com/bnnm/wwiser-utils) | Bank inspection/utilities. | No licence file found. | Do not reuse. |
| [wwiseutil](https://github.com/hpxro7/wwiseutil) | Bank/package editing. | GPL-3.0 | Last push 2018; not a project-code candidate. |
| [bnkextr](https://github.com/eXpl0it3r/bnkextr) | Bank extraction. | Own `LICENSE.md`; README offers MIT or public domain. | Review terms if used. |
| [wav2wem](https://github.com/pas2k/wav2wem) | Wwise Vorbis encoder. | GPL-2.0 | Very new; untested. |
| [wemenc](https://github.com/dloebl/wemenc) | Wwise Opus encoder using FFmpeg libopus. | MIT | Very new; untested. |
| Audiokinetic authoring application | Official Wwise encoder. | Per-title/per-platform; free Indie tier up to $250K production budgets ([pricing](https://www.audiokinetic.com/en/wwise/pricing/for-games/)). | **Verified** for pricing page; agreement unread. Third-party-game end-user conversion is **Unverified**; manual install required. |

Labels used below:

- **Verified** means the linked primary source was read.
- **Inferred** means a conclusion follows from cited facts but is not directly
  established by them.
- **Unverified** means not checked. Keep these as open work, not assumptions.

**Verified:** Windows Media Foundation offers AAC/MP3/WMA codecs, but Windows
N editions may lack it without the media pack. This is an OS codec route, not
a uniform shipped component. [Supported formats](https://learn.microsoft.com/en-us/windows/win32/medfound/supported-media-formats-in-media-foundation).

## Formats seen in installed games

**Survey:** read-only header survey, 2026-12-23. Identification was from
headers only; nothing was decoded. Presence does not prove that a stream
contains speech. Hushpatch separately reads some Unreal pak archives.

- The most common format seen: Wwise Vorbis, mostly as entries inside Wwise
  banks and AKPK packages, and also as loose WEM. Bank entries can be prefetch copies of
  streamed media.
- Widely present: integer PCM WAV (8/16/24-bit); Ogg Vorbis; Ogg Opus; MP3;
  FMOD FSB5 Vorbis (in FMOD banks and embedded in Unity resource files).
- Also present: FSB5 CELT, FSB5 IMA ADPCM and PCM16, FSB4 (codec not parsed),
  WAVC, raw Interplay ACM, IMA ADPCM and MS ADPCM WAV, ATRAC9 in RIFF, RIFF
  with an extensible header whose sub-format was not resolved, and ISACT banks.
  One Wwise bank media sample had a compact 24-byte `fmt` chunk without a full
  sub-format GUID, consistent with Wwise PCM (**Inferred** for that sample
  only; other such entries not checked).
- `.wav` names can contain Ogg Vorbis or WAVC. The current PCM reader also
  rejects IMA/MS ADPCM, ATRAC9 and Wwise Vorbis WAV files.
- ZIP-format game archives hold Ogg Vorbis and PCM WAV; some entries could not
  be read.
- Video with audio tracks includes Bink (DCT audio) and MP4/ISO BMFF with AAC or LPCM. A limited targeted check found Opus
  and Vorbis audio tracks in Matroska/WebM; it was not exhaustive. ASF (WMV)
  audio codecs remain unidentified. Speech can sit in video, which this audio
  matrix does not solve; video rewriting is out of scope. Bink packet silencing
  exists in prior-project code; a general open writer is not established.
- `.pck`, `.sab` and Unity resource files include unidentified formats
  (vendor-specific or not audio).
- **NOT SEEN:** contents of Unreal PAK/IoStore UCAS, Unity bundles
  and assets, and other large unrecognised files. These containers may hold
  formats not listed here; their contents remain unknown without extractors,
  which were not downloaded or built.

## Format matrix

“Read” and “write” mean codec capability, not complete container preservation.
Unless explicitly noted, a library licence applies to that library; actual
artifact contents and redistribution still need review. Verified claims link
the primary source read.

### MP3

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1; libsndfile includes MPEG layer III support. [FFmpeg codecs](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [libsndfile WAV writer](https://github.com/libsndfile/libsndfile/blob/1.2.2/src/wav.c) | **Verified:** FFmpeg external libmp3lame (LGPL); no native FFmpeg MP3 encoder. libsndfile bundle statically includes LAME; exact wheel revision is **Unverified**. | Adapter owns original container, metadata and loop points. FFmpeg does not rebuild arbitrary game containers. |

### FLAC

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1; Xiph libFLAC. [FFmpeg codecs](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [libFLAC](https://github.com/xiph/flac/tree/1.4.3) | **Verified:** FFmpeg native encoder and libFLAC; libFLAC libraries use BSD-style terms. | Preserve any game-specific wrapper and metadata in the adapter; standard FLAC stream encoding alone is insufficient. |

### Ogg Vorbis

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 and Xiph libvorbis. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [Vorbis v1.3.7](https://github.com/xiph/vorbis/tree/v1.3.7) | **Verified:** FFmpeg native encoder (experimental, stereo only) or libvorbisenc; Xiph BSD-style terms. | Adapter owns Ogg and any nonstandard codebooks, metadata, loops and seek data. Strict Ogg page validation stays project-owned. FSB/Wwise variants need their middleware container/codebook handling; table rights **Unverified**. |

### Ogg Opus

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 and libopus packet decoder. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [libopus v1.6.1](https://github.com/xiph/opus/tree/v1.6.1) | **Verified:** FFmpeg native encoder (experimental) or libopusenc (BSD-3-Clause). [libopusenc](https://github.com/xiph/libopusenc) | libopus handles packets, not Ogg; adapter owns pre-skip, end trim, gain, mapping and stream container. Wwise variants may use custom framing. |

### PCM WAV

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 and libsndfile. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [libsndfile WAV](https://github.com/libsndfile/libsndfile/blob/1.2.2/src/wav.c) | **Verified:** both; project code can write PCM. | Project adapter preserves custom chunks, loop points and metadata. FFmpeg WAV writer does not write `smpl` or `cue` chunks. |

### MS ADPCM

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 and libsndfile. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [libsndfile WAV](https://github.com/libsndfile/libsndfile/blob/1.2.2/src/wav.c) | **Verified:** FFmpeg native and libsndfile. FFmpeg encoder block size must be a power of two. | Project adapter must retain original block size and custom chunks; FFmpeg cannot reproduce every block size. |

### IMA ADPCM

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 and libsndfile for WAV IMA. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [libsndfile WAV](https://github.com/libsndfile/libsndfile/blob/1.2.2/src/wav.c) | **Verified:** FFmpeg native and libsndfile. FFmpeg encoder block size must be a power of two. | Project adapter must preserve original block size and custom chunks; formats beyond WAV need per-engine handling. |

### WAVC / ACM

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** PyAV 19.1.0 reads Ogg and WAVC/ACM in process; WAVC content detection and wrapper validation remain project code. FFmpeg n9.1 and vgmstream also read ACM. [PyAV wheel](https://pypi.org/project/av/19.1.0/), [FFmpeg ACM demuxer](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/acm.c) | No verified open encoder in FFmpeg. **Verified:** [ipsdoc](https://github.com/BGforgeNet/ipsdoc) says it writes lossless ACM/WAVC, but is GPL-3.0; not adopted. | WAVC wrapper and ACM header fields agreed in installed files checked; broader wrapper semantics and channel authority remain unverified. |

### AAC

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 native AAC decoder. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c) | **Verified:** FFmpeg native AAC encoder; external libfdk_aac is nonfree in FFmpeg and not redistributable as an FFmpeg build. [configure](https://github.com/FFmpeg/FFmpeg/blob/n9.1/configure) | Adapter owns game framing and metadata. Do not assume standard AAC muxing reconstructs game containers. |

### WMA v1/v2

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 decoders. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c) | **Verified:** FFmpeg native wmav1/wmav2 encoders. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c) | Adapter owns WMA stream placement and game metadata; no general game-container rebuild claim. |

### WMA Pro / Lossless / Voice

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 decoders for Pro, Lossless and Voice. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c) | No verified clear-rights encoder. | Decode only in recommendation; adapter owns stream/container metadata. |

### XMA / xWMA

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 XMA decoder and xWMA demuxer; vgmstream reads both. [FFmpeg codecs](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [formats](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/allformats.c) | No verified open encoder. | FFmpeg has no xWMA muxer; no XMA/game container writer established. Adapter owns wrappers and metadata. |

### ATRAC (1/3/3+ vs 9)

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 decodes ATRAC1, 3, 3+, 3+ lossless and 9; vgmstream also reads ATRAC families. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c) | **Verified:** [atracdenc](https://github.com/dcherednik/atracdenc) is LGPL-2.1 and encodes ATRAC1/3-family; no ATRAC9 encoder verified. ATRAC9 decoder [LibAtrac9](https://github.com/Thealexbarney/LibAtrac9) is MIT; rights to reverse-engineered material remain a blocker. | Adapter owns game wrappers, metadata and seek structures; codec capability does not establish container writing. |

### Bink audio

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 Bink audio decoders and Bink demuxers; vgmstream reads it. [FFmpeg codecs](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [formats](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/allformats.c) | No established general open encoder. Prior-project packet silencing is a narrow no-re-encode operation; in-game effect is **Unverified**. | FFmpeg has no Bink muxer; full container reconstruction remains unestablished. |

### FMOD FSB / bank (including FADPCM and CELT)

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** vgmstream reads FSB4/FSB5 and FEV banks, including FADPCM and CELT; FFmpeg has an FSB demuxer. [vgmstream formats](https://github.com/vgmstream/vgmstream/blob/r2168/doc/FORMATS.md), [FFmpeg formats](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/allformats.c) | No maintained open FSB writer verified. Official FMOD FSBank is vendor-licensed; app redistribution is not established. Old libcelt is a possible narrow read gap filler; no encoder recommendation established. [FMOD licensing](https://www.fmod.com/licensing) | Adapter owns FSB/bank structure, subsound metadata, loops and rebuild. FFmpeg has no FSB muxer. |

### Wwise WEM / BNK / PCK

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** vgmstream reads WEM/BNK and custom Vorbis/Opus/ADPCM variants; FFmpeg covers standard codecs. `.pck` support is **Unverified**. [vgmstream formats](https://github.com/vgmstream/vgmstream/blob/r2168/doc/FORMATS.md) | Open Wwise Vorbis and Opus encoder candidates exist but neither is tested. Wwise Authoring terms and conversion rights for third-party games are **Unverified**. | Adapter owns WEM/BNK/package and custom codebook/seek data. PCM substitution plus HIRC patch exists in prior-project code; the narrow in-game result is described above. A bank media writer is new work, and broader loader/engine compatibility remains open. |

### CRI HCA / ADX

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** FFmpeg n9.1 decoders and vgmstream readers. [FFmpeg](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [vgmstream formats](https://github.com/vgmstream/vgmstream/blob/r2168/doc/FORMATS.md) | **Verified:** FFmpeg native ADX encoder; [VGAudio](https://github.com/Thealexbarney/VGAudio) (MIT, C#) has HCA/ADX encoders, last pushed 2023. | Adapter owns CRI wrappers, metadata and package structures. FFmpeg demuxes HCA/ADX but no general game-container writing is established. |

### XACT

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** vgmstream reads XWB; XACT coverage is based on its format list. [vgmstream formats](https://github.com/vgmstream/vgmstream/blob/r2168/doc/FORMATS.md) | No verified open XACT container writer. Codec writers are not equivalent to XACT bank writing. | Adapter must own XACT container and metadata; write support unverified. |

### Creative ISACT sound bank

| Read by | Write by (library and licence) | Container rebuild |
| --- | --- | --- |
| **Verified:** vgmstream reads RIFF-form `isbf` banks with PCM8/PCM16, Xbox IMA, Vorbis and XMA1; one codec branch delegates to an MSF reader. [vgmstream r2168 ISB reader](https://github.com/vgmstream/vgmstream/blob/r2168/src/meta/isb.c) | No open ISACT writer verified. | Adapter must own ISACT RIFF chunks, subsongs and metadata; no writer verified. |

**Inferred:** lossy rewriting does not preserve all original stream properties
by itself. Encoder delay/padding can change sample count for MP3, AAC, Vorbis
and Opus; verify exact count after writing. Project code must write back loop
points and custom chunks. Original encoder quality settings are not
recoverable exactly.

## Candidate components

| Candidate | Coverage and writing | Licence | Shipping without manual installs |
| --- | --- | --- | --- |
| LGPL FFmpeg (historical research; superseded for #228) | **Verified:** broad standard and game-codec decode; standard Vorbis, Opus, MP3, AAC, FLAC, WMA v1/v2 and PCM/ADPCM writing with eligible encoders. Build includes libvorbis, libopus and libmp3lame. It cannot read Wwise Vorbis, FSB5 Vorbis or FSB CELT; its FSB demuxer handles only FSB3 PCM16/IMA WAV/PSX ADPCM/THP ADPCM and FSB4 XMA2/THP ADPCM. It has no FSB, Bink or xWMA muxer. [n9.1 FSB demuxer](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/fsb.c), [codec registry](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/allcodecs.c), [formats](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/allformats.c) | LGPL 2.1+ by default; `--enable-gpl` makes GPL, nonfree builds cannot be redistributed. libmp3lame, libopus and libvorbis are not in FFmpeg's GPL/version3/nonfree lists. A separate executable still carries obligations. [FFmpeg legal](https://ffmpeg.org/legal.html), [configure](https://github.com/FFmpeg/FFmpeg/blob/n9.1/configure) | The ready-made build direction is superseded for #228. No FFmpeg build is selected. D169 still permits existing or explicitly selected user tools. The runtime dependency for #228 is PyAV `av` 19.1.0; its distribution obligations remain open. |
| Xiph libraries | libvorbis/libvorbisenc, libopus/libopusenc and libFLAC read/write their codecs; libopus is packet-level, not Ogg. | BSD-style / BSD-3-Clause; preserve notices. [libopusenc](https://github.com/xiph/libopusenc) | Alternative only; PyAV is the chosen Ogg decode route for #228. Not a unified game-container solution. |
| soundfile / libsndfile | Reads/writes WAV including MS/IMA ADPCM, FLAC, Vorbis, Opus and MP3; no AAC/WMA/XMA/ATRAC/Bink. It chooses ADPCM block size from rate/channels. [libsndfile WAV](https://github.com/libsndfile/libsndfile/blob/1.2.2/src/wav.c), [wavlike](https://github.com/libsndfile/libsndfile/blob/1.2.2/src/wavlike.c) | LGPL-2.1 libsndfile; wheel bundle includes FLAC, Vorbis, Opus, mpg123 (LGPL-2.1) and statically built LAME. Exact wheel component revisions **Unverified**. [pinned build README](https://github.com/bastibe/libsndfile-binaries/blob/2ba21712b2776f33dfc14b0470d6fd17f15682d6/README.md) | Least work for pip install: soundfile 0.14.0 has platform wheels and bundles native DLL. [PyPI metadata](https://pypi.org/pypi/soundfile/json). |
| vgmstream r2168 | **Verified:** broad reader; exports decoded WAV, not game-codec writing/container rebuilds. [r2168 stream API](https://github.com/vgmstream/vgmstream/blob/r2168/src/libvgmstream_streamfile.h) | ISC-style notice plus bundled terms; decoder rights questions accepted, not resolved. | Implemented for loose WEM and indexed BNK/PCK media reading; approved provisionally for on-demand Windows x64 use after consent and hash verification; the [2026-12-24 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236) widens permitted use beyond Wwise to formats PyAV cannot read; not shipped or re-hosted. See [Wwise reading](wwise-reading.md). |
| Per-format gap fillers | atracdenc (ATRAC1/3-family encoder), LibAtrac9 (decoder), VGAudio (HCA/ADX writer), ww2ogg (Wwise Vorbis conversion), python-fsb5 (reader). Wwise Vorbis/Opus encoder candidates are untested; no verified XMA or ATRAC9 encoder. | LGPL-2.1, MIT, MIT, BSD-3-Clause and MIT. FSB/Wwise codebook table rights **Unverified**; wwiser has no licence file and must not be copied. | Review source/build identity and native dependencies. Vendor FMOD authoring redistribution is not established; Wwise third-party conversion rights **Unverified**. |

**Alternatives — Inferred:**

1. **Permissive-only:** Xiph libraries plus project code. No MP3/AAC/WMA absent
   further components; most integration work.
2. **soundfile/libsndfile:** least work for pip install; broad common audio
   support but no game-specific codecs, LGPL, unclear bundled component
   revisions, and ADPCM block size is chosen by the library.

## Containers and rebuilding

**Inferred:** the video-game plugin's engine adapters own container grammar,
packet/chunk placement, codebooks, seek tables, loop points, metadata and
rebuilding. A decoder returning PCM does not establish a writable game file.
Keep codec code separate where formats are shared, but do not make the adapter
assume a standard muxer can round-trip a proprietary container.

Adapter-specific optional language evidence under [D58](architecture/decisions-language.md)
is separate from audio decoding; it does not change codec/container ownership.
[D16](architecture/decisions-native-boundaries.md) governs engine adapters.
[D135](architecture/decisions-discovery.md) narrowly allows an explicitly
approved, non-destructive, reversible experiment when only actual game-loader
acceptance remains unverified; each test installation needs fresh per-attempt
approval. It does not by itself require testing.

## Reader contract and retained details

**Verified:** the reader contract uses a caller-owned binary stream, size and
`observe` callback, returns `info: PCMFormat` including `frames`, and exposes
`blocks()`. [`base.py`](../src/muteinous/plugins/video_games/formats/audio/base.py)
defines it. [`checked_blocks`](../src/muteinous/core/audio/pcm.py) requires
exactly `info.frames` and limits blocks to 4096 frames. The source is seekable;
AST may reread, but the observer receives each raw byte exactly once in file
order. Keep memory bounded; no whole-file buffer or temporary audio files.
See [AST scanning](ast-scanning.md).

**Inferred:** Ogg does not supply required total frame count in its first
header. A bounded first pass over pages is needed to find the final granule
before constructing `info.frames`; Opus count includes pre-skip and initial
offset. Notify observer during the pass, and detect source changes before a
second decode pass. Project-owned page validation should reject malformed or
truncated streams consistently; decoder holes/packet errors remain fatal and
decoded output must equal calculated frames. Chaining/multiplexing refusal is
an unresolved policy.

**Verified:** project code validates WAVC wrapper fields and PyAV decodes the content. The wrapper and ACM header fields agreed in installed files checked, and the reader refuses disagreement. This is not general evidence about which channel field is authoritative. The [community format page](https://wiki.multimedia.cx/index.php?title=Interplay_ACM) is not an official specification; wrapper semantics and variants beyond the installed files checked remain unverified.

**Verified:** Vorbis and Opus are lossy; re-encoding loses quality again, and
cross-decoder bit-identical PCM is not promised. The reader must validate
frame count rather than assume it. Retained
[synthetic round-trip evidence](../.agents/findings/vorbis-lossy-roundtrip.md)
is not a qualification result.

**Verified:** opusfile v0.12 predates the fix for
[CVE-2022-47021](https://nvd.nist.gov/vuln/detail/CVE-2022-47021); avoid that
tag. The project Ogg page-validation layer is still needed irrespective of
codec library, since decoders may resynchronize or treat EOF as ordinary.

**Verified:** The published `av` 19.1.0 Windows wheel contains libx264 and libx265 DLLs under `av.libs` while its metadata says BSD-3-Clause; see the [PyAV maintainer statement](https://github.com/PyAV-Org/PyAV/issues/2270). The maintainer selected this wheel and accepted GPL v3 terms for the combined application. The release gate is not complete; see the [licensing inventory](licensing-inventory.md).

## Licensing, shipping and patents

**Verified:** D167 requires Apache-2.0 for project software; the #228 PyAV amendment makes the combined distributed app GPL v3 and is an exception to D168's permissive preference. D168 requires review of actual use, transitive/native components, build configuration, acquisition and distribution. The corresponding-sources, notices and other release gates remain open.
[D167/D168](architecture/decisions-governance.md#d167--license-muteinous-under-apache-20).

**Verified:** FFmpeg's default is LGPL-2.1+; GPL and nonfree configuration
change redistribution status. LGPL distribution requires applicable notices,
corresponding source/build configuration and relink/replace rights. A separate
executable does not remove obligations. Review the actual binary component
inventory, notices, platform runtimes and artifact provenance.
[FFmpeg legal](https://ffmpeg.org/legal.html).

**Verified:** libvorbis/libopus/libFLAC and many gap-fillers have permissive
licences, but notices must be preserved. An open-source licence is not patent
clearance. AAC, WMA, ATRAC and Bink patent position is **Unverified** here.
MP3 patents being expired is also **Unverified** here. Patent-encumbered
encoders require a separate decision.

At implementation/release, record actual artifact identity, source/build,
platforms, hashes, purpose, component licences, notices, source obligations
and replace/relink rights in the existing
[licensing inventory](licensing-inventory.md). Inspect distributed artifacts;
do not infer wheel contents from package metadata.

## Open and unverified

- The survey is header-only evidence; it does not establish prevalence or
  identify which streams contain speech.
- WAVC variants and wrapper-length meaning beyond the installed files checked;
  authoritative channel field in cases where the headers disagree.
- Strict Ogg policy for chaining, multiplexing, initial granule, holes, CRC,
  EOS, trailing bytes, packet errors and source mutation.
- Packet silencing: precision, neighbour overlap, floor-0 streams, codebook
  compatibility, seek-table rebuild, and dedicated Wwise Vorbis adaptation.
- Which formats need writing first; loader acceptance for any codec substitute.
- Accepted only provisionally and only for the pinned binary, on demand on Windows x64, for Wwise reading and, under the [2026-12-24 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236), formats PyAV cannot read. The accepted rights questions are G.719 and Wwise-codebook rights questions, plus the ATRAC9, G.722.1 and Bink Audio decoder questions under the #232 addendum. The questions remain unresolved; this does not cover shipping, re-hosting or porting decoder code.
- Exact component contents/licenses of third-party FFmpeg and soundfile
  artifacts; build size, platform packaging and runtime support.
- AAC/WMA encoder patent position and redistribution terms of vendor tools.
- Broader in-game acceptance of PCM replacement beyond the narrow test above; Wwise Vorbis packet-silencing feasibility.
- Performance, fidelity and synthetic-fixture behavior for unselected
  candidates; no candidate other than the PyAV wheel has been installed or
  run. (The in-game test above used a temporary script, not Hushpatch's Apply.)
  Further in-game tests need fresh D135 authorization; other execution requires
  separate authorization for #64.

## Sources and project decisions

Project contracts: [audio reader](../src/muteinous/plugins/video_games/formats/audio/base.py),
[PCM blocks](../src/muteinous/core/audio/pcm.py), [AST scanning](ast-scanning.md),
[licensing policy](licensing.md). Architecture: D16, D58, D135 and D167–D171
via the [decision index](architecture/decisions.md), [D16 definition](architecture/decisions-native-boundaries.md),
[D135 definition](architecture/decisions-discovery.md),
[D58 definition](architecture/decisions-language.md), and
[D167–D171 definitions](architecture/decisions-governance.md#d167--license-muteinous-under-apache-20).

Primary codec/container sources are linked at each matrix entry. Additional
references: [FFmpeg n9.1](https://github.com/FFmpeg/FFmpeg/tree/n9.1),
[vgmstream r2168](https://github.com/vgmstream/vgmstream/tree/r2168),
[soundfile 0.14.0](https://pypi.org/pypi/soundfile/json),
[libsndfile 1.2.2](https://github.com/libsndfile/libsndfile/tree/1.2.2),
[RFC 7845](https://www.rfc-editor.org/rfc/rfc7845).
