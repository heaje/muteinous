# AB2 preliminary native M4B findings (incomplete checkpoint)

Issue [#70](https://github.com/heaje/muteinous/issues/70); coordinate with [#64](https://github.com/heaje/muteinous/issues/64). Base: `poc/audiobooks-m4b` at `369682b36d270530d163064ba0337d1a631da2f9` (merged #75). Work branch: `poc/70-native-m4b-feasibility`. Experimental only; never merge to main. No production dependency, acquisition, publication or ASR.

## Reproduce

Run from the repository root with an already available, eligible FFmpeg/FFprobe build and the repository's Python environment:

~~~sh
PYTHONPATH=src python experiments/native_m4b/preliminary_probe.py
~~~

The script prints all native commands and measurements, generates a fixed eight-second 48 kHz stereo AAC-LC fixture (128 kb/s requested) with two chapters, PNG cover and metadata, and a separate 7.31-second 44.1 kHz mono AAC fixture (64 kb/s requested). A private TemporaryDirectory contains the fixtures and outputs; no external source input is accepted. The script is a small diagnostic, not a general native adapter: it holds the short decoded fixture and packet lists in memory, uses hard-coded source-backed metadata replacements rather than the shared text editor, and reports measurements rather than enforcing native acceptance. Its subprocess handling is not a production cancellation/timeout contract. Do not run it on arbitrary or long files.

The tested probe blob is `3edc5ecad2a4a77faaf202f7836ec5345b4b6e9f`. API-retrieved shared files were reconstructed locally and verified with git hash-object against the base revision: PCM editor `1a4a7e76de3cd8bc83a9b16f411a7653f02058d6`, Storage protocol `a2d41ff76785fb08306bf3b3b855a08313949bb4`, WAVE storage `d7e504774a7810fe8f24e52a952111489d2a9a35`. No changes to these files. The local run used Python 3.13.5 and PYTHONPATH=src, **not** the locked Python 3.14 Task environment.

## Observed native behavior

| Observation | Metadata-only | Sparse audio edit | Distributed audio edit |
| --- | --- | --- | --- |
| Audio packet hashes, PTS, durations and side data | all 376 identical | not measured | not measured |
| Artwork packet tuple | identical | identical | identical |
| Chapter ordering and timing | identical; first title masked | identical | identical |
| Unaffected PCM before encoding | n/a | bit-exact | bit-exact |
| Peak in requested intervals before encoding | n/a | 0 | 0 |
| Peak in requested intervals after encoding | n/a | 0.056693945080041885 | 0.020498119294643402 |
| Outside-region SNR after encoding | n/a | 30.182110881255127 dB | 30.27122099106154 dB |
| Raw decoded frames | not measured | 384000 | 384000 |
| Output size | not measured | 130364 bytes | 122904 bytes |

Original stereo source: 131847 bytes; SHA-256 unchanged after all operations. Metadata-only output changed Sample harsh title to Sample ***** title and Opening harsh to Opening *****. Author Name, Copyright 2026 and the Unicode comment Unchanged — naïve text were preserved. This does not show arbitrary native atom preservation. The sparse range was [2.1,2.4) seconds; distributed ranges [1.1,1.3), [3.7,4.2), [6.1,6.3). Zero margins and fades were chosen as a diagnostic control; no interval widening. Residual audio demonstrates that shared PCM silence alone is insufficient to accept reconstructed AAC. No numeric native acceptance threshold or policy change is approved. SNR here includes transitions outside requested intervals and is not a perceptual guarantee. The mono raw decode returned 322560 frames although ffprobe audio duration_ts was 322371 at 1/44100: 189 extra frames. Establish decoded presentation semantics using edit lists, priming and final padding; do not blindly trim every source based on a single duration field.

Existing WaveStorage.supports on the pinned code returned True for 3 hours and False for 4 hours at 48 kHz stereo f32 (no large allocation or workload run). Canonical RIFF WAVE has a 32-bit size limit. Long-duration feasibility therefore requires testing bounded streaming or a verified lossless segmented/alternative backend; no new storage architecture is selected.

## Environment and dependency evidence

Debian GNU/Linux 13.3 x86_64, kernel 6.18.57, AMD EPYC 9V74, 5 visible logical CPUs, cgroup quota 4 CPUs and 4 GiB memory limit, overlay filesystem. FFmpeg/FFprobe `7.1.5-0+deb13u1`, Debian package version `7:7.1.5-0+deb13u1`; matching libavcodec61/libavformat61/libavutil59 package versions. GCC 14.2.0-19. SHA-256: ffmpeg `e8a8d46f5225f3062cec7c07fb145d58ae73c603cb740dcd5bad34bfb54e455a`; ffprobe `cefc5f81c0b18429cdbf8fa5a89e1e9c759235e10f93f9b329ff1b2fdff26f46`.

Installed Debian /usr/share/doc/ffmpeg/copyright identifies the default GPL-2.0-or-later binaries and distinguishes the extra GPL-3.0-or-later flavor. The observed build is shared and GPL-enabled, not LGPL-only. No binaries are copied, bundled or downloaded; this is use of a preinstalled separate executable, not adoption or redistribution clearance. Relevant configuration includes --enable-gpl, --enable-shared, --enable-libx264, --enable-libx265, --enable-libvorbis, --enable-libopus, --enable-libmp3lame, --enable-libdav1d, --enable-libaom, --enable-gnutls. The full flag inventory, transitive native graph, upstream artifact verification, redistribution/source/notice analysis, other builds and patent questions remain unqualified. PyAV not installed; Mutagen present but not used. No extra tool acquisition was performed. SoX present but independent AAC decoding not established.

## Handoff / remaining work

The API allowed full tree enumeration and inspection of prior findings, shared audio source, #64 and #70, PR #75, current-state register, implementation workflow, development/testing/licensing guidance and relevant D172/external-tool policy. The retained #20 experiment README/finding evidence motivates encoded preservation checks, independent validation, refusal and bounded subprocess handling; do not copy Vorbis thresholds to AAC. Full original-decision and detailed retained-code/benchmark review remain incomplete; no existing outstanding verification obligation has been changed.

Next: establish actual native probe/refusal and exact source text edit contracts; use shared owned scratch and bounded blocks; compare metadata-only, full and selective AAC reconstruction (including compatible packet/configuration and edit-list handling); test native censor completeness under authorized margin/fade policy; investigate independently decoded timeline and playback; benchmark temporary vs streaming on longer synthetic workloads with memory, storage, time and cancellation/failure evidence; qualify dependencies under D168–D171 and coordinate #64. Finish decision coverage, focused deterministic tests and all applicable locked Task/PR checks. Separate synthetic-only fidelity evidence from private real-file validation (#73). No production strategy, compatibility profile, threshold, or AB3 go-ahead has been selected.

Direct Git DNS resolution failed; no full checkout, locked Task executable or independent agent runner was available. No locked tests, CI results, independent review, selective reconstruction, benchmark, playback/listening, comprehensive metadata/DRM/unsupported checks or cancellation tests are claimed. The checkpoint is intentionally incomplete and cannot be merged or accepted as AB2. Independent implementation/review and required checks remain gates.
