"""The paru PKGBUILD and the local repository script, checked without makepkg."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AUR = REPO / "packaging" / "aur"
PKGBUILD = AUR / "PKGBUILD"
SRCINFO = AUR / ".SRCINFO"
SCRIPT = AUR / "make-local-repo.sh"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def shell_value(text: str, name: str) -> str:
    block = re.search(rf"^{name}=\(\s*(.*?)\)", text, re.MULTILINE | re.DOTALL)
    if block:
        return block.group(1)
    match = re.search(rf"^{name}=((?:[^'\"()\s]|'[^']*'|\"[^\"]*\")+)\s*$", text, re.MULTILINE)
    if match:
        return match.group(1).strip("'\"")
    return ""


class TestPkgbuild(unittest.TestCase):
    def test_files_exist(self) -> None:
        for path in (PKGBUILD, SRCINFO, SCRIPT, REPO / "packaging" / "arch" / "PKGBUILD"):
            self.assertTrue(path.is_file(), path)

    @unittest.skipUnless(shutil.which("bash"), "bash is not installed")
    def test_shell_syntax(self) -> None:
        for path in (PKGBUILD, SCRIPT):
            proc = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, f"{path}: {proc.stderr}")

    def test_required_fields(self) -> None:
        text = read(PKGBUILD)
        for field in ("pkgname", "pkgver", "pkgrel", "pkgdesc", "arch", "license",
                      "depends", "makedepends", "source", "sha256sums"):
            self.assertTrue(shell_value(text, field), f"missing {field}")
        self.assertEqual(shell_value(text, "pkgname"), "nookfm-git")
        self.assertIn("provides=('nookfm')", text)
        self.assertIn("conflicts=('nookfm')", text)

    def test_version_matches_the_app(self) -> None:
        from nookfm import __version__

        self.assertEqual(shell_value(read(PKGBUILD), "pkgver"), __version__)
        self.assertIn(f"pkgver = {__version__}", read(SRCINFO))

    def test_source_is_the_branch_not_a_tarball(self) -> None:
        text = read(PKGBUILD)
        self.assertIn("git+https://github.com/linuxkiller9000/nookfm.git", text)
        self.assertIn("#branch=ui/phase1-thunar-parity", text)
        self.assertIn("sha256sums=('SKIP')", text)
        self.assertNotIn("main#branch", text)

    def test_pkgver_function_uses_the_commit(self) -> None:
        text = read(PKGBUILD)
        self.assertIn("pkgver()", text)
        self.assertIn("git rev-list --count HEAD", text)
        self.assertIn("git rev-parse --short HEAD", text)

    def test_installs_desktop_icon_and_docs(self) -> None:
        text = read(PKGBUILD)
        for target in (
            "/usr/share/applications/nookfm.desktop",
            "/usr/share/icons/hicolor/scalable/apps/nookfm.svg",
            "/usr/share/doc/${pkgname}/README.md",
        ):
            self.assertIn(target, text)

    def test_srcinfo_matches_pkgbuild(self) -> None:
        srcinfo = read(SRCINFO)
        self.assertIn("pkgbase = nookfm-git", srcinfo)
        self.assertIn("pkgname = nookfm-git", srcinfo)
        self.assertIn("provides = nookfm", srcinfo)
        self.assertIn("conflicts = nookfm", srcinfo)
        self.assertIn("sha256sums = SKIP", srcinfo)
        self.assertIn("#branch=ui/phase1-thunar-parity", srcinfo)
        pkgbuild_deps = set(re.findall(r"^\s+'([a-z0-9_.-]+):", read(PKGBUILD), re.MULTILINE))
        srcinfo_deps = set(re.findall(r"^\toptdepends = ([a-z0-9_.-]+):", srcinfo, re.MULTILINE))
        self.assertEqual(pkgbuild_deps, srcinfo_deps)


class TestLocalRepoScript(unittest.TestCase):
    def test_is_executable_and_checks_tools(self) -> None:
        self.assertTrue(os.access(SCRIPT, os.X_OK), "make-local-repo.sh must be executable")
        text = read(SCRIPT)
        for needle in ("makepkg", "repo-add", "pacman -S base-devel pacman-contrib", "nookfm-local.db.tar.gz"):
            self.assertIn(needle, text)

    def test_prints_a_pacman_stanza(self) -> None:
        text = read(SCRIPT)
        self.assertIn("[nookfm-local]", text)
        self.assertIn("SigLevel = Optional TrustAll", text)
        self.assertIn("Server = file://", text)

    def test_docs_explain_both_routes(self) -> None:
        doc = read(REPO / "docs" / "PACKAGING.md")
        self.assertIn("paru -Bi .", doc)
        self.assertIn("./make-local-repo.sh", doc)
        self.assertIn("[nookfm-local]", doc)
        self.assertIn("mpv", doc)


if __name__ == "__main__":
    unittest.main()
