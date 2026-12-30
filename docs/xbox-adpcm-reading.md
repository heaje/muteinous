# Reading headerless IMA ADPCM

This general reader searches fixed-size IMA ADPCM blocks. A mono block is 36
bytes: a signed 16-bit predictor, an index and reserved byte, then 32 bytes of
nibbles. Stereo uses 72-byte blocks with a four-byte header per channel and
interleaved four-byte channel payload groups. The audio data carries no sample
rate; the reader assumes 44.1 kHz, an implementation choice. For the seven
inspected files, the source's index gives 44.1 kHz for every ADPCM entry (see
[evidence](opus-packet-reading.md#adpcm-integration-evidence)); elsewhere it
remains unverified. Four-channel ADPCM and raw PCM are not read.

The finder starts only at the configured alignment (128 bytes for the current
caller), measured from stream offset zero. Successive block headers must carry
the index produced after 63 nibbles of the preceding block. Trailing blocks
whose headers are all zero are trimmed. A sound needs at least 32 blocks, 8
informative indices, and 4 distinct informative index values. Short chains or
chains with little index variation are skipped and not reported.

The reader uses the FFmpeg decoder through PyAV, setting `bits_per_coded_sample`
and `block_align`; it adds no dependency. This is a general module, but currently
only the headerless Opus packet reader calls it, so ADPCM is searched only in
files recognized by that reader.

These boundaries are conservative heuristics, not an index recovered from the
source. Neighbouring sounds with no gap and the same block phase can merge.
A damaged block splits a chain. The rest is found again only where a block
starts on a 128-byte boundary; the phase repeats every 1,152 bytes for both
mono and stereo. Thus up to about 1 KB after the damage is lost. The remainder
must itself meet the thresholds. Detected boundaries do not always match the
source's own index. Other alignments have not been tried.

The decision to read these ADPCM sounds was made by the maintainer in chat on
2026-12-29. The boundary rule, thresholds, assumed rate, offset-based IDs and
reuse of the existing scan reports are implementation choices, not separate
maintainer decisions.
