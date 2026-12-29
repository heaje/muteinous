# Reading headerless Opus packet files — Issue #271

This guide describes the bounded, read-only reader for aligned runs of bare
Opus packets. The [installation scanning guide](scanning.md) describes the scan
contract.

## Layout, recognition, and identity

The file has no header or index. Each record is a little-endian signed 16-bit
length followed by that many bytes of one Opus packet. A negative length marks
the clip's last packet. Clips start at 128-byte boundaries and are zero-padded
to the next boundary. Other data may lie between clips.

Recognition is by content only; there is no suffix claim. The format is last in
the format list, so earlier formats get first claim. This format is chosen by
content only when no other format claims the file by content or suffix. The head
check walks all visible records. Every visible length must be 2 to 1,276 bytes,
and every complete packet must follow the packet rules, including the same TOC.
A record cut off at the end of the head ends the walk. A visible negative length
matches only after at least eight packets and zero visible padding. Without a
visible clip end, a match requires a full 10,224-byte head, at least eight
complete packets, and packets that are not all byte-identical.

A file is listed only when a whole valid clip begins at offset zero. The reader
searches later aligned offsets for other clips. It does not read archive
entries. For a first clip longer than the 10,224-byte head, recognition cannot
see the clip end. Real first clips in the checked files were 12 to 25 KB, longer
than the head, so the head check cannot require a visible clip end. Such a file
is selected only if no other format claims it; it then lists no clips, reports
no sound, and reports no failure, though it is still read and fingerprinted. A
file whose first clip runs past the head with only identical packets in it,
such as long digital silence, is not recognized.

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
The current head check accepts a subset of what the first version accepted, so
only the files that had passed were checked again: the 368-byte file no longer
passes, and the seven related files that passed still do. The clip rule was also
applied at every aligned offset of a random sample of 3.0 GiB from 2,065 of
those files (25.5 million offsets): no clip was found. 617 offsets had at least
eight conforming packets and were refused only by the ending rules. This covers
one PC's games and a small sample of their bytes.

Not verified: speech recognition on clips split by this rule (the issue's
earlier result, speech in 115 of 127 sampled packet runs, predates the split);
listening to decoded audio; a scan of the whole installation; a speech job on
real files; `muteinous diagnose` on real files; other games, producers, frame
sizes, or modes; peak memory near the limits; damaged real files; and Linux/macOS
beyond CI.
