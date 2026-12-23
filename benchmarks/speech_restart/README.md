# Real speech persistence/restart experiment (#159)

Research-only verification of the installed WAV scanning and speech-persistence
composition. The harness uses the project's real Steam/Epic discovery, scan job,
`InstallationPersistence`, `ResultStore`, `ModelStore`, and CPU speech pipeline.
It does not modify installation files, copy model files, or retain clip names,
paths, IDs, transcripts, or raw assessment data in its aggregate output.

On the authorized Windows machine, run from the repository root:

```powershell
.venv\Scripts\python.exe benchmarks\speech_restart\verify_restart_reuse.py
```

Each independent phase runs in a separate process with a hard timeout (20 minutes
by default; lower it for a bounded diagnostic run with
`--phase-timeout-seconds 180`). Child stdin is closed and stdout/stderr are
redirected to private per-phase logs, never inherited as a pipe. Timeout kills
the Windows process tree and reports the phase plus its last fixed progress
marker. A private periodic Python traceback is also written to that phase log
for diagnosis; it is not included in aggregate evidence.

The scan is restricted to at most ten shortest fully-decodable WAVs under
voice-like directory names. Process A publishes scan and speech bundles; process
B reopens them with the same original identity and configuration, rescans and
rechecks source content, and measures direct recognizer/aligner invocation
counts. Every phase must produce valid recognized words in at least one clip.
The complete source-fingerprint mappings must match across the current scan,
persisted/reopened scan and speech results; the maps are included in digests,
but raw mapping contents are never emitted. Process C independently rescans
and reanalyzes in a fresh store.
Outputs go to the private disposable #159 root outside the repository.

Equality only establishes equality of the persisted result and this independent
run. It does not establish recognition accuracy, timing accuracy, atomic source
snapshot behavior, or power-loss durability. See [retained evidence](../../docs/verification-evidence.md#issue-159).

## Manual tests

The harness's pytest tests live beside the tool in
`test_speech_restart_harness.py`. Neither `task test` nor any CI job collects
them; run them manually from the repository root:

```powershell
.venv\Scripts\python.exe -m pytest benchmarks\speech_restart\test_speech_restart_harness.py
```
