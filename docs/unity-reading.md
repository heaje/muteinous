# Unity audio reading — Issue #256

The generic UnityFS reader indexes serialized `AudioClip` objects and follows
their streamed data into resource nodes in the same bundle. FSB5 clips use the
existing staged vgmstream path. Loose `.resource` files beginning with FSB5
remain handled by the FSB reader. Clip names are not used; identities use the
serialized node name and object path ID.

Unity audio inside ZIP or VPK archives is not read. `UnityWeb` and `UnityRaw`,
encrypted/vendor flags, unsupported compression and malformed tables are
refused. LZMA bundles are not read (issue #279); serialized versions 17–22
only. Loose serialized files are not read; audio is read only through a
`.resource` file starting with FSB5, so other layouts (for example a
`.resource` beginning with video) are not read.

Blocks-info is limited to 64 MiB, blocks to 1,000,000, nodes to 100,000,
serialized metadata to 128 MiB, objects to 4,000,000 per file, AudioClip
records retained to 200,000 per serialized file, and clips to 64 KiB and
200,000 per bundle. Exceeding the bundle clip limit refuses the bundle.
Compressed blocks are limited to 16 MiB uncompressed. One decoder
run per sound plus one count per clip makes large games slow. Each clip needs
temporary disk space. Synthetic tests do not show real media decodes.
