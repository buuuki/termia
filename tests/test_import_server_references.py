# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from termia.config_io import read_connections_payload
from termia.connection_import import ConnectionImport
from termia.models import CommandSnippet, Server, Workspace
from termia.stores import ConnectionStore


class ImportServerReferenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.document = self.root / "transfer.json"
        self.source = self.open_store("source")
        self.target = self.open_store("target")
        self.server = Server("shared", "Local name", "source.invalid", "demo")
        self.target.data.servers = [self.server]
        self.target.save()
        self.source.data.servers = [replace(self.server, name="Exported name")]
        self.source.data.snippets = [
            CommandSnippet("example", "Example", "pwd", scope="server", target_id="shared"),
        ]
        split = {
            "type": "split", "orientation": "horizontal", "position": 0.5,
            "start": {"type": "pane", "connection_type": "local", "connection_id": ""},
            "end": {"type": "pane", "connection_type": "server", "connection_id": "shared"},
        }
        self.source.data.workspaces = [Workspace("workspace", "Layout", [{"layout": split}])]
        self.source.save()

    def open_store(self, name):
        root = self.root / name
        store = ConnectionStore(
            root / "data.json", root / "settings.json", root / "statistics.json",
            root / "lock", root / "history", root / "notes.json",
        )
        self.addCleanup(store.close)
        return store

    def review(self, categories):
        self.source.export_sections(self.document, categories)
        return ConnectionImport(
            self.document, None, self.target.data, in_use=frozenset(), revision=self.target.import_revision(),
        )

    def assert_conflict(self, review, problem="import_ssh_target"):
        original = deepcopy(self.target.data)
        saved = self.target.path.read_bytes()
        self.assertEqual(review.problem, problem)
        with self.assertRaisesRegex(ValueError, problem):
            self.target.import_connections(review)
        self.assertEqual(self.target.data, original)
        self.assertEqual(self.target.path.read_bytes(), saved)

    def test_partial_selection_rejects_another_endpoint_with_the_same_id(self):
        for change in ({"host": "other.invalid"}, {"user": "other"}, {"port": 2222}):
            self.source.data.servers = [replace(self.server, **change)]
            review = self.review({"connections", "workspaces", "snippets"})
            for category in ("workspaces", "snippets"):
                with self.subTest(change=change, category=category):
                    review.select({category})
                    self.assert_conflict(review)
                    review.select({"connections", category})
                    self.assertEqual(review.merge(self.target.data).servers, self.source.data.servers)

    def test_id_alone_cannot_bind_to_an_existing_server(self):
        for category in ("workspaces", "snippets"):
            with self.subTest(category=category):
                review = self.review({category})
                self.assertNotIn("servers", read_connections_payload(self.document))
                self.assertNotIn(b"source.invalid", self.document.read_bytes())
                self.assert_conflict(review)

    def test_matching_endpoint_keeps_the_local_name(self):
        review = self.review({"connections", "workspaces", "snippets"})
        review.select({"workspaces", "snippets"})
        self.target.import_connections(review)
        self.assertEqual(self.target.data.servers, [self.server])
        self.assertEqual(self.target.data.workspaces, self.source.data.workspaces)
        self.assertEqual(self.target.data.snippets, self.source.data.snippets)

    def test_missing_ssh_pane_cannot_be_reactivated_by_importing_servers_alone(self):
        self.target.data.servers = []
        self.target.save()
        review = self.review({"workspaces"})
        self.assertTrue(review.missing_profiles)
        self.target.import_connections(review)
        self.assertEqual(self.target.data.workspaces, self.source.data.workspaces)
        review = self.review({"connections", "workspaces"})
        review.select({"connections"})
        self.assert_conflict(review, "import_conflict")
        review.select({"connections", "workspaces"})
        self.assertFalse(review.missing_profiles)
        self.target.import_connections(review)
        self.assertEqual(self.target.data.servers, self.source.data.servers)
        self.assertEqual(self.target.data.workspaces, self.source.data.workspaces)
