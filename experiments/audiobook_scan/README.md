# AB3 real-tool audiobook scan check

This generated-only experiment qualifies the implemented audiobook scan boundary
against an explicitly selected local FFmpeg. The original implementation merged
in [PR #88](https://github.com/heaje/muteinous/pull/88); corrective changes are in
[PR #90](https://github.com/heaje/muteinous/pull/90). It does not read private audiobooks, search `PATH`, upload artifacts,
or write outside a temporary directory. Run from the repository root:

Merging PR #88 or PR #90 is not by itself AB3 acceptance, milestone, production
or release acceptance; acceptance of AB3 and the closure of Issue #71 are
maintainer decisions recorded on [Issue #71](https://github.com/heaje/muteinous/issues/71).

```powershell
$env:PYTHONPATH = "src"
python experiments/audiobook_scan/real_tool_check.py (Get-Command ffmpeg).Source
```

The executable argument must resolve to an absolute path. Extended generated
controls cover all four mono/stereo and 44.1/48 kHz combinations, stereo chapters
with PNG artwork and Unicode tags, JPEG artwork, a falsified rate declaration,
a chapter beyond presentation duration, truncated MP4, WAV renamed `.m4b`, and
an MP4 with a video track. It scans through the shared `JobQueue` and confirms
source SHA-256 stability. Metadata text is printed with JSON Unicode escapes so
combining marks and supplementary-plane characters remain exact on Windows
consoles with legacy encodings.

Historical local Windows FFmpeg 9.1 Gyan full_build run recorded at revision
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

## Corrective real-tool run (PR #90)

At the PR #90 code head `497bc5b` (retained in the PR's history; a squash merge
does not keep it on the branch), a coordinator-run locked `task check` on Windows with
Python 3.14.10 passed: 927 tests. Separately, the worker-reported real-tool run
was performed before the commit on the identical tree using the already-installed
Windows FFmpeg 9.1 Gyan full_build (SHA-256
`3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf`;
`--enable-gpl --enable-version3 --enable-static`). The exact invocation was:

```powershell
cmd /c "set PYTHONPATH=src&& .venv\Scripts\python.exe experiments/audiobook_scan/real_tool_check.py <ffmpeg.exe>"
```

The generated fixtures qualified at 322371/322371 frames (mono 44.1 kHz),
384000/384000 (stereo 48 kHz with Opening 0 s / Closing 4 s, Unicode tags, PNG
artwork flag 14, 219 bytes), 44100/44100 (stereo 44.1 kHz), 48000/48000 (mono
48 kHz), and 48000/48000 (stereo 48 kHz with JPEG flag 13, 248 bytes). A
contradictory rate was refused as `malformed: AAC sample-entry rate disagrees
with AudioSpecificConfig`; a chapter beyond presentation as `unsupported:
chapter start exceeds audio presentation duration`. Truncated and renamed-WAV
sources were refused as `malformed: top-level box is truncated or out of
range`, and video as `unsupported: video tracks are unsupported`. Source
SHA-256 was unchanged in every case. Scratch specimens across mono/stereo, both
rates, PNG with chapters, JPEG, and a 0.5-second chapter-beyond-duration case
behaved consistently.

This is generated-fixture, local Windows evidence from one FFmpeg build; it is
not tool selection or redistribution clearance. FFmpeg 7.1.5 and Linux/macOS
were not rerun (portable fake-tool tests only there). The exact accepted
five-byte AudioSpecificConfig extension form has only been observed with
FFmpeg 9.1, so version variability remains unverified. The FFmpeg build's GPL
flags do not establish redistribution clearance. Required CI for the final PR
head, and independent review evidence, are recorded on PR #90 (committed
documentation cannot name its own head); no CI result is asserted here.
The exact kind/detail assertions for the truncated, WAV and video controls were added after the first recorded run (a later PR #90 commit); the harness was re-run afterwards with the same refusal lines (worker-reported), and CI does not execute this harness. (CI runs only the pytest suites.)
