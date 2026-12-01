"""Compare native and optional external metadata restoration after full AAC encoding."""
import json
import shutil
import tempfile
import time
from pathlib import Path

from mutagen.mp4 import MP4

from extended_probe import (BLOCK_FRAMES, PCMFormat, SPARSE, censor_blocks, ff,
                            metrics, packet_tuples, probe, raw_decode)
from faad_probe import independent_decode
from metadata_safety_probe import cover_hashes, meta_probe, sha, tag_signature
from native_metadata_probe import edit_meta, metadata_path, replace
from bounded_native import copy_with_moov
from profile_probe import qualify


def restore_native(source, remux, output, combined):
    _, _, _, source_meta = metadata_path(source)
    top, moov, udta, _ = metadata_path(remux)
    new_meta = edit_meta(source_meta) if combined else source_meta
    new_moov = replace(moov, b'udta', replace(udta, b'meta', new_meta))
    copy_with_moov(remux, output, top, new_moov)


def main(root):
    source = meta_probe(root)
    original = sha(source)
    source_profile = qualify(source)
    raw = raw_decode(source)
    reference = independent_decode(source)
    info = PCMFormat(48000, 2, 'f32', 384000, 3)
    margin, fade = .08, .01
    ranges = SPARSE
    padded = [(lo - margin, hi + margin) for lo, hi in ranges]
    blocks = (raw[i:i + BLOCK_FRAMES * 8] for i in range(0, len(raw), BLOCK_FRAMES * 8))
    edited = b''.join(censor_blocks(info, blocks, ranges, before=margin, after=margin, fade=fade))
    lo, hi = round(padded[0][0] * 48000), round(padded[0][1] * 48000)
    if raw[:lo*8] != edited[:lo*8] or raw[hi*8:] != edited[hi*8:]:
        raise ValueError('unexpected pre-encode change outside padded range')
    pcm = root / 'edited.raw'
    pcm.write_bytes(edited)
    for combined in (False, True):
        label = 'combined' if combined else 'audio-only'
        expected = MP4(root / 'remux.m4b' if combined else source)
        chapter_source = root / 'remux.m4b' if combined else source
        remux = root / f'{label}-plain.m4b'
        ff('-f', 'f32le', '-ar', 48000, '-ac', 2, '-i', pcm, '-i', source,
           '-i', chapter_source, '-map', '0:a', '-map', '1:v', '-map_metadata', 1,
           '-map_chapters', 2, '-c:a', 'aac', '-b:a', '128k', '-threads', '1',
           '-c:v', 'copy', '-f', 'mp4', remux)
        for mode in ('native', 'mutagen'):
            output = root / f'{label}-{mode}.m4b'
            start = time.monotonic()
            if mode == 'native':
                restore_native(source, remux, output, combined)
            else:
                with output.open('xb') as stream, remux.open('rb') as original_stream:
                    shutil.copyfileobj(original_stream, stream, length=1024 * 1024)
                file = MP4(output)
                file.tags.clear()
                file.tags.update(expected.tags)
                file.save()
            elapsed = time.monotonic() - start
            props = qualify(output)
            native = raw_decode(output)
            independent = independent_decode(output)
            chapters = probe(output, '-show_chapters')['chapters']
            expected_chapters = probe(source, '-show_chapters')['chapters']
            if combined:
                # Source-backed oracle, not the shared remux output used by both methods.
                if expected_chapters[0]['tags']['title'] != 'Opening harsh':
                    raise ValueError('unexpected original chapter title')
                expected_chapters[0]['tags']['title'] = 'Opening *****'
            if chapters != expected_chapters:
                raise ValueError('chapter records differ from source-backed expectation')
            results = {'profile': props, 'tag_values_types_exact': tag_signature(MP4(output).tags) == tag_signature(expected.tags),
                       'chapters_exact': chapters == expected_chapters,
                       'cover_exact': cover_hashes(source) == cover_hashes(output),
                       'audio_packets_equal_plain': packet_tuples(remux) == packet_tuples(output),
                       'source_unchanged': sha(source) == original,
                       'ffmpeg_required': metrics(raw, native, ranges)['requested_peak'],
                       'faad_required': metrics(reference, independent, ranges)['requested_peak'],
                       'ffmpeg_outside': metrics(raw, native, padded),
                       'faad_outside': metrics(reference, independent, padded),
                       'output_bytes': output.stat().st_size, 'sha256': sha(output), 'restoration_seconds': elapsed}
            print('INTEGRATED', label, mode, json.dumps(results))
            if props != source_profile or not all(results[key] for key in (
                    'tag_values_types_exact', 'chapters_exact', 'cover_exact',
                    'audio_packets_equal_plain', 'source_unchanged')):
                raise ValueError('integrated reconstruction preservation failed')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-integrated-') as directory:
        main(Path(directory))
