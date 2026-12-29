# Video feasibility for a future movie/TV plugin — Issue #234

**Status:** Research, 2026-12-29. Feasibility only. No dependency, application code, format support or release scope is adopted here. The recommendation is the research agent's; the maintainer has not approved it, and merging this document does not approve it.

Evidence labels:

- **Measured:** run for this research on one Windows PC with synthetic media.
- **Read:** taken from the linked primary source or project document; read 2026-12-29.
- **Inferred:** a conclusion drawn from the above, not itself tested.
- **Unverified:** not established.

## Summary

- The PyAV 19.1.0 wheel that the project already locks can decode and encode H.264, HEVC and AV1. **Measured**
- Replacing one audio track while keeping the other streams worked from MKV to MKV on synthetic files: video, the other audio track and SRT subtitle packets were byte-identical with the same timestamps, and chapters, tags, language, title, disposition and an attachment were kept. This needs explicit copying code. **Measured**
- Changing container (MKV to MP4 or back) loses or alters things. **Measured**
- Hardware decoding worked on the one AMD GPU tested. HDR tags survived stream copy but were lost by a simple re-encode. **Measured**
- No new dependency is needed for the audio-replacement job. **Inferred**
- Nothing here was tested on real movie or TV files or in any third-party player. The files were written and read back by the same FFmpeg libraries, so this shows self-consistency, not compatibility. **Unverified**
- Patent questions are open; see [the last sections](#patent-and-vendor-questions).

## Recommendation

**Inferred**; for the maintainer to decide.

A movie/TV plugin looks technically feasible if its first version is limited to replacing audio:

1. Stream-copy the video and every stream that is not being edited. Do not re-encode video.
2. Write a new file in the same container as the source. Do not convert containers. Start with MKV; add MP4 with its limits below.
3. Replace audio either by splicing re-encoded packets into the untouched ones, where an available encoder can match the source codec and settings, or otherwise by re-encoding the whole track. Try splicing on real files before choosing it: it was only tried on streams made by the same encoder.
4. Treat DTS and TrueHD tracks as copy-only, because this build cannot encode them.
5. Before adopting anything, test with properly licensed real files and third-party players, and settle the patent question for video.

Decisions this leaves to the maintainer:

- Whether to pursue a movie/TV plugin, and whether it is limited to audio editing.
- Whether the [2026-12-24 acceptance of codec patent risk](architecture/decisions-amendments-december.md#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140) covers a feature that works with video. That amendment concerns the codecs in the wheel, including the then-unused x264/x265 encoders.
- What to do when a source track cannot be re-encoded in kind (for example DTS, TrueHD or object audio): write another codec, or refuse.

## Method

- Windows 11 x64; AMD Radeon RX 7900 XT, driver 32.0.32031.5009.
- PyAV 19.1.0 from the project's locked environment: libavutil 61.19.100, libavcodec 63.24.100, libavformat 63.16.100.
- Synthetic media only, about one or two seconds long at very low resolution: generated picture patterns, tones, a click, invented subtitle text and a dummy attachment. No game or commercial media. Nothing was downloaded or installed for the tests.
- Scripts and media were kept in a temporary folder outside the repository and are not retained.

## Decode and encode options

| Video codec | Software decode | Software encode | Hardware decode that worked | Hardware or OS encode tried |
| --- | --- | --- | --- | --- |
| H.264 | `h264` | `libx264` | D3D11VA, D3D12VA, DXVA2 | `h264_amf`, `h264_mf` produced packets; NVENC and Quick Sync failed to open |
| HEVC | `hevc` | `libx265` | D3D11VA, D3D12VA, DXVA2 | `hevc_amf` produced packets; `hevc_mf` opened but failed to encode; NVENC and Quick Sync failed to open |
| AV1 | `libdav1d`, `av1` | `libsvtav1` | D3D11VA, D3D12VA (native `av1` decoder); DXVA2 failed | `av1_amf` produced packets; `av1_mf`, NVENC and Quick Sync failed to open |

All **Measured**. An 8-frame software round trip kept frame count and timestamps for each of the three codecs in 8-bit and 10-bit 4:2:0. `libaom-av1`, `libopenh264` and `librav1e` are not in this build. The NVENC and Quick Sync failures are what an AMD-only PC would be expected to give (**Inferred**); they say nothing about NVIDIA or Intel hardware.

Audio, for the replaced track:

- **Measured:** AAC, AC-3, E-AC-3, FLAC, Opus (`libopus`), MP3 (`libmp3lame`) and PCM encoders are present. There is no DTS, TrueHD or MLP encoder, and no `libvorbis`. DTS, TrueHD and MLP can be decoded. FFmpeg's own Vorbis encoder is marked experimental and was not tried.
- **Read:** the [FFmpeg n9.1 AAC encoder](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/aacenctab.h) lists only Low Complexity profiles, so an HE-AAC track cannot be re-encoded in kind.
- **Measured:** 5.1 opened for AAC, AC-3, E-AC-3, Opus and FLAC (AC-3 and E-AC-3 read back as `5.1(side)`). 7.1 opened for AAC, Opus and FLAC; the AC-3 and E-AC-3 encoders refused it.
- **Inferred:** these encoders write channel-based audio, so re-encoding a track that carries audio objects (such as Dolby Atmos) would lose the objects.

## Changing audio and keeping everything else

Sources: H.264 with B-frames and variable frame intervals, two audio tracks (AAC, replaced; AC-3, kept), a subtitle track (SRT in MKV, `mov_text` in MP4), two chapters, global tags, and in MKV an attachment. All **Measured**.

| Property | MKV to MKV | MP4 to MP4 | MKV to MP4 | MP4 to MKV |
| --- | --- | --- | --- | --- |
| Video packets and presentation times | Identical | Identical | Identical; some reported packet durations differ | Identical; two decode times differ |
| Kept AC-3 track | Identical | Same packets; decodes 512 samples (10.7 ms) longer | Same packets; audio 16 samples (0.33 ms) later | Times rounded by up to 0.33 ms; decoded audio identical |
| Subtitles | SRT identical | Cue text and times kept; empty samples added (4 packets became 7) | SRT refused | `mov_text` refused |
| Chapters | Kept | Kept | Kept | Kept |
| Global tags | Kept | Title and comment kept; custom tag dropped unless `movflags=use_metadata_tags` | Custom tag dropped unless `movflags=use_metadata_tags` | Kept (some keys changed case) |
| Track language, title, disposition | Kept | Kept if the `name` tag is renamed to `title` | Kept (PyAV reads the titles back as `name`); video gains a default flag | Kept if `name` is renamed to `title`; video `und` language dropped |
| Attachment | Kept | Not applicable | Cannot be stored | Not applicable |

The replaced track was re-encoded as a whole, so its packets changed throughout. In the MKV to MKV run it decoded to the source length with the muted region silent.

What the copying code has to do, each found by a failure or a loss in the tests:

- Copy global tags, chapters, track tags and dispositions explicitly. `add_stream_from_template` does not copy stream tags or dispositions (**Measured**; [PyAV source](https://github.com/PyAV-Org/PyAV/blob/v19.1.0/av/container/output.nim), **Read**).
- Rename the MP4 track tag `name` to `title`. PyAV reads an MP4 track title back as `name`; written back under that name, MP4 output drops it and MKV output stores a `NAME` tag instead of the title (**Measured**).
- Pass `opaque=True` for video. The default for video looks up an encoder by the decoder's name, which fails for AV1 decoded by `libdav1d` (**Measured** and **Read**).
- Skip only empty packets. The first packets of an MKV stream with B-frames have no decode time; skipping those drops video frames (**Measured**; [PyAV remux example](https://github.com/PyAV-Org/PyAV/blob/v19.1.0/examples/basics/remux.py), **Read**).
- MP4 chapters also appear as a data stream. Leave that stream out and write the chapters with `set_chapters`.
- Leave attachments out of MP4 output. Adding one is accepted, but writing the file header then fails.
- Packets were interleaved by time while writing.

### Splicing instead of re-encoding the whole track

A half-second mute (0.5 s to 1.0 s of a 2 s tone, 440 Hz in both channels) was made by replacing the packets whose time span overlapped 0.47 s to 1.03 s with packets from a full re-encode of the decoded source with that span muted. Source and replacement came from the same encoder with the same settings. The changed range covers samples that differ by more than 0.0001 (full scale 1); much smaller AC-3 and E-AC-3 differences continue to the end of the clip. The Opus figures are sensitive to the method: an independent reproduction with other packet choices, tones and replacement input saw differences outside the mute from 0.0007 to 0.072. **Measured**

| Codec | Packets replaced | Changed audio range (s) | Largest sample difference more than 100 ms outside the mute | Decoded length in MKV / MP4 (source 96,000) |
| --- | --- | --- | --- | --- |
| AAC | 27 of 95 | 0.476 to 1.056 | 0 | 96,000 / 96,000 |
| AC-3 | 19 of 63 | 0.497 to 1.005 | 0.000018 | 96,000 / 96,512 |
| E-AC-3 | 19 of 63 | 0.499 to 1.005 | 0.000015 | 96,000 / 96,512 |
| Opus | 29 of 101 | 0.455 to 1.203 | 0.004 | 96,000 / 96,648 |
| FLAC | 7 of 21 | 0.500 to 1.000 | 0 | 96,000 / 96,000 |
| PCM 16-bit | 27 of 94 | 0.500 to 1.000 | 0 | 96,000 / 96,000 |

### Audio timing

- Re-encoding a track moved a click by 0 samples for AAC, AC-3, E-AC-3, Opus, FLAC, PCM and MP3, in both MKV and MP4. **Measured**
- The lossy codecs carried their encoder delay and end padding as skip-samples data, Matroska `CodecDelay` and `DiscardPadding`, and MP4 edit lists, and were trimmed on decode. **Measured**
- A plain copy of one audio track was sample-exact from MKV to MKV and from MP4 to MKV for all seven codecs. **Measured**
- MKV to MP4 copy: AC-3 and E-AC-3 played 16 samples later, Opus 24 samples earlier with 624 extra samples at the end, MP3 1 sample later with 48 extra; AAC and FLAC were exact. PCM failed with `unsupported channel layout`. **Measured** The AC-3, Opus and MP3 shifts match Matroska's millisecond rounding of the encoder delay. **Inferred**
- MP4 to MP4 copy: AC-3 and E-AC-3 gained 512 samples at the end and Opus 648; the rest were exact. **Measured**
- Copying DTS or TrueHD was not tested, because no synthetic source could be made. PyAV reuses the source decoder when copying audio, and FFmpeg's MP4 and Matroska writers know these codecs, so copying is expected to work. **Inferred**

## Containers

### Timestamps and variable frame rate

Twelve frames at deliberately irregular times were written to MP4 (1/90000 units) or MKV and then stream-copied. **Measured**, with and without B-frames:

| Copy | Result |
| --- | --- |
| MP4 to MP4 | Exact |
| MP4 to MKV | Times rounded by up to 0.5 ms |
| MKV to MKV, MKV to MP4 | No further change |
| To MPEG-TS | Intervals kept; packet bytes change; a start offset of up to 100 ms appeared with B-frames |
| To AVI | Failed |

Matroska's default unit is one millisecond ([Matroska notes](https://www.matroska.org/technical/notes.html), **Read**), so converting other timing to MKV rounds it once. An encoder asked for off-grid times but left with a frame-rate time base also rounds them to that grid (**Measured**).

### Several audio tracks, subtitles, chapters, metadata

- Two audio tracks with language, disposition and title survived in MKV and MP4, given the `name` to `title` rename above. **Measured** Third-party players were not tested.
- Plain subtitle copy (**Measured**): SRT and ASS into MKV worked; `mov_text` into MP4 worked; `mov_text` into MKV, and SRT or ASS into MP4, were refused. Converting between them means decoding and re-encoding the subtitle text; SRT to `mov_text` was done this way to make the MP4 source.
- Image subtitles (PGS, VobSub) were not tested. FFmpeg n9.1's [Matroska codec table](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/matroska.c) includes both; its MP4 tags include DVD subtitles but not PGS ([MP4 writer](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/movenc.c)). **Read**
- PyAV exposes chapters as a flat list of start, end and tags, so Matroska editions and nested chapters would not be carried (**Inferred**).
- MKV keeps arbitrary global tags; MP4 keeps a fixed set unless `use_metadata_tags` is set (**Measured** and **Read**).

The whole output file is rewritten, so a film needs free space about equal to its size. Speed on large files was not measured. **Inferred** / **Unverified**

## Hardware acceleration and HDR

Stream-copying video needs no hardware acceleration. It matters for preview, or for any later video editing. **Inferred**

### Hardware

All **Measured** on the one AMD GPU:

- With software fallback disabled and hardware frames kept, H.264 and HEVC decoded to `d3d11`, `d3d12` and `dxva2_vld` frames; AV1 decoded to `d3d11` and `d3d12` frames.
- 10-bit HEVC and AV1 decoded through D3D11VA and D3D12VA and downloaded as `p010le`.
- The encoders in the table above produced packets or failed as listed. Packets from `h264_mf` do not show whether Windows used hardware or software.

NVIDIA, Intel, a PC without a suitable GPU, 10-bit hardware encoding, speed, Linux and macOS were not tested.

### HDR

Synthetic 10-bit HEVC and AV1 clips carried BT.2020 primaries, the PQ transfer function, mastering-display data and content-light levels inside the video stream.

- **Measured:** stream copy MKV to MKV, MKV to MP4 and MP4 to MKV kept the colour tags and both kinds of data on decoded frames.
- **Measured:** the copies gained a container colour element but no container mastering-display or light-level element; the sources had none. A source that carries this data only in the container was not tested. FFmpeg [copies that side data](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavcodec/codec_par.c) and its writers emit it (**Read**), so it is expected to survive (**Inferred**).
- **Measured:** decoding and re-encoding with `libx265` or `libsvtav1` without extra settings left the colour tags unspecified and dropped the mastering-display and light-level data. Any video re-encode must set them explicitly.
- **Measured:** the `tonemap` and `colorspace` filters are present; `zscale` and `libplacebo` are not, so an HDR-to-SDR preview needs more design (**Inferred**).
- **Unverified:** Dolby Vision, HDR10+, HLG, how any result looks, and HDR display output. FFmpeg n9.1's [Matroska writer](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/matroskaenc.c) writes Dolby Vision and HDR10+ data; its MP4 writer emits Dolby Vision boxes only in unofficial strictness mode (**Read**).

## Licences of the build used

This is the wheel the project already locks: `av-19.1.0-cp312-abi3-win_amd64.whl`, built from [pyav-ffmpeg 9.1-2](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/scripts/build-ffmpeg.py). Its hash, component versions and licences are recorded in the [licensing inventory](licensing-inventory.md#native-format-tools-models-and-release-artifacts). The library reports `LGPL version 3 or later` and is configured with `--enable-version3`, `libx264`, `libx265`, `libsvtav1`, `libdav1d`, NVENC/NVDEC, AMF, `libvpl` and Media Foundation, without `--enable-gpl` or `--enable-nonfree`. **Measured**

| Part used for video | Licence | Point to note |
| --- | --- | --- |
| FFmpeg libraries | LGPL, here with version 3 | [Upstream](https://github.com/FFmpeg/FFmpeg/blob/n9.1/LICENSE.md) treats x264/x265 as GPL; the wheel's recipe [patches that list](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/patches/ffmpeg.patch) |
| x264, x265 | GPL 2.0 or later, or a commercial licence ([x264](https://x264.org/licensing/), [x265](https://github.com/Multicorewareinc/x265/blob/4.3/readme.rst)) | The project relies on the GPL; the binaries are GPL code |
| SVT-AV1 | BSD-3-Clause-Clear | Grants no patent licence ([licence](https://gitlab.com/AOMediaCodec/SVT-AV1/-/blob/v4.3.0/LICENSE.md)) |
| dav1d | BSD-2-Clause ([COPYING](https://code.videolan.org/videolan/dav1d/-/blob/1.5.5/COPYING)) | |
| AMF headers | MIT with a standards notice ([licence](https://github.com/GPUOpen-LibrariesAndSDKs/AMF/blob/v1.5.3/LICENSE.txt)) | AMD states it gives no codec standard licence |
| nv-codec-headers, libvpl | MIT | Run the GPU vendor's driver or runtime. Whether NVIDIA's SDK agreement adds conditions is **Unverified** |
| Media Foundation encoders and GPU drivers | Supplied by Windows and the vendor | Not distributed by the project |

**Read.** The application already intends to ship as GPL v3 with this wheel, and the existing release gate still applies. Using the video codecs adds no new component. **Inferred**

## Patent and vendor questions

These are questions for the maintainer, not legal conclusions. A software licence above does not by itself grant patent rights. Nothing here establishes whether Muteinous needs, or does not need, any patent licence, and no vendor or licensing body was contacted.

The existing [risk acceptance](architecture/decisions-amendments-december.md#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140) records that no patent research was done. A plugin that decodes or encodes video would actually use codecs that are now mostly unused.

What the programme pages say (**Read**; terms change, and applicability to this project is **Unverified**):

- **H.264:** [Via LA](https://via-la.com/licensing-programs/avc-h-264/) runs a licensing programme with per-unit royalties above a free first 100,000 units a year.
- **HEVC:** [Access Advance](https://accessadvance.com/licensing-programs/hevc-advance/) covers devices and software; [Via LA's page](https://via-la.com/licensing-programs/hevc-vvc/) says its HEVC/VVC programme was acquired by Access Advance.
- **AV1:** the [Alliance for Open Media licence](https://aomedia.org/license/patent-license/) is royalty-free from its licensors, but Sisvel runs an AV1 pool for consumer devices (its [programme page](https://www.sisvel.com/licensing-programmes/audio-and-video-coding-decoding/video-coding-platform-av1/) refused automated fetching during review, so this rests on a search-result summary of that page: **Unverified**), and Access Advance [announced](https://accessadvance.com/2026/03/24/access-advance-licensor-sues-snap-inc-for-av1-and-hevc-patent-infringement/) a licensor's suit over AV1 and HEVC. AV1 should not be assumed free of claims.
- **AAC:** [Via LA](https://via-la.com/licensing-programs/aac/) says makers of end-user encoder and decoder products need a licence.
- **Dolby (AC-3, E-AC-3, TrueHD, Dolby Vision), DTS and HDR10+:** terms were not verified. Dolby offers [licence applications](https://professional.dolby.com/licensing/); the [HDR10+ site](https://hdr10plus.org/) describes a royalty-free technology with an adopter programme.

Questions to settle before any release with video features:

1. Does the existing acceptance cover video decoding, and video or audio encoding, or is advice needed first?
2. Would limiting the plugin to stream-copying video and re-encoding only audio be an acceptable way to narrow the question? The wheel would still contain the video codecs.
3. Are Windows or GPU-vendor encoders preferred over x264/x265 if video is ever encoded? This changes which software runs, not necessarily the patent position.

## Not tested

- Real or third-party-authored files, and playback in third-party players.
- Audio that starts later than the video, or files with a non-zero start time.
- Large or long files, speed and memory use.
- DTS, TrueHD, object audio, HE-AAC and image subtitles.
- Interlaced, 4:4:4 or 12-bit video, several video tracks and cover art.
- Matroska features beyond those listed, such as editions, per-track tag sets and segment linking.
- Dolby Vision, HDR10+, HLG and container-only HDR data.
- NVIDIA and Intel hardware, and platforms other than Windows x64.
