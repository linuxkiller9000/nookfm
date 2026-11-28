"""Syntax, AST, and structural verification across all NookFM Python modules (including PySide6 UI)."""

from __future__ import annotations

import ast
import py_compile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestSyntaxAndStructure(unittest.TestCase):
    def test_all_python_files_compile_and_parse(self) -> None:
        py_files = []
        for folder in ("nookfm", "scripts", "examples", "tests"):
            base = REPO_ROOT / folder
            if base.is_dir():
                py_files.extend(sorted(base.rglob("*.py")))
        self.assertGreater(len(py_files), 25)
        for path in py_files:
            py_compile.compile(str(path), doraise=True)
            src = path.read_text(encoding="utf-8")
            ast.parse(src, filename=str(path))


if __name__ == "__main__":
    unittest.main()
