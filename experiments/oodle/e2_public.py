"""Compare isolated Oodle decoders on the pinned public vectors."""

import ctypes
import json
import os
import platform
import queue
import random
import struct
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMP_ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Temp/opencode/oodle65"
DATA = Path(os.environ.get("OODLE65_VECTORS", str(TEMP_ROOT / "vectors")))
PYTHON = Path(
    os.environ.get("OODLE65_PYTHON", str(TEMP_ROOT / "venv-pyooz/Scripts/python.exe"))
)
RUST_EXE = Path(
    os.environ.get(
        "OODLE65_RUST_COMPARE",
        str(TEMP_ROOT / "rust/target/release/rust_compare.exe"),
    )
)
CAP_OUT = 128 * 1024 * 1024
CAP_IN = 32 * 1024 * 1024
REQUEST = struct.Struct("<Qq")
RESPONSE = struct.Struct("<cQd")
SEED = 0xE265


def exact(stream, size):
    data = bytearray()
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            raise EOFError("worker closed response")
        data.extend(chunk)
    return bytes(data)


def command_for(decoder):
    if decoder == "pyooz":
        return [str(PYTHON), "-I", str(ROOT / "decode_child.py")]
    if decoder in {"oozextract", "lztans"}:
        return [str(RUST_EXE), decoder]
    if decoder in {"timeout_stub", "stub_decoder"}:
        mode = "stall" if decoder == "timeout_stub" else "respond"
        return [sys.executable, "-I", str(ROOT / "timeout_child.py"), mode]
    raise ValueError(f"unknown decoder: {decoder}")


class Client:
    def __init__(self, decoder, timeout=30):
        self.decoder = decoder
        self.timeout = timeout
        self.process = subprocess.Popen(
            command_for(decoder),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        if exact(self.process.stdout, 1) != b"H":
            raise RuntimeError("worker omitted hello")
        hello_size = struct.unpack("<I", exact(self.process.stdout, 4))[0]
        self.hello = json.loads(exact(self.process.stdout, hello_size))
        if not isinstance(self.hello.get("pid"), int):
            raise RuntimeError("worker hello omitted pid")
        if decoder == "pyooz" and not isinstance(self.hello.get("python"), str):
            raise RuntimeError("pyooz hello omitted python version")
        if decoder != "pyooz" and "python" in self.hello:
            raise RuntimeError("Rust hello unexpectedly included python version")
        self.child_handle = ctypes.windll.kernel32.OpenProcess(
            0x00100001 | 0x00001000, False, self.hello["pid"]
        )
        self.cancelled = threading.Event()
        self.write_lock = threading.Lock()

    def _kill_pid(self):
        kernel = ctypes.windll.kernel32
        if self.child_handle:
            kernel.TerminateProcess(self.child_handle, 0xC000013A)
            kernel.WaitForSingleObject(self.child_handle, 3000)
        if self.process.poll() is None:
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)

    def kill(self):
        self.cancelled.set()
        self._kill_pid()

    def child_gone(self):
        return bool(
            self.child_handle
            and ctypes.windll.kernel32.WaitForSingleObject(self.child_handle, 0) == 0
        )

    def child_exit_code(self):
        code = ctypes.c_ulong()
        if self.child_handle and ctypes.windll.kernel32.GetExitCodeProcess(
            self.child_handle, ctypes.byref(code)
        ):
            if code.value != 259:
                return code.value
        return None

    def _write(self, input_size, output_size, compressed=b""):
        with self.write_lock:
            self.process.stdin.write(REQUEST.pack(input_size, output_size) + compressed)
            self.process.stdin.flush()

    def _response(self):
        status, size, seconds = RESPONSE.unpack(
            exact(self.process.stdout, RESPONSE.size)
        )
        return status, exact(self.process.stdout, size) if size else b"", seconds

    def raw(self, input_size, output_size, compressed=b""):
        self._write(input_size, output_size, compressed)
        status, output, seconds = self._response()
        return {"status": status, "output": output, "decode_seconds": seconds}

    def decode(self, compressed, length, sent_event=None):
        if length <= 0 or length > CAP_OUT:
            return {"status": "refused", "error": "output length cap"}
        if len(compressed) > CAP_IN:
            return {"status": "refused", "error": "input length cap"}
        try:
            self._write(len(compressed), length, compressed)
            if sent_event:
                sent_event.set()
            result = queue.Queue()

            def read_response():
                try:
                    result.put(self._response())
                except BaseException as error:
                    result.put(error)

            threading.Thread(target=read_response, daemon=True).start()
            response = result.get(timeout=self.timeout)
            if isinstance(response, BaseException):
                raise response
            status, output, seconds = response
            if self.cancelled.is_set():
                return {"status": "cancelled", "output": b"", "decode_seconds": None}
            labels = {b"O": "output", b"E": "error", b"R": "refused", b"P": "panicked"}
            return {
                "status": labels.get(status, "crashed"),
                "output": output,
                "decode_seconds": seconds,
            }
        except queue.Empty:
            self._kill_pid()
            return {"status": "timeout", "error": "deadline"}
        except Exception as error:
            return {
                "status": "cancelled" if self.cancelled.is_set() else "crashed",
                "error": type(error).__name__,
                "exit_code": self.process.poll(),
            }

    def close(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            self.process.wait(timeout=3)
        if self.child_handle:
            ctypes.windll.kernel32.CloseHandle(self.child_handle)
            self.child_handle = None


def working_set(pid):
    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    handle = ctypes.windll.kernel32.OpenProcess(0x0400, False, pid)
    if not handle:
        return None
    try:
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(counters), counters.cb
        )
        return counters.PeakWorkingSetSize if ok else None
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def decode_payload(vector):
    full = (DATA / vector["compressed"]).read_bytes()
    header_size = 4 if len(full) >= 5 and full[4] == 0x8C else 8
    return full[header_size:]


def make_cases(vectors):
    """Generate all malformed bytes once, independent of decoder outcomes."""
    rng = random.Random(SEED)
    cases = {}
    for vector in vectors:
        compressed = decode_payload(vector)
        expected = (DATA / vector["expected"]).read_bytes()
        entries = []
        truncations = sorted({0, 1, len(compressed) // 2, max(0, len(compressed) - 1)})
        entries.extend(
            ("truncated", compressed[:cut], len(expected)) for cut in truncations
        )
        entries.append(("length_too_small", compressed, max(1, len(expected) - 1)))
        entries.extend(
            ("length_too_large", compressed, size)
            for size in (len(expected) + 1, len(expected) + 65536, len(expected) * 2)
        )
        if vector["name"] == "dickens":
            for index in range(200):
                changed = bytearray(compressed)
                position = rng.randrange(len(changed))
                if index % 2:
                    changed[position] ^= 1 << rng.randrange(8)
                else:
                    changed[position] = rng.randrange(256)
                entries.append(("mutation", bytes(changed), len(expected)))
        entries.extend(
            (
                (
                    "random_or_zlib",
                    bytes(rng.randrange(256) for _ in range(256)),
                    len(expected),
                ),
                ("random_or_zlib", zlib.compress(b"not oodle" * 32), len(expected)),
            )
        )
        cases[(vector["name"], vector["codec"])] = entries
    return cases


def outcome(result, expected, expected_length=None):
    if result["status"] != "output":
        return result["status"]
    output = result["output"]
    if output == expected:
        return "equal"
    if expected_length is not None and output == expected[:expected_length]:
        return "prefix_of_original"
    return "wrong"


def increment(mapping, key, amount=1):
    mapping[key] = mapping.get(key, 0) + amount


def run_bad_cases(decoder, entries, expected):
    counts = {
        kind: {}
        for kind in (
            "truncated",
            "length_too_small",
            "length_too_large",
            "mutation",
            "random_or_zlib",
        )
    }
    crashes = {}
    truncated_refusals = []
    client = Client(decoder)
    peak = working_set(client.hello["pid"])
    for kind, payload, length in entries:
        result = client.decode(payload, length)
        found = outcome(
            result, expected, length if kind == "length_too_small" else None
        )
        increment(counts[kind], found)
        if kind == "truncated":
            truncated_refusals.append(result["status"] in {"refused", "error"})
        if found == "crashed":
            code = client.child_exit_code()
            increment(crashes, "unavailable" if code is None else f"0x{code:08X}")
        peak = max(peak or 0, working_set(client.hello["pid"]) or 0) or peak
        if client.child_gone():
            client.close()
            client = Client(decoder)
            peak = max(peak or 0, working_set(client.hello["pid"]) or 0) or peak
    client.close()
    return counts, crashes, all(truncated_refusals), peak


def child_refusal_tests(decoder):
    tests = {}
    for name, input_size, output_size in (
        ("negative_output", 0, -1),
        ("oversize_output", 0, CAP_OUT + 1),
        ("oversize_input", CAP_IN + 1, 1),
    ):
        client = Client(decoder)
        try:
            raw = client.raw(input_size, output_size)
            tests[name] = "refused" if raw["status"] == b"R" else "unexpected"
        except Exception as error:
            tests[name] = f"failed:{type(error).__name__}"
        client.kill()
        client.close()
    return tests


def interruption_test(decoder, vector, expected):
    payload = decode_payload(vector)
    client = Client(decoder, timeout=60)
    sent = threading.Event()
    result_box = {}
    thread = threading.Thread(
        target=lambda: result_box.update(client.decode(payload, len(expected), sent))
    )
    thread.start()
    sent.wait(timeout=5)
    time.sleep(0.01)
    client.kill()
    thread.join(timeout=5)
    result = result_box or {"status": "parent_thread_timeout"}
    gone = client.child_gone()
    client.close()
    replacement = Client(decoder, timeout=60)
    replacement_result = replacement.decode(payload, len(expected))
    replacement_ok = (
        replacement_result.get("status") == "output"
        and replacement_result.get("output") == expected
    )
    replacement.close()
    return {
        "parent_reported": result["status"],
        "child_gone": gone,
        "replacement_child_works": replacement_ok,
    }


def timeout_test(decoder, compressed, expected, deadline=1.0):
    client = Client("timeout_stub", timeout=deadline)
    started = time.perf_counter()
    result = client.decode(compressed, len(expected))
    elapsed = time.perf_counter() - started
    gone = client.child_gone()
    client.close()

    replacement = Client(decoder, timeout=60)
    replacement_result = replacement.decode(compressed, len(expected))
    replacement_ok = (
        replacement_result.get("status") == "output"
        and replacement_result.get("output") == expected
    )
    replacement.close()
    return {
        "parent_reported": result["status"],
        "deadline_seconds": deadline,
        "elapsed_seconds": round(elapsed, 6),
        "child_gone": gone,
        "replacement_child_works": replacement_ok,
    }


def main(decoder):
    vectors = json.loads((ROOT / "vectors.json").read_text())
    all_cases = make_cases(vectors)
    report = {
        "experiment": "E2" if decoder == "pyooz" else "E4",
        "decoder": decoder,
        "parent_python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_logical": os.cpu_count(),
        "wheel_sha256": "9c0f22b8bec3277f807215a6256bdc6b77375e4d01067dfb580422c35b1d2d65",
        "valid_vectors": [],
        "extras": [],
        "codec_totals": {},
        "refusal_tests": {},
        "seed": SEED,
        "unsupported_codecs": ["lzna", "bitknit"] if decoder == "lztans" else [],
    }
    for vector in vectors:
        compressed = decode_payload(vector)
        expected = (DATA / vector["expected"]).read_bytes()
        client = Client(decoder)
        result = client.decode(compressed, len(expected))
        output = result.get("output", b"")
        counts, crashes, truncated_refused, bad_peak = run_bad_cases(
            decoder, all_cases[(vector["name"], vector["codec"])], expected
        )
        pid = client.hello["pid"]
        peak = max(working_set(pid) or 0, bad_peak or 0) or None
        seconds = 0.0
        repetitions = 0
        for _ in range(10):
            repeated = client.decode(compressed, len(expected))
            if repeated.get("status") != "output" or repeated.get("output") != expected:
                break
            seconds += repeated["decode_seconds"]
            repetitions += 1
        row = {
            "name": vector["name"],
            "codec": vector["codec"],
            "corpus": "extra" if vector.get("extra") else "silesia",
            "expected_length": len(expected),
            "valid_status": result["status"],
            "valid_match": result.get("status") == "output" and output == expected,
            "output_length": len(output) if result.get("status") == "output" else None,
            "bad_outcomes": counts,
            "truncated_always_refused": truncated_refused,
            "crash_exit_codes": crashes,
            "panics": sum(counts[kind].get("panicked", 0) for kind in counts),
            "throughput_repetitions": repetitions,
            "decoder_seconds_total": round(seconds, 6),
            "decoder_mb_s": round(len(expected) * repetitions / seconds / 1_000_000, 3)
            if seconds
            else None,
            "peak_working_set_bytes": peak,
        }
        client.close()
        target_rows = (
            report["extras"] if vector.get("extra") else report["valid_vectors"]
        )
        target_rows.append(row)
        total = report["codec_totals"].setdefault(
            vector["codec"],
            {
                "valid_vectors": 0,
                "valid_matches": 0,
                "outcomes_by_kind": {},
                "crash_exit_codes": {},
                "panics": 0,
                "peak_working_set_bytes": 0,
                "decoder_mb_s": [],
            },
        )
        total["valid_vectors"] += 1
        total["valid_matches"] += int(row["valid_match"])
        total["panics"] += row["panics"]
        if peak is not None:
            total["peak_working_set_bytes"] = max(total["peak_working_set_bytes"], peak)
        if row["decoder_mb_s"] is not None:
            total["decoder_mb_s"].append(row["decoder_mb_s"])
        for kind, outcomes in counts.items():
            by_kind = total["outcomes_by_kind"].setdefault(kind, {})
            for label, amount in outcomes.items():
                increment(by_kind, label, amount)
        for label, amount in crashes.items():
            increment(total["crash_exit_codes"], label, amount)

    refusal_client = Client(decoder)
    report["refusal_tests"]["parent"] = {
        "negative_output": refusal_client.decode(b"", -1)["status"],
        "oversize_output": refusal_client.decode(b"", CAP_OUT + 1)["status"],
        "oversize_input": refusal_client.decode(bytes(CAP_IN + 1), 1)["status"],
    }
    refusal_client.close()
    report["refusal_tests"]["child"] = child_refusal_tests(decoder)
    supported = ("lzna", "bitknit") if decoder == "lztans" else ()
    largest = max(
        (v for v in vectors if not v.get("extra") and v["codec"] not in supported),
        key=lambda v: v["expected_size"],
    )
    largest_expected = (DATA / largest["expected"]).read_bytes()
    report["cancellation"] = interruption_test(decoder, largest, largest_expected)
    report["timeout"] = timeout_test(decoder, decode_payload(largest), largest_expected)
    for total in report["codec_totals"].values():
        rates = total.pop("decoder_mb_s")
        total["mean_decoder_mb_s"] = (
            round(sum(rates) / len(rates), 3) if rates else None
        )
    if decoder == "pyooz":
        target = report
        output_name = "e2.json"
    else:
        output_name = "e4.json"
        path = ROOT / "results" / output_name
        previous = json.loads(path.read_text()) if path.exists() else {}
        decoders = previous.get("decoders", {})
        decoders[decoder] = report
        target = {"experiment": "E4", "decoders": decoders}
    (ROOT / "results" / output_name).write_text(json.dumps(target, indent=2) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: e2_public.py <pyooz|oozextract|lztans>")
    main(sys.argv[1])
