# Infinity Engine BIF and raw ACM reading — Issue #258

The scanner reads `BIFFV1  ` archives without extraction and classifies each
file-table entry by content using the existing generic audio readers. KEY files
are not read: the BIF table already locates every entry, including entries no KEY
lists, while KEY resource names would require a cross-folder dependency that the
scan does not have. Reading KEY files is not implemented, and whether #258
requires it is open. Identity is `bif:<archive path>::<file index>`. Compressed
`BIF V1.0` and `BIFCV1.0` variants are refused.

Raw ACM files use PyAV first. When PyAV cannot decode a stream, the reader checks
that the declared ACM blocks are structurally complete before trying
[vgmstream r2168](architecture/decisions-amendments-december.md#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236).
The fallback exists because FFmpeg's ACM decoder cannot handle a block whose
compressed byte size exceeds its sample-value count. Without installed
vgmstream, those files are unsupported; its download is approved only after
consent and is Windows x64 only. The header channel count determines output
framing. Some mono files declare two channels, which cannot be detected from
this header rule.

Not reading KEY files, following the header channel count, and refusing streams
that end before their declared sample count (even though some shipped files do)
are implementation choices for #258, not decisions made by the maintainer. ACM
has no checksum, so a file cut by only a few bytes can still pass, as described
for WAVC in the [Ogg and WAVC guide](ogg-wavc-scanning.md#limits-and-verification).
The scan job and diagnostic command use these readers; no app screen does yet.
Reads are bounded, read-only and cancellable. Synthetic fixtures do not establish
behavior on every real archive or ACM stream; no game assets are used in tests.
