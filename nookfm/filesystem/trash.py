"""FreeDesktop.org XDG Trash specification implementation with restore support."""

from __future__ import annotations

import os
import shutil
import urllib.parse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from nookfm.core.rust_bridge import load_rust_core


@dataclass
class TrashedItem:
    name: str
    trash_file: Path
    info_file: Path
    original_path: Path
    deletion_date: str
    is_dir: bool
    size: int


class TrashService:
    """Implements ~/.local/share/Trash per the FreeDesktop Trash specification."""

    def __init__(self, trash_root: Optional[Path] = None) -> None:
        if trash_root is not None:
            self._root = trash_root
        else:
            xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
            base = Path(xdg_data).expanduser() if xdg_data else Path.home() / ".local/share"
            self._root = base / "Trash"
        self._files_dir = self._root / "files"
        self._info_dir = self._root / "info"

    @property
    def files_dir(self) -> Path:
        return self._files_dir

    def ensure_dirs(self) -> None:
        self._files_dir.mkdir(parents=True, exist_ok=True)
        self._info_dir.mkdir(parents=True, exist_ok=True)

    def _unique_trash_name(self, base_name: str) -> str:
        # The .trashinfo file adds 10 bytes (and a counter up to 6): a very long name must be shortened
        # or the info file cannot be created and the item could not be trashed at all.
        limit = 255 - len(".trashinfo") - 6
        if len(base_name.encode("utf-8", "surrogateescape")) > limit:
            suffix = Path(base_name).suffix
            if len(suffix.encode("utf-8", "surrogateescape")) > 20:
                suffix = ""
            stem = base_name[: len(base_name) - len(suffix)] if suffix else base_name
            budget = limit - len(suffix.encode("utf-8", "surrogateescape"))
            while stem and len(stem.encode("utf-8", "surrogateescape")) > budget:
                stem = stem[:-1]
            base_name = stem + suffix
        candidate = base_name
        counter = 1
        while (self._files_dir / candidate).exists() or (self._info_dir / f"{candidate}.trashinfo").exists():
            stem = Path(base_name).stem
            suffix = Path(base_name).suffix
            candidate = f"{stem}.{counter}{suffix}" if suffix else f"{base_name}.{counter}"
            counter += 1
        return candidate

    def move_to_trash(self, target: Path) -> TrashedItem:
        rs = load_rust_core()
        if rs is not None:
            raw = rs.trash_move_rs(str(target), str(self._root))
            return TrashedItem(
                name=raw.name,
                trash_file=Path(raw.trash_file),
                info_file=Path(raw.info_file),
                original_path=Path(raw.original_path),
                deletion_date=raw.deletion_date,
                is_dir=bool(raw.is_dir),
                size=int(raw.size),
            )
        if not target.exists() and not target.is_symlink():
            raise FileNotFoundError(f"Path does not exist: {target}")
        self.ensure_dirs()
        abs_target = target.resolve() if not target.is_symlink() else target.absolute()
        trash_name = self._unique_trash_name(target.name)
        dest_file = self._files_dir / trash_name
        info_file = self._info_dir / f"{trash_name}.trashinfo"
        now_str = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        encoded_path = urllib.parse.quote(str(abs_target), safe="/")

        # Write .trashinfo atomically before moving
        info_content = f"[Trash Info]\nPath={encoded_path}\nDeletionDate={now_str}\n"
        fd = os.open(str(info_file), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(info_content)

        try:
            shutil.move(str(target), str(dest_file))
        except Exception:
            try:
                info_file.unlink()
            except OSError:
                pass
            raise

        is_dir = dest_file.is_dir() and not dest_file.is_symlink()
        size = 0 if is_dir else (dest_file.lstat().st_size if dest_file.exists() or dest_file.is_symlink() else 0)
        return TrashedItem(
            name=trash_name,
            trash_file=dest_file,
            info_file=info_file,
            original_path=abs_target,
            deletion_date=now_str,
            is_dir=is_dir,
            size=size,
        )

    def list_items(self) -> list[TrashedItem]:
        rs = load_rust_core()
        if rs is not None:
            return [
                TrashedItem(
                    name=r.name,
                    trash_file=Path(r.trash_file),
                    info_file=Path(r.info_file),
                    original_path=Path(r.original_path),
                    deletion_date=r.deletion_date,
                    is_dir=bool(r.is_dir),
                    size=int(r.size),
                )
                for r in rs.trash_list_rs(str(self._root))
            ]
        self.ensure_dirs()
        items: list[TrashedItem] = []
        for entry in sorted(self._files_dir.iterdir(), key=lambda p: p.name.lower()):
            info_file = self._info_dir / f"{entry.name}.trashinfo"
            orig_path = entry
            del_date = ""
            if info_file.is_file():
                try:
                    for line in info_file.read_text(encoding="utf-8", errors="replace").splitlines():
                        if line.startswith("Path="):
                            orig_path = Path(urllib.parse.unquote(line[5:]))
                        elif line.startswith("DeletionDate="):
                            del_date = line[13:]
                except OSError:
                    pass
            is_dir = entry.is_dir() and not entry.is_symlink()
            try:
                size = 0 if is_dir else entry.lstat().st_size
            except OSError:
                size = 0
            items.append(
                TrashedItem(
                    name=entry.name,
                    trash_file=entry,
                    info_file=info_file,
                    original_path=orig_path,
                    deletion_date=del_date,
                    is_dir=is_dir,
                    size=size,
                )
            )
        return items

    def restore(self, item: TrashedItem, overwrite: bool = False) -> Path:
        dest = item.original_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() or dest.is_symlink():
            if not overwrite:
                stem = dest.stem
                suffix = dest.suffix
                counter = 1
                while dest.exists() or dest.is_symlink():
                    dest = dest.with_name(f"{stem} (restored {counter}){suffix}")
                    counter += 1
            else:
                if dest.is_dir() and not dest.is_symlink():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
        shutil.move(str(item.trash_file), str(dest))
        if item.info_file.exists():
            item.info_file.unlink()
        return dest

    def delete_permanently(self, item: TrashedItem) -> None:
        if item.trash_file.is_dir() and not item.trash_file.is_symlink():
            shutil.rmtree(item.trash_file)
        elif item.trash_file.exists() or item.trash_file.is_symlink():
            item.trash_file.unlink()
        if item.info_file.exists():
            item.info_file.unlink()

    def empty_trash(self) -> int:
        count = 0
        for item in self.list_items():
            self.delete_permanently(item)
            count += 1
        return count
