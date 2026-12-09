import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from termia.session_snapshot import SessionSnapshotStore


class SessionSnapshotStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "last-session.json"

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_round_trip_keeps_only_safe_layout_references(self) -> None:
        store = SessionSnapshotStore(self.path)
        store.save(
            [
                {
                    "layout": {
                        "type": "pane",
                        "connection_type": "server",
                        "connection_id": "server-1",
                        "extra_field": "discarded-field",
                        "pid": 1234,
                    },
                    "title": "Project shell",
                }
            ]
        )

        self.assertEqual(
            store.load(),
            [
                {
                    "layout": {
                        "type": "pane",
                        "connection_type": "server",
                        "connection_id": "server-1",
                    },
                    "title": "Project shell",
                }
            ],
        )
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        content = self.path.read_text(encoding="utf-8")
        self.assertNotIn("discarded-field", content)
        self.assertNotIn("1234", content)

    def test_failed_replace_preserves_previous_snapshot(self) -> None:
        store = SessionSnapshotStore(self.path)
        tabs = [{"layout": {"type": "pane", "connection_type": "local", "connection_id": ""}}]
        store.save(tabs)
        before = self.path.read_bytes()

        changed = [{**tabs[0], "title": "Synthetic second save"}]
        with (
            patch("termia.config_io.os.replace", side_effect=OSError("synthetic write failure")),
            self.assertRaises(OSError),
        ):
            store.save(changed)

        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_round_trip_preserves_up_to_forty_tabs_and_nested_splits_in_order(self) -> None:
        pane = {"type": "pane", "connection_type": "local", "connection_id": ""}
        split = {"type": "split", "orientation": "horizontal", "position": 0.4,
                 "start": pane, "end": pane}
        nested = {"type": "split", "orientation": "vertical", "position": 0.6,
                  "start": pane, "end": split}
        store = SessionSnapshotStore(self.path)
        for count in (32, 33, 40):
            with self.subTest(count=count):
                order = [f"Tab {index}" for index in reversed(range(count))]
                tabs = [{"layout": nested if index == 0 else pane, "title": title}
                        for index, title in enumerate(order)]

                store.save(tabs)

                self.assertEqual(store.load(), tabs)
                self.assertFalse(store.invalid_snapshot)

    def test_loads_legacy_snapshot_without_custom_title(self) -> None:
        self.path.write_text(
            json.dumps({
                "schema_version": 1,
                "tabs": [{
                    "layout": {
                        "type": "pane",
                        "connection_type": "local",
                        "connection_id": "profile-1",
                    }
                }],
            }),
            encoding="utf-8",
        )

        self.assertEqual(
            SessionSnapshotStore(self.path).load(),
            [{
                "layout": {
                    "type": "pane",
                    "connection_type": "local",
                    "connection_id": "profile-1",
                }
            }],
        )

    def test_read_only_store_never_writes_or_removes_snapshot(self) -> None:
        self.path.write_text(
            json.dumps({
                "schema_version": 1,
                "tabs": [{"layout": {"type": "pane", "connection_type": "local", "connection_id": ""}}],
            }),
            encoding="utf-8",
        )
        store = SessionSnapshotStore(self.path, read_only=True)
        store.save([])
        store.clear()

        self.assertTrue(self.path.exists())
        self.assertEqual(len(store.load()), 1)

    def test_invalid_snapshot_tabs_are_ignored_and_original_is_preserved(self) -> None:
        valid = {"layout": {"type": "pane", "connection_type": "local", "connection_id": ""}}
        invalid_pane = {"layout": {**valid["layout"], "connection_type": []}}
        invalid_split = {
            "layout": {"type": "split", "orientation": {},
                       "start": valid["layout"], "end": valid["layout"]},
        }
        original = json.dumps({
            "schema_version": 1,
            "tabs": [invalid_pane, {**valid, "title": "First"}, invalid_split, {**valid, "title": "Last"}],
        }).encode("utf-8")
        self.path.write_bytes(original)
        store = SessionSnapshotStore(self.path)

        self.assertEqual([tab["title"] for tab in store.load()], ["First", "Last"])
        self.assertTrue(store.invalid_snapshot)
        store.save([valid])
        store.clear()
        self.assertEqual(self.path.read_bytes(), original)

    def test_invalid_snapshot_is_ignored(self) -> None:
        self.path.write_text("not json", encoding="utf-8")

        self.assertEqual(SessionSnapshotStore(self.path).load(), [])


if __name__ == "__main__":
    unittest.main()
