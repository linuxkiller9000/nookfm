"""POSIX permissions, ownership inspection, and safe chmod helpers."""

from __future__ import annotations

import os
import stat

try:
    import grp
except ImportError:  # Windows has no grp module
    grp = None  # type: ignore[assignment]

try:
    import pwd
except ImportError:  # Windows has no pwd module
    pwd = None  # type: ignore[assignment]
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PermissionInfo:
    mode: int
    octal_str: str
    symbolic_str: str
    owner: str
    group: str
    uid: int
    gid: int
    is_executable: bool
    user_read: bool
    user_write: bool
    user_exec: bool
    group_read: bool
    group_write: bool
    group_exec: bool
    other_read: bool
    other_write: bool
    other_exec: bool


def read_permissions(path: Path) -> PermissionInfo:
    st = path.lstat()
    mode = stat.S_IMODE(st.st_mode)
    owner = str(st.st_uid)
    if pwd is not None:
        try:
            owner = pwd.getpwuid(st.st_uid).pw_name
        except KeyError:
            pass
    group = str(st.st_gid)
    if grp is not None:
        try:
            group = grp.getgrgid(st.st_gid).gr_name
        except KeyError:
            pass
    return PermissionInfo(
        mode=mode,
        octal_str=f"{mode:04o}",
        symbolic_str=stat.filemode(st.st_mode),
        owner=owner,
        group=group,
        uid=st.st_uid,
        gid=st.st_gid,
        is_executable=bool(mode & stat.S_IXUSR),
        user_read=bool(mode & stat.S_IRUSR),
        user_write=bool(mode & stat.S_IWUSR),
        user_exec=bool(mode & stat.S_IXUSR),
        group_read=bool(mode & stat.S_IRGRP),
        group_write=bool(mode & stat.S_IWGRP),
        group_exec=bool(mode & stat.S_IXGRP),
        other_read=bool(mode & stat.S_IROTH),
        other_write=bool(mode & stat.S_IWOTH),
        other_exec=bool(mode & stat.S_IXOTH),
    )


def apply_mode(path: Path, mode: int) -> None:
    os.chmod(path, mode)


def set_executable(path: Path, executable: bool) -> int:
    st = path.stat()
    mode = stat.S_IMODE(st.st_mode)
    if executable:
        new_mode = mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    else:
        new_mode = mode & ~(stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    os.chmod(path, new_mode)
    return new_mode
