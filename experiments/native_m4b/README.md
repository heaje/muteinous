# AB2 native M4B feasibility — single-agent report

Issue [#70](https://github.com/heaje/muteinous/issues/70), [draft PR #77](https://github.com/heaje/muteinous/pull/77), coordinate with [#64](https://github.com/heaje/muteinous/issues/64). Integration branch `poc/audiobooks-m4b`, accepted base `369682b36d270530d163064ba0337d1a631da2f9` (PR #75); work branch `poc/70-native-m4b-feasibility`. Maintainer authorized proceeding with one agent after the initial checkpoint. Experimental evidence only; no independent review, production dependency selection, production compatibility or merge authorization.

## Verdict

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

D05/D07/D08/D172: synthetic native fidelity evidence (conditional full/metadata, selective failure). D06/D123/D124: bounded benchmark and scratch failure, not production guarantees. D23/D30: known narrow ASCII full-word mask and unaffected Unicode, not general grapheme editing. D167–D171: actual tool/build rights indicators, no acquisition/production selection. D160/D161/D165: experimental tests only; separate locked CI remains required. Existing coverage ledger and outstanding-verification register unchanged; reconcile at accepted merge per policy.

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
