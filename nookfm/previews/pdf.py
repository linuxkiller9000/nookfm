"""Optional Poppler-backed PDF metadata and page inspection."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any


def inspect_pdf(path: Path) -> dict[str, Any]:
    pdfinfo = shutil.which("pdfinfo")
    if not pdfinfo:
        return {
            "available": False,
            "note": "Install poppler (pacman -S poppler) for PDF page count & preview",
        }
    try:
        proc = subprocess.run([pdfinfo, str(path)], capture_output=True, text=True, timeout=3.0, check=False)
        if proc.returncode != 0:
            return {"available": True}
        info: dict[str, Any] = {"available": True}
        for line in proc.stdout.splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            key = k.strip().lower().replace(" ", "_")
            if key in ("title", "author", "pages", "page_size", "pdf_version", "encrypted"):
                info[key] = v.strip()
        return info
    except Exception:
        return {"available": True}
