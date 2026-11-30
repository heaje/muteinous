"""Sample actual process-tree RSS and cancellation for both existing PCM transports."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil  # Optional installed diagnostic, not a runtime dependency.

from extended_probe import fixture
from metadata_safety_probe import sha
from profile_probe import qualify

SECONDS = 120


def observe(source, root, mode, interrupt):
    root.mkdir()
    log = root / 'process.log'
    script = Path(__file__).with_name('extended_probe.py')
    command = [sys.executable, str(script), mode, str(source), str(root), str(SECONDS)]
    started = time.monotonic()
    peak = peak_children = 0
    children_seen = {}
    requested_at = None
    with log.open('w') as stream:
        child = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT)
        parent = psutil.Process(child.pid)
        try:
            while child.poll() is None:
                try:
                    processes = [parent, *parent.children(recursive=True)]
                except psutil.NoSuchProcess:
                    break
                rss = 0
                native_count = 0
                for process in processes:
                    try:
                        rss += process.memory_info().rss
                        if process.pid != parent.pid:
                            children_seen[process.pid] = process
                            if process.name() == 'ffmpeg':
                                native_count += 1
                    except psutil.NoSuchProcess:
                        pass
                peak = max(peak, rss)
                peak_children = max(peak_children, native_count)
                if interrupt and requested_at is None and native_count >= (2 if mode == 'streaming' else 1):
                    requested_at = time.monotonic()
                    # Only the Python owner receives SIGINT; it must stop its native children.
                    child.send_signal(signal.SIGINT)
                if time.monotonic() - started > 90:
                    raise RuntimeError('experiment exceeded 90 second diagnostic timeout')
                time.sleep(.02)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait()
            # Detect orphaned processes before emergency cleanup of our own children.
            alive = [p for p in children_seen.values() if p.is_running() and p.status() != psutil.STATUS_ZOMBIE]
            for process in alive:
                process.kill()
    output = root / f'{mode}.m4b'
    scratch = sorted(p.name for p in root.glob('*.wav'))
    if interrupt:
        if requested_at is None or child.returncode == 0 or alive or scratch or output.exists():
            raise RuntimeError(f'cancellation did not cleanly refuse: {log.read_text()}')
    elif child.returncode or alive or scratch or not output.exists():
        raise RuntimeError(f'benchmark did not complete: {log.read_text()}')
    result = {'mode': mode, 'interrupted': interrupt, 'returncode': child.returncode,
              'elapsed': time.monotonic() - started, 'peak_sampled_sum_rss_bytes': peak,
              'peak_observed_native_children': peak_children, 'orphaned_children': len(alive),
              'scratch_remaining': scratch, 'output_exists': output.exists()}
    if requested_at is not None:
        result['interrupt_to_exit_seconds'] = time.monotonic() - requested_at
    if output.exists():
        result['output_sha256'] = sha(output)
        result['profile'] = qualify(output)
    print('RESOURCE', json.dumps(result), flush=True)
    return result


def main(root):
    if os.name != 'posix':
        raise RuntimeError('POSIX diagnostic only')
    source = root / 'long.m4b'
    fixture(source, SECONDS)
    original = sha(source)
    a = observe(source, root / 'temporary', 'temporary', False)
    b = observe(source, root / 'streaming', 'streaming', False)
    if a['output_sha256'] != b['output_sha256']:
        raise RuntimeError('transport outputs differ')
    observe(source, root / 'temporary-interrupt', 'temporary', True)
    observe(source, root / 'streaming-interrupt', 'streaming', True)
    if sha(source) != original:
        raise RuntimeError('original changed')
    print('RESOURCE_SOURCE_UNCHANGED', original, flush=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-resource-') as directory:
        main(Path(directory))
