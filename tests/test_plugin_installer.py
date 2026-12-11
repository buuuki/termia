import base64
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from gi.repository import GLib

from termia.addon_catalog import RELEASE_PATH, SIGNATURE_DOMAIN, verify_catalog
from termia.plugin_installer import (
    SIGNED_PENDING,
    VERSION,
    PluginInstaller,
    PluginInstallError,
)
from termia.plugin_runtime import PluginRuntime


def package(identifier="diagnostics", extra=None, *, version=VERSION):
    files = {
        f"{identifier}/plugin.json": json.dumps({
            "id": identifier, "name": {"en": identifier}, "version": version,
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


class SignedPluginInstallerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "plugins"
        self.key = Ed25519PrivateKey.generate()
        self.runtime = PluginRuntime(
            self.root, self.root.parent / "profile", {}, catalog_key=self.key.public_key(),
        )
        self.addCleanup(self.runtime.close)
        self.installer = self.runtime.installer

    def signed_entry(self, archive, version, revision):
        filename = f"termia-plugin-fixture-{version}.tar.gz"
        payload = json.dumps({
            "schema": 1,
            "revision": revision,
            "addons": [{
                "id": "fixture",
                "version": version,
                "api_version": 2,
                "url": f"{RELEASE_PATH}v{version}/{filename}",
                "sha256": hashlib.sha256(archive).hexdigest(),
                "name": {"en": "Fixture"},
            }],
        }).encode()
        document = json.dumps({
            "payload": base64.b64encode(payload).decode("ascii"),
            "signature": base64.b64encode(self.key.sign(SIGNATURE_DOMAIN + payload)).decode("ascii"),
        }).encode()
        return verify_catalog(document, self.key.public_key()).entries[0]

    def install(self, version, revision=1, *, replacement=False):
        archive = package("fixture", version=version)
        entry = self.signed_entry(archive, version, revision)
        with patch.object(self.installer.catalog_client, "read", return_value=archive):
            self.installer.install_catalog_entry(entry, Event(), replacement)
        return entry

    def test_signed_download_installs_addon_and_replacement_applies_on_restart(self):
        self.install("1.0")
        self.runtime.register_installed("fixture")
        self.runtime.set_enabled("fixture", True)
        self.install("1.1", revision=2, replacement=True)
        self.assertEqual(self.runtime.plugins["fixture"].version, "1.0")
        self.assertTrue(self.installer.replacement_pending("fixture"))
        self.runtime.close()
        self.installer.hold_runtime(apply_pending=True)
        self.assertFalse(self.installer.replacement_pending("fixture"))
        plugin = self.runtime.read_manifest(self.root / "fixture" / "plugin.json")
        self.assertEqual(plugin.version, "1.1")
        self.assertTrue(self.runtime._enabled(plugin))

    def test_removal_scheduled_during_download_blocks_replacement(self):
        self.install("1.0")
        other = PluginInstaller(self.root, self.runtime.read_manifest)
        archive = package("fixture", version="1.1")
        entry = self.signed_entry(archive, "1.1", 2)

        def finish_download(*_args):
            other.schedule_removal("fixture")
            return archive

        with (patch.object(self.installer.catalog_client, "read", side_effect=finish_download),
              self.assertRaisesRegex(PluginInstallError, "addon_remove_restart")):
            self.installer.install_catalog_entry(entry, Event(), replacement=True)

        self.assertTrue(self.installer.removal_pending("fixture"))
        self.assertFalse(self.installer.replacement_pending("fixture"))
        installed = self.runtime.read_manifest(self.root / "fixture" / "plugin.json")
        self.assertEqual(installed.version, "1.0")

    def test_staged_replacement_blocks_removal_in_another_instance(self):
        self.install("1.0")
        self.install("1.1", revision=2, replacement=True)
        other = PluginInstaller(self.root, self.runtime.read_manifest)

        with self.assertRaisesRegex(PluginInstallError, "addon_remove_failed"):
            other.schedule_removal("fixture")

        self.assertFalse(other.removal_pending("fixture"))
        self.assertTrue(other.replacement_pending("fixture"))

    def test_uninstall_waits_for_other_instances_and_allows_reinstall(self):
        self.install("1.0")
        self.runtime.register_installed("fixture")
        plugin = self.runtime.plugins["fixture"]
        self.runtime._save(plugin, True)
        profile_data = self.runtime.profile / "fixture-data"
        profile_data.write_text("keep")
        second = PluginInstaller(self.root, self.runtime.read_manifest)
        self.addCleanup(second.close)
        second.hold_runtime()
        self.installer.schedule_removal("fixture")
        self.runtime.close()
        self.installer.hold_runtime(apply_pending=True)
        self.assertTrue(self.installer.has_destination("fixture"))
        self.assertTrue(self.installer.removal_pending("fixture"))
        self.installer.close()
        second.close()

        archived = self.root.parent / "trashed-fixture"
        with patch("termia.plugin_installer.Gio.File.new_for_path") as new_for_path:
            new_for_path.side_effect = lambda name: Mock(trash=lambda _cancel: Path(name).rename(archived))
            self.installer.hold_runtime(apply_pending=True)
        self.assertFalse(self.installer.has_destination("fixture"))
        self.assertFalse(self.installer.removal_pending("fixture"))
        self.assertTrue((archived / "plugin.json").exists())
        self.assertEqual(profile_data.read_text(), "keep")

        self.install("1.0")
        restored = self.runtime.read_manifest(self.root / "fixture" / "plugin.json")
        self.assertTrue(self.runtime._enabled(restored))

    def test_trash_failure_keeps_installed_package_and_request(self):
        self.install("1.0")
        self.runtime.register_installed("fixture")
        self.installer.schedule_removal("fixture")
        self.runtime.close()

        with (patch("termia.plugin_installer.Gio.File.new_for_path") as new_for_path,
              self.assertLogs("termia.plugin_installer", level="ERROR")):
            new_for_path.return_value.trash.side_effect = GLib.Error("synthetic trash failure")
            self.installer.hold_runtime(apply_pending=True)

        self.assertTrue(self.installer.has_destination("fixture"))
        self.assertTrue(self.installer.removal_pending("fixture"))
        self.assertIn("fixture", self.installer.removal_failures)

    def test_archive_version_must_match_signed_entry(self):
        archive = package("fixture", version="1.0")
        entry = self.signed_entry(archive, "1.1", 1)
        with (patch.object(self.installer.catalog_client, "read", return_value=archive),
              self.assertRaisesRegex(PluginInstallError, "invalid_archive")):
            self.installer.install_catalog_entry(entry, Event())
        self.assertFalse(self.installer.has_destination("fixture"))

    def test_tampered_staged_archive_keeps_the_installed_version(self):
        self.install("1.0")
        self.installer.hold_runtime()
        self.install("1.1", revision=2, replacement=True)
        archive = next(self.root.glob("*/fixture/archive.tar.gz"))
        archive.write_bytes(b"damaged")
        self.installer.close()
        with self.assertLogs("termia.plugin_installer", level="ERROR"):
            self.installer.hold_runtime(apply_pending=True)
        self.assertFalse(self.installer.replacement_pending("fixture"))
        plugin = self.runtime.read_manifest(self.root / "fixture" / "plugin.json")
        self.assertEqual(plugin.version, "1.0")

    def test_incomplete_staged_replacement_can_be_retried(self):
        self.install("1.0")
        self.installer.hold_runtime()
        stage = self.root / SIGNED_PENDING / "fixture"
        for missing_file in ("catalog.json", "archive.tar.gz"):
            with self.subTest(missing_file=missing_file):
                self.install("1.1", revision=2, replacement=True)
                (stage / missing_file).unlink()
                self.installer.close()
                with self.assertLogs("termia.plugin_installer", level="ERROR"):
                    self.installer.hold_runtime(apply_pending=True)
                self.assertFalse(self.installer.replacement_pending("fixture"))
                plugin = self.runtime.read_manifest(self.root / "fixture" / "plugin.json")
                self.assertEqual(plugin.version, "1.0")

        self.install("1.1", revision=2, replacement=True)
        self.installer.close()
        self.installer.hold_runtime(apply_pending=True)
        plugin = self.runtime.read_manifest(self.root / "fixture" / "plugin.json")
        self.assertEqual(plugin.version, "1.1")
