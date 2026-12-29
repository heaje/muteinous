"""Generate and check the pinned Cargo third-party notice bundle."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

VERSION = "0.8.4"
ROOT = Path(__file__).resolve().parents[1] / "native" / "oozextract"
OUTPUT = ROOT / "THIRD-PARTY-NOTICES.txt"
HEADER = f"""Muteinous oozextract binding — third-party notices

Generated using cargo-about {VERSION} from Cargo.lock for Windows x86_64 and Linux
x86_64. `oozextract` 0.5.8 declares MIT in Cargo metadata, but is treated as
GPL-3.0-or-later under the D168 exception because it ports GPL-3.0-or-later
ooz. Its own declared MIT notice remains included below. Its README attributes
the work as: “Ported from zao's fork of https://github.com/zao/ooz of
https://github.com/powzix/ooz”.

"""


def rendered() -> bytes:
    executable = shutil.which("cargo-about")
    if executable is None:
        raise RuntimeError(
            f"cargo-about {VERSION} is required; install with "
            f"cargo install cargo-about --locked --version {VERSION}"
        )
    version = subprocess.check_output(
        [executable, "--version"], text=True, encoding="utf-8"
    ).strip()
    if version != f"cargo-about {VERSION}":
        raise RuntimeError(f"Expected cargo-about {VERSION}, found {version}")
    template = ROOT / "about.hbs"
    with tempfile.TemporaryDirectory(prefix="oozextract-notices-") as temporary:
        destination = Path(temporary) / "generated.txt"
        subprocess.run(
            [
                executable,
                "generate",
                "--locked",
                "--fail",
                "--config",
                str(ROOT / "about.toml"),
                str(template),
                "--manifest-path",
                str(ROOT / "Cargo.toml"),
                "--output-file",
                str(destination),
            ],
            cwd=ROOT,
            check=True,
        )
        generated = destination.read_bytes()
    return (HEADER.encode("utf-8") + generated).replace(b"\r\n", b"\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = rendered()
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_bytes() != data:
            raise SystemExit("THIRD-PARTY-NOTICES.txt is stale; run task notices")
        print("Third-party notices are current")
        return
    OUTPUT.write_bytes(data)
    print(f"Generated {OUTPUT}")


if __name__ == "__main__":
    main()
