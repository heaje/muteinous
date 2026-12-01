"""AB2 qualification of generated, nonfragmented AAC-LC specimens only."""
import json
import struct
import subprocess
import tempfile
from pathlib import Path

from bounded_native import copy_with_moov, layout, moov_payload, sample_extents
from extended_probe import PCMFormat, decoder_blocks, discard_padding, ff, probe
from metadata_safety_probe import meta_probe, sha
from native_metadata_probe import boxes, one, replace


def qualify(path):
    # Finite synthetic layout; packet JSON/index diagnostics still scale with duration.
    top = layout(path)
    moov = moov_payload(path, top)
    mdat = next(entry for entry in top if entry[0] == b'mdat')
    extents = []
    audio_extents = None
    children = list(boxes(moov))
    if any(kind in (b'mvex', b'pssh') for kind, _ in children):
        raise ValueError('fragmented or protected structure')
    entries = []
    for kind, track in children:
        if kind != b'trak':
            continue
        table = one(one(one(track, b'mdia'), b'minf'), b'stbl')
        desc = one(table, b'stsd')
        if len(desc) < 8 or desc[:8] != b'\0\0\0\0\0\0\0\1':
            raise ValueError('unsupported sample descriptions')
        sample = list(boxes(desc[8:]))
        if len(sample) != 1 or sample[0][0] not in (b'mp4a', b'text'):
            raise ValueError('unsupported or encrypted sample entry')
        entries.append(sample[0][0])
        track_extents = sample_extents(table, one, mdat)
        extents.extend(track_extents)
        if one(one(track, b'mdia'), b'hdlr')[8:12] == b'soun':
            audio_extents = track_extents
    ordered = sorted(extents)
    if any(a + size > b for (a, size), (b, _) in zip(ordered, ordered[1:])):
        raise ValueError('overlapping native samples')
    data = probe(path, '-show_streams', '-show_chapters', '-show_format')
    chapters = data['chapters']
    audio = [s for s in data['streams'] if s['codec_type'] == 'audio']
    pictures = [s for s in data['streams'] if s['codec_type'] == 'video'
                and s['disposition']['attached_pic'] and s['codec_name'] in ('png', 'mjpeg')]
    chapter_tracks = [s for s in data['streams'] if s['codec_type'] == 'data'
                      and s['codec_tag_string'] == 'text' and chapters]
    if (len(audio) != 1 or len(pictures) > 1 or len(chapter_tracks) != bool(chapters)
            or len(data['streams']) != len(audio) + len(pictures) + len(chapter_tracks)
            or sorted(entries) != sorted([b'mp4a'] + [b'text'] * len(chapter_tracks))):
        raise ValueError('unsupported track structure')
    stream = audio[0]
    if (stream.get('profile') != 'LC' or stream.get('codec_name') != 'aac'
            or stream.get('codec_tag_string') != 'mp4a' or stream.get('sample_fmt') != 'fltp'
            or stream.get('channel_layout') not in ('mono', 'stereo')):
        raise ValueError('unsupported audio representation')
    rate, channels = int(stream['sample_rate']), stream['channels']
    duration = int(stream['duration_ts'])
    packets = probe(path, '-select_streams', 'a:0', '-show_packets')['packets']
    if audio_extents != [(int(p['pos']), int(p['size'])) for p in packets]:
        raise ValueError('native sample extents differ from demux packets')
    padding = discard_padding(packets[-1]) if packets else 0
    if (rate not in (44100, 48000) or duration <= 0 or stream['time_base'] != f'1/{rate}'
            or stream['start_pts'] != 0 or len(packets) < 2
            or packets[0]['pts'] != -1024
            or not any(s.get('skip_samples') == 1024 for s in packets[0].get('side_data_list', []))
            or any(p['duration'] != 1024 for p in packets[:-1])
            or not 0 < packets[-1]['duration'] <= 1024
            or padding < 0 or padding >= packets[-1]['duration']
            or any(a['pts'] + a['duration'] != b['pts'] for a, b in zip(packets, packets[1:]))
            or packets[-1]['pts'] + packets[-1]['duration'] - padding != duration):
        raise ValueError('unsupported presentation timeline')
    # Check the actual single-entry edit list, not just flattened timestamps.
    track = next(t for k, t in children if k == b'trak'
                 and one(one(t, b'mdia'), b'hdlr')[8:12] == b'soun')
    edit = one(one(track, b'edts'), b'elst')
    if len(edit) != 20 or edit[:8] != b'\0\0\0\0\0\0\0\1':
        raise ValueError('unsupported edit list')
    movie_duration, media_time, speed, fraction = struct.unpack('>Iihh', edit[8:])
    mvhd = one(moov, b'mvhd')
    if mvhd[0] != 0:
        raise ValueError('unsupported movie header')
    timescale = struct.unpack_from('>I', mvhd, 12)[0]
    if (timescale <= 0 or media_time != 1024 or (speed, fraction) != (1, 0)
            or movie_duration * rate != duration * timescale):
        raise ValueError('ambiguous edit list')
    raw_frames = duration + 1024 - packets[-1]['duration']
    info = PCMFormat(rate, channels, 'f32', raw_frames, 4 if channels == 1 else 3)
    count = sum(len(block) for block in decoder_blocks(path, info))
    if count != raw_frames * info.frame_bytes:
        raise ValueError('incomplete decoded stream')
    return {'presentation_frames': duration, 'raw_frames': raw_frames, 'rate': rate,
            'channels': channels, 'chapters': len(chapters), 'artwork': len(pictures)}


def main(root):
    source = meta_probe(root)
    mono = root / 'mono.m4b'
    ff('-f', 'lavfi', '-i', 'sine=frequency=523:sample_rate=44100:duration=7.31',
       '-c:a', 'aac', '-f', 'mp4', mono)
    fast = root / 'fast.m4b'
    ff('-i', mono, '-c', 'copy', '-movflags', '+faststart', '-f', 'mp4', fast)
    for path in (source, mono, fast):
        original = sha(path)
        result = qualify(path)
        if sha(path) != original:
            raise ValueError('qualification changed source')
        print('QUALIFIED', path.name, json.dumps(result), 'source_unchanged', True)
    video = root / 'video.m4b'
    ff('-i', mono, '-f', 'lavfi', '-i', 'testsrc2=size=64x64:duration=1',
       '-map', '0:a', '-map', '1:v', '-c:a', 'copy', '-c:v', 'mpeg4', '-f', 'mp4', video)
    fragmented = root / 'fragmented.m4b'
    ff('-i', mono, '-c', 'copy', '-movflags', 'frag_keyframe+empty_moov', '-f', 'mp4', fragmented)
    truncated = root / 'truncated.m4b'
    truncated.write_bytes(fast.read_bytes()[:-4096])
    encrypted = root / 'encrypted.m4b'
    ff('-i', mono, '-c', 'copy', '-encryption_scheme', 'cenc-aes-ctr',
       '-encryption_key', '00' * 16, '-encryption_kid', '11' * 16, '-f', 'mp4', encrypted)
    # Generated mono negative controls: change native edit rate and chunk offset,
    # retaining the original file length, box structure and readable headers.
    top = layout(mono)
    moov = moov_payload(mono, top)
    track = one(moov, b'trak')
    edts = one(track, b'edts')
    elst = one(edts, b'elst')
    ambiguous = root / 'ambiguous-edit.m4b'
    bad_edit = replace(track, b'edts', replace(edts, b'elst', elst[:-4] + struct.pack('>hh', 2, 0)))
    copy_with_moov(mono, ambiguous, top, replace(moov, b'trak', bad_edit))
    mdia = one(track, b'mdia')
    minf = one(mdia, b'minf')
    stbl = one(minf, b'stbl')
    stco = one(stbl, b'stco')
    invalid = root / 'invalid-chunk.m4b'
    bad_table = replace(stbl, b'stco', stco[:8] + bytes(4) + stco[12:])
    bad_track = replace(track, b'mdia', replace(mdia, b'minf', replace(minf, b'stbl', bad_table)))
    copy_with_moov(mono, invalid, top, replace(moov, b'trak', bad_track))
    for path in (video, fragmented, truncated, encrypted, ambiguous, invalid):
        original = sha(path)
        try:
            qualify(path)
        except (ValueError, RuntimeError, subprocess.CalledProcessError) as error:
            if sha(path) != original:
                raise ValueError('refusal changed source') from error
            print('REFUSED', path.name, str(error), 'source_unchanged', True)
        else:
            raise RuntimeError(f'unsupported specimen accepted: {path.name}')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-profile-') as directory:
        main(Path(directory))
