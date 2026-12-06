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
