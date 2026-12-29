# Reading headerless Opus packet files — Issues #271 and #385

This guide describes bounded, read-only reading of headerless Opus packet clips.
The [installation scanning guide](scanning.md) describes the scan contract.

## Layout, recognition, and identity

The file has no header or index. Each record is a little-endian signed 16-bit
length followed by that many bytes of one Opus packet. A negative length marks
the clip's last packet. Clips start at 128-byte boundaries and are zero-padded
to the next boundary. Other data may lie between clips.

Recognition is by content only, and the format is last in the format list. The
10,224-byte head check accepts either eight loose packets at offset zero or a
run of 32 strict packets at any byte offset. Confirmation accepts a complete
strict clip at zero or at least two complete strict clips at aligned offsets in
the first MiB. Thus a damaged first clip can still be reported when enough
later good clips confirm the file. For an otherwise unclaimed loose file of at
least 256 MiB, the same confirmation is also tried when the head check fails.
Smaller files with this layout remain unselected and unreported. Existing
stream, head, tail, and suffix claims take precedence; archive entries are not
included.

The reader searches aligned offsets throughout the file and lists only complete
strict clips. For recognized files it reports, at most once per kind, complete
aligned variant clips (multi-frame or changing TOC) as unsupported, unread
strict packet runs of at least 32 packets at any offset as malformed, and files
where less than half of the bytes (including clip padding) became clips as
unsupported. The latter reports the share not turned into clips and says that
part's contents are not known; it does not claim speech is missing. Messages
give no file name. The percentage is rounded down to a whole number, so a
reported value is still at least 50%. Runs whose packets are all byte-identical
are ignored. It does not read archive entries.

Each clip has 8 to 400,000 packets. Each packet is 2 to 1,276 bytes, contains
one frame, and has the same TOC byte as every other packet in the clip. The
clip ends with a negative length and has zero padding. More than 100,000 clips
refuses the file. Other data is skipped. Complete clips under eight packets,
pieces under 32 packets, and damaged or misaligned variant clips are not
reported. A file whose only clips are damaged or variant, a file with fewer
than two good clips in the first MiB when its first clip is not good, or a file
beginning with other data whose head passes neither check is not selected unless
it is an otherwise unclaimed loose file at least 256 MiB and passes the same
confirmation.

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

The recognition and packet-run thresholds, byte-offset identity and channel
rule are implementation choices made by the agent session, not maintainer
decisions. The below-half coverage failure is a maintainer decision recorded in
the [#385 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-report-a-voice-file-mostly-not-turned-into-clips-385);
its application to this format, coverage calculation, message wording, 256 MiB
floor and ignoring identical-packet runs remain implementation choices. No
other architecture decision or D-number changed.

## Format evidence

Aggregate read-only evidence was measured by the coordinating agent on one
Windows PC on 2026-12-29. A prototype checked every byte offset in the other
data of five language files and two larger related files (about 2.3 GB). It
reported no strict run of 32 or more: 19 was the longest in language files and
31 the maximum elsewhere. That result was wrong for one larger file, where the
main reader reported 35 identical two-byte packets in a small-integer table;
the finished code ignores that identical-packet run. No complete multi-frame
or changing-TOC clip lay wholly in unread data. Packets were 3 to 99 bytes,
with one TOC per clip. Almost all clips were mono CELT fullband 5 ms; seven
clips in each file had the stereo bit set.

The finished reader listed all seven related files: the five language files
had 14,279 to 14,615 clips each and no problem. The two larger files had 9,130
clips (86% not turned into clips) and 5,537 clips (95% not turned into clips);
each had only the mostly-unread failure. Listing took about 3 seconds per
language file, 19 seconds for one larger file, and 38 seconds for the other.
Clips and their padding covered 95.0% to 95.6% of the five language files and 4.1% and 13.7% of the two larger files; no measured file lay between 14% and 95%.
These files are listed again on every rescan because they have a report.

The coordinating agent measured the confirmation function on main, not the
finished implementation, on 2,855 installed files of at least 32 MiB. Of these,
1,534 were unclaimed by every format. Confirmation claimed exactly one: the
related file with 9,130 clips. Median time per file was 8.5 ms, maximum 11 ms.
Among unclaimed files, 378 were at least 256 MiB (3.2 s total), 669 at least
128 MiB (5.6 s), and 176 at least 512 MiB (1.5 s). The finished reader's
enumeration of the one game folder holding the seven files (4,823 files, 135 at
least 256 MiB, warm cache, two runs each) took 2.5–2.6 seconds without deeper
confirmation and 3.2 seconds with it; it added exactly one selection and
removed none. Both measurements were read-only on one Windows PC; cache state
for the earlier confirmation measurement was uncontrolled. These are counts,
not broad compatibility evidence.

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

A scan saved before this change reuses unchanged files without listing them
again, so reports appear for those files only after a fresh scan without previous
results.

The prototype of the revised recognition rule was run over all 235,136
installed files: 522 passed the any-offset head check, no unrelated file had
even one later clip in the first MiB, and the same seven related files were
claimed. The finished implementation has not had that full-installation run.
On a sample of 3,508 installed files the head check took about 0.064 ms per
file, against 0.0002 ms before this change; 34 passed it and none was then
claimed. Cold-cache read time was not measured.

Not verified: listening to decoded audio; a scan of the whole installation; a
speech job on real files; `muteinous diagnose` on real files; transcript
accuracy; other games, producers, frame sizes, or modes; peak memory near the
limits; damaged real files; and Linux/macOS beyond CI.
