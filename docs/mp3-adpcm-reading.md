# MP3 and compressed WAV reading — Issue #236

This format slice follows the [2026-12-24 decoder-order amendment](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236). Installation scanning remains bounded and read-only as described in the [scanning guide](scanning.md).

## Supported formats

Standalone MP3 recognition looks for two consecutive compatible MPEG Layer III frame headers within the scan head. MPEG-1, MPEG-2 and MPEG-2.5 Layer III are supported in mono or stereo and decode to 32-bit float PCM. If an ID3 tag extends beyond the detection head, content recognition cannot identify the stream and the `.mp3` suffix is the fallback.

The reader uses frame boundaries rather than FFmpeg's file demuxer. It accepts ID3v2, ID3v1, APEv2 tags and zero padding; other trailing junk is refused. Xing/Info frame counts are checked and a mismatch is refused. Xing/Info LAME, Lavf and Lavc delay/padding metadata is trimmed as FFmpeg does. Without a LAME/Lavf/Lavc gapless extension, MP3 keeps encoder delay and padding. Without Xing frame count metadata, truncation exactly at a complete frame boundary is undetectable. VBRI is skipped without trim; iTunSMPB is not read. MP3 CRCs are not verified, so corrupted payload can decode to incorrect audio. FFmpeg-written MPEG-2/2.5 tags can leave 529 extra samples.

WAV reading additionally supports MS ADPCM with the standard coefficient table, IMA ADPCM, MP3 and ATRAC9 with the standard `.at9` extensible GUID. MS ADPCM, IMA ADPCM and MP3 support one or two channels; ATRAC9 supports its standard 1, 2, 4, 6 and 8 channel layouts. ADPCM output uses the `fact` count when present; a count that differs from decoded capacity by a block or more is refused. ATRAC9 uses `fact` for total samples and delay. MP3-in-WAV ignores `fact` and emits every decoded sample, including encoder delay and padding unless a LAME/Lavf/Lavc gapless extension supplies trim metadata. ADPCM has no checksum, so corrupted data can decode to incorrect audio. ATRAC9 has no encoder here: synthetic fixtures verify reader plumbing and frame counts, not sample correctness. Existing other WAV encodings continue through the existing reader. Wwise-specific `fmt ` layouts are claimed first by the [Wwise reader](wwise-reading.md).

## Writing censored ADPCM WAV and MP3

Preparation supports standalone MS/IMA ADPCM WAV and loose MP3 only; MP3
inside WAV, other compressed WAV encodings, subsounds, and non-silence styles
are refused. Only censored ADPCM blocks or nearby MP3 frames change; the
lossy blocks/frames are re-encoded once. For MP3, frame headers and side
information change in frames around a cut, along with bit-reservoir bytes
holding their audio data, which can reside in a few earlier frames. Every
frame keeps its size; a file whose new data does not fit at any bitrate is
refused. At very low bitrates (about 16 kbit/s and below), noise-like audio may
be refused by the staged check. The sample count and file size are kept for
both formats. MP3 frames with up to two frames of margin on each side of a cut
are re-encoded. The MP3 LAME tag's music checksum is recomputed when the source checksum is valid; otherwise, the tag is left unchanged. CRC-protected MP3 files with a Xing/Info tag are refused. Writers:
[ADPCM WAV](../src/muteinous/plugins/video_games/formats/audio/adpcm_wav_writer.py)
and [MP3](../src/muteinous/plugins/video_games/formats/audio/mp3_writer.py).
Synthetic verification only: no real game audio, listening test, or game
acceptance has been verified.

## Limits

Decoding uses an in-process native decoder. A native decoder crash ends the application and job queue; the job cannot catch it, as with [Ogg and WAVC](ogg-wavc-scanning.md#limits-and-verification). The reader is read-only; writing is covered above. Video soundtracks and archives are not written. No game-specific knowledge or file naming is required.

MP3, MS/IMA ADPCM and ATRAC9 use the existing PyAV `av` 19.1.0 dependency. Patent position is unverified; no patent research was done. The [2026-12-24 residual-risk acceptance](architecture/decisions-amendments-december.md#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140) accepts codec patent risk, but is not patent research or clearance.

Synthetic reader and integration tests cover format behavior, scanning and speech-job plumbing. They do not establish broad game coverage or ATRAC9 sample correctness.

These readers also handle matching entries in ZIP archives; see [ZIP reading](zip-reading.md).
