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

The local listening tool compares word cuts from the `wav2vec2` baseline,
`nemo_int8`, and MFA. It scans the supplied WAV root read-only, selects clips
with at least three Parakeet words and duration no greater than 25 seconds,
then creates seeded word-cut items outside the repository:

```powershell
.venv\Scripts\python.exe benchmarks\aligner_replacement\listen.py prepare --root <WAV root> --sample 40 --seed 1 --words-per-clip 2 --out <outside-repo>\listening --models-root <models> --mfa-dir <mfa> --nemo-dir <nemo>
.venv\Scripts\python.exe benchmarks\aligner_replacement\listen.py summarize --out <outside-repo>\listening
```

Each item includes the original and the available blind versions. The short
5 ms fades at the start and end of each muted span reduce clicks. The listening
sheet identifies the target word and nearby context; listen to the original
first, then rate each version as `good`, `early`, `late`, `clipped`, `too wide`,
or `missed`. Save the filled CSV before running `summarize`. MFA-unavailable
timings are identified on the sheet. `key.json` maps blind labels to backend
names and is not part of the listening sheet; keep it private until ratings
are complete. The aggregate-only summary is marked local-only and must not be
published without maintainer approval. No human-reference timing is inferred
from these ratings; a human-reference check is required before any adoption.
Keep audio, transcripts, key, and all listening outputs outside the repository.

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
