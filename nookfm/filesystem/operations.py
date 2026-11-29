"""Core file operations with chunked progress, conflict resolution, and hashing."""

from __future__ import annotations

import hashlib
import os
import shutil
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

from nookfm.core.rust_bridge import load_rust_core
from nookfm.filesystem.trash import TrashService, TrashedItem
from nookfm.tasks.manager import TaskCancelledError, TaskContext


class ConflictAction(str, Enum):
    SKIP = "skip"
    REPLACE = "replace"
    RENAME = "rename"
    CANCEL = "cancel"


ConflictResolver = Callable[[Path, Path], ConflictAction]

COPY_CHUNK_BYTES = 256 * 1024  # 256 KiB keeps RAM low and responsiveness high


def unique_destination(dest: Path) -> Path:
    if not dest.exists() and not dest.is_symlink():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    counter = 1
    while True:
        candidate = dest.with_name(f"{stem} ({counter}){suffix}")
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        counter += 1


def _resolve_conflict(
    src: Path,
    dst: Path,
    default_action: ConflictAction,
    resolver: Optional[ConflictResolver],
) -> tuple[ConflictAction, Path]:
    if not dst.exists() and not dst.is_symlink():
        return ConflictAction.REPLACE, dst
    action = resolver(src, dst) if resolver is not None else default_action
    if action == ConflictAction.RENAME:
        return ConflictAction.RENAME, unique_destination(dst)
    return action, dst


def _guard_replace_target(src: Path, dst: Path) -> None:
    """Replacing a folder that contains the item being moved would delete the item itself."""
    try:
        if not dst.is_dir() or dst.is_symlink():
            return
        src.resolve().relative_to(dst.resolve())
    except (ValueError, OSError):
        return
    raise ValueError(f"Cannot replace {dst.name}: it contains {src.name}, the item being moved")


def _total_bytes(paths: list[Path]) -> int:
    total = 0
    for p in paths:
        try:
            if p.is_symlink():
                continue
            if p.is_dir():
                for root, _, files in os.walk(p, followlinks=False):
                    rp = Path(root)
                    for fn in files:
                        try:
                            fp = rp / fn
                            if not fp.is_symlink():
                                total += fp.stat().st_size
                        except OSError:
                            pass
            else:
                total += p.stat().st_size
        except OSError:
            pass
    return total


def _copy_single_file(
    src: Path,
    dst: Path,
    ctx: Optional[TaskContext],
    copied_so_far: list[int],
    grand_total: int,
) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_symlink():
        target = os.readlink(src)
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        os.symlink(target, dst)
        return

    try:
        with src.open("rb") as fsrc, dst.open("wb") as fdst:
            while True:
                if ctx is not None:
                    ctx.wait_if_paused()
                buf = fsrc.read(COPY_CHUNK_BYTES)
                if not buf:
                    break
                fdst.write(buf)
                copied_so_far[0] += len(buf)
                if ctx is not None and grand_total > 0:
                    ctx.set_progress(
                        min(1.0, copied_so_far[0] / grand_total),
                        f"Copying {src.name}",
                    )
    except BaseException:
        # A cancelled or failed copy must not leave a half-written file that looks real.
        try:
            dst.unlink()
        except OSError:
            pass
        raise
    try:
        shutil.copystat(src, dst, follow_symlinks=False)
    except OSError:
        pass


class FileOperationsService:
    """Implements ordinary and batch file operations backed by TaskContext."""

    def __init__(self, trash_service: TrashService) -> None:
        self._trash = trash_service

    def _displace(self, path: Path, bucket: Optional[list[TrashedItem]]) -> None:
        """Clear a path that is about to be replaced. With a bucket the old item goes to Trash
        (and its record is kept so an undo can bring it back); without one it is deleted."""
        if bucket is not None:
            try:
                bucket.append(self._trash.move_to_trash(path))
                return
            except OSError:
                pass  # fall through to a plain delete rather than fail the whole operation
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()

    def create_folder(self, parent: Path, name: str) -> Path:
        clean = name.strip()
        if not clean or "/" in clean or clean in (".", ".."):
            raise ValueError(f"Invalid folder name: {name!r}")
        target = parent / clean
        target.mkdir(parents=False, exist_ok=False)
        return target

    def create_file(self, parent: Path, name: str, content: str = "") -> Path:
        clean = name.strip()
        if not clean or "/" in clean or clean in (".", ".."):
            raise ValueError(f"Invalid file name: {name!r}")
        target = parent / clean
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"File already exists: {target}")
        target.write_text(content, encoding="utf-8")
        return target

    def create_symlink(self, target: Path, link_path: Path) -> Path:
        if link_path.exists() or link_path.is_symlink():
            raise FileExistsError(f"Destination already exists: {link_path}")
        os.symlink(target, link_path)
        return link_path

    def create_desktop_launcher(
        self,
        parent: Path,
        name: str,
        exec_cmd: str,
        comment: str = "",
        icon: str = "application-x-executable",
        terminal: bool = False,
    ) -> Path:
        safe_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in name.strip()) or "launcher"
        path = unique_destination(parent / f"{safe_stem}.desktop")
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={name.strip()}\n"
            f"Exec={exec_cmd.strip()}\n"
            f"Comment={comment.strip()}\n"
            f"Icon={icon.strip()}\n"
            f"Terminal={'true' if terminal else 'false'}\n"
        )
        path.write_text(content, encoding="utf-8")
        os.chmod(path, 0o755)
        return path

    def rename(self, target: Path, new_name: str) -> Path:
        clean = new_name.strip()
        if not clean or "/" in clean or clean in (".", ".."):
            raise ValueError(f"Invalid name: {new_name!r}")
        dest = target.with_name(clean)
        if dest == target:
            return target
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(f"Target already exists: {dest}")
        target.rename(dest)
        return dest

    def batch_rename(
        self,
        targets: list[Path],
        *,
        find_text: str = "",
        replace_text: str = "",
        prefix: str = "",
        suffix: str = "",
        start_number: int = 1,
        add_numbering: bool = False,
    ) -> list[tuple[Path, Path]]:
        planned: list[tuple[Path, Path]] = []
        for idx, path in enumerate(targets, start=start_number):
            stem = path.stem
            ext = path.suffix
            if find_text:
                stem = stem.replace(find_text, replace_text)
            new_stem = f"{prefix}{stem}{suffix}"
            if add_numbering:
                new_stem = f"{new_stem}_{idx:03d}"
            dest = path.with_name(f"{new_stem}{ext}")
            planned.append((path, dest))

        # Validate no collisions. A target that is itself being renamed away is fine (swaps, shifts).
        sources = {src for src, _ in planned}
        seen: set[Path] = set()
        for src, dst in planned:
            if dst in seen:
                raise FileExistsError(f"Batch rename produces duplicate target: {dst.name}")
            seen.add(dst)
            if dst != src and dst not in sources and (dst.exists() or dst.is_symlink()):
                raise FileExistsError(f"Target already exists: {dst.name}")

        # Two phases through temporary names, so overlapping names never clobber each other.
        moving = [(src, dst) for src, dst in planned if src != dst]
        temps: list[tuple[Path, Path, Path]] = []
        try:
            for n, (src, dst) in enumerate(moving):
                tmp = src.with_name(f".nookfm-rename-{os.getpid()}-{n}")
                src.rename(tmp)
                temps.append((src, tmp, dst))
            done: list[tuple[Path, Path, Path]] = []
            for src, tmp, dst in temps:
                tmp.rename(dst)
                done.append((src, tmp, dst))
        except OSError:
            # Put everything back as it was.
            finished = {d for _s, _t, d in locals().get("done", [])}
            for src, tmp, dst in reversed(temps):
                try:
                    if dst in finished:
                        dst.rename(src)
                    else:
                        tmp.rename(src)
                except OSError:
                    pass
            raise
        return [(src, dst) for src, dst in planned]

    def duplicate(self, targets: list[Path], ctx: Optional[TaskContext] = None) -> list[Path]:
        created: list[Path] = []
        for src in targets:
            stem = src.stem if not src.is_dir() else src.name
            ext = src.suffix if not src.is_dir() else ""
            candidate = src.with_name(f"{stem} (copy){ext}")
            dest = unique_destination(candidate)
            self.copy_items([src], dest.parent, override_names={src: dest.name}, ctx=ctx)
            created.append(dest)
        return created

    def copy_items(
        self,
        sources: list[Path],
        dest_dir: Path,
        *,
        conflict_action: ConflictAction = ConflictAction.RENAME,
        resolver: Optional[ConflictResolver] = None,
        override_names: Optional[dict[Path, str]] = None,
        ctx: Optional[TaskContext] = None,
        replaced_out: Optional[list[TrashedItem]] = None,
    ) -> list[Path]:
        """replaced_out: when given, a file this copy replaces goes to Trash and its record is added here."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        rs = load_rust_core()
        if rs is not None and ctx is None and resolver is None:
            results_rs: list[Path] = []
            for src in sources:
                target_name = (override_names or {}).get(src, src.name)
                dst = dest_dir / target_name
                if dst == src and conflict_action != ConflictAction.RENAME:
                    dst = unique_destination(dst)
                out = rs.copy_item_native(str(src), str(dst), conflict_action=conflict_action.value)
                if out is not None:
                    results_rs.append(Path(out))
            return results_rs
        grand_total = _total_bytes(sources)
        copied_so_far = [0]
        results: list[Path] = []

        for src in sources:
            if ctx is not None:
                ctx.wait_if_paused()
            target_name = (override_names or {}).get(src, src.name)
            dst = dest_dir / target_name
            if dst == src and conflict_action != ConflictAction.RENAME:
                dst = unique_destination(dst)
            action, final_dst = _resolve_conflict(src, dst, conflict_action, resolver)
            if action == ConflictAction.CANCEL:
                raise TaskCancelledError("Copy cancelled at conflict prompt")
            if action == ConflictAction.SKIP:
                continue

            if src.is_dir() and not src.is_symlink():
                self._copy_dir_recursive(src, final_dst, action, ctx, copied_so_far, grand_total)
            else:
                if (final_dst.exists() or final_dst.is_symlink()) and action == ConflictAction.REPLACE and not final_dst.is_dir():
                    self._displace(final_dst, replaced_out)
                _copy_single_file(src, final_dst, ctx, copied_so_far, grand_total)
            results.append(final_dst)
        return results

    def _copy_dir_recursive(
        self,
        src_dir: Path,
        dst_dir: Path,
        conflict_action: ConflictAction,
        ctx: Optional[TaskContext],
        copied_so_far: list[int],
        grand_total: int,
    ) -> None:
        # Prevent copying a directory inside itself
        try:
            dst_dir.resolve().relative_to(src_dir.resolve())
            raise ValueError(f"Cannot copy folder {src_dir.name} into itself")
        except ValueError as err:
            if "Cannot copy folder" in str(err):
                raise

        dst_dir.mkdir(parents=True, exist_ok=True)
        for root, dirs, files in os.walk(src_dir, followlinks=False):
            if ctx is not None:
                ctx.wait_if_paused()
            rel = Path(root).relative_to(src_dir)
            out_root = dst_dir / rel
            out_root.mkdir(parents=True, exist_ok=True)
            for d in dirs:
                dp = Path(root) / d
                out_d = out_root / d
                if dp.is_symlink():
                    if not out_d.exists() and not out_d.is_symlink():
                        os.symlink(os.readlink(dp), out_d)
                else:
                    out_d.mkdir(parents=True, exist_ok=True)
            for f in files:
                fp = Path(root) / f
                out_f = out_root / f
                if out_f.exists() and conflict_action == ConflictAction.SKIP:
                    continue
                _copy_single_file(fp, out_f, ctx, copied_so_far, grand_total)

    def move_items(
        self,
        sources: list[Path],
        dest_dir: Path,
        *,
        conflict_action: ConflictAction = ConflictAction.RENAME,
        resolver: Optional[ConflictResolver] = None,
        ctx: Optional[TaskContext] = None,
        pairs_out: Optional[list[tuple[Path, Path]]] = None,
        replaced_out: Optional[list[TrashedItem]] = None,
    ) -> list[Path]:
        """Move items. pairs_out, when given, receives (source, final destination) for each item
        actually moved, so callers can undo exactly those even when some items were skipped."""
        if conflict_action == ConflictAction.REPLACE:
            for src in sources:
                _guard_replace_target(src, dest_dir / src.name)
        dest_dir.mkdir(parents=True, exist_ok=True)
        rs = load_rust_core()
        if rs is not None and ctx is None and resolver is None:
            results_rs: list[Path] = []
            for src in sources:
                out = rs.move_item_native(
                    str(src),
                    str(dest_dir / src.name),
                    conflict_action=conflict_action.value,
                )
                if out is not None:
                    results_rs.append(Path(out))
            return results_rs
        results: list[Path] = []
        total = max(1, len(sources))
        for idx, src in enumerate(sources, 1):
            if ctx is not None:
                ctx.wait_if_paused()
            dst = dest_dir / src.name
            if dst == src:
                results.append(dst)
                continue
            action, final_dst = _resolve_conflict(src, dst, conflict_action, resolver)
            if action == ConflictAction.CANCEL:
                raise TaskCancelledError("Move cancelled at conflict prompt")
            if action == ConflictAction.SKIP:
                continue
            if final_dst.exists() and action == ConflictAction.REPLACE:
                _guard_replace_target(src, final_dst)
                self._displace(final_dst, replaced_out)
            try:
                os.replace(src, final_dst)
            except OSError:
                # Cross-filesystem move: copy then delete
                self.copy_items([src], dest_dir, conflict_action=action, override_names={src: final_dst.name}, ctx=ctx)
                self.delete_permanently([src])
            results.append(final_dst)
            if pairs_out is not None:
                pairs_out.append((src, final_dst))
            if ctx is not None:
                ctx.set_progress(idx / total, f"Moved {src.name}")
        return results

    def trash_items_detailed(
        self, targets: list[Path], ctx: Optional[TaskContext] = None
    ) -> list[TrashedItem]:
        """Move items to Trash and return the Trash records so they can be undone."""
        items: list[TrashedItem] = []
        total = max(1, len(targets))
        for idx, target in enumerate(targets, 1):
            if ctx is not None:
                ctx.wait_if_paused()
            item = self._trash.move_to_trash(target)
            items.append(item)
            if ctx is not None:
                ctx.set_progress(idx / total, f"Trashed {target.name}")
        return items

    def trash_items(self, targets: list[Path], ctx: Optional[TaskContext] = None) -> list[Path]:
        return [item.trash_file for item in self.trash_items_detailed(targets, ctx=ctx)]

    def delete_permanently(self, targets: list[Path], ctx: Optional[TaskContext] = None) -> int:
        rs = load_rust_core()
        if rs is not None and ctx is None:
            return int(rs.delete_permanently_native([str(t) for t in targets]))
        deleted = 0
        total = max(1, len(targets))
        for idx, target in enumerate(targets, 1):
            if ctx is not None:
                ctx.wait_if_paused()
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            elif target.exists() or target.is_symlink():
                target.unlink()
            deleted += 1
            if ctx is not None:
                ctx.set_progress(idx / total, f"Deleted {target.name}")
        return deleted

    @staticmethod
    def compute_hashes(
        path: Path,
        algorithms: tuple[str, ...] = ("md5", "sha1", "sha256"),
        ctx: Optional[TaskContext] = None,
    ) -> dict[str, str]:
        rs = load_rust_core()
        if rs is not None and ctx is None:
            return dict(rs.compute_hashes(str(path), algorithms=list(algorithms)))
        hashers = {alg: hashlib.new(alg) for alg in algorithms}
        total = max(1, path.stat().st_size)
        read_bytes = 0
        with path.open("rb") as fh:
            while True:
                if ctx is not None:
                    ctx.wait_if_paused()
                chunk = fh.read(256 * 1024)
                if not chunk:
                    break
                for h in hashers.values():
                    h.update(chunk)
                read_bytes += len(chunk)
                if ctx is not None:
                    ctx.set_progress(min(1.0, read_bytes / total), f"Hashing {path.name}")
        return {alg: h.hexdigest() for alg, h in hashers.items()}
