"""Sample actual process-tree RSS and cancellation for both existing PCM transports."""
import array
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil  # Optional installed diagnostic, not a runtime dependency.

from extended_probe import fixture, decoder_blocks, PCMFormat
from metadata_safety_probe import sha
from profile_probe import qualify

SECONDS = 120


def required_peaks(output, seconds):
    """Measure each required range on bounded decoded blocks; no quality threshold."""
    info = PCMFormat(48000, 2, 'f32', seconds*48000, 3)
    spans = [(math.floor((i+.1)*info.rate), math.ceil((i+.4)*info.rate))
             for i in range(2, seconds-1, 10)]
    peaks = [0.] * len(spans)
    offset = 0
    for block in decoder_blocks(output, info):
        samples = array.array('f', block)
        if len(samples) % 2:
            raise ValueError('partial decoded frame')
        end = offset + len(samples)//2
        for i, (lo, hi) in enumerate(spans):
            a, b = max(lo, offset), min(hi, end)
            if a < b:
                values = samples[(a-offset)*2:(b-offset)*2]
                if not all(math.isfinite(x) for x in values):
                    raise ValueError('nonfinite decoded sample')
                peaks[i] = max(peaks[i], max(map(abs, values)))
        offset = end
    if offset != info.frames:
        raise ValueError('decoded presentation frame count mismatch')
    return peaks


def observe(source, root, mode, interrupt, *, stall_encoder=False):
    root.mkdir()
    log = root / 'process.log'
    script = Path(__file__).with_name('extended_probe.py')
    command = [sys.executable, str(script), mode, str(source), str(root), str(SECONDS), '--trial-80-10']
    started = time.monotonic()
    peak = peak_children = 0
    children_seen = {}
    requested_at = None
    stalled_at = None
    observed_pipe_wait = False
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
                if stall_encoder and stalled_at is None:
                    for process in processes[1:]:
                        try:
                            args = process.cmdline()
                            if process.name() == 'ffmpeg' and '-i' in args and args[args.index('-i')+1] == '-':
                                process.suspend()
                                stalled_at = time.monotonic()
                                break
                        except psutil.NoSuchProcess:
                            pass
                if stalled_at is not None and sys.platform.startswith('linux'):
                    try:
                        observed_pipe_wait |= 'pipe_write' in Path(f'/proc/{child.pid}/wchan').read_text()
                    except OSError:
                        pass
                ready = (stalled_at is not None and time.monotonic()-stalled_at >= .5
                         if stall_encoder else native_count >= (2 if mode == 'streaming' else 1))
                if interrupt and requested_at is None and ready:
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
              'scratch_remaining': scratch, 'output_exists': output.exists(),
              'encoder_suspended': stalled_at is not None, 'observed_linux_pipe_write_wait': observed_pipe_wait}
    if requested_at is not None:
        result['interrupt_to_exit_seconds'] = time.monotonic() - requested_at
    if output.exists():
        result['output_sha256'] = sha(output)
        result['profile'] = qualify(output)
        result['required_peaks'] = required_peaks(output, SECONDS)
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
    observe(source, root / 'streaming-stalled-encoder', 'streaming', True, stall_encoder=True)
    observe(source, root / 'temporary-stalled-encoder', 'temporary', True, stall_encoder=True)
    if sha(source) != original:
        raise RuntimeError('original changed')
    print('RESOURCE_SOURCE_UNCHANGED', original, flush=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-resource-') as directory:
        main(Path(directory))
