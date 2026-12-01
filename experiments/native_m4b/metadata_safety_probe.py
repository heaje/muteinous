"""Generated-only M4B metadata, timeline, refusal and cleanup evidence."""
import errno
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from extended_probe import (
    BLOCK_FRAMES,
    PCMFormat,
    WaveStorage,
    censor_blocks,
    chapter_records,
    decoder_blocks,
    discard_padding,
    ff,
    packet_tuples,
    probe,
    raw_decode,
)
from mutagen.mp4 import MP4, MP4FreeForm
from preliminary_probe import metadata


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def mask(source, start, end, expected):
    # Deliberately narrow, known ASCII word and space-delimited synthetic case.
    if not (0 <= start < end <= len(source) and expected.isascii() and expected.isalpha()
            and source[start:end] == expected
            and (start == 0 or source[start-1] == ' ')
            and (end == len(source) or source[end] == ' ')):
        raise ValueError('invalid controlled source text range')
    return source[:start] + '*'*(end-start) + source[end:]


def tag_signature(tags):
    return {k: [(bytes(v).hex(), getattr(v, 'dataformat', None), getattr(v, 'version', None), getattr(v, 'imageformat', None)) if isinstance(v, bytes) else v for v in values] for k, values in tags.items()}


def cover_hashes(path):
    return [p['data_hash'] for p in probe(path, '-select_streams', 'v:0', '-show_packets', '-show_data_hash', 'sha256')['packets']]


def meta_probe(root):
    source = root/'source.m4b'
    cover = root/'cover.png'
    chapters = root/'chapters.txt'
    chapters.write_text(metadata('Sample harsh title', 'Opening harsh'), encoding='utf-8')
    ff('-f', 'lavfi', '-i', 'color=c=blue:s=64x64', '-frames:v', 1, '-threads', 1, cover)
    ff('-f', 'lavfi', '-i', 'aevalsrc=0.35*sin(2*PI*440*t)+0.1*sin(2*PI*997*t)|0.3*sin(2*PI*660*t):s=48000:d=8', '-i', cover, '-f', 'ffmetadata', '-i', chapters, '-map', '0:a', '-map', '1:v', '-map_metadata', 2, '-map_chapters', 2, '-c:a', 'aac', '-b:a', '128k', '-c:v', 'copy', '-disposition:v', 'attached_pic', '-f', 'mp4', source)
    file = MP4(source)
    text_fields = {'©nam': ('Sample harsh title', 7), 'desc': ('harsh synopsis — cafe\u0301', 0), 'ldes': ('harsh long description', 0), '©cmt': ('Note harsh  café', 5), '----:com.apple.iTunes:SERIES': ('harsh saga', 0), '----:com.apple.iTunes:SUBTITLE': ('Élan harsh 𝄞', 5)}
    for key, (value, _) in text_fields.items():
        file.tags[key] = [MP4FreeForm(value.encode())] if key.startswith('----') else [value]
    for key, value in {'----:com.apple.iTunes:ISBN': '9780000000000', '----:com.apple.iTunes:NARRATOR': 'harsh Narrator', '----:com.apple.iTunes:PUBLISHER': 'harsh Publisher'}.items():
        file.tags[key] = [MP4FreeForm(value.encode())]
    file.tags['----:org.example:opaque'] = [MP4FreeForm(b'\x01\x02\x03', dataformat=0)]
    file.tags['©ART'] = ['harsh Author']
    file.save()
    original_hash = sha(source)
    original = MP4(source)
    expected = dict(original.tags)
    for key, (text, offset) in text_fields.items():
        current = original.tags[key][0]
        current_text = current.decode() if isinstance(current, bytes) else current
        if current_text != text:
            raise ValueError('source metadata changed')
        value = mask(current_text, offset, offset+5, 'harsh')
        expected[key] = [MP4FreeForm(value.encode(), dataformat=current.dataformat, version=current.version)] if isinstance(current, bytes) else [value]
    chapter = original.chapters[0].title
    chapters.write_text(metadata(expected['©nam'][0], mask(chapter, 8, 13, 'harsh')), encoding='utf-8')
    output = root/'remux.m4b'
    ff('-i', source, '-f', 'ffmetadata', '-i', chapters, '-map', '0:a', '-map', '0:v', '-map_metadata', 0, '-map_chapters', 1, '-c', 'copy', '-f', 'mp4', output)
    remuxed = MP4(output)
    print('DROPPED_NATIVE_TAGS', sorted(set(original.tags) - set(remuxed.tags)))
    # Test restoration by the existing optional GPL tool; no production selection.
    remuxed.tags.clear()
    remuxed.tags.update(expected)
    remuxed.save()
    restored = MP4(output)
    expected_chapters = chapter_records(source)
    expected_chapters[0]['tags']['title'] = mask(chapter, 8, 13, 'harsh')
    checks = {'tags_exact': tag_signature(expected) == tag_signature(restored.tags),
              'audio_packets_exact': packet_tuples(source) == packet_tuples(output),
              'cover_packets_exact': cover_hashes(source) == cover_hashes(output),
              'chapters_exact': chapter_records(output) == expected_chapters,
              'source_unchanged': sha(source) == original_hash}
    print('METADATA_RESTORATION', json.dumps(checks, ensure_ascii=False))
    if not all(checks.values()):
        raise ValueError('metadata reference preservation failed')
    # FFmpeg seek test at the chapter boundary; report actual rather than assume exactness.
    import array
    raw = raw_decode(output)
    seek = ff('-ss', 4, '-i', output, '-map', '0:a:0', '-t', '0.25', '-c:a', 'pcm_f32le', '-f', 'f32le', '-')
    a = array.array('f', raw[4*48000*8:(4*48000+12000)*8])
    b = array.array('f', seek)
    print('CHAPTER_SEEK', json.dumps({'frames': len(b)//2, 'expected_frames': len(a)//2, 'max_error': max(abs(x-y) for x,y in zip(a,b)), 'exact': a == b}))
    return source


def inspect_audio(path):
    data = probe(path, '-show_streams', '-show_format', '-show_chapters')
    streams = data['streams']
    audio = [s for s in streams if s['codec_type'] == 'audio']
    if ('mp4' not in data['format']['format_name'].split(',') or len(audio) != 1
            or audio[0].get('codec_name') != 'aac' or audio[0].get('profile') != 'LC'
            or audio[0].get('codec_tag_string') != 'mp4a' or audio[0].get('channel_layout') not in ('mono', 'stereo')):
        raise ValueError('outside narrow synthetic AAC-LC profile')
    return audio[0]


def timeline_probe(root):
    mono = root/'mono.m4b'
    ff('-f', 'lavfi', '-i', 'sine=frequency=523:sample_rate=44100:duration=7.31', '-c:a', 'aac', '-b:a', '64k', '-f', 'mp4', mono)
    stream = inspect_audio(mono)
    packets = probe(mono, '-select_streams', 'a:0', '-show_packets')['packets']
    expected = int(stream['duration_ts'])
    if (stream['time_base'] != '1/44100' or int(stream['start_pts']) != 0
            or packets[0]['pts'] != -1024 or packets[0]['side_data_list'][0]['skip_samples'] != 1024
            or any(a['pts'] + a['duration'] != b['pts'] for a,b in zip(packets, packets[1:]))
            or packets[-1]['pts'] + packets[-1]['duration'] - discard_padding(packets[-1]) != expected):
        raise ValueError('ambiguous synthetic presentation timeline')
    raw = raw_decode(mono)
    if len(raw)//4 - expected != 1024-packets[-1]['duration']:
        raise ValueError('unreconciled raw tail')
    trimmed = ff('-i', mono, '-map', '0:a:0', '-af', f'atrim=end_sample={expected}', '-c:a', 'pcm_f32le', '-f', 'f32le', '-')
    if trimmed != raw[:expected*4]:
        raise ValueError('unexpected presentation trim')
    info = PCMFormat(44100, 1, 'f32', expected, 4)
    blocks = (trimmed[i:i+BLOCK_FRAMES*4] for i in range(0,len(trimmed),BLOCK_FRAMES*4))
    raw_file = root/'mono-edited.raw'
    raw_file.write_bytes(b''.join(censor_blocks(info, blocks, [(2.1,2.4)], before=.08, after=.08, fade=.01)))
    output = root/'mono-edited.m4b'
    ff('-f', 'f32le', '-ar', 44100, '-ac', 1, '-i', raw_file, '-c:a', 'aac', '-b:a', '64k', '-f', 'mp4', output)
    outstream = inspect_audio(output)
    out_raw = raw_decode(output)
    print('MONO_PRESENTATION', json.dumps({'source_raw_frames': len(raw)//4, 'source_presentation_frames': expected, 'source_last_packet_duration': packets[-1]['duration'], 'source_priming_samples': 1024, 'output_duration_ts': outstream['duration_ts'], 'output_raw_frames': len(out_raw)//4, 'output_trimmed_frames': len(ff('-i', output, '-map', '0:a:0', '-af', f'atrim=end_sample={expected}', '-c:a', 'pcm_f32le', '-f', 'f32le', '-'))//4}))
    trace = subprocess.run(['ffprobe', '-v', 'trace', str(mono)], capture_output=True, text=True, check=True).stderr
    print('EDIT_LIST_TRACE', [l for l in trace.splitlines() if 'edit list' in l or "type:'elst'" in l or 'duration=7310 time=1024' in l])
    return mono


def refusal_probe(root, source, mono):
    corrupt = root/'corrupt.m4b'
    corrupt.write_bytes(source.read_bytes()[:128])
    non_aac = root/'alac.m4b'
    ff('-i', mono, '-map', '0:a', '-c:a', 'alac', '-f', 'mp4', non_aac)
    multi = root/'two-tracks.m4b'
    ff('-i', mono, '-map', '0:a', '-map', '0:a', '-c:a', 'copy', '-f', 'mp4', multi)
    disguised = root/'disguised.m4b'
    ff('-f', 'lavfi', '-i', 'sine=duration=1', '-c:a', 'pcm_s16le', '-f', 'wav', disguised)
    refused = []
    for path in [corrupt, non_aac, multi, disguised]:
        try:
            inspect_audio(path)
        except (ValueError, subprocess.CalledProcessError):
            refused.append(path.name)
    if len(refused) != 4:
        raise RuntimeError('unsupported specimen accepted')
    # Close a real FFmpeg decoder early and confirm that the child has terminated.
    info = PCMFormat(48000, 2, 'f32', 384000, 3)
    children = []
    real_popen = subprocess.Popen
    def record(*args, **kwargs):
        child = real_popen(*args, **kwargs)
        children.append(child)
        return child
    with patch('extended_probe.subprocess.Popen', side_effect=record):
        blocks = decoder_blocks(source, info)
        next(blocks)
        blocks.close()
    if not children or any(c.poll() is None for c in children):
        raise RuntimeError('decoder not terminated')
    storage = WaveStorage()
    partial = root/'partial.wav'
    def failing():
        yield bytes(BLOCK_FRAMES*info.frame_bytes)
        raise OSError(errno.ENOSPC, 'injected scratch failure')
    try:
        storage.write(partial, info, failing())
    except OSError as error:
        if error.errno != errno.ENOSPC:
            raise
    else:
        raise RuntimeError('failure ignored')
    if partial.exists():
        raise RuntimeError('partial scratch retained')
    existing = root/'existing.m4b'
    existing.write_bytes(b'protected sentinel')
    command = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-n', '-i', str(source), '-map', '0:a', '-c', 'copy', '-f', 'mp4', str(existing)]
    print('COMMAND', json.dumps(command))
    refused_encode = subprocess.run(command, capture_output=True, text=True)
    if existing.read_bytes() != b'protected sentinel':
        raise RuntimeError('existing output overwritten')
    print('SAFETY', json.dumps({'refused': refused, 'decoder_stopped': all(c.poll() is not None for c in children), 'failed_scratch_removed': not partial.exists(), 'existing_output_preserved': existing.read_bytes() == b'protected sentinel', 'native_refusal_returncode': refused_encode.returncode, 'native_refusal_stderr': refused_encode.stderr}))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-metadata-safety-') as directory:
        root = Path(directory)
        source = meta_probe(root)
        mono = timeline_probe(root)
        refusal_probe(root, source, mono)
