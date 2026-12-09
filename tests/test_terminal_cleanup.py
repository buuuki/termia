import gc
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import weakref
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Vte", "3.91")
from gi.repository import Gio, GLib, Gtk, Vte

from termia.file_transfer import FileTransferController
from termia.session_registry import SessionRegistry
from termia.tab_lifecycle_actions import TabLifecycleActions
from termia.tabs import TabsMixin
from termia.terminal_processes import process_start_time, spawn_terminal_process
from termia.terminal_sessions import TerminalSessionsMixin
from termia.ui_state import TerminalPane, TerminalSession

RESISTANT_CHILD_COMMAND = """
import os, signal, sys, time
from pathlib import Path
if os.fork() == 0:
    os.setpgrp()
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(30)
"""

NATURAL_EXIT_COMMAND = """
import os, signal, sys, time
from pathlib import Path
reader, writer = os.pipe()
if os.fork() == 0:
    os.close(reader)
    os.setpgrp()
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    Path(sys.argv[1]).write_text(str(os.getpid()))
    os.write(writer, b"1")
    time.sleep(8)
    os._exit(0)
os.close(writer)
os.read(reader, 1)
os._exit(0)
"""


class CleanupHost(TerminalSessionsMixin, TabsMixin):
    """Real tab/process lifecycle with unrelated presentation services stubbed."""

    t = staticmethod(lambda key: key)

    def update_pane_status(self, _pane, _detail=None):
        pass

    def __init__(self, session, window):
        self.session_registry = SessionRegistry([session])
        self.store = SimpleNamespace(
            data=SimpleNamespace(app=SimpleNamespace(close_tab_on_disconnect=False, close_tab_on_ssh_exit=True)),
            record_history_end=Mock(),
        )
        self.session_observer = Mock()
        self.toast_label = Mock()
        self.file_transfer_controllers = set()
        self.orphaned_terminal_processes = set()
        self.shutdown_in_progress = False
        self.tab_lifecycle_actions = TabLifecycleActions(
            Mock(), self.disconnect_session, self.terminate_split_processes, Mock()
        )
        self.visible_sessions_in_tab_order = lambda: list(self.session_registry.sessions())
        self.remove_session_from_main_view = lambda _session: window.set_child(None)
        self.update_session_tab_bar_visibility = Mock()
        self.focus_available_session_after_close = Mock()
        self.sync_window_title_with_visible_session = Mock()
        self.update_session_tab_title = Mock()


@unittest.skipUnless(
    (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and Gtk.init_check(),
    "GTK display unavailable",
)
class TerminalCleanupIntegrationTests(unittest.TestCase):
    def test_closed_sessions_and_native_widgets_are_released(self):
        from termia.app import TermiaApp, TermiaWindow
        from termia.stores import ConnectionStore
        app = TermiaApp()
        app.set_application_id('local.termia.cleanup')
        app.register(None)
        def exercise_case(enabled):
            with self.subTest(optional_tools=enabled), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                store = ConnectionStore(root/'connections.json', root/'settings.json',
                                        root/'statistics.json', root/'lock', root/'history')
                store.data.app.open_local_terminal_on_startup = False
                store.data.app.confirm_disconnect = False
                store.data.app.sftp_enabled = enabled
                store.data.app.statistics_enabled = enabled
                with patch('termia.app.ConnectionStore', return_value=store):
                    window = TermiaWindow(app)
                window.present()
                try:
                    def open_and_close():
                        session_refs, widget_refs, panes, accounting = [], [], [], []
                        def open_session_case(index):
                            session = window.open_process_terminal_tab('Synthetic', ['/bin/sh'], None)
                            terminal = window.split_terminal_pane(session, session.terminal, 'horizontal')
                            window.start_split_child_terminal(session, terminal, session.terminal, None, announce=False)
                            session_refs.append(weakref.ref(session))
                            widget_refs.extend(widget.weak_ref() for widget in
                                               (session.page, session.tab_label, session.terminal, terminal))
                            panes.extend(session.panes.values())
                            accounting.extend((session, session.pane_for_terminal(terminal)))
                            if index == 0:
                                window.disconnect_pane(session, terminal)
                                self.wait_until(lambda: session.pane_for_terminal(terminal) is None)
                                self.assertTrue(accounting[-1].retired)
                                self.assertIsNone(accounting[-1].exit_handler_id)
                                self.assertTrue(session.connected)
                            window.close_tab(session.id, session.page, disconnect=True)

                        for index in range(2):
                            open_session_case(index)
                        return session_refs, widget_refs, panes, accounting
                    session_refs, widget_refs, panes, accounting = open_and_close()
                    self.wait_until(lambda panes=panes: all(pane.child_process is None for pane in panes))
                    self.assertTrue(all(item.history_end_recorded for item in accounting))
                    del panes, accounting
                    def released():
                        gc.collect()
                        return all(ref() is None for ref in session_refs + widget_refs)
                    self.wait_until(released, timeout=5)
                finally:
                    window.shutdown_in_progress = True
                    window.prepare_terminal_sessions_for_shutdown()
                    window.terminate_open_terminal_processes(force=True)
                    window.snippet_dialogs.shutdown()
                    window.destroy()
                    store.close()

        for enabled in (False, True):
            exercise_case(enabled)

    def wait_until(self, predicate, timeout=3, *, dispatch=True):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if dispatch:
                GLib.MainContext.default().iteration(False)
            if predicate():
                return
            time.sleep(0.005)
        self.fail("Timed out waiting for terminal cleanup")

    @staticmethod
    def running(pid):
        try:
            fields = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
        except (FileNotFoundError, ProcessLookupError):
            return False
        return bool(fields) and fields[0] != "Z"

    @staticmethod
    def kill_owned_process(pid, start_time):
        if start_time is not None and process_start_time(pid) == start_time:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def test_restarting_same_vte_delivers_only_the_replacement_startup_command(self):
        terminal = Vte.Terminal()
        window = Gtk.Window(child=terminal)
        self.addCleanup(window.destroy)
        window.present()
        statuses = []
        terminal.connect("child-exited", lambda _terminal, status: statuses.append(status))
        pane = TerminalPane(
            "root", terminal, window, Gtk.Label(), Gtk.Label(), Gtk.Button(), Gtk.Box(),
            "Synthetic", time.monotonic(),
        )
        host = TerminalSessionsMixin()
        first = spawn_terminal_process(terminal, None, ["/bin/sh", "-c", "exit 0"], [])
        self.addCleanup(self.kill_owned_process, first.pid, first.start_time)
        pane.child_process = first
        with patch("termia.terminal_sessions.GLib.timeout_add", return_value=91) as timeout_add:
            host.schedule_initial_local_command(pane, "discarded")
        stale_callback = timeout_add.call_args.args[1]
        self.wait_until(lambda: bool(statuses))
        session = SimpleNamespace(
            terminal=terminal, child_pid=first.pid, child_process=first,
            split_child_pids={}, split_processes={},
        )
        with patch("termia.ui_state.GLib.source_remove") as source_remove:
            host.clear_terminal_process_state(session, terminal, pane)
        source_remove.assert_called_once_with(91)
        self.assertIsNone(pane.child_process)

        with tempfile.TemporaryDirectory(prefix="termia-startup-command-") as directory:
            output = Path(directory) / "stdin"
            reader = "import sys; from pathlib import Path; Path(sys.argv[1]).write_text(sys.stdin.readline())"
            second = spawn_terminal_process(terminal, None, [sys.executable, "-c", reader, str(output)], [])
            self.addCleanup(self.kill_owned_process, second.pid, second.start_time)
            pane.child_process = second
            with patch("termia.terminal_sessions.GLib.timeout_add", return_value=92) as timeout_add:
                host.schedule_initial_local_command(pane, "  replacement  ")
            current_callback = timeout_add.call_args.args[1]
            stale_callback()
            self.assertEqual(pane.initial_local_command_source_id, 92)
            current_callback()
            self.wait_until(lambda: len(statuses) == 2)
            self.assertEqual(output.read_text(), "replacement\n")
            self.assertIsNone(pane.initial_local_command_source_id)

    def test_short_lived_child_keeps_its_exit_status_without_pidfd(self):
        terminal = Vte.Terminal()
        window = Gtk.Window(child=terminal)
        self.addCleanup(window.destroy)
        window.present()
        statuses = []
        terminal.connect("child-exited", lambda _terminal, status: statuses.append(status))

        with patch("termia.terminal_processes.os.pidfd_open", side_effect=OSError("synthetic")):
            process = spawn_terminal_process(terminal, None, ["/bin/sh", "-c", "exit 7"], [])

        self.wait_until(lambda: bool(statuses))
        self.assertEqual([os.waitstatus_to_exitcode(status) for status in statuses], [7])
        self.assertNotEqual(process_start_time(process.pid), process.start_time)

    def test_closing_tab_kills_resistant_child_after_vte_leader_exits(self):
        self.exercise_terminal_cleanup(RESISTANT_CHILD_COMMAND, close_requested=True)

    def test_natural_exit_kills_resistant_child_in_a_separate_group(self):
        self.exercise_terminal_cleanup(NATURAL_EXIT_COMMAND, close_requested=False)

    def test_natural_exit_cleans_up_without_pidfd_support(self):
        with patch("termia.terminal_processes.os.pidfd_open", side_effect=OSError("synthetic")):
            self.exercise_terminal_cleanup(NATURAL_EXIT_COMMAND, close_requested=False)

    def exercise_terminal_cleanup(self, command, *, close_requested):
        with tempfile.TemporaryDirectory(prefix="termia-cleanup-") as temporary:
            ready = Path(temporary) / "ready"
            terminal = Vte.Terminal()
            page = Gtk.Box()
            page.append(terminal)
            window = Gtk.Window()
            window.set_child(page)
            self.addCleanup(window.destroy)
            window.present()
            process = spawn_terminal_process(
                terminal, temporary,
                [sys.executable, "-c", command, str(ready)], [],
            )
            self.addCleanup(self.kill_owned_process, process.pid, process.start_time)
            self.wait_until(lambda: ready.exists() and bool(ready.read_text()), dispatch=False)
            child = int(ready.read_text())
            self.addCleanup(self.kill_owned_process, child, process_start_time(child))

            # An independent session must survive the tab's process-group cleanup.
            unrelated = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                start_new_session=True,
            )
            self.addCleanup(unrelated.wait)
            self.addCleanup(unrelated.kill)

            label = Gtk.Label()
            button = Gtk.Button()
            session = TerminalSession(
                "cleanup", None, "Cleanup", terminal, page, Gtk.Label(), label,
                Gtk.Label(), button, Gtk.Box(), time.monotonic(),
                child_pid=process.pid, child_process=process,
            )
            pane = TerminalPane(
                "cleanup", terminal, page, label, session.timer_label, button,
                session.status_bar, "Cleanup", session.started_at,
                child_pid=process.pid, child_process=process,
            )
            session.panes[id(terminal)] = pane
            session.active_terminal_ids.add(id(terminal))
            host = CleanupHost(session, window)
            terminal.connect("child-exited", host.on_process_terminal_exited, session)

            if close_requested:
                host.close_tab(session.id, page, disconnect=True)

            self.wait_until(lambda: session.child_process is None)
            self.assertIsNone(host.session_registry.get(session.id))
            self.wait_until(lambda: not self.running(child))
            self.wait_until(lambda: not host.orphaned_terminal_processes)
            host.prepare_terminal_sessions_for_shutdown()
            self.wait_until(lambda: not host.pending_shutdown_terminal_processes())
            self.assertIsNone(unrelated.poll())

    def test_scp_drains_large_output_from_a_local_subprocess(self):
        controller = FileTransferController(Mock(), lambda key: key, Mock(), Mock(), Mock(), ui=Mock())
        state = {"cancellable": Gio.Cancellable(), "phase": "prepare"}
        succeeded, failed = Mock(), Mock()
        script = (
            "import os; "
            "os.write(2, b'Permission denied (publickey).\\n'); "
            "[(os.write(1, b'o' * 8192), os.write(2, b'\\xff' * 8192)) for _ in range(1024)]; "
            "raise SystemExit(1)"
        )

        controller.run_command([sys.executable, "-c", script], "", state, succeeded, failed)

        self.wait_until(lambda: failed.called, timeout=8)
        failed.assert_called_once_with(True)
        succeeded.assert_not_called()
        self.assertIsNone(state["process"])

    def test_scp_cancellation_stops_an_active_output_reader(self):
        with tempfile.TemporaryDirectory(prefix="termia-scp-output-") as directory:
            ready = Path(directory) / "ready"
            controller = FileTransferController(Mock(), lambda key: key, Mock(), Mock(), Mock(), ui=Mock())
            state = {
                "cancellable": Gio.Cancellable(), "phase": "copy",
                "cancel": Mock(), "progress": Mock(), "status": Mock(),
            }
            controller.active_state = state
            succeeded, failed = Mock(), Mock()
            script = (
                "import os, sys, time; from pathlib import Path; "
                "os.write(2, b'x' * 8192); Path(sys.argv[1]).touch(); "
                "[(os.write(2, b'x' * 8192), time.sleep(0.01)) for _ in range(500)]"
            )

            controller.run_command([sys.executable, "-c", script, str(ready)], "", state, succeeded, failed)
            identity = state["process_identity"]
            self.addCleanup(self.kill_owned_process, identity.pid, identity.start_time)
            self.wait_until(ready.exists)
            controller.cancel_transfer(state)

            self.wait_until(lambda: state["process"] is None)
            self.wait_until(lambda: controller.shutdown_cleanup_state() == "stopped")
            self.assertTrue(state["cancelled"])
            succeeded.assert_not_called()
            failed.assert_not_called()

    def test_scp_controller_observes_real_children_after_refresh_and_cancellation(self):
        with tempfile.TemporaryDirectory(prefix="termia-scp-cleanup-") as temporary:
            ready = Path(temporary) / "ready"
            controller = FileTransferController(Mock(), lambda key: key, Mock(), Mock(), Mock(), ui=Mock())
            state = {
                "cancellable": Gio.Cancellable(), "phase": "copy",
                "cancel": Mock(), "status": Mock(), "progress": Mock(),
                "dialog": Mock(),
            }
            controller.active_state = state
            controller.run_command(
                [sys.executable, "-c", RESISTANT_CHILD_COMMAND, str(ready)],
                "", state, Mock(),
            )
            identity = state["process_identity"]
            self.addCleanup(self.kill_owned_process, identity.pid, identity.start_time)
            self.wait_until(lambda: ready.exists() and bool(ready.read_text()))
            child = int(ready.read_text())
            self.addCleanup(self.kill_owned_process, child, process_start_time(child))
            # Reproduce an initial capture that preceded setsid establishing isolation.
            state["process_identity"] = replace(identity, process_group_id=None, session_id=None)

            controller.cancel_active_transfer(close_dialog=True)

            refreshed = state["process_identity"]
            self.assertIsNotNone(refreshed.session_id)
            self.assertEqual(controller.shutdown_processes, {refreshed})
            self.assertEqual(controller.shutdown_cleanup_state(), "pending")
            # Hold the UI timer until the leader has exited, regardless of load.
            self.wait_until(lambda: not self.running(identity.pid), dispatch=False)
            self.assertTrue(self.running(child))
            self.assertEqual(controller.shutdown_cleanup_state(), "pending")
            self.wait_until(lambda: controller.shutdown_cleanup_state() == "stopped")
            self.assertFalse(self.running(child))


class ProcessStateProbeTests(unittest.TestCase):
    def test_exited_process_is_not_running(self):
        for error in (FileNotFoundError, ProcessLookupError):
            with self.subTest(error=error.__name__), patch.object(Path, "read_text", side_effect=error):
                self.assertFalse(TerminalCleanupIntegrationTests.running(12345))

    def test_other_read_errors_propagate(self):
        with patch.object(Path, "read_text", side_effect=PermissionError), self.assertRaises(PermissionError):
            TerminalCleanupIntegrationTests.running(12345)


if __name__ == "__main__":
    unittest.main()
