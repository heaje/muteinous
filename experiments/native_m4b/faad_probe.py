"""Optional independent decoder experiment for the installed Linux FAAD2 2.11.2.

No dependency acquisition or production integration. Only generated AAC-LC.
"""
import ctypes as C
import json
import tempfile
from pathlib import Path

from extended_probe import adts_packets, ff, metrics, raw_decode, selective, SPARSE, DISTRIBUTED, BLOCK_FRAMES, PCMFormat, censor_blocks


class Configuration(C.Structure):
    _fields_ = [('object_type', C.c_ubyte), ('rate', C.c_ulong), ('format', C.c_ubyte), ('downmix', C.c_ubyte), ('old_adts', C.c_ubyte), ('no_implicit_sbr', C.c_ubyte)]


class FrameInfo(C.Structure):
    _fields_ = [('consumed', C.c_ulong), ('samples', C.c_ulong), ('channels', C.c_ubyte), ('error', C.c_ubyte), ('rate', C.c_ulong), ('sbr', C.c_ubyte), ('object_type', C.c_ubyte), ('header', C.c_ubyte), ('front', C.c_ubyte), ('side', C.c_ubyte), ('back', C.c_ubyte), ('lfe', C.c_ubyte), ('positions', C.c_ubyte * 64), ('ps', C.c_ubyte)]


def independent_decode(path):
    lib = C.CDLL('libfaad.so.2')
    lib.NeAACDecGetVersion.argtypes = [C.POINTER(C.c_char_p), C.POINTER(C.c_char_p)]
    lib.NeAACDecGetVersion.restype = C.c_int
    version, copyright = C.c_char_p(), C.c_char_p()
    lib.NeAACDecGetVersion(C.byref(version), C.byref(copyright))
    print('FAAD_VERSION', version.value, copyright.value)
    lib.NeAACDecOpen.argtypes = []
    lib.NeAACDecOpen.restype = C.c_void_p
    lib.NeAACDecGetCurrentConfiguration.argtypes = [C.c_void_p]
    lib.NeAACDecGetCurrentConfiguration.restype = C.POINTER(Configuration)
    lib.NeAACDecSetConfiguration.argtypes = [C.c_void_p, C.POINTER(Configuration)]
    lib.NeAACDecSetConfiguration.restype = C.c_ubyte
    lib.NeAACDecInit.argtypes = [C.c_void_p, C.c_void_p, C.c_ulong, C.POINTER(C.c_ulong), C.POINTER(C.c_ubyte)]
    lib.NeAACDecInit.restype = C.c_long
    lib.NeAACDecDecode.argtypes = [C.c_void_p, C.POINTER(FrameInfo), C.c_void_p, C.c_ulong]
    lib.NeAACDecDecode.restype = C.c_void_p
    lib.NeAACDecClose.argtypes = [C.c_void_p]
    lib.NeAACDecClose.restype = None
    handle = lib.NeAACDecOpen()
    if not handle:
        raise RuntimeError('FAAD open failed')
    try:
        cfg = lib.NeAACDecGetCurrentConfiguration(handle)
        cfg.contents.format = 4  # FAAD float32
        cfg.contents.no_implicit_sbr = 1
        if not lib.NeAACDecSetConfiguration(handle, cfg):
            raise RuntimeError('FAAD configuration failed')
        data = ff('-i', path, '-map', '0:a', '-c', 'copy', '-f', 'adts', '-')
        packets = adts_packets(data)
        rate, channels = C.c_ulong(), C.c_ubyte()
        buf = C.create_string_buffer(data[:4096])
        consumed = lib.NeAACDecInit(handle, buf, len(buf)-1, C.byref(rate), C.byref(channels))
        if consumed != 0 or rate.value != 48000 or channels.value != 2:
            raise RuntimeError(f'Unexpected FAAD init {consumed}, {rate.value}, {channels.value}')
        pcm = bytearray()
        counts = []
        for packet in packets:
            frame = FrameInfo()
            buf = C.create_string_buffer(packet)
            output = lib.NeAACDecDecode(handle, C.byref(frame), buf, len(packet))
            if frame.error or frame.consumed != len(packet) or (frame.samples and (frame.rate != 48000 or frame.channels != 2 or not output)):
                raise RuntimeError(f'FAAD decode failed: {frame.error}, {frame.consumed}, {frame.samples}, {frame.channels}, {frame.rate}')
            counts.append(frame.samples)
            if frame.samples:
                pcm.extend(C.string_at(output, frame.samples*4))
        print('FAAD_FRAMES', len(pcm)//8, 'first_samples', counts[:3], 'last_samples', counts[-3:])
        return bytes(pcm)
    finally:
        lib.NeAACDecClose(handle)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='ab2-faad-') as directory:
        root = Path(directory)
        selective(root)
        reference = independent_decode(root/'source.m4b')
        for label, ranges in [('sparse', SPARSE), ('distributed', DISTRIBUTED)]:
            print('FAAD_SELECTIVE', label, json.dumps(metrics(reference, independent_decode(root/f'{label}.m4b'), ranges)))
        # Explicit synthetic trial settings under existing D34-D39; not new defaults.
        raw = raw_decode(root/'source.m4b')
        info = PCMFormat(48000, 2, 'f32', len(raw)//8, 3)
        for label, ranges in [('sparse', SPARSE), ('distributed', DISTRIBUTED)]:
            for margin, fade in [(0, 0), (0.01, 0.005), (0.02, 0.01), (0.04, 0.01), (0.08, 0.01)]:
                raw_path = root/'edited.raw'
                blocks = (raw[i:i+BLOCK_FRAMES*8] for i in range(0, len(raw), BLOCK_FRAMES*8))
                raw_path.write_bytes(b''.join(censor_blocks(info, blocks, ranges, before=margin, after=margin, fade=fade)))
                output = root/f'full-{label}-{margin}.m4b'
                ff('-f', 'f32le', '-ar', 48000, '-ac', 2, '-i', raw_path, '-c:a', 'aac', '-b:a', '128k', '-threads', '1', '-f', 'mp4', output)
                native = raw_decode(output)
                independent = independent_decode(output)
                padded = [(max(0, lo-margin), min(8, hi+margin)) for lo, hi in ranges]
                print('FULL_MARGIN', label, margin, fade, json.dumps({'ffmpeg': metrics(raw, native, ranges), 'faad': metrics(reference, independent, ranges), 'outside_authorized_ffmpeg': metrics(raw, native, padded)['outside_snr_db'], 'outside_authorized_faad': metrics(reference, independent, padded)['outside_snr_db']}))
