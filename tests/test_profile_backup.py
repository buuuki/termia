# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile backup schema and read-only interoperability checks."""
import json
import secrets
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from termia.backup_selection import CATEGORIES
from termia.config_io import StorageLimitError, read_connection_document
from termia.models import ConnectionHistoryEvent, Note, NoteCategory, StatisticsSettings
from termia.notes_io import notes_payload
from termia.profile_backup import read_profile_backup
from termia.retron_profile import empty_profile
from termia.retron_store import validate_library
from tests.test_backup_jwe import encrypt_document


class ProfileBackupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "backup.json"
        self.password = secrets.token_urlsafe()
        self.server = {"id": "s", "name": "SSH", "host": "synthetic.invalid", "user": "test"}
        self.settings = {"app": {"language": "ca"}, "terminal": {"font_size": 14}}

    def read(self, sections, **kwargs):
        document = {"schema_version": 1, "categories": sections}
        self.path.write_bytes(encrypt_document(json.dumps(document).encode(), self.password))
        return read_profile_backup(self.path, self.password, **kwargs)

    def test_notes_and_settings_work_independently_without_profile_writes(self):
        for sections in (
            {"notes": notes_payload([Note("n", "Personal", "Text")], [])},
            {"notes": notes_payload([], [])},
            {"settings": self.settings},
        ):
            with self.subTest(section=list(sections)), patch("termia.config_io.atomic_write") as write:
                self.assertEqual(self.read(sections), sections)
                write.assert_not_called()
                self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_server_statistics_survive_removal(self):
        sections = {"statistics": asdict(StatisticsSettings(connections=1, server_connections={"retired": 1}))}
        self.assertEqual(self.read(sections), sections)

    def test_reject_oversized_notes_and_collapsed_scopes(self):
        notes = notes_payload([Note("n", "Title", "Text")], [])
        with patch("termia.config_io.MAX_DECODED_BYTES", 80), self.assertRaises(StorageLimitError):
            self.read({"notes": notes})
        connections = {"groups": [], "servers": [self.server]}
        notes["notes"][0]["server_id"] = " s "
        with self.assertRaises(ValueError):
            self.read({"notes": notes, "connections": connections})
        notes["notes"] = []
        notes["categories"] = [{"name": "Empty", "server_id": key} for key in ("s", " s ")]
        with self.assertRaises(ValueError):
            self.read({"notes": notes, "connections": connections})

    def test_all_categories_and_references(self):
        pane = {"type": "pane", "connection_type": "server", "connection_id": "s"}
        tabs = [{"layout": pane}]
        event = ConnectionHistoryEvent(event_id="a", session_id="session", event="started")
        sections = {
            "connections": {"groups": [], "servers": [{**self.server, "terminal_appearance_id": "a"}]},
            "appearances": {"terminal_appearances": [{"id": "a", "name": "Blue"}]},
            "local_terminals": {"local_terminals": [{"id": "local", "name": "Shell"}]},
            "workspaces": {"workspaces": [{"id": "w", "name": "Desk", "tabs": tabs}]},
            "snippets": {
                "snippets": [{"id": "cmd", "name": "List", "content": "pwd", "scope": "server", "target_id": "s"}],
                "snippet_categories": [],
            },
            "notes": notes_payload([Note("n", "Note", "Message", server_id="s")], [NoteCategory("Empty", "s")]),
            "settings": self.settings,
            "keybindings": {"snippet:cmd": "Ctrl+Alt+L"},
            "plugins": {"missing-plugin": False, "notes": True},
            "statistics": asdict(StatisticsSettings(connections=1, server_connections={"s": 1})),
            "history": {"events": [asdict(event), {**asdict(event), "event_id": "b", "event": "ended"}]},
            "last_session": {"schema_version": 1, "tabs": tabs},
            "retron": {"schema_version": 2, "current": empty_profile(), "presets": {}, "active_name": None},
        }
        self.assertEqual(set(sections), CATEGORIES)
        self.assertEqual(self.read(sections, validate_retron=validate_library), sections)
        with self.assertRaises(ValueError):
            read_connection_document(self.path, self.password)
        with self.assertRaises(ValueError):
            read_profile_backup(self.path, self.password)

    def test_reject_partial_or_invalid_sections(self):
        for section in (
            {}, {"new": {}, "settings": self.settings}, {"connections": {"servers": []}},
            {"notes": {"schema_version": 3, "notes": []}},
            {"notes": notes_payload([], [NoteCategory("Empty", "missing")])},
            {"notes": notes_payload([Note("n", "Title", "Text", server_id="missing")], [])},
            {"connections": {"servers": [self.server, self.server], "groups": []}},
            {"connections": {"servers": [{**self.server, "split_layout": "bad"}], "groups": []}},
            {"connections": {"servers": [{**self.server, "port": -1}], "groups": []}},
            {"connections": {"servers": [{**self.server, "terminal_appearance_id": "x"}], "groups": []}},
            {"settings": {"app": {"connection_storage_mode": "plain"}, "terminal": {}}},
            {"settings": {"app": {"sftp_enabled": True}, "terminal": {}}},
            {"settings": {"app": {"keybindings": {}}, "terminal": {}}},
            {"settings": {"app": {}, "terminal": {"font_size": True}}},
            {"settings": {"app": {}, "terminal": {"font_size": -1}}},
            {"settings": {"app": {"theme": "unknown"}, "terminal": {}}},
            {"settings": {"app": {"notes_editor": {"size": 0}}, "terminal": {}}},
            {"settings": {"app": {}, "terminal": {"ansi_palette": ["red"]}}},
            {"keybindings": {"copy": "Ctrl"}},
            {"plugins": {"../unsafe": True}}, {"plugins": {"notes": 1}},
            {"keybindings": {"snippet:missing": "Ctrl+L"}},
            {"last_session": {"schema_version": 1, "tabs": [{"layout": {
                "type": "pane", "connection_type": "local", "connection_id": "missing",
            }}]}},
            {"last_session": {"schema_version": 1, "tabs": [{"layout": {"type": "invalid"}}]}},
            {"statistics": asdict(StatisticsSettings(connections=-1))},
            {"history": {"events": [{"schema_version": 2}]}},
            {"retron": {"schema_version": 3}},
        ):
            with self.subTest(category=list(section)), self.assertRaises(ValueError):
                self.read(section, validate_retron=validate_library)

    def test_reject_unencrypted_unknown_or_ambiguous_documents(self):
        document = {"schema_version": 1, "categories": {"settings": self.settings}}
        self.path.write_text(json.dumps(document))
        with self.assertRaises(ValueError):
            read_profile_backup(self.path, self.password)
        for extra in ({"schema_version": 2}, {"schema_version": True}, {"extra": []}):
            self.path.write_bytes(encrypt_document(json.dumps({**document, **extra}).encode(), self.password))
            with self.assertRaises(ValueError):
                read_profile_backup(self.path, self.password)
