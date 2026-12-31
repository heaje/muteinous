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
strict clip at zero, two complete strict clips at aligned offsets in the first
MiB, or one such clip plus a separate varied chain of at least eight packets
with the same exact TOC byte. The chain must not overlap the clip. Sub-chains
inside the clip do not count, and a lone later clip remains insufficient.
For an otherwise unclaimed loose file of at least 256 MiB, the same confirmation
is also tried when the head check fails. The 256 MiB floor avoids adding a deep
read to ordinary small unclaimed files, while finding sparse large voice files;
the fixed 1 MiB window bounds that extra read and the candidate search.
Smaller files with this layout remain unselected and unreported. Existing
stream, head, tail, and suffix claims take precedence; archive entries are not
included.

The reader searches aligned offsets throughout the file and lists only complete
strict clips. It then searches uncovered gaps for mono/stereo IMA ADPCM; see
the [ADPCM reading guide](xbox-adpcm-reading.md) for block structure and limits.
ADPCM sounds count as read coverage, including when deciding whether to report
`mostly-unread`. Later searches for unread Opus variants, packet runs and short
clips skip
both Opus clips and detected ADPCM sounds. For recognized files it reports, at
most once per kind, complete aligned variant clips (multi-frame or changing
TOC) as unsupported; varied constant-TOC chains of at least 32 single-frame
packets at any offset as malformed; varied chains of at least eight packets
whose configuration is used by a read clip, including multi-frame chains, as
malformed; and complete, varied, aligned clips of three to seven packets whose
exact TOC is used by a read clip as unsupported. A short clip must end with a
negative length and zero padding to the next 128-byte boundary or EOF. Overlapping
packet chains count as one place. Files where less than half of the bytes
(including clip padding) became recognized clips are also reported unsupported.
The latter reports the
share not turned into clips and says that part's contents are not known; it
does not claim speech is missing. Messages give no file name. The percentage is
rounded down to a whole number, so a reported value is still at least 50%.
Identical-packet short clips are reported. Runs of eight or more identical
packets are ignored because repeated-value tables can resemble them. A repeated
packet can carry sound, so an identical-packet damaged run is a known limit,
not proof of silence. It does not read archive entries. The three skipped-clip
messages say the data was not read and any speech in it was not censored.

Each clip has 8 to 400,000 packets. Each packet is 2 to 1,276 bytes, contains
one frame, and has the same TOC byte as every other packet in the clip. The
clip ends with a negative length and has zero padding. More than 100,000 clips
refuses the file. Other data is skipped. Eight packets is the minimum evidence
for a damaged/off-boundary piece with a known configuration; 32 packets remains
the fallback for any single-frame configuration. Three packets is the minimum
reported short clip; two-packet clips are not reported. Fewer than eight
packets remains unreadable by the decoder. Pieces under eight packets that are
not complete aligned short clips are not reported. Short aligned clips whose
exact TOC byte is not used by a read clip, or whose TOC byte changes within the
clip, are not reported. Single-packet clips, two-packet clips, pieces with
TOCs/configurations no read clip uses and fewer than 32 packets,
short clips at unaligned offsets, and packets outside the 2-to-1,276-byte range
are not reported. Complete
multi-frame/changing-TOC variants are reported only when aligned; damaged or
misaligned variants are reported only if they meet the packet-chain rules. A
file whose only clips are damaged or variant, a file with fewer
than two good clips in the first MiB when its first clip is not good, or a file
beginning with other data whose head passes neither check is not selected unless
it is an otherwise unclaimed loose file at least 256 MiB and passes the same
confirmation.

Segment IDs for both Opus clips and ADPCM sounds are
`opus-packets:<file path>::<byte offset>`. Opus IDs are unchanged. The data has
no IDs; offsets do not depend on discovery order (D13). A rebuilt file that
moves clips or sounds changes their IDs. A saved scan reuses an unchanged file
without listing it: files with no earlier report show new sounds only after a
fresh scan, while files with a report are listed again. `READER_REVISION` is
raised to 6, so saved scans are redone rather than reusing prior reader output.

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
5 ms frames and under 160 ms at 20 ms frames. Skipped clips are reported only
as described above.

The installation scan job, speech-analysis job, and `muteinous diagnose` use
this reader. No app screen does.

The maintainer decided in chat on 2026-12-29 to read detected ADPCM sounds. The
ADPCM boundary rule, thresholds, assumed rate and use of byte-offset IDs are
implementation choices, as is reusing the existing scan reports. The Opus
recognition and packet-run thresholds, byte-offset identity and channel rule
are also implementation choices. The below-half coverage failure is a
maintainer decision recorded in the [#385 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-report-a-voice-file-mostly-not-turned-into-clips-385);
its application to this format, coverage calculation, message wording, 256 MiB
floor and ignoring identical-packet runs remain implementation choices. The
below-half threshold is conservative against the prior aggregate evidence:
ordinary voice files were about 95% covered, while the two mostly-unread files
were only 4% and 14% covered before ADPCM reading. The new reporting thresholds
and recognition condition are implementation choices, not maintainer decisions.
Raising `READER_REVISION` causes saved scans to be listed again. No other
architecture decision or D-number changed.

## Synthetic skipped-data measurements

Measurements were made on one Windows PC with the locked environment, using
synthetic data only. No real files were verified for this change. For false
reports, each synthetic input is a separate 64 MiB gap. Each input was tested
once with known TOC `{0xF8}` and once with `{0xE8}`. Rule 1 is the 32-packet single-frame rule, rule 2 is
the known-configuration eight-packet rule, and rule 3 is the aligned short-clip
rule. Each count is places or clips.

| Synthetic data (64 MiB each) | Rule 1 places | Rule 2 places | Rule 3 short clips |
| --- | ---: | ---: | ---: |
| Seeded random bytes | 0 | 0 | 0 |
| Repeating small int16 table | 0 | 0 | 0 |
| PCM Gaussian noise, 1/2/4 channels, standard deviation 1, 2, 3, 4, 8, 16, 32, or 64; DC 0, -8, or -24; 256 zero bytes every 4 KiB | 0 | 0 | 0 at 3-packet minimum |

For each of the 74 inputs (seeded random bytes, one repeating int16 table, and
72 PCM combinations), both read-clip TOC sets `{0xF8}` and `{0xE8}` were tested.
The eight-packet and 32-packet rules each reported zero false places in all 148
case/configuration combinations. With the exact-TOC short rule, the 2-packet
minimum falsely reported twice, both with `{0xE8}`; the 3-packet and 4-packet
minimums each reported zero false clips across all combinations. The selected
minimum is therefore 3 packets.

For listing cost, synthetic recognized files were about 64 MB (about 61 MiB
for the mostly-clips case and exactly 64 MiB for the mixed cases). One long
valid clip was used for the mostly-clips case; each mixed case had a 32 MiB
clip plus deterministic seeded random bytes or quiet stereo PCM (standard
deviation 12). One run each compared the `origin/main` reader with this
implementation:

| File | Before listing | After listing | Listed clips | Problems |
| --- | ---: | ---: | ---: | --- |
| Mostly clips | 0.0277 s | 0.0276 s | 1 | none |
| Half clips, half random | 0.6915 s | 0.6669 s | 1 | mostly-unread |
| Half clips, half quiet PCM | 1.7881 s | 1.1053 s | 1 | mostly-unread |

Confirmation on 1 MiB windows was timed warm, three calls per input, with the
final reader. The PCM case is seeded stereo Gaussian noise (standard deviation
12); the int16 case repeats `[-3, -1, 0, 1, 2, 4, 7]`. The dense chain uses
96-byte TOC-`0xF8` packets; the final two cases use varied 96-byte packets and
one complete 10,000-packet clip, with the last case followed by a long
identical-packet chain. Each call returned false:

| Window | Seconds (three runs) |
| --- | --- |
| Zeros | 0.0041, 0.0040, 0.0040 |
| Seeded random | 0.0066, 0.0065, 0.0064 |
| Quiet stereo PCM | 0.0055, 0.0056, 0.0056 |
| Small int16 table | 0.0050, 0.0050, 0.0050 |
| Unterminated dense packet chain | 0.0052, 0.0051, 0.0051 |
| Junk plus one later 10,000-packet valid clip | 0.0082, 0.0083, 0.0085 |
| Junk plus one valid clip and long identical chain | 0.0105, 0.0104, 0.0103 |

Warm enumeration of two unclaimed sparse 256 MiB files (512 MiB total) took
0.0183, 0.0100 and 0.0101 s with confirmation enabled, versus 0.0012, 0.0011
and 0.0011 s with `unclaimed_confirm_size=None`; neither mode selected a file.
These are final-reader timings for a small synthetic warm-cache folder, not
representative installation-wide evidence.

## Earlier Opus-only evidence (superseded for current coverage)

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

Before ADPCM integration, the Opus-only reader listed all seven related files: the five language files
had 14,279 to 14,615 clips each and no problem. The two larger files had 9,130
clips (86% not turned into clips) and 5,537 clips (95% not turned into clips);
each had only the mostly-unread failure. Listing took about 3 seconds per
language file, 19 seconds for one larger file, and 38 seconds for the other.
Clips and their padding covered 95.0% to 95.6% of the five language files and 4.1% and 13.7% of the two larger files; no measured file lay between 14% and 95%.
Those Opus-only measurements predate ADPCM coverage and do not describe the
current read percentages.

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

## ADPCM integration evidence

Aggregate, read-only measurements were made on one Windows PC on 2026-12-29.
The seven inspected files comprised five language files, one 926 MB related
file and one 1.55 GB related file. Opus clip offsets and sizes were identical
to the pre-change listing in all seven.

Each language file listed 22 ADPCM sounds, totaling 0.034 hours. The 926 MB file
listed 4,197 sounds (5.47 hours), and the 1.55 GB file listed 1,771 (2.71
hours). Coverage was 96.4–96.9% for language files, 99.2% for the 926 MB file
(previously 14%), and 29.1% for the 1.55 GB file (previously 4%); the last
remains `mostly-unread`. Listing times were 2.6–3.1 seconds to 2.8–3.3 seconds
for language files, 18.7 to 14.4 seconds for the 926 MB file, and 37.9 to 37.4
seconds for the 1.55 GB file. Decoding all 4,197 sounds in the 926 MB file took
63 seconds with no errors. Cold-cache time and peak memory were not measured.

The source's own index was used as a reference. Its entries were taken as mono
or stereo ADPCM by the index's codec field, with all-zero header tails trimmed.
An entry is one index record, and one sound can have several.

| File | Entries compared | At least 99% covered | Exact matches | Detections each holding two or more entries |
| --- | ---: | ---: | ---: | ---: |
| One language file | 24 | 24 | 20 | 2 |
| 926 MB | 4,015 | 3,949 | 3,003 | 110 |
| 1.55 GB | 1,848 | 1,830 | 1,513 | 99 |

A detection holds an entry when it covers at least 99% of it. An exact match is
a detection with the entry's start and trimmed size. Two more entries in the
926 MB file have only all-zero headers and were not compared. In the
926 MB file, 62 entries were from half to under 99% covered and four were under
half covered: three chains ended before 32 blocks and one had too little index
variation. In the 1.55 GB file, 18 were from half to under 99% covered and none
was under half. Some reference entries are shorter than continuous audio. No
detection overlapped an entry of another codec. These figures replace earlier
ones that had classified reference entries by size.

The index gives 44.1 kHz for every ADPCM entry in these seven files, including
the four-channel entries this reader does not read. This checks the assumed
rate for these files only; it remains an assumption elsewhere.

In one language file, 4.3 MB outside Opus clips was neither zero fill nor
mono/stereo ADPCM by structure. About 2 KB formed long header-valid runs, none
continued as a sound; the data's identity is unknown. No false detections
occurred in 565 MB of texture data, 1.56 GB of decompressed map data, or 262 MB
of program binaries.

Speech analysis was limited to detected sounds at least one second long and
used the application's local CPU models:

| Set | Channels | Analyzed | Returned words | At least 3 words | No words | Failed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| en | mono | 22 | 187 | 19 | 1 | 0 |
| en | stereo | 0 | 0 | 0 | 0 | 0 |
| neutral | mono | 47 | 5 | 1 | 45 | 0 |
| neutral | stereo | 53 | 0 | 0 | 53 | 0 |

The neutral set was a seeded sample of up to 100; all eligible sounds in the
English set were analyzed. No transcripts or words were printed, saved or
returned.

Across a sample of 100 mono and 100 stereo sounds in the 926 MB file, the jump
from a block's last decoded sample to the next block's header predictor was
about one normal sample step: median ratio 1.0 for both channel counts, with
90th percentiles 1.13 mono and 1.03 stereo. Almost no samples were clipped.
These measurements are consistent with decoding across block boundaries. That
sounds returning no words were not speech is an inference, not checked by
listening.

Not verified: listening; the sample rate other than through the index of these
files; other games; a full scan job or `muteinous diagnose` on real files;
cold-cache timing or peak memory; and Linux/macOS beyond CI.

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
