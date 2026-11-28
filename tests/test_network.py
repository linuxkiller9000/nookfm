"""Server connections: URIs, mount points, saved list, connect dialog, settings."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox, QLineEdit

from nookfm.core.application import NookCoreApp
from nookfm.core.config import default_config
from nookfm.navigation import network as net
from nookfm.navigation.network import (
    NetworkLocation,
    forget_location,
    is_mounted,
    mount,
    mount_command,
    mount_point,
    mount_root,
    parse_uri,
    saved_locations,
    save_location,
    to_uri,
)
from nookfm.settings.pages.feature_pages import build_network_page


class TestUris(unittest.TestCase):
    def test_sftp_round_trip(self) -> None:
        loc = parse_uri("sftp://deploy@files.example.com:2222/srv/www")
        self.assertEqual(loc.kind, "sftp")
        self.assertEqual(loc.user, "deploy")
        self.assertEqual(loc.host, "files.example.com")
        self.assertEqual(loc.port, 2222)
        self.assertEqual(loc.path, "srv/www")
        self.assertEqual(to_uri(loc), "sftp://deploy@files.example.com:2222/srv/www")

    def test_smb_and_bare_host(self) -> None:
        share = parse_uri("smb://work/backups")
        self.assertEqual((share.kind, share.host, share.path), ("smb", "work", "backups"))
        bare = parse_uri("nas.local")
        self.assertEqual((bare.kind, bare.host, bare.path), ("sftp", "nas.local", ""))
        self.assertIsNone(parse_uri("   "))

    def test_slug_and_display(self) -> None:
        loc = NetworkLocation("sftp", "Files.Example.com", "deploy", 22, "srv/www")
        self.assertEqual(loc.slug, "sftp-deploy-files.example.com-srv-www")
        self.assertEqual(loc.display, "deploy@Files.Example.com:srv/www")
        named = NetworkLocation("smb", "work", "", 0, "backups", "Office backups")
        self.assertEqual(named.display, "Office backups")


class TestMounting(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-net-"))
        self.core = NookCoreApp(base_dir_override=self.dir / "state", load_plugins=False)

    def test_mount_root_defaults_under_home(self) -> None:
        root = mount_root(self.core.config)
        self.assertTrue(str(root).endswith("nookfm/mounts"))
        self.core.config.set("network.mount_root", str(self.dir / "mnt"))
        self.assertEqual(mount_root(self.core.config), self.dir / "mnt")

    def test_mount_point_and_state(self) -> None:
        loc = NetworkLocation("sftp", "nas", "me", 22, "data")
        point = mount_point(loc, self.dir)
        self.assertEqual(point, self.dir / "sftp-me-nas-data")
        self.assertFalse(is_mounted(loc, self.dir))

    def test_sshfs_command_uses_keys_and_options(self) -> None:
        loc = NetworkLocation("sftp", "nas", "me", 2222, "data")
        with mock.patch.object(net.shutil, "which", return_value="/usr/bin/sshfs"):
            argv = mount_command(loc, self.dir / "mnt", config=self.core.config)
        self.assertIn("me@nas:data", argv)
        self.assertIn("BatchMode=yes", " ".join(argv))
        self.assertEqual(argv[argv.index("-p") + 1], "2222")

    def test_missing_sshfs_explains_itself(self) -> None:
        loc = NetworkLocation("sftp", "nas", "me")
        with mock.patch.object(net.shutil, "which", return_value=None):
            result = mount(loc, self.dir, config=self.core.config)
        self.assertFalse(result.ok)
        self.assertIn("sshfs", result.message)

    def test_missing_gio_explains_itself(self) -> None:
        loc = NetworkLocation("smb", "work", path="backups")
        with mock.patch.object(net.shutil, "which", return_value=None):
            result = mount(loc, self.dir, config=self.core.config)
        self.assertFalse(result.ok)
        self.assertIn("gio", result.message)


class TestSaved(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-netsaved-"))
        self.core = NookCoreApp(base_dir_override=self.dir / "state", load_plugins=False)

    def test_save_list_forget(self) -> None:
        loc = NetworkLocation("sftp", "nas", "me", 22, "data", "NAS")
        save_location(self.core.config, loc)
        self.assertEqual([l.host for l in saved_locations(self.core.config)], ["nas"])
        save_location(self.core.config, loc)  # no duplicate
        self.assertEqual(len(saved_locations(self.core.config)), 1)
        forget_location(self.core.config, loc)
        self.assertEqual(saved_locations(self.core.config), [])

    def test_old_string_entries_still_read(self) -> None:
        self.core.config.set("network.locations", ["sftp://a@b/c"])
        locs = saved_locations(self.core.config)
        self.assertEqual(locs[0].host, "b")


class TestDialogAndSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="nookfm-netdlg-"))
        self.core = NookCoreApp(base_dir_override=self.dir / "state", load_plugins=False)

    def test_defaults_and_page(self) -> None:
        defaults = default_config()["network"]
        for key in ("mount_root", "sshfs_options", "remember_locations"):
            self.assertIn(key, defaults)
        self.assertIn("connect_server", default_config()["shortcuts"])
        page = build_network_page(self.core, None)
        self.assertTrue(page.findChildren(QLineEdit))
        self.assertTrue(page.findChildren(QCheckBox))

    def test_dialog_reads_typed_fields(self) -> None:
        from nookfm.ui.dialogs.network import NetworkDialog

        dlg = NetworkDialog(self.core)
        dlg._kind.setCurrentIndex(dlg._kind.findData("sftp"))
        dlg._host.setText("nas")
        dlg._user.setText("me")
        dlg._port.setValue(2222)
        dlg._path.setText("/data/")
        dlg._label.setText("NAS")
        loc = dlg.location()
        self.assertEqual((loc.host, loc.user, loc.port, loc.path, loc.label),
                         ("nas", "me", 2222, "data", "NAS"))
        dlg.deleteLater()

    def test_address_field_fills_the_form(self) -> None:
        from nookfm.ui.dialogs.network import NetworkDialog

        dlg = NetworkDialog(self.core)
        dlg._uri.setText("smb://work/backups")
        dlg._fill_from_uri()
        self.assertEqual(dlg._host.text(), "work")
        self.assertEqual(dlg._path.text(), "backups")
        self.assertFalse(dlg._port.isEnabled())
        dlg.deleteLater()

    def test_connect_without_host_says_so(self) -> None:
        from nookfm.ui.dialogs.network import NetworkDialog

        dlg = NetworkDialog(self.core)
        dlg.connect_new()
        self.assertIn("server name", dlg._status.text())
        dlg.deleteLater()

    def test_forget_removes_a_saved_server(self) -> None:
        from nookfm.ui.dialogs.network import NetworkDialog

        save_location(self.core.config, NetworkLocation("sftp", "nas", "me", 22, "data", "NAS"))
        dlg = NetworkDialog(self.core)
        self.assertEqual(dlg._saved.count(), 1)
        dlg._saved.setCurrentRow(0)
        dlg.forget_saved()
        self.assertEqual(dlg._saved.count(), 0)
        self.assertEqual(saved_locations(self.core.config), [])
        dlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
