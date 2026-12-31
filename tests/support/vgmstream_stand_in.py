"""Synthetic-only vgmstream-compatible subprocess used by format tests."""

import json
import struct
import sys
import wave
from pathlib import Path


def _fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def main(args: list[str]) -> None:
    source = Path(args[-1])
    raw = source.read_bytes()
    if raw.startswith(b"\x97\x28\x03\x01"):
        total_values, _header_channels, rate, _packed = struct.unpack_from(
            "<IHHH", raw, 4
        )
        channels = 2
        frames = total_values // channels
        data = b"\0\0" * total_values
        report = {
            "sampleRate": rate,
            "channels": channels,
            "numberOfSamples": frames,
            "playSamples": frames,
            "metadataSource": "InterPlay ACM",
            "encoding": "InterPlay ACM",
            "streamInfo": {"index": 1, "name": "Sound 1", "total": 1},
            "loopingInfo": None,
        }
        print(json.dumps(report))
        if "-m" not in args:
            output = Path(args[args.index("-o") + 1])
            with wave.open(str(output), "wb") as target:
                target.setnchannels(channels)
                target.setsampwidth(2)
                target.setframerate(rate)
                target.writeframes(data)
        return
    if len(raw) >= 0x42 and raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        position = 12
        wwise_vorbis = None
        while position + 8 <= len(raw):
            kind, size = struct.unpack_from("<4sI", raw, position)
            body = position + 8
            if body + size > len(raw):
                _fail("invalid synthetic Wwise Vorbis")
            if kind == b"fmt " and size == 0x42:
                tag, count, sample_rate = struct.unpack_from("<HHI", raw, body)
                if tag == 0xFFFF:
                    frames = struct.unpack_from("<I", raw, body + 0x18)[0]
                    short_exp, long_exp = raw[body + 0x40 : body + 0x42]
                    seek = struct.unpack_from("<I", raw, body + 0x28)[0]
                    first = struct.unpack_from("<I", raw, body + 0x2C)[0]
                    wwise_vorbis = (
                        count,
                        sample_rate,
                        frames,
                        short_exp,
                        long_exp,
                        seek,
                        first,
                    )
            elif kind == b"data":
                data_body, data_size = body, size
            position = body + size
        if wwise_vorbis is not None:
            count, sample_rate, frames, short_exp, long_exp, seek, first = wwise_vorbis
            cursor = first
            packets = []
            while cursor < data_size:
                packet_size = struct.unpack_from("<H", raw, data_body + cursor)[0]
                payload = raw[
                    data_body + cursor + 2 : data_body + cursor + 2 + packet_size
                ]
                if not payload:
                    _fail("invalid synthetic Wwise Vorbis packet")
                packets.append(payload)
                cursor += packet_size + 2
            samples = [0] * (frames * count)
            previous, prior_position = 0, 0
            for index, payload in enumerate(packets):
                mode = payload[0] & 1
                block = 1 << (long_exp if mode else short_exp)
                current_position = (
                    0 if index == 0 else prior_position + (previous + block) // 4
                )
                if index and (
                    any(value & 0xFE for value in packets[index - 1])
                    or any(value & 0xFE for value in payload)
                ):
                    value = 400 + ((sum(payload) + sum(packets[index - 1])) % 500)
                    for frame in range(
                        max(0, prior_position), min(frames, current_position)
                    ):
                        for channel in range(count):
                            samples[frame * count + channel] = value
                prior_position, previous = current_position, block
            data = struct.pack(f"<{len(samples)}h", *samples)
            metadata, encoding = "Wwise", "Wwise Vorbis"
            _emit(
                1,
                1,
                count,
                sample_rate,
                data,
                metadata,
                encoding,
                None,
                Path(args[args.index("-o") + 1]) if "-m" not in args else None,
            )
            return
    data = b""
    channels = rate = 0
    loop = None
    metadata = encoding = ""
    total = 1
    if raw.startswith(b"FSB") and source.suffix.lower() != ".fsb":
        _fail("FSB banks require the .fsb extension")
    selected = int(args[args.index("-s") + 1]) if "-s" in args else 1
    last = int(args[args.index("-S") + 1]) if "-S" in args else selected
    marker = raw.find(b"STANDIN1")
    if marker >= 0:
        start = marker + 8
        if start + 4 > len(raw):
            _fail("invalid synthetic container")
        length = struct.unpack_from("<I", raw, start)[0]
        try:
            config = json.loads(raw[start + 4 : start + 4 + length].decode("utf-8"))
            sounds = config["sounds"]
            if not sounds or not 1 <= selected <= len(sounds):
                _fail("subsong out of range")
            channels = config["channels"]
            rate = (
                int(args[args.index("--rate") + 1])
                if "--rate" in args
                else config["rate"]
            )
            metadata = config.get("metadataSource", "Synthetic container")
            encoding = config.get("encoding", "PCM16")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            _fail(f"invalid synthetic container: {exc}")
        loop = None
        total = len(sounds)
    elif not raw.startswith(b"\x97\x28\x03\x01"):
        position = 12
        while position + 8 <= len(raw):
            kind, size = struct.unpack_from("<4sI", raw, position)
            body = position + 8
            if kind == b"fmt ":
                _, channels, rate = struct.unpack_from("<HHI", raw, body)
            elif kind == b"data":
                data = raw[body : body + size]
            elif kind == b"smpl" and size >= 52:
                start, end = struct.unpack_from("<II", raw, body + 36)
                loop = {"start": start, "end": end + 1}
            position = body + size
        if "--rate" in args:
            rate = int(args[args.index("--rate") + 1])
        metadata = "Generic synthetic format" if "--generic" in args else "Wwise"
        encoding = "PCM16"
        total = 1
    if "-S" in args and raw.startswith(b"") and marker >= 0:
        output_template = args[args.index("-o") + 1]
        for selected in range(selected, last + 1):
            data_value = sounds[selected - 1]
            if data_value == "fail":
                print("synthetic subsong failure", file=sys.stderr)
                continue
            data = bytes.fromhex(data_value)
            _emit(
                selected,
                total,
                channels,
                rate,
                data,
                metadata,
                encoding,
                loop,
                Path(output_template.replace("?s", str(selected))),
            )
        return
    if marker >= 0:
        data_value = sounds[selected - 1]
        if data_value == "fail":
            _fail("synthetic subsong failure")
        data = bytes.fromhex(data_value)
    _emit(
        selected,
        total,
        channels,
        rate,
        data,
        metadata,
        encoding,
        loop,
        Path(args[args.index("-o") + 1]) if "-m" not in args else None,
    )


def _emit(
    selected: int,
    total: int,
    channels: int,
    rate: int,
    data: bytes,
    metadata: str,
    encoding: str,
    loop: dict[str, int] | None,
    output: Path | None,
) -> None:
    frames = len(data) // (2 * channels)
    report = {
        "sampleRate": rate,
        "channels": channels,
        "numberOfSamples": frames,
        "playSamples": frames,
        "metadataSource": metadata,
        "encoding": encoding,
        "streamInfo": {"index": selected, "name": f"Sound {selected}", "total": total},
        "loopingInfo": loop,
    }
    print(json.dumps(report))
    if output is not None:
        with wave.open(str(output), "wb") as target:
            target.setnchannels(channels)
            target.setsampwidth(2)
            target.setframerate(rate)
            target.writeframes(data[: frames * channels * 2])


if __name__ == "__main__":
    main(sys.argv[1:])
