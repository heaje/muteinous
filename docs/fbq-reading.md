# Reading audio in FBQ archives — Issue #260

This guide covers audio stored in FBQ archives. The [installation scanning
guide](scanning.md) describes the bounded, read-only scan contract.

## Recognition, entries, and identity

FBQ has no magic number. Its little-endian header contains a 32-bit version
(2 or 3), entry count, and index size. Recognition uses a strict header
plausibility check, with `.fbq` as the suffix fallback. The index contains
NUL-terminated names followed by 32-bit offsets, an 8-bit flag, uncompressed
and stored sizes, and a 32-bit checksum. Offsets are relative to the end of the
index.

Version 2 supports flag 0 for LZF and flag 1 for stored data. Version 3
supports flags 0 and 2 for LZ4 blocks and flag 1 for stored data; what
distinguishes flags 0 and 2 is unknown. Entries are claimed by content first,
then suffix, and passed to existing readers. Thus Wwise media named `.ogg` is
read by the Wwise reader. Wwise banks list their sounds. Identities are
`fbq:<archive path>::<entry name>`; bank sounds add `::<bank sound key>`.
Nested FBQ, P3A, ZIP, and VPK entries are refused.

Archives are read in place, read-only. Nothing is extracted to the installation,
archives are not written back, and no decryption is provided; no encryption was
seen.

## Refusals, integrity, and limits

Unsupported versions and indexes over 200,000 entries or 64 MiB are refused.
Truncated indexes reject the archive. Data must be contiguous in index order
and end exactly at the file boundary, so truncated, padded, gapped, or
overlapping archives are rejected. Unsafe, invalid-UTF-8, or duplicate names,
unknown flags, size mismatches, and impossible expansion ratios fail their
entries. Compressed entries must decode to exactly their declared size using
all stored bytes. Entry names over 1024 characters are refused.

**Important limitation: the per-entry checksum algorithm is unidentified and
is not verified.** Structurally valid damage, such as changed bytes in a stored
entry, is caught only if the audio reader notices it. The format uses 32-bit
offsets, so archives over 4 GiB of data cannot be expressed and are not
supported or tested.

Later releases by the format's developer are publicly reported to use
Zstandard. No such file was seen; it would be refused.

Plain audio entries use `max_sound_bytes`. Stored bank entries use
`max_bank_bytes`. Every compressed entry, including banks, is also capped by
`max_sound_bytes`; listed audio counts toward `max_archive_audio_bytes`.
Unity bundle entries use `max_bundle_bytes` when stored. See the
[scanning size limits](scanning.md#size-and-time-limits).

The scan job, speech-analysis job, and `muteinous diagnose` use this reader; no
app screen does yet. These are implementation choices made by the agent
session, not maintainer decisions: the recognized versions and flags, strict
contiguity and boundary checks, entry and index caps, expansion-ratio bounds,
and size-limit application. The only maintainer approval was on 2026-12-29 to
inspect installed games on one PC read-only. No architecture decision or
amendment was added or changed.

## Format sources and evidence

Format facts relied on public notes and a script in
[panzi/t2fbq](https://github.com/panzi/t2fbq), whose README has a permission
notice headed “BSD License,” for the version 2 header, record layout, and LZF.
The LZF block format comment in
[liblzf's `lzf_c.c`](https://github.com/nemequ/liblzf/blob/master/lzf_c.c)
was also consulted (BSD-2-Clause or GPL-2+). The implementation uses its own
small LZF decoder and the existing LZ4 dependency; no code was copied and no
new dependency was added. Version 3 compression, both versions' contiguity
rule, and the flags were established by read-only inspection of installed
files. A [developer post reporting Zstandard and no
encryption](https://steamcommunity.com/app/690640/discussions/0/2804007952614064173/)
was context only.

The implementing session reports read-only evidence from three installations
on one Windows PC on 2026-12-29. Of 70 archives (47 version 2 and 23 version
3), all were recognized by content and satisfied the contiguity rule; their
384,822 entries listed 40,966 sounds without listing problems. All 354,460
compressed entries decoded to their declared sizes: 215,090 version 2 LZF and
139,370 version 3 LZ4. Audio included Wwise media under `.wem` and `.ogg`
names, and Wwise banks of versions 56, 88, and 112.

With a local vgmstream r2168 copy (the app checks that its executable exists as
an ordinary file), 362 sounds were sampled. All 182 non-bank entries decoded,
including both compressed entries. Of 180 bank sounds, 105 decoded and 75 were
refused as truncated audio; all 75 were marked prefetch media, which the app
skips when incomplete. A scan job over one installation produced 5,809 FBQ
segments (4,182 from banks) with no FBQ-file failures, and a rescan had
identical identities. The reader listed 6,869 sounds there; the difference is
inferred to be incomplete prefetch media skipped by the scan. Recognition
checked 78,906 installed files before a time budget ran out; no non-FBQ file
matched.

Not verified: speech recognition on real FBQ audio; listening to decoded
audio; a scan job over the other two installations; the rest of installed
files for false recognition; other games or producers; versions other than 2
and 3; real damaged or encrypted archives; checksum behavior; peak memory;
full-disk behavior; `muteinous diagnose` on real archives; and Linux/macOS
beyond CI.
