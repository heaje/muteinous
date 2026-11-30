"""Generated speech/noise/transient comparisons, no ASR or listening claims."""
import array
import json
import math
import random
import tempfile
from pathlib import Path

from extended_probe import BLOCK_FRAMES, PCMFormat, censor_blocks, ff, metrics, raw_decode
from faad_probe import independent_decode
from metadata_safety_probe import sha
from native_selective_probe import splice
from profile_probe import qualify


def encode(raw_path, output):
    ff('-f', 'f32le', '-ar', 48000, '-ac', 2, '-i', raw_path, '-c:a', 'aac',
       '-b:a', '128k', '-threads', '1', '-f', 'mp4', output)


def generated(root):
    # Exact insertion intervals, not inferred word alignment. Each speech clip
    # includes the voice generator's leading/trailing silence.
    rng = random.Random(1907)
    samples = array.array('f', (rng.uniform(-.035, .035) for _ in range(384000 * 2)))
    ranges = [(0., .015), (7.985, 8.)]  # Noise/transient edge stress, not speech.
    for start, text, censor in [(0.3, 'the first part', False), (2., 'harsh', True),
                                (3.4, 'keep this part', False), (5., 'bad', True),
                                (6.2, 'the ending', False)]:
        speech = array.array('f', ff('-f', 'lavfi', '-i', f'flite=text={text}:voice=kal',
                                     '-ar', 48000, '-ac', 1, '-c:a', 'pcm_f32le', '-f', 'f32le', '-'))
        offset = round(start * 48000)
        if offset + len(speech) > 384000:
            raise ValueError('generated speech exceeds fixture')
        for i, value in enumerate(speech):
            samples[(offset+i)*2] += value * .7
            samples[(offset+i)*2+1] += value * .6
        if censor:
            ranges.append((offset / 48000, (offset + len(speech)) / 48000))
    for frame in (0, 479, 96001, 239999, 383998):
        samples[frame*2] += .5
        samples[frame*2+1] -= .5
    path = root / 'generated.raw'
    path.write_bytes(samples.tobytes())
    source = root / 'source.m4b'
    encode(path, source)
    return source, sorted(ranges)


def main(root):
    source, ranges = generated(root)
    original_hash = sha(source)
    qualify(source)
    raw = raw_decode(source)
    independent = independent_decode(source)
    info = PCMFormat(48000, 2, 'f32', 384000, 3)
    raw_path = root / 'edited.raw'
    raw_path.write_bytes(raw)
    identity = root / 'identity.m4b'
    encode(raw_path, identity)
    print('REPRESENTATIVE_SOURCE', original_hash, json.dumps(ranges))
    print('IDENTITY', json.dumps(metrics(raw, raw_decode(identity), [])))
    for margin, fade in [(0., 0.), (.08, .01)]:
        padded = [(max(0., lo-margin), min(8., hi+margin)) for lo, hi in ranges]
        blocks = (raw[i:i+BLOCK_FRAMES*8] for i in range(0,len(raw),BLOCK_FRAMES*8))
        edited = b''.join(censor_blocks(info, blocks, ranges, before=margin, after=margin, fade=fade))
        frame_ranges = [(math.floor(lo*48000), math.ceil(hi*48000)) for lo, hi in padded]
        if any(raw[i*8:i*8+8] != edited[i*8:i*8+8] for i in range(384000)
               if not any(lo <= i < hi for lo, hi in frame_ranges)):
            raise ValueError('pre-encode change outside padded frames')
        raw_path.write_bytes(edited)
        full = root / f'full-{margin}.m4b'
        encode(raw_path, full)
        selective = root / f'selective-{margin}.m4b'
        selected = splice(source, full, selective, ranges, margin, 2)
        for name, output in [('full', full), ('selective', selective)]:
            qualify(output)
            decoded, faad = raw_decode(output), independent_decode(output)
            print('REPRESENTATIVE', margin, name, json.dumps({
                'selected': len(selected) if name == 'selective' else 376,
                'ffmpeg_required_peaks': [metrics(raw, decoded, [span])['requested_peak'] for span in ranges],
                'faad_required_peaks': [metrics(independent, faad, [span])['requested_peak'] for span in ranges],
                'ffmpeg_outside': metrics(raw, decoded, padded),
                'faad_outside': metrics(independent, faad, padded),
                'source_unchanged': sha(source) == original_hash, 'output_sha256': sha(output)}))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-representative-') as directory:
        main(Path(directory))
