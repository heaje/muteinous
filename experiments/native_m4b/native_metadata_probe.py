"""Narrow native ilst preservation proof for generated, moov-last MP4 only."""
import json
import struct
import tempfile
from pathlib import Path

from mutagen.mp4 import MP4  # fixture/reference only, not used by transplant

from metadata_safety_probe import meta_probe, mask, sha, tag_signature, cover_hashes
from extended_probe import audio_stream, ff, packet_tuples, probe, raw_decode
from bounded_native import layout, moov_payload, copy_with_moov

EDITS = {'©nam': ('Sample harsh title', 7), 'desc': ('harsh synopsis — cafe\u0301', 0), 'ldes': ('harsh long description', 0), '©cmt': ('Note harsh  café', 5), '----:com.apple.iTunes:SERIES': ('harsh saga', 0), '----:com.apple.iTunes:SUBTITLE': ('Élan harsh 𝄞', 5)}


def boxes(data):
    # Simple 32-bit finite boxes only; no general MP4 parser.
    offset = 0
    while offset < len(data):
        if len(data)-offset < 8:
            raise ValueError('truncated box')
        size, kind = struct.unpack_from('>I4s', data, offset)
        if size < 8 or offset+size > len(data):
            raise ValueError('unsupported box size')
        yield kind, data[offset+8:offset+size]
        offset += size


def box(kind, payload):
    return struct.pack('>I4s', len(payload)+8, kind) + payload


def one(data, kind):
    matches = [value for name,value in boxes(data) if name == kind]
    if len(matches) != 1:
        raise ValueError(f'expected one {kind!r}')
    return matches[0]


def replace(data, kind, value):
    one(data, kind)
    return b''.join(box(name, value if name == kind else payload) for name,payload in boxes(data))


def metadata_path(path):
    top = layout(path)
    if top[-1][0] != b'moov':
        raise ValueError('not the narrow generated moov-last layout')
    moov = moov_payload(path, top)
    udta = one(moov, b'udta')
    meta = one(udta, b'meta')
    if meta[:4] != bytes(4):
        raise ValueError('unsupported meta fullbox')
    return top, moov, udta, meta


def edit_meta(meta):
    items = one(meta[4:], b'ilst')
    seen = set()
    output = []
    for kind, payload in boxes(items):
        key = kind.decode('latin-1')
        if kind == b'----':
            key += ':'+one(payload,b'mean')[4:].decode()+':'+one(payload,b'name')[4:].decode()
        if key in EDITS:
            if key in seen:
                raise ValueError('ambiguous metadata')
            text, offset = EDITS[key]
            data = one(payload, b'data')
            if len(data) < 8 or int.from_bytes(data[:4], 'big') != 1 or data[8:].decode() != text:
                raise ValueError('source text mismatch')
            edited = mask(text, offset, offset+5, 'harsh').encode()
            payload = replace(payload, b'data', data[:8]+edited)
            seen.add(key)
        output.append(box(kind, payload))
    if seen != set(EDITS):
        raise ValueError('required metadata unavailable')
    return meta[:4]+replace(meta[4:], b'ilst', b''.join(output))


def transplant(source, remux, destination):
    # All data before the destination moov is retained byte-for-byte; no relocation
    # of media payload or offsets for this deliberately restricted specimen.
    _, _, _, source_meta = metadata_path(source)
    top, moov, udta, _ = metadata_path(remux)
    new_moov = replace(moov, b'udta', replace(udta, b'meta', edit_meta(source_meta)))
    copy_with_moov(remux, destination, top, new_moov)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-native-meta-') as directory:
        root = Path(directory)
        source = meta_probe(root)
        source_hash = sha(source)
        remux = root/'plain.m4b'
        ff('-i', source, '-f', 'ffmetadata', '-i', root/'chapters.txt', '-map', '0:a', '-map', '0:v', '-map_metadata', 0, '-map_chapters', 1, '-c', 'copy', '-f', 'mp4', remux)
        native = root/'native.m4b'
        transplant(source, remux, native)
        reference = MP4(root/'remux.m4b')
        result = MP4(native)
        expected_chapters = probe(source, '-show_chapters')['chapters']
        title = expected_chapters[0]['tags']['title']
        expected_chapters[0]['tags']['title'] = mask(title, 8, 13, 'harsh')
        checks = {'tags_match_reference': tag_signature(reference.tags) == tag_signature(result.tags),
                  'chapters_equal': probe(native, '-show_chapters')['chapters'] == expected_chapters,
                  'audio_packets_equal': packet_tuples(source) == packet_tuples(native),
                  'configuration_equal': audio_stream(source)['extradata_hash'] == audio_stream(native)['extradata_hash'],
                  'decoded_pcm_equal': raw_decode(source) == raw_decode(native),
                  'artwork_equal': cover_hashes(source) == cover_hashes(native),
                  'source_unchanged': sha(source) == source_hash}
        print('NATIVE_METADATA', json.dumps(checks))
        if not all(checks.values()):
            raise ValueError('native metadata-only preservation failed')
