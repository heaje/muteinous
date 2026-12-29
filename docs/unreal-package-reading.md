# Reading audio in Unreal Engine 3 packages — Issue #255

This guide covers `SoundNodeWave` PC audio stored inside UE3 packages. The
[installation scanning guide](scanning.md) describes the bounded, read-only
scan contract.

## Recognition and supported data

`.upk` and `.pcc` are suffix claims; other suffixes, including `.u` and
`.umap`, are considered when the package content signature matches. Packages
are read in place; nothing is extracted or written, and packages inside
archives are not opened.

The reader accepts package versions 491 through 900 and reads `SoundNodeWave`
exports whose inline PC bulk data is Ogg Vorbis. Package chunks may be
uncompressed, zlib-compressed, or LZO-compressed. The project's pure-Python
LZO1X decoder handles standard LZO1X streams without LZO-RLE. A sound's segment
ID is `upk:<package path>::<export path>`. Audio data is staged privately when
opened and passed to the existing Ogg reader.

Fully compressed packages, LZX and unknown package compression, big-endian
data, unsupported or external PC bulk data, and structurally unsupported
layouts are not read. Audio stored in another file is not followed. The current
reader reports one per-package unsupported problem with the number of such
sounds. For this change, a package whose sounds keep audio elsewhere continues
to report that unsupported failure. The maintainer's decision, given in chat
on 2026-12-29 and relayed by the supervising session as “Merge now, add the
check next,” is to retain this behavior here. A post-scan check is follow-up
work on issue #255: it will report only referenced sounds not actually listed
from another package. That check is not implemented here.

## Limits and implementation choices

Each sound is limited by `max_sound_bytes`; accepted sounds in one package
count toward `max_archive_audio_bytes`. The defaults and configurable maxima
are in [size and time limits](scanning.md#size-and-time-limits). Compressed
package blocks are at most 1 MiB uncompressed. Name, import, and export tables
are each limited to 500,000 entries; decoded name-table text is limited to
16 * 1024 * 1024 characters total; and compressed block-table entries are
limited to 65,536 across the package. Package chunk count is limited to 65,536.
Sound identities are limited to 1,024 characters and packages with more than
65,536 sound exports or unclassifiable exports are refused. An overlong sound
identity or exceeded sound-export limit refuses the whole package. These
structural limits are fixed in the reader.

Maintainer decision, shared in chat and relayed by the supervising session on
2026-12-29: keep the project's own LZO decompressor rather than use a library.

Implementation choices made by the implementing AI agent, not decisions made
by the maintainer: the UE3 layout approach, checked against installed files;
not following references to audio stored in another file; and using the export
path as the identity. The decoder follows the description in the
[Linux kernel LZO documentation](https://docs.kernel.org/staging/lzo.html);
no code was copied. The UE3 layout follows general knowledge of the format
checked against installed files. No app screen uses this reader yet.

## Tests and observed data

Synthetic tests cover package-table parsing, uncompressed/zlib/LZO reading,
sound listing and reading, duplicate paths, invalid packages, and scan,
rescan, and speech-analysis integration. These tests do not establish broad
real-package compatibility.

In read-only aggregate observations on one Windows machine, five installations
contained 26,638 files with `.upk`, `.pcc`, `.u`, or `.umap` suffixes, listed
in 218 seconds. Three installations had version 832 packages with no
`SoundNodeWave` exports and 40 fully compressed packages refused. A version
594 installation had 3,272 packages listed; 159,437 sounds from 1,268
packages were listed. The reader reported 145,276 references to audio in
another file as unsupported across 716 packages. No per-sound errors occurred,
and 400 randomly sampled sounds decoded to completion. An earlier count found
304,714 `SoundNodeWave` exports, differing by one default object. In the
version 594 installation, all 145,276 references to audio in another file
(3,947 distinct sounds) had an inline copy, listed by this reader, in the
package named by the reference's outermost outer; none were missing. This is
evidence from one installation only: this reader does not follow references
and still reports them per package, so such audio may be unread in another
installation. A modified-engine installation with versions 684 and 685 had
all 19,478 packages refused: 16,259 as unsupported and 3,219 as malformed.
Modified-engine layouts are not supported and may be reported as either
unsupported or malformed. Following references to audio stored in another
package, the post-scan check to report only referenced sounds not actually
listed from another package, and support for modified-engine layouts remain
Issue #255 work. The post-scan check is follow-up work and is not implemented
here.

Not verified: real zlib-compressed packages; real packages with sounds other
than version 594; standard ByteProperty layout for version 633 and later on
real data; full scan jobs or speech analysis over a real installation; Linux
real-data behavior; whether decoded audio sounds right; peak memory; or
full-scan duration. Real-data observations are aggregate only and are not a
compatibility qualification.
