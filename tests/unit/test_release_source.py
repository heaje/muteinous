"""Release source archive contracts with real Git and controlled Cargo."""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from scripts import release_source

pytestmark = pytest.mark.portable


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    result = subprocess.run(
        [
            "git",
            "-c",
            "core.autocrlf=false",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "user.name=Release source test",
            "-c",
            "user.email=release-source@example.invalid",
            *args,
        ],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def test_main_builds_and_offline_verifies_requested_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repository"
    binding = root / "native" / "oozextract"
    (binding / "src").mkdir(parents=True)
    (binding / "Cargo.toml").write_text("[package]\nname='sample'\n", encoding="utf-8")
    (binding / "src" / "lib.rs").write_bytes(b"pub fn value() -> u8 { 1 }\n")
    (root / "LICENSE").write_text("license\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "first")
    requested_sha = _git(root, "rev-parse", "HEAD")

    (binding / "src" / "lib.rs").write_bytes(b"pub fn value() -> u8 { 2 }\n")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "later")
    (root / "untracked.txt").write_text("not archived\n", encoding="utf-8")

    output = tmp_path / "source.tar.gz"
    observed: dict[str, object] = {}

    def fake_run(
        args: list[str], *, cwd: Path, env: dict[str, str] | None = None
    ) -> str:
        if args[:2] == ["cargo", "vendor"]:
            vendor = cwd / "vendor"
            vendor.mkdir()
            (vendor / "vendored.txt").write_bytes(b"vendored\n")
            observed["vendor_cwd"] = cwd
            return '[source.crates-io]\nreplace-with = "vendored-sources"\n'
        assert args[:3] == ["cargo", "build", "--release"]
        assert "--offline" in args
        assert "--locked" in args
        assert env is not None
        manifest = Path(args[args.index("--manifest-path") + 1])
        observed["build_cwd"] = cwd
        observed["manifest"] = manifest
        observed["offline"] = env["CARGO_NET_OFFLINE"]
        observed["cargo_home"] = Path(env["CARGO_HOME"])
        observed["build_vendor"] = (cwd / "vendor" / "vendored.txt").read_text(
            encoding="utf-8"
        )
        observed["build_config"] = (cwd / ".cargo" / "config.toml").read_text(
            encoding="utf-8"
        )
        return ""

    monkeypatch.setattr(release_source, "run", fake_run)
    monkeypatch.setattr(
        release_source, "__file__", str(root / "scripts" / "release_source.py")
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["release_source.py", "--sha", requested_sha, "--output", str(output)],
    )
    release_source.main()

    with tarfile.open(output, "r:gz") as archive:
        entries = {}
        for member in archive.getmembers():
            if member.isfile():
                content = archive.extractfile(member)
                assert content is not None
                entries[member.name] = content.read()
    assert all(
        name.startswith("muteinous-source/") and "\\" not in name for name in entries
    )
    assert (
        entries["muteinous-source/native/oozextract/src/lib.rs"]
        == b"pub fn value() -> u8 { 1 }\n"
    )
    assert (
        entries["muteinous-source/native/oozextract/vendor/vendored.txt"]
        == b"vendored\n"
    )
    config = entries["muteinous-source/native/oozextract/.cargo/config.toml"].decode()
    assert config == '[source.crates-io]\nreplace-with = "vendored-sources"\n'
    assert "muteinous-source/untracked.txt" not in entries
    assert observed["offline"] == "true"
    manifest = observed["manifest"]
    build_cwd = observed["build_cwd"]
    cargo_home = observed["cargo_home"]
    vendor_cwd = observed["vendor_cwd"]
    assert isinstance(manifest, Path)
    assert isinstance(build_cwd, Path)
    assert isinstance(cargo_home, Path)
    assert isinstance(vendor_cwd, Path)
    assert manifest == build_cwd / "Cargo.toml"
    assert build_cwd != vendor_cwd
    assert cargo_home != Path(os.environ.get("CARGO_HOME", ""))
    assert observed["build_vendor"] == "vendored\n"
    assert observed["build_config"] == config


def test_build_source_refuses_existing_output_unchanged(tmp_path: Path) -> None:
    output = tmp_path / "existing.tar.gz"
    output.write_bytes(b"preserve")

    with pytest.raises(RuntimeError):
        release_source.build_source(tmp_path, "unused", output)

    assert output.read_bytes() == b"preserve"


def test_run_fails_when_command_exits_nonzero(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        release_source.run(
            [sys.executable, "-c", "raise SystemExit(1)"],
            cwd=tmp_path,
        )
