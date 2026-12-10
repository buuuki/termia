import unittest
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from termia.app import TermiaWindow
from termia.session_registry import SessionRegistry
from termia.terminal_processes import TerminalProcess
from termia.transfer_lifecycle import ManagedTransfer


class AppShutdownTests(unittest.TestCase):
    def make_host(self, transfer_states, *, deadline=20.0):
        transfer = Mock(spec=ManagedTransfer)
        transfer.shutdown_cleanup_state.side_effect = transfer_states
        application = Mock()
        host = SimpleNamespace(
            shutdown_force_sent=False,
            shutdown_deadline=deadline,
            shutdown_transfers=(transfer,),
            terminate_open_terminal_processes=Mock(),
            pending_shutdown_terminal_processes=Mock(return_value=()),
            get_application=Mock(return_value=application),
        )
        return host, transfer, application

    def test_plugin_veto_prevents_host_shutdown(self) -> None:
        blocker = SimpleNamespace(name=Mock(return_value="Example"))
        plugins = SimpleNamespace(shutdown_blocker=Mock(return_value=blocker))
        host = SimpleNamespace(
            shutdown_in_progress=False,
            get_application=Mock(return_value=SimpleNamespace(plugins=plugins)),
            store=SimpleNamespace(data=SimpleNamespace(app=SimpleNamespace(language="en"))),
            toast_label=Mock(),
            t=Mock(return_value="{name}: could not apply the change."),
            save_sidebar_width=Mock(),
        )

        TermiaWindow.begin_main_window_shutdown(host)

        plugins.shutdown_blocker.assert_called_once_with()
        host.toast_label.set_error.assert_called_once_with("Example: could not apply the change.")
        host.save_sidebar_width.assert_not_called()
        self.assertFalse(host.shutdown_in_progress)

    def test_shutdown_saves_visible_tab_order_then_detached_sessions(self) -> None:
        first = SimpleNamespace(id="first")
        second = SimpleNamespace(id="second")
        detached = SimpleNamespace(id="detached", detached_window=object())
        host = SimpleNamespace(
            store=SimpleNamespace(
                read_only=False, data=SimpleNamespace(app=SimpleNamespace(restore_sessions_on_startup=True)),
            ),
            session_registry=SessionRegistry([first, detached, second]),
            visible_sessions_in_tab_order=lambda: [second, first],
            session_snapshot_store=Mock(),
        )

        with patch("termia.workspace_layout.capture_workspace_tabs") as capture:
            TermiaWindow.save_session_snapshot_before_close(host)

        capture.assert_called_once_with((second, first, detached), include_local_context=False)
        host.session_snapshot_store.save.assert_called_once_with(capture.return_value)

    def test_save_failures_do_not_prevent_cleanup_and_quit(self) -> None:
        for operation, method in (
            ("sidebar_width", "save_sidebar_width"),
            ("session_snapshot", "save_session_snapshot_before_close"),
            ("connection_history", "save_history_before_close"),
        ):
            with self.subTest(operation=operation):
                host, _transfer, application = self.make_host(["stopped"])
                application.plugins.shutdown_blocker.return_value = None
                host.shutdown_in_progress = False
                host.stop_tab_drag_scroll = Mock()
                host.file_transfer_controllers = host.shutdown_transfers
                host.session_registry = SimpleNamespace(sessions=Mock(return_value=()))
                host.snippet_dialogs = Mock()
                host.ssh_tunnels = Mock()
                host.ssh_tunnels.service.shutdown_cleanup_state.return_value = "stopped"
                host.cancel_file_transfers = Mock()
                host.save_sidebar_width = Mock()
                host.save_session_snapshot_before_close = Mock()
                host.save_history_before_close = Mock()
                host.session_observer = Mock()
                host.prepare_terminal_sessions_for_shutdown = Mock()
                host.finish_main_window_shutdown = partial(TermiaWindow.finish_main_window_shutdown, host)
                host.toast_label = Mock()
                host.t = str
                getattr(host, method).side_effect = OSError("synthetic write failure")

                with (
                    patch("termia.app.GLib.timeout_add") as schedule,
                    self.assertLogs("termia.app", level="WARNING") as logs,
                ):
                    TermiaWindow.begin_main_window_shutdown(host)

                host.save_sidebar_width.assert_called_once_with()
                host.save_session_snapshot_before_close.assert_called_once_with()
                host.save_history_before_close.assert_called_once_with()
                host.cancel_file_transfers.assert_called_once_with(close_dialog=True)
                host.prepare_terminal_sessions_for_shutdown.assert_called_once_with()
                host.terminate_open_terminal_processes.assert_called_once_with()
                host.toast_label.set_error.assert_called_once_with("shutdown_save_failed")
                self.assertIn(f"event=application.shutdown_save_failed operation={operation}", logs.output[0])
                schedule.assert_called_once_with(500, host.finish_main_window_shutdown)
                self.assertEqual(schedule.call_args.args[1](), 0)
                self.assertEqual(host.terminate_open_terminal_processes.call_args_list, [call(), call(force=True)])
                application.quit.assert_called_once_with()

    def test_shutdown_waits_for_transfers_after_one_forced_process_pass(self) -> None:
        host, transfer, application = self.make_host(["pending", "stopped"])

        with patch("termia.app.monotonic", return_value=10.0), patch("termia.app.log_event") as log_event:
            first = TermiaWindow.finish_main_window_shutdown(host)
            second = TermiaWindow.finish_main_window_shutdown(host)

        self.assertEqual(first, 1)
        self.assertTrue(host.shutdown_force_sent)
        host.terminate_open_terminal_processes.assert_called_once_with(force=True)
        self.assertEqual(transfer.shutdown_cleanup_state.call_count, 2)
        self.assertEqual(second, 0)
        application.quit.assert_called_once_with()
        log_event.assert_any_call("application.shutdown_finished", cleanup="stopped")

    def test_shutdown_logs_failed_cleanup_without_claiming_success(self) -> None:
        host, _transfer, application = self.make_host(["failed"])

        with patch("termia.app.monotonic", return_value=10.0), patch("termia.app.log_event") as log_event:
            result = TermiaWindow.finish_main_window_shutdown(host)

        self.assertEqual(result, 0)
        application.quit.assert_called_once_with()
        log_event.assert_any_call(
            "application.shutdown_cleanup_unverified",
            outcome="failed",
            terminal_processes=0,
            transfers_pending=0,
            transfers_failed=1,
            tunnels_pending=False,
        )
        log_event.assert_any_call("application.shutdown_finished", cleanup="failed")

    def test_shutdown_deadline_logs_pending_resources_as_timed_out(self) -> None:
        host, _transfer, application = self.make_host(["pending"], deadline=9.0)
        process = TerminalProcess(42, 42, 42, "old")
        host.pending_shutdown_terminal_processes = Mock(return_value=(process,))

        with patch("termia.app.monotonic", return_value=10.0), patch("termia.app.log_event") as log_event:
            result = TermiaWindow.finish_main_window_shutdown(host)

        self.assertEqual(result, 0)
        application.quit.assert_called_once_with()
        log_event.assert_any_call(
            "application.shutdown_cleanup_unverified",
            outcome="timed_out",
            terminal_processes=1,
            transfers_pending=1,
            transfers_failed=0,
            tunnels_pending=False,
        )
        log_event.assert_any_call("application.shutdown_finished", cleanup="timed_out")

    def test_shutdown_waits_for_active_tunnels(self) -> None:
        host, _transfer, application = self.make_host(["stopped", "stopped"])
        tunnels = Mock()
        tunnels.service.shutdown_cleanup_state.side_effect = ["pending", "stopped"]
        host.ssh_tunnels = tunnels

        with patch("termia.app.monotonic", return_value=10.0):
            self.assertTrue(TermiaWindow.finish_main_window_shutdown(host))
            application.quit.assert_not_called()
            self.assertFalse(TermiaWindow.finish_main_window_shutdown(host))

        application.quit.assert_called_once_with()

    def test_shutdown_without_optional_transfers_finishes_cleanly(self) -> None:
        application = Mock()
        host = SimpleNamespace(
            shutdown_force_sent=False,
            shutdown_deadline=20.0,
            shutdown_transfers=(),
            terminate_open_terminal_processes=Mock(),
            pending_shutdown_terminal_processes=Mock(return_value=()),
            get_application=Mock(return_value=application),
        )

        with patch("termia.app.monotonic", return_value=10.0), patch("termia.app.log_event") as log_event:
            result = TermiaWindow.finish_main_window_shutdown(host)

        self.assertEqual(result, 0)
        application.quit.assert_called_once_with()
        log_event.assert_any_call("application.shutdown_finished", cleanup="stopped")


if __name__ == "__main__":
    unittest.main()
