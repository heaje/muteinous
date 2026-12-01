"""Deterministic experimental checks, not part of required production pytest."""
from unittest.mock import patch

import pytest

from extended_probe import adts_packets, chapter_records, discard_padding, ff
from metadata_safety_probe import mask


def test_exact_unicode_source_mask():
    text = 'cafe\u0301 harsh  𝄞'
    assert mask(text, 6, 11, 'harsh') == 'cafe\u0301 *****  𝄞'
    with pytest.raises(ValueError):
        mask(text, 6, 11, 'other')
    with pytest.raises(ValueError):
        mask(text, 0, 4, 'cafe')  # Would split the following combining mark.


def test_native_output_refusal_not_treated_as_success(tmp_path):
    output = tmp_path/'result.m4b'
    with patch('extended_probe.subprocess.check_output', return_value=b''):
        with pytest.raises(RuntimeError, match='no output'):
            ff('-f', 'mp4', output)
    assert not output.exists()
    output.write_bytes(b'owned sentinel')
    with patch('extended_probe.subprocess.check_output', return_value=b'') as run:
        with pytest.raises(FileExistsError):
            ff('-f', 'mp4', output)
        run.assert_not_called()
    assert output.read_bytes() == b'owned sentinel'


def test_adts_rejects_incomplete_frame():
    # Synthetic 8-byte ADTS frame: header and one data byte (not valid AAC audio).
    header = bytes.fromhex('fff14c80011ffc')
    frame = header + b'X'
    assert adts_packets(frame + frame) == [frame, frame]
    with pytest.raises(ValueError):
        adts_packets(frame[:-1])


def test_chapter_records_normalize_time_bases_and_preserve_meaning():
    chapters = [
        {'id': 0, 'time_base': '1/48000', 'start': 192000, 'end': 288000,
         'start_time': '4.000000', 'tags': {'title': 'Opening'}},
        {'id': 0, 'time_base': '1/720000', 'start': 2880000, 'end': 4320000,
         'start_time': '4.000000', 'tags': {'title': 'Opening'}},
    ]
    with patch('extended_probe.probe', return_value={'chapters': chapters}):
        first = chapter_records('first')
    with patch('extended_probe.probe', return_value={'chapters': [chapters[1]]}):
        equivalent = chapter_records('second')
    assert first[0] == equivalent[0]
    changed_start = {**chapters[1], 'start': 2880001}
    with patch('extended_probe.probe', return_value={'chapters': [changed_start]}):
        assert chapter_records('changed-start') != equivalent
    changed_title = {**chapters[1], 'tags': {'title': 'Different'}}
    with patch('extended_probe.probe', return_value={'chapters': [changed_title]}):
        assert chapter_records('changed-title') != equivalent


def test_discard_padding_reads_skip_samples_only():
    assert discard_padding({'pts': 1}) == 0
    packet = {'side_data_list': [
        {'side_data_type': 'Skip Samples', 'discard_padding': 189},
        {'side_data_type': 'Other', 'discard_padding': 12},
    ]}
    assert discard_padding(packet) == 189


def test_metadata_copy_layout_and_exclusive_output(tmp_path):
    from bounded_native import copy_with_moov, layout, moov_payload
    from native_metadata_probe import box

    prefix = box(b'ftyp', b'isom') + box(b'free', b'') + box(b'mdat', b'encoded data')
    moov = box(b'moov', b'old metadata')
    source = tmp_path/'source.m4b'
    source.write_bytes(prefix + moov)
    output = tmp_path/'output.m4b'
    top = layout(source)
    assert moov_payload(source, top) == b'old metadata'
    copy_with_moov(source, output, top, b'new metadata')
    assert output.read_bytes() == prefix + box(b'moov', b'new metadata')
    with pytest.raises(FileExistsError):
        copy_with_moov(source, output, top, b'other metadata')
    assert output.read_bytes() == prefix + box(b'moov', b'new metadata')
    assert source.read_bytes() == prefix + moov
    fast = tmp_path/'fast.m4b'
    fast.write_bytes(box(b'ftyp', b'isom') + moov + box(b'free', b'') + box(b'mdat', b'encoded data'))
    refused = tmp_path/'refused.m4b'
    with pytest.raises(ValueError):
        copy_with_moov(fast, refused, layout(fast), b'new metadata')
    assert not refused.exists()
