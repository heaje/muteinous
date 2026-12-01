"""AB2 synthetic selective reconstruction and bounded processing probes."""
import array
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, censor_blocks
from muteinous.core.audio.wav import WaveStorage

RATE = 48000
CHANNELS = 2
FRAME = 1024
SPARSE = [(2.1, 2.4)]
DISTRIBUTED = [(1.1, 1.3), (3.7, 4.2), (6.1, 6.3)]


def ff(*args):
    command = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-n', *map(str, args)]
    print('COMMAND', json.dumps(command), flush=True)
    output = Path(args[-1]) if str(args[-1]) != '-' else None
    if output is not None and (output.exists() or output.is_symlink()):
        raise FileExistsError(output)
    try:
        result = subprocess.check_output(command)
        if output is not None and (not output.is_file() or output.stat().st_size == 0):
            raise RuntimeError('native command produced no output')
        return result
    except BaseException:
        if output is not None:
            output.unlink(missing_ok=True)
        raise


def probe(path, *args):
    command = ['ffprobe', '-v', 'error', *args, '-of', 'json', str(path)]
    print('COMMAND', json.dumps(command), flush=True)
    return json.loads(subprocess.check_output(command))


def discard_padding(packet):
    return sum(int(item.get('discard_padding', 0))
               for item in packet.get('side_data_list', [])
               if item.get('side_data_type') == 'Skip Samples')


def chapter_records(path):
    chapters = probe(path, '-show_chapters')['chapters']
    return [{'id': chapter['id'],
             'start': str(Fraction(chapter['start']) * Fraction(chapter['time_base'])),
             'end': str(Fraction(chapter['end']) * Fraction(chapter['time_base'])),
             'start_time': chapter['start_time'],
             'tags': chapter['tags']} for chapter in chapters]


def packet_tuples(path, selector='a:0'):
    return [(p['pts'], p['duration'], p['data_hash'], p.get('side_data_list')) for p in probe(path, '-select_streams', selector, '-show_packets', '-show_data_hash', 'sha256')['packets']]


def audio_stream(path):
    return probe(path, '-select_streams', 'a:0', '-show_streams', '-show_data_hash', 'sha256')['streams'][0]


def fixture(path, seconds):
    ff('-f', 'lavfi', '-i', f'aevalsrc=0.35*sin(2*PI*440*t)+0.1*sin(2*PI*997*t)|0.3*sin(2*PI*660*t):s=48000:d={seconds}', '-c:a', 'aac', '-b:a', '128k', '-threads', '1', '-f', 'mp4', path)


def raw_decode(path):
    return ff('-i', path, '-map', '0:a:0', '-c:a', 'pcm_f32le', '-f', 'f32le', '-')


def adts_packets(data):
    packets = []
    while data:
        if len(data) < 7 or data[0] != 0xff or data[1] != 0xf1 or data[6] & 3:
            raise ValueError('unsupported synthetic ADTS header')
        size = ((data[3] & 3) << 11) | (data[4] << 3) | (data[5] >> 5)
        if not 7 < size <= len(data):
            raise ValueError('invalid ADTS frame size')
        packets.append(data[:size])
        data = data[size:]
    return packets


def adts_config(packet):
    return ((packet[2] >> 6), (packet[2] >> 2) & 15, ((packet[2] & 1) << 2) | (packet[3] >> 6))


def metrics(source, edited, ranges):
    a, b = array.array('f', source), array.array('f', edited)
    if len(a) != len(b):
        raise ValueError('decoded frame count changed')
    signal = error = peak = maximum = 0.0
    for i, (x, y) in enumerate(zip(a, b)):
        t = i // CHANNELS / RATE
        if any(lo <= t < hi for lo, hi in ranges):
            peak = max(peak, abs(y))
        else:
            signal += x*x
            error += (x-y)**2
            maximum = max(maximum, abs(x-y))
    return {'frames': len(b)//CHANNELS, 'requested_peak': peak, 'outside_snr_db': 10*math.log10(signal/error) if error else None, 'outside_max_error': maximum}


def remux(adts, original, output):
    # Fixed synthetic AAC-LC profile: one 1024-sample priming packet.
    ff('-itsoffset', '-0.021333333', '-i', adts, '-i', original, '-map', '0:a', '-map', '1:v?', '-map_metadata', '1', '-map_chapters', '1', '-c', 'copy', '-use_editlist', '1', '-avoid_negative_ts', 'disabled', '-f', 'mp4', output)


def selective(root):
    source = root/'source.m4b'
    fixture(source, 8)
    raw = raw_decode(source)
    info = PCMFormat(RATE, CHANNELS, 'f32', len(raw)//8, 3)
    original = adts_packets(ff('-i', source, '-map', '0:a', '-c', 'copy', '-f', 'adts', '-'))
    original_tuples = packet_tuples(source)
    if len(original) != len(original_tuples) or len(original) != info.frames//FRAME + 1:
        raise ValueError('unexpected packet timeline')
    identity = root/'identity.aac'
    identity.write_bytes(b''.join(original))
    control = root/'identity.m4b'
    remux(identity, source, control)
    print('IDENTITY', json.dumps({'packets_equal': original_tuples == packet_tuples(control), 'pcm_equal': raw == raw_decode(control), 'source_config': audio_stream(source)['extradata_hash'], 'remux_config': audio_stream(control)['extradata_hash']}))
    for label, ranges in [('sparse', SPARSE), ('distributed', DISTRIBUTED)]:
        # Only encode local PCM windows with four context frames before/after.
        replacement = original.copy()
        selected = set()
        for lo, hi in ranges:
            first = math.floor(lo*RATE/FRAME)
            end = math.ceil(hi*RATE/FRAME)
            start = max(0, first-4)*FRAME
            stop = min(info.frames, (end+4)*FRAME)
            local = PCMFormat(RATE, CHANNELS, 'f32', stop-start, 3)
            block = raw[start*8:stop*8]
            blocks = (block[i:i+BLOCK_FRAMES*8] for i in range(0, len(block), BLOCK_FRAMES*8))
            edited = b''.join(censor_blocks(local, blocks, [(lo-start/RATE, hi-start/RATE)]))
            path = root/'window.raw'
            path.write_bytes(edited)
            encoded = adts_packets(ff('-f', 'f32le', '-ar', RATE, '-ac', CHANNELS, '-i', path, '-c:a', 'aac', '-b:a', '128k', '-threads', '1', '-f', 'adts', '-'))
            for frame in range(first, end):
                index = frame+1
                candidate = encoded[index-start//FRAME]
                if adts_config(candidate) != adts_config(original[index]):
                    raise ValueError('ADTS configuration mismatch')
                replacement[index] = candidate
                selected.add(index)
        path = root/f'{label}.aac'
        path.write_bytes(b''.join(replacement))
        output = root/f'{label}.m4b'
        remux(path, source, output)
        result = packet_tuples(output)
        if len(result) != len(original_tuples):
            raise ValueError('packet count changed')
        print('SELECTIVE', label, json.dumps({'replaced_packets': len(selected), 'total_packets': len(result), 'unselected_tuples_equal': all(a == b for i,(a,b) in enumerate(zip(original_tuples,result)) if i not in selected), 'all_pts_duration_equal': all(a[:2] == b[:2] for a,b in zip(original_tuples,result)), 'metrics': metrics(raw, raw_decode(output), ranges), 'configuration_equal': audio_stream(source)['extradata_hash'] == audio_stream(output)['extradata_hash']}))


def decoder_blocks(path, info):
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(path), '-map', '0:a:0', '-c:a', 'pcm_f32le', '-f', 'f32le', '-']
    print('COMMAND', json.dumps(cmd), flush=True)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            while block := proc.stdout.read(BLOCK_FRAMES*info.frame_bytes):
                yield block
            if proc.wait():
                raise RuntimeError('decode failed')
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def encode_blocks(blocks, path, info):
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-n', '-f', 'f32le', '-ar', str(info.rate), '-ac', str(info.channels), '-i', '-', '-c:a', 'aac', '-b:a', '128k', '-threads', '1', '-f', 'mp4', str(path)]
    print('COMMAND', json.dumps(cmd), flush=True)
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    try:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            try:
                for block in blocks:
                    proc.stdin.write(block)
                proc.stdin.close()
                if proc.wait():
                    raise RuntimeError('encode failed')
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError('native encoder produced no output')
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def benchmark(source, root, mode, seconds, *, margin=0, fade=0):
    info = PCMFormat(RATE, CHANNELS, 'f32', seconds*RATE, 3)
    ranges = [(i+0.1, i+0.4) for i in range(2, seconds-1, 10)]
    start = time.monotonic()
    output = root/f'{mode}.m4b'
    if mode == 'temporary':
        storage = WaveStorage()
        original, edited = root/'source.wav', root/'edited.wav'
        if any(p.exists() or p.is_symlink() for p in (original, edited, output)):
            raise FileExistsError('expected fresh owned benchmark destinations')
        blocks = decoder_blocks(source, info)
        try:
            storage.write(original, info, blocks)
            with storage.open(original) as reader:
                storage.write(edited, info, censor_blocks(info, reader.blocks(), ranges, before=margin, after=margin, fade=fade))
            with storage.open(edited) as reader:
                encode_blocks(reader.blocks(), output, info)
            scratch = original.stat().st_size + edited.stat().st_size
        finally:
            blocks.close()
            original.unlink(missing_ok=True)
            edited.unlink(missing_ok=True)
    elif mode == 'streaming':
        blocks = decoder_blocks(source, info)
        try:
            encode_blocks(censor_blocks(info, blocks, ranges, before=margin, after=margin, fade=fade), output, info)
        finally:
            blocks.close()
        scratch = 0
    else:
        raise ValueError(mode)
    elapsed = time.monotonic()-start
    with output.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    print('BENCHMARK', json.dumps({'mode': mode, 'seconds': seconds, 'margin': margin, 'fade': fade, 'elapsed': elapsed, 'speed': seconds/elapsed, 'scratch_bytes': scratch, 'output_bytes': output.stat().st_size, 'sha256': digest}))


if __name__ == '__main__':
    if sys.argv[1:] == ['selective']:
        with tempfile.TemporaryDirectory(prefix='ab2-selective-') as d:
            selective(Path(d))
    elif sys.argv[1] == 'fixture':
        fixture(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        settings = {'margin': .08, 'fade': .01} if sys.argv[5:] == ['--trial-80-10'] else {}
        if sys.argv[5:] and not settings:
            raise ValueError('unknown trial settings')
        benchmark(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[1], int(sys.argv[4]), **settings)
