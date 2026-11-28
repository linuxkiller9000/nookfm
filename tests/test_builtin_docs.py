"""Document conversion that needs nothing installed: Markdown, HTML, text, PDF."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nookfm.conversion.builtin_docs import (
    BuiltinDocumentEngine,
    html_to_text,
    markdown_to_html,
    markdown_to_text,
    text_to_pdf,
)
from nookfm.conversion.registry import ConversionOptions

SAMPLE_MD = """# Title

Some **bold** and *italic* text with `code` and a [link](https://example.com).

## List

- first item
- second item

1. one
2. two

> a quote

```python
print("hi")
```
"""


class TestMarkdown(unittest.TestCase):
    def test_headings_bold_links_lists(self) -> None:
        out = markdown_to_html(SAMPLE_MD)
        self.assertIn("<h1>Title</h1>", out)
        self.assertIn("<strong>bold</strong>", out)
        self.assertIn("<em>italic</em>", out)
        self.assertIn("<code>code</code>", out)
        self.assertIn('<a href="https://example.com">link</a>', out)
        self.assertIn("<ul>", out)
        self.assertIn("<ol>", out)
        self.assertIn("<blockquote>a quote</blockquote>", out)
        self.assertIn("<pre><code>", out)
        self.assertIn('print("hi")', out)

    def test_markdown_is_escaped_not_injected(self) -> None:
        out = markdown_to_html("A <script>alert(1)</script> line\n")
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)

    def test_plain_text_version_drops_markup(self) -> None:
        text = markdown_to_text(SAMPLE_MD)
        self.assertIn("Title", text)
        self.assertIn("- first item", text)
        self.assertIn("link (https://example.com)", text)
        self.assertNotIn("**", text)
        self.assertNotIn("##", text)


class TestHtml(unittest.TestCase):
    def test_tags_and_entities(self) -> None:
        text = html_to_text("<h1>Hello</h1><p>a &amp; b</p><script>bad()</script><ul><li>one</li></ul>")
        self.assertIn("Hello", text)
        self.assertIn("a & b", text)
        self.assertNotIn("bad()", text)
        self.assertIn("- one", text)


class TestPdf(unittest.TestCase):
    def test_structure(self) -> None:
        data = text_to_pdf("Hello PDF\nSecond line\n", title="Demo")
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", data)
        self.assertIn(b"/Type /Page", data)
        self.assertIn(b"Hello PDF", data)

    def test_long_text_makes_more_pages(self) -> None:
        import re

        data = text_to_pdf("\n".join(f"line {i}" for i in range(400)))
        count = int(re.search(rb"/Count (\d+)", data).group(1))
        self.assertGreater(count, 1)
        self.assertIn(b"/Count " + str(count).encode(), data)

    def test_parentheses_are_escaped(self) -> None:
        data = text_to_pdf("a (b) c \\ d")
        self.assertIn(b"a \\(b\\) c \\\\ d", data)

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext not installed")
    def test_real_pdf_reader_gets_the_text(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="nookfm-pdf-")) / "demo.pdf"
        tmp.write_bytes(text_to_pdf("NookFM writes real PDFs\nsecond line\n", title="NookFM"))
        proc = subprocess.run(["pdftotext", str(tmp), "-"], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("NookFM writes real PDFs", proc.stdout)
        self.assertIn("second line", proc.stdout)


class TestEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = BuiltinDocumentEngine()
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-builtin-"))
        self.md = self.dir / "notes.md"
        self.md.write_text(SAMPLE_MD, encoding="utf-8")
        self.page = self.dir / "page.html"
        self.page.write_text("<h1>Page</h1><p>body text</p>", encoding="utf-8")

    def test_capabilities(self) -> None:
        status = self.engine.detect()
        self.assertTrue(status.available)
        self.assertEqual(status.binary_path, "built-in")
        self.assertTrue(self.engine.supports("md", "pdf"))
        self.assertTrue(self.engine.supports("html", "txt"))
        self.assertFalse(self.engine.supports("md", "docx"))
        self.assertEqual(self.engine.supported_targets_for("txt"), ["html", "md", "pdf"])

    def _convert(self, source: Path, fmt: str) -> Path:
        out = self.dir / f"{source.stem}.{fmt}"
        opts = ConversionOptions(output_format=fmt, output_dir=self.dir)
        produced = self.engine.convert(source, out, opts)
        self.assertTrue(produced and produced[0].is_file())
        return produced[0]

    def test_markdown_to_html(self) -> None:
        out = self._convert(self.md, "html")
        text = out.read_text(encoding="utf-8")
        self.assertIn("<!doctype html>", text)
        self.assertIn("<h1>Title</h1>", text)

    def test_markdown_to_text(self) -> None:
        out = self._convert(self.md, "txt")
        self.assertIn("Title", out.read_text(encoding="utf-8"))
        self.assertNotIn("**", out.read_text(encoding="utf-8"))

    def test_markdown_to_pdf(self) -> None:
        out = self._convert(self.md, "pdf")
        self.assertTrue(out.read_bytes().startswith(b"%PDF"))

    def test_html_to_text(self) -> None:
        out = self._convert(self.page, "txt")
        self.assertIn("body text", out.read_text(encoding="utf-8"))

    def test_manager_offers_builtin_targets(self) -> None:
        from nookfm.core.application import NookCoreApp

        tmp = Path(tempfile.mkdtemp(prefix="nookfm-builtin-state-"))
        core = NookCoreApp(base_dir_override=tmp, load_plugins=False)
        statuses = {st.engine_id: st for st in core.conversions.registry.statuses()}
        self.assertIn("builtin-docs", statuses)
        self.assertTrue(statuses["builtin-docs"].available)
        targets = core.conversions.related_targets(self.md)
        self.assertIn("html", targets)
        self.assertIn("pdf", targets)


if __name__ == "__main__":
    unittest.main()
