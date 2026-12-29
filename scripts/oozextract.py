"""Build and test the optional oozextract binding."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tomllib
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

WINGET_BUILDTOOLS = (
    "winget install --id Microsoft.VisualStudio.BuildTools --override "
    '"--passive --wait --add Microsoft.VisualStudio.Workload.VCTools '
    '--includeRecommended"'
)


def run(args: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    subprocess.run(args, cwd=cwd, env=env, check=True)


def rust_version(root: Path) -> str:
    channel = tomllib.loads(
        (root / "native" / "oozextract" / "rust-toolchain.toml").read_text(
            encoding="utf-8"
        )
    )["toolchain"]["channel"]
    if not isinstance(channel, str):
        raise RuntimeError("Expected a string Rust toolchain channel")
    return channel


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

    root = Path(__file__).resolve().parents[1]
    pinned_rust = rust_version(root)
    result = subprocess.run(
        ["rustup", "toolchain", "list"], capture_output=True, text=True, check=True
    )
    if not any(
        line.split()[0].startswith(pinned_rust) for line in result.stdout.splitlines()
    ):
        raise RuntimeError(
            f"Pinned Rust toolchain is missing. Install it with:\n"
            f"rustup toolchain install {pinned_rust}"
        )


def scm_version(root: Path) -> str:
    return subprocess.check_output(
        [sys.executable, "-m", "setuptools_scm"], cwd=root, text=True
    ).strip()


def build(root: Path) -> None:
    require_windows_tools()
    stage, version = stage_package(root)
    output = root / "dist" / "oozextract"

    output.mkdir(parents=True, exist_ok=True)
    for old_wheel in output.glob("muteinous_oozextract-*-win_amd64.whl"):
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
    wheels = list(output.glob("muteinous_oozextract-*-win_amd64.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"Expected one binding wheel in {output}")
    verify_wheel_version(wheels[0], version)
    print(f"Built {wheels[0].name}; setuptools-scm version {version}", flush=True)


def stage_package(root: Path) -> tuple[Path, str]:
    version = scm_version(root)
    source = root / "native" / "oozextract"
    stage = root / "build" / "oozextract" / "package"
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(
        source,
        stage,
        ignore=shutil.ignore_patterns("target", "*.pyd", "*.so", "__pycache__"),
    )
    for name in ("LICENSE", "NOTICE"):
        shutil.copy2(root / name, stage / name)
    config_path = stage / "pyproject.toml"
    text = config_path.read_text(encoding="utf-8")
    config = tomllib.loads(text)
    if config["project"].get("dynamic") != ["version"]:
        raise RuntimeError("Expected the binding project version to be dynamic")
    config_path.write_text(
        text.replace('dynamic = ["version"]', f'version = "{version}"', 1),
        encoding="utf-8",
        newline="\n",
    )
    return stage, version


def verify_wheel_version(wheel: Path, version: str) -> None:
    root = Path(__file__).resolve().parents[1]
    with ZipFile(wheel) as archive:
        (metadata_name,) = (
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        )
        metadata_bytes = archive.read(metadata_name)
        metadata = BytesParser().parsebytes(metadata_bytes)
        names = set(archive.namelist())
        prefix = metadata_name.removesuffix("METADATA")
        expected = {
            "LICENSE": root / "LICENSE",
            "NOTICE": root / "NOTICE",
            "LICENSE-GPL-3.0.txt": root
            / "native"
            / "oozextract"
            / "LICENSE-GPL-3.0.txt",
            "THIRD-PARTY-NOTICES.txt": root
            / "native"
            / "oozextract"
            / "THIRD-PARTY-NOTICES.txt",
        }
        if metadata["License-Expression"] != "Apache-2.0 AND GPL-3.0-or-later":
            raise RuntimeError("Binding wheel has incorrect license expression")
        if set(metadata.get_all("License-File", [])) != set(expected):
            raise RuntimeError("Binding wheel has incorrect license-file metadata")
        for filename, source in expected.items():
            packaged = f"{prefix}licenses/{filename}"
            if packaged not in names or archive.read(packaged) != source.read_bytes():
                raise RuntimeError(f"Binding wheel has missing or incorrect {filename}")
    if metadata["Version"] != version:
        raise RuntimeError(
            f"Binding wheel version does not match setuptools-scm: {version}"
        )


def docker_available() -> None:
    if shutil.which("docker") is None:
        raise RuntimeError(
            "Docker is required for Linux oozextract builds. On Windows install it with:\n"
            "winget install --id Docker.DockerDesktop"
        )
    result = subprocess.run(
        ["docker", "info"], capture_output=True, text=True, check=False
    )
    if result.returncode:
        raise RuntimeError(
            "Docker is unavailable or its engine is stopped. Start Docker Desktop and retry. "
            "On Windows, install with: winget install --id Docker.DockerDesktop"
        )


def linux_builder_image(root: Path) -> tuple[Path, str, str]:
    docker_available()
    stage, version = stage_package(root)
    requirements = stage / "build-requirements.txt"
    run(
        [
            "uv",
            "export",
            "--locked",
            "--only-group",
            "dev",
            "--no-emit-project",
            "--format",
            "requirements-txt",
            "--output-file",
            str(requirements),
        ],
        cwd=root,
    )
    dockerfile = root / "native" / "oozextract" / "Dockerfile"
    toolchain = rust_version(root)
    image = "muteinous-oozextract-linux"
    run(
        [
            "docker",
            "build",
            "--file",
            str(dockerfile),
            "--target",
            "builder",
            "--tag",
            image,
            "--build-arg",
            f"RUST_VERSION={toolchain}",
            str(stage),
        ],
        cwd=root,
    )
    return stage, version, toolchain


def linux_build(root: Path) -> None:
    stage, version, toolchain = linux_builder_image(root)
    dockerfile = root / "native" / "oozextract" / "Dockerfile"
    output = root / "dist" / "oozextract"
    output.mkdir(parents=True, exist_ok=True)
    for wheel in output.glob("muteinous_oozextract-*-manylinux*.whl"):
        wheel.unlink()
    export = root / "build" / "oozextract" / "linux-wheel-export"
    if export.exists():
        shutil.rmtree(export)
    export.mkdir(parents=True)
    run(
        [
            "docker",
            "build",
            "--file",
            str(dockerfile),
            "--target",
            "wheel-export",
            "--build-arg",
            f"RUST_VERSION={toolchain}",
            "--output",
            f"type=local,dest={export.resolve()}",
            str(stage),
        ],
        cwd=root,
    )
    wheels = list(export.glob("muteinous_oozextract-*-manylinux_2_28_x86_64.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"Expected one Linux binding wheel in {export}")
    verify_wheel_version(wheels[0], version)
    shutil.move(str(wheels[0]), output / wheels[0].name)


def linux_test(root: Path) -> None:
    wheels = list(
        (root / "dist" / "oozextract").glob(
            "muteinous_oozextract-*-manylinux_2_28_x86_64.whl"
        )
    )
    if len(wheels) != 1:
        raise RuntimeError(
            "Build the Linux binding first with task build-oozextract-linux"
        )
    linux_builder_image(root)
    run(
        [
            "docker",
            "run",
            "--pull=never",
            "--rm",
            "--env",
            f"WHEEL_NAME={wheels[0].name}",
            "--volume",
            f"{wheels[0].parent.resolve()}:/wheels:ro",
            "--volume",
            f"{(root / 'native' / 'oozextract' / 'tests').resolve()}:/tests:ro",
            "muteinous-oozextract-linux",
            "bash",
            "-c",
            'python -m pip install --no-deps "/wheels/${WHEEL_NAME}" && '
            "python -m pytest -q -p no:cacheprovider --ignore=/tests/test_archive_reading.py /tests",
        ],
        cwd=root,
    )


def test(root: Path) -> None:
    wheels = list(
        (root / "dist" / "oozextract").glob("muteinous_oozextract-*-win_amd64.whl")
    )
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
    if len(sys.argv) != 2 or sys.argv[1] not in {
        "build",
        "test",
        "build-linux",
        "test-linux",
    }:
        raise SystemExit("usage: oozextract.py {build|test|build-linux|test-linux}")
    if sys.argv[1] == "build":
        build(root)
    elif sys.argv[1] == "test":
        test(root)
    elif sys.argv[1] == "build-linux":
        linux_build(root)
    else:
        linux_test(root)


if __name__ == "__main__":
    main()
