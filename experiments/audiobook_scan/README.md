# AB3 real-tool audiobook scan check

This generated-only experiment qualifies the implemented audiobook scan boundary
against an explicitly selected local FFmpeg. It does not read private audiobooks,
search `PATH`, upload artifacts, or write outside a temporary directory. Run from
the repository root:

```powershell
$env:PYTHONPATH = "src"
python experiments/audiobook_scan/real_tool_check.py (Get-Command ffmpeg).Source
```

The executable argument must resolve to an absolute path. The check generates a
mono AAC/no-metadata sample, a stereo AAC sample with two FFmetadata chapters and
a PNG attached cover, and refusal controls (truncated MP4, WAV renamed `.m4b`,
and an MP4 with a video track). It scans through the shared `JobQueue` and uses
the production decoded-frame counter. It prints the tool identity, scan details,
exact refusal reasons, and confirms source SHA-256 stability. Metadata text is
printed with JSON Unicode escapes so combining marks and supplementary-plane
characters remain exact on Windows consoles with legacy encodings.

Local Windows FFmpeg 9.1 Gyan full_build run recorded at revision
`8d2b9dd2cc8fcdb155d596988e46c759d062ce3c`: executable SHA-256
`3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf`,
configuration includes `--enable-gpl --enable-version3 --enable-static`.
Mono qualified with 322371 presentation/decoded frames at 44100 Hz, one channel.
Stereo qualified with 384000 presentation/decoded frames at 48000 Hz, two
channels; its chapters were `Opening` at 0 and `Closing` at 4 seconds, artwork
was present, and exact tags were:
`Title e\u0301  \U0001d11e`, `Description e\u0301  \U0001d11e`, and
`Comment e\u0301  \U0001d11e`. Both source hashes remained unchanged. The first
real-tool run exposed a parser defect that synthetic fixtures had masked:
FFmpeg chapter text samples append a 12-byte UTF-8 `encd` atom after the
length-prefixed title. The parser now accepts only that exact atom or no trailer.
Refusal controls remain: truncated and renamed-WAV sources were malformed
(`top-level box is truncated or out of range`); video was unsupported
(`video tracks are unsupported`).

This is local experimental evidence only; it does not establish general MP4
support, tool selection or licensing, long-form performance, playback, or
production readiness.

As with the shared scan (#53), only detectable source changes are rejected:
size/mtime/inode checks and a before/after path check are used, without an
atomic snapshot. A same-size rewrite that restores mtime during a scan is not
detected; this is an accepted contract limitation, not a stronger guarantee.
