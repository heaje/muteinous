# Reading headerless Opus packet files — Issue #271

This guide describes the bounded, read-only reader for aligned runs of bare
Opus packets. The [installation scanning guide](scanning.md) describes the scan
contract.

## Layout, recognition, and identity

The file has no header or index. Each record is a little-endian signed 16-bit
length followed by that many bytes of one Opus packet. A negative length marks
the clip's last packet. Clips start at 128-byte boundaries and are zero-padded
to the next boundary. Other data may lie between clips.

Recognition is by content only, and the format is last in the format list. A
cheap head check looks for eight conforming packets. Selection then reads the
file and requires a whole valid clip at offset zero, so a file without one is
not selected. The first clip can be longer than the 10,224-byte head (12 to
25 KB in the checked files), which is why this reads the file. A damaged first
clip therefore means the file is ignored without a reported failure.

The reader searches later aligned offsets for other clips. It does not read
archive entries.

Each clip has 8 to 400,000 packets. Each packet is 2 to 1,276 bytes, contains
one frame, and has the same TOC byte as every other packet in the clip. The
clip ends with a negative length and has zero padding. More than 100,000 clips
refuses the file. Data that does not form a valid clip is skipped without a
reported failure. A damaged or unusual clip can therefore be silently missing;
if the first clip is damaged, the rest of the file is not read. Clips that do
not start on a 128-byte boundary are not found.

Segment IDs are `opus-packets:<file path>::<byte offset>`. The data has no IDs;
offsets do not depend on discovery order (D13). A rebuilt file that moves clips
changes their IDs.

## Decoding and limits

PyAV decodes clips to float32 at 48 kHz. The channel count comes from the
stereo bit in the clip's TOC byte: set means two channels, clear means one.
That bit describes packet coding, not a declared output layout. The data does
not group clips into multichannel sets, so a clip could be one channel or one
pair from a larger mix. Multistream surround packets cannot be identified
reliably from these packets alone and would not decode correctly. Opus decodes
at 48 kHz; the original source rate is unknown. Pre-skip and end padding are
not stored, so decoded audio includes any encoder start delay and end padding.
No new dependency was added.

The reader does not write files back. The constant-TOC and one-frame rules skip
clips from encoders that change mode mid-clip or pack several frames per
packet. Clips shorter than eight packets are skipped: that is under 40 ms at
5 ms frames and under 160 ms at 20 ms frames.

The installation scan job, speech-analysis job, and `muteinous diagnose` use
this reader. No app screen does.

These are implementation choices made by the agent session, not maintainer
decisions: the recognition rules and limits, byte-offset identity, and channel
rule. The only maintainer approval was on 2026-12-29 to inspect installed games
on one PC read-only. No architecture decision or amendment was added or
changed.

## Format evidence

The implementing session reports aggregate read-only evidence from one
installation on one Windows PC on 2026-12-29. Five language files contained
14,279 to 14,615 clips each. Clips and their padding covered 95.0% to 95.6% of
their bytes; the remainder was other data. All clips were 128-byte aligned.
In two files, the other regions were also searched at every offset and held no
unaligned clip. Packets were 3 to 99 bytes, with one TOC per clip. Almost all
clips were mono CELT fullband 5 ms; seven clips in each file had the stereo bit
set.

Two larger related files fit only partly. One starts with other data, so this
reader does not read it, although 9,130 clip-shaped runs (13.7% of bytes)
lie later in it. The other starts with a clip; 5,537 clips cover about 4% of
it. Their contents were not identified.

In samples of 200 stereo-flagged clips from each larger file, 132 and 195 had
differing channels. The others had identical channels. A sample of 600 clips
from three files decoded without error to the exact frame count implied by
their packets.

A scan job over one language file produced 14,615 segments and 6.8 hours of
audio. Median duration was 1.5 seconds, with a range of 0.17 to 5.46 seconds.
There were no failures. The scan took 56 seconds and reached a process peak
working set of 65 MiB. A rescan returned identical IDs and reopened no clip.
A repeat after the later selection changes gave the same segment count with no
failures (54 s, 64 MiB).

Speech recognition, run locally on the same PC with the app's CPU recognizer and
aligner models: of a random sample of 300 of the 14,615 clips from one language
file, decoded by this reader, 291 returned words and 9 returned none; of the
225 clips at least 1 s long, 217 returned words; 201 returned three or more
words (median 4). None failed. Of the 7 stereo-flagged clips, 1 returned words.
Transcripts were not read or saved, so their accuracy is not known. This called
the analysis step directly, not the speech-analysis job.

In 572 sampled clips of at least 0.5 seconds, the first and last 20 ms were
below one tenth of the clip's RMS level in 95% and 98% of clips, respectively.
A window from the middle met that threshold in 16%. This supports the split
points; it does not prove that each clip is one utterance.

## False recognition

The eight related sound files are five language files, one extra copy of one
of them, and the two larger files.

False recognition, measured with this reader on the same PC: the head check ran
on all 235,128 files of the installed Steam games other than the eight related
sound files. The first version of the head check examined eight packets only.
With that version, 24 files began with four conforming packets and one with
eight; the one unrelated 368-byte file passed the check and listed no clips.
Selection now also requires the complete first clip, so it accepts a subset of
what that version accepted; only the files that had passed were checked again:
the 368-byte file is no longer selected, and the seven related files that
passed still are. The clip rule was also applied at every aligned offset of a
random sample of 3.0 GiB from 2,065 of those files (25.5 million offsets): no
clip was found. 617 offsets had at least eight conforming packets and were
refused only by the ending rules. This covers one PC's games and a small sample
of their bytes.

Not verified: listening to decoded audio; a scan of the whole installation; a
speech job on real files; `muteinous diagnose` on real files; transcript
accuracy; other games, producers, frame sizes, or modes; peak memory near the
limits; damaged real files; and Linux/macOS beyond CI.
