"""Modular batch-actions planning and execution engine (bulk rename, move, copy, symlink, chmod)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from nookfm.core.rust_bridge import load_rust_core
from nookfm.filesystem.operations import ConflictAction, FileOperationsService, unique_destination
from nookfm.filesystem.permissions import apply_mode


@dataclass(frozen=True)
class RenameRule:
    find_text: str = ""
    replace_text: str = ""
    use_regex: bool = False
    prefix: str = ""
    suffix: str = ""
    case_mode: str = "keep"  # "keep" | "lower" | "upper" | "title" | "snake"
    add_numbering: bool = False
    start_number: int = 1
    zero_pad: int = 3
    include_extension: bool = False


@dataclass(frozen=True)
class BatchPreviewRow:
    source: Path
    destination: Path
    operation: str
    status: str  # "ok" | "unchanged" | "conflict" | "skip" | "error"
    note: str = ""


def _transform_case(text: str, mode: str) -> str:
    if mode == "lower":
        return text.lower()
    if mode == "upper":
        return text.upper()
    if mode == "title":
        return text.title()
    if mode == "snake":
        cleaned = re.sub(r"[\s\-]+", "_", text.strip())
        cleaned = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", cleaned)
        return re.sub(r"_+", "_", cleaned).lower()
    return text


def apply_rename_rule(path: Path, index: int, rule: RenameRule) -> str:
    """Compute new filename (name + extension) for `path` given `rule`."""
    rs = load_rust_core()
    if rs is not None:
        return str(
            rs.apply_rename_rule_rs(
                str(path),
                index,
                find_text=rule.find_text,
                replace_text=rule.replace_text,
                use_regex=rule.use_regex,
                prefix=rule.prefix,
                suffix=rule.suffix,
                case_mode=rule.case_mode,
                add_numbering=rule.add_numbering,
                zero_pad=rule.zero_pad,
                include_extension=rule.include_extension,
            )
        )
    is_dir = path.is_dir()
    if is_dir or rule.include_extension:
        stem = path.name
        ext = ""
    else:
        stem = path.stem
        ext = path.suffix

    if rule.find_text:
        if rule.use_regex:
            try:
                stem = re.sub(rule.find_text, rule.replace_text, stem)
            except re.error:
                pass
        else:
            stem = stem.replace(rule.find_text, rule.replace_text)

    stem = _transform_case(stem, rule.case_mode)
    new_stem = f"{rule.prefix}{stem}{rule.suffix}"
    if rule.add_numbering:
        pad = max(1, min(8, int(rule.zero_pad)))
        new_stem = f"{new_stem}_{index:0{pad}d}"

    candidate = f"{new_stem}{ext}".strip()
    return candidate or path.name


def _unique_reserved(dest: Path, reserved: set[Path]) -> Path:
    if dest not in reserved and not dest.exists() and not dest.is_symlink():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    counter = 1
    while True:
        candidate = dest.with_name(f"{stem} ({counter}){suffix}")
        if candidate not in reserved and not candidate.exists() and not candidate.is_symlink():
            return candidate
        counter += 1


def plan_batch_rename(
    paths: Iterable[Path],
    rule: RenameRule,
    conflict_action: ConflictAction = ConflictAction.RENAME,
) -> list[BatchPreviewRow]:
    """Dry-run planner producing before/after preview rows and collision states."""
    items = list(paths)
    rs = load_rust_core()
    if rs is not None:
        raw_rows = rs.plan_batch_rename_rs(
            [str(p) for p in items],
            find_text=rule.find_text,
            replace_text=rule.replace_text,
            use_regex=rule.use_regex,
            prefix=rule.prefix,
            suffix=rule.suffix,
            case_mode=rule.case_mode,
            add_numbering=rule.add_numbering,
            start_number=rule.start_number,
            zero_pad=rule.zero_pad,
            include_extension=rule.include_extension,
            conflict_action=conflict_action.value,
        )
        return [
            BatchPreviewRow(
                source=Path(r.source),
                destination=Path(r.destination),
                operation=r.operation,
                status=r.status,
                note=r.note,
            )
            for r in raw_rows
        ]
    planned_targets: list[tuple[Path, Path]] = []
    target_counts: dict[Path, int] = {}

    for idx, src in enumerate(items, start=rule.start_number):
        new_name = apply_rename_rule(src, idx, rule)
        dst = src.with_name(new_name)
        planned_targets.append((src, dst))
        target_counts[dst] = target_counts.get(dst, 0) + 1

    src_set = set(items)
    rows: list[BatchPreviewRow] = []
    reserved: set[Path] = set()

    for src, dst in planned_targets:
        if "/" in dst.name or dst.name in (".", ".."):
            rows.append(BatchPreviewRow(src, dst, "rename", "error", "Invalid filename"))
            continue
        if dst == src:
            rows.append(BatchPreviewRow(src, dst, "rename", "unchanged", "Unchanged"))
            reserved.add(dst)
            continue

        dup_in_batch = target_counts[dst] > 1 or dst in reserved
        exists_outside = (dst.exists() or dst.is_symlink()) and dst not in src_set

        if dup_in_batch or exists_outside:
            if conflict_action == ConflictAction.SKIP:
                rows.append(BatchPreviewRow(src, dst, "rename", "skip", "Skipped (name exists)"))
                continue
            if conflict_action == ConflictAction.RENAME:
                final_dst = _unique_reserved(dst, reserved)
                reserved.add(final_dst)
                rows.append(BatchPreviewRow(src, final_dst, "rename", "ok", "Auto-numbered on conflict"))
                continue
            rows.append(BatchPreviewRow(src, dst, "rename", "conflict", "Target name collision"))
            continue

        reserved.add(dst)
        rows.append(BatchPreviewRow(src, dst, "rename", "ok", "Ready"))
    return rows


def plan_batch_transfer(
    paths: Iterable[Path],
    dest_dir: Path,
    operation: str,  # "move" | "copy" | "symlink"
    conflict_action: ConflictAction = ConflictAction.RENAME,
) -> list[BatchPreviewRow]:
    """Dry-run planner for bulk move, copy, or symlink into `dest_dir`."""
    items = list(paths)
    rs = load_rust_core()
    if rs is not None:
        raw_rows = rs.plan_batch_transfer_rs(
            [str(p) for p in items],
            str(dest_dir.expanduser()),
            operation,
            conflict_action=conflict_action.value,
        )
        return [
            BatchPreviewRow(
                source=Path(r.source),
                destination=Path(r.destination),
                operation=r.operation,
                status=r.status,
                note=r.note,
            )
            for r in raw_rows
        ]
    rows: list[BatchPreviewRow] = []
    dest_resolved = dest_dir.expanduser()
    reserved: set[Path] = set()

    for src in items:
        if not src.exists() and not src.is_symlink():
            rows.append(BatchPreviewRow(src, dest_resolved / src.name, operation, "error", "Source missing"))
            continue

        # Circular directory guard
        if src.is_dir():
            try:
                src_res = src.resolve()
                dst_res = dest_resolved.resolve() if dest_resolved.exists() else dest_resolved
                if dst_res == src_res or src_res in dst_res.parents:
                    rows.append(
                        BatchPreviewRow(src, dest_resolved / src.name, operation, "error", "Cannot place folder inside itself")
                    )
                    continue
            except OSError:
                pass

        candidate = dest_resolved / src.name
        if candidate == src and operation == "move":
            rows.append(BatchPreviewRow(src, candidate, operation, "unchanged", "Already in destination"))
            continue

        exists_conflict = candidate in reserved or candidate.exists() or candidate.is_symlink()
        if exists_conflict:
            if conflict_action == ConflictAction.SKIP:
                rows.append(BatchPreviewRow(src, candidate, operation, "skip", "Skipped (exists)"))
                continue
            if conflict_action == ConflictAction.RENAME:
                final_dst = _unique_reserved(candidate, reserved)
                reserved.add(final_dst)
                rows.append(BatchPreviewRow(src, final_dst, operation, "ok", "Auto-renamed"))
                continue
            if conflict_action == ConflictAction.REPLACE and operation != "symlink":
                reserved.add(candidate)
                rows.append(BatchPreviewRow(src, candidate, operation, "ok", "Will replace existing"))
                continue
            rows.append(BatchPreviewRow(src, candidate, operation, "conflict", "Destination exists"))
            continue

        reserved.add(candidate)
        rows.append(BatchPreviewRow(src, candidate, operation, "ok", "Ready"))
    return rows


def execute_batch_rename(
    paths: list[Path],
    rule: RenameRule,
    conflict_action: ConflictAction = ConflictAction.RENAME,
) -> list[tuple[Path, Path]]:
    """Execute planned batch rename safely (supports swapping names via staging temp names)."""
    rs = load_rust_core()
    if rs is not None:
        pairs = rs.execute_batch_rename_rs(
            [str(p) for p in paths],
            find_text=rule.find_text,
            replace_text=rule.replace_text,
            use_regex=rule.use_regex,
            prefix=rule.prefix,
            suffix=rule.suffix,
            case_mode=rule.case_mode,
            add_numbering=rule.add_numbering,
            start_number=rule.start_number,
            zero_pad=rule.zero_pad,
            include_extension=rule.include_extension,
            conflict_action=conflict_action.value,
        )
        return [(Path(s), Path(d)) for s, d in pairs]
    rows = plan_batch_rename(paths, rule, conflict_action=conflict_action)
    errors = [r for r in rows if r.status in ("error", "conflict")]
    if errors:
        raise FileExistsError(f"{errors[0].source.name}: {errors[0].note}")

    active = [(r.source, r.destination) for r in rows if r.status == "ok" and r.source != r.destination]
    if not active:
        return []

    # Use two-phase temporary staging when any destination currently exists as a source in the same batch
    src_set = {s for s, _ in active}
    needs_staging = any(dst in src_set for _, dst in active)

    results: list[tuple[Path, Path]] = []
    if not needs_staging:
        for src, dst in active:
            src.rename(dst)
            results.append((src, dst))
        return results

    staged: list[tuple[Path, Path, Path]] = []
    for idx, (src, dst) in enumerate(active):
        tmp = unique_destination(src.with_name(f".nook_batch_tmp_{idx}_{src.name}"))
        src.rename(tmp)
        staged.append((src, tmp, dst))

    for orig, tmp, dst in staged:
        tmp.rename(dst)
        results.append((orig, dst))
    return results


def execute_batch_chmod(paths: Iterable[Path], mode: int) -> int:
    """Apply POSIX mode bits across selected paths."""
    changed = 0
    for p in paths:
        if p.exists() and not p.is_symlink():
            apply_mode(p, mode)
            changed += 1
    return changed


def execute_batch_symlinks(
    ops: FileOperationsService,
    sources: Iterable[Path],
    dest_dir: Path,
    conflict_action: ConflictAction = ConflictAction.RENAME,
) -> list[Path]:
    """Create symlinks for multiple sources inside `dest_dir`."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    for src in sources:
        target_link = dest_dir / src.name
        if target_link.exists() or target_link.is_symlink():
            if conflict_action == ConflictAction.SKIP:
                continue
            if conflict_action == ConflictAction.RENAME:
                target_link = unique_destination(target_link)
            elif conflict_action == ConflictAction.REPLACE:
                target_link.unlink()
        ops.create_symlink(src, target_link)
        created.append(target_link)
    return created
