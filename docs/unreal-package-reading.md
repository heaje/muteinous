# Reading audio in Unreal Engine 3 packages — Issue #255

This guide covers `SoundNodeWave` PC audio stored inside UE3 packages. The
[installation scanning guide](scanning.md) describes the bounded, read-only
scan contract.

## Recognition and supported data

`.upk` and `.pcc` are suffix claims; other suffixes, including `.u` and
`.umap`, are considered when the package content signature matches. Scanning
reads packages in place; nothing is extracted, and packages inside archives are
not opened.

The reader accepts package versions 491 through 900 and reads `SoundNodeWave`
exports whose inline PC bulk data is Ogg Vorbis. Package chunks may be
uncompressed, zlib-compressed, or LZO-compressed. The project's pure-Python
LZO1X decoder handles standard LZO1X streams without LZO-RLE. A sound's segment
ID is `upk:<package path>::<export path>`. Audio data is staged privately when
opened and passed to the existing Ogg reader.

Fully compressed packages, LZX and unknown package compression, big-endian
data, unsupported or external PC bulk data, and structurally unsupported
layouts are not read. Audio stored in another file is not followed. After all
files are processed, a pointed-to sound counts as listed only if a sound was
successfully listed with the same path inside its package and the same data
size and data offset as the pointer records. That package's file name without
its suffix, ignoring case, must be the pointer's outermost outer name or that
name followed by `_` and more text (such as a language variant). When several
scanned files have that same name, all of them must list the sound. Otherwise,
the pointing package gets one unsupported failure with the count. A copy of
the sound embedded in some other package does not count: the same name and
size do not prove it is the same audio. Pointers are still not followed, so
audio listed nowhere remains unread and is reported. The maintainer decision
on 2026-12-29 was “add the check next”; this matching rule is the choice of the
implementing AI agent. Cross-referencing packages are listed again on every
rescan, although individually reusable sounds are not decoded again.

A nonzero licensee version in the package header marks a customized engine.
Unreadable packages with that mark remain unsupported unless the file is clearly
cut off; ambiguous damage/layout failures remain unsupported. The mark never
changes successful reading or listing. This exception is a maintainer decision
dated 2026-12-30 ([#411](https://github.com/heaje/muteinous/issues/411)); the
following exact structural proofs are implementation choices, not maintainer
decisions:

- For a compressed chunk whose declared stored range runs past the file, report
  malformed only if its complete 16-byte header is inside the file and has the
  expected tag, a block size from 1 through 1 MiB, the expected uncompressed
  total, and a header/table/compressed-size total no greater than the declared
  stored size. If that header is not fully inside the file, report malformed
  only when an earlier chunk was verified and this chunk starts exactly at the
  earlier chunk's stored end.
- For uncompressed exports whose data runs past the file, report malformed
  only when the export table ends exactly at a nonzero depends offset, every
  positive-size export starts at or after that offset, and at least one such
  export runs past the file. Negative sizes or offsets remain immediate
  malformed errors.
- For uncompressed header-table failures, report malformed only when compression
  flags are zero with no chunks, TotalHeaderSize exceeds file size,
  `data_start <= name_offset < import_offset`,
  `import_offset + 28 * import_count == export_offset`,
  `export_offset <= depends_offset <= TotalHeaderSize`, and `name_count > 0`;
  additionally, the first name entry at `name_offset` must lie in the file and
  parse as a valid non-empty string.

Everything else remains unsupported for nonzero-licensee packages, including a
cut inside the summary or chunk table, or a compressed file cut before the
first chunk header is complete.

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
sound listing and reading, duplicate paths, invalid packages, the post-scan
reference check, and scan, rescan, and speech-analysis integration. These tests
do not establish broad real-package compatibility.

In read-only aggregate observations on one Windows machine, five installations
contained 26,638 files with `.upk`, `.pcc`, `.u`, or `.umap` suffixes, listed
in 218 seconds. Three installations had version 832 packages with no
`SoundNodeWave` exports and 40 fully compressed packages refused. A version
594 installation had 3,272 packages listed; 159,437 sounds from 1,268
packages were listed. The reader reported 145,276 references to audio in
another file as unsupported across 716 packages. No per-sound errors occurred,
and 400 randomly sampled sounds decoded to completion. An earlier count found
304,714 `SoundNodeWave` exports, differing by one default object. In the
version 594 installation, all 145,276 references matched a sound with the same
path, data size, and data offset inside a package whose file name was the
owner or started with `owner_`. 42,436 matched the exact owner name and
102,840 matched a variant. A copy embedded elsewhere with only the same name
and size does not count: 9 of 85 such copies had different bytes. Although
every pointer had a same-path inline copy in the package named by its
outermost outer, 101,311 of 145,276 differed in size there. This is evidence
from one installation only; pointers are not followed. On one Windows machine,
a read-only scan job over this installation took 338 seconds, listed 159,437
UE3 package sounds plus 5 MP3 files, and completed with no failures. Its
read-only rescan took 86 seconds, decoded no sounds again, completed with no
failures, and had the same segment IDs. Before this change, a modified-engine
installation with versions 684 and 685 had all 19,478 packages refused:
16,259 as unsupported and 3,219 as malformed. In an evenly spaced sample of
609 of those 19,478 packages, all 609 had a nonzero licensee version,
including all 118 reported as malformed (all failing on the package generation
count). This observation does not establish the state of the other packages
or that any sampled package was undamaged. With this change, the same 609
packages were all reported as unsupported. In evenly spaced samples of 252 and
290 packages from two installations the reader already handles, all carrying a
nonzero licensee version, listing results were identical before and after this
change. Modified-engine layouts remain unsupported and remain Issue #255 work.

Not verified: real zlib-compressed packages; real packages with sounds other
than version 594; standard ByteProperty layout for version 633 and later on
real data; speech analysis over a real installation; Linux real-data behavior;
whether decoded audio sounds right; or peak memory. Real-data observations are
not a broad compatibility qualification.

## Writing censored audio back

CLI preparation can censor inline Ogg Vorbis in uncompressed UE3 packages.
Each censored sound keeps its byte length and offset; the staged package is
reread and checked, with every other package byte unchanged. The package itself
is replaced after saving the original for Restore because the engine loads no
separate mod file. Whole packages are staged, so disk space follows package
size.

A sound in a compressed package is refused because recompression could move
contents. An identical sound copy that cannot be changed with it is refused.
If any Unreal package in the folder cannot be read or may hold audio the app
cannot read, every UE3 line is refused; this can make a whole game's UE3 lines
unwritable. The refusal reason is shown. UE4 `.pak` files, IoStore, and ZIP,
VPK, and P3A audio remain unwritable.

Tests use synthetic packages only. No game acceptance is verified; a game
checking package content hashes may reject or ignore the changed package, and
the app cannot know whether it does.
