"""macOS local, non-removable APFS checks."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

MNT_REMOVABLE = 0x00000200
MNT_LOCAL = 0x00001000


def apfs_problem(fstypename: str, flags: int) -> str | None:
    if fstypename != "apfs":
        return f"Saved data needs a local APFS drive; this folder is on a {fstypename} filesystem."
    if not flags & MNT_LOCAL:
        return "Saved data needs a local APFS drive."
    if flags & MNT_REMOVABLE:
        return "Saved data needs a non-removable local APFS drive."
    return None


class _StatFS64(ctypes.Structure):
    _fields_ = [
        ("f_bsize", ctypes.c_uint32),
        ("f_iosize", ctypes.c_int32),
        ("f_blocks", ctypes.c_uint64),
        ("f_bfree", ctypes.c_uint64),
        ("f_bavail", ctypes.c_uint64),
        ("f_files", ctypes.c_uint64),
        ("f_ffree", ctypes.c_uint64),
        ("f_fsid", ctypes.c_int32 * 2),
        ("f_owner", ctypes.c_uint32),
        ("f_type", ctypes.c_uint32),
        ("f_flags", ctypes.c_uint32),
        ("f_fssubtype", ctypes.c_uint32),
        ("f_fstypename", ctypes.c_char * 16),
        ("f_mntonname", ctypes.c_char * 1024),
        ("f_mntfromname", ctypes.c_char * 1024),
        ("f_flags_ext", ctypes.c_uint32),
        ("f_reserved", ctypes.c_uint32 * 7),
    ]


def macos_volume_problem(path: Path) -> str | None:
    if sys.platform != "darwin":
        return "Cannot establish whether the saved-data volume is supported."
    libc = ctypes.CDLL(None, use_errno=True)
    call = getattr(libc, "statfs$INODE64", None) or libc.statfs
    call.argtypes = [ctypes.c_char_p, ctypes.POINTER(_StatFS64)]
    call.restype = ctypes.c_int
    result = _StatFS64()
    if call(os.fsencode(path), ctypes.byref(result)) != 0:
        raise OSError(ctypes.get_errno(), "statfs failed")
    return apfs_problem(result.f_fstypename.decode(), result.f_flags)
