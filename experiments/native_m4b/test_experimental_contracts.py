"""Deterministic experimental checks, not part of required production pytest."""
from unittest.mock import patch

import pytest

from extended_probe import adts_packets, ff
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
