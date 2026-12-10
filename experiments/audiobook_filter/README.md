# Audiobook filter experiments

All generated audiobook outputs, transcripts, verification reports, listening-kit
indexes, and WAV clips belong in caller-selected local directories; never commit
private audio, transcript content, or listening-kit artifacts.

The censor stage accepts repeatable `--extra-words-json PATH` transcripts on the
same source timeline to union additional target ranges with the primary analysis.
Widening `--before-ms` or `--after-ms` margins is an explicit experiment
parameter; their defaults are unchanged.

## AB5 private-book run (#73, 2026-12-08/09)

Coordinator-observed Windows 11 run on one private 4.14 h audio-drama M4B.
The source was 237,389,332 bytes (SHA-256
`6ac38747146f081905b038dddef640cfd648a16d14608be1be16bc32e321a044`),
AAC-LC stereo at 44.1 kHz, with 9 chapters, one attached cover, and free-form
iTunes metadata. Its SHA-256 remained unchanged throughout. The machine had a
Ryzen 9 9900X (12 cores/24 threads) and 32 GB RAM. Python 3.14.10,
NumPy 2.5.5, ONNX Runtime 1.32.0, and sherpa-onnx 2.0.3 were used. Already
installed models were parakeet-tdt-0.6b-v2-int8
(`84b478d541cdbf0c296a7ab5f1e20a6f8f998114`) and wav2vec2-base-960h-onnx
(`729c1a6730fb549c20a1c73a3d3f96f11020225e`); no models were downloaded.
FFmpeg/FFprobe 9.1 Gyan full_build was already installed; `ffmpeg.exe`
SHA-256 was
`3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf`.
The predecessor word list was read as data (SHA-256
`33119c76414b9a637c55ad85ccdf4950dac8ef7ae7cd4c51a2397c37b3f92540`),
not vendored; licensing/adoption approval remains outstanding (M3-D01).

AB3 native scan refused the source as
`unsupported: unsupported top-level MP4 layout`. Its `[ftyp, mdat, moov]`
layout was not added to AB3's accepted profiles; this is evidence for a
maintainer profile decision, not a compatibility change. AB5 therefore used
FFmpeg as a non-native fallback, not AB2 native fidelity. Full-book analysis
used 60-second windows, 8-second overlap, 287 windows, and 11 workers with
one thread each: 444.7 seconds wall time, 3,055 seconds process CPU, and
10.93 GB peak working set. It produced 32,839 words; no required windows
remained unresolved, and none of the 26 unaligned words were targets.

The final candidate used Strict matching, 200/120/8 ms before/after/fade
margins, silence-style editing, and the union of the source transcript with
two re-transcriptions of earlier outputs. It contained 224 edits in 174 merged
regions (125.54 seconds, 0.84% of the source). Each full censor run took about
188 seconds, with 0.77 GB peak working set and about 0.48 GB staging/mux
scratch; AAC was encoded at 128 kb/s without PCM scratch files. The
239,422,537-byte output was published with atomic no-overwrite to a local
folder outside the repository and source folder; staging was removed.

The real-book run exposed defects fixed with tests: FFmpeg 9.1 silently
miswrote chapters longer than about 214 seconds, so chapters are now appended
as a native Nero `chpl` atom; ffprobe output is decoded as UTF-8; and dropped
free-form iTunes atoms are restored natively. Chapter output is therefore
`chpl` rather than the source QuickTime text track. Container-technical tags
are exempt from preservation checks.

Final-candidate verification found the source unchanged, duration difference
0 ms, equal decoded frame counts (657,406,976), 9/9 chapters with zero start
delta and equal titles, equal attached-cover bytes, and preservation of all
non-exempt tags. Edit-core peak was 0.0 (provisional 0.003 threshold) across
regions and at five seeked locations. Outside-region SNR was 30.75 dB overall
(28.9–33.2 dB per chapter); maximum absolute error was 0.354, with no lossy
round-trip threshold claimed. Twenty alignment probes had zero-sample lag
except one at -1; nine chapter-start seeks matched sequential decode exactly.
Output re-transcription found 19 remaining target matches after pass one, 4
after the first union/wider-margin pass, and 3 after the second union; the
remaining matches were adjacent to existing edits. ASR remains variable:
2.5% of words outside edits differed between passes.

This is evidence from one machine and one book, not acceptance, production,
player compatibility, or listening verification. No human listening or
real-player navigation was performed; the local listening kit is not
committed. Chapters are `chpl`-only and player compatibility is unverified.
Recall is bounded by ASR, word timing was not human-verified, and unaligned
non-target words were ignored. Ambiguous entries were censored
unconditionally; over-censoring is expected. Strict was selected by
maintainer instruction. The 200/120 ms margins are an explicit experiment
parameter, not a default recommendation. Tool/model adoption and licensing
clearance remain outstanding, as does the AB3 profile decision for this
layout.

## Review corrections

Analysis `words.json` artifacts are source-bound by their own `source_sha256`;
censor and verification refuse absent or mismatched bindings. Bind a legacy file
only after checking its sibling metrics with
`python experiments/audiobook_filter/bind_legacy_words_json.py --book BOOK --words-json LEGACY_WORDS_JSON --output BOUND_WORDS_JSON`.
The tool requires `metrics.json` beside the legacy transcript and checks its
source hash against the book. The corrections also address stderr-pipe deadlock
and whole-file memory use when appending Nero chapters.
Verification marks its output retranscription with `derived_from_source_sha256`, allowing it as a censor extra only for the source from which the verified output was produced.
