"""Document & PDF conversion engine (LibreOffice headless, Pandoc, Poppler)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from nookfm.conversion.registry import ConversionEngine, ConversionOptions, EngineStatus
from nookfm.tasks.manager import TaskContext

LIBREOFFICE_IN = {"docx", "odt", "rtf", "html", "htm", "txt", "doc", "xlsx", "ods", "pptx", "odp"}
LIBREOFFICE_OUT = {"pdf", "docx", "odt", "rtf", "html", "txt"}

PANDOC_IN = {"md", "markdown", "txt", "html", "htm", "docx", "odt", "rtf", "epub"}
PANDOC_OUT = {"html", "docx", "odt", "rtf", "epub", "txt", "md"}

POPPLER_OUT = {"png", "jpg", "jpeg", "txt"}


class DocumentConversionEngine(ConversionEngine):
    engine_id = "documents"
    display_name = "Document & PDF Engine (LibreOffice / Pandoc / Poppler)"
    arch_install_hint = "sudo pacman -S libreoffice-fresh pandoc poppler"

    def __init__(self) -> None:
        self._soffice: Optional[str] = None
        self._pandoc: Optional[str] = None
        self._pdftoppm: Optional[str] = None
        self._pdftotext: Optional[str] = None
        self._detected = False

    def detect(self) -> EngineStatus:
        self._soffice = shutil.which("soffice") or shutil.which("libreoffice")
        self._pandoc = shutil.which("pandoc")
        self._pdftoppm = shutil.which("pdftoppm")
        self._pdftotext = shutil.which("pdftotext")
        self._detected = True

        inputs: set[str] = set()
        outputs: set[str] = set()
        details: list[str] = []
        if self._soffice:
            inputs |= LIBREOFFICE_IN
            outputs |= LIBREOFFICE_OUT
            details.append("LibreOffice")
        if self._pandoc:
            inputs |= PANDOC_IN
            outputs |= PANDOC_OUT
            details.append("Pandoc")
        if self._pdftoppm or self._pdftotext:
            inputs.add("pdf")
            if self._pdftoppm:
                outputs |= {"png", "jpg", "jpeg"}
            if self._pdftotext:
                outputs.add("txt")
            details.append("Poppler")

        return EngineStatus(
            engine_id=self.engine_id,
            name=self.display_name,
            available=bool(details),
            binary_path=self._soffice or self._pandoc or self._pdftoppm or "",
            supported_inputs=inputs,
            supported_outputs=outputs,
            arch_install_hint=self.arch_install_hint,
            details=", ".join(details) if details else "LibreOffice, Pandoc, and Poppler not detected",
        )

    def _ensure_detected(self) -> None:
        if not self._detected:
            self.detect()

    def supports(self, src_ext: str, dst_ext: str) -> bool:
        self._ensure_detected()
        s = src_ext.lower().lstrip(".")
        d = dst_ext.lower().lstrip(".")
        if s == "pdf":
            if d in ("png", "jpg", "jpeg") and self._pdftoppm:
                return True
            if d == "txt" and self._pdftotext:
                return True
            return False
        if self._soffice and s in LIBREOFFICE_IN and d in LIBREOFFICE_OUT:
            return True
        if self._pandoc and s in PANDOC_IN and d in PANDOC_OUT:
            return True
        return False

    def supported_targets_for(self, src_ext: str) -> list[str]:
        candidates = ["pdf", "txt", "html", "rtf", "docx", "odt", "epub", "png", "jpg"]
        return [c for c in candidates if c != src_ext and self.supports(src_ext, c)]

    def convert(
        self,
        source: Path,
        temp_output: Path,
        options: ConversionOptions,
        ctx: Optional[TaskContext] = None,
    ) -> list[Path]:
        self._ensure_detected()
        s = source.suffix.lower().lstrip(".")
        d = options.output_format.lower().lstrip(".")
        if ctx:
            ctx.set_progress(None, f"Converting {source.name} -> .{d}")

        if s == "pdf":
            return self._convert_pdf(source, temp_output, d, options, ctx)

        if self._soffice and s in LIBREOFFICE_IN and d in LIBREOFFICE_OUT:
            out_dir = temp_output.parent
            proc = subprocess.Popen(
                [self._soffice, "--headless", "--convert-to", d, "--outdir", str(out_dir), str(source)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if ctx:
                ctx.register_process(proc)
            _, err = proc.communicate()
            if ctx:
                ctx.unregister_process(proc)
            produced = out_dir / f"{source.stem}.{d}"
            if proc.returncode != 0 or not produced.is_file():
                raise RuntimeError(err.strip() or "LibreOffice conversion failed")
            if produced != temp_output:
                produced.replace(temp_output)
            return [temp_output]

        if self._pandoc and s in PANDOC_IN and d in PANDOC_OUT:
            to_fmt = {"txt": "plain", "md": "markdown"}.get(d, d)
            proc = subprocess.Popen(
                [self._pandoc, str(source), "-t", to_fmt, "-o", str(temp_output)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if ctx:
                ctx.register_process(proc)
            _, err = proc.communicate()
            if ctx:
                ctx.unregister_process(proc)
            if proc.returncode != 0 or not temp_output.is_file():
                raise RuntimeError(err.strip() or "Pandoc conversion failed")
            return [temp_output]

        raise RuntimeError(f"No document engine available for .{s} -> .{d}")

    def _convert_pdf(
        self,
        source: Path,
        temp_output: Path,
        dst_ext: str,
        options: ConversionOptions,
        ctx: Optional[TaskContext],
    ) -> list[Path]:
        if dst_ext == "txt":
            if not self._pdftotext:
                raise RuntimeError("pdftotext (poppler) is required")
            args = [self._pdftotext]
            first, last = self._parse_page_range(options.pdf_pages)
            if first:
                args.extend(["-f", str(first)])
            if last:
                args.extend(["-l", str(last)])
            args.extend([str(source), str(temp_output)])
            proc = subprocess.run(args, capture_output=True, text=True, check=False)
            if proc.returncode != 0 or not temp_output.is_file():
                raise RuntimeError(proc.stderr.strip() or "pdftotext failed")
            return [temp_output]

        if dst_ext in ("png", "jpg", "jpeg"):
            if not self._pdftoppm:
                raise RuntimeError("pdftoppm (poppler) is required")
            fmt_flag = "-png" if dst_ext == "png" else "-jpeg"
            prefix = temp_output.with_name(temp_output.stem + "_page")
            args = [self._pdftoppm, fmt_flag]
            first, last = self._parse_page_range(options.pdf_pages)
            if first:
                args.extend(["-f", str(first)])
            if last:
                args.extend(["-l", str(last)])
            args.extend([str(source), str(prefix)])
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if ctx:
                ctx.register_process(proc)
            _, err = proc.communicate()
            if ctx:
                ctx.unregister_process(proc)
            if proc.returncode != 0:
                raise RuntimeError(err.strip() or "pdftoppm failed")
            out_ext = "png" if dst_ext == "png" else "jpg"
            produced = sorted(temp_output.parent.glob(f"{prefix.name}-*.{out_ext}"))
            if not produced:
                raise RuntimeError("pdftoppm produced no output pages")
            return produced
        raise RuntimeError(f"Unsupported PDF target: .{dst_ext}")

    @staticmethod
    def _parse_page_range(spec: str) -> tuple[Optional[int], Optional[int]]:
        raw = spec.strip()
        if not raw:
            return None, None
        if "-" in raw:
            a, b = raw.split("-", 1)
            return (int(a) if a.strip().isdigit() else None, int(b) if b.strip().isdigit() else None)
        if raw.isdigit():
            n = int(raw)
            return n, n
        return None, None
