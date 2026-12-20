# Aligner replacement research harness

Local research tools for Issue #116; application code must not import this
directory. No candidate is adopted. Keep WAVs, truth, transcripts, clip-level
outputs, deny lists and installation paths outside the repository. The
commands preserve the [completed #116 research](../../docs/aligner-replacement-evaluation.md),
not permission for new acquisition, execution, private-audio access or
publication. Obtain applicable maintainer authorization before repeating
experiments; do not infer adoption from results.

## Synthetic audio

On Windows, SAPI voices each whitespace-delimited word separately; 12 ms RMS
windows below 0.012 trim the boundaries. Truth is exact for concatenation, but
the trimming threshold can cut quiet phoneme tails or preserve reverberation:
it is not human phonetic ground truth. Random 50-400 ms gaps and 200/250 ms
leading/trailing silence are known by construction. The seeded corpus includes
ordinary phrases, about forty invented names, punctuation/hyphenation, spoken
numerals and silence/noise negative controls.

```powershell
.venv\Scripts\python.exe benchmarks\aligner_replacement\synth_corpus.py --out <outside-repo>\synthetic --seed 1 --count 180
.venv\Scripts\python.exe benchmarks\aligner_replacement\evaluate.py --synthetic <outside-repo>\synthetic --models-root <models> --mfa-dir <mfa> --nemo-dir <nemo> --raw <outside-repo>\raw.jsonl --aggregate-out <outside-repo>\aggregate.json
```

`truth.jsonl` contains local words and clip file names; it is private raw data.
The evaluator requires the already-installed offline model store and already
available research artifacts. It never downloads models. CPU provider evidence
comes from ONNX Runtime. Any retained GPU availability reporting is historical
research behavior, not a qualification requirement under the 2026-12-08
CPU-only amendment. The accepted backend seam and candidate adapters remain
research-only; #120 closed not planned 2026-12-19, and no admission is authorized here ([adoption proposal](../../docs/aligner-adoption-proposal.md)).
For a local WAV root use `--root <root> --sample 150 --seed 1`. No real-audio
accuracy claim is made. The standard WAV decoder and
`prepare_analysis_audio` implement production audio preparation. Do not combine
`--root` and `--synthetic`; real-audio aggregates are marked local-only and
require maintainer approval before publication.

Run tests with:

```powershell
.venv\Scripts\python.exe -m unittest discover -s benchmarks/aligner_replacement
```

`--raw` is per-clip local output. `--aggregate-out` writes an aggregate-only
JSON and Markdown file. Its allow-list and privacy check are deliberately
narrow backstops, not comprehensive scanners. Inspect published aggregates
before release.

## Blind listening exercise

The local listening tool compares `wav2vec2`, raw `nemo_int8`, and the
research-only `nemo_int8_endfix` trial. It scans a seeded pool of up to 600
transcribed clips read-only, preferring profanity targets while requiring
timing from both aligners. Ordinary target words need at least four letters
and a wav2vec2 span of 250 ms; the listed profanity targets are exempt from the
length/stopword filter and require at least 150 ms. It creates blind items
outside the repository:

```powershell
.venv\Scripts\python.exe benchmarks\aligner_replacement\listen.py prepare --root <WAV root> --sample 30 --seed 1 --words-per-clip 1 --out <outside-repo>\listening --models-root <models> --nemo-dir <nemo>
.venv\Scripts\python.exe benchmarks\aligner_replacement\listen.py summarize --out <outside-repo>\listening
```

Each blind version has both a beep WAV and a silence WAV, with 5 ms edge fades;
audio outside the cut span is unchanged. The sheet captures whether any of the
word remains (`none`, `start`, `end`, `both`, `most`) and whether other words were cut
(`none`, `before`, `after`, `both`). A line can be marked skipped by selecting
`skip` for every version. `key.json` maps blind labels to backend names and
must remain private. The `nemo_int8_endfix` trial changes only the end:
`min(raw end + 0.104 s, next timed raw NeMo start or clip end)`, never shortening
the raw end. The 104 ms correction is the median end-bias magnitude on synthetic
ground truth; it is an experiment, not an adopted policy. Summaries are marked
local-only. Keep audio, transcripts, key, and all listening outputs outside
the repository; ratings alone are not human-reference timing.

`listen.py` accepts any eligible target (profanity targets require 150 ms); it
does not apply a mid-line position filter. In `refine.py`, "mid-line" means any
target that is not the final recognized word.

### Human boundary marks

After listening ratings are complete, a separately authorized throwaway
`mark.html` page was used for marking the target's actual audible start and end.
The page was served by a throwaway script that is not committed. It serves only
the original WAV and target/context fields; aligner spans are not sent to the
page, so marks begin empty.

```powershell
.venv\Scripts\python.exe benchmarks\aligner_replacement\listen.py summarize-marks --out <outside-repo>\listening
```

The page saves `marks.json`; skipped and unmarked lines allow partial summaries.
`summarize-marks` compares each available backend span with human marks and
writes aggregate-only `summary-marks.json` and `summary-marks.md`. It reports
needed before/after margins, signed boundary differences, and coverage on a
50 ms-step grid of 0–300 ms before/after pairs. Full coverage allows a 10 ms
tolerance because hand marks are not sample-exact. Expanded spans are clipped
to the WAV duration per D35.
Recommended 90% and 95% pairs minimize total margin, breaking ties by smaller
before then after margins; extra audio is the expanded span outside the marked
human interval. These local research measurements do not adopt any margin or
aligner policy.

### Offline boundary-refinement scoring

`refine.py` reruns Parakeet and both word aligners on each original WAV using
the production WAV decoder and `prepare_analysis_audio`. It locates each
recognized target occurrence by matching its normalized target word and the
stored backend spans, checks both boundaries against `key.json` within 1 ms,
and reports mismatches only as aggregate counts. It reads final human marks
from `marks.final.json` by default; no HTTP server is involved.

```powershell
.venv\Scripts\python.exe benchmarks\aligner_replacement\refine.py --out <outside-repo>\listening --models-root <models> --nemo-dir <nemo>
```

Only `refine-summary.json` and `refine-summary.md` are written in the listening
directory. Both have the local-only header and pass the existing privacy check;
they contain aggregates, not target words, item identifiers, transcripts,
spans, or paths. The fixed rules are R0 raw timing, R1 end at the next timed
word's start (or clip end), R2 previous timed word end to R1 end, R3 extension
to the first quiet point in both directions, falling back to the 100 ms
neighbour limit (or clip edge) when no quiet frame is found, and R4 quiet
trimming inward from R2 limits without crossing the raw span. Quiet frames use 10 ms RMS at
5 ms hops; each clip threshold is the greater of 10% of median raw-span RMS
and twice the clip-wide fifth-percentile RMS. Frames are represented at their
center times. R1 is the alternative NeMo next-word-first-token end convention;
the same boundary is already scored, so it is not duplicated.

All R0–R4 results include the fixed asymmetric margin grid, full-coverage
counts with 10 ms hand-mark tolerance, boundary shortfalls, split extra audio,
cheapest 90%/95% margin pairs, and achievable coverage at fixed median-extra
budgets. Extra audio outside a human span is not equivalent to neighbouring
word damage. These are exploratory results from one listener and 30 targets;
the rule set was specified after reviewing the initial mark summary, so it is
not a preregistered or held-out comparison.

The output also reports each rule's base and selected-margin coverage count
and median extra audio split between targets that are the last recognized word
of their line and mid-line targets. R3 fallback limits are used when the
energy scan finds no quiet frame or exhausts available frames.

### Independent confirmation listening test

`confirm.py` prepares a new blinded, local-only paired comparison between
wav2vec2 and NeMo INT8 using Parakeet transcripts and the production WAV
decoder/audio preparation. It selects 30 eligible lines (seed 11), excludes
original WAVs whose content hashes occur in each supplied prior listening
directory, limits clips to 25 seconds, prefers profanity targets, and requires
every newly selected line to be mid-line: its target is neither the first nor
the final recognized word. The cut rule for each aligner is exactly
`start = max(0, target word start - 0.150 seconds)` and `end = next timed word
start or clip duration`, with the end raised to at least the target word end.
There is no additional margin or cap. Equal spans are represented by one
blinded version and recorded as a merged backend group in the private key.

```powershell
.venv\Scripts\python.exe benchmarks\aligner_replacement\confirm.py prepare --root <read-only-WAV-root> --exclude <prior-listening> --exclude <prior-listening-v2> --out <outside-repo>\listening-confirm --seed 11 --models-root <models> --nemo-dir <nemo>
.venv\Scripts\python.exe benchmarks\aligner_replacement\confirm.py serve --out <outside-repo>\listening-confirm --host 127.0.0.1 --port 8765
.venv\Scripts\python.exe benchmarks\aligner_replacement\confirm.py summarize-confirm --out <outside-repo>\listening-confirm [--sheet <file>]
```

The loopback-only review presents versions in A/B order with Original/A/B
playback, Beep/Silence and Slow toggles, keyboard playback shortcuts, navigation,
and resumable ratings in `sheet.csv`. Rate leftover audio as `no/yes`; rate
other-word damage as `no/before/after/both`. Historical `damage=yes` ratings are
accepted as damaged with unspecified side. Clean records `no/no`; skip records
`leftover=skip` for every version of a line. Summary output is aggregate-only,
privacy-checked, and includes damage-side counts, Wilson 95% clean-rate
intervals, paired clean outcome counts, and per-aligner median muted duration
and excess duration beyond the aligned word span. The private key maps blind
labels to aligners. Keep WAVs, transcripts, key, sheet and summaries outside
the repository. Do not publish real-audio aggregates without maintainer
approval.

Confirmation candidate WAV paths are sorted before the seeded shuffle. The
already generated confirmation set predates this ordering fix, so its selected
set does not reflect the sorted-input seed order.

When repairing a live confirmation set, retained items 1–3 are preserved
without applying the new-line eligibility gate. Item 1 is the documented
profanity exception: its raw wav2vec2 span is 0.14 s, 10 ms below the 0.15 s
selection heuristic. Items 2–3 may be checked for information only. Their
raw spans for summary timing are kept in a separate private
`retained-raw-spans.json` sidecar, and their raw alignment rows in
`retained-raw-timings.json` so the preserved cut formulas can be verified;
neither is added to the retained key entries. Newly selected items continue
to require the full profanity/ordinary duration thresholds.

## Additional local measurements

The evaluator also supports `--parakeet-transcript` to score recognizer words,
`--memory` for fresh-process RSS measurements, `--shared-concurrency` for a
40-clip shared-instance comparison, `--repeat-baseline <raw.jsonl>` to compare
two ground-truth runs, and `--hallucination-controls` to generate and align
seeded non-speech variants. Outputs, including generated control WAVs, belong
outside the repository. Memory measurements import `psutil` only when requested;
Windows peak values use the child process peak working set when available.
These modes are observational and do not qualify a backend for production.

For authorized real audio, `--root <root> --sample 150 --seed 1 --threads 4`
runs Parakeet recognition followed by all four aligners. `--non-speech-control`
restricts alignments to clips for which Parakeet returned words and reports its
word-producing clip rate. `--diagnose-mfa-concurrency --synthetic <corpus>`
compares sequential, per-worker independent, and locked shared MFA instances
over the first 40 sorted clips. These modes retain clip identities/transcripts
only in `--raw`; aggregate JSON/Markdown contains ordinal positions only where
needed to describe timing differences. `--diagnose-mfa-history --synthetic
<corpus>` compares fresh-per-clip, two shared passes, reversed-order shared,
and ten repeated calls on one previously varying clip.
