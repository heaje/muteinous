# Reading SEAD audio in CRAF archives — Issue #270

This guide describes read-only discovery of SEAD audio in CRAF archives. The
[installation scanning guide](scanning.md) covers the scan contract.

## Recognition, search, and identity

Archives are recognized by the `CRAF` content signature; `.earc` is also claimed
as a fallback suffix. The archive is read in place; no archive content is
written or rebuilt. Because its file table is not read, this reader cannot
write censored audio back into an archive.

Only the four magic bytes of the archive's own structure are used. Header fields
and the file table are never read as data, interpreted, or descrambled; the
search passes over archive bytes looking only for bank signatures. No decryption
or key handling is performed.

Banks are found by content at every byte offset: uncompressed `sabf`/`mabf`
banks, and zlib streams whose output starts with either signature. A bank larger
than one stream continues in a following zlib stream, after padding to a
four-byte boundary relative to the archive and an eight-byte chunk header that
is skipped without interpretation. Concatenated output must exactly match the
bank's declared size. This layout was observed in one installation; it is not a
published specification.

Each bank is passed to the existing [SEAD reader](fmod-isact-sead-reading.md),
including its refusal of encrypted and big-endian banks. Audio decoding uses
vgmstream r2168, supported on Windows x64 only; there is no approval UI.

Identity is
`craf:<archive path>::<bank byte position>::0/<sound index>`. The position is
where the bank or its first zlib stream starts. The sound index is the
decoder's 1-based sound number. Names are not used.

The reader silently ignores data compressed by other methods, protected data
that does not identify as a SEAD bank, and uncompressed candidates that fail
the SEAD structure check. Thus a damaged or big-endian uncompressed candidate
is not reported. A structurally valid encrypted SEAD bank can be listed, but is
refused by the SEAD reader before decoder access. Incomplete zlib banks, banks
over limits, and zlib banks refused by the SEAD reader are reported as failures
at their byte position.

## Limits and scan behavior

The bank limit is `max_bank_bytes`; total declared bank bytes per archive are
limited by `max_archive_audio_bytes`. At most 100,000 banks are processed per
archive, and the existing SEAD reader applies its per-bank sound limit. Search
is one sequential, cancellable pass in 1 MiB blocks. Listing inflates each
compressed bank once, keeping up to 8 MiB in memory and using a temporary file
for larger banks.

CRAF does not contribute to the minimum temporary-space figure reported by a
scan, because estimating it would require a second search pass. Scanning also
reads each archive once to fingerprint it. Unchanged archives with no sounds
are not searched again; changed archives are searched again. A CRAF archive stored
inside another archive is not read.

The scan job, speech-analysis job, and `muteinous diagnose` use this reader; no
app screen does yet.

SEAD codec 0 materials with zero stream and extradata sizes are left out, not
listed or treated as failures. A bank containing only these empty placeholders
needs no decoder process. Codec 0 materials with data are reported as
unsupported, not silently ignored.

## Implementation choices (made by the agent session, not by the maintainer)

Choices made for this implementation: search every byte without an alignment
assumption; use byte position rather than ordinal as bank identity; ignore
uncompressed candidates that fail the SEAD structure check; cap an archive at
100,000 banks; apply the archive audio limit to declared bank bytes; make no
temporary-space estimate contribution; claim `.earc` as a fallback suffix; and
not read CRAF archives nested inside other archives. Codec 0 is left out and is
not a failure only when it has no stream or extradata bytes; otherwise it is
reported unsupported. Empty sounds are counted only in a DEBUG log line, not a
scan skipped note; the application configures no logging output. Saved scan
results are reused only when their reader revision matches the current revision;
after a reader revision change, the next scan reads the file again. The
[#374 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-log-empty-sead-placeholder-sounds-at-debug-level-374)
records this logging behavior. The original CRAF change added no architecture
decision or amendment.

## Cost on one installation

The following are aggregate, read-only measurements from one installation on
one Windows PC (2026-12-29), using a local vgmstream r2168 copy accepted by the
app's check. Listing measurements exclude fingerprinting and decoding; file
cache state was not controlled.

The reader listed 42,465 CRAF archives (65.4 GiB); 2,662 held banks, with
127,733 banks total (541 stored uncompressed) and 5.83 GiB of declared bank
data. The largest archive held 3,847 banks; the largest bank was 22.2 MiB.
There were no listing problems. Listing took 284 seconds total, with a slowest
archive time of 2.0 seconds.

In the sound-folder subset (1,236 archives, 1.44 GiB), the reader found 38,388
banks, matching a separate probe (38,300 zlib and 88 uncompressed). The SEAD
encryption check passed all 84,131 materials in those banks; none were
encrypted. Material codec IDs were 65,059 HCA, 18,809 codec ID 0 (decoded as
silence in the sample), and 263 codec ID 3. The check was not run on the other
approximately 89,000 banks. A later read-only check (2026-12-29, one
installation, one Windows PC) of the same sound-folder subset (38,388 banks)
found all 18,809 codec 0 materials had zero stream size, zero extradata size,
zero channels and rate, and no bytes after the material header; a random
sample of 1,500 other archives (2,939 banks) found 56 codec 0 materials, all
the same.

A decode sample of 488 subset banks (the 88 uncompressed banks and 400 random
compressed banks) decoded 867 sounds: 727 HCA and 140 silent. Six banks with no
materials failed at sound counting in vgmstream; all six were uncompressed.
They were reported as malformed in that measurement; since #444 such a failure
is reported as unsupported. Since #416, a bank with no materials lists no
sounds; the six files above were not re-run. A further 40 banks with codec ID 3
decoded 171 Ogg Vorbis and 139 silent sounds without failure.

A scan job on one voice-folder subset (two archives) found 51 banks and 51 HCA
sounds without failures; a rescan returned the same identities. Speech analysis
with stand-in models reached decoded audio for all 51: 16 completed, and 35
failed because the stand-in recognizer returned a word longer than the short
clips.

**Inference, not a measurement:** since #425, a one-sound bank takes one decoder
process, and later sounds are decoded in ranges. Every bank with audio still
starts at least one process, so a full scan of a large installation is still
expected to be long; this has not been measured. An all-placeholder bank starts
no decoder process.

**Synthetic measurement:** three serial scans per case of a CRAF containing 24
one-sound banks, using the test SEAD fixture and Python vgmstream stand-in;
baseline source was exported from `8473257`. Medians were:

| Banks | Decoder processes (before → after) | Scan time (before → after) |
| --- | ---: | ---: |
| 24 real-sound banks | 24 → 24 | 1.501 s → 1.408 s |
| 24 placeholder-only banks | 24 → 0 | 1.484 s → 0.073 s |

These are synthetic scan-job timings, not estimates for a real installation;
the Python stand-in's process startup is much slower than vgmstream. The real
banks also exercise the wait change, but the small timing difference is not
isolated from process and scan variability.

## Not verified

A full scan or speech job over the whole installation; fingerprint time;
cold-cache listing time; speech recognition with real models; listening to
decoded audio; the encryption check and decoding outside the sound-folder
subset; real `mabf` decoding from CRAF; other games, producers, or CRAF
versions; refusal of real encrypted or big-endian banks (none were seen); real
damaged archives; peak memory; temporary-space behavior on a full disk;
`muteinous diagnose` on real archives; and Linux/macOS behavior beyond CI.
