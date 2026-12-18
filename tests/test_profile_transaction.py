# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from struct import pack
from unittest.mock import patch

from termia.config_io import (
    CONNECTION_STORAGE_ENCRYPTED,
    atomic_write,
    connections_payload,
    write_connections_file,
)
from termia.notes_io import write_notes_file
from termia.profile_transaction import (
    ImportTargetChanged,
    ProfileRecoveryError,
    ProfileTransaction,
)
from termia.stores import ConnectionStore, MasterPasswordRollbackError


class Interrupted(BaseException):
    """Simulate shutdown without entering synchronous rollback."""


class ProtectionRevisionTests(unittest.TestCase):
    @staticmethod
    def open_store(root):
        return ConnectionStore(
            root / "data.json", root / "settings.json", root / "statistics.json",
            root / "lock", root / "history", root / "notes.json",
        )

    def populate(self, root, encrypted=False):
        store = self.open_store(root)
        self.addCleanup(store.close)
        server = store.add_server("Initial", "example.invalid", "synthetic", 22, None)
        store.add_note("Saved", "Initial", server_id=server.id)
        store.save_settings()
        if encrypted:
            store.update_connection_storage_mode("encrypted", "old synthetic")
        return store

    @staticmethod
    def edit(store, target):
        mode = store.data.app.connection_storage_mode
        if target == "data":
            server = replace(store.data.servers[0], name="External")
            write_connections_file(store.path, [], [server], [], mode, store.master_password)
        elif target == "notes":
            note = replace(store.data.notes[0], content="External")
            write_notes_file(store.notes_file_store.path, [note], [], mode, store.master_password)
        else:
            path = store.settings_store.path
            settings = json.loads(path.read_bytes())
            settings["terminal"]["font_size"] = 21
            atomic_write(path, json.dumps(settings).encode())

    def assert_blocked(self, store, operation):
        paths = (store.path, store.notes_file_store.path, store.settings_store.path)
        before = [path.read_bytes() if path.exists() else None for path in paths]
        mode, password = store.data.app.connection_storage_mode, store.master_password
        with self.assertRaises(ImportTargetChanged):
            if operation == "rotate":
                store.change_master_password("old synthetic", "new synthetic")
            else:
                store.update_connection_storage_mode(operation, "new synthetic")
        self.assertTrue(store.profile_stale)
        self.assertFalse(store.recovery_pending)
        self.assertTrue(store.connection_data_incomplete)
        for component in (store, store.settings_store, store.notes_file_store,
                          store.history_store, store.statistics_store):
            self.assertTrue(component.read_only)
        store.save()
        store.save_notes()
        self.assertEqual(before, [path.read_bytes() if path.exists() else None for path in paths])
        self.assertEqual((store.data.app.connection_storage_mode, store.master_password), (mode, password))
        self.assertFalse(store.password_change.path.exists())
        self.assertFalse(store.configuration_change.path.exists())

    def test_edits_before_changing_protection_survive_and_reload(self):
        for operation in ("encrypted", "plain", "rotate"):
            targets = ("data", "notes") if operation == "rotate" else ("data", "notes", "settings")
            for target in targets:
                with self.subTest(operation=operation, target=target), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    encrypted = operation != "encrypted"
                    store = self.populate(root, encrypted)
                    self.edit(store, target)
                    if target == "notes":
                        store.save_settings()
                    store.save_statistics()
                    self.assert_blocked(store, operation)
                    store.close()
                    with closing(self.open_store(root)) as reopened:
                        if encrypted:
                            self.assertTrue(reopened.unlock_connections("old synthetic"))
                        if target == "data":
                            self.assertEqual(reopened.data.servers[0].name, "External")
                        elif target == "notes":
                            self.assertEqual(reopened.data.notes[0].content, "External")
                        else:
                            self.assertEqual(reopened.data.terminal.font_size, 21)
                        self.assertFalse(reopened.read_only)

    def test_rotating_does_not_adopt_or_overwrite_external_preferences(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.populate(Path(tmp), encrypted=True)
            self.edit(store, "settings")
            before = store.settings_store.path.read_bytes()
            store.change_master_password("old synthetic", "new synthetic")
            self.assertEqual(store.settings_store.path.read_bytes(), before)
            self.assert_blocked(store, "plain")

    def test_unverifiable_file_blocks_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.populate(Path(tmp))
            with patch("termia.stores.file_revision", side_effect=PermissionError):
                self.assert_blocked(store, "encrypted")

    def test_disappearing_notes_block_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.populate(Path(tmp), encrypted=True)
            store.notes_file_store.path.unlink()
            self.assert_blocked(store, "rotate")

    def test_dangling_link_cannot_replace_absent_notes(self):
        with tempfile.TemporaryDirectory() as tmp, closing(self.open_store(Path(tmp))) as store:
            dest = Path(tmp) / "external"
            store.notes_file_store.path.symlink_to(dest)
            self.assert_blocked(store, "encrypted")
            self.assertTrue(store.notes_file_store.path.is_symlink())
            self.assertFalse(dest.exists())

    def test_direct_write_cannot_adopt_an_immediate_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.populate(Path(tmp))

            def write_then_replace(*args):
                written = write_connections_file(*args)
                self.edit(store, "data")
                return written

            with patch("termia.stores.write_connections_file", side_effect=write_then_replace):
                store.save_connections()
            self.assert_blocked(store, "encrypted")

    def test_own_saves_and_consecutive_changes_do_not_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.populate(Path(tmp))
            store.update_connection_storage_mode("encrypted", "old synthetic")
            store.save()
            store.save_notes()
            store.change_master_password("old synthetic", "new synthetic")
            store.update_connection_storage_mode("plain")
            self.assertFalse(store.read_only)
            self.assertEqual(store.data.notes[0].content, "Initial")

    def test_confirmed_rollback_allows_password_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.populate(Path(tmp), encrypted=True)

            def fail_notes(path, *chunks, **kwargs):
                if path == store.notes_file_store.path:
                    raise OSError("synthetic write failure")
                return atomic_write(path, *chunks, **kwargs)

            with (
                patch("termia.profile_transaction.atomic_write", side_effect=fail_notes),
                self.assertRaises(OSError),
            ):
                store.change_master_password("old synthetic", "new synthetic")
            self.assertFalse(store.read_only)
            store.change_master_password("old synthetic", "new synthetic")
            self.assertEqual(store.master_password, "new synthetic")


class TransactionRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "data.json"
        self.notes = self.root / "notes.json"
        self.settings = self.root / "settings.json"
        self.journal = self.root / ".data.json.configuration-change"
        self.original = b'{"groups":[],"servers":[]}'
        self.data.write_bytes(self.original)
        self.notes.write_bytes(b"old notes")

    def transaction(self):
        return ProfileTransaction(self.journal, self.data, self.notes, self.settings)

    def store(self):
        return ConnectionStore(
            self.data, self.settings, self.root / "statistics.json", self.root / "lock",
            self.root / "history", self.notes,
        )

    def interrupt(self, updates):
        def write(path, *chunks, **kwargs):
            atomic_write(path, *chunks, **kwargs)
            if path == self.data:
                raise Interrupted()

        with (
            patch("termia.profile_transaction.atomic_write", side_effect=write),
            self.assertRaises(Interrupted),
        ):
            self.transaction().apply(updates)
        self.assertEqual(self.journal.read_bytes()[:8], b"TERMTXN2")

    def test_external_change_to_written_file_blocks_rollback_and_startup(self):
        external = b'{"groups": [], "servers": []}'

        def write(path, *chunks, **kwargs):
            if path == self.notes:
                self.data.write_bytes(external)
                raise OSError("synthetic failure")
            atomic_write(path, *chunks, **kwargs)

        with (
            patch("termia.profile_transaction.atomic_write", side_effect=write),
            self.assertRaises(ProfileRecoveryError),
        ):
            self.transaction().apply({self.data: b"new", self.notes: b"new notes"}, check_revision=lambda: None)
        journal = self.journal.read_bytes()
        with closing(self.store()) as reopened:
            self.assertTrue(reopened.read_only)
            self.assertTrue(reopened.recovery_pending)
            self.assertEqual(self.data.read_bytes(), external)
            self.assertEqual(self.notes.read_bytes(), b"old notes")
            self.assertEqual(self.journal.read_bytes(), journal)

    def test_external_edit_while_encrypting_preserves_the_newer_file(self):
        self.data.unlink()
        self.notes.unlink()

        def encrypt(*args, **kwargs):
            result = connections_payload(*args, **kwargs)
            self.data.write_bytes(b"external")
            return result

        with closing(self.store()) as store:
            store.add_note("Synthetic", "Example")
            store.update_connection_storage_mode(CONNECTION_STORAGE_ENCRYPTED, "old synthetic")
            previous_notes = self.notes.read_bytes()
            with (
                patch("termia.stores.connections_payload", side_effect=encrypt),
                self.assertRaises(MasterPasswordRollbackError),
            ):
                store.change_master_password("old synthetic", "new synthetic")
            self.assertTrue(store.read_only)
            self.assertEqual(self.data.read_bytes(), b"external")
            self.assertEqual(self.notes.read_bytes(), previous_notes)
            self.assertFalse(store.password_change.path.exists())

    def test_password_change_blocks_all_stores_if_staging_fails_after_an_external_edit(self):
        self.data.unlink()
        self.notes.unlink()

        def write(path, *chunks, **kwargs):
            if path == self.notes:
                self.notes.write_bytes(b"external")
                raise OSError("synthetic staging failure")
            atomic_write(path, *chunks, **kwargs)

        with closing(self.store()) as store:
            store.add_note("Synthetic", "Example")
            store.update_connection_storage_mode(CONNECTION_STORAGE_ENCRYPTED, "old synthetic")
            original = self.data.read_bytes()
            with (
                patch("termia.profile_transaction.atomic_write", side_effect=write),
                self.assertRaises(MasterPasswordRollbackError),
            ):
                store.change_master_password("old synthetic", "new synthetic")
            for component in (store, store.notes_file_store, store.settings_store,
                              store.statistics_store, store.history_store):
                self.assertTrue(component.read_only)
            self.assertEqual(store.master_password, "old synthetic")
            self.assertEqual(self.data.read_bytes(), original)
            self.assertEqual(self.notes.read_bytes(), b"external")
            self.assertFalse(store.password_change.path.exists())

    def test_successful_last_write_cannot_confirm_an_edited_first_file(self):
        self.data.unlink()
        self.notes.unlink()

        def write(path, *chunks, **kwargs):
            if path == self.notes:
                self.data.write_bytes(b"external")
            atomic_write(path, *chunks, **kwargs)

        with closing(self.store()) as store:
            store.add_note("Synthetic", "Example")
            store.update_connection_storage_mode(CONNECTION_STORAGE_ENCRYPTED, "old synthetic")
            previous_notes = self.notes.read_bytes()
            with (
                patch("termia.profile_transaction.atomic_write", side_effect=write),
                self.assertRaises(MasterPasswordRollbackError),
            ):
                store.change_master_password("old synthetic", "new synthetic")
            self.assertTrue(store.read_only)
            self.assertEqual(store.master_password, "old synthetic")
            self.assertEqual(self.data.read_bytes(), b"external")
            self.assertNotEqual(self.notes.read_bytes(), previous_notes)
            self.assertTrue(store.password_change.path.exists())

    def test_late_reversion_to_original_rolls_back_the_other_replacement(self):
        def write(path, *chunks, **kwargs):
            if path == self.notes and chunks[0] == b"new notes":
                self.data.write_bytes(self.original)
            atomic_write(path, *chunks, **kwargs)

        with (
            patch("termia.profile_transaction.atomic_write", side_effect=write),
            self.assertRaises(ProfileRecoveryError),
        ):
            self.transaction().apply({self.data: b"new", self.notes: b"new notes"}, check_revision=lambda: None)
        self.assertEqual(self.data.read_bytes(), self.original)
        self.assertEqual(self.notes.read_bytes(), b"old notes")
        self.assertFalse(self.journal.exists())

    def test_direct_write_preflights_all_replacements_before_undo(self):
        def write(path, *chunks, **kwargs):
            if path == self.settings:
                self.notes.write_bytes(b"external")
                raise OSError("synthetic failure")
            atomic_write(path, *chunks, **kwargs)

        with (
            patch("termia.profile_transaction.atomic_write", side_effect=write),
            self.assertRaises(ProfileRecoveryError),
        ):
            self.transaction().apply({self.data: b"new", self.notes: b"new notes", self.settings: b"settings"})
        self.assertEqual(self.data.read_bytes(), b"new")
        self.assertEqual(self.notes.read_bytes(), b"external")
        self.assertFalse(self.settings.exists())
        with self.assertRaises(ProfileRecoveryError):
            self.transaction().restore()
        self.assertEqual(self.data.read_bytes(), b"new")
        self.assertTrue(self.journal.is_file())
        self.notes.write_bytes(b"old notes")
        self.transaction().restore()
        self.assertEqual(self.data.read_bytes(), self.original)
        self.assertFalse(self.journal.exists())

    def test_rollback_checks_for_edits_while_staging_original(self):
        self.interrupt({self.data: b"new", self.notes: b"new notes"})

        def write(path, *chunks, **kwargs):
            self.notes.write_bytes(b"external")
            atomic_write(path, *chunks, **kwargs)

        with (
            patch("termia.profile_transaction.atomic_write", side_effect=write),
            self.assertRaises(ProfileRecoveryError),
        ):
            self.transaction().restore()
        self.assertEqual(self.data.read_bytes(), b"new")
        self.assertEqual(self.notes.read_bytes(), b"external")
        self.assertTrue(self.journal.is_file())

    def test_previously_absent_file_is_removed_only_if_unchanged(self):
        self.data.unlink()
        self.interrupt({self.data: b"new"})
        self.data.write_bytes(b"external")
        with self.assertRaises(ProfileRecoveryError):
            self.transaction().restore()
        self.assertEqual(self.data.read_bytes(), b"external")
        self.data.write_bytes(b"new")
        self.transaction().restore()
        self.assertFalse(self.data.exists())
        self.assertFalse(self.journal.exists())

    def test_deletion_or_redirection_does_not_restore_over_external_target(self):
        self.interrupt({self.data: b"new"})
        self.data.unlink()
        with self.assertRaises(ProfileRecoveryError):
            self.transaction().restore()
        self.assertFalse(self.data.exists())
        other = self.root / "other.json"
        other.write_bytes(b"new")
        self.data.symlink_to(other)
        with self.assertRaises(ProfileRecoveryError):
            self.transaction().restore()
        self.assertEqual(other.read_bytes(), b"new")
        self.assertTrue(self.journal.is_file())

    def test_damaged_journal_never_restores_a_partial_snapshot(self):
        self.interrupt({self.data: b"new"})
        journal = self.journal.read_bytes()
        for damaged in (journal[:-1], journal[:-1] + bytes([journal[-1] ^ 1])):
            self.journal.write_bytes(damaged)
            with self.assertRaises(ProfileRecoveryError):
                self.transaction().restore()
            self.assertEqual(self.data.read_bytes(), b"new")
            self.assertEqual(self.journal.read_bytes(), damaged)

    def test_legacy_journals_still_restore(self):
        for signature, notes_size in ((b"TERMTXN1", 0xFFFFFFFF), (b"TERMROT1", 0)):
            with self.subTest(signature=signature):
                self.journal.write_bytes(pack(">8sII", signature, len(self.original), notes_size) + self.original)
                self.data.write_bytes(b"new")
                ProfileTransaction(self.journal, self.data, self.notes).restore()
                self.assertEqual(self.data.read_bytes(), self.original)
                self.assertEqual(self.notes.read_bytes(), b"old notes")
                self.assertFalse(self.journal.exists())
