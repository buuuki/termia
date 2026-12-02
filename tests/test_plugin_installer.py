import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from termia.plugin_installer import VERSION, PluginInstallError
from termia.plugin_runtime import PluginRuntime


def package(identifier="diagnostics", extra=None):
    files = {
        f"{identifier}/plugin.json": json.dumps({
            "id": identifier, "name": {"en": identifier}, "version": VERSION,
            "icon": "test-symbolic", "module": "sample", "api_version": 2,
            "capabilities": [], "default_enabled": True,
        }).encode(),
        f"{identifier}/src/sample/__init__.py": (
            b"API_VERSION = 2\n"
            b"class Controller:\n"
            b"    def show(self, language): pass\n"
            b"    def close(self): pass\n"
            b"def create(): return Controller()\n"
        ),
    }
    if extra:
        files.update(extra)
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w:gz") as archive:
        for name, data in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return result.getvalue()


class PluginInstallerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "plugins"
        self.runtime = PluginRuntime(self.root, self.root.parent / "profile", {})
        self.addCleanup(self.runtime.close)
        self.installer = self.runtime.installer

    def download(self, archive):
        digest = hashlib.sha256(archive).hexdigest()
        filename = f"termia-plugin-diagnostics-{VERSION}.tar.gz"
        checksum = f"{digest}  {filename}\n".encode()

        def read(url, cancel, limit):
            return checksum if url.endswith(".sha256") else archive

        return patch.multiple(
            "termia.plugin_installer",
            OFFICIAL_ADDONS={"diagnostics": digest},
        ), patch.object(self.installer.client, "read", side_effect=read)

    def test_install_register_and_activate_without_restart(self):
        archive = package()
        mapping, download = self.download(archive)
        with mapping, download:
            self.installer.install("diagnostics", Event())
            self.runtime.register_installed("diagnostics")
        self.assertIn("diagnostics", self.runtime.plugins)
        self.assertFalse(self.runtime.plugins["diagnostics"].requested_enabled)
        self.runtime.set_enabled("diagnostics", True)
        self.assertIsNotNone(self.runtime.plugins["diagnostics"].instance)
        self.assertTrue((self.root / "diagnostics/plugin.json").is_file())

    def test_invalid_checksum_leaves_destination_untouched(self):
        archive = package()
        mapping, download = self.download(archive)
        with (mapping, download, patch.object(self.installer.client, "read", return_value=b"bad"),
              self.assertRaisesRegex(PluginInstallError, "checksum")):
            self.installer.install("diagnostics", Event())
        self.assertFalse(self.root.exists())

    def test_archive_path_traversal_is_rejected(self):
        archive = package(extra={"diagnostics/../../escape": b"bad"})
        mapping, download = self.download(archive)
        with mapping, download, self.assertRaisesRegex(PluginInstallError, "invalid_archive"):
            self.installer.install("diagnostics", Event())
        self.assertFalse((self.root / "diagnostics").exists())
        self.assertFalse((self.root.parent / "escape").exists())

    def test_replacement_is_staged_until_restart(self):
        archive = package()
        mapping, download = self.download(archive)
        with mapping, download:
            self.installer.install("diagnostics", Event())
            old = self.root / "diagnostics" / "old.txt"
            old.write_text("old")
            self.installer.install("diagnostics", Event(), replacement=True)
            self.assertTrue(old.exists())
            self.installer.hold_runtime(apply_pending=True)
            self.assertFalse(old.exists())
            self.assertTrue((self.root / "diagnostics/plugin.json").is_file())


if __name__ == "__main__":
    unittest.main()
