# Audio decoder comparison — Issue #228

## Recommendation and decision

**Recommendation — Inferred:** use a project-owned WAVC/ACM decoder, and
evaluate an in-process Xiph binding for Ogg Vorbis and Ogg Opus. This favors
permissive components and predictable version control. It is not the least
engineering work: Ogg page validation, ctypes bindings, Opus packet handling,
and Windows native packaging become project responsibilities.

**Alternatives:** soundfile/libsndfile for Ogg if LGPL conditions are acceptable; an LGPL FFmpeg executable for all three; for WAVC specifically, compiled libacm or FFmpeg after removing the wrapper.

**Status:** research only; desk research on 2026-12-23. Nothing was adopted,
installed, or executed. No dependency is approved. [#64](https://github.com/heaje/muteinous/issues/64)
stays open. Video and encoding were not assessed. This document does not close
or resolve [#228](https://github.com/heaje/muteinous/issues/228).

The maintainer needs to choose:

1. Accept LGPL obligations for soundfile/libsndfile, or require permissive
   dependencies and accept the additional Xiph integration work.
2. For Xiph binaries, choose conda-forge builds or project CI builds, then
   choose vendored platform wheels or managed acquisition under D169.
3. Define Ogg refusal policy: CRC/page errors, holes, missing EOS, trailing
   bytes, chained streams, multiplexed streams, and non-zero initial granules.
4. Choose float PCM output for Vorbis/Opus and whether Opus header gain applies.
5. Choose pure-Python ACM only if a measured speed bar is met, or use compiled
   code instead.

Labels used below:

- **Verified** means the linked primary source was read for this research.
- **Inferred** means a conclusion follows from the cited facts but is not
  directly established by them.
- **Unverified** means not checked. Keep these as open work, not assumptions.

## What every option must do

**Verified:** the reader contract supplies a caller-owned binary stream, its
size, and an `observe` callback. It exposes `info: PCMFormat`, including
`frames`, and `blocks()`. See
[`base.py`](../src/muteinous/plugins/video_games/formats/audio/base.py).

**Verified:** [`checked_blocks`](../src/muteinous/core/audio/pcm.py) requires
exactly `info.frames` frames and limits blocks to 4096 frames. PCM
representations include signed 16-bit and float32.

**Verified:** the source is seekable. AST can seek and reread; the observer
must still receive every raw source byte exactly once, in file order. Keep
memory bounded, with no whole-file buffer or temporary audio files. See
[`AST scanning`](ast-scanning.md).

**Inferred from #228:** content, not the `.wav` suffix, must identify Ogg
(`OggS`) and WAVC (`WAVC`).

**Inferred:** the Ogg container does not give the required total frame count in
its initial header. Determine it from the last page granule position before
constructing `info.frames`. Opus count calculation includes pre-skip and any
initial offset. A bounded first pass over pages is therefore needed unless the
reader contract changes. The pass can validate page CRCs, sequence numbers,
EOS, stream count, and final granule while notifying the observer. If decoding
uses a second pass, detect source changes between passes, as AST does with a
digest comparison.

**Inferred:** project-owned page validation is needed to reject truncation
consistently across the Ogg libraries examined. It does not prove codec packet
validity. Decoder packet errors and holes must remain fatal, and decoded output
must equal the calculated frame count. A conservative initial policy is to
refuse chained and multiplexed streams; this is a maintainer decision.

**Verified:** the ACM header carries the declared sample-value count across
all channels. A reader sets `info.frames` to count divided by channels, refuses
a non-divisible count, and requires decoded values to equal the header count.
FFmpeg n9.1 likewise computes duration as count / channels in its
[ACM demuxer](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/acm.c).
The channel choice therefore affects the frame count. The WAVC
wrapper also contains fields called uncompressed and compressed lengths, but
their meaning needs confirmation against real files; the community page
speculates about the uncompressed field, and libacm ignores both lengths.
Do not rely on them for expected frame count.

**Verified:** Vorbis and Opus are lossy codecs. Different decoders/builds need
not produce bit-identical samples. **Inferred:** a reader can require its
decoded count to equal the count computed from the container; this must be
validated, not assumed. Sample-exact values across implementations are not
promised. The retained
[round-trip evidence](../.agents/findings/vorbis-lossy-roundtrip.md) is
synthetic and not a qualification result.

## WAVC format and parser boundary

**Verified:** the community-maintained
[Interplay ACM format page](https://wiki.multimedia.cx/index.php?title=Interplay_ACM)
describes a 28-byte little-endian WAVC wrapper: `WAVC`, `V1.0`, uncompressed
length, compressed length, header size (28), channels, bits, sample rate, and
an unknown 16-bit value. It describes the body as ACM, whose header starts
`97 28 03 01`, declares sample count, channels and rate, and includes levels
and subblock fields. The page is not an official specification.

**Verified:** pinned
[libacm v1.5 source](https://github.com/markokr/libacm/blob/27a758d5e7bf8f41378f5d4954804170a78c3f64/src/decode.c)
parses WAVC but checks only the `V1.0` marker and wrapper header-size word.
Its full wrapper-field comparison is disabled. ACM parsing checks version,
sample-value count up to `1 << 30`, one or two channels, rate at least 4096,
and nonzero rows. It can return success at a block boundary even when fewer
values than declared were produced. A caller must compare decoded values
against the declared count.

**Verified:** the sources disagree on channel authority. libacm uses the ACM
header's channel count; a comment in the pinned
[vgmstream r2168 source](https://github.com/vgmstream/vgmstream/blob/r2168/src/meta/acm.c)
calls the WAVC field reliable and the ACM field potentially unreliable.
**Inferred:** refusing a mismatch is safer than silently choosing one. Since
the sample-value count must be divided by channels, that choice also changes
the resulting frame count.
Real-file variation and which field is authoritative remain **Unverified**;
no game files were read.

**Recommendation — Inferred:** write a strict project-owned wrapper parser and
use libacm v1.5 decode logic as the reference for a project-owned decoder.
Preserve its ISC copyright and full permission/disclaimer notice. Validate
wrapper tags and supported format fields; require decoded values to equal the
ACM header count and fail on short output. Set `info.frames` to the count
divided by the selected channel count and refuse a non-divisible count. The semantics of wrapper length
fields need real-file confirmation; libacm ignores them. Parser checks are
project work, not capabilities established by libacm.

**Inferred:** ACM decode uses integer arithmetic, so decoded values should be
deterministic across platforms. ACM is lossy; that is not a claim of
lossless reconstruction. A pure-Python implementation keeps the wheel pure
Python, potentially using NumPy where useful. **Unverified:** speed. Per-sample
bit unpacking in Python may be slow and must be measured before acceptance.
Compiled/bundled libacm is the fallback and adds native packaging and
redistribution review.

## Comparison

| Option | Integration and formats | Python 3.14 / platforms | Bounded decode and errors | Fidelity/count | Maintenance and packaging |
| --- | --- | --- | --- | --- | --- |
| Project WAVC decoder + Xiph libraries | **Inferred:** in-process; project ACM parser/decoder; ctypes to libvorbis/vorbisfile and libopus. Project page parsing means libogg need not be bound; libogg remains a libvorbis dependency. | **Verified:** conda-forge has win-64 builds for libogg, libvorbis and libopus; CMake files exist at their checked tags; no official Xiph Windows binaries found. **Unverified:** full Python 3.14 runtime qualification. Linux/macOS package/build route is **Unverified**. | **Inferred:** stream in bounded blocks. Project Ogg page layer must reject malformed/truncated streams; packet errors still require fatal handling. | **Verified:** Vorbis/Opus are lossy; decoded output count must be checked against calculated `info.frames`. Cross-decoder exact samples are not promised. | Highest project code cost. Xiph DLL acquisition/bundling adds a new wheel packaging step. Pure-Python WAVC has unmeasured performance. MSVC runtime redistribution details are **Unverified**. |
| python-soundfile / libsndfile | In-process CFFI; Vorbis and Opus, not WAVC | **Verified:** a win_amd64 wheel exists; its tag is not CPython-minor-specific. **Unverified:** run on Python 3.14. macOS and manylinux wheels exist. | **Inferred:** virtual I/O needs a length callback. Short reads and Vorbis holes may not be reliable hard errors; own Ogg validation still needed. | **Verified:** reviewed libsndfile 1.2.2 Opus source outputs rate based on original input sample rate, not always 48 kHz, and applies header gain. Wheel's actual libsndfile version is **Unverified**. | Less project codec code, but LGPL-2.1 components and static mpg123/LAME require obligations review. Versions in the wheel are unclear from its build workflow. |
| LGPL FFmpeg executable | External tool for Vorbis, Opus and ACM after stripping the WAVC wrapper | Windows x64 LGPL builds exist. **Unverified:** a specific managed/bundled 3.14 workflow and Linux/macOS artifact choice. | Feed stdin and consume raw PCM stdout without temp files (**Inferred**). Tool error/exit semantics must be checked; FFmpeg can resynchronize bad Ogg pages and EOF is normal. | Handles Opus pre-skip/end trim and Vorbis through demuxers (**Verified**). Exact frame count and strict refusal still require wrapper validation. | Less codec binding work, but process infrastructure, D169 acquisition/lifecycle, build/license verification, and subprocess packaging are required. |
| PyAV | Python wrapper around FFmpeg, including Ogg and ACM | **Verified:** cp312-abi3 Windows x64 wheel exists; Python 3.14 execution is **Unverified**. | FFmpeg demux/decode behavior; same strict Ogg checks needed. | FFmpeg features, but it is not selected because of the bundled build's licensing concern below. | Large wheel and native dependency. Rejected for proprietary-derivative goal. |
| stb_vorbis / miniaudio | Vorbis only; no complete Ogg Opus solution established | **Verified:** miniaudio 1.73 has a cp314 win_amd64 wheel. Linux/macOS and execution status are **Unverified** here. | Streaming error reporting and trimming behavior **Unverified**. | No evidence here establishing required strict errors/count. | Not a unified three-format solution; miniaudio is MIT. |
| PyOgg / opuslib | PyOgg path-oriented alpha; opuslib decodes Opus packets, not Ogg | **Verified:** PyOgg 0.6.14a1 is a 2020 alpha; opuslib 3.0.1 is a 2018 sdist. Python 3.14/platform fit **Unverified**. | Does not remove project Ogg framing and strict-error responsibilities. | Not a proven complete reader for contract. | Old/limited integration; not recommended. |

## License and redistribution at a glance

Compatibility judgments below are **Inferred, not legal advice**. Actual
distributed artifacts and build configurations still need review. BSD/ISC
terms require reproducing copyright, permission and disclaimer notices in
source and binary distributions; they do not require corresponding source.

| Option (artifact as shipped) | License of shipped component(s) | Redistribution obligations | Apache-2.0 / proprietary derivative |
| --- | --- | --- | --- |
| Project pure-Python ACM port | ISC-derived libacm code; project code Apache-2.0 | Retain copyright, full permission and disclaimer in source and binary distributions; no source offer required by ISC. | **Yes — Inferred**, subject to preserving notice and rights review. |
| Compiled libacm library | ISC libacm | Same ISC notice/disclaimer in binaries and source; no source obligation. Any compiler/runtime redistributions need separate review. | **Yes — Inferred**, subject to artifact/runtime terms. |
| FFmpeg `interplayacm` | LGPL-2.1+ FFmpeg build plus ISC-style decoder file | LGPL build requires applicable license notices and corresponding source; dynamic use must preserve applicable replace/relink rights. Decoder's ISC notice also applies. | **Yes with conditions — Inferred**, only for an eligible LGPL build and compliance. |
| vgmstream executable | Project/source tree includes permissive COPYING and bundled libacm; exact release binary components are **Unverified**. | Preserve applicable notices; source and binary component inventory / runtime contents **Unverified**. | **Yes with conditions — Inferred**, contingent on actual build and notice review. |
| Xiph libogg/libvorbis/libopus DLLs | BSD-3-Clause libraries | Reproduce copyright, permission and disclaimer notices in source and binary distributions; no corresponding-source obligation. MSVC runtime redistribution details **Unverified**. | **Yes — Inferred**, subject to actual DLL/build review. |
| soundfile wheel and bundled libsndfile dependencies | soundfile wrapper BSD-3-Clause; native stack includes LGPL-2.1 libsndfile/mpg123 and LGPL LAME (exact version **Unverified**) | BSD notice for wrapper; for redistributed LGPL DLL, license/notices, corresponding source and replace/relink route. Actual wheel license files and versions **Unverified**. | **Yes with conditions — Inferred**, contingent on LGPL compliance. |
| User-supplied LGPL FFmpeg | LGPL-2.1+ if suitable build; exact user artifact must be validated | User supplies/obtains it; the application must not redistribute it. If the project mirrors, bundles or manages a copy, project takes on applicable notices/source obligations. | **Yes with conditions — Inferred**, user-supplied eligible build only; acquisition restrictions still apply. |
| Project-managed / redistributed LGPL FFmpeg | LGPL-2.1+ only for a verified LGPL build | Project must provide applicable notices, license text and corresponding source; preserve replacement/relink rights and verify the actual binary component set. | **Yes with conditions — Inferred**, if obligations are met. |
| PyAV wheel | BSD-3-Clause wrapper; pinned FFmpeg build links x264/x265 GPL v2 code (**Inferred**; wheel not inspected) | Wrapper notice plus obligations of actual bundled FFmpeg/GPL components; complete wheel contents **Unverified**. | **No — Inferred** for the checked build and proprietary-derivative goal. |
| miniaudio wheel | MIT | Preserve MIT copyright and permission notice in source and binary distributions; no source obligation. | **Yes — Inferred**, subject to artifact review. |

The project-owned WAVC decoder must carry libacm's ISC notice. Its
implementation must also track upstream security fixes manually if it is a
port; compiled libacm instead makes the native artifact and runtime packaging
part of the release review. Do not add inventory rows or notices in this
research change.

## WAVC alternatives

| Option | Integration; platform / Python | Bounded decode and corrupt input | Exact output and cost |
| --- | --- | --- | --- |
| Project pure-Python libacm-derived decoder | In-process, pure Python; compatible with Python 3.14 in principle. Windows x64/Linux/macOS runtime not tested. | **Inferred:** streaming blocks possible, but must be implemented. Strict wrapper/parser checks and declared-count refusal are project-owned. | Integer ACM output; require decoded values equal ACM header count, derive frames by dividing by channels, and refuse non-divisible counts. **Unverified:** speed. No native packaging; port must manually carry and track security fixes. |
| Compiled libacm as library | In-process native binding; Windows x64 build/packaging and Python 3.14 binding are **Unverified**; Linux/macOS likewise. | Can decode incrementally through callbacks, but truncation at a block boundary may return success with short output; caller must check values. Wrapper validation remains project-owned. | 16-bit output from libacm; reject short values rather than padding; frames = header values / channels, requiring divisibility. Lower codec-port work, higher FFI, DLL/runtime, and wheel packaging cost. |
| FFmpeg `interplayacm` | External executable, or native FFmpeg integration; project needs to strip 28-byte WAVC wrapper because FFmpeg ACM demux probes ACM magic. Python 3.14 is not the relevant executable ABI. Windows x64 builds exist; Linux/macOS build selection **Unverified**. | **Inferred:** streaming via pipe possible; exact truncation/error refusal needs wrapper and process checks. | ACM decoder output count must be verified; CLI behavior on failure **Unverified**. LGPL build/source obligations and process infrastructure add cost. |
| vgmstream | External CLI; reads file paths rather than the caller-observed stream. Python 3.14 independent; Windows x64 release binary contents and Linux/macOS packaging **Unverified**. | Incremental behavior and strict truncation reporting **Unverified**; path-only interface conflicts with observer contract absent a project-owned stream/page boundary. | Bundled libacm copy, but exact count/error behavior in release binaries **Unverified**. Adds CLI packaging and licensing-content verification; not recommended for this contract. |

**Verified:** libacm v1.5 is a recent tag (2026-08). Its
[pinned tag history](https://github.com/markokr/libacm/commits/libacm_v1.5) includes
2024 backports of FFmpeg fixes for out-of-buffer reads and integer overflow,
and 2026 allocation-size fixes. **Inferred:** a source port must carry these
fixes and track later upstream changes by hand. This does not establish that
all security issues are known or resolved.

## Recommended Ogg path: Xiph libraries

**Verified:** checked tags are libogg v1.3.6 (2025-06), libvorbis v1.3.7
(2020-07), libopus v1.6.1 (2026-01), and opusfile v0.12 (2020-06). The
libraries use BSD-style terms; the
[Opus license page](https://opus-codec.org/license/) also describes
royalty-free patent grants and termination on patent litigation. That grant
does not prove that no other patents apply.

**Recommendation — Inferred:** bind libvorbis/vorbisfile and libopus
in-process using a narrow ctypes layer. Parse Ogg pages in project code;
libogg need not be bound, though libvorbis depends on it. Do not include
opusfile. The project
page layer is required for strict observed-source and malformed-container
policy anyway. For Opus, split packets and apply RFC 7845 pre-skip, end trim,
header gain and channel mapping before/while feeding libopus's multistream
decoder. See the primary [RFC 7845](https://www.rfc-editor.org/rfc/rfc7845)
and pinned [libopus multistream API](https://github.com/xiph/opus/blob/v1.6.1/include/opus_multistream.h).
Do not claim exact PCM values across builds.

**Verified:** libvorbisfile's `ov_open_callbacks` accepts custom callbacks and
works without seeking; float output is available. It reports holes as
`OV_HOLE` and continues, while EOF returns zero; it can resynchronize past bad
pages. The project page layer and decoder wrapper must therefore convert
unacceptable conditions to a hard failure. A ctypes binding must also safely
allocate `OggVorbis_File`; obtaining its correct struct size is an **Inferred**
binding risk. Sources:
[vorbisfile.c at v1.3.7](https://github.com/xiph/vorbis/blob/v1.3.7/lib/vorbisfile.c)
and [vorbisfile.h at v1.3.7](https://github.com/xiph/vorbis/blob/v1.3.7/include/vorbis/vorbisfile.h).

**Verified:** libopus accepts packets rather than Ogg streams, and exposes
`opus_multistream_decode_float` at v1.6.1. Thus Ogg Opus packet extraction and
container semantics belong to project code. **Inferred:** header gain and
trim policy need explicit tests before production qualification.

**Verified:** CMake files exist at the pinned
[libogg v1.3.6](https://github.com/xiph/ogg/blob/v1.3.6/CMakeLists.txt),
[libvorbis v1.3.7](https://github.com/xiph/vorbis/blob/v1.3.7/CMakeLists.txt)
and [libopus v1.6.1](https://github.com/xiph/opus/blob/v1.6.1/CMakeLists.txt)
tags. No official Xiph Windows x64 library binaries were found. conda-forge
has win-64 builds for libogg 1.3.5, libvorbis 1.3.7 and libopus 1.6.1; its
libogg trails the latest checked tag. Package DLL contents and embedded
license texts are **Unverified**. Sources:
[libvorbis feedstock recipe](https://github.com/conda-forge/libvorbis-feedstock/blob/main/recipe/recipe.yaml)
and [conda-forge package metadata](https://api.anaconda.org/package/conda-forge/libogg),
[libvorbis](https://api.anaconda.org/package/conda-forge/libvorbis), and
[libopus](https://api.anaconda.org/package/conda-forge/libopus).

**Inferred:** choices for Windows are pinned conda-forge packages or building
the pinned Xiph sources in CI, followed by an explicit distribution decision:
vendor platform wheels or use managed downloads. Either route needs pinned
artifact identity, checksums, actual binary/component inventory, license
notices, and release-time artifact inspection. Linux/macOS could use distro,
Homebrew or conda-forge packages, or the same CI build; this route remains
**Unverified**. No release binaries or package contents were inspected.

**Verified:** opusfile v0.12 is the newest checked tag and predates the fix
commit for [CVE-2022-47021](https://github.com/xiph/opusfile/commit/0a4cd796df5b030cb866f3f4a5e41a4b92caddf5)
([NVD record](https://nvd.nist.gov/vuln/detail/CVE-2022-47021)).
**Inferred:** avoiding opusfile also avoids depending on a tag with that
unfixed-in-tag issue. A CVE audit of libogg, libvorbis v1.3.7 and libopus was
not done (**Unverified**).

## Main alternative: soundfile / libsndfile

**Verified:** soundfile 0.14.0 is BSD-3-Clause and publishes a
`py2.py3-none-win_amd64` wheel; macOS and manylinux wheels are also listed in
[PyPI metadata](https://pypi.org/pypi/soundfile/json). It uses CFFI rather
than a CPython extension, so the wheel tag does not establish Python 3.14
runtime qualification. Dependencies include cffi, numpy and
typing-extensions.

**Verified:** the pinned
[libsndfile-binaries build instructions](https://github.com/bastibe/libsndfile-binaries/blob/a3e6f9769d0c7e91d2d036cf0fdbe5b4bbf18b87/README.md)
build libsndfile dynamically but statically include FLAC, Ogg, Vorbis, Opus,
mpg123 and LAME. The build workflow runs `vcpkg update` and installs
libsndfile without pinned component versions. **Inferred:** the exact
component versions and corresponding source revisions cannot be established
from those build files. Which license files are in the wheel is **Unverified**.

**Verified:** libsndfile and mpg123 are LGPL-2.1; the
libsndfile-binaries [README](https://github.com/bastibe/libsndfile-binaries/blob/a3e6f9769d0c7e91d2d036cf0fdbe5b4bbf18b87/README.md)
labels LAME “LGP v2,” apparently a typo that does not establish an exact
license version. Under LGPL-2.1 sections 4 and 6,
redistributing the library requires license/notices, corresponding source,
and a way to replace/relink the library. **Inferred:** dynamic DLL replacement
is the practical route. LGPL can be compatible with proprietary derivatives
if its terms are met; this is not legal advice. Merely naming a dependency in
Muteinous's wheel does not redistribute the DLL. A bundled installer, such as
the future #140 installer, would.

**Verified:** the reviewed [libsndfile 1.2.2 Opus source](https://github.com/libsndfile/libsndfile/blob/1.2.2/src/ogg_opus.c)
chooses decode rate from the original input rate and applies Opus header gain.
It therefore does not guarantee canonical 48 kHz output. The wheel's actual
libsndfile version remains **Unverified**.

**Inferred:** soundfile is the main alternative when minimal engineering
outweighs permissive-only preference. It still needs a WAVC solution and the
project's strict Ogg frame/error validation. It does not remove LGPL
redistribution duties for artifacts that contain its native library.

## Alternative: standalone FFmpeg

**Verified:** FFmpeg's [license guidance](https://ffmpeg.org/legal.html)
states default builds are LGPL-2.1+, builds with `--enable-gpl` are GPL, and
nonfree builds are not redistributable. BtbN publishes pinned LGPL win64
shared/static builds, but retains only a finite release history
([build policy](https://github.com/FFmpeg-Builds/FFmpeg-Builds#readme)). Exact
library sets and notices inside those binaries are **Unverified**. The
[gyan.dev builds](https://www.gyan.dev/ffmpeg/builds/) are described as
static GPLv3 and are not the recommended proprietary-derivative route.

**Inferred:** FFmpeg can be configured as a narrowly scoped audio executable
for Ogg Vorbis, Ogg Opus and ACM; WAVC needs its 28-byte wrapper removed.
Build size and a qualified build are **Unverified**. Building it makes the
project responsible for corresponding source availability. A third-party
artifact source may disappear; mirroring it makes the project a redistributor.

**Verified:** the FFmpeg n9.1 Ogg demuxer checks page CRC but logs and
resynchronizes on mismatch; end-of-input is ordinary EOF and missing EOS is
not rejected. Opus pre-skip/end trimming and Vorbis handling are in the
demuxer. Whether all relevant demux errors result in a nonzero exit is
**Unverified**. Source: [FFmpeg n9.1 Ogg demuxer](https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavformat/oggdec.c).

**Inferred:** stdin input and raw PCM stdout can fit the observed-stream
contract without temp files, but requires D169 tool resolution/acquisition and
D170 process handling. The existing #64 notes that behavior can differ between
FFmpeg versions/builds.

## Rejected or incomplete options

### PyAV

**Verified:** PyAV 19.1.0 has a roughly 30 MB `cp312-abi3-win_amd64` wheel and
BSD-3-Clause wrapper; see [PyPI release metadata](https://pypi.org/pypi/av/19.1.0/json).
Its [pinned FFmpeg version](https://github.com/PyAV-Org/PyAV/blob/v19.1.0/scripts/ffmpeg-latest.json)
is fetched by the [wheel workflow](https://github.com/PyAV-Org/PyAV/blob/v19.1.0/.github/workflows/tests.yml).
The pinned FFmpeg [build script](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/scripts/build-ffmpeg.py)
enables x264 and x265 with `--enable-version3`, and its
[patch](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/patches/ffmpeg.patch)
moves those GPL libraries into FFmpeg's version-3 list while not enabling
`--enable-gpl`. The
[x264 COPYING](https://code.videolan.org/videolan/x264/-/blob/0480cb05fa188d37ae87e8f4fd8f1aea3711f7ee/COPYING)
and unpinned [x265 COPYING](https://bitbucket.org/multicoreware/x265_git/src/master/COPYING)
identify GPL v2. PyAV's `scripts/build-deps` (which does pass `--enable-gpl`)
is a separate source-build helper, not the wheel build.
**Inferred:** the shipped wheel links GPL code despite FFmpeg not reporting
itself as GPL. Wheel contents were not inspected. This conflicts with the
proprietary-derivative goal; do not use FFmpeg's self-reported license as
evidence of the wheel's obligations.

### vgmstream

**Verified:** the [r2168 ACM source](https://github.com/vgmstream/vgmstream/blob/r2168/src/meta/acm.c)
recognizes WAVC/ACM and includes a libacm copy; its
[COPYING](https://github.com/vgmstream/vgmstream/blob/r2168/COPYING) is permissive.
**Unverified:** behavior and
license contents of release binaries, strict short-output handling, and
platform packaging. **Inferred:** its CLI's file-path interface does not meet
the reader's caller-owned stream/observer contract without extra project
plumbing. Its actual binary obligations must be reviewed, so it is not
recommended as a decoder dependency.

### Other Python bindings

**Verified:** [stb_vorbis 1.22](https://github.com/nothings/stb/blob/5c205738c191bcb0abc65c4febfa9bd25ff35234/stb_vorbis.c)
and [miniaudio 1.73 metadata](https://pypi.org/pypi/miniaudio/json) cover
Vorbis, not a unified Opus path. miniaudio has a cp314 win_amd64 wheel and MIT license.
Whether its streaming entry point reports errors and trims correctly is
**Unverified**. stb_vorbis has historical CVE reports; fix mapping for later
reports is **Unverified**.

**Verified:** [PyOgg 0.6.14a1](https://pypi.org/pypi/PyOgg/json) is an old
alpha and path-oriented; [opuslib 3.0.1](https://pypi.org/pypi/opuslib/json)
is an old sdist and does not parse Ogg. **Unverified:** a full PyPI sweep for
other bindings was not completed, sherpa-onnx wheel contents were not checked
for a usable decoder, and streaming/error behavior was not established.

## Licensing and implementation obligations

**Verified:** D167 requires Apache-2.0 for project software and permits
commercial use/proprietary derivatives. D168 prefers permissive direct
dependencies and requires review of actual use, transitive/native components,
binary build configuration, acquisition and distribution. No candidate here
is approved. See [D167 and D168](architecture/decisions-governance.md#d167--license-muteinous-under-apache-20).

At implementation/release time, review and record each actual artifact and
its components in the existing
[licensing inventory](licensing-inventory.md). Include pinned source/build
identity, supported platforms, SHA-256, purpose, redistribution terms,
component licenses, required notices, source obligations and any
replace/relink rights. Preserve third-party license texts and notices in
distributed artifacts. Inspect actual wheel/installer contents before
release. Do not add inventory rows or notices as part of this research-only
document.

## Open and unverified

- WAVC body variants in real files and which channel field is authoritative.
- Python 3.14 execution and decoder behavior on Windows x64 for each candidate;
  Linux/macOS support beyond package/source availability.
- ACM pure-Python speed, acceptance threshold, and whether compilation is
  required.
- Ogg chaining, multiplexing and non-zero initial granule policy.
- Exact fatal-error rules for holes, CRC mismatch, EOS, trailing bytes, packet
  errors and source changes between passes.
- Opus gain policy, output sample format, and count tests for all trim cases.
- Native library CVE review and actual binary contents/notices/source mappings.
- Soundfile wheel's bundled versions and licenses, and Python 3.14 runtime.
- FFmpeg managed/bundled lifecycle, exact binary licensing and subprocess
  failure semantics.
- Real-format decoder qualification, performance and content compatibility.
- Video, encoding and any future HDR/multitrack/acceleration requirements.

## Sources and project decisions

Project contracts and decisions: [audio reader base](../src/muteinous/plugins/video_games/formats/audio/base.py),
[PCM blocks](../src/muteinous/core/audio/pcm.py), [AST scanning](ast-scanning.md),
[D164 Python compatibility](architecture/decisions-governance.md#d164--use-the-newest-verified-python-series-and-locked-uv-dependencies),
[D168-D171 external tools](architecture/decisions-governance.md#approved-external-tool-architecture-2026-11-28),
and [licensing policy](licensing.md).

Codec/container primary sources: pinned libacm
[v1.5 decoder](https://github.com/markokr/libacm/blob/27a758d5e7bf8f41378f5d4954804170a78c3f64/src/decode.c),
Xiph sources linked above, and [RFC 7845](https://www.rfc-editor.org/rfc/rfc7845).
The WAVC page is community documentation, not a formal specification.

Package/build evidence: [soundfile 0.14.0 metadata](https://pypi.org/pypi/soundfile/json),
[pinned libsndfile build](https://github.com/bastibe/libsndfile-binaries/tree/a3e6f9769d0c7e91d2d036cf0fdbe5b4bbf18b87),
[FFmpeg legal terms](https://ffmpeg.org/legal.html), and
[PyAV 19.1.0 metadata](https://pypi.org/pypi/av/19.1.0/json).
