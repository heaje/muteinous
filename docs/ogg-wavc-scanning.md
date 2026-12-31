# Ogg and WAVC scanning — Issue #228

This format slice follows the [Issue #228 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-use-the-published-pyav-wheel-for-ogg-and-wavc-228). The [installation scanning guide](scanning.md) describes the bounded, read-only scan contract.

## Supported formats

Audio is identified by content first and suffix second. The WAVC reader validates the 28-byte wrapper and ACM header, including matching fields and lengths, and accepts mono or stereo. PyAV's `av` 19.1.0 decodes ACM in process to 16-bit PCM, whose output length must match the header. One zero byte followed by `0xFF` filler is appended for the decoder; most real files decode, while truncated WAVC data is refused. Raw ACM is described in the [Infinity Engine reading guide](infinity-engine-reading.md); the limitations below still apply.

The Ogg reader checks every page, including CRC, sequence, single-stream structure, first/last-page flags and exact end-of-file. PyAV decodes the packets in process, Vorbis with FFmpeg's decoder and Opus with libopus, to mono or stereo 32-bit float PCM. Output length is the final granule, minus Opus pre-skip. An excess shorter than one packet is trimmed; short output is refused. Chained or multiplexed streams and other codecs are unsupported.

These readers do not use FFmpeg's file readers, which lose or mistrim the end of some files.

## Limits and verification

ACM has no checksum, so corrupted data can still decode to the expected length. If wrapper lengths are rewritten to match, a payload shortened by a few bytes can pass with incorrect final samples. FFmpeg may misdecode an ACM block when its compressed byte size exceeds its value count. Decoding is in process: a native decoder crash ends the application and job queue, and the job cannot catch it. Originals are read only, and results publish only when a job finishes.

Ogg files whose final-page granule claims more samples than their packets decode to are refused; FFmpeg's experimental native Vorbis encoder can produce such files. The reader assumes the stream starts at sample position zero. If it instead requests start trimming, the reader applies that trim at the end (less than one packet), shifting timing by that amount.

Synthetic fixtures verify the readers. WAVC output was compared with an earlier project decoder on installed files. When the reader was added (#228), Ogg output was compared sample for sample with FFmpeg's own Ogg reader when that reader produced the expected length; this is not an independent-decoder comparison, and for Opus both sides then used FFmpeg's decoder.

## Writing censored Ogg Opus

[`write_censored_opus`](../src/muteinous/plugins/video_games/formats/audio/ogg_opus_writer.py)
stages edits only for loose Ogg Opus files. It keeps the headers, tags, packet
timings, page granules and identifiers, sample count and pre-skip, plus every
audio packet outside the edit windows byte for byte. It re-encodes packets
within about 10 ms before and 50 ms after each cut, rounded outward to whole
packets. The writer verifies bit-identical decoded audio before the first edit
window. It also checks the complete decoded stream in bounded 20 ms blocks:
outside cut windows plus a 15 ms codec-smearing allowance, blocks with source
RMS at least 0.001 (normalized float PCM) must retain between 0.1× and 4×
their original RMS. The 0.001 floor intentionally ignores near-silence where
a level ratio is unstable; it is not a guarantee for quieter samples. Cut
silence is verified separately.

This check catches complete dropouts, silence, and gross loudness changes in
blocks above the audibility floor. It compares only block RMS, so it cannot
detect phase changes, timing shifts, spectral damage, or other waveform
changes that preserve block loudness. No decoded-waveform SNR condition is
applied: matrix measurements did not support one that avoided refusing
legitimate material across the supported source modes.

Opus files inside containers, unsupported layouts, mixed packet
durations in a window, and styles other than silence are refused. The staged
file is verified before it is returned. Synthetic tests do not verify
acceptance or playback by any game.

## Writing censored Ogg Vorbis

[`write_censored_vorbis`](../src/muteinous/plugins/video_games/formats/audio/ogg_vorbis_writer.py)
stages silence edits only for supported mono or stereo Ogg Vorbis files. It does
not re-encode: selected packets retain their length and header bits, with the
remaining bits zeroed. File size, page layout, granule positions, headers and
tags, rate, channels, and sample count are preserved. Silence may extend past
the requested span by less than half a long block on either side; decoded
samples farther than one long block from every span are unchanged. The staged
copy is reread and decoded and refused unless its format, length, headers,
layout, silence, and outside-margin audio pass validation. Chained,
multiplexed, and unusual streams are refused. Direct Ogg Vorbis entries in ZIP
and VPK archives are writable through their existing archive routes; P3A Vorbis
is not writable. Inline sounds in uncompressed UE3 packages and loose `.ogg`
entries or cooked inline-Ogg `SoundWave` files in UE4 `.pak` are also writable;
see the [UE3 writing guide](unreal-package-reading.md#writing-censored-audio-back)
and [UE4 pak writing guide](unreal-pak-reading.md#writing-censored-audio-back).
Tests use synthetic streams and FFmpeg's decoder only; libvorbis-produced files,
other decoders, and game acceptance are unverified.

## Opus decoder comparison (#394)

Method: one Windows PC, PyAV 19.1.0; the reader was run once with FFmpeg's `opus` decoder and once with libopus float output. One-off local scripts are not in the repository.

- Synthetic libopus-encoded streams had identical frame counts in every case. Pre-skip values 0 to 3840 and output gain of +6/-6 dB were handled alike. CELT-only mono matched to float rounding; CELT stereo differed slightly (at least 33 dB SNR between decoders). SILK and hybrid streams differed much more (12 to 20 dB SNR); for pure SILK, levels below the top of the coded band matched within 0.02 dB and the difference there was a small delay/phase shift (up to about 3 samples at 48 kHz).
- DTX: in 60 SILK/hybrid cases with one second of silence, FFmpeg's decoder was more than 6 dB louder than libopus in the first 50 ms of resumed audio in 11 cases (up to 20 dB) and went above full scale in 7; libopus did not go above full scale in any. CELT with DTX matched.
- Installed files: 480 sampled Ogg Opus files from three installations (loose files and archive entries, about 5.4 hours, 968,534 packets) were all CELT fullband 20 ms with no DTX packets; largest sample difference 0.0055; frame counts equal. So no measurable change is expected for these.
- libopus decoded about 7 to 11 percent slower on the two long sample sets; negligible next to speech analysis.
- Stored results: frame counts and sample positions are unchanged, so scan results stay valid. The speech-analysis preparation identity gained `source_decode` 2, so stored speech results no longer match and speech analysis reruns once in full, for every format. No app screen or command reuses stored speech results yet, so this costs little now (implementation choice).
- Not verified: speech recognition or word timings with either decoder; real SILK or hybrid files; Linux/macOS comparison. The headerless Opus packet reader still uses FFmpeg's decoder and was not compared; its packets are at least 2 bytes, so 1-byte DTX packets cannot be part of its clips.
