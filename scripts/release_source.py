"""Create and qualify the corresponding-source archive for oozextract."""

from __future__ import annotations

import argparse
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path


def run(args: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        args, cwd=cwd, env=env, check=False, capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(
            f"{args[0]} {' '.join(args[1:])} failed ({result.returncode}): "
            f"{result.stderr.strip()} {result.stdout.strip()}"
        )
    return result.stdout


def build_source(root: Path, sha: str, output: Path) -> None:
    if output.exists():
        raise RuntimeError(f"Source output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="muteinous-source-") as temporary:
        source = Path(temporary) / "source"
        source.mkdir()
        archive = subprocess.Popen(
            ["git", "archive", "--format=tar", sha],
            cwd=root,
            stdout=subprocess.PIPE,
        )
        try:
            with tarfile.open(fileobj=archive.stdout, mode="r|") as tar:
                tar.extractall(source, filter="data")
        finally:
            if archive.stdout is not None:
                archive.stdout.close()
        if archive.wait() != 0:
            raise RuntimeError("git archive failed for release SHA")
        binding = source / "native" / "oozextract"
        config = run(
            [
                "cargo",
                "vendor",
                "--locked",
                "vendor",
            ],
            cwd=binding,
        )
        cargo_config = binding / ".cargo" / "config.toml"
        cargo_config.parent.mkdir(parents=True, exist_ok=True)
        cargo_config.write_text(config, encoding="utf-8", newline="\n")
        with tarfile.open(output, "w:gz") as tar:
            for path in sorted(source.rglob("*")):
                if path.is_file():
                    tar.add(
                        path,
                        arcname=str(
                            Path("muteinous-source") / path.relative_to(source)
                        ),
                    )
    with tempfile.TemporaryDirectory(prefix="muteinous-source-verify-") as temporary:
        extracted = Path(temporary)
        with tarfile.open(output, "r:gz") as tar:
            tar.extractall(extracted, filter="data")
        source_root = extracted / "muteinous-source"
        verify_offline(source_root, source_root / "native" / "oozextract")


def verify_offline(source: Path, binding: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="muteinous-cargo-home-") as home:
        env = {
            **os.environ,
            "CARGO_HOME": home,
            "CARGO_NET_OFFLINE": "true",
            "CARGO_TARGET_DIR": str(Path(home) / "target"),
        }
        run(
            [
                "cargo",
                "build",
                "--release",
                "--offline",
                "--locked",
                "--manifest-path",
                str(binding / "Cargo.toml"),
            ],
            cwd=binding,
            env=env,
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sha", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    build_source(root, args.sha, args.output)
    print(f"Created and offline-verified {args.output}")


if __name__ == "__main__":
    main()
