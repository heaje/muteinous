# Aligner replacement research harness

Local research tools for Issue #116; application code must not import this
directory. No candidate is adopted. Keep WAVs, truth, transcripts, clip-level
outputs, deny lists and installation paths outside the repository.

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
comes from ONNX Runtime; unsupported GPU execution is reported as not available.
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

### Human boundary marks

After listening ratings are complete, the separately authorized throwaway
`mark.html` page lets a reviewer mark the target's actual audible start and end.
It serves only the original WAV and target/context fields; aligner spans are not
sent to the page, so marks begin empty. Start it from the listening directory:

```powershell
.venv\Scripts\python.exe serve_marks.py
.venv\Scripts\python.exe benchmarks\aligner_replacement\listen.py summarize-marks --out <outside-repo>\listening
```

The page saves `marks.json`; skipped and unmarked lines allow partial summaries.
`summarize-marks` compares each available backend span with human marks and
writes aggregate-only `summary-marks.json` and `summary-marks.md`. It reports
needed before/after margins, signed boundary differences, and coverage for all
0–300 ms margin pairs. Full coverage allows a 10 ms tolerance because hand marks
are not sample-exact. Expanded spans are clipped to the WAV duration per D35.
Recommended 90% and 95% pairs minimize total margin, breaking ties by smaller
before then after margins; extra audio is the expanded span outside the marked
human interval. These local research measurements do not adopt any margin or
aligner policy.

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
