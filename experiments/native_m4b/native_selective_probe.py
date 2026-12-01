"""AB2 direct native packet replacement; generated single-chunk AAC only."""
import json
import math
import struct
import tempfile
from pathlib import Path

from extended_probe import (BLOCK_FRAMES, PCMFormat, SPARSE, DISTRIBUTED, audio_stream,
                            censor_blocks, ff, fixture, metrics, packet_tuples, probe, raw_decode)
from faad_probe import independent_decode
from metadata_safety_probe import sha
from native_metadata_probe import box, boxes, one, replace
from profile_probe import qualify


def samples(path):
    data = path.read_bytes()
    top = list(boxes(data))
    if [k for k, _ in top] != [b'ftyp', b'free', b'mdat', b'moov']:
        raise ValueError('requires generated moov-last layout')
    moov = top[-1][1]
    table = one(one(one(one(moov, b'trak'), b'mdia'), b'minf'), b'stbl')
    payload = top[2][1]
    packets = probe(path, '-select_streams', 'a:0', '-show_packets')['packets']
    offset = sum(len(v) + 8 for _, v in top[:2]) + 8
    if one(table, b'stco') != struct.pack('>III', 0, 1, offset):
        raise ValueError('requires one native chunk')
    if one(table, b'stsc') != struct.pack('>IIIII', 0, 1, 1, len(packets), 1):
        raise ValueError('unexpected sample-to-chunk table')
    sizes = [int(p['size']) for p in packets]
    if one(table, b'stsz') != struct.pack('>III' + 'I' * len(sizes), 0, 0, len(sizes), *sizes):
        raise ValueError('unexpected sample sizes')
    result = []
    for packet, size in zip(packets, sizes):
        if int(packet['pos']) != offset or size <= 0:
            raise ValueError('noncontiguous packets')
        result.append(data[offset:offset + size])
        offset += size
    if b''.join(result) != payload:
        raise ValueError('media bytes not completely accounted for')
    return top, table, packets, result


def splice(source, donor, destination, ranges, margin, guard):
    top, table, packets, original = samples(source)
    _, donor_table, other_packets, replacement = samples(donor)
    timing = lambda pp: [(p['pts'], p['duration']) for p in pp]
    def config(table):
        desc = one(table, b'stsd')
        # Exact generated FFmpeg mp4a entry, except ESDS and btrt bitrate hints.
        # Source hints remain unchanged in this probe; not a general sample entry parser.
        if len(desc) != 118 or desc[48:52] != b'esds' or desc[102:106] != b'btrt':
            raise ValueError('unexpected generated sample description')
        return desc[:74] + desc[82:110]
    if (timing(packets) != timing(other_packets) or config(table) != config(donor_table)
            or audio_stream(source)['extradata_hash'] != audio_stream(donor)['extradata_hash']):
        raise ValueError('donor configuration or timeline differs')
    selected = set()
    for lo, hi in ranges:
        lo = max(0, math.floor((lo - margin) * 48000))
        hi = min(384000, math.ceil((hi + margin) * 48000))
        for i, p in enumerate(packets):
            if p['pts'] < hi and p['pts'] + p['duration'] > lo:
                selected.update(range(max(0, i - guard), min(len(packets), i + guard + 1)))
    payloads = [replacement[i] if i in selected else p for i, p in enumerate(original)]
    sizes = [len(p) for p in payloads]
    new_table = replace(table, b'stsz', struct.pack('>III' + 'I' * len(sizes), 0, 0, len(sizes), *sizes))
    moov = top[-1][1]
    trak = one(moov, b'trak')
    mdia = one(trak, b'mdia')
    minf = one(mdia, b'minf')
    new_moov = replace(moov, b'trak', replace(trak, b'mdia', replace(mdia, b'minf', replace(minf, b'stbl', new_table))))
    with destination.open('xb') as f:
        f.write(b''.join(box(k, v) for k, v in top[:2]))
        f.write(box(b'mdat', b''.join(payloads)))
        f.write(box(b'moov', new_moov))
    return selected


def main(root):
    source = root / 'source.m4b'
    fixture(source, 8)
    original_hash = sha(source)
    source_profile = qualify(source)
    raw = raw_decode(source)
    reference = independent_decode(source)
    tuples = packet_tuples(source)
    info = PCMFormat(48000, 2, 'f32', 384000, 3)
    margin, fade = .08, .01  # Explicit synthetic settings, not new defaults.
    for label, ranges in [('sparse', SPARSE), ('distributed', DISTRIBUTED)]:
        donor_raw = root / 'edited.raw'
        blocks = (raw[i:i + BLOCK_FRAMES * 8] for i in range(0, len(raw), BLOCK_FRAMES * 8))
        donor_raw.write_bytes(b''.join(censor_blocks(info, blocks, ranges, before=margin, after=margin, fade=fade)))
        donor = root / f'{label}-donor.m4b'
        ff('-f', 'f32le', '-ar', 48000, '-ac', 2, '-i', donor_raw, '-c:a', 'aac', '-b:a', '128k', '-threads', '1', '-f', 'mp4', donor)
        padded = [(lo - margin, hi + margin) for lo, hi in ranges]
        for guard in (0, 2, 4):
            output = root / f'{label}-{guard}.m4b'
            selected = splice(source, donor, output, ranges, margin, guard)
            if qualify(output) != source_profile:
                raise ValueError('selective reconstruction profile changed')
            result = packet_tuples(output)
            if (len(result) != len(tuples)
                    or any(a != b for i, (a, b) in enumerate(zip(tuples, result)) if i not in selected)
                    or [p[:2] for p in tuples] != [p[:2] for p in result]
                    or audio_stream(source)['extradata_hash'] != audio_stream(output)['extradata_hash']
                    or sha(source) != original_hash):
                raise ValueError('selective reconstruction preservation failed')
            native, independent = raw_decode(output), independent_decode(output)
            print('NATIVE_SELECTIVE', label, guard, json.dumps({
                'selected': len(selected), 'packets': len(tuples),
                'unselected_exact': all(a == b for i, (a, b) in enumerate(zip(tuples, result)) if i not in selected),
                'timing_exact': [p[:2] for p in tuples] == [p[:2] for p in result],
                'config_exact': audio_stream(source)['extradata_hash'] == audio_stream(output)['extradata_hash'],
                'ffmpeg_required': metrics(raw, native, ranges)['requested_peak'],
                'faad_required': metrics(reference, independent, ranges)['requested_peak'],
                'ffmpeg_outside': metrics(raw, native, padded),
                'faad_outside': metrics(reference, independent, padded),
                'source_unchanged': sha(source) == original_hash, 'output_sha256': sha(output)}))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-native-selective-') as directory:
        main(Path(directory))
