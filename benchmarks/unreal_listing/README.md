# Unreal archive listing benchmark

Run `.venv\Scripts\python.exe benchmarks/unreal_listing/benchmark.py` from the repository root; pass `--count` to change the number of synthetic entries (default 100,000). It reports the median of three timings for `minimum_temporary` on each raw archive and `sounds` listing on a fingerprint-verified slice. It measures per-entry CPU cost on small synthetic files, not disk reading or whole-file fingerprinting. All archives are synthetic and created in a temporary directory.

To use the source from another checkout instead of this checkout's source, set `PYTHONPATH` before running the script. In PowerShell:

```powershell
$env:PYTHONPATH = 'C:/path/to/other/tree/src'
.\.venv\Scripts\python.exe benchmarks/unreal_listing/benchmark.py
```

The benchmark appends this checkout's root only to make `tests.support` importable; the `PYTHONPATH` source entry stays ahead of it.
