# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from contextlib import closing
from itertools import combinations
from pathlib import Path
from struct import pack
from unittest.mock import patch

from termia.config_io import (
    InvalidMasterPasswordError,
    MissingMasterPasswordError,
    atomic_write,
    read_connections_payload,
    write_connections_file,
)
from termia.connection_import import ConnectionImport
from termia.keybindings import KeybindingError
from termia.models import (
    CommandSnippet,
    Group,
    LocalTerminalProfile,
    NoteCategory,
    Server,
    TerminalAppearance,
    Workspace,
)
from termia.notes_io import encode_notes_export
from termia.profile_transaction import ImportTargetChanged, ProfileRecoveryError
from termia.stores import ConnectionStore


class CategoryTransferTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.document = self.root / "transfer.json"
        self.source = self.open_store("source")
        self.addCleanup(self.source.close)
        data = self.source.data
        data.groups = [Group("group", "Group")]
        data.servers = [Server("server", "SSH", "example.invalid", "demo", group_id="group")]
        data.local_terminals = [LocalTerminalProfile("local", "Shell")]
        pane = {"type": "pane", "connection_type": "local", "connection_id": ""}
        data.workspaces = [Workspace("workspace", "Layout", [{"layout": pane}])]
        data.snippets = [CommandSnippet("hello", "Hello", "echo hello", "Examples")]
        data.snippet_categories = ["Examples"]
        data.app.keybindings["snippet:hello"] = "Ctrl+Alt+F"
        data.terminal_appearances = [TerminalAppearance("blue", "Blue", font_size=16)]
        data.terminal.font_size = 18
        self.source.save()

    def open_store(self, name):
        root = self.root / name
        return ConnectionStore(
            root / "data.json", root / "settings.json", root / "statistics.json",
            root / "lock", root / "history", root / "notes.json",
        )

    def review(self, target, password=None):
        return ConnectionImport(
            self.document, password, target.data, in_use=frozenset(), revision=target.import_revision(),
        )

    def test_round_trip_all_nonempty_category_selections(self):
        sections = {
            "connections": {"groups", "servers"},
            "local_terminals": {"local_terminals"},
            "workspaces": {"workspaces"},
            "snippets": {"snippets", "snippet_categories"},
            "appearances": {"terminal_appearances"},
            "settings": {"settings"},
            "notes": {"notes", "note_categories"},
        }
        self.source.add_note("Private", "Only when selected")
        for size in range(1, len(sections) + 1):
            for selection in combinations(sections, size):
                with self.subTest(selection=selection), closing(self.open_store("-".join(selection))) as target:
                    self.source.export_sections(self.document, set(selection))
                    raw = read_connections_payload(self.document)
                    fields = set().union(*(sections[key] for key in selection))
                    if selection == ("settings",):
                        fields = {"app", "terminal"}
                    self.assertEqual(set(raw), fields | {"schema_version"})
                    if "settings" in selection:
                        app = raw.get("settings", raw)["app"]
                        local = {"connection_storage_mode", "statistics_enabled", "debug_enabled", "sftp_enabled"}
                        local.update({"send_password_shortcut", "send_password_enter"})
                        self.assertTrue(local.isdisjoint(app))
                        self.assertNotIn("send_password", app["keybindings"])
                        self.assertEqual("snippet:hello" in app["keybindings"], "snippets" in selection)
                    review = self.review(target)
                    self.assertEqual(set(review.available), set(selection))
                    previous_size = target.data.terminal.font_size
                    target.import_connections(review)
                    expected_size = 18 if "settings" in selection else previous_size
                    self.assertEqual(target.data.terminal.font_size, expected_size)
                    for field in fields - {"settings", "app", "terminal"}:
                        self.assertEqual(getattr(target.data, field), getattr(self.source.data, field))
                    self.assertEqual(bool(target.data.notes), "notes" in selection)

    def test_notes_only_backs_up_destination_and_detaches_unverified_links(self):
        self.source.add_note("Private", "Portable", server_id="server")
        self.source.export_sections(self.document, {"notes"})
        with closing(self.open_store("target")) as target:
            target.data.servers = list(self.source.data.servers)
            target.save()
            original = target.path.read_bytes()
            target.add_note("Old", "Keep a backup")
            old = target.notes_file_store.path.read_bytes()
            review = self.review(target)
            self.assertTrue(review.orphan_notes)
            target.import_connections(review)
            self.assertEqual(target.path.read_bytes(), original)
            self.assertEqual(next(target.path.parent.glob("notes.json.backup-*")).read_bytes(), old)
        with closing(self.open_store("target")) as reopened:
            self.assertEqual(reopened.data.notes[0].content, "Portable")
            self.assertIsNone(reopened.data.notes[0].server_id)

    def test_notes_only_rejects_profile_replaced_before_review(self):
        self.source.add_note("Saved", "Original")
        self.source.export_sections(self.document, {"notes"})
        for name in ("data.json", "notes.json"):
            with self.subTest(name=name), closing(self.open_store(name)) as target:
                target.save()
                target.add_note("Destination", "Keep")
                original = target.notes_file_store.path.read_bytes()
                changed = target.path.parent / name
                atomic_write(changed, changed.read_bytes() + b" ")
                with self.assertRaises(ImportTargetChanged):
                    target.import_connections(self.review(target))
                self.assertTrue(target.read_only)
                expected = original + (b" " if name == "notes.json" else b"")
                self.assertEqual(target.notes_file_store.path.read_bytes(), expected)

    def test_notes_preserve_distinct_trees_when_servers_are_deselected(self):
        self.source.data.note_categories = [
            NoteCategory("Ops"), NoteCategory("Ops", "server"), NoteCategory("Child", "server", "Ops"),
        ]
        self.source.add_note("Saved", "Body", "Child", "server")
        self.source.export_sections(self.document, {"notes", "connections"})
        with closing(self.open_store("target")) as target:
            review = self.review(target)
            review.select({"notes"})
            personal = review.merge(target.data)
            self.assertTrue(review.orphan_notes)
            self.assertIn(NoteCategory("Child", None, "Ops (2)"), personal.note_categories)
            self.assertIn(NoteCategory("Ops"), personal.note_categories)
            self.assertEqual(personal.notes[0].category, "Child")
            review.select({"connections", "notes"})
            self.assertFalse(review.orphan_notes)
            linked = review.merge(target.data)
            self.assertEqual(linked.notes, self.source.data.notes)
            self.assertEqual(linked.note_categories, self.source.data.note_categories)

    def test_partial_or_malformed_notes_cannot_clear_a_destination(self):
        with closing(self.open_store("target")) as target:
            target.add_note("Keep", "Original")
            original = target.notes_file_store.path.read_bytes()
            for fields in (
                {"notes": []}, {"note_categories": []},
                {"notes": [{"id": "n", "content": []}], "note_categories": []},
                {"notes": [], "note_categories": [{"name": "A", "parent": "A"}]},
            ):
                self.document.write_text(json.dumps({"schema_version": 5, **fields}))
                with self.subTest(fields=fields), self.assertRaises((ValueError, TypeError)):
                    self.review(target)
                self.assertEqual(target.notes_file_store.path.read_bytes(), original)

    def test_notes_with_connections_keep_verified_links(self):
        self.source.add_note("Private", "Linked", server_id="server")
        self.source.export_sections(self.document, {"notes", "connections"})
        with closing(self.open_store("target")) as target:
            review = self.review(target)
            self.assertFalse(review.orphan_notes)
            target.import_connections(review)
        with closing(self.open_store("target")) as reopened:
            self.assertEqual(reopened.data.notes[0].server_id, "server")

    def test_old_encrypted_notes_require_their_own_password(self):
        self.source.add_note("Private", "Old format")
        payload = encode_notes_export(self.source.data.notes, [], "old password")
        self.document.write_text(json.dumps(payload))
        with closing(self.open_store("target")) as target:
            with self.assertRaises(MissingMasterPasswordError):
                self.review(target)
            with self.assertRaises(InvalidMasterPasswordError):
                self.review(target, "different")
            review = self.review(target, "old password")
            self.assertEqual(set(review.available), {"notes"})
            target.import_connections(review)
            self.assertEqual(target.data.notes[0].content, "Old format")

    def test_empty_notes_require_selection_and_successful_backup(self):
        self.source.export_sections(self.document, {"notes", "settings"})
        with closing(self.open_store("target")) as target:
            target.add_note("Existing", "Keep")
            review = self.review(target)
            review.select({"settings"})
            target.import_connections(review)
            self.assertEqual(target.data.notes[0].content, "Keep")
            review = self.review(target)
            review.select({"notes"})
            with (
                patch.object(target.notes_file_store, "backup_current_file", side_effect=OSError),
                self.assertRaises(OSError),
            ):
                target.import_connections(review)
            self.assertEqual(target.data.notes[0].content, "Keep")
            target.import_connections(self.review(target))
            self.assertFalse(target.data.notes)
        with closing(self.open_store("target")) as reopened:
            self.assertFalse(reopened.data.notes)

    def test_missing_appearance_is_previewed_and_reselecting_restores_the_link(self):
        self.source.data.servers[0].terminal_appearance_id = "blue"
        self.source.export_sections(self.document, {"connections", "appearances"})
        with closing(self.open_store("target")) as target:
            review = self.review(target)
            review.select({"connections"})
            self.assertTrue(review.missing_appearance)
            self.assertIsNone(review.merge(target.data).servers[0].terminal_appearance_id)
            review.select({"connections", "appearances"})
            self.assertFalse(review.missing_appearance)
            target.import_connections(review)
            self.assertEqual(target.data.servers[0].terminal_appearance_id, "blue")

    def test_scoped_snippet_cannot_become_global_when_its_server_is_missing(self):
        snippet = self.source.data.snippets[0]
        snippet.scope, snippet.target_id = "server", "server"
        self.source.export_sections(self.document, {"connections", "snippets"})
        with closing(self.open_store("target")) as target:
            review = self.review(target)
            review.select({"snippets"})
            self.assertEqual(review.problem, "import_snippet_target")
            with self.assertRaises(ValueError):
                target.import_connections(review)
            self.assertFalse(target.data.snippets)
            review.select({"snippets", "connections"})
            target.import_connections(review)
            self.assertEqual(target.data.snippets, [snippet])

    def test_encrypted_export_uses_existing_password_and_legacy_settings_keep_it(self):
        store = self.source
        store.add_note("Private", "Local note", server_id="server")
        store.update_connection_storage_mode("encrypted", "synthetic-password")
        store.export_sections(self.document, {"snippets"})
        with self.assertRaises(MissingMasterPasswordError):
            read_connections_payload(self.document)
        with self.assertRaises(InvalidMasterPasswordError):
            read_connections_payload(self.document, "incorrect")
        self.assertEqual(set(self.review(store, "synthetic-password").available), {"snippets"})
        protected = (store.path, store.notes_file_store.path)
        original = [path.read_bytes() for path in protected]
        self.document.write_text(json.dumps({
            "app": {
                "connection_storage_mode": "plain", "sudo_password_shortcut": True,
                "sudo_password_enter": True, "keybindings": {"send_password": "Ctrl+Shift+Left"},
            },
            "terminal": {"font_size": 16},
        }))
        store.import_connections(self.review(store))
        self.assertEqual([path.read_bytes() for path in protected], original)
        store.close()
        with closing(self.open_store("source")) as reopened:
            self.assertTrue(reopened.encryption_locked)
            self.assertTrue(reopened.unlock_connections("synthetic-password"))
            self.assertFalse(reopened.data.app.send_password_shortcut)
            self.assertFalse(reopened.data.app.send_password_enter)
            self.assertEqual(reopened.data.app.keybindings["send_password"], "Ctrl+P")
            self.assertEqual(reopened.data.app.keybindings["focus_split_left"], "Ctrl+Shift+Left")
            self.assertEqual(reopened.data.terminal.font_size, 16)
            self.assertEqual(reopened.data.notes[0].server_id, "server")

    def test_password_preferences_and_binding_stay_local_across_import_and_reopen(self):
        for enabled, enter, binding in ((True, True, "Ctrl+Alt+K"), (True, False, ""), (False, False, "Ctrl+P")):
            with self.subTest(enabled=enabled, enter=enter):
                name = f"target-{enabled}-{enter}"
                with closing(self.open_store(name)) as target:
                    app = target.data.app
                    app.send_password_shortcut, app.send_password_enter = enabled, enter
                    app.keybindings["send_password"] = binding
                    target.save()
                    self.document.write_text(json.dumps({
                        "settings": {
                            "app": {
                                "send_password_shortcut": not enabled, "send_password_enter": not enter,
                                "keybindings": {"send_password": "Ctrl+Alt+X", "copy": "Ctrl+Alt+C"},
                            },
                        },
                        "snippets": [],
                    }))
                    target.import_connections(self.review(target))
                with closing(self.open_store(name)) as reopened:
                    app = reopened.data.app
                    self.assertEqual((app.send_password_shortcut, app.send_password_enter), (enabled, enter))
                    self.assertEqual(app.keybindings["send_password"], binding)
                    self.assertEqual(app.keybindings["copy"], "Ctrl+Alt+C")

    def test_imported_profile_can_change_protection_without_reopening(self):
        self.source.export_sections(self.document, {"connections", "settings"})
        with closing(self.open_store("imported")) as target:
            target.import_connections(self.review(target))
            target.update_connection_storage_mode("encrypted", "synthetic-password")
            self.assertFalse(target.read_only)
            self.assertEqual(target.data.servers[0].id, "server")

    def test_malformed_shortcut_list_rejects_all_categories(self):
        store = self.source
        self.document.write_text(json.dumps({
            "settings": {"app": {"keybindings": []}}, "snippets": [],
        }))
        paths = (store.path, store.settings_store.path)
        before = [path.read_bytes() for path in paths]
        with self.assertRaises(TypeError):
            store.import_connections(self.review(store))
        self.assertEqual([path.read_bytes() for path in paths], before)
        self.assertEqual(store.data.snippets[0].id, "hello")
        self.assertFalse(store.read_only)

    def test_invalid_shortcut_values_reject_all_selected_categories(self):
        store = self.source
        paths = (store.path, store.settings_store.path)
        before = [path.read_bytes() for path in paths]
        for value in ([], {}, 1, None, False):
            with self.subTest(value=value):
                self.document.write_text(json.dumps({
                    "settings": {"app": {"keybindings": {"copy": value}}, "terminal": {"font_size": 20}},
                    "snippets": [],
                }))
                with self.assertRaises(TypeError):
                    store.import_connections(self.review(store))
                self.assertEqual([path.read_bytes() for path in paths], before)
                self.assertEqual(store.data.snippets[0].id, "hello")
                self.assertEqual(store.data.terminal.font_size, 18)
                self.assertFalse(store.read_only)

    def test_deleted_server_counter_cannot_be_reassigned_in_a_later_import(self):
        store = self.source
        store.data.statistics.server_connections["server"] = 4
        store.save_statistics()
        self.document.write_text(json.dumps({"servers": []}))
        store.import_connections(self.review(store))
        self.assertEqual(store.data.servers, [])
        store.close()
        with closing(self.open_store("source")) as reopened:
            before = reopened.path.read_bytes()
            write_connections_file(
                self.document, [], [Server("server", "Other", "other.invalid", "demo")], [], "plain",
            )
            review = self.review(reopened)
            self.assertEqual(review.problem, "import_conflict")
            with self.assertRaises(ValueError):
                reopened.import_connections(review)
            self.assertEqual(reopened.path.read_bytes(), before)
            self.assertEqual(reopened.data.statistics.server_connections, {"server": 4})

    def test_conflict_with_retained_password_binding_rejects_all_categories(self):
        store = self.source
        store.data.app.keybindings["send_password"] = "Ctrl+Alt+K"
        store.save()
        paths = (store.path, store.settings_store.path)
        before = [path.read_bytes() for path in paths]
        self.document.write_text(json.dumps({
            "settings": {"app": {"keybindings": {"copy": "Ctrl+Alt+K"}}},
            "snippets": [],
        }))
        with self.assertRaises(KeybindingError):
            store.import_connections(self.review(store))
        self.assertEqual([path.read_bytes() for path in paths], before)
        self.assertEqual(store.data.snippets[0].id, "hello")
        self.assertEqual(store.data.app.keybindings["send_password"], "Ctrl+Alt+K")

    def test_legacy_name_migrates_once_and_never_overwrites_current_data(self):
        current = self.source.path
        self.source.add_note("Saved", "Local note", server_id="server")
        self.source.save_statistics()
        self.source.close()
        old = current.rename(current.with_name("connections.json"))
        originals = {p.name: p.read_bytes() for p in current.parent.glob("*.json")}
        with closing(self.open_store("source")) as store:
            self.assertFalse(old.exists())
            self.assertEqual(store.data.servers[0].id, "server")
            with self.assertRaises(FileExistsError):
                store.export_sections(old, {"snippets"})
        with closing(self.open_store("source")) as store:
            self.assertEqual(store.data.notes[0].server_id, "server")
        backup, = current.parent.glob(".before-data-*")
        self.assertTrue((backup / "COMPLETE").is_file())
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        self.assertEqual({p.name: p.read_bytes() for p in backup.glob("*.json")}, originals)
        for p in backup.iterdir():
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
        write_connections_file(old, [], [], [], "plain")
        both = (current.read_bytes(), old.read_bytes())
        with self.assertRaises(ProfileRecoveryError):
            self.open_store("source")
        self.assertEqual((current.read_bytes(), old.read_bytes()), both)

    def test_legacy_journal_recovers_schema_four_before_snapshot_and_upgrade(self):
        root = self.root / "interrupted"
        root.mkdir()
        original = json.dumps({
            "schema_version": 4, "groups": [], "local_terminals": [],
            "servers": [{"id": "s", "name": "SSH", "host": "source.invalid", "user": "demo"}],
        }).encode()
        journal = root / ".connections.json.password-change"
        journal.write_bytes(pack(">8sII", b"TERMTXN1", len(original), 0xFFFFFFFF) + original)
        with closing(self.open_store("interrupted")) as store:
            self.assertEqual(store.data.servers[0].id, "s")
            self.assertEqual(read_connections_payload(store.path)["schema_version"], 5)
        self.assertFalse(journal.exists())
        backup, = root.glob(".before-data-*")
        self.assertEqual((backup / "connections.json").read_bytes(), original)
        self.assertFalse((backup / "settings.json").exists())

    def test_interruption_after_creating_the_new_name_preserves_both_files(self):
        current = self.source.path
        self.source.close()
        old = current.rename(current.with_name("connections.json"))
        raw = old.read_bytes()
        current.hardlink_to(old)
        with self.assertRaises(ProfileRecoveryError):
            self.open_store("source")
        self.assertTrue(current.samefile(old))
        self.assertEqual(old.read_bytes(), raw)
        self.assertFalse(list(current.parent.glob(".before-data-*")))

    def test_oversized_legacy_data_remains_read_only_at_the_original_path(self):
        current = self.source.path
        self.source.close()
        old = current.rename(current.with_name("connections.json"))
        raw = old.read_bytes()
        with patch("termia.config_io.MAX_STORAGE_BYTES", len(raw) - 1), closing(self.open_store("source")) as store:
            self.assertTrue(store.read_only)
            self.assertTrue(store.resource_limit_error)
            self.assertEqual(store.path, old)
        self.assertEqual(old.read_bytes(), raw)
        self.assertFalse(current.exists())
        self.assertFalse(list(current.parent.glob(".before-data-*")))

    def test_backup_failure_preserves_legacy_name_and_releases_lock(self):
        current = self.source.path
        self.source.close()
        old = current.rename(current.with_name("connections.json"))
        original = old.read_bytes()
        with (
            patch("termia.profile_migration.atomic_write", side_effect=OSError("disk full")),
            self.assertRaises(ProfileRecoveryError),
        ):
            self.open_store("source")
        self.assertEqual(old.read_bytes(), original)
        self.assertFalse(current.exists())
        self.assertFalse(list(current.parent.glob(".before-data-*")))
        with closing(self.open_store("source")) as store:
            self.assertFalse(store.read_only)

    def test_secondary_skips_backup_and_encrypted_original_is_preserved(self):
        current = self.source.path
        self.source.update_connection_storage_mode("encrypted", "synthetic-password")
        self.source.close()
        old = current.rename(current.with_name("connections.json"))
        raw = old.read_bytes()
        with closing(ConnectionStore(
            old, current.parent / "settings.json", current.parent / "statistics.json",
            current.parent / "lock", current.parent / "history", current.parent / "notes.json",
        )), closing(self.open_store("source")) as reader:
            self.assertTrue(reader.read_only)
            self.assertEqual(reader.path, old)
            self.assertFalse(current.exists())
            self.assertFalse(list(current.parent.glob(".before-data-*")))
        with closing(self.open_store("source")) as store:
            self.assertTrue(store.encryption_locked)
            self.assertTrue(store.unlock_connections("synthetic-password"))
        backup, = current.parent.glob(".before-data-*")
        self.assertEqual((backup / "connections.json").read_bytes(), raw)

    def test_new_data_created_during_migration_is_never_overwritten(self):
        current = self.source.path
        self.source.close()
        old = current.rename(current.with_name("connections.json"))
        raw = old.read_bytes()

        def create_destination(path, *chunks):
            atomic_write(path, *chunks)
            if path.name == "COMPLETE":
                current.write_bytes(b"external")

        with (
            patch("termia.profile_migration.atomic_write", side_effect=create_destination),
            self.assertRaises(ProfileRecoveryError),
        ):
            self.open_store("source")
        self.assertEqual(current.read_bytes(), b"external")
        self.assertEqual(old.read_bytes(), raw)

    def test_concurrent_edit_survives_rollback_of_a_multi_file_write(self):
        first, second = self.source.path, self.source.settings_store.path
        original = first.read_bytes()
        transaction = self.source.configuration_change

        def write(path, *chunks, **kwargs):
            if path == second:
                second.write_bytes(b"external")
            atomic_write(path, *chunks, **kwargs)

        with patch("termia.profile_transaction.atomic_write", side_effect=write), self.assertRaises(ImportTargetChanged):
            transaction.apply({first: b"new", second: b"new"}, check_revision=lambda: None)
        self.assertEqual(first.read_bytes(), original)
        self.assertEqual(second.read_bytes(), b"external")
        self.assertFalse(transaction.path.exists())
