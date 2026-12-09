# AB2 native M4B feasibility — single-agent report

Issue [#70](https://github.com/heaje/muteinous/issues/70); [PR #77](https://github.com/heaje/muteinous/pull/77) (squash-merged into `poc/audiobooks-m4b` as `f6f5dc5`) and follow-up [PR #81](https://github.com/heaje/muteinous/pull/81); coordinate with [#64](https://github.com/heaje/muteinous/issues/64). Integration branch `poc/audiobooks-m4b`, original accepted base `369682b36d270530d163064ba0337d1a631da2f9` (PR #75); work branch `poc/70-native-m4b-feasibility`. Experimental evidence only; no production dependency selection or production compatibility claim. Sections below are retained as recorded at each checkpoint; the selected AB2 strategy is in [Maintainer selection](#maintainer-selection-2026-11-30) and the [D184 amendment](../../docs/architecture/decisions.md#d184--evidence-led-m4b-audiobook-proof-of-concept).

## Verdict

*Historical provisional verdict, superseded by the [maintainer selection](#maintainer-selection-2026-11-30).*

Conditional feasibility for tested synthetic AAC-LC profiles. Recommend metadata-only stream copy plus narrow native metadata preservation, full AAC re-encode for audio edits, and bounded streaming through shared PCM editing. Reject the tested selective ADTS/local-packet-splice route for now. Require explicit caller-supplied margins/fades and decoded-native validation; never silently increase margins or accept unresolved censorship. No new default, numerical threshold, or architecture change approved. AB3 remains gated on maintainer acceptance/strategy selection and accepted #53.

## Reproduction

Run only generated fixtures in disposable application-owned staging; no arbitrary/private input. Use already eligible tools; no acquisition authorized. Repository-root Linux commands:

~~~sh
export PYTHONPATH=src
python experiments/native_m4b/preliminary_probe.py
python experiments/native_m4b/extended_probe.py selective
python experiments/native_m4b/faad_probe.py
python experiments/native_m4b/metadata_safety_probe.py
python experiments/native_m4b/native_metadata_probe.py
python -m pytest -q experiments/native_m4b/test_experimental_contracts.py
d=$(mktemp -d)
python experiments/native_m4b/extended_probe.py fixture "$d/long.m4b" 600
/usr/bin/time -v python experiments/native_m4b/extended_probe.py temporary "$d/long.m4b" "$d" 600
/usr/bin/time -v python experiments/native_m4b/extended_probe.py streaming "$d/long.m4b" "$d" 600
sha256sum "$d/"*.m4b
cmp "$d/temporary.m4b" "$d/streaming.m4b"
# Clean only this owned disposable directory after inspection.
~~~

The scripts print native commands. FAAD and Mutagen are optional preinstalled diagnostic dependencies, not production dependencies. Short probes buffer small generated files and packets, not an arbitrary-input adapter; only the resource benchmark uses bounded PCM blocks without whole PCM in RAM. Native metadata transplant buffers the small source/remux; production requires bounded box reads/copies and reference validation. No complete DRM/container security validator. No ASR, private file, game-facing changes, publication, registration or lockfile changes.

Actual base shared PCM, Storage and WAVE files retrieved through API; locally verified blob IDs `1a4a7e76de3cd8bc83a9b16f411a7653f02058d6`, `a2d41ff76785fb08306bf3b3b855a08313949bb4`, `d7e504774a7810fe8f24e52a952111489d2a9a35`. No changes to shared code. Tested experimental blobs: preliminary `3edc5ecad2a4a77faaf202f7836ec5345b4b6e9f`; extended initial `b63fb9a4e580bf73b4a99864eb1efc253fdd3f57`, safety-fixed `dbec3ae1aef45330d68d342742c6fc9142ef423a`; FAAD `b7ab7d337ea9bdb85d54caede21c99a8d8a50a77`; metadata/safety `e2c96b14f5bbf07acfc83d290156884396fba350`; native metadata `8936d6f8887096098a3b5388d4ebbad3c4884547`; tests `ede962a04ca6cf970b572ddc75dbabb76a48b5ce`. Initial detailed evidence retained at [checkpoint e01ee37](https://github.com/heaje/muteinous/blob/e01ee370b1ebe1acbda14982b19e32796c86d14e/experiments/native_m4b/README.md).

## Inspection, metadata and timing

Initial 8-second stereo AAC-LC/mp4a, 48 kHz, fltp decoded to interleaved original-quality f32, 128 kb/s requested, stereo mask 3; 384000 presentation frames, 376 audio packets including one priming packet at -1024. PNG cover and two chapters at 0/4 seconds. Initial source 131847 bytes. Metadata-only remux retained all 376 audio packet hashes/PTS/durations/side data, artwork and chapter timing with title/chapter edit. Source SHA unchanged. Extended fixture adds ISBN, narrator, publisher, series, subtitle and an unknown typed binary field; FFmpeg default remux **drops all six**. Flattened ffprobe metadata alone is insufficient to establish preservation.

Mutagen restoration matched native tag values, data types, free-form namespaces, artwork and exact Unicode (combining character, supplementary-plane character, double spaces); contributor names containing target word, copyright and ISBN protected. All encoded audio packets retained; chapter titles Opening ***** / Closing and starts 0/4. Mutagen chapter API read-only. Separate standard-library proof transplants source moov.udta.meta, editing only exact controlled source text, into generated remux with final moov after media; matching all tested Mutagen-reference tags, chapter titles/positions, audio packet tuples, artwork and source digest. Mutagen only fixture/reference for this proof. Narrow generated 32-bit box layout, not general parser. Unknown atoms outside tested meta, arbitrary chapter layouts, Unicode grapheme editing and media relocations unresolved; prefer narrow native preservation to direct GPL-library adoption.

Mono AAC-LC 44.1 kHz, 64 kb/s requested, no chapters, 7.31 seconds: 322560 raw decoded frames vs 322371 presentation frames. Continuous packet PTS, first -1024 with Skip Samples=1024; final PTS 321536 duration 835. Excess 189 = 1024-835. FFprobe trace shows one edit list, duration=7310 movie ms, media time=1024, rate=1.0, processed duration 322371 media samples. Explicit atrim after narrow reconciliation gave 322371 frames and exact raw prefix. Full re-encode retained duration 322371, raw 322560, trimmed 322371. Do not blindly truncate arbitrary files based on one duration field. Complex edit lists, fragmented/encrypted media, arbitrary AAC profiles, long indexing and independent container validation unqualified.

Chapter seek at 4 s yielded expected 12000 frames (0.25 s), max sample error vs sequential 0.04198459. No actual player navigation or human listening claim.

## Full re-encode

Initial zero-margin/fade tests preserved unaffected PCM bit-exactly before encoding, required peak zero pre-encode; output raw decoded 384000 frames and preserved tested chapters/artwork. Sparse [2.1,2.4) output 130364 bytes; distributed [1.1,1.3), [3.7,4.2), [6.1,6.3) output 122904 bytes. Native reconstruction reintroduced residual audio.

FAAD2 2.11.2 independently decoded AAC (FFmpeg ADTS demux, not independent container parser), 384000 stereo frames; first packet zero samples, following packets 2048 interleaved samples. Explicit D34–D39 synthetic trial settings only, no automatic widening:

| Margin each side / fade (ms) | FFmpeg sparse peak | FFmpeg distributed peak | FAAD sparse peak | FAAD distributed peak |
|---|---:|---:|---:|---:|
| 0 / 0 | 0.056693945 | 0.020498119 | 0.055831511 | 0.020437077 |
| 10 / 5 | 0.001550056 | 0.003298099 | 0.001550946 | 0.003303392 |
| 20 / 10 | 0.000593714 | 0.003353924 | 0.000593693 | 0.003353740 |
| 40 / 10 | 0.000000006123 | 0.000003047220 | 0.000000006123 | 0.000003047217 |
| 80 / 10 | 0 | 0 | 0 | 0 |

Outside authorized padded ranges, at 80 ms FFmpeg SNR sparse/distributed 30.89446/34.70094 dB; FAAD 30.89442/34.70084 dB. Zero margins FFmpeg 30.18211/30.27122 dB, FAAD 30.18211/30.27119. Metrics excluding only required words include intended margins, not unaffected fidelity. No general intelligibility or perceptual transparency guarantee. Tone workload only; speech/noise/short/edge/bitrate qualification and maintainer acceptance criteria unresolved. No invented threshold or Ogg threshold reuse.

## Selective reconstruction

Audio-only 8 s stereo control: remux ADTS with -0.021333333 s offset, edit list enabled, no timestamp shift. All 376 packet tuples and decoded PCM match original in identity control. AAC extradata changed SHA256 b3108813350006ef07740046fab14af9c374938867d16db02fe1a8baa5e72f10 to b65f22439176f7827a0d82a66b34477888f0287450985d8e3dc836d7e32ce79b. Matching ADTS object/rate/channels insufficient. Local windows encoded with four context frames either side; only overlapping packets substituted; no widening.

| Measurement | Sparse | Distributed |
|---|---:|---:|
| Selected / total packets | 15/376 | 45/376 |
| Unselected packet tuples | identical | identical |
| All PTS and durations | identical | identical |
| Decoded frames | 384000 | 384000 |
| FFmpeg required peak | 0.304573119 | 0.383448243 |
| FAAD required peak | 0.237036780 | 0.305086523 |
| FFmpeg outside SNR dB | 37.27655 | 31.40883 |
| FAAD outside SNR dB | 33.91986 | 29.29754 |
| FFmpeg max outside error | 0.24972889 | 0.29099945 |
| FAAD max outside error | 0.23996526 | 0.29458728 |

Fails native censorship evidence; codec config changed; no selective chapter/artwork test in audio-only specimen. Other selective designs not ruled out. Full encode simpler and better supported.

## Bounded benchmark

600 s synthetic stereo 48 kHz f32, 28800000 frames; 60 distributed 0.3 s ranges at i+0.1..i+0.4 for i=2,12,...592. Source 9793672 bytes SHA256 4ee609119b98914d7098c13ad1ffbe007f005a07783c2c74eb43b23f66d6a53b unchanged. Same editor/encoder/bitrate/thread option. Temporary mode WaveStorage source+edited PCM, streaming bounded pipes. Scratch excluding input/output 460800160 bytes vs 0. GNU time -v max individual-process RSS, NOT aggregate process-tree memory. Two same-host runs, no genuine cold cache claim or universal baseline.

| Mode | Initial s / RSS KiB | Safety-fixed rerun s / RSS KiB | Output bytes |
|---|---:|---:|---:|
| Temporary | 8.55069 / 96660 | 8.48223 / 96676 | 9668891 |
| Streaming | 8.12676 / 96656 | 7.60970 / 96784 | 9668891 |

All four output SHA256 6aa3f6c14ccc323c8c38e5ce14651c6e72f2005d327d09ad4cae0f4cde20a805. Actual WaveStorage.supports true for 3 h and false for 4 h 48 kHz stereo f32; no 4-hour workload run. Streaming avoids RIFF size limit; prefer for scratch savings/same output, with cancellation, backpressure, longer resource and timing qualification still needed.

## Safety and review

Refused truncated MP4, ALAC, two AAC tracks, WAV disguised as M4B. Real decoder generator close stopped child; injected ENOSPC in WaveStorage.write removed partial scratch. Native -n preserved preexisting sentinel but returned **0** with stderr already exists/Error opening output file. Self-review corrected extended wrapper to precheck fresh owned output and verify nonempty creation, clean failed scratch/output. Preliminary short probe retains original narrow disposable approach. Pytest 9.0.2 three deterministic experimental tests passed in 0.08 s: exact known Unicode source range/stale or splitting refusal, incomplete ADTS frame refusal, false-success and existing-output refusal. Safety-fixed metadata run and benchmark reran. No general process-tree timeout/cancellation, blocked pipe or native ENOSPC qualification. Single agent; no independent review claim. No locked local Task environment. CI separate, PR workflow does not execute native probes. Earlier checkpoint CI [run 46477164509](https://github.com/heaje/muteinous/actions/runs/46477164509) succeeded; final head requires exact evidence.

## Environment and licensing

Debian GNU/Linux 13 x86_64 kernel 6.18.57, AMD EPYC 9V74, 5 visible logical CPUs / cgroup 4 CPU quota, 4 GiB memory limit, overlay filesystem; CPython 3.13.5 partial-source environment not locked 3.14, no Task binary. No new downloads/installations. 
- FFmpeg/FFprobe 7.1.5-0+deb13u1 Debian package 7:7.1.5-0+deb13u1, libavcodec61/libavformat61/libavutil59 same version, GCC 14.2.0-19. SHA256 ffmpeg e8a8d46f5225f3062cec7c07fb145d58ae73c603cb740dcd5bad34bfb54e455a, ffprobe cefc5f81c0b18429cdbf8fa5a89e1e9c759235e10f93f9b329ff1b2fdff26f46. Build shared, --enable-gpl, x264/x265/vorbis/opus/dav1d/aom; GPL-2-or-later default flavor in installed Debian copyright. ldd reports 212 lines per executable including transitive entries; full graph clearance unresolved. Exact flags obtainable via ffmpeg -version; [upstream license](https://ffmpeg.org/legal.html). Standalone invocation/local use not redistribution clearance; obligations depend on actual build/artifact.
- FAAD2 Debian libfaad2 2.11.2-1, version API 2.11.2, SHA256 libfaad.so.2 87e85369d0cd0ae6468ab67266ce876376b8af384ef0cf87680066e246c78244. ABI checked against [tagged header](https://github.com/knik0/faad2/blob/2.11.2/include/neaacdec.h). Debian copyright GPL-2+, specific Nero attribution, frontend mp4read GPL-3+. Separate local decoder diagnostic only, not production or redistribution.
- Mutagen 1.47.0 installed, GPL-2-or-later per distribution metadata and [upstream](https://mutagen.readthedocs.io/en/latest/); [MP4 API](https://mutagen.readthedocs.io/en/latest/api/mp4.html). Reference only. PyAV absent; no need established, wrappers over same libavcodec not independent. SoX 14.4.2 present but no m4a. MP4Box/AtomicParsley absent. Recommend smallest eligible standalone FFmpeg/FFprobe, preferably reviewed LGPL-only build, with native narrow metadata preservation if verified.
- Preinstalled version/hash/copyright evidence only; exact upstream artifact signature, complete transitive inventory, redistribution/source offer, patents, target platform qualification/maintenance unresolved. Coordinate with #64; no new adoption or acquisition.

## Decisions and gates

D05/D07/D08/D184: synthetic native fidelity evidence (conditional full/metadata, selective failure). D06/D123/D124: bounded benchmark and scratch failure, not production guarantees. D23/D30: known narrow ASCII full-word mask and unaffected Unicode, not general grapheme editing. D167–D171: actual tool/build rights indicators, no acquisition/production selection. D160/D161/D165: experimental tests only; separate locked CI remains required. Existing coverage ledger and outstanding-verification register unchanged; reconcile at accepted merge per policy.

Remaining: conservative complete supported container/DRM detection, bounded native metadata preservation, robust cancellation/failure/resource handling, audio completeness over representative speech/short/edge ranges and acceptance policy, human player/listening, complete dependency rights/platform evidence, final exact PR CI and independent review disposition. AB3 should not start until maintainer accepts evidence and strategy; verify #53 prerequisite. No private file requested, #73 remains gated. No merge without maintainer acceptance.

## Maintainer-directed review correction checkpoint

Following independent review at `fe23d87e28e85f40e3d21a49c37fba320ac99213`, the maintainer authorized continued AB2 implementation. R01 investigate additional selective reconstruction techniques; R02 respect configured margins and refuse failed reconstruction; R03 compare native and eligible external metadata approaches; R04 prefer streaming subject to qualification; R05 representative measurements and human listening before acceptance criteria. These are investigation directions, not dependency adoption or final strategy selection.

F01: `MANIFEST.in` prunes experiments; package check explicitly rejects experiment paths in wheel and sdist. Locked build and independent review pending.

F02: additional generated-only qualification probe, run with `PYTHONPATH=src python experiments/native_m4b/profile_probe.py`, tested blob `a4bbea7bbc03aafd6fb45d203179284c7129e482`. Checks finite top-level box layout, narrow sample entries, attached image vs moving video, chapter track count, AAC representation, continuous packet timeline, actual single-entry edit list, priming/tail and strict decoded byte count. On the same Debian FFmpeg/FFprobe hashes recorded above, Python 3.13.5, rich stereo 384000 frames/2 chapters/1 cover accepted, mono moov-last and faststart 322371 presentation/322560 raw frames accepted. Moving video, fragmented MP4, faststart truncated by 4096 bytes and generated CENC-encrypted AAC refused. All seven source digests unchanged. Synthetic dummy encryption key/KID used only to generate refusal fixture; no decryption. Prior three deterministic experimental tests passed again (0.08 s). Narrow short generated profile only, not a general parser, bounded metadata scan, comprehensive DRM detection or independent container decoder; further ambiguous timing/structural cases and review pending.

F03–F05 outstanding; no final feasibility claim. No locked local Task environment, no acquisition, no AB3, no merge. The session performing these corrections is not independent of them; request a separate reviewer at the final revised head.

### Alternative selective reconstruction (R01 continuation; not selected)

Run `PYTHONPATH=src python experiments/native_m4b/native_selective_probe.py` (tested blob `9fc868a61b112b8dabcaa40088a6eafaf25a259a`, same local FFmpeg/FFprobe and FAAD environment). Unlike failed ADTS splice, this narrow audio-only generated single-chunk moov-last path uses a full-context edited AAC donor, copies selected native packets into original mdat, updates stsz, preserves source sample description, timing tables and moov contents. Checks original/donor packet positions, sizes, chunk structure, timing and actual decoder configuration; permits differences only in fixed generated ESDS/btrt bitrate hints (source hints remain unchanged, so accuracy of reconstructed bitrate metadata needs qualification). Explicit 80 ms margins/10 ms fade for both workloads; tested 0/2/4 extra donor guard packets each side, not increased muting intervals. Donor encodes original-quality shared-editor output; guard packet replacement can introduce additional lossy differences but does not widen the muted PCM regions.

| Workload / guard packets | Replaced / total | FFmpeg outside padded SNR dB | Max outside sample error |
|---|---:|---:|---:|
| Sparse / 0 | 23/376 | 69.552 | 0.007189 |
| Sparse / 2 | 27/376 | 69.557 | 0.003990 |
| Sparse / 4 | 31/376 | 61.750 | 0.008752 |
| Distributed / 0 | 68/376 | 58.953 | 0.027638 |
| Distributed / 2 | 80/376 | 57.085 | 0.011279 |
| Distributed / 4 | 92/376 | 54.308 | 0.012661 |

All six: zero requested-range peak in FFmpeg and FAAD2, 384000 frames, original AAC configuration hash and all timing preserved, unselected tuples exact, source unchanged. FAAD outside SNR matches to 0.001 dB; FAAD max outside error differs by less than 0.000006. Output hashes in order above: `0db0dca0c4e1217eca0efcc0f64b3add813f9ce4383ccfbf243f2505f491a2d8`, `f6f2150e52b3e1f7f15f87dbc52772618ce14fc4c92df7b513b3401988f19fd0`, `0aa6d1898db27b59a56cf4fb389868f7424cde1dedad6536ce5c3bddf5e497ae`, `c729e8a20511ca4eba1cdabce1a17f0e658edd56250391da3d330d859c82bb80`, `8433f1e6dd13eea79b75e7bc2696af52c4f893d8e2d0d06bb16cac5aafb80c30`, `12085ce242ab6847b1d09c89b885015a2f10d38c938cd6416c4aa0dec85afa86`.

This is positive synthetic evidence for **selective packet preservation**, not efficient selective encoding: donor currently re-encodes the whole track and the probe buffers short fixtures. Guard choice is experimental, no default. No arbitrary chunk tables, rich metadata/chapter interleaving, speech/transient or edge cases, long streaming, seeking or actual playback qualification. No numerical acceptance gate, no recommendation to publish this output, and no selection between native selective and full encode yet. F03–F05 remain outstanding. Original negative ADTS findings retained; initial verdict above is historical and not final selection after R01.

### Integrated rich-metadata full encoding baseline and R03 comparison

Run `PYTHONPATH=src python experiments/native_m4b/integrated_probe.py` (tested blob `f4631a924e3aaa391523bf4fb50cfb0f0fb2c8ff`). Rich generated stereo tone fixture with sparse known range, explicit 80/10 ms settings. Confirmed pre-encode outside-padded PCM equality; full AAC encode followed by native source meta preservation or optional installed Mutagen restoration, with separate audio-only (all original native tags retained) and combined (six controlled text fields + chapter edit) cases. All four outputs: original source unchanged; exact expected tag values/types, full ffprobe chapter records, encoded cover, reconstructed audio packet tuples unchanged by restoration; qualified single-entry timeline 384000 presentation/raw frames, two chapters, one cover. FFmpeg and FAAD required peak 0; outside padded SNR 30.89446/30.89442 dB, max outside error 0.385306/0.385600. Both metadata techniques produce byte-identical outputs per edit case, 128968 bytes. SHA256 audio-only `974250fdfba9d8b819b3606b8ea03f24f299e2cc534f18197952d525792ef1fd`, combined `52131049864c6b6957a8836e7ce3bb7992460dd0947f6e14a1c215f43b622cb5`. Single tiny-file restoration times native 0.67/0.60 ms; Mutagen 0.96/1.82 ms; not statistically meaningful or long-file memory evidence.

Comparison: native requires finite generated moov-last structure and source-backed text mapping, preserves entire source meta payload and avoids a runtime dependency; Mutagen supplies mature tag-writing functionality but is GPL diagnostic/reference only here and does not edit chapter titles through its API. Both use the same FFmpeg remux chapter path, and Mutagen validates tag signatures for both; no independent native metadata parser claim. Both short implementations buffer generated files. Neither technique selected, no adoption, no new acquisition. Compare additional eligible candidates if separately authorized; no available PyAV/MP4Box/AtomicParsley in current environment. F03 now has integrated positive sparse stereo full-encode evidence, still not final strategy qualification: selective rich reconstruction, mono output, distributed/representative speech cases, playback and additional metadata layout/rights evidence remain. F04/F05 remain open.

### Representative objective quality evidence (R05, F04 partial)

Run `PYTHONPATH=src python experiments/native_m4b/representative_probe.py` (tested blob `47ffb8b426a4f33fa32ddbfbe7ef8b3d06cb29fb`). Eight-second generated stereo mixture of seeded noise, transients, and five speech clips synthesized by existing FFmpeg flite filter, kal voice, original generic text. No ASR, human recording, new download, or listening claim. Installed Debian libflite1 2.2-7, libflite.so.1 SHA256 `490ffd91ee67acbe4279a6b736dafdacba7a88211985960282e27c0d2d7c6eaf`, local Debian copyright at /usr/share/doc/libflite1/copyright; upstream CMU Flite (http://cmuflite.org/). Fixture generation only, not a new adopted dependency; full voice/bundled-library redistribution clearance not established. Source SHA256 `34aefc674dc8d77507bca2cd5550539798431f58b4c59a64af928c4a8141975f`. Known insertion intervals [2,2.82975),[5,5.72575) include generator silence; edge intervals [0,.015),[7.985,8) are noise/transient stress, not words. Identity re-encode FFmpeg 15.7848 dB SNR, max sample error .119999. Exact pre-encode unaffected PCM verified for both explicit settings, all sources unchanged, all outputs pass narrow presentation qualification.

| Margin / technique | Replaced / total | FFmpeg maximum required peak | FAAD maximum required peak | Outside padded SNR FFmpeg / FAAD dB | Max outside error FFmpeg / FAAD |
|---|---:|---:|---:|---:|---:|
| 0 / full | 376/376 | .061933 | .069124 | 17.307 / 13.884 | .086791 / .089099 |
| 0 / selective (2 guards) | 90/376 | .062554 | .069124 | 16.448 / 16.272 | .085591 / .075371 |
| 80 ms / full | 376/376 | 0 | 0 | 17.288 / 14.022 | .070323 / .089327 |
| 80 ms / selective (2 guards) | 113/376 | 0 | 0 | 16.807 / 16.602 | .066226 / .066877 |

Per-range peaks and exact SHA256 printed by script; output SHA256 in row order: `91ae1fd37a753bb77b178e34f70560fae3dd1e0e634eacfe41eb156ee62a08a1`, `e104552a01a0773547e9cb81bda66cf9c87282e708509430ee160d3c6e8064e0`, `51cfd21c1787a1d0286462ad2519d6bb798e5f74c56307265d635e591abcf453`, `ecf3e45164436b94e68fde4195e6f3ef5649e7cff28b0d6d4e2235fb9b0c2dbd`. Zero-margin residual is retained as negative evidence, not publication; 80 ms/10 ms trial is explicit, never widened. Selective advantage is material for encoded preservation and tone SNR but not uniform SNR improvement on this mixed workload; do not infer transparency, speech intelligibility or final quality thresholds. Human listening, real player navigation, additional representative edge-word/bitrate/timing and localized continuity evidence remain open. No audio hardware in current sandbox; no human listening performed. No native artifacts committed.

### Simultaneous resource and interruption evidence (R04, F05 partial)

Run `PYTHONPATH=src python experiments/native_m4b/resource_probe.py` (tested blob `9ea509dc4a64ed1f964b44548515235c36034e7c`). POSIX-only supplemental 120-second workload, existing benchmark scripts unchanged, installed psutil 7.2.2 (BSD-3-Clause per installed metadata), no acquisition or dependency adoption. Poll owner plus current descendants every 20 ms; sum RSS includes shared pages multiple times, is a sampled peak not exact physical usage; elapsed includes child startup and shutdown, excludes later qualification. One run per mode, not general performance. Source SHA256 `354c72f38c2b8ffdc8ec7df2b26687e280dcb889a5f6043c8533aa1fec6d5cd4` unchanged.

| Mode | Elapsed s | Peak sampled summed RSS bytes | Concurrent FFmpeg processes observed |
|---|---:|---:|---:|
| Temporary | 2.936 | 136720384 | 1 |
| Streaming | 2.294 | 172232704 | 2 |

Both completed outputs SHA256 `3e63c927d98ca918fa2f0932713c3726ba694248de0ac420d5e2a501bb146b0a` and qualified narrow timeline/strict decoded count 5760000 frames. No scratch remained. SIGINT delivered only to Python owner after observing at least one native child (temporary) or two (streaming); both returned -2, no observed surviving native child before emergency cleanup, no partial output or WAVE scratch, interrupt-to-exit observed ~0.144 s each. This is real interruption evidence, not a proven blocked-pipe or process-tree cancellation contract. Temporary cancellation sampled early decode, not every stage; no explicit native ENOSPC, Windows, long-duration aggregate or worst-case memory guarantee. Existing benchmark uses zero margins; matching and structurally qualified outputs do not establish censorship completeness. Streaming saves scratch but increases simultaneous RSS on this workload. Further qualification against chosen native reconstruction, full cancellation/backpressure and output validation remain open. No automatic fallback or final selection.

## Second independent review follow-up (implementation checkpoint, not acceptance)

Following [review at 41260f3](https://github.com/heaje/muteinous/pull/77#issuecomment-7291665531), F01 remains resolved; retain historical measurements above without reinterpretation. This checkpoint adds focused F02–F05 experimental corrections; no final strategy or quality threshold selected, no human listening claim. All tools remain previously eligible local experiment tools only.

- F02: `bounded_native.py` reads only finite box headers and capped moov; validates native stco/stsc/stsz extents against mdat and AAC demux packet positions/sizes, rejects overlapping track extents. Profile probe adds non-unit edit rate and invalid chunk-offset negative controls. Explicit 16 MiB moov/index diagnostic budget is an experiment limit, not an audiobook support default or exact Python RSS bound. FFprobe JSON and sample index still scale with duration; no production parser claim.
- F03: narrow moov-last native meta restoration now copies the preceding native bytes in 1 MiB blocks, and hashes files incrementally. Integrated chapter expectation comes from source plus the explicit title edit, not the shared remux. External comparison copies media in blocks before Mutagen save; no claim Mutagen internals are bounded. Faststart inspection remains distinct from supported metadata rewrite layout. Rich full encode remains the leading candidate, not selected; native donor needs full-track encoding, additional chunk/metadata handling, and showed no uniform mixed-speech SNR improvement. Preserve its positive encoded-packet evidence, but recommend against prioritizing further selective engineering unless listening/comparison demonstrates a practical advantage. No efficient selective encoder required.
- F04: representative probe reports 1024-frame windows before/after actual padded and selective packet-switch boundaries, RMS/max error against intended edited PCM, boundary first-difference error and same-location identity controls. These are diagnostics, not thresholds. Generated insertion ranges remain distinct from actual spoken word boundaries; no claim of human intelligibility or speech at file edges. Use `python experiments/native_m4b/representative_probe.py --keep /fresh/owned/local/directory` to retain generated source, identity, full and selective candidates for local listening (never upload them). Compare each word/transition, navigation/seek in a real player, document observations and hashes. Actual word-boundary/edge-word and human listening evidence still required.
- F05: resource probe now uses explicit 80 ms / 10 ms trial settings, measures every required decoded range in bounded blocks, and exercises a suspended native encoder followed by owner-only SIGINT in both transports. On Linux report whether /proc owner wait channel actually showed pipe_write; suspension alone is not proof of blocked write. Historical zero-margin benchmark remains reproducible with original command; optional --trial-80-10 flag is not a new default. Diagnostic watchdog, sampled RSS and observed-child limitations still apply. No native ENOSPC or worst-case long-form guarantee; do not interpret nonzero residual as recognizable speech or approve output solely from these metrics.

Re-run exact scripts with `PYTHONPATH=src` using already eligible tools, no new acquisition: profile_probe.py, native_metadata_probe.py, integrated_probe.py, representative_probe.py, resource_probe.py, and experimental pytest as above. Final exact CI, separate independent review, human listening/real-player evidence and maintainer selection remain gates. No merge, #70 closure, branch sync, #71 start, or production adoption.

### Focused implementation-session verification

The new bounded helper and revised profile probe were retrieved/reproduced locally with exact Git blob hashes `f062b5204cba06807ab30f70bbcf189ccce399d1` and `ddd591cbd8df1f26e46f0df28dd0af83fa66c395`. The local harness used installed FFmpeg/FFprobe and thin local adapters for imported helper functions, not a complete exact-checkout run. The rich generated profile had chapters, cover and an opaque metadata tag, not the full original rich fixture. Results: 316 mono/faststart sample extents and 318 rich-fixture extents reconciled; unchanged moov-last copy byte-identical; faststart rewrite and truncated layout refused. The revised profile accepted stereo rich (384000 presentation/raw frames, two chapters, one cover), mono and faststart (322371 presentation / 322560 raw frames). Rejected video, fragmented, truncated, encrypted, non-unit edit-rate and invalid-chunk fixtures. All nine inputs remained unchanged. This is focused synthetic evidence only. No exact full integrated/representative/resource run, Task validation, human listening or new independent review completed in this implementation session; direct Git access failed DNS and Task was absent. No acquisition. Remaining checks are not passes.

## Third implementation continuation — measured qualification, not acceptance

Maintainer authorized continued correction following the second independent review. Existing R01–R05 remain binding. Predecessor `cb12d9bce7b6154fa3019c6dfc5b704e493d8584`. [Run #246](https://github.com/heaje/muteinous/actions/runs/46516682824) initially passed Windows/Linux with macOS cancelled; requested the cancelled job rerun; all three jobs subsequently returned success on this run. These are routine package/test checks, not native qualification. New commit needs its own exact CI and independent review.

### Executed verification

Direct Git checkout still fails DNS; no Task binary or locked local environment. Locally reconstructed API-sourced files and verified Git blob identities: shared PCM/storage/WAVE `1a4a7e76`, `a2d41ff7`, `d7e50477`; bounded_native `f062b520`, extended `f8f7b78b`, native_metadata `b2751925`, profile `ddd591cb`, resource `33b3b3ca`, FAAD `b7ab7d33`, integrated `f0044339`, representative `82cbefe1`, experimental tests `ede962a0`, native_selective `9fc868a6` (initial local transcription differed by one indentation space, corrected and hash verified; representative execution used the semantically identical indentation variant). Imported local excerpts of metadata_safety (all functions exercised by these runs, including the rich fixture) and preliminary (metadata string generator only), not complete hash-verified modules. Thus actual shared editor and primary native probes executed, not a complete exact checkout, full experimental suite or independent reviewer run. CPython 3.13.5, FFmpeg/FFprobe 7.1.5 Debian, FAAD and Flite executable/library SHA256s match earlier report, Mutagen 1.47.0, psutil 7.2.2, pytest 9.0.2; no downloads or installations. Three experimental pytest tests passed (0.07s).

- Profile: rich stereo 384000 presentation/raw, two chapters/one cover; mono and faststart 322371 presentation/322560 raw; all accepted. Six refused (moving video, fragmented, truncated, encrypted, non-unit edit rate and sample outside mdat). All nine source digests unchanged. F02 substantially addressed for this finite generated profile, not arbitrary MP4/DRM.
- Integrated: all four audio-only/combined native/Mutagen outputs retained tag values/types, source-derived chapter records, encoded cover, remux audio packet tuples and source unchanged, with 384000 presentation frames and zero required peaks in FFmpeg and FAAD. Both pairs matched earlier exact output hashes (974250fd… and 52131049…). Full encode outside padded SNR 30.89446/30.89442 dB, maximum error .385306/.385600. No human quality inference.
- Representative: source and four output hashes match historical report; 80/10 both methods zero required peak in both decoders; zero-margin failures reproduced. Local 1024-frame boundary diagnostics at 80/10: full max local sample error .041861, max first-difference error .007567 (8 boundaries); selective .060128/.020419 (14 boundaries including packet switches). Identity controls at these respective boundary sets .110910 sample max and .019636/.020905 first-difference max. At zero margins full .086791/.098539, selective .085591/.148145. Different boundary sets and no approved numerical gate; use as diagnostic evidence, not a perceptual ranking.
- Resource: 120s audio-only, explicit 80/10. Temporary 2.486s/136708096 sampled summed RSS bytes; streaming 2.195s/172302336 bytes. Both 5760000 presentation frames, all 12 required-range peaks zero, byte-identical output SHA256 `0c4d2dc81eca83c2bfebdcda853388896fc4360b7ff4e90a3df147beb9b2af84`; unchanged source. Both ordinary owner-only SIGINT tests refused and cleaned. Both suspended-encoder tests observed actual Linux pipe_write wait; owner-only SIGINT returned -2 in each, no observed surviving native child, output or WAVE scratch; interrupt-to-exit .213/.207s (streaming/temporary). Sampled RSS can double count shared pages; only this workload and interrupted stages.

### Added follow-up probe (F03–F05)

`PYTHONPATH=src python experiments/native_m4b/followup_probe.py` from repository root with previously eligible tools. Local tested file Git blob `92acc6d5a65e7c332aeaa02c28e8d8316df4e803`; full script executed before final one-line core-dump limit addition, write-failure cases rerun after it. Short generated isolated words at file boundaries, rich mono and stereo, and native file-size-limit failure. No new dependency or production code. All reported settings explicit trials, not default.

- Edge speech: isolate Flite words by removing only exact zero leading/trailing samples (one leading sample each in this build; trailing silence can remain nonzero). Place entire first/last waveform at the two file edges; required ranges [0,0.8297291667) and [7.2742708333,8). This is known waveform insertion, not human-verified phonetic boundary or ASR. At zero margins full and selective peak ~3.339e-6 and 8.758e-7 in both decoders; at explicit 80/10 both ranges zero in FFmpeg and FAAD, selective 86/376 packets (79/376 zero-margin). Unaffected pre-encode PCM byte-exact, source unchanged. Output hashes zero full 88d0693afdb6815ad37be5818a35e383b55c0cfd82992f9ec98393f2578af961; zero selective d0f4c9a25a01e89aafd92370e6f2edc794120d5d214cd47271205740222ac667; 80/10 full 1a498d18a9083d1e1dff5263dcfed4952aee9d5650be8aa3c68a376be51f9dd9; selective 9b5c8a8849cb5a9a92560c829ef0a6ba0bd5f14d584447c6706a0ef666793890. No audibility claim.
- Rich mono 44.1k, 7.31s, AAC-LC 64kb/s requested, 322371 presentation/322560 raw, two chapters and cover. Full encode with explicit bounded word padding/trim, two distributed requested intervals, exact unaffected pre-encode PCM; native restoration preserved tag types/values, source chapter records, encoded cover and remux audio packets. FFmpeg required peaks zero, source unchanged; SHA256 7dbb9c5ea00628ab68ce5a8ed37015191fb5c9642b4ce4c310043d62edf993cf. FAAD diagnostic remains stereo-only. Native CLI seek at 3.655s, 11025 frames, max sequential-window error .137393 source/.137398 output (nonexact); not proof of acceptable navigation.
- Rich 120s stereo 48k, same native restoration after both transports. Both output profiles, exact native tags/chapters/artwork and audio packet tuples retained vs expected; source unchanged. All twelve required peaks zero; outputs byte-identical, 1870930 bytes, SHA256 29a066dd380f7fc4a3e8cfd1532d491cfb058983f6c7a16ab04b881542dcc626. Transport 2.219s / 1.915s, temporary PCM scratch 92160160 bytes / streaming zero; full encode+remux+restore+structural validation 3.621s / 3.186s (excludes subsequent peak and seek checks). Native compressed intermediate files remain in both modes until owned directory cleanup; no zero total scratch claim. CLI chapter seek 60s returned 12000 frames and max error .0096522 vs sequential. Finite box-copy budget and index diagnostics are not a long audiobook worst-case memory guarantee.
- POSIX native write failure: cap only the actual FFmpeg encoder at 65536 output bytes via RLIMIT_FSIZE, disable core dumps. Both encoders terminate -25 (SIGXFSZ), decoders 0, refusal propagated, all observed children reaped, no output or WAVE scratch left and source unchanged. This is real native output failure, not ENOSPC; actual disk exhaustion, Windows native cancellation and full long-duration aggregate resource limits remain unqualified. Do not deliberately exhaust shared storage.

### Remaining acceptance and human evaluation

F01 remains resolved. F02 narrow generated profile, F03 full encode with rich stereo/mono and bounded-copy metadata, F04 objective localized/speech-edge evidence, F05 blocked-pipe/real output failure and validated rich transport evidence have all advanced. Keep the full AAC encode + narrow native metadata preservation + streaming PCM leading recommendation, metadata-only encoded copy; retain native selective full-context donor as an evidence-backed alternative, not a selected strategy. It preserves original packets but requires full-track encoding and additional container machinery, mixed-speech SNR/transition results are not uniformly better. No requirement to expand it to arbitrary chunk layouts without evidence of practical advantage. No final tool/strategy, default margin or acceptance threshold is authorized.

Human listening/actual player navigation remain unperformed. To generate local comparison files (never upload generated audio or artwork to GitHub/CI; no proprietary/private file needed), use already eligible environment:
```sh
export PYTHONPATH=src
python experiments/native_m4b/representative_probe.py --keep /fresh/owned/ab2-mixed
python experiments/native_m4b/followup_probe.py --keep /fresh/owned/ab2-followup
```
Compare mixed source/identity/full-0.08/selective-0.08 and zero-margin negative controls at the two known insertion intervals and transitions; compare followup edges source/full/selective at beginning and end and retained middle phrase. Note whether any required word is recognizable, whether adjacent speech and transitions are acceptable, and relative artifact preference. Open base source/remux, mono source/native and rich source/temporary/native and streaming/native in a real M4B player; verify chapter names/positions/navigation, artwork and duration. Record player/version/platform, exact file SHA256, observations, and any refusal; no audio or transcript upload. CLI seek results are not real-player acceptance. If prerequisites unavailable, obtain explicit authorization or disposition, never pretend a listening check passed. Once results are available, maintainer decides strategy/quality criteria or negative feasibility and separate reviewer assesses final head. No AB2 acceptance/merge, #70 closure, #53 sync or #71 start here. Licensing and platform obligations remain coordinated with #64.


## Fourth continuation — hash-verified probe execution and long rich-container qualification

Started at `71c3444d45c6c4261aaa7515e132065374e92e0c` (base `369682b36d270530d163064ba0337d1a631da2f9`), not the older requested checkpoint. Direct Git DNS and missing Task still prevented a complete local checkout/locked development run. Reconstructed the actual experimental Python files and shared PCM/storage/WAVE modules through the authorized GitHub API, verifying Git blob hashes against the tree before execution and matching all subsequently changed code blobs to the committed objects. This is exact-code experiment execution, not a complete checkout or independent review. Local CPython 3.13.5; Mutagen 1.47.0, psutil 7.2.2, pytest 9.0.2; existing Debian FFmpeg/FFprobe 7.1.5, FAAD 2.11.2 and Flite, no installation or acquisition. Native hashes matched preceding inventory: FFmpeg `e8a8d46f5225f3062cec7c07fb145d58ae73c603cb740dcd5bad34bfb54e455a`, FFprobe `cefc5f81c0b18429cdbf8fa5a89e1e9c759235e10f93f9b329ff1b2fdff26f46`, FAAD library `87e85369d0cd0ae6468ab67266ce876376b8af384ef0cf87680066e246c78244`, Flite library `490ffd91ee67acbe4279a6b736dafdacba7a88211985960282e27c0d2d7c6eaf`. No new runtime dependency or distribution decision.

### Actual probe and regression execution

From repository-root equivalent with `PYTHONPATH=src` and existing eligible tools, executed `python experiments/native_m4b/<name>_probe.py` for preliminary, metadata_safety, native_metadata, profile, faad, native_selective, integrated, representative, resource and followup; `python experiments/native_m4b/extended_probe.py selective`; and `python -m pytest -q experiments/native_m4b/test_experimental_contracts.py`. The documented representative/followup `--keep` runs also generated the local listening fixtures. Initial representative execution was interrupted by the tool time limit; completed rerun and final revised script both exited zero. All the other named executions completed; expected negative trials are negative feasibility evidence, not successful censorship. Earlier 600s transport-only benchmark is supplemented by the new 600s integrated workload below, not used as a substitute for it.

- Preliminary/extended/FAAD: metadata stream copy retained all 376 packet tuples/artwork. Full zero-margin residual sparse/distributed .056694/.020498, ADTS selective .304573/.383448 (FAAD .237037/.305087), ADTS config changed. Mono 322371 presentation vs 322560 raw frames, priming 1024, final packet duration 835. Explicit 80ms margins/10ms fade full trials yielded zero peaks in both decoders. These settings remain trials only.
- F02: actual three accepted specimens (rich stereo 384000 presentation/raw frames; mono and faststart each 322371/322560); six refusals (video, fragmented, truncated, encrypted sample entry, nonunit edit rate, sample outside mdat); source unchanged. Faststart inspection is not faststart reconstruction. Narrow generated profile only, not general MP4/DRM support.
- F03: plain FFmpeg remux drops six protected tags; reference restoration and native metadata-only preservation now fail the experiment on any false invariant. Native metadata-only passed complete source-derived chapter comparison, tag values/types, packet tuples, AAC configuration hash, decoded PCM byte equality, artwork and source hash. Integrated native and Mutagen comparison passed audio-only and combined variants: same source profile, intended tag edits, unchanged tags/types, source-derived chapter records, cover and remux audio packets; zero required-range peaks with FFmpeg and FAAD at explicit 80/10. Full AAC rich mono follow-up passed with 322371 presentation/322560 raw frames, two chapters, artwork, zero peaks in two intervals, unchanged source; output SHA256 `7dbb9c5ea00628ab68ce5a8ed37015191fb5c9642b4ce4c310043d62edf993cf`. CLI seek errors remain nonzero, not real-player acceptance.
- Native selective full-context donor: all six sparse/distributed and guard 0/2/4 trials retained nonselected tuples, timing, configuration and source. Selected packet counts 23/27/31 sparse, 68/80/92 distributed, out of 376. Required peaks zero in both decoders. FFmpeg outside SNR 69.55/69.56/61.75 dB sparse and 58.95/57.09/54.31 dB distributed. This candidate requires full-track encoding plus splice machinery; mixed speech does not show consistent fidelity improvement. Do not invest further in speculative selective encoding absent a demonstrated practical requirement.
- F04: generated mixed speech/noise/transients, edge insertion intervals and localized continuity diagnostics reproduced. Mixed identity SNR 15.7848 dB (FFmpeg); explicit 80/10 full outside SNR 17.2884/14.0217 dB (FFmpeg/FAAD), selective 16.8067/16.6021 dB, 113/376 packets replaced. Both had four zero residual peaks in both decoders. At zero margins maxima .061933/.069124 full and .062554/.069124 selective, not adequate evidence of censorship. Actual isolated edge-word insertion ranges [0,.8297291667), [7.2742708333,8); both strategies zero with 80/10, nonzero at zero margins. No inferred human intelligibility or phonetic boundary claim. Localized continuity and identity controls remain diagnostics only.
- F05: fresh 120s audio-only transport test: temporary 2.485s/136695808 sampled sum RSS bytes, streaming 2.507s/172343296, 1/2 observed native children; same SHA256 `0c4d2dc81eca83c2bfebdcda853388896fc4360b7ff4e90a3df147beb9b2af84` and 12 zero required peaks. Ordinary owner-only SIGINT returned -2, no observed orphan, output or WAVE scratch. Both suspended-encoder trials observed actual Linux pipe_write wait; cancellation to exit .186s temporary/.228s streaming, same cleanup. Actual RLIMIT_FSIZE output-write failures reaped children (temporary [0,-25], streaming [-25,0]), cleaned outputs and scratch, and preserved source. Earlier injected ENOSPC cleanup reproduced; no deliberate exhaustion of host disk or genuine OS ENOSPC claim. Rich 120s native outputs match `29a066dd380f7fc4a3e8cfd1532d491cfb058983f6c7a16ab04b881542dcc626`, 1870930 bytes, 12 zero peaks, source unchanged.

Commit `c393d5762f765bb8766702e3e709f4cdfdf014a7` enforced metadata/source/refusal invariants and added bounded-copy/exclusive-create/unsupported-layout regression. Fresh native metadata, metadata safety and profile probes passed. The following changes enforce full profile equality, metadata/artwork/audio-packet/source invariants in the integrated probe; enforce selective packet/config/timing/source preservation and profile equality; enforce representative profile and source invariants. All three revised probes reran successfully; final regression suite **4 passed in 0.05s**. Numerical quality diagnostics intentionally remain measurements, not invented pass criteria. Code blobs: metadata safety `623be2638bf6f0da2b1ceaee7eb96ab44e1b94b6`, native metadata `7638732b1a17bb5758fe87a652a5b83afd11ff4e`, profile `62d03055003016ec84d873b2543c49e90c66a9d5`, tests `7ed2f46095253fbcaa9be3f33304235022dfb3fc`, integrated `9692368a00f9785a783598d0dbdedbdc398d150a`, native selective `e2e0a4634dd3fe294d0ffae0440a27d90ad75006`, representative `229f9d73e8a687624d650cb7cd50757e6e168daf`. Unchanged resource `33b3b3ca68430d52983b932f2dcd78a76ebcd008`, followup `92acc6d5a65e7c332aeaa02c28e8d8316df4e803` matched actual execution. Shared PCM/storage/WAVE and unchanged preceding probes matched initial tree hashes. No production code changed.

### New 600s rich-container resource experiment

```sh
PYTHONPATH=src python experiments/native_m4b/rich_resource_probe.py
```

Tested new script blob `720fd43becf8ba5d678dceabcd905b215c736e9a`, actual repository helpers from the preceding probes. Generated 600s 48k stereo AAC-LC sine with two chapters, artwork and rich tags; both modes use explicit 80ms margins/10ms fade, 60 distributed required ranges. Measure each transport and the remux/native metadata restoration plus its structural preservation validation as separate subprocess stages. Sample process-tree RSS, FFmpeg/FFprobe concurrency, and logical work-directory file sizes every 20ms; child startup included in stage time, separate final decode/peak checks excluded. Input fixture generation and observer process excluded; RSS sums can double-count shared pages, sampled peaks can miss transients, storage is logical file length not allocated disk blocks, no cold-cache/repeated statistical or production-bound claim.

| Mode/stage | Elapsed s | Sampled sum RSS bytes | Observed native children | Sampled peak work bytes |
|---|---:|---:|---:|---:|
| Temporary transport | 11.800 | 143171584 | 1 | 469983392 |
| Streaming transport | 9.783 | 180027392 | 2 | 9337769 |
| Temporary remux/restore/validation | 4.480 | 195399680 | 1 | 28017060 |
| Streaming remux/restore/validation | 4.327 | 195203072 | 1 | 28017060 |

Transport inner timings 10.865s vs 8.999s; exact PCM scratch 460800160 bytes vs zero; both encoded outputs 9337769 bytes, SHA256 `bfe6800f53c4c0de4d6bfb0bb8cc94c904acea000b8cf9b09e780645a4c949be`. Both restore stages preserve source-derived tags/types, chapter records, artwork, audio packets and profile; retained plain remux 9338884 bytes and final native 9340407 bytes (three compressed files total 28017060 bytes per mode, including output). Both final SHA256 `837b8fdc69e8ea46153dfea011bda7002266c5b527cd9cdbc81a9aa999b7b5c1`, 28800000 presentation/raw frames, two chapters, one artwork; all 60 measured peaks zero, no retained WAV, source unchanged. Owned temporary root removed on normal completion. Streaming avoids PCM scratch but uses more concurrent native RSS; remux/restore validation has separate memory and compressed staging costs. No claim of zero total scratch or universal long-book bound. Full-context donor selective remains a feasibility alternative, not the recommended implementation candidate; the donor inherently repeats the same full-track encode and adds packet splicing, and no full-length donor benchmark is claimed.

### Acceptance and strategy recommendation

F01 remains resolved (distribution exclusions preserved, existing locked packaging checks passed). F02/F03 have materially strengthened narrow generated-profile and objective integrated evidence, but dispositions are not final independent-review acceptance. F04 objective evidence and F05 measured resource/failure evidence now include executed edge, rich, 600s, real backpressure and write-limit cases. Human listening/actual player use, separate independent review, final maintainer selection, eligible tool acquisition/distribution/platform qualification and production limits remain open. F04 must not be closed on objective metrics alone. F05 does not establish all host failure/cancellation guarantees. Retain R01–R05 and D184 (originally D172): recommend encoded copy for metadata-only, full AAC for audio edits conditional on listening, bounded native metadata preservation, streaming PCM, explicit margins/fades with refusal rather than silent expansion, and objective plus human quality verification before numerical criteria. No default margin, threshold, dependency adoption or architecture decision selected.

Local listening comparison files were generated without uploading audio: use existing `--keep` commands above. Mixed source SHA256 `34aefc674dc8d77507bca2cd5550539798431f58b4c59a64af928c4a8141975f`, identity `a42c7d1cb74dbac24bc9af830cbac47aa482753c6bf97b3ab2cb87ed8b322d1a`, full 80/10 `51cfd21c1787a1d0286462ad2519d6bb798e5f74c56307265d635e591abcf453`, selective 80/10 `ecf3e45164436b94e68fde4195e6f3ef5649e7cff28b0d6d4e2235fb9b0c2dbd`. Compare mixed [2,2.82975), [5,5.72575) and surrounding speech, beginning/end transients, then isolated edge words and retained phrase at 3s; listen to original and identity first, compare full/selective and zero-margin negative controls without changing gain, repeat transitions. In a real M4B player use followup base source/remux, mono source/native and rich source/both native outputs; inspect artwork, chapter title/position, duration and seeking at 3.655s mono / 60s rich. Record exact fixture hash, player/version/platform, residual recognizable words, unintended changes, transitions, navigation and artifact preferences, and explicitly mark any unavailable test. No audio/transcript upload. Maintainer must supply human observations or explicitly direct an alternative authorized verification process; no numerical threshold or strategy acceptance can be inferred before that.

CI verified on predecessor `71c3444` runs 46536077744 and 46536130497 (success), original 46516682824 success after rerun, and first continuation `c393d57` [run 46549041529](https://github.com/heaje/muteinous/actions/runs/46549041529) Windows package/lint/format/type/decisions/conventions/version/pytest and Linux/macOS portability/package tests all success. Final head CI to be recorded against its actual SHA in PR discussion, not inferred. Exact full local locked Task run and complete local checkout unavailable; no independent-review claim. Leave PR draft, issue open, no AB3, sync, merge, dependency adoption or release expansion.

## Fifth continuation — Windows FFmpeg 9.1 reproduction, human listening and VLC qualification (2026-11-30)

### Scope and authorization

Maintainer-authorized local external verification of the outstanding D184/R05/F04 human-listening and real-player items. Tested revision: scripts at `67a40ad`, plus portability commit `d355b4a` (this section's revision). PR #77 was squash-merged into `poc/audiobooks-m4b` as `f6f5dc5` (identical tree to `67a40ad`); this continuation is follow-up [draft PR #81](https://github.com/heaje/muteinous/pull/81). The maintainer was physically present and performed all listening and player interaction; the coordinator agent generated fixtures, ran objective checks, and recorded the maintainer's observations verbatim. This was not an independent review. No audio, artwork, or transcript was uploaded; fixtures were kept only in a local owned directory outside the repository.

### Environment

- Windows 11 Pro 10.0.26300, AMD Ryzen 9 9900X, 31.6 GB RAM; no WSL distribution.
- Locked `uv` environment: CPython 3.14.10, uv 0.13.10, Go Task 3.54.0, pytest 9.2.0, psutil 7.2.2 (locked dev group). Mutagen 1.48.1 was added only ephemerally via `uv run --with mutagen==1.48.1` (maintainer-approved local experiment use; not in `pyproject.toml` or the lockfile; GPL reference/diagnostic only, as before).
- FFmpeg/FFprobe/FFplay 9.1 `full_build` from www.gyan.dev, installed by the maintainer via winget package `Gyan.FFmpeg`; static GPLv3 build (`--enable-gpl --enable-version3 --enable-static ... --enable-libflite`). SHA-256: `ffmpeg.exe` `3AB4A9C404504EBFF6662D6A48661DB952F88EE7FB7D5949A711CAD7A763B2CF`, `ffprobe.exe` `FF181A5B52664AAE7A9F673C3A718440706B33511E8A3E38064FF4F21F1A7BED`, `ffplay.exe` `35FA7C57B0C9E7FE64991F70DFF52C5A273FCE47D0FC329E7820362108590700`. Unlike the Debian 7.1.5 record, this uses a different AAC encoder/demuxer version, so encoded hashes differ from earlier sections; earlier hashes are not expected to reproduce.
- VLC 3.0.23 (`C:\Program Files\VideoLAN\VLC\vlc.exe`), SHA-256 `BFA5740F028A8F310CA01C779BBC5F2F1B435C41539C54DE592F715BB0C10389`, default settings (no equaliser/effects enabled). Windows Media Player (`Microsoft.ZuneMusic` 11.2609.11.0) was installed but `.m4b` had no file association and was not used.
- Local tool rights: local experimental use only; no redistribution clearance. The Gyan build is GPLv3 static and is not a distribution candidate as-is; coordinate with [#64](https://github.com/heaje/muteinous/issues/64).

### Not performed (explicit)

- FAAD2 independent decoding: the probe loads Linux `libfaad.so.2` through ctypes, unavailable on Windows. The maintainer confirmed Muteinous must remain cross-platform and FAAD2 was only ever an experiment-time diagnostic, never a dependency. In this run `faad_probe.independent_decode` was replaced in-process by the FFmpeg decode, so every `faad_*` field printed on Windows is **INVALID** and is not reported. Earlier Debian FAAD evidence stands unchanged.
- `resource_probe.py` (POSIX-only) and the `followup_probe.py` RLIMIT_FSIZE write-failure diagnostic (printed “untested: POSIX file-size limit unavailable”) were not performed. No Windows cancellation, backpressure, or native write-failure claim.
- `rich_resource_probe.py` ran, but its native-process count reads 0 on Windows because psutil reports `ffmpeg.exe`; that column is invalid on Windows. Its RSS/time values are single sampled runs and not comparable with Linux.
- Second real player, additional listeners, and other output devices were not tested. Listening used the maintainer's own system audio (device not recorded).

The exact in-process harness was not committed:

```python
import sys, runpy
import faad_probe, extended_probe
def stub(path): return extended_probe.raw_decode(path)
faad_probe.independent_decode = stub   # FAAD not performed; faad_* fields invalid
target = sys.argv[1]; sys.argv = [target] + sys.argv[2:]
runpy.run_path(target, run_name='__main__')
```

It was run as `uv run --locked --with mutagen==1.48.1 python -c "<harness>" experiments/native_m4b/<probe>.py [args]`, with `PYTHONPATH=src;experiments/native_m4b` and the FFmpeg 9.1 `bin` directory first on `PATH`.

### FFmpeg 9.1 portability finding (commit d355b4a)

Initial runs at `67a40ad` failed qualification on valid, semantically identical files:

1. `mvhd` timescale was written as the media rate (48000; 720000 or 4410000 after remux) instead of 1000, producing `ambiguous edit list`.
2. Mono tail trim was signalled as last packet duration 1024 plus `Skip Samples` `discard_padding` 189 (Debian 7.1.5 used duration 835). FFmpeg 9.1's decoder now outputs exactly the 322371 presentation frames (`raw = presentation`), triggering `unsupported presentation timeline`.
3. The chapter track was remuxed with time_base 1/720000 instead of 1/48000 at identical second positions; raw FFprobe chapter-dict comparison failed.

Commit `d355b4a` qualifies on the exact duration identity with any positive timescale, subtracts last-packet discard padding at the presentation end (refusing padding < 0 or ≥ last duration), and compares chapters by order, title, and exact rational start/end (`chapter_records`). All previous refusals remain. Initial in-memory equivalent patches were used to find all three issues before the commit; failed partial outputs were retained locally and not used. Implication: production qualification must rest on semantic container invariants, not one FFmpeg version's representation, and the native tool version must be pinned/qualified ([#64](https://github.com/heaje/muteinous/issues/64)). `preliminary_probe.py` was intentionally not changed and now prints `chapters_equal: false` for the same time_base representation reason.

### Objective results at d355b4a (FFmpeg 9.1, Windows)

All ten probe runs exited 0: representative, followup, profile, native_metadata, metadata_safety, integrated, native_selective, preliminary, `extended_probe.py selective`, and rich_resource. Experimental pytest: 6 passed. Every artifact used for listening/player tests was regenerated by committed code byte-identically (16/16 SHA-256 equal).

- Profile: accepted rich stereo (384000/384000 frames, 2 chapters, 1 cover), mono and faststart (322371 presentation = 322371 raw); refused video, fragmented, truncated, encrypted, ambiguous-edit (rate 2), and invalid-chunk; all sources unchanged.
- Metadata-only (native moov transplant): tags, chapters, packets, AAC configuration, decoded PCM, and artwork equal; source unchanged; output byte-identical to Mutagen reference (`9d6e582d…`). Plain remux still drops the six protected tags (ISBN, NARRATOR, PUBLISHER, SERIES, SUBTITLE, opaque).
- Integrated full AAC (rich stereo tone, explicit 80/10): native and Mutagen restoration byte-identical per case (audio-only `ebe8859eb885462bb1124707f2884fdd0070c292d8aaee37fa64ed453bdb6525`, combined `8191adc00a51ebb34e5b63a78e4bd390917226e4db52d7ece2a643486a739bcb`); required peak 0; outside-padded SNR 60.67 dB (Debian 7.1.5: 30.89 dB).
- Mixed speech/noise/transients (`representative_probe`, FFmpeg decoder only), source `f6f63bca57d794558ec813784e25f835fca673639b53dd8f7b0377dff7782e80`, ranges [0,.015),[2,2.82975),[5,5.72575),[7.985,8): identity outside SNR 27.372 dB (Debian 15.78), max error .0606.

| Margin/technique | Packets | Required peaks | Outside padded SNR dB | Max outside error | SHA-256 |
|---|---:|---|---:|---:|---|
| 0/full | 376 | .0102, .0340, .0528, .0124 | 27.827 | .0651 | `081d73e81ad87b4c…` |
| 0/selective (2 guards) | 90 | same as full | 40.454 | .0651 | `618e9bbd21500ac9…` |
| 80ms·10ms/full | 376 | 0,0,0,0 | 25.179 | .0402 | `76f7ca20bc181bec…` |
| 80ms·10ms/selective (2 guards) | 113 | 0,0,0,0 | 41.823 | .0205 | `8e7c436f2a7e4982…` |

Local continuity: maximum native-vs-intended first-difference error at boundaries .0252 (80/10), identical for full and selective; .1105 at zero margins (frame 240000, adjacent to a deliberate fixture transient). On FFmpeg 9.1 selective has a large objective outside-SNR advantage on this mixed workload (opposite the Debian 7.1.5 finding); the listening below did not perceive it.

- Edge words (`followup_probe`): ranges [0,.8297291667),[7.2742708333,8); zero margins both techniques peaks 1.33e-5 / 7.31e-7 (79 selective packets); 80/10 both zero (86 selective packets). SHA: full-0 `dee88e7c…`, selective-0 `c04f5c94…`, full-0.08 `2d54e245…`, selective-0.08 `b7e7813f…`, source `913c47e0…`.
- Rich mono 44.1 kHz: 322371 presentation = raw, 2 chapters, cover; two required peaks 0; CLI seek at 3.655 s max error .13515 source / .13515 output (nonexact); output `db65ecc2bd16d58eca3a078c6e544f62d4034954eb7939e6811f2a42372e2d03`.
- Rich 120 s stereo: temporary and streaming outputs byte-identical `7d44045d2206507e0f0fb39f271fce6ab17fbfb8fa6f814d5420076d18841054`, 12 required peaks 0, scratch 92160160 vs 0 bytes, seek at 60 s max error .0097.
- Rich 600 s (`rich_resource_probe`): temporary and streaming final outputs byte-identical `fa1e293cefe3a185222fd4213456a2fc42e604fffe941a3dda422d7640cf13c6`, 28800000 presentation/raw frames, 2 chapters, 1 cover, all 60 required peaks 0, source unchanged; transport sampled work bytes 469975244 (temporary) vs 9333054 (streaming). Single runs, with Windows limitations above.
- Native selective full-context donor (tone): sparse guards 0/2/4 → 23/27/31 packets, outside SNR 69.52/75.57/73.00 dB; distributed 68/80/92 packets, 35.61/71.71/70.78 dB; all unselected tuples, timing, configuration exact, required peaks 0. New observation: distributed guard 0 has max outside error .233 (Debian: 58.95 dB); guard 2 does not. Guard choice remains experimental.
- ADTS local-window selective remains negative (required peaks .2366/.3048, AAC configuration changed).
- Native `-n` existing-output refusal now returns nonzero on Windows FFmpeg 9.1 (4294967279, i.e. -17), unlike Debian 7.1.5's 0; existing output was preserved in both.

### Human listening (maintainer; blinded)

Method: playback with FFplay 9.1 (`-nodisp -autoexit`, no filters, default volume) of byte-identical blinded copies with neutral labels. Label-to-file/SHA mapping was held in a local file and revealed only after all listening; maintainer was asked not to inspect commands. Fixed system volume, headphones suggested, audio enhancements disabled if easy (actual device/settings not recorded). Speech is generated Flite (kal) synthetic voice. Observations below are quoted verbatim.

| Test | Files compared | Maintainer observation | Result |
|---|---|---|---|
| A — original vs identity re-encode | A-1 = identity, A-2 = source (2 plays) | “No audible difference” | Identity generation loss not perceptible to this listener. |
| B — required censorship, mixed | M-1 full 80/10, M-2 selective 0, M-3 full 0, M-4 source, M-5 identity, M-6 selective 80/10 | “harsh”/“bad”: M-1, M-2, M-3, M-6 “Gone”; M-4, M-5 “Fully present”/“Fully present”. M-1 note: “Well, they sound like a robot, but no different than the first clips you played”; others “Nothing noteworthy” | No recognizable residue in any censored candidate, including zero-margin negative controls. |
| C — transitions | Excerpts 1.6–3.2 s and 4.6–6.1 s of M-1/2/3/6 | “They all had a pop sound somewhere in the middle when the audio came back in”. Investigation: same pop in unencoded intended edits R-0/R-80 (“Same pop in both”); unchanged with exploratory 40 ms/80 ms fades inside the same 80 ms margin (“No difference”; exploratory only, not proposed); present in unedited source (“Pop in S too”); localized to source plosive at end of unaffected word “part” (~4.65 s, peak .114) (“Only in (1), end of 'part'”); return-only windows 2.6–3.2 s and 5.5–6.1 s of all four M4B candidates: “All clean, all alike” | No transition artifact attributable to editing or reconstruction; pop is fixture content captured by excerpt window. |
| D — unaffected speech | “keep this part” 3.3–4.9 s: source then M-1/2/3/6 | “All the same as S” | No perceptible full vs selective difference. |
| E — presentation-boundary words | E-1 source, E-2 selective 0, E-3 full 0, E-4 full 80/10, E-5 selective 80/10 | E-1 “Fully present” both; E-2…E-5 “Gone” both; all “Middle intact, nothing else” | Edge censorship complete to this listener; no truncation or edge artifacts. |
| F — overall | — | Degradation: “None unacceptable”; censorship: “Acceptable everywhere”; selective benefit: “No perceptible benefit” | One listener's observation only. |

Limits: one listener, synthetic speech and noise, short fixtures, one playback chain; zero-margin candidates retain measurable residual (peaks .010–.053). Inaudibility to one listener is not absence of residual and does not relax the decoded required-range check; no perceptual transparency or numeric threshold is inferred.

### Real-player qualification — VLC 3.0.23 (maintainer)

Byte-identical copies of native M4B artifacts were used without conversion.

| ID | Artifact SHA prefix | Observation |
|---|---|---|
| P1a — short rich source | `563192c4…` | Opened, 00:08, blue cover; chapters “Opening harsh”/“Closing” in correct order. General: Title “Sample harsh title”, Artist “harsh Author”, Comments “Note harsh  café”, cover. Metadata tab: ISBN 9780000000000, SERIES harsh saga, NARRATOR harsh Narrator, SUBTITLE “Élan harsh 𝄞”, PUBLISHER harsh Publisher. Copyright (present in file per FFprobe) not displayed by VLC; opaque binary not displayed. |
| P1b — metadata-only native | `9d6e582d…` | “All as expected”; same tone; Title “Sample ***** title”, Artist “harsh Author”, Comments “Note *****  café”, cover; SERIES “***** saga”, SUBTITLE “Élan ***** 𝄞”, ISBN/NARRATOR/PUBLISHER unchanged. |
| P2a — mono source / P2b — mono native | `abb2f0cb…` / `db65ecc2…` | “Both as expected” (00:07, cover, no glitches, intended gaps in P2b); “Both 00:03, titles correct” (chapter stored at 3.655 s); “Matches in both”. |
| P3a — rich 120 s source / P3b temporary / P3c streaming | `861d8718…` / both `7d44045d…` | “All as expected” (02:00, cover, metadata, gaps only in outputs); “00:59 for all three” (stored 60 s); seek forward/back, play through a gap, pause/resume, play to end: “All normal, P3b = P3c”. |
| P4a — mixed full 80/10 / P4b — selective 80/10 | `76f7ca20…` / `8e7c436f…` | Seeking repeatedly to just before/inside censored words: “Never audible; normal; no difference”. These fixtures carry no tags/chapters/cover by design; VLC correctly showed no chapters and only the file name as title. |

Chapter landing: paused jump to “Closing” displayed 00:03 every time (×3) for both P1a and P1b. Stored positions are exactly 4.000 s in both `chpl` (40,000,000 × 100 ns) and chapter text track (192000/48000 and 2880000/720000). VLC shows whole seconds; landing slightly before the chapter (e.g. AAC packet boundary 3.989 s) is a hypothesis; behavior was identical for source and reconstruction. No sample-exact navigation claim.

### Finding dispositions (implementer view; pending independent review)

F01 unchanged/resolved. F02: narrow profile reproduced on Windows FFmpeg 9.1 after the semantic portability fix; encoder-version representation variability is now an explicit qualification concern. F03: metadata-only and integrated native preservation reproduced and confirmed in a real player (tags, protected fields, chapters, cover). F04: human listening and real-player items performed for this scope (one listener, one player, synthetic fixtures): no recognizable residue in any censored candidate, no transition/unaffected-speech/edge degradation, no perceptible selective benefit; FAAD and second player not performed. F05: Windows transport equality (120 s and 600 s) reproduced; Windows cancellation/backpressure/write-failure not performed.

### Strategy recommendation after combined evidence (not a selection)

Metadata-only: encoded packet copy plus narrow native metadata preservation (confirmed in VLC). Audio edits: full AAC re-encode — selective's objective advantage on FFmpeg 9.1 was not perceptible and it carries full-track donor cost, splice machinery, and a guard-0 localized-error case; recommend closing selective research under R01 as negative practical benefit, retaining the evidence. Metadata: native narrow preservation over Mutagen (byte-identical; no GPL runtime). Transport: streaming PCM (byte-identical outputs on Windows too). Refusal: keep explicit caller-supplied margins/fades and the decoded required-range completeness check as the refusal gate (R02); human inaudibility of zero-margin residual does not relax it. Quality: no numeric threshold proposed from one listener and synthetic speech. Tools: qualify a pinned eligible FFmpeg/FFprobe build on semantic invariants with [#64](https://github.com/heaje/muteinous/issues/64); this GPLv3 static build is local evidence only. Maintainer selection, independent review, and #64 qualification remain gates. No AB3, merge, #70 closure, or sync.

### Maintainer selection (2026-11-30)

- **D1 — AB2 strategy selected:** metadata-only edits use encoded audio packet copy with narrow native metadata preservation; audio edits use full AAC re-encode from shared original-quality PCM editing; use native narrow metadata preservation, not Mutagen (no GPL runtime dependency); use streaming PCM transport. This supersedes the earlier “Verdict” section's provisional recommendation as the selected AB2 strategy, accepted by the maintainer (separate independent review of PR #81 waived by the maintainer). This is a PoC strategy selection, not production adoption, release inclusion, or tool selection.
- **D2 — R01:** selective packet reconstruction research is closed as negative practical benefit (no perceptible benefit in listening; full-track donor cost and splice complexity; guard-0 localized-error case). Evidence is retained; no further selective work.
- **D3 — acceptance basis:** require explicit caller-supplied margins/fades and refuse any output whose decoded required ranges are not silent (objective decoded required-range check, R02/D24). No numeric perceptual quality threshold. Human inaudibility of residual does not relax the gate.
- **D4 — R05/F04:** the one-listener (maintainer), blinded, synthetic-speech listening and VLC 3.0.23 player qualification are sufficient for AB2 R05/F04. Real-speech listening on the maintainer's authorized private file belongs to [#73](https://github.com/heaje/muteinous/issues/73).
- **D5 — tools deferred to #64:** FFmpeg acquisition and version policy are deferred. The open question recorded there is whether to (a) bundle one pinned, vetted (preferably LGPL-only) build, controlling the version while taking on redistribution/notice/source/patent obligations, or (b) use user-supplied FFmpeg, requiring support for a version range with a minimum version, runtime capability qualification, and multi-version regression checks. Either way, AB2 qualification relies on semantic container invariants (commit `d355b4a`) reproduced on FFmpeg 7.1.5 (Debian) and 9.1 (Windows), with refusal when a file cannot be qualified. FFmpeg licensing depends on build configuration (LGPL-2.1+ default, GPL with `--enable-gpl`, nonfree not redistributable); AAC encoding patents are a separate concern.

Acceptance: the maintainer accepted this evidence and the selections above on 2026-11-30 and merged PR #81 without a separate independent review of #81 (explicit maintainer waiver); earlier AB2 heads received the independent reviews recorded on PR #77. Carried forward, not AB2 gates: FFmpeg/FFprobe acquisition and version policy ([#64](https://github.com/heaje/muteinous/issues/64)); Windows cancellation, backpressure and native write-failure qualification of the selected streaming transport before production use; real-speech listening and broader player checks ([#73](https://github.com/heaje/muteinous/issues/73)). AB3/[#71](https://github.com/heaje/muteinous/issues/71) additionally requires the reviewed main-to-PoC synchronization of the accepted #53 contract. No production adoption, release inclusion or tool selection follows from this record.

## AB3 (#71) scan integration

AB3 implements a read-only scheduled scan, explicit FFmpeg identity/capability inspection, bounded native MP4 qualification and decoded-frame counting. PR #88 merged the original implementation on 2026-12-02 as `7dd3b8b`; corrective changes are in [PR #90](https://github.com/heaje/muteinous/pull/90). The supported profile parses AAC-LC AudioSpecificConfig (ASC; 44.1/48 kHz, mono/stereo, GASpecificConfig flags 0; either exactly two bytes or two bytes followed by `56 e5 00`, FFmpeg 9.1's explicit sync-extension 0x2B7 / extension type 5 / sbrPresentFlag 0). Other extensions, including `56 e5 80`, are refused. The ASC is authoritative for rate and channels; the sample-entry rate and the audio mdhd timescale must agree with the ASC rate; the sample-entry channelcount is advisory and ignored. Sample-entry version is 0. Chapter starts use exact fractions and may not exceed presentation duration (a start exactly at the end is allowed); the chapter-track edit list is absent or one entry with media_time 0, rate 1.0 and a duration (movie timescale) not earlier than the last chapter start. Artwork is at most one `covr` item with exactly one nonempty data atom, JPEG/PNG type flag 13/14 and matching payload signature (type identification only, no decoding). Decoder capability is the decoder named exactly `aac`, and decode argv pins `-c:a aac`. This remains a PoC-only import of video-game scan helpers; promotion is tracked in [#86](https://github.com/heaje/muteinous/issues/86).

Merging PR #88 or PR #90 is not by itself AB3 acceptance, milestone, production or release acceptance; acceptance of AB3 and the closure of Issue #71 are maintainer decisions recorded on [Issue #71](https://github.com/heaje/muteinous/issues/71).

### Historical local real-tool result (Windows; generated fixtures only)

Executed with the already-installed FFmpeg 9.1 Gyan full_build static executable; no acquisition or private input. Exact command:

```powershell
cmd /c "set PYTHONPATH=src&& .venv\Scripts\python.exe experiments/audiobook_scan/real_tool_check.py <path-to-ffmpeg.exe>"
```

The tool actually used was the Gyan FFmpeg 9.1 full_build recorded above.

Tool identity printed by `identify_tool`: version banner `ffmpeg version 9.1-full_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers`; executable SHA-256 `3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf`; configuration flags include `--enable-gpl --enable-version3 --enable-static` (the full configuration line is recorded by the command output). This is a GPL/version3 build and local identity evidence only, not a tool-selection or redistribution decision.

The first real-tool run exposed a parser defect that synthetic fixtures had masked: FFmpeg's chapter text samples append a 12-byte `encd` atom (`size=12`, type `encd`, value `0x00000100`) after the length-prefixed UTF-8 title. The original parser rejected this as `invalid chapter text length prefix`. The narrow correction accepts no trailer or exactly this single UTF-8 marker; other trailers and encodings remain refused.

After that correction, the generated mono 44.1 kHz, 7.31 s AAC fixture qualified: profile 322371 presentation frames, decoded count 322371, one `audio` segment, no metadata/chapters/artwork, BLAKE3 fingerprint `blake3:8e978d17d555a328ee8de441cd998e952f31d4a4a156552066e0ee2ea61c2891`; source SHA-256 `d9e18eb8bf4cc2d137d32f4aad5ca76deb364265b7c490481f9252e868cf82e0` was unchanged. The generated stereo fixture also qualified: 384000 presentation/decoded frames, 48000 Hz, two channels; segments `audio`, `chapter:0`, `chapter:1`, `field:desc`, `field:©cmt`, `field:©nam`; exact texts `Title e\u0301  \U0001d11e`, `Description e\u0301  \U0001d11e`, `Comment e\u0301  \U0001d11e`, `Opening`, `Closing`; chapters at 0 and 4 seconds; PNG artwork present. Its BLAKE3 fingerprint was `blake3:25bbf40bb7be0bf06c4722e1366fec93e7f4667ff98ea4bde7977abd1e78c263`; source SHA-256 `3c6f9798ab3d7a6293dafec342219a181eaa09e923254fa5e5c9336cc9da6c93` was unchanged. Negative controls were refused with exact reasons: truncated copy — `top-level box is truncated or out of range`; WAV renamed `.m4b` — same; video-track MP4 — `video tracks are unsupported`.

This is a single local Windows real-tool run. Linux/macOS have only portable fake-tool tests, not real-tool qualification. No general MP4 support, long-duration performance, real audiobook compatibility, player behavior, tool policy, or distribution readiness is claimed.

As with the shared scan (#53), only detectable source changes are rejected:
size/mtime/inode checks and a before/after path check are used, without an
atomic snapshot. A same-size rewrite that restores mtime during a scan is not
detected; this is an accepted contract limitation, not a stronger guarantee.

### Corrective real-tool run (PR #90)

At the PR #90 code head `497bc5b` (retained in the PR's history; a squash merge
does not keep it on the branch), a coordinator-run locked `task check` on Windows with
Python 3.14.10 passed: 927 tests. Separately, the worker-reported real-tool run
was performed before the commit on the identical tree using the already-installed
Windows FFmpeg 9.1 Gyan full_build (SHA-256
`3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf`;
`--enable-gpl --enable-version3 --enable-static`). Invocation:

```powershell
cmd /c "set PYTHONPATH=src&& .venv\Scripts\python.exe experiments/audiobook_scan/real_tool_check.py <ffmpeg.exe>"
```

Generated fixtures qualified at 322371/322371 frames (mono 44.1 kHz),
384000/384000 (stereo 48 kHz, chapters Opening 0 s / Closing 4 s, Unicode tags,
PNG artwork flag 14, 219 bytes), 44100/44100 (stereo 44.1 kHz), 48000/48000
(mono 48 kHz), and 48000/48000 (stereo 48 kHz, JPEG flag 13, 248 bytes).
Contradictory rate was refused as `malformed: AAC sample-entry rate disagrees
with AudioSpecificConfig`; chapter beyond presentation as `unsupported: chapter
start exceeds audio presentation duration`; truncated and renamed-WAV inputs as
`malformed: top-level box is truncated or out of range`; video as
`unsupported: video tracks are unsupported`. Source SHA-256 remained unchanged
in all cases. Scratch generated specimens (mono/stereo, both rates, PNG with
chapters, JPEG, and a 0.5-second chapter-beyond-duration specimen) behaved
consistently.

Local generated-fixture evidence from one FFmpeg build on Windows only; no
FFmpeg selection or redistribution clearance. FFmpeg 7.1.5 and Linux/macOS were
not rerun (portable fake-tool tests only there). The accepted five-byte ASC
extension form has been observed only with FFmpeg 9.1; version variability is
unverified. PR #90's independent review and required CI evidence for the final
head are recorded on the PR (committed documentation cannot name its own head);
no CI result is asserted here.
The exact kind/detail assertions for the truncated, WAV and video controls were added after the first recorded run (a later PR #90 commit); the harness was re-run afterwards with the same refusal lines (worker-reported), and CI does not execute this harness. (CI runs only the pytest suites.)

### Retrospective review findings (AB3-R01..R05)

PR #88's GitHub review/comment collections show no recorded pre-merge
independent-review or maintainer-acceptance trail. The earlier coordinating
session's local record reports three reviews by a separate reviewer — REVISE at
`99086bc`, REVISE at `8d2b9dd`, and a narrow re-review of `e2bf826` with no
production defects. Their timing relative to the merge and their artifacts are
not recorded on the PR, so they are reported, not verified, and are not claimed
as pre-merge reviews. Offline maintainer authorization is unknown and is neither
asserted nor denied. After the merge, two retrospective reviews reported
findings AB3-R01..R05 and a separate independent confirmation review supported
all five (narrowing R03 and correcting the R01 fixture analysis); these are
retrospective, not pre-merge. Finding dispositions and corrections are summarized
here; see
[PR #90](https://github.com/heaje/muteinous/pull/90) for the findings table.

| Finding | Disposition | Correction in PR #90 | Evidence pointer |
| --- | --- | --- | --- |
| R01 | Confirmed but narrowed: the native ASC representation was not established before this correction; falsified rate alone was not reproduced as accepted by old `qualify` end to end. With presentation frames held equal, it accepted a 48 kHz profile while decoded count refused on an incidental 11-frame discrepancy (88,189 vs 88,200). | Parse AAC-LC ASC (44.1/48 kHz, mono/stereo, flags 0; exactly 2 bytes or 2 bytes plus `56 e5 00`); derive `Profile.rate`/channels from it; require the sample-entry rate and audio `mdhd` timescale to agree with ASC rate; ignore the advisory sample-entry channelcount. | [container tests](../../tests/unit/plugins/audiobooks/test_container.py); [real-tool check](../audiobook_scan/real_tool_check.py) |
| R02 | Confirmed: the synthetic unit fixture declared 1,824 presentation frames (~0.041 s at 44.1 kHz) yet placed a chapter at 1 s. Separately, the real FFmpeg 0.5 s specimen with chapters at 0 s and 1 s was accepted by the old code. | Compare chapter starts with presentation duration using exact fractions; require chapter-track edit list absent or one identity entry whose duration covers every chapter start. Chapter counts/starts are reconciled separately under R04. | [container tests](../../tests/unit/plugins/audiobooks/test_container.py) |
| R03 | Partially confirmed (artwork). | Allow at most one `covr` item with exactly one nonempty `data` atom; require type flag 13 (JPEG) or 14 (PNG), with payload starting with the matching signature (type identification only, no decoding); use real PNG/JPEG test payloads. | [container tests](../../tests/unit/plugins/audiobooks/test_container.py) |
| R04 | Confirmed. | Bound chapter table header counts to 255 before row expansion at both call sites; reconcile chapter count and start positions before reading any chapter text sample. | [container tests](../../tests/unit/plugins/audiobooks/test_container.py) |
| R05 | Confirmed (Low). | Parse decoder identity separately from its description; only exact decoder name `aac` qualifies. Pin decode argv to `-c:a aac`. | [tool tests](../../tests/unit/plugins/audiobooks/test_tools.py); [decode tests](../../tests/unit/plugins/audiobooks/test_decode.py) |

The earlier 855-test local result belongs to predecessor
`99086bc7271f151540e285b7529c75a63bd359e5`. The later 875-test local result
(`e2bf826`, code-identical to PR #88 head `15385dd`) and Windows CI result are
distinct evidence.

Four decisions were made without explicit guidance in the first instance;
maintainer-confirmed 2026-12-02 (recorded on [Issue #71](https://github.com/heaje/muteinous/issues/71#issuecomment-7349028876); details on
PR #90), with decision 1 amended to ignore the sample-entry channelcount and
decisions 2–4 confirmed as built: (1) the ASC is authoritative for rate and
channels; the sample-entry rate and the audio mdhd timescale must agree with
the ASC rate; the sample-entry channelcount is advisory and ignored; (2) a
chapter exactly at presentation end is allowed; (3) artwork payload signature
must match its type flag; (4) decoder capability is limited to `aac`.

Merging PR #88 or PR #90 is not by itself AB3 acceptance, milestone, production
or release acceptance; acceptance of AB3 and the closure of Issue #71 are
maintainer decisions recorded on [Issue #71](https://github.com/heaje/muteinous/issues/71).
Deferred obligations remain #64, #68, #72, #73 and #74,
Windows cancellation/backpressure/native write-failure qualification, the
shared ASR 120 s clip cap, non-atomic source validity, the AB2 packet-position
cross-check not retained, and real-speech/private audiobook evidence (#73).
Only FFmpeg 9.1 has real-tool evidence here; FFmpeg-version variability of the
ASC extension form is unverified. Do not infer production registration,
distribution authorization, tool selection or redistribution clearance.
