# Speech memory benchmark

Run from the repository root in PowerShell. The scan uses the production scanner and managed decoder; run submits the production speech job with the requested worker and in-flight limits. `compare` reports aggregate output differences. `micro` measures synthetic noise with the installed models.
Run `run --help` to list the experiment overrides.

Since #289, the application's aligner runs with its CPU memory arena off; `run`/`micro` without aligner flags therefore measure arena off, and `--aligner-arena off` changes nothing. `--aligner-mem-pattern off` or `--aligner-shrink` without `--aligner-arena off` builds a session with the arena on; the script has no other way to measure arena on.

```powershell
.\.venv\Scripts\python.exe benchmarks/speech_memory/measure.py scan --root <game-folder> --tools-root <decoder-root> --out <private-output>
.\.venv\Scripts\python.exe benchmarks/speech_memory/measure.py run --scan <private-output>\scan.pickle --models-root <models-root> --tools-root <decoder-root> --out <run-output> --workers 1 --in-flight 120
.\.venv\Scripts\python.exe benchmarks/speech_memory/measure.py compare --baseline <run-a>\results.jsonl --other <run-b>\results.jsonl
.\.venv\Scripts\python.exe benchmarks/speech_memory/measure.py micro --models-root <models-root> --out <micro-output> --lengths 5 10 --concurrency 1,2
```

The measured subset run flags, used with `run`, were:

```text
game A: --min-seconds 30 --sample-below 1500 --seed 1 --workers 2 --in-flight 120
game B: --min-seconds 120 --sample-below 300 --seed 1 --workers 2 --in-flight 120
```

Output besides aggregate summaries contains local paths, segment identifiers, and transcripts. Keep it private and delete it afterwards. This is a process-level measurement, not a guarantee for other machines or corpora; synthetic microbenchmarks do not predict real-game behavior.

## Combined speech and context-judge sizing

`combined.py` measures speech recognition/alignment with the Phi-4-mini context
judge in a Windows sizing simulation (two speech workers, one inference thread
each, and up to 120 seconds of audio in flight). It synthesizes game-like
speech with the built-in Windows voice and does not read game files. This is a
sizing simulation, not an application behavior or performance guarantee.

`single` loads both models into one process. `separate` starts a speech process
and a judge process, keeps both alive during the workload, and has a parent
process sample and sum their memory.
`sequential` uses one child process and measures speech first, releases it,
then loads and measures the judge.

`--affinity N` limits each child to the first N logical CPUs;
`--judge-threads N` sets the judge's inference thread count. For a small-CPU
simulation, use `--affinity 8 --judge-threads 4`. `--quick` runs a smaller
workload for a smoke test. Output must be written outside the repository.

```powershell
.\.venv\Scripts\python.exe benchmarks/speech_memory/combined.py run --mode single --speech-models-root <speech-models-root> --judge-models-root <judge-models-root> --out <outside-repository-output>
.\.venv\Scripts\python.exe benchmarks/speech_memory/combined.py run --mode separate --speech-models-root <speech-models-root> --judge-models-root <judge-models-root> --out <outside-repository-output>
.\.venv\Scripts\python.exe benchmarks/speech_memory/combined.py run --quick --mode single --speech-models-root <speech-models-root> --judge-models-root <judge-models-root> --out <outside-repository-output> --affinity 8 --judge-threads 4
```
