# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from termia.app import TermiaWindow
from termia.config_io import atomic_write
from termia.notes_contract import NotesData
from termia.stores import ConnectionStore, ReadOnlyStoreError


class ProfileProtectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.settings = self.root / "settings.json"
        self.notes = self.root / "notes.json"
        self.data = self.root / "data.json"

    def open_store(self):
        return ConnectionStore(
            self.data, self.settings, self.root / "statistics.json",
            self.root / "lock", self.root / "history", self.notes,
        )

    def encrypted_profile(self):
        with closing(self.open_store()) as store:
            server = store.add_server("Example", "server.invalid", "synthetic", 22, None)
            store.add_note("Saved", "Keep this note", server_id=server.id)
            store.update_connection_storage_mode("encrypted", "old synthetic")

    def test_transient_notes_read_failure_prevents_password_rotation(self):
        self.encrypted_profile()
        originals = self.data.read_bytes(), self.notes.read_bytes()
        with closing(self.open_store()) as store:
            with (
                patch("termia.notes_store.read_storage_json", side_effect=OSError),
                patch.object(store.notes_file_store, "backup_invalid_file", return_value=None),
            ):
                self.assertTrue(store.unlock_connections("old synthetic"))
            self.assertTrue(store.notes_file_store.recovery_messages)
            self.assertEqual(store.data.notes, [])
            self.assertTrue(store.recovery_pending)
            backup = self.root / "backup.json"
            backup.write_bytes(originals[1])
            with self.assertRaises(ValueError):
                NotesData(store).export_notes(backup, None)
            self.assertEqual(backup.read_bytes(), originals[1])
            with self.assertRaises(ReadOnlyStoreError):
                store.add_note("Additional", "Do not replace unread notes")
            with self.assertRaises(ReadOnlyStoreError):
                store.change_master_password("old synthetic", "new synthetic")
            self.assertEqual(store.master_password, "old synthetic")
            self.assertFalse(store.password_change.path.exists())
            self.assertEqual((self.data.read_bytes(), self.notes.read_bytes()), originals)
        with closing(self.open_store()) as reopened:
            self.assertTrue(reopened.unlock_connections("old synthetic"))
            self.assertEqual(reopened.data.notes[0].content, "Keep this note")
            reopened.change_master_password("old synthetic", "new synthetic")

    def test_notes_export_guards_profile_paths_and_allows_healthy_secondary(self):
        with closing(self.open_store()) as writer:
            writer.add_note("Saved", "Body")
            original = self.notes.read_bytes()
            link = self.root / "alias"
            link.symlink_to(self.notes)
            with closing(self.open_store()) as reader:
                self.assertTrue(reader.read_only)
                api = NotesData(reader)
                for path in (link, self.notes, self.data, self.root / ".profile-restore"):
                    with self.subTest(path=path), self.assertRaises(FileExistsError):
                        api.export_notes(path, None)
                self.assertEqual(self.notes.read_bytes(), original)
                backup = self.root / "export.json"
                api.export_notes(backup, None)
                self.assertEqual(api.read_import(backup, None)[0][0].content, "Body")

    def test_unlock_preserves_preferences_edited_while_locked(self):
        self.encrypted_profile()
        with closing(self.open_store()) as store:
            external = json.loads(self.settings.read_bytes())
            external["terminal"]["font_size"] = 21
            contents = json.dumps(external).encode()
            atomic_write(self.settings, contents)
            self.assertFalse(store.unlock_connections("wrong synthetic"))
            self.assertTrue(store.unlock_connections("old synthetic"))
            self.assertTrue(store.profile_stale)
            self.assertTrue(store.read_only)
            self.assertFalse(store.recovery_pending)
            store.save()
            self.assertEqual(self.settings.read_bytes(), contents)
        with closing(self.open_store()) as reopened:
            self.assertTrue(reopened.unlock_connections("old synthetic"))
            self.assertEqual(reopened.data.terminal.font_size, 21)
            self.assertFalse(reopened.read_only)

    def test_unlock_does_not_recreate_removed_preferences_during_load(self):
        self.encrypted_profile()
        with closing(self.open_store()) as store:
            self.settings.unlink()
            self.assertTrue(store.unlock_connections("old synthetic"))
            self.assertTrue(store.profile_stale)
            self.assertFalse(self.settings.exists())

    def test_unlock_checks_preferences_again_before_replacement(self):
        self.encrypted_profile()
        original = self.settings.read_bytes()

        def intervene(path, contents, *, before_replace):
            def edit():
                atomic_write(self.settings, original + b"\n")
                before_replace()

            atomic_write(path, contents, before_replace=edit)

        with closing(self.open_store()) as store, patch("termia.stores.atomic_write", side_effect=intervene):
            self.assertTrue(store.unlock_connections("old synthetic"))
            self.assertTrue(store.profile_stale)
            self.assertEqual(self.settings.read_bytes(), original + b"\n")

    def test_exports_reserve_recovery_paths_in_both_generations(self):
        with closing(self.open_store()) as store:
            names = [".profile-restore"]
            for name in ("data.json", "connections.json"):
                names.extend((f".{name}.password-change", f".{name}.configuration-change"))
            for name in names:
                target = self.root / name
                link = self.root / f"link-{name}"
                link.symlink_to(target)
                for chosen in (target, link, target / "export.json", link / "export.json"):
                    with self.subTest(path=chosen), self.assertRaises(FileExistsError):
                        store.export_sections(chosen, {"connections"})
                    self.assertFalse(target.exists())
                    self.assertTrue(link.is_symlink())

    def test_migration_snapshots_and_links_are_protected(self):
        with closing(self.open_store()) as store:
            backup = self.root / ".before-data-example"
            backup.mkdir()
            original = backup / "connections.json"
            marker = backup / "COMPLETE"
            original.write_bytes(b"saved")
            marker.touch()
            alias = self.root / "linked-directory"
            alias.symlink_to(backup)
            link = self.root / "linked-file"
            link.symlink_to(original)
            outside = self.root / "export.json"
            outbound = backup / "settings.json"
            outbound.symlink_to(outside)
            stage = self.root / ".migrating-example" / "originals" / "notes.json"
            for chosen in (original, marker, alias / "connections.json", link, outbound, stage):
                with self.subTest(path=chosen), self.assertRaises(FileExistsError):
                    store.export_sections(chosen, {"settings"})
            self.assertEqual(original.read_bytes(), b"saved")
            self.assertEqual(marker.read_bytes(), b"")
            self.assertFalse(outside.exists())
            self.assertFalse(stage.exists())
            store.export_sections(outside, {"settings"})
            self.assertIn("app", json.loads(outside.read_bytes()))

    def test_stale_unlock_shows_the_profile_warning_and_skips_restore(self):
        window = Mock()
        window.t = lambda key: key
        window.store = SimpleNamespace(unlock_connections=Mock(return_value=True), profile_stale=True)
        TermiaWindow.on_unlock_connections_requested(window)
        window.toast_label.set_error.assert_called_once_with("profile_changed_on_disk")
        window.toast_label.set_label.assert_not_called()
        window.unlock_password_entry.set_text.assert_called_once_with("")
        window.session_snapshot_store.load.assert_not_called()
        window.schedule_startup_local_terminal.assert_called_once_with()
