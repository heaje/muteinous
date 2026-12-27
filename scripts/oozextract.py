"""Build and test the optional Windows oozextract binding."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from zipfile import ZipFile

WINGET_BUILDTOOLS = (
    "winget install --id Microsoft.VisualStudio.BuildTools --override "
    '"--passive --wait --add Microsoft.VisualStudio.Workload.VCTools '
    '--includeRecommended"'
)
TOOLCHAIN_INSTALL = "rustup toolchain install 1.101.0"


def run(args: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    subprocess.run(args, cwd=cwd, env=env, check=True)


def require_windows_tools() -> None:
    if sys.platform != "win32":
        raise RuntimeError(
            "Linux building is a later step; this target currently builds on Windows only"
        )

    missing = [name for name in ("rustup", "cargo") if shutil.which(name) is None]
    if missing:
        install = "winget install --id Rustlang.Rustup"
        raise RuntimeError(
            f"Missing required Rust command(s): {', '.join(missing)}. Install with:\n"
            f"{install}\nOpen a new terminal and rerun the task."
        )

    vswhere = (
        Path(os.environ.get("ProgramFiles(x86)", ""))
        / "Microsoft Visual Studio"
        / "Installer"
        / "vswhere.exe"
    )
    if not vswhere.is_file():
        raise RuntimeError(
            "Visual Studio C++ Build Tools are missing. Install them with:\n"
            f"{WINGET_BUILDTOOLS}"
        )
    result = subprocess.run(
        [
            str(vswhere),
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode or not result.stdout.strip():
        raise RuntimeError(
            "Visual Studio C++ Build Tools are missing. Install them with:\n"
            f"{WINGET_BUILDTOOLS}"
        )

    result = subprocess.run(
        ["rustup", "toolchain", "list"], capture_output=True, text=True, check=True
    )
    if not any(
        line.split()[0].startswith("1.101.0") for line in result.stdout.splitlines()
    ):
        raise RuntimeError(
            f"Pinned Rust toolchain is missing. Install it with:\n{TOOLCHAIN_INSTALL}"
        )


def scm_version(root: Path) -> str:
    return subprocess.check_output(
        [sys.executable, "-m", "setuptools_scm"], cwd=root, text=True
    ).strip()


def build(root: Path) -> None:
    require_windows_tools()
    version = scm_version(root)
    source = root / "native" / "oozextract"
    stage = root / "build" / "oozextract" / "package"
    output = root / "dist" / "oozextract"
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(
        source,
        stage,
        ignore=shutil.ignore_patterns("target", "*.pyd", "__pycache__"),
    )

    config_path = stage / "pyproject.toml"
    text = config_path.read_text(encoding="utf-8")
    config = tomllib.loads(text)
    project = config["project"]
    if project.get("dynamic") != ["version"]:
        raise RuntimeError("Expected the binding project version to be dynamic")
    text = text.replace('dynamic = ["version"]', f'version = "{version}"', 1)
    config_path.write_text(text, encoding="utf-8", newline="\n")

    output.mkdir(parents=True, exist_ok=True)
    for old_wheel in output.glob("muteinous_oozextract-*.whl"):
        old_wheel.unlink()
    env = {
        **os.environ,
        "CARGO_TARGET_DIR": str(root / "build" / "oozextract" / "cargo"),
        "RUSTUP_AUTO_INSTALL": "0",
    }
    run(
        [
            sys.executable,
            "-m",
            "maturin",
            "build",
            "--release",
            "--locked",
            "--interpreter",
            sys.executable,
            "--out",
            str(output),
            "--manifest-path",
            str(stage / "Cargo.toml"),
        ],
        cwd=stage,
        env=env,
    )
    wheels = list(output.glob("muteinous_oozextract-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"Expected one binding wheel in {output}")
    with ZipFile(wheels[0]) as archive:
        (metadata_name,) = (
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        )
        metadata = archive.read(metadata_name).decode("utf-8")
    if f"Version: {version}\n" not in metadata:
        raise RuntimeError(
            f"Binding wheel version does not match setuptools-scm: {version}"
        )
    print(f"Built {wheels[0].name}; setuptools-scm version {version}", flush=True)


def test(root: Path) -> None:
    wheels = list((root / "dist" / "oozextract").glob("muteinous_oozextract-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError("Build the binding first with task build-oozextract")
    target = root / "build" / "oozextract" / "test-site"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            sys.executable,
            "--target",
            str(target),
            "--no-deps",
            "--offline",
            str(wheels[0]),
        ],
        cwd=root,
    )
    env = {**os.environ, "PYTHONPATH": str(target)}
    run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "native/oozextract/tests",
        ],
        cwd=root,
        env=env,
    )


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    if len(sys.argv) != 2 or sys.argv[1] not in {"build", "test"}:
        raise SystemExit("usage: oozextract.py {build|test}")
    if sys.argv[1] == "build":
        build(root)
    else:
        test(root)


if __name__ == "__main__":
    main()
