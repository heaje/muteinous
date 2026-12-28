# Unity audio reading — Issue #256

The generic UnityFS reader indexes serialized `AudioClip` objects and follows
their streamed data into resource nodes in the same bundle. FSB5 clips use the
existing staged vgmstream path. Loose `.resource` files beginning with FSB5
remain handled by the FSB reader. Clip names are not used; identities use the
serialized node name and object path ID.

Unity bundles inside ZIP or VPK archives are read. Each claimed bundle entry is
copied to temporary disk for listing, even when it contains no audio. The bundle
entry limit is 8 GiB by default; see [size and time limits](scanning.md#size-and-time-limits)
for its configurable limit. Other archive limits and temporary storage are described in the
ZIP and VPK guides. `UnityWeb` and `UnityRaw`,
encrypted/vendor flags, unsupported compression and malformed tables are
refused. LZMA bundles are read; serialized versions 17–22
only. Loose serialized files are not read; audio is read only through a
`.resource` file starting with FSB5, so other layouts (for example a
`.resource` beginning with video) are not read.

Blocks-info is limited to 64 MiB, blocks to 1,000,000, nodes to 100,000,
serialized metadata to 128 MiB, objects to 4,000,000 per file, AudioClip
records retained to 200,000 per serialized file, and clips to 64 KiB and
200,000 per bundle. Exceeding the bundle clip limit refuses the bundle.
LZMA blocks are unpacked in order only as far as needed into one temporary file
per bundle (up to 16 MiB held in memory), removed after its sounds are processed.
LZMA data is limited to 4 GiB per bundle and dictionaries to 64 MiB. The 16 MiB
block limit applies to LZ4 blocks. Unpacking large bundles is slow. Tests use
synthetic data only; no real LZMA bundle was available.

A spool write that cannot fit skips the item; a full disk during writing stops
the job. See the [temporary-space policy](storage-foundation.md#temporary-space-for-scan-and-speech-282).
