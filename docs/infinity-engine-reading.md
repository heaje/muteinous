# Infinity Engine BIF and raw ACM reading — part of Issue #258

The scanner reads `BIFFV1  ` archives without extraction and classifies each
file-table entry by content using the existing generic audio readers. Identity
is `bif:<archive path>::<file index>`. Compressed `BIF V1.0` (one zlib stream
containing a BIFF V1 file) and `BIFCV1.0` (zlib blocks) are recognized by
content, read with the standard library, and listed, scanned, and speech-analyzed
like plain BIF sounds. The archive path is the on-disk path, so a `.cbf` retains
that suffix.

Compressed archives are decompressed in full to temporary storage (in memory up
to 8 MiB, then on disk), verified and read; temporary data is removed when the
scan or speech job finishes. Nothing is extracted into the installation. An
unchanged archive is not decompressed again on rescan unless it is listed again;
speech analysis decompresses it again. Display-name lookup decompresses only as
far as the file table. A `.cbf` also tries the KEY's `.bif` name for display-name
lookup.

The declared decompressed size must not exceed `max_bank_bytes` (2 GiB by
default, 4 GiB maximum); otherwise the archive is unsupported. Decompression
does not produce more than the declared size. Existing per-sound and
per-archive audio limits apply to entries. Truncated input, invalid zlib data,
or a size mismatch makes the whole archive malformed, so none of its sounds
are listed. Insufficient temporary space is reported as a failure. See
[scanning limits](scanning.md#size-and-time-limits).

Implementation choices not decided by the maintainer: using `max_bank_bytes`
for the decompressed limit, failing the whole archive on damaged input,
ignoring bytes after the declared compressed data; unused bytes inside a
declared compressed length make the archive malformed; and trying `.bif` as a
fallback name for `.cbf`.
The reader revision rose from 2 to 3, so saved scans and speech from revision 2
are not reused.

Nearby `.key` files whose first eight bytes are `KEY V1  ` are read: first in
the BIF's folder, then in each parent folder up to the installation root. The
nearest folder with a KEY listing the BIF wins. A listing matches the BIF's
relative path exactly, or by the longest path suffix at a component boundary.
The KEY resource type must match the BIF table's type; conflicting names or
types get no name. A damaged KEY V1 is reported as a failure and makes the scan
incomplete (an implementation choice). Names are display metadata: identity
does not change, and names are saved with the scan and printed by
`muteinous diagnose`.

No app screen displays names. Dialogue text is not linked to clips, and the
dialogue text file is not read.

Raw ACM files use PyAV first when a size check says the stream may hold its
declared total. If that attempt is skipped or fails, the reader counts complete
blocks held; a short stream is then decoded to that shorter count, with PyAV
first and [vgmstream
r2168](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236)
as fallback. The vgmstream fallback receives a temporary copy whose header
declares only the held samples; this was tested only with the stand-in, not real
vgmstream.
The fallback exists because FFmpeg's ACM decoder cannot handle a block whose
compressed byte size exceeds its sample-value count. Without installed
vgmstream, those files are unsupported; its download is approved only after
consent and is Windows x64 only. The raw ACM header's channel field is known
from format references to be unreliable in both directions, and no other header
field identifies mono audio: [libacm's README](https://github.com/markokr/libacm)
notes mono audio tagged stereo, [libacm's header](https://github.com/markokr/libacm/blob/master/src/libacm.h)
notes stereo files tagged mono, and [vgmstream](https://github.com/vgmstream/vgmstream/blob/master/src/meta/acm.c)
says there appears to be no way to detect mono or stereo from the header. It
mentions mono voices tagged stereo in Fallout and music tagged mono in another
game. [GemRB](https://github.com/gemrb/gemrb/blob/master/gemrb/plugins/ACMReader/ACMReader.cpp),
an open-source Infinity Engine reimplementation, always plays plain ACM as two
channels and trusts the count only for WAVC, noting plain ACM music headers
often claim mono for stereo data.

Following the header count means a mono file tagged stereo would decode at half
its real length, while a stereo file tagged mono would decode at double length.
Neither was observed in the bounded check: all 467 loose raw files checked
declare two channels, so the second case could not be tested. The application
does not guess channels from the audio; that was chosen while working on #373,
not decided by the maintainer. The maintainer chose to close
[Issue #373](https://github.com/heaje/muteinous/issues/373) as not reproduced
(2026-12-29). See the
[coverage evidence](architecture/decision-coverage-evidence.md#infinity-engine-bif-and-raw-acm-reading-258)
for the method and numbers.

Following the header channel count remains an implementation choice, not a
maintainer decision. Under [amendment #446](architecture/decisions-amendments-december.md#amendment-2026-12-31-read-raw-acm-sounds-that-end-early-as-far-as-they-go-446),
raw ACM keeps blocks whose bits are in the file when data ends early. The
one-zero-byte allowance applies only to the declared final block. Invalid block codes whose
bits are inside the file are treated as damage; an invalid code that requires
bits past the end marks short data. A stream with no complete block is still
reported as damaged. ACM has no checksum, so a cut/truncated copy
cannot be distinguished from a sound shipped short. Corruption that makes the
parser run past the end before an invalid code is also read as short, and audio
before the cut may be wrong. A cut inside the final block may still decode to
the full declared length with wrong final samples, as before, because the
structural walk runs only when the first decode fails. The vgmstream fallback
The scan job and diagnostic command use these readers; no app screen does yet.
Reads are bounded, read-only and cancellable. Synthetic fixtures do not establish
behavior on every real archive or ACM stream; no game assets are used in tests.
Compressed BIF tests are synthetic, based on the public format description; real
compressed archives, real installations, Linux/macOS beyond CI, and audio
listening have not been verified. See the
[compressed BIF evidence](architecture/decision-coverage-evidence.md#infinity-engine-compressed-bif-reading-387).
