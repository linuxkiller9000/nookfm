"""Safe archive inspection, creation, and extraction with path-traversal and bomb guards."""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from nookfm.core.rust_bridge import load_rust_core
from nookfm.tasks.manager import TaskContext

# Conservative limits to guard against archive bombs on 6 GB RAM systems
DEFAULT_MAX_FILES = 50_000
DEFAULT_MAX_EXTRACTED_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB


class UnsafeArchiveError(ValueError):
    """Raised when an archive contains path traversal, symlink escape, or exceeds bomb limits."""


@dataclass(frozen=True)
class ArchiveMember:
    name: str
    size: int
    is_dir: bool


def _safe_resolve_member(dest_root: Path, member_name: str) -> Path:
    if not member_name or member_name.startswith("/") or "\\" in member_name:
        raise UnsafeArchiveError(f"Unsafe archive member path: {member_name!r}")
    norm = Path(member_name)
    if ".." in norm.parts:
        raise UnsafeArchiveError(f"Path traversal detected in archive member: {member_name!r}")
    target = (dest_root / norm).resolve()
    root_resolved = dest_root.resolve()
    try:
        target.relative_to(root_resolved)
    except ValueError as exc:
        raise UnsafeArchiveError(f"Archive member escapes destination directory: {member_name!r}") from exc
    return target


def detect_archive_format(path: Path) -> str:
    lower = path.name.lower()
    if lower.endswith((".tar.gz", ".tgz")):
        return "tar.gz"
    if lower.endswith((".tar.xz", ".txz")):
        return "tar.xz"
    if lower.endswith((".tar.bz2", ".tbz2")):
        return "tar.bz2"
    if lower.endswith(".tar"):
        return "tar"
    if lower.endswith(".zip"):
        return "zip"
    if lower.endswith(".7z"):
        return "7z"
    if lower.endswith(".rar"):
        return "rar"
    return ""


def archive_folder_name(archive_path: Path) -> str:
    """Return the clean folder name derived from an archive filename (handles .tar.gz, .zip, etc.)."""
    name = archive_path.name
    lower = name.lower()
    for suffix in (".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst", ".tgz", ".txz", ".tbz2", ".zip", ".tar", ".7z", ".rar"):
        if lower.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    return archive_path.stem or "extracted"


def resolve_extract_here_dir(archive_path: Path, parent_dir: Optional[Path] = None) -> Path:
    """Return destination folder named after the archive, disambiguating if a conflict exists."""
    base_parent = parent_dir if parent_dir is not None else archive_path.parent
    folder_name = archive_folder_name(archive_path)
    candidate = base_parent / folder_name
    if not candidate.exists():
        return candidate
    if candidate.is_dir():
        try:
            if not any(candidate.iterdir()):
                return candidate
        except OSError:
            pass
    idx = 1
    while True:
        alt = base_parent / f"{folder_name} ({idx})"
        if not alt.exists():
            return alt
        idx += 1


def available_archive_tools() -> dict[str, bool]:
    return {
        "zip": True,
        "tar": True,
        "tar.gz": True,
        "tar.xz": True,
        "7z": shutil.which("7z") is not None or shutil.which("7za") is not None,
        "rar": shutil.which("unrar") is not None or shutil.which("bsdtar") is not None,
    }


def list_archive(path: Path) -> list[ArchiveMember]:
    fmt = detect_archive_format(path)
    rs = load_rust_core()
    if rs is not None and fmt in ("zip", "tar", "tar.gz", "tgz"):
        raw = rs.list_archive_rs(str(path), fmt)
        return [ArchiveMember(name=m.name, size=int(m.size), is_dir=bool(m.is_dir)) for m in raw]
    members: list[ArchiveMember] = []
    if fmt == "zip":
        with zipfile.ZipFile(path, "r") as zf:
            for info in zf.infolist():
                members.append(
                    ArchiveMember(
                        name=info.filename,
                        size=info.file_size,
                        is_dir=info.is_dir(),
                    )
                )
        return members
    if fmt in ("tar", "tar.gz", "tar.xz", "tar.bz2"):
        with tarfile.open(path, "r:*") as tf:
            for info in tf.getmembers():
                members.append(
                    ArchiveMember(
                        name=info.name,
                        size=info.size,
                        is_dir=info.isdir(),
                    )
                )
        return members
    if fmt == "7z":
        exe = shutil.which("7z") or shutil.which("7za")
        if not exe:
            raise RuntimeError("7z/7za binary is not installed (Arch package: p7zip / 7zip)")
        proc = subprocess.run([exe, "l", "-slt", str(path)], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "Failed to list 7z archive")
        cur_name = ""
        cur_size = 0
        cur_dir = False
        for line in proc.stdout.splitlines():
            if line.startswith("Path = "):
                cur_name = line[7:]
            elif line.startswith("Size = "):
                try:
                    cur_size = int(line[7:])
                except ValueError:
                    cur_size = 0
            elif line.startswith("Folder = "):
                cur_dir = line[9:].strip() == "+"
            elif not line.strip() and cur_name:
                if cur_name != str(path):
                    members.append(ArchiveMember(name=cur_name, size=cur_size, is_dir=cur_dir))
                cur_name, cur_size, cur_dir = "", 0, False
        if cur_name and cur_name != str(path):
            members.append(ArchiveMember(name=cur_name, size=cur_size, is_dir=cur_dir))
        return members
    if fmt == "rar":
        exe = shutil.which("unrar")
        if not exe:
            raise RuntimeError("unrar is not installed (Arch package: unrar)")
        proc = subprocess.run([exe, "lb", str(path)], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "Failed to list RAR archive")
        for line in proc.stdout.splitlines():
            name = line.strip()
            if name:
                members.append(ArchiveMember(name=name, size=0, is_dir=name.endswith("/")))
        return members
    raise ValueError(f"Unsupported archive format: {path.name}")


def create_archive(
    sources: list[Path],
    output_path: Path,
    fmt: str,
    ctx: Optional[TaskContext] = None,
) -> Path:
    fmt = fmt.lower().lstrip(".")
    rs = load_rust_core()
    if rs is not None and ctx is None and fmt in ("zip", "tar", "tar.gz", "tgz"):
        out_str = rs.create_archive_rs([str(s) for s in sources], str(output_path), fmt)
        return Path(out_str)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f".tmp_{os.getpid()}_{output_path.name}")

    # Collect file list for accurate progress
    files_to_pack: list[tuple[Path, str]] = []
    for src in sources:
        if src.is_dir() and not src.is_symlink():
            base_parent = src.parent
            files_to_pack.append((src, src.name))
            for root, dirs, files in os.walk(src, followlinks=False):
                root_p = Path(root)
                for d in dirs:
                    dp = root_p / d
                    files_to_pack.append((dp, str(dp.relative_to(base_parent))))
                for f in files:
                    fp = root_p / f
                    files_to_pack.append((fp, str(fp.relative_to(base_parent))))
        else:
            files_to_pack.append((src, src.name))

    total = max(1, len(files_to_pack))
    try:
        if fmt == "zip":
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                for idx, (fp, arcname) in enumerate(files_to_pack, 1):
                    if ctx:
                        ctx.wait_if_paused()
                    if fp.is_dir() and not fp.is_symlink():
                        zf.writestr(arcname.rstrip("/") + "/", b"")
                    elif not fp.is_symlink():
                        zf.write(fp, arcname)
                    if ctx:
                        ctx.set_progress(idx / total, f"Packing {arcname}")
        elif fmt in ("tar", "tar.gz", "tgz", "tar.xz", "txz"):
            mode = {"tar": "w", "tar.gz": "w:gz", "tgz": "w:gz", "tar.xz": "w:xz", "txz": "w:xz"}[fmt]
            with tarfile.open(tmp_path, mode) as tf:
                for idx, (fp, arcname) in enumerate(files_to_pack, 1):
                    if ctx:
                        ctx.wait_if_paused()
                    if not fp.is_symlink():
                        tf.add(fp, arcname=arcname, recursive=False)
                    if ctx:
                        ctx.set_progress(idx / total, f"Packing {arcname}")
        elif fmt == "7z":
            exe = shutil.which("7z") or shutil.which("7za")
            if not exe:
                raise RuntimeError("7z/7za is not installed (Arch package: 7zip)")
            if ctx:
                ctx.set_progress(None, "Creating 7z archive...")
            args = [exe, "a", "-y", str(tmp_path)] + [str(s) for s in sources]
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if ctx:
                ctx.register_process(proc)
            _, err = proc.communicate()
            if ctx:
                ctx.unregister_process(proc)
            if proc.returncode != 0:
                raise RuntimeError(err.strip() or "7z creation failed")
        else:
            raise ValueError(f"Unsupported archive format: {fmt}")

        os.replace(tmp_path, output_path)
        return output_path
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def extract_archive(
    archive_path: Path,
    destination: Path,
    ctx: Optional[TaskContext] = None,
    max_files: int = DEFAULT_MAX_FILES,
    max_bytes: int = DEFAULT_MAX_EXTRACTED_BYTES,
) -> Path:
    fmt = detect_archive_format(archive_path)
    rs = load_rust_core()
    if rs is not None and ctx is None and fmt in ("zip", "tar", "tar.gz", "tgz"):
        try:
            out_dir = rs.extract_archive_rs(
                str(archive_path),
                str(destination),
                fmt,
                max_files=max_files,
                max_bytes=max_bytes,
            )
            return Path(out_dir)
        except ValueError as exc:
            raise UnsafeArchiveError(str(exc)) from exc
    destination.mkdir(parents=True, exist_ok=True)
    dest_root = destination.resolve()

    if fmt == "zip":
        with zipfile.ZipFile(archive_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_files:
                raise UnsafeArchiveError(f"Archive contains too many entries ({len(infos)} > {max_files})")
            total_uncompressed = sum(max(0, i.file_size) for i in infos)
            if total_uncompressed > max_bytes:
                raise UnsafeArchiveError("Archive exceeds maximum safe uncompressed size")
            total = max(1, len(infos))
            accumulated = 0
            for idx, info in enumerate(infos, 1):
                if ctx:
                    ctx.wait_if_paused()
                target = _safe_resolve_member(dest_root, info.filename)
                # Reject symlinks inside zip (unix external attr)
                unix_mode = info.external_attr >> 16
                if (unix_mode & 0o170000) == 0o120000:
                    raise UnsafeArchiveError(f"Symlink entry blocked for safety: {info.filename}")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src_f, target.open("wb") as dst_f:
                        while True:
                            chunk = src_f.read(65536)
                            if not chunk:
                                break
                            accumulated += len(chunk)
                            if accumulated > max_bytes:
                                raise UnsafeArchiveError("Archive bomb detected while extracting")
                            dst_f.write(chunk)
                if ctx:
                    ctx.set_progress(idx / total, f"Extracting {info.filename}")
        return destination

    if fmt in ("tar", "tar.gz", "tar.xz", "tar.bz2"):
        with tarfile.open(archive_path, "r:*") as tf:
            members = tf.getmembers()
            if len(members) > max_files:
                raise UnsafeArchiveError(f"Archive contains too many entries ({len(members)} > {max_files})")
            total_size = sum(max(0, m.size) for m in members)
            if total_size > max_bytes:
                raise UnsafeArchiveError("Archive exceeds maximum safe uncompressed size")
            total = max(1, len(members))
            for idx, member in enumerate(members, 1):
                if ctx:
                    ctx.wait_if_paused()
                target = _safe_resolve_member(dest_root, member.name)
                if member.issym() or member.islnk() or member.ischr() or member.isblk() or member.isfifo():
                    raise UnsafeArchiveError(f"Unsafe special/link entry blocked: {member.name}")
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    src_obj = tf.extractfile(member)
                    if src_obj is not None:
                        with src_obj, target.open("wb") as dst_f:
                            shutil.copyfileobj(src_obj, dst_f, length=65536)
                        try:
                            os.chmod(target, member.mode & 0o777)
                        except OSError:
                            pass
                if ctx:
                    ctx.set_progress(idx / total, f"Extracting {member.name}")
        return destination

    if fmt == "7z":
        exe = shutil.which("7z") or shutil.which("7za")
        if not exe:
            raise RuntimeError("7z/7za is not installed (Arch package: 7zip)")
        # Pre-validate paths
        for m in list_archive(archive_path):
            _safe_resolve_member(dest_root, m.name)
        if ctx:
            ctx.set_progress(None, "Extracting 7z archive...")
        proc = subprocess.Popen([exe, "x", "-y", f"-o{dest_root}", str(archive_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if ctx:
            ctx.register_process(proc)
        _, err = proc.communicate()
        if ctx:
            ctx.unregister_process(proc)
        if proc.returncode != 0:
            raise RuntimeError(err.strip() or "7z extraction failed")
        return destination

    if fmt == "rar":
        exe = shutil.which("unrar")
        if not exe:
            raise RuntimeError("unrar is not installed (Arch package: unrar)")
        for m in list_archive(archive_path):
            _safe_resolve_member(dest_root, m.name)
        if ctx:
            ctx.set_progress(None, "Extracting RAR archive...")
        proc = subprocess.Popen([exe, "x", "-o+", str(archive_path), str(dest_root) + "/"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if ctx:
            ctx.register_process(proc)
        _, err = proc.communicate()
        if ctx:
            ctx.unregister_process(proc)
        if proc.returncode != 0:
            raise RuntimeError(err.strip() or "RAR extraction failed")
        return destination

    raise ValueError(f"Unsupported archive format: {archive_path.name}")


def extract_here(
    archive_path: Path,
    parent_dir: Optional[Path] = None,
    ctx: Optional[TaskContext] = None,
    max_files: int = DEFAULT_MAX_FILES,
    max_bytes: int = DEFAULT_MAX_EXTRACTED_BYTES,
) -> Path:
    """Extract archive safely into a newly resolved subfolder sharing the archive's name."""
    dest_dir = resolve_extract_here_dir(archive_path, parent_dir=parent_dir)
    return extract_archive(
        archive_path,
        dest_dir,
        ctx=ctx,
        max_files=max_files,
        max_bytes=max_bytes,
    )
