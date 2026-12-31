from pathlib import Path

import pytest

from muteinous.infrastructure.platform.linux_volumes import (
    _device_problem,
    _matching_mounts,
    _mount_problem,
)
from muteinous.infrastructure.platform.macos_volumes import (
    MNT_LOCAL,
    MNT_REMOVABLE,
    apfs_problem,
)

pytestmark = pytest.mark.portable


def _mount(fstype: str, options: str = "rw") -> str:
    return f"42 1 8:1 / /mount {options} - {fstype} /dev/fake rw"


def test_mountinfo_accepts_ext4_and_refuses_other_or_missing_filesystems() -> None:
    assert _matching_mounts(_mount("ext4"), "8:1") == [("ext4", {"rw"})]
    assert _mount_problem(_matching_mounts(_mount("ext4"), "8:1")) is None
    for fstype in (
        "tmpfs",
        "vfat",
        "exfat",
        "ntfs3",
        "fuse",
        "nfs",
        "cifs",
        "overlay",
        "xfs",
        "btrfs",
        "zfs",
        "ext2",
        "ext3",
    ):
        assert _mount_problem(_matching_mounts(_mount(fstype), "8:1")) is not None
    assert _mount_problem(_matching_mounts(_mount("btrfs"), "8:2")) is not None
    assert (
        _mount_problem(_matching_mounts(_mount("ext4") + "\n" + _mount("tmpfs"), "8:1"))
        is not None
    )


def test_mountinfo_detects_barrier_disabling_options() -> None:
    assert (
        _mount_problem(_matching_mounts(_mount("ext4", "rw,nobarrier"), "8:1"))
        is not None
    )
    assert (
        _mount_problem(_matching_mounts(_mount("ext4", "rw,barrier=0"), "8:1"))
        is not None
    )


def test_device_walk_refuses_removable_disk_and_slave(tmp_path: Path) -> None:
    disk = tmp_path / "disk"
    disk.mkdir()
    (disk / "removable").write_text("0", encoding="ascii")
    device = disk / "partition1"
    device.mkdir()
    (device / "partition").write_text("1", encoding="ascii")
    (disk / "slaves").mkdir()
    slave = disk / "slaves" / "backing"
    slave.mkdir()
    (slave / "removable").write_text("0", encoding="ascii")
    (slave / "slaves").mkdir()
    assert _device_problem(device) is None
    (disk / "removable").write_text("1", encoding="ascii")
    assert _device_problem(device) is not None
    (disk / "removable").write_text("0", encoding="ascii")
    (slave / "removable").write_text("1", encoding="ascii")
    assert _device_problem(device) is not None


def test_device_mapper_walks_partition_slaves_and_checks_backing_disk(
    tmp_path: Path,
) -> None:
    mapper = tmp_path / "dm-0"
    mapper.mkdir()
    (mapper / "removable").write_text("0", encoding="ascii")
    slaves = mapper / "slaves"
    slaves.mkdir()
    slave_link = slaves / "partition1"
    slave_link.mkdir()
    disk = tmp_path / "backing-disk"
    disk.mkdir()
    partition = disk / "partition1"
    partition.mkdir()
    (partition / "partition").write_text("1", encoding="ascii")
    (disk / "removable").write_text("0", encoding="ascii")
    (disk / "slaves").mkdir()
    resolved = {slave_link: partition}

    def resolve(path: Path) -> Path:
        return resolved.get(path, path.resolve(strict=True))

    assert _device_problem(mapper, resolve) is None
    (disk / "removable").write_text("1", encoding="ascii")
    assert _device_problem(mapper, resolve) is not None


def test_device_walk_refuses_missing_disk_slaves_directory(tmp_path: Path) -> None:
    disk = tmp_path / "disk"
    disk.mkdir()
    (disk / "removable").write_text("0", encoding="ascii")
    with pytest.raises(OSError):
        _device_problem(disk)


def test_device_walk_refuses_unreadable_sysfs(tmp_path: Path) -> None:
    device = tmp_path / "device"
    device.mkdir()
    with pytest.raises(OSError):
        _device_problem(device)


def test_macos_decision_accepts_only_local_nonremovable_apfs() -> None:
    assert apfs_problem("apfs", MNT_LOCAL) is None
    for fstype, flags in (
        ("hfs", MNT_LOCAL),
        ("apfs", 0),
        ("apfs", MNT_LOCAL | MNT_REMOVABLE),
    ):
        assert apfs_problem(fstype, flags) is not None
