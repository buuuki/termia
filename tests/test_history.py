import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from termia.models import ConnectionHistoryEvent
from termia.stores import ConnectionHistoryStore, ConnectionStore
from termia.terminal_sessions import TerminalSessionsMixin


class HistoryPersistenceTests(unittest.TestCase):
    def test_each_terminal_pane_has_an_independent_history_entry(self) -> None:
        def pane(pane_id: str, title: str, server_id: str):
            return SimpleNamespace(
                id=pane_id,
                title=title,
                server_id=server_id,
                started_at=time.monotonic(),
                history_start_recorded=False,
                history_end_recorded=False,
                history_kind="",
                history_started_at="",
                history_title="",
                history_server_name="",
                history_host="",
                history_user="",
                history_port=0,
            )

        with tempfile.TemporaryDirectory() as directory:
            store = ConnectionHistoryStore(Path(directory) / "history.jsonl")
            first = pane("pane-1", "Web", "server-1")
            second = pane("pane-2", "Database", "server-2")

            store.record_start(first, "ssh")
            store.record_start(second, "ssh")
            store.record_end(first, "closed")
            store.record_end(first, "closed")
            store.record_end(second, "disconnected")
            events = [json.loads(line) for line in store.path.read_text(encoding="utf-8").splitlines()]

        self.assertEqual({entry.session_id for entry in store.entries}, {"pane-1", "pane-2"})
        self.assertEqual(len([event for event in events if event["event"] == "ended"]), 2)

    def test_incremental_history_preserves_field_merging_and_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            history = ConnectionHistoryStore(path)
            initial = [
                ConnectionHistoryEvent(session_id="a", event="started", timestamp="2026-07-22T09:00:00",
                                       title="First", server_id="a"),
                ConnectionHistoryEvent(session_id="b", event="started", timestamp="2026-07-22T09:00:00",
                                       title="Second", server_id="b"),
            ]
            self.assertTrue(history.append_events(initial))
            self.assertEqual([entry.session_id for entry in history.entries], ["b", "a"])

            ending = ConnectionHistoryEvent(session_id="a", event="ended", timestamp="2026-07-22T09:02:00",
                                            result="closed", duration_seconds=120)
            with patch.object(history, "_merge_event", wraps=history._merge_event) as merge:
                self.assertTrue(history.append_event(ending))
                merge.assert_called_once()

            self.assertEqual([entry.session_id for entry in history.entries], ["a", "b"])
            self.assertEqual(history.entries[0].title, "First")
            self.assertEqual(history.entries[0].duration_seconds, 120)
            self.assertEqual(history.recent_server_ids(), ["a", "b"])
            self.assertEqual(history.entries, ConnectionHistoryStore(path).entries)

    def test_short_history_write_preserves_previous_file_and_index(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            history = ConnectionHistoryStore(path)
            event = ConnectionHistoryEvent(session_id="old", title="Original")
            self.assertTrue(history.append_event(event))
            before = path.read_bytes()
            real_fdopen = os.fdopen

            def short_writer(*args, **kwargs):
                handle = real_fdopen(*args, **kwargs)
                wrapped = MagicMock(wraps=handle)
                wrapped.__enter__.return_value = wrapped
                wrapped.__exit__.side_effect = handle.__exit__
                wrapped.write.side_effect = lambda payload: handle.write(payload[:6])
                return wrapped

            with patch("termia.stores.os.fdopen", side_effect=short_writer):
                self.assertFalse(history.append_events([
                    ConnectionHistoryEvent(session_id="new-a"),
                    ConnectionHistoryEvent(session_id="new-b"),
                ]))

            self.assertEqual(path.read_bytes(), before)
            self.assertEqual([entry.session_id for entry in history.entries], ["old"])

    def test_shutdown_passes_root_and_split_endings_as_one_batch(self) -> None:
        root_terminal, split_terminal = object(), object()
        root_pane = SimpleNamespace(id="root", terminal=root_terminal, disconnect_requested=False)
        split_pane = SimpleNamespace(terminal=split_terminal, disconnect_requested=True)
        panes = {id(root_terminal): root_pane, id(split_terminal): split_pane}
        session = SimpleNamespace(
            id=root_pane.id,
            terminal=root_terminal,
            disconnect_requested=False,
            panes=panes,
            pane_for_terminal=lambda terminal: panes.get(id(terminal)),
        )
        host = TerminalSessionsMixin()
        host.session_registry = SimpleNamespace(sessions=lambda: [session])
        host.store = SimpleNamespace(record_history_ends=Mock())

        host.save_history_before_close()

        host.store.record_history_ends.assert_called_once_with([(session, "closed"), (split_pane, "disconnected")])

    def test_missing_and_empty_history_are_valid_empty_states(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            missing = ConnectionHistoryStore(root / "missing.jsonl")
            empty_path = root / "empty.jsonl"
            empty_path.touch()
            empty = ConnectionHistoryStore(empty_path)

        for store in (missing, empty):
            self.assertEqual(store.entries, [])
            self.assertEqual(store.recovery_messages, [])

    def test_unreadable_history_reports_recovery_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            path.mkdir()

            store = ConnectionHistoryStore(path)

        self.assertEqual(store.entries, [])
        self.assertEqual(store.recovery_messages, [str(path)])

    def test_malformed_lines_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            path.write_text("not json\n[]\n{\"session_id\": \"valid\", \"event\": \"started\"}\n", encoding="utf-8")

            store = ConnectionHistoryStore(path)

        self.assertEqual([entry.session_id for entry in store.entries], ["valid"])
        self.assertEqual(store.recovery_messages, [])

    def test_partially_valid_history_rebuilds_entries(self) -> None:
        event = ConnectionHistoryEvent(
            session_id="session-1",
            event="ended",
            timestamp="2026-07-22T10:00:00+02:00",
            title="Web",
            server_id="server-1",
            server_name="Web",
            host="example.test",
            user="admin",
            port=22,
            result="success",
            duration_seconds=3.5,
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            path.write_text(
                "\n".join(
                    [
                        json.dumps({"session_id": "session-1", "event": "started", "timestamp": "2026-07-22T09:59:56+02:00"}),
                        "invalid line",
                        json.dumps(event.__dict__),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            store = ConnectionHistoryStore(path)

        self.assertEqual(len(store.entries), 1)
        self.assertEqual(store.entries[0].result, "success")
        self.assertEqual(store.entries[0].duration_seconds, 3.5)

    def test_unfinished_entries_are_finalized_once_when_writable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            path.write_text(
                json.dumps(
                    {
                        "session_id": "unfinished",
                        "kind": "ssh",
                        "event": "started",
                        "timestamp": "2026-07-23T10:00:00+02:00",
                        "title": "Web",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            store = ConnectionHistoryStore(path)

            self.assertEqual(store.finalize_unfinished_entries(timestamp="2026-07-27T10:00:00+02:00"), 1)
            self.assertEqual(store.finalize_unfinished_entries(timestamp="2026-07-27T10:00:01+02:00"), 0)

        self.assertEqual(store.entries[0].result, "interrupted")
        self.assertEqual(store.entries[0].ended_at, "2026-07-27T10:00:00+02:00")
        self.assertIsNone(store.entries[0].duration_seconds)

    def test_read_only_history_does_not_finalize_unfinished_entries(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            path.write_text(
                json.dumps({"session_id": "unfinished", "event": "started", "timestamp": "2026-07-23T10:00:00+02:00"})
                + "\n",
                encoding="utf-8",
            )
            store = ConnectionHistoryStore(path, read_only=True)

            self.assertEqual(store.finalize_unfinished_entries(timestamp="2026-07-27T10:00:00+02:00"), 0)

        self.assertFalse(store.entries[0].ended_at)

    def test_writable_connection_store_finalizes_history_from_an_earlier_run(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history_path = root / "history.jsonl"
            history_path.write_text(
                json.dumps({"session_id": "unfinished", "event": "started", "timestamp": "2026-07-23T10:00:00+02:00"})
                + "\n",
                encoding="utf-8",
            )
            store = ConnectionStore(
                root / "connections.json",
                settings_path=root / "settings.json",
                statistics_path=root / "statistics.json",
                lock_path=root / "instance.lock",
                history_path=history_path,
            )
            try:
                self.assertFalse(store.read_only)
                self.assertEqual(store.history_store.entries[0].result, "interrupted")
                self.assertTrue(store.history_store.entries[0].ended_at)
            finally:
                store.close()

    def test_connection_store_uses_injected_history_and_aggregates_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history_path = root / "history.jsonl"
            history_path.mkdir()
            store = ConnectionStore(
                root / "connections.json",
                settings_path=root / "settings.json",
                statistics_path=root / "statistics.json",
                lock_path=root / "instance.lock",
                history_path=history_path,
            )
            try:
                self.assertIs(store.history_store.path, history_path)
                self.assertIn(str(history_path), store.recovery_messages)
            finally:
                store.close()
