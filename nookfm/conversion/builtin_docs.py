"""Text and document conversion with nothing installed.

LibreOffice and Pandoc are excellent, but they are not on every machine. This
engine covers the everyday cases with the Python standard library alone:
Markdown to HTML or plain text, HTML to text, and any of them to a real PDF.
"""

from __future__ import annotations

import html as html_module
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional

from nookfm.conversion.registry import (
    ConversionEngine,
    ConversionOptions,
    EngineStatus,
)
from nookfm.tasks.manager import TaskContext

TEXT_INPUTS = {"md", "markdown", "txt", "text", "html", "htm"}
_HTML_LIKE = {"html", "htm"}


class _TextExtractor(HTMLParser):
    """Turn HTML into readable text, keeping block structure as blank lines."""

    BLOCKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip() + "\n" if raw.strip() else ""


def html_to_text(source: str) -> str:
    parser = _TextExtractor()
    parser.feed(source)
    parser.close()
    return parser.text()


def _inline_markdown(text: str) -> str:
    """Bold, italics, inline code and links, in the order that avoids double work."""
    text = html_module.escape(text, quote=False)
    text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return text


def markdown_to_html(source: str) -> str:
    """A small Markdown reader: headings, lists, quotes, code blocks, rules, paragraphs."""
    out: list[str] = []
    in_code = False
    list_kind = ""
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            out.append("<p>" + " ".join(_inline_markdown(line) for line in paragraph) + "</p>")
            paragraph.clear()

    def close_list() -> None:
        nonlocal list_kind
        if list_kind:
            out.append(f"</{list_kind}>")
            list_kind = ""

    for raw_line in source.splitlines():
        line = raw_line.rstrip()
        if line.strip().startswith("```"):
            flush_paragraph()
            close_list()
            out.append("<pre><code>" if not in_code else "</code></pre>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html_module.escape(line, quote=False))
            continue
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            close_list()
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            out.append(f"<h{level}>{_inline_markdown(heading.group(2))}</h{level}>")
            continue
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            flush_paragraph()
            close_list()
            out.append("<hr />")
            continue
        bullet = re.match(r"^[-*+]\s+(.*)$", stripped)
        ordered = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if bullet or ordered:
            flush_paragraph()
            wanted = "ul" if bullet else "ol"
            if list_kind != wanted:
                close_list()
                out.append(f"<{wanted}>")
                list_kind = wanted
            out.append(f"<li>{_inline_markdown((bullet or ordered).group(1))}</li>")
            continue
        if stripped.startswith(">"):
            flush_paragraph()
            close_list()
            out.append(f"<blockquote>{_inline_markdown(stripped.lstrip('> ').strip())}</blockquote>")
            continue
        paragraph.append(stripped)
    flush_paragraph()
    close_list()
    if in_code:
        out.append("</code></pre>")
    return "\n".join(out) + "\n"


def markdown_to_text(source: str) -> str:
    """Readable plain text: keep the words, drop the markup."""
    text = re.sub(r"^```.*$", "", source, flags=re.MULTILINE)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*+]\s+", "- ", text, flags=re.MULTILINE)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", text)
    # Inline code, kept inside one line so an unmatched backtick cannot swallow the rest.
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    text = re.sub(r"^>\s?", "", text, flags=re.MULTILINE)
    return text.strip() + "\n"


def text_to_pdf(text: str, *, title: str = "", font_size: int = 11) -> bytes:
    """A plain, valid PDF with wrapped Helvetica text. No dependencies, no surprises."""
    page_width, page_height = 595, 842  # A4 in points
    margin = 56
    line_height = font_size * 1.45
    max_lines = max(1, int((page_height - 2 * margin) // line_height))
    chars_per_line = max(20, int((page_width - 2 * margin) / (font_size * 0.5)))

    wrapped: list[str] = []
    for raw_line in text.replace("\r\n", "\n").split("\n"):
        line = raw_line.rstrip()
        if not line:
            wrapped.append("")
            continue
        while len(line) > chars_per_line:
            cut = line.rfind(" ", 0, chars_per_line)
            cut = cut if cut > 0 else chars_per_line
            wrapped.append(line[:cut])
            line = line[cut:].lstrip()
        wrapped.append(line)

    pages = [wrapped[i:i + max_lines] for i in range(0, len(wrapped), max_lines)] or [[""]]

    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = 1
    pages_id = 2
    font_id = 3
    objects.extend([b"", b"", b""])  # placeholders, filled below

    page_ids: list[int] = []
    for page_lines in pages:
        content_parts = ["BT", f"/F1 {font_size} Tf", f"{line_height:.2f} TL",
                         f"{margin} {page_height - margin} Td"]
        if title:
            content_parts = ["BT", f"/F1 {font_size + 4} Tf",
                             f"{line_height + 4:.2f} TL",
                             f"{margin} {page_height - margin} Td",
                             f"({_pdf_escape(title)}) Tj", "ET", "BT",
                             f"/F1 {font_size} Tf", f"{line_height:.2f} TL",
                             f"{margin} {page_height - margin - (line_height + 10):.2f} Td"]
        for line in page_lines:
            content_parts.append(f"({_pdf_escape(line)}) Tj")
            content_parts.append("T*")
        content_parts.append("ET")
        stream = "\n".join(content_parts).encode("latin-1", "replace")
        content_id = add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        page_body = (
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {page_width} {page_height}] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode()
        page_ids.append(add(page_body))

    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Count {len(page_ids)} /Kids [{kids}] >>".encode()
    objects[font_id - 1] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_start}\n%%EOF\n"
    ).encode()
    return bytes(out)


def _pdf_escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


class BuiltinDocumentEngine(ConversionEngine):
    """Text documents without LibreOffice or Pandoc."""

    engine_id = "builtin-docs"
    display_name = "Built-in text converter"
    arch_install_hint = ""

    TARGETS = {
        "md": ["html", "txt", "pdf"],
        "markdown": ["html", "txt", "pdf"],
        "txt": ["html", "md", "pdf"],
        "text": ["html", "md", "pdf"],
        "html": ["txt", "md", "pdf"],
        "htm": ["txt", "md", "pdf"],
    }

    def detect(self) -> EngineStatus:
        return EngineStatus(
            engine_id=self.engine_id,
            name=self.display_name,
            available=True,
            binary_path="built-in",
            supported_inputs=set(TEXT_INPUTS),
            supported_outputs={"html", "txt", "md", "pdf"},
            arch_install_hint="",
            details="Runs inside NookFM; nothing to install.",
        )

    def supports(self, src_ext: str, dst_ext: str) -> bool:
        s = src_ext.lower().lstrip(".")
        d = dst_ext.lower().lstrip(".")
        return d in self.TARGETS.get(s, [])

    def supported_targets_for(self, src_ext: str) -> list[str]:
        return list(self.TARGETS.get(src_ext.lower().lstrip("."), []))

    def convert(
        self,
        source: Path,
        temp_output: Path,
        options: ConversionOptions,
        ctx: Optional[TaskContext] = None,
    ) -> list[Path]:
        target = options.output_format.lower().lstrip(".")
        raw = source.read_text(encoding="utf-8", errors="replace")
        src_ext = source.suffix.lower().lstrip(".")

        if target == "pdf":
            if src_ext in _HTML_LIKE:
                body = html_to_text(raw)
            elif src_ext in ("md", "markdown"):
                body = markdown_to_text(raw)
            else:
                body = raw
            body = _drop_duplicate_title(body, source.stem)
            data = text_to_pdf(body, title=source.stem)
            temp_output.write_bytes(data)
            return [temp_output]

        if target == "html":
            if src_ext in _HTML_LIKE:
                body = raw
            elif src_ext in ("md", "markdown"):
                body = markdown_to_html(raw)
            else:
                body = "<pre>" + html_module.escape(raw, quote=False) + "</pre>\n"
            page = (
                "<!doctype html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n"
                f"<title>{html_module.escape(source.stem)}</title>\n</head>\n<body>\n"
                f"{body}\n</body>\n</html>\n"
            )
            temp_output.write_text(page, encoding="utf-8")
            return [temp_output]

        # Plain text and Markdown both come from the readable text of the source.
        if src_ext in _HTML_LIKE:
            body = html_to_text(raw)
        elif src_ext in ("md", "markdown"):
            body = markdown_to_text(raw)
        else:
            body = raw
        if target == "md" and src_ext in _HTML_LIKE:
            # Keep paragraph breaks; a heading-less document stays readable.
            body = "\n\n".join(part.strip() for part in body.split("\n\n") if part.strip()) + "\n"
        temp_ext = temp_output.suffix.lower().lstrip(".")
        if temp_ext != target:
            temp_output = temp_output.with_suffix("." + target)
        temp_output.write_text(body, encoding="utf-8")
        return [temp_output]


def _drop_duplicate_title(text: str, title: str) -> str:
    """A PDF already prints the file name as its title, so drop a matching first line."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        if line.strip().lower() == title.strip().lower():
            return "\n".join(lines[index + 1:]).lstrip("\n")
        break
    return text
