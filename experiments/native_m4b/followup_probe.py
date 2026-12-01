"""AB2 focused generated edge-word, mono, rich transport and write-failure evidence."""
import argparse
import array
import json
import math
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from mutagen.mp4 import MP4

from extended_probe import (BLOCK_FRAMES, PCMFormat, benchmark, censor_blocks, decoder_blocks, ff,
                            fixture, metrics, packet_tuples, probe, raw_decode)
from faad_probe import independent_decode
from integrated_probe import restore_native
from metadata_safety_probe import cover_hashes, meta_probe, sha, tag_signature
from native_selective_probe import splice
from profile_probe import qualify
from representative_probe import encode
from resource_probe import required_peaks


def edge_words(root):
    root.mkdir()
    def speech(text):
        samples = array.array('f', ff('-f', 'lavfi', '-i', f'flite=text={text}:voice=kal',
                                      '-ar', 48000, '-ac', 1, '-c:a', 'pcm_f32le', '-f', 'f32le', '-'))
        nonzero = [i for i, value in enumerate(samples) if value != 0]
        if not nonzero:
            raise ValueError('empty generated word')
        start, end = nonzero[0], nonzero[-1]+1
        print('SPEECH_SUPPORT', text, len(samples), start, end)
        return samples[start:end]
    first, last, middle = speech('harsh'), speech('bad'), speech('keep this part')
    frames = 384000
    pcm = array.array('f', [0.]) * (frames*2)
    for start, clip in [(0, first), (frames-len(last), last), (3*48000, middle)]:
        if start < 0 or start+len(clip) > frames:
            raise ValueError('generated clip outside fixture')
        for i, sample in enumerate(clip):
            pcm[2*(start+i)] = sample*.7
            pcm[2*(start+i)+1] = sample*.6
    # Whole isolated waveform support, not human-verified phonetic boundaries.
    ranges = [(0., len(first)/48000), ((frames-len(last))/48000, 8.)]
    source = root/'source.m4b'
    raw_path = root/'edited.raw'
    raw_path.write_bytes(pcm.tobytes())
    encode(raw_path, source)
    qualify(source)
    original = sha(source)
    raw, reference = raw_decode(source), independent_decode(source)
    info = PCMFormat(48000, 2, 'f32', frames, 3)
    for margin, fade in [(0., 0.), (.08, .01)]:
        blocks = (raw[i:i+BLOCK_FRAMES*8] for i in range(0,len(raw),BLOCK_FRAMES*8))
        edited = b''.join(censor_blocks(info, blocks, ranges, before=margin, after=margin, fade=fade))
        a = math.ceil((ranges[0][1]+margin)*48000)*8
        b = math.floor((ranges[1][0]-margin)*48000)*8
        if raw[a:b] != edited[a:b]:
            raise ValueError('outside padded edge-word PCM changed')
        raw_path.write_bytes(edited)
        full = root/f'full-{margin}.m4b'
        encode(raw_path, full)
        selective = root/f'selective-{margin}.m4b'
        selected = splice(source, full, selective, ranges, margin, 2)
        for name, output in [('full', full), ('selective', selective)]:
            qualify(output)
            decoded, faad = raw_decode(output), independent_decode(output)
            if sha(source) != original:
                raise ValueError('source changed')
            print('EDGE_WORDS', json.dumps({'margin': margin, 'fade': fade, 'mode': name,
                  'ranges': ranges, 'selected': len(selected) if name == 'selective' else 376,
                  'ffmpeg_peaks': [metrics(raw, decoded, [r])['requested_peak'] for r in ranges],
                  'faad_peaks': [metrics(reference, faad, [r])['requested_peak'] for r in ranges],
                  'source_unchanged': sha(source) == original, 'output_sha256': sha(output)}))


def rich_source(root, base, seconds, rate, channels):
    audio = root/'audio.m4b'
    ff('-f', 'lavfi', '-i', f'sine=frequency=523:sample_rate={rate}:duration={seconds}',
       '-ac', channels, '-c:a', 'aac', '-b:a', '64k' if channels == 1 else '128k',
       '-threads', 1, '-f', 'mp4', audio)
    chapters = root/'chapters.txt'
    end = round(seconds*1000)
    chapters.write_text(f';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND={end//2}\ntitle=Opening harsh\n[CHAPTER]\nTIMEBASE=1/1000\nSTART={end//2}\nEND={end}\ntitle=Closing\n', encoding='utf-8')
    plain = root/'plain.m4b'
    ff('-i', audio, '-i', base, '-f', 'ffmetadata', '-i', chapters, '-map', '0:a', '-map', '1:v',
       '-map_metadata', 1, '-map_chapters', 2, '-c', 'copy', '-f', 'mp4', plain)
    source = root/'source.m4b'
    restore_native(base, plain, source, False)
    qualify(source)
    return source


def remux_restore(source, edited, root):
    plain = root/'plain-edited.m4b'
    ff('-i', edited, '-i', source, '-map', '0:a', '-map', '1:v', '-map_metadata', 1,
       '-map_chapters', 1, '-c', 'copy', '-f', 'mp4', plain)
    output = root/'native.m4b'
    restore_native(source, plain, output, False)
    if (tag_signature(MP4(source).tags) != tag_signature(MP4(output).tags)
            or cover_hashes(source) != cover_hashes(output)
            or probe(source, '-show_chapters')['chapters'] != probe(output, '-show_chapters')['chapters']
            or packet_tuples(edited) != packet_tuples(output)
            or qualify(source) != qualify(output)):
        raise ValueError('integrated preservation failed')
    return output


def chapter_seek(path, profile):
    # Compare a native seek with the same sequential decoded presentation window.
    # This is FFmpeg CLI evidence, not actual player navigation or listening.
    rate, channels = profile['rate'], profile['channels']
    info = PCMFormat(rate, channels, 'f32', profile['raw_frames'], 4 if channels == 1 else 3)
    chapter = probe(path, '-show_chapters')['chapters'][1]
    seconds = float(chapter['start_time'])
    start, count = math.ceil(seconds*rate), rate//4
    width = info.frame_bytes
    expected = bytearray()
    offset = 0
    for block in decoder_blocks(path, info):
        end = offset+len(block)//width
        lo, hi = max(offset, start), min(end, start+count)
        if lo < hi:
            expected.extend(block[(lo-offset)*width:(hi-offset)*width])
        offset = end
    seek = ff('-ss', seconds, '-i', path, '-map', '0:a:0', '-t', .25,
              '-c:a', 'pcm_f32le', '-f', 'f32le', '-')
    if len(expected) != count*width or len(seek) != count*width:
        raise ValueError('chapter seek window frame count mismatch')
    a, b = array.array('f', expected), array.array('f', seek)
    return {'seconds': seconds, 'frames': count, 'max_error': max(abs(x-y) for x,y in zip(a,b))}


def mono(root, base):
    root.mkdir()
    source = rich_source(root, base, 7.31, 44100, 1)
    original = sha(source)
    profile = qualify(source)
    info = PCMFormat(44100, 1, 'f32', profile['presentation_frames'], 4)
    raw = raw_decode(source)[:info.frames*4]
    ranges = [(2.1,2.4), (6.9,7.1)]
    blocks = (raw[i:i+BLOCK_FRAMES*4] for i in range(0,len(raw),BLOCK_FRAMES*4))
    edited = b''.join(censor_blocks(info, blocks, ranges, before=.08, after=.08, fade=.01))
    if any(raw[i*4:i*4+4] != edited[i*4:i*4+4] for i in range(info.frames)
           if not any(math.floor((lo-.08)*info.rate) <= i < math.ceil((hi+.08)*info.rate)
                      for lo,hi in ranges)):
        raise ValueError('outside padded mono PCM changed')
    raw_path = root/'edited.raw'
    raw_path.write_bytes(edited)
    encoded = root/'encoded.m4b'
    ff('-f', 'f32le', '-ar', 44100, '-ac', 1, '-i', raw_path, '-c:a', 'aac',
       '-b:a', '64k', '-threads', 1, '-f', 'mp4', encoded)
    output = remux_restore(source, encoded, root)
    decoded = array.array('f', raw_decode(output)[:info.frames*4])
    peaks = [max(map(abs, decoded[math.floor(lo*44100):math.ceil(hi*44100)])) for lo,hi in ranges]
    if sha(source) != original:
        raise ValueError('source changed')
    print('RICH_MONO', json.dumps({'profile': profile, 'required_peaks': peaks,
          'source_seek': chapter_seek(source, profile), 'output_seek': chapter_seek(output, profile),
          'source_unchanged': sha(source) == original, 'output_sha256': sha(output)}))


def rich_transports(root, base):
    root.mkdir()
    source = rich_source(root, base, 120, 48000, 2)
    original = sha(source)
    hashes = []
    for mode in ('temporary', 'streaming'):
        work = root/mode
        work.mkdir()
        start = time.monotonic()
        benchmark(source, work, mode, 120, margin=.08, fade=.01)
        output = remux_restore(source, work/f'{mode}.m4b', work)
        elapsed = time.monotonic()-start
        digest = sha(output)
        hashes.append(digest)
        if sha(source) != original:
            raise ValueError('source changed')
        print('RICH_TRANSPORT', json.dumps({'mode': mode, 'elapsed_with_validation': elapsed,
              'output_seek': chapter_seek(output, qualify(output)),
              'required_peaks': required_peaks(output, 120), 'source_unchanged': sha(source) == original,
              'output_sha256': digest, 'output_bytes': output.stat().st_size}))
    if hashes[0] != hashes[1]:
        raise ValueError('rich transport outputs differ')


def write_failure(root):
    # POSIX process-local file-size limit: real native write failure, not ENOSPC.
    import resource
    root.mkdir()
    source = root/'source.m4b'
    fixture(source, 8)
    original = sha(source)
    real = subprocess.Popen
    children = []
    def cap():
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (65536, 65536))
    def launch(command, *args, **kwargs):
        if command[0] == 'ffmpeg' and '-i' in command and command[command.index('-i')+1] == '-':
            kwargs['preexec_fn'] = cap
        child = real(command, *args, **kwargs)
        children.append(child)
        return child
    for mode in ('temporary', 'streaming'):
        work = root/mode
        work.mkdir()
        with patch('extended_probe.subprocess.Popen', side_effect=launch):
            try:
                benchmark(source, work, mode, 8, margin=.08, fade=.01)
            except (OSError, RuntimeError) as error:
                print('NATIVE_WRITE_FAILURE', mode, type(error).__name__, str(error))
            else:
                raise ValueError('native write failure not refused')
        if not children or any(child.poll() is None for child in children):
            raise ValueError('write failure left native child alive')
        print('WRITE_FAILURE_EXIT_CODES', mode, [child.returncode for child in children])
        children.clear()
        if list(work.iterdir()) or sha(source) != original:
            raise ValueError('write failure left output/scratch or altered source')
    print('WRITE_FAILURE_CLEANUP', original)


def main(root):
    base = root/'base'
    base.mkdir()
    fixture_path = meta_probe(base)
    edge_words(root/'edges')
    mono(root/'mono', fixture_path)
    rich_transports(root/'rich', fixture_path)
    # The fault injection is POSIX-specific, unlike the generated media itself.
    import os
    if os.name == 'posix':
        write_failure(root/'failure')
    else:
        print('NATIVE_WRITE_FAILURE untested: POSIX file-size limit unavailable')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--keep', type=Path, help='fresh owned local directory for listening and navigation')
    args = parser.parse_args()
    if args.keep:
        args.keep.mkdir()
        main(args.keep)
    else:
        with tempfile.TemporaryDirectory(prefix='ab2-followup-') as directory:
            main(Path(directory))
