# Infinity Engine BIF and raw ACM reading — part of Issue #258

The scanner reads `BIFFV1  ` archives without extraction and classifies each
file-table entry by content using the existing generic audio readers. Identity
is `bif:<archive path>::<file index>`. Compressed `BIF V1.0` and `BIFCV1.0`
variants are refused.

Nearby `.key` files whose first eight bytes are `KEY V1  ` are read: first in
the BIF's folder, then in each parent folder up to the installation root. The
nearest folder with a KEY listing the BIF wins. A listing matches the BIF's
relative path exactly, or by the longest path suffix at a component boundary.
The KEY resource type must match the BIF table's type; conflicting names or
types get no name. A damaged KEY V1 is reported as a failure and makes the scan
incomplete (an implementation choice). Names are display metadata: identity
does not change, and names are saved with the scan and printed by
`muteinous diagnose`.

No app screen displays names. Dialogue-text matching is not done, compressed
BIF remains refused, and `dialog.tlk` is not read.

Raw ACM files use PyAV first. When PyAV cannot decode a stream, the reader checks
that the declared ACM blocks are structurally complete before trying
[vgmstream r2168](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236).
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

Following the header channel count and refusing streams that end before their
declared sample count (even though some shipped files do) are implementation
choices in this change, not decisions made by the maintainer. ACM has no
checksum, so a file cut by only a few bytes can still pass, as described for
WAVC in the [Ogg and WAVC guide](ogg-wavc-scanning.md#limits-and-verification).
The scan job and diagnostic command use these readers; no app screen does yet.
Reads are bounded, read-only and cancellable. Synthetic fixtures do not establish
behavior on every real archive or ACM stream; no game assets are used in tests.
