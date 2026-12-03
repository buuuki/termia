# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from termia.session_observer import MetricsSessionObserver


class SessionObserverTests(unittest.TestCase):
    def test_shutdown_finishes_root_and_split_once(self):
        publish = Mock()
        observer = MetricsSessionObserver(publish)
        root = SimpleNamespace(terminal=object(), child_pid=42, duration_recorded=False, started_at=100.0)
        split = SimpleNamespace(terminal=object(), child_pid=43, duration_recorded=False, started_at=101.0)
        root.panes = {1: root, 2: split}
        with patch("termia.session_observer.time.monotonic", return_value=106.0):
            observer.connection_started("synthetic")
            observer.pane_finished(root)
            observer.shutdown([root])
            observer.pane_finished(split)
        self.assertEqual(publish.call_args_list, [
            call("connection_started", "synthetic"), call("duration_finished", 6.0),
            call("duration_finished", 5.0), call("flush", None),
        ])


if __name__ == "__main__":
    unittest.main()
