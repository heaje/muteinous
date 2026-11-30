"""Finite generated MP4 layout helpers for AB2, not a production parser."""
import struct

# Explicit experimental memory budget for the metadata/index box only.
# No limit on mdat beyond the already supported finite 32-bit box layout.
MOOV_BUDGET = 16 * 1024 * 1024
COPY_BLOCK = 1024 * 1024


def layout(path):
    """Return (type, absolute start, size) without reading media payloads."""
    length = path.stat().st_size
    result = []
    with path.open('rb') as stream:
        offset = 0
        while offset < length:
            stream.seek(offset)
            header = stream.read(8)
            if len(header) != 8:
                raise ValueError('truncated top-level box')
            size, kind = struct.unpack('>I4s', header)
            if size < 8 or offset + size > length:
                raise ValueError('unsupported top-level box size')
            result.append((kind, offset, size))
            # The supported generated profile has exactly four boxes.
            if len(result) > 4:
                raise ValueError('unsupported top-level structure')
            offset += size
    if [kind for kind, _, _ in result] not in (
            [b'ftyp', b'free', b'mdat', b'moov'],
            [b'ftyp', b'moov', b'free', b'mdat']):
        raise ValueError('unsupported top-level structure')
    return result


def moov_payload(path, top):
    _, offset, size = next(entry for entry in top if entry[0] == b'moov')
    if size > MOOV_BUDGET:
        raise ValueError('moov exceeds experimental metadata budget')
    with path.open('rb') as stream:
        stream.seek(offset + 8)
        payload = stream.read(size - 8)
    if len(payload) != size - 8:
        raise ValueError('truncated moov')
    return payload


def copy_with_moov(source, output, top, moov):
    """Copy only a moov-last specimen; preceding media offsets stay unchanged."""
    if top[-1][0] != b'moov' or len(moov) + 8 > MOOV_BUDGET:
        raise ValueError('unsupported metadata reconstruction layout or budget')
    remaining = top[-1][1]
    destination = output.open('xb')
    try:
        with destination, source.open('rb') as stream:
            while remaining:
                block = stream.read(min(COPY_BLOCK, remaining))
                if not block:
                    raise ValueError('truncated media during copy')
                destination.write(block)
                remaining -= len(block)
            destination.write(struct.pack('>I4s', len(moov) + 8, b'moov'))
            destination.write(moov)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def sample_extents(table, one, mdat):
    """Reconcile finite stco/stsc/stsz tables for one generated track."""
    offsets = one(table, b'stco')
    mapping = one(table, b'stsc')
    sizes = one(table, b'stsz')
    def entries(data, width):
        if len(data) < 8 or data[:4] != bytes(4):
            raise ValueError('unsupported sample table header')
        count = struct.unpack_from('>I', data, 4)[0]
        if not count or len(data) != 8 + count * width:
            raise ValueError('invalid sample table length')
        return count
    chunks = entries(offsets, 4)
    runs = entries(mapping, 12)
    if len(sizes) < 12 or sizes[:4] != bytes(4):
        raise ValueError('invalid sample size header')
    constant, count = struct.unpack_from('>II', sizes, 4)
    if not count or len(sizes) != 12 + (0 if constant else 4 * count):
        raise ValueError('invalid sample sizes')
    # Even constant-sized samples cannot outnumber bytes in this finite mdat.
    if count > mdat[2] - 8:
        raise ValueError('sample count exceeds media payload')
    changes = list(struct.iter_unpack('>III', mapping[8:]))
    if (changes[0][0] != 1 or any(not 1 <= first <= chunks or not per or desc != 1
            for first, per, desc in changes)
            or any(a[0] >= b[0] for a, b in zip(changes, changes[1:]))):
        raise ValueError('unsupported sample-to-chunk mapping')
    if sum((next_first - first) * per for (first, per, _), next_first in
           zip(changes, [c[0] for c in changes[1:]] + [chunks + 1])) != count:
        raise ValueError('chunk mapping and sample count differ')
    # Bound expanded diagnostic index by the same explicit experimental budget.
    if count * 16 > MOOV_BUDGET:
        raise ValueError('expanded sample index exceeds experimental budget')
    start, end = mdat[1] + 8, mdat[1] + mdat[2]
    result = []
    sample = run = 0
    for chunk, (offset,) in enumerate(struct.iter_unpack('>I', offsets[8:]), 1):
        if run + 1 < runs and changes[run + 1][0] == chunk:
            run += 1
        for _ in range(changes[run][1]):
            size = constant or struct.unpack_from('>I', sizes, 12 + 4 * sample)[0]
            if not size or offset < start or offset + size > end:
                raise ValueError('sample outside media payload')
            result.append((offset, size))
            offset += size
            sample += 1
    return result
