import base64
import json
import os
import secrets
import tempfile
import unittest
import zlib
from functools import partial
from pathlib import Path
from unittest.mock import patch

from termia import config_io
from termia.config_io import (
    CONNECTION_STORAGE_ENCRYPTED,
    CONNECTION_STORAGE_OBFUSCATED,
    InvalidMasterPasswordError,
    MissingMasterPasswordError,
    load_store_data_from_json,
    read_connections_payload,
    workspaces_from_payload,
    write_connections_file,
)
from termia.models import (
    CommandSnippet,
    Group,
    LocalTerminalProfile,
    Note,
    Server,
    StoreData,
    TerminalAppearance,
    Workspace,
)


class LegacyObfuscationTests(unittest.TestCase):
    def open_store(self, root):
        from termia.stores import ConnectionStore

        store = ConnectionStore(root / "connections.json", root / "settings.json",
                                root / "statistics.json", root / "instance.lock", root / "history.jsonl")
        self.addCleanup(store.close)
        return store

    def legacy_profile(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        server = Server("ssh", "Remote", "example.invalid", "demo", password=secrets.token_hex(12))
        write_connections_file(root / "connections.json", [], [server], [], CONNECTION_STORAGE_OBFUSCATED)
        store = self.open_store(root)
        self.assertEqual(store.data.app.connection_storage_mode, CONNECTION_STORAGE_OBFUSCATED)
        store.add_note("Runbook", "Restart", "Ops", server.id)
        return store

    def test_saving_unchanged_legacy_mode_does_not_rewrite_files(self):
        store = self.legacy_profile()
        with patch("termia.config_io.os.replace") as replace:
            store.update_connection_storage_mode(CONNECTION_STORAGE_OBFUSCATED)
            replace.assert_not_called()

    def test_read_only_instance_cannot_change_legacy_protection(self):
        from termia.stores import ReadOnlyStoreError

        owner = self.legacy_profile()
        reader = self.open_store(owner.path.parent)
        paths = (owner.path, owner.notes_file_store.path, owner.settings_store.path)
        original = [path.read_bytes() for path in paths]
        with self.assertRaises(ReadOnlyStoreError):
            reader.update_connection_storage_mode("plain")
        self.assertEqual([path.read_bytes() for path in paths], original)
        self.assertFalse(owner.configuration_change.path.exists())

    def test_migration_and_legacy_import_preserve_destination_protection(self):
        from termia.notes_io import NOTES_ENCRYPTED_FORMAT

        for mode, password in (("plain", None), (CONNECTION_STORAGE_ENCRYPTED, "synthetic-password")):
            with self.subTest(mode=mode):
                store = self.legacy_profile()
                root = store.path.parent
                notes = list(store.data.notes)
                categories = list(store.data.note_categories)
                incoming = root / "legacy.json"
                server = Server("ssh", "Imported", "example.invalid", "demo", password=secrets.token_hex(12))
                write_connections_file(incoming, [], [server], [], CONNECTION_STORAGE_OBFUSCATED)
                store.update_connection_storage_mode(mode, password)
                self.assertEqual(json.loads(store.notes_file_store.path.read_bytes()).get("format"),
                                 NOTES_ENCRYPTED_FORMAT if password else None)
                for rejected in (CONNECTION_STORAGE_OBFUSCATED, "unknown"):
                    with self.assertRaises(ValueError):
                        store.update_connection_storage_mode(rejected)
                self.assertEqual(store.master_password, password)
                self.assertEqual(config_io.connection_storage_mode_from_payload(
                    config_io.read_raw_connections_payload(store.path)), mode)
                store.replace_configuration(load_store_data_from_json(incoming, store.data))
                store.close()
                reopened = self.open_store(root)
                self.assertEqual(reopened.encryption_locked, bool(password))
                if password:
                    self.assertTrue(reopened.unlock_connections(password))
                self.assertEqual(reopened.data.app.connection_storage_mode, mode)
                self.assertEqual(reopened.data.servers, [server])
                self.assertEqual(reopened.data.notes, notes)
                self.assertEqual(reopened.data.note_categories, categories)

    def test_storage_change_rolls_back_after_write_failure_or_interruption(self):
        class Interrupted(BaseException):
            pass

        for error, component in ((OSError, "notes.json"), (Interrupted, "connections.json"),
                                 (Interrupted, "notes.json"), (Interrupted, "settings.json")):
            with self.subTest(error=error, component=component):
                store = self.legacy_profile()
                paths = (store.path, store.notes_file_store.path, store.settings_store.path)
                original = [path.read_bytes() for path in paths]
                journal = store.configuration_change.path
                failed = False

                def write(path, *chunks, target=store.path.parent / component, failure=error, **kwargs):
                    nonlocal failed
                    config_io.atomic_write(path, *chunks, **kwargs)
                    if path == target and not failed:
                        failed = True
                        raise failure("synthetic write failure")

                with (patch("termia.profile_transaction.atomic_write", side_effect=write),
                      self.assertRaises(error)):
                    store.update_connection_storage_mode(CONNECTION_STORAGE_ENCRYPTED, "synthetic-password")
                self.assertEqual(journal.exists(), error is Interrupted)
                self.assertEqual(store.data.app.connection_storage_mode, CONNECTION_STORAGE_OBFUSCATED)
                self.assertIsNone(store.master_password)
                if error is OSError:
                    self.assertEqual([path.read_bytes() for path in paths], original)
                else:
                    reader = self.open_store(store.path.parent)
                    self.assertTrue(reader.read_only)
                    self.assertTrue(journal.exists())
                    reader.close()
                store.close()
                reopened = self.open_store(store.path.parent)
                self.assertFalse(journal.exists())
                self.assertEqual([path.read_bytes() for path in paths], original)
                self.assertEqual(reopened.data.notes, store.data.notes)
                self.assertEqual(reopened.data.servers, store.data.servers)


class ConfigIOTests(unittest.TestCase):
    def test_terminal_appearances_round_trip_with_both_kinds_of_assignment(self):
        appearance = TerminalAppearance(
            "prod", "Production", background="#660011", font_size=11,
            show_session_status_bar=False, prompt_datetime="time", prompt_enabled=False,
        )
        connection = Server("ssh", "Remote", "example.invalid", "synthetic", terminal_appearance_id=appearance.id)
        local = LocalTerminalProfile("local", "Shell", terminal_appearance_id=appearance.id)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            for mode in ("plain", CONNECTION_STORAGE_OBFUSCATED, CONNECTION_STORAGE_ENCRYPTED):
                with self.subTest(mode=mode):
                    password = "synthetic-test-password"
                    write_connections_file(path, [], [connection], [local], mode, password,
                                           terminal_appearances=[appearance])
                    record, = read_connections_payload(path, password)["terminal_appearances"]
                    self.assertNotIn("font_family", record)
                    self.assertNotIn("foreground", record)
                    self.assertIs(record["show_session_status_bar"], False)
                    data = load_store_data_from_json(path, StoreData(), password)
                    self.assertEqual(data.terminal_appearances, [appearance])
                    self.assertEqual(data.servers, [connection])
                    self.assertEqual(data.local_terminals, [local])

    def test_terminal_preferences_commit_appearances_and_global_settings_together(self):
        from termia.stores import ConnectionStore

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "connections.json"
            store = ConnectionStore(path, root / "settings.json", root / "statistics.json",
                                    root / "instance.lock", root / "history.jsonl")
            try:
                production = TerminalAppearance("prod", "Production", "#ffffff", "#660011")
                with (patch.object(store.configuration_change, "apply", side_effect=OSError("synthetic")),
                      self.assertRaises(OSError)):
                    store.update_terminal_settings("Monospace", 15, "#ffffff", "#121212",
                                                   terminal_appearances=[production])
                self.assertEqual(store.data.terminal_appearances, [])
                store.update_terminal_settings("Monospace", 15, "#ffffff", "#121212",
                                               terminal_appearances=[production])
                self.assertEqual(load_store_data_from_json(path, StoreData()).terminal_appearances, [production])
                self.assertEqual(json.loads((root / "settings.json").read_text())["terminal"]["font_size"], 15)
            finally:
                store.close()

    def test_removing_an_appearance_clears_its_assignments_when_the_save_succeeds(self):
        from termia.stores import ConnectionStore

        removed = TerminalAppearance("prod", "Production")
        kept = TerminalAppearance("staging", "Staging")
        server = Server("ssh", "Remote", "example.invalid", "synthetic", terminal_appearance_id=removed.id)
        local = LocalTerminalProfile("local", "Shell", terminal_appearance_id=removed.id)
        other = LocalTerminalProfile("other", "Other shell", terminal_appearance_id=kept.id)
        for save_defaults in (False, True):
            with self.subTest(save_defaults=save_defaults), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / "connections.json"
                store = ConnectionStore(path, root / "settings.json", root / "statistics.json",
                                        root / "instance.lock", root / "history.jsonl")
                self.addCleanup(store.close)
                store.data.servers = [server]
                store.data.local_terminals = [local, other]
                store.save_terminal_appearances([removed, kept])

                if save_defaults:
                    save = partial(
                        store.update_terminal_settings,
                        "Monospace", 15, "#ffffff", "#121212",
                        terminal_appearances=[kept],
                    )
                else:
                    save = partial(store.save_terminal_appearances, [kept])

                original = path.read_bytes()
                with (patch.object(store.configuration_change, "apply", side_effect=OSError("synthetic")),
                      self.assertRaises(OSError)):
                    save()
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(store.data.servers[0].terminal_appearance_id, removed.id)

                save()
                data = load_store_data_from_json(path, StoreData())
                self.assertEqual(data.terminal_appearances, [kept])
                self.assertIsNone(data.servers[0].terminal_appearance_id)
                self.assertIsNone(data.local_terminals[0].terminal_appearance_id)
                self.assertEqual(data.local_terminals[1].terminal_appearance_id, kept.id)

    def test_kdf_budget_is_checked_before_derivation(self) -> None:
        with patch.object(config_io, "PBKDF2HMAC") as kdf:
            with self.assertRaises(config_io.StorageLimitError):
                config_io.derive_connections_key("synthetic", b"0" * 16, config_io.MAX_KDF_ITERATIONS + 1)
            kdf.assert_not_called()
            for invalid in (True, None, 99_999, "390000"):
                with self.subTest(iterations=invalid), self.assertRaises(ValueError):
                    config_io.validate_iterations(invalid)
            config_io.validate_iterations(config_io.MAX_KDF_ITERATIONS)

    def test_decompression_budget_and_incomplete_streams(self) -> None:
        with patch.object(config_io, "MAX_DECODED_BYTES", 64):
            self.assertEqual(config_io.bounded_decompress(zlib.compress(b"x" * 64)), b"x" * 64)
            with self.assertRaises(config_io.StorageLimitError):
                config_io.bounded_decompress(zlib.compress(b"x" * 65))
            for data in (b"invalid", zlib.compress(b"small")[:-1], zlib.compress(b"small") + b"trailing"):
                with self.subTest(data=data), self.assertRaises(ValueError):
                    config_io.bounded_decompress(data)

    def test_failed_profile_save_preserves_previous_files_and_private_permissions(self) -> None:
        from termia.stores import SettingsStore

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            connections = root / "connections.json"
            settings = root / "settings.json"
            connections.symlink_to(root / "connections-target.json")
            settings.symlink_to(root / "settings-target.json")
            write_connections_file(connections, self.groups, self.servers, self.terminals, "plain")
            store = SettingsStore(settings)
            store.save()
            store.app.debug_enabled = not store.app.debug_enabled

            def clear_connections():
                write_connections_file(connections, [], [], [], "plain")

            real_mkstemp = tempfile.mkstemp

            def create_private_temp(**kwargs):
                descriptor, name = real_mkstemp(**kwargs)
                self.assertEqual(os.fstat(descriptor).st_mode & 0o077, 0)
                return descriptor, name

            for path, save in ((connections, clear_connections), (settings, store.save)):
                with self.subTest(path=path.name):
                    original = path.read_bytes()
                    target = path.resolve()
                    with (
                        patch.object(config_io.tempfile, "mkstemp", side_effect=create_private_temp) as create,
                        patch.object(config_io.os, "fsync", side_effect=OSError("synthetic write failure")) as sync,
                        self.assertRaisesRegex(OSError, "synthetic write failure"),
                    ):
                        save()
                    create.assert_called_once()
                    sync.assert_called_once()
                    self.assertTrue(path.is_symlink())
                    self.assertEqual(path.read_bytes(), original)
                    self.assertEqual(list(root.glob(f".{target.name}.*")), [])

                    save()
                    self.assertTrue(path.is_symlink())
                    self.assertNotEqual(path.read_bytes(), original)
                    self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_invalid_connection_records_keep_valid_entries_and_original_profile(self) -> None:
        from termia.notes_io import write_notes_file
        from termia.stores import ConnectionStore

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "connections.json"
            notes_path = root / "notes.json"
            notes = [Note("attached", "Synthetic", "Body", server_id="broken")]
            write_notes_file(notes_path, notes, [], "plain")
            original_notes = notes_path.read_bytes()
            payload = {
                "groups": [{"id": "g1", "name": "Valid"}, {"id": "bad", "name": []}],
                "servers": [
                    {"id": "valid", "name": "Saved", "host": "example.test", "user": "fixture"},
                    {"id": "broken", "name": "Missing login", "host": "example.test"},
                    {"id": "bad-port", "name": "Wrong type", "host": "example.test",
                     "user": "fixture", "port": False},
                ],
                "local_terminals": [{"id": "shell", "name": "Valid shell"}, 2],
            }
            path.write_text(json.dumps(payload), encoding="utf-8")
            original = path.read_bytes()
            store = ConnectionStore(path, root / "settings.json", root / "statistics.json",
                                    root / "instance.lock", root / "history.jsonl", notes_path)
            try:
                self.assertTrue(store.invalid_connection_records)
                self.assertTrue(store.read_only)
                self.assertEqual([server.id for server in store.data.servers], ["valid"])
                self.assertEqual([group.id for group in store.data.groups], ["g1"])
                self.assertEqual([profile.id for profile in store.data.local_terminals], ["shell"])
                self.assertEqual(store.data.notes[0].server_id, "broken")
                store.save()
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(notes_path.read_bytes(), original_notes)
                self.assertFalse((root / "settings.json").exists())
                with self.assertRaisesRegex(ValueError, "invalid connection records"):
                    load_store_data_from_json(path, StoreData())
            finally:
                store.close()

    def test_first_load_preserves_invalid_snippets_before_settings_migration(self) -> None:
        from termia.stores import ConnectionStore

        valid = {"id": "ok", "name": "Valid", "content": "pwd"}
        for invalid in ({"scope": "server", "target_id": "missing"}, {"scope": 42}):
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / "connections.json"
                settings = root / "settings.json"
                path.write_text(json.dumps({
                    "schema_version": 2, "groups": [], "servers": [],
                    "snippets": [valid, {**valid, "id": "broken", **invalid}],
                }))
                original = path.read_bytes()
                for _ in range(2):
                    store = ConnectionStore(path, settings, root / "statistics", root / "lock", root / "history")
                    try:
                        self.assertTrue(store.read_only)
                        self.assertTrue(store.connection_data_incomplete)
                        self.assertEqual([s.id for s in store.data.snippets], ["ok"])
                        store.save()
                        self.assertEqual(path.read_bytes(), original)
                        self.assertFalse(settings.exists())
                    finally:
                        store.close()

    def test_unlocking_encrypted_profile_with_invalid_records_keeps_it_read_only(self) -> None:
        from termia.stores import ConnectionStore

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "connections.json"
            servers = [
                Server("valid", "Example", "example.test", "fixture"),
                Server("invalid", "Wrong host type", [], "fixture"),
            ]
            write_connections_file(path, [], servers, [], "encrypted", "synthetic-password")
            original = path.read_bytes()
            store = ConnectionStore(path, root / "settings.json", root / "statistics.json",
                                    root / "instance.lock", root / "history.jsonl")
            try:
                self.assertTrue(store.encryption_locked)
                self.assertFalse(store.unlock_connections("wrong synthetic password"))
                self.assertTrue(store.unlock_connections("synthetic-password"))
                self.assertTrue(store.invalid_connection_records)
                self.assertTrue(store.read_only)
                self.assertEqual(store.data.servers, servers[:1])
                store.save()
                self.assertEqual(path.read_bytes(), original)
            finally:
                store.close()

    def test_file_budget_preserves_existing_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            original = b" " * 65
            path.write_bytes(original)
            with patch.object(config_io, "MAX_STORAGE_BYTES", 64):
                with self.assertRaises(config_io.StorageLimitError):
                    config_io.read_storage_bytes(path)
                with self.assertRaises(config_io.StorageLimitError):
                    write_connections_file(path, self.groups, self.servers, self.terminals, "plain")
            self.assertEqual(path.read_bytes(), original)

    def test_store_limit_rejection_is_sticky_and_preserves_original(self) -> None:
        from termia.stores import ConnectionStore

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "connections.json"
            original = b" " * 65
            path.write_bytes(original)
            with patch.object(config_io, "MAX_STORAGE_BYTES", 64):
                store = ConnectionStore(path, root / "settings.json", root / "statistics.json",
                                        root / "instance.lock", root / "history.jsonl")
            try:
                self.assertTrue(store.resource_limit_error)
                self.assertTrue(store.read_only)
                store.read_only = False
                self.assertTrue(store.read_only)
                store.load()
                store.save()
                self.assertFalse(store.unlock_connections("synthetic"))
                self.assertEqual(path.read_bytes(), original)
                self.assertFalse(list(root.glob("connections.json.invalid-*")))
            finally:
                store.close()

    def test_notes_limit_blocks_both_stores_without_recovery_rename(self) -> None:
        from termia.stores import ConnectionStore

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            connections = root / "connections.json"
            write_connections_file(connections, [], [], [], "plain")
            original_connections = connections.read_bytes()
            notes = root / "notes.json"
            original_notes = b" " * 1025
            notes.write_bytes(original_notes)
            with patch.object(config_io, "MAX_STORAGE_BYTES", 1024):
                store = ConnectionStore(connections, root / "settings.json", root / "statistics.json",
                                        root / "instance.lock", root / "history.jsonl")
            try:
                self.assertTrue(store.read_only)
                self.assertTrue(store.notes_file_store.resource_limit_error)
                store.save()
                store.notes_file_store.save("plain")
                self.assertEqual(connections.read_bytes(), original_connections)
                self.assertEqual(notes.read_bytes(), original_notes)
                self.assertFalse(list(root.glob("notes.json.invalid-*")))
            finally:
                store.close()

    def test_envelope_limits_precede_password_prompt_for_both_formats(self) -> None:
        from termia.notes_io import NOTES_ENCRYPTED_FORMAT, decode_notes_payload

        for format_name, reader in (
            (config_io.ENCRYPTED_CONNECTIONS_FORMAT, config_io.decoded_connections_payload),
            (NOTES_ENCRYPTED_FORMAT, decode_notes_payload),
        ):
            payload = {"format": format_name, "iterations": config_io.MAX_KDF_ITERATIONS + 1}
            with self.subTest(format=format_name), self.assertRaises(config_io.StorageLimitError):
                reader(payload)

    def test_obfuscated_readers_preserve_limit_exception(self) -> None:
        from termia.notes_io import NOTES_OBFUSCATED_FORMAT, decode_notes_payload

        encoded = base64.b64encode(zlib.compress(json.dumps({"value": "x" * 65}).encode())).decode()
        for format_name, reader in (
            (config_io.OBFUSCATED_CONNECTIONS_FORMAT, config_io.decoded_connections_payload),
            (NOTES_OBFUSCATED_FORMAT, decode_notes_payload),
        ):
            with (
                self.subTest(format=format_name),
                patch.object(config_io, "MAX_DECODED_BYTES", 64),
                self.assertRaises(config_io.StorageLimitError),
            ):
                reader({"format": format_name, "payload": encoded})

    def test_notes_writer_and_import_rejection_preserve_destination(self) -> None:
        from termia.notes_io import read_notes_file, write_notes_file

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "notes.json"
            original = b" " * 65
            path.write_bytes(original)
            with patch.object(config_io, "MAX_STORAGE_BYTES", 64):
                with self.assertRaises(config_io.StorageLimitError):
                    read_notes_file(path)
                with self.assertRaises(config_io.StorageLimitError):
                    write_notes_file(path, [Note("synthetic", "Synthetic", "x" * 65)], [], "plain")
            self.assertEqual(path.read_bytes(), original)

    def test_recovery_requires_new_store_after_compatible_restore(self) -> None:
        from termia.stores import ConnectionStore

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "connections.json"
            path.write_bytes(b" " * 65)
            args = (path, root / "settings.json", root / "statistics.json",
                    root / "instance.lock", root / "history.jsonl")
            with patch.object(config_io, "MAX_STORAGE_BYTES", 64):
                store = ConnectionStore(*args)
            try:
                write_connections_file(path, [], [], [], "plain")
                store.load()
                self.assertTrue(store.read_only)
            finally:
                store.close()
            restored = ConnectionStore(*args)
            try:
                self.assertFalse(restored.resource_limit_error)
                self.assertFalse(restored.read_only)
            finally:
                restored.close()

    def setUp(self) -> None:
        self.groups = [Group(id="group-1", name="Production")]
        self.servers = [Server(id="server-1", name="web", host="example.test", user="admin")]
        self.terminals = [LocalTerminalProfile(id="local-1", name="Shell")]
        self.workspaces = [
            Workspace(
                id="workspace-1",
                name="Production",
                tabs=[
                    {
                        "layout": {
                            "type": "pane",
                            "connection_type": "server",
                            "connection_id": "server-1",
                        }
                    }
                ],
            )
        ]

    def test_plain_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            write_connections_file(
                path,
                self.groups,
                self.servers,
                self.terminals,
                "plain",
                workspaces=self.workspaces,
                snippets=[CommandSnippet("snippet-1", "Restart", "systemctl restart {{service}}")],
                snippet_categories=["Empty"],
            )

            payload = read_connections_payload(path)

        self.assertEqual(payload["groups"][0]["name"], "Production")
        self.assertEqual(payload["servers"][0]["host"], "example.test")
        self.assertEqual(payload["local_terminals"][0]["name"], "Shell")
        self.assertEqual(payload["workspaces"][0]["name"], "Production")
        self.assertEqual(payload["snippets"][0]["name"], "Restart")
        self.assertEqual(payload["snippet_categories"], ["Empty"])
        self.assertNotIn("password", payload["workspaces"][0])

    def test_server_startup_command_round_trip_and_legacy_default(self) -> None:
        self.servers[0].command_on_start = "cd /srv/app && ./start.sh"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            write_connections_file(path, self.groups, self.servers, self.terminals, "plain")
            imported = load_store_data_from_json(path, StoreData())
            self.assertEqual(imported.servers[0].command_on_start, "cd /srv/app && ./start.sh")

            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["servers"][0].pop("command_on_start")
            path.write_text(json.dumps(payload), encoding="utf-8")
            legacy_imported = load_store_data_from_json(path, StoreData())

        self.assertEqual(legacy_imported.servers[0].command_on_start, "")

    def test_import_retains_empty_and_snippet_categories(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            write_connections_file(
                path, self.groups, self.servers, self.terminals, "plain",
                snippets=[CommandSnippet("snippet-1", "Deploy", "true", "Release")],
                snippet_categories=["Empty"],
            )
            imported = load_store_data_from_json(path, StoreData())

        self.assertEqual(imported.snippet_categories, ["Empty", "Release"])
        self.assertEqual(imported.snippets[0].category, "Release")

    def test_connection_import_preserves_separate_notes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            write_connections_file(path, self.groups, self.servers, self.terminals, "plain")
            note = Note("note-1", "Runbook", "Restart", server_id="server-1")
            current = StoreData(notes=[note], note_categories=["Ops"])
            imported = load_store_data_from_json(path, current)

        self.assertEqual(imported.notes, [note])
        self.assertEqual(imported.note_categories, ["Ops"])

    def test_obfuscated_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            write_connections_file(
                path,
                self.groups,
                self.servers,
                self.terminals,
                CONNECTION_STORAGE_OBFUSCATED,
                snippets=[CommandSnippet("snippet-1", "Restart", "true")],
                snippet_categories=["Empty"],
            )

            payload = read_connections_payload(path)

        self.assertEqual(payload["servers"][0]["id"], "server-1")
        self.assertEqual(payload["snippets"][0]["id"], "snippet-1")
        self.assertEqual(payload["snippet_categories"], ["Empty"])

    def test_encrypted_round_trip_and_password_errors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            write_connections_file(
                path,
                self.groups,
                self.servers,
                self.terminals,
                CONNECTION_STORAGE_ENCRYPTED,
                "correct horse",
                snippets=[CommandSnippet("snippet-1", "Restart", "true")],
                snippet_categories=["Empty"],
            )

            with self.assertRaises(MissingMasterPasswordError):
                read_connections_payload(path)
            with self.assertRaises(InvalidMasterPasswordError):
                read_connections_payload(path, "wrong horse")
            payload = read_connections_payload(path, "correct horse")

        self.assertEqual(payload["servers"][0]["user"], "admin")
        self.assertEqual(payload["snippets"][0]["id"], "snippet-1")
        self.assertEqual(payload["snippet_categories"], ["Empty"])

    def test_invalid_json_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            path.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")

            with self.assertRaises(TypeError):
                read_connections_payload(path)

    def test_workspace_import_keeps_safe_local_context_and_discards_private_data(self) -> None:
        workspaces = workspaces_from_payload(
            [
                {
                    "id": "workspace-1",
                    "name": "Production",
                    "tabs": [
                        {
                            "title": "Project shell",
                            "layout": {
                                "type": "pane",
                                "connection_type": "local",
                                "connection_id": "local-1",
                                "working_directory": "/srv/project",
                                "password": "must-not-be-persisted",
                            }
                        }
                    ],
                }
            ]
        )

        self.assertEqual(workspaces[0].tabs[0], {
            "title": "Project shell",
            "layout": {
                "type": "pane",
                "connection_type": "local",
                "connection_id": "local-1",
                "working_directory": "/srv/project",
            },
        })
