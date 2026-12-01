"""Measure generated rich-container transport and restoration separately, not production limits."""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil  # Already used by the optional resource diagnostic.

from extended_probe import benchmark
from followup_probe import remux_restore, rich_source
from metadata_safety_probe import meta_probe, sha
from profile_probe import qualify
from resource_probe import required_peaks

SECONDS = 600


def measure(source, work, mode, stage):
    command = [sys.executable, str(Path(__file__).resolve()), '--worker',
               str(source), str(work), mode, stage]
    peak_rss = peak_native = peak_bytes = 0
    start = time.monotonic()
    with subprocess.Popen(command) as child:
        parent = psutil.Process(child.pid)
        while child.poll() is None:
            rss = native = 0
            try:
                processes = [parent, *parent.children(recursive=True)]
                for process in processes:
                    try:
                        rss += process.memory_info().rss
                        native += process.name() in ('ffmpeg', 'ffprobe')
                    except psutil.NoSuchProcess:
                        pass
            except psutil.NoSuchProcess:
                pass
            peak_rss = max(peak_rss, rss)
            peak_native = max(peak_native, native)
            sizes = []
            for path in work.iterdir():
                try:
                    sizes.append(path.stat().st_size)
                except FileNotFoundError:
                    pass
            peak_bytes = max(peak_bytes, sum(sizes))
            time.sleep(.02)
        if child.returncode:
            raise RuntimeError(f'{mode} {stage} failed: {child.returncode}')
    retained = {path.name: path.stat().st_size for path in work.iterdir()}
    print('RICH_RESOURCE', json.dumps({'mode': mode, 'stage': stage,
          'elapsed_seconds': time.monotonic()-start, 'sampled_sum_rss_bytes': peak_rss,
          'observed_native_processes': peak_native, 'sampled_work_bytes': max(peak_bytes, sum(retained.values())),
          'retained_bytes': retained}), flush=True)


def main(root):
    base = root/'base'
    base.mkdir()
    rich = root/'rich'
    rich.mkdir()
    source = rich_source(rich, meta_probe(base), SECONDS, 48000, 2)
    original = sha(source)
    hashes = []
    for mode in ('temporary', 'streaming'):
        work = root/mode
        work.mkdir()
        measure(source, work, mode, 'transport')
        measure(source, work, mode, 'restore')
        output = work/'native.m4b'
        hashes.append(sha(output))
        print('RICH_VALIDATED', json.dumps({'mode': mode, 'profile': qualify(output),
              'required_peaks': required_peaks(output, SECONDS), 'sha256': hashes[-1],
              'source_unchanged': sha(source) == original}), flush=True)
        if sha(source) != original or list(work.glob('*.wav')):
            raise ValueError('source changed or temporary PCM retained')
    if hashes[0] != hashes[1]:
        raise ValueError('rich transport outputs differ')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--worker']:
        source, work = map(Path, sys.argv[2:4])
        mode, stage = sys.argv[4:6]
        if stage == 'transport':
            benchmark(source, work, mode, SECONDS, margin=.08, fade=.01)
        elif stage == 'restore':
            remux_restore(source, work/f'{mode}.m4b', work)
        else:
            raise ValueError('unknown stage')
    else:
        with tempfile.TemporaryDirectory(prefix='ab2-rich-resource-') as directory:
            main(Path(directory))
