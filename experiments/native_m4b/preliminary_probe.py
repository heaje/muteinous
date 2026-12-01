"""AB2 preliminary synthetic probe; not a supported M4B adapter."""
import array
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, censor_blocks
from muteinous.core.audio.wav import WaveStorage


def run(*args):
    print('COMMAND', json.dumps(args), flush=True)
    return subprocess.check_output(args)


def ff(*args):
    return run('ffmpeg', '-nostdin', '-v', 'error', '-n', *args)


def probe(path):
    return json.loads(run('ffprobe', '-v', 'error', '-show_streams', '-show_chapters', '-show_format', '-of', 'json', str(path)))


def packets(path, stream):
    data = json.loads(run('ffprobe', '-v', 'error', '-select_streams', stream, '-show_packets', '-show_data_hash', 'sha256', '-of', 'json', str(path)))
    return [(p['data_hash'], p.get('pts'), p.get('duration'), p.get('side_data_list')) for p in data['packets']]


def decode(path):
    return ff('-i', str(path), '-map', '0:a:0', '-c:a', 'pcm_f32le', '-f', 'f32le', '-')


def metadata(title, chapter):
    return f';FFMETADATA1\ntitle={title}\nartist=Author Name\ncopyright=Copyright 2026\ncomment=Unchanged — naïve text\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=4000\ntitle={chapter}\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=4000\nEND=8000\ntitle=Closing\n'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def compare(source, output, ranges, info):
    # Small synthetic fixture only: whole decoded buffers for measurement, not an audiobook editing path.
    a = array.array('f', source)
    b = array.array('f', output)
    if len(a) != len(b):
        return {'source_samples': len(a), 'output_samples': len(b)}
    signal = error = peak = 0.0
    for i, (x, y) in enumerate(zip(a, b)):
        t = i // info.channels / info.rate
        if any(start <= t < end for start, end in ranges):
            peak = max(peak, abs(y))
        else:
            signal += x*x
            error += (x-y)**2
    return {'decoded_frames': len(b)//info.channels, 'requested_peak': peak, 'outside_snr_db': 10*math.log10(signal/error) if error else None}


def main():
    with tempfile.TemporaryDirectory(prefix='ab2-preliminary-') as directory:
        d = Path(directory)
        src, cover, tags, edited_tags = (d / n for n in ('source.m4b', 'cover.png', 'tags.txt', 'edited.txt'))
        tags.write_text(metadata('Sample harsh title', 'Opening harsh'), encoding='utf-8')
        edited_tags.write_text(metadata('Sample ***** title', 'Opening *****'), encoding='utf-8')
        ff('-f', 'lavfi', '-i', 'color=c=blue:s=64x64', '-frames:v', '1', '-threads', '1', str(cover))
        ff('-f', 'lavfi', '-i', 'aevalsrc=0.35*sin(2*PI*440*t)+0.1*sin(2*PI*997*t)|0.3*sin(2*PI*660*t):s=48000:d=8', '-i', str(cover), '-f', 'ffmetadata', '-i', str(tags), '-map', '0:a', '-map', '1:v', '-map_metadata', '2', '-map_chapters', '2', '-c:a', 'aac', '-b:a', '128k', '-c:v', 'copy', '-disposition:v', 'attached_pic', '-f', 'mp4', str(src))
        original_hash = digest(src)
        original = probe(src)
        audio = packets(src, 'a:0')
        picture = packets(src, 'v:0')
        metadata_out = d/'metadata.m4b'
        ff('-i', str(src), '-f', 'ffmetadata', '-i', str(edited_tags), '-map', '0:a', '-map', '0:v', '-map_metadata', '1', '-map_chapters', '1', '-c', 'copy', '-f', 'mp4', str(metadata_out))
        out = probe(metadata_out)
        print('METADATA', json.dumps({'audio_packets': len(audio), 'audio_packet_timing_and_hashes_equal': audio == packets(metadata_out, 'a:0'), 'artwork_packets_equal': picture == packets(metadata_out, 'v:0'), 'source_tags': original['format']['tags'], 'output_tags': out['format']['tags'], 'source_chapters': original['chapters'], 'output_chapters': out['chapters']}, ensure_ascii=False))
        pcm = decode(src)
        info = PCMFormat(48000, 2, 'f32', len(pcm)//8, 3)
        storage = WaveStorage()
        scratch = d/'source.wav'
        blocks = (pcm[i:i+BLOCK_FRAMES*8] for i in range(0, len(pcm), BLOCK_FRAMES*8))
        storage.write(scratch, info, blocks)
        for label, ranges in [('sparse', [(2.1, 2.4)]), ('distributed', [(1.1, 1.3), (3.7, 4.2), (6.1, 6.3)])]:
            edited = d/f'{label}.wav'
            with storage.open(scratch) as reader:
                storage.write(edited, reader.info, censor_blocks(reader.info, reader.blocks(), ranges))
            with storage.open(edited) as reader:
                edited_pcm = b''.join(reader.blocks())
            outside_equal = True
            for frame in range(info.frames):
                if not any(math.floor(a*info.rate) <= frame < math.ceil(b*info.rate) for a,b in ranges):
                    p = frame*info.frame_bytes
                    outside_equal &= pcm[p:p+info.frame_bytes] == edited_pcm[p:p+info.frame_bytes]
            target = d/f'{label}.m4b'
            ff('-i', str(edited), '-i', str(src), '-map', '0:a', '-map', '1:v', '-map_metadata', '1', '-map_chapters', '1', '-c:a', 'aac', '-b:a', '128k', '-c:v', 'copy', '-f', 'mp4', str(target))
            native = probe(target)
            print('REENCODE', label, json.dumps({'preencode_outside_equal': outside_equal, 'preencode': compare(pcm, edited_pcm, ranges, info), 'postencode': compare(pcm, decode(target), ranges, info), 'chapters_equal': original['chapters'] == native['chapters'], 'artwork_equal': picture == packets(target, 'v:0'), 'source_bytes': src.stat().st_size, 'output_bytes': target.stat().st_size}))
        mono = d/'mono.m4b'
        ff('-f', 'lavfi', '-i', 'sine=frequency=523:sample_rate=44100:duration=7.31', '-c:a', 'aac', '-b:a', '64k', '-f', 'mp4', str(mono))
        stream = probe(mono)['streams'][0]
        print('MONO_DURATION', json.dumps({'presentation_frames': stream['duration_ts'], 'time_base': stream['time_base'], 'raw_decoded_frames': len(decode(mono))//4}))
        print('SOURCE_UNCHANGED', original_hash == digest(src))


if __name__ == '__main__':
    main()
