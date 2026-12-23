import os
import shlex
import signal
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from termia.file_transfer import (
    DESTINATION,
    SCP_STDERR_TAIL_BYTES,
    FileTransferController,
    ScpDiagnostics,
    build_scp_commands,
    format_scp_remote_path,
    normalize_remote_destination,
)
from termia.known_hosts import ScannedHostKey
from termia.models import Server
from termia.terminal_processes import SessionProcessIdentity, TerminalProcess


class FileTransferTests(unittest.TestCase):
    def build_controller(self):
        parent = Mock()
        toast = Mock()
        controller = FileTransferController(parent, lambda key: key, toast, Mock(), Mock(), ui=Mock())
        return controller, parent, toast

    @staticmethod
    def build_state(**overrides):
        state = {
            "cancel": Mock(),
            "cancellable": Gio.Cancellable(),
            "cancelled": False,
            "completed": False,
            "dialog": Mock(),
            "dialog_destroyed": False,
            "force_termination_id": None,
            "parent_close_id": None,
            "phase": "copy",
            "process": None,
            "process_identity": None,
            "progress": Mock(),
            "pulse_id": None,
            "status": Mock(),
        }
        state.update(overrides)
        return state

    def test_stderr_diagnostics_remain_bounded_and_keep_early_authentication_result(self) -> None:
        diagnostics = ScpDiagnostics()
        diagnostics.append(b"PERMISSION DEN")
        diagnostics.append(b"IED (publickey).")
        for _ in range(1024):
            diagnostics.append(b"x" * SCP_STDERR_TAIL_BYTES)

        self.assertTrue(diagnostics.authentication_failed)
        self.assertEqual(diagnostics.tail, b"x" * SCP_STDERR_TAIL_BYTES)

    def test_move_updates_the_parent_of_pending_and_active_dialogs(self):
        controller, _, _ = self.build_controller()
        controller.file_chooser = Mock()
        controller.pending_destination_dialog = Mock()
        controller.pending_fingerprint_dialog = Mock()
        controller.pending_password_dialog = Mock()
        controller.active_state = self.build_state()
        parent = Mock()

        controller.set_parent_window(parent)

        self.assertIs(controller.parent, parent)
        for dialog in (controller.file_chooser, controller.pending_destination_dialog,
                       controller.pending_fingerprint_dialog, controller.pending_password_dialog,
                       controller.active_state["dialog"]):
            dialog.set_transient_for.assert_called_once_with(parent)

    def test_builds_ssh_and_scp_commands_for_files_and_directories(self) -> None:
        server = Server(
            id="server-1",
            name="Web",
            host="example.test",
            user="admin",
            port=2200,
            public_key="~/.ssh/id_ed25519",
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file_path = root / "file with spaces.txt"
            file_path.touch()
            folder = root / "folder"
            folder.mkdir()

            ssh_command, scp_command = build_scp_commands(
                server,
                [file_path, folder],
                "/usr/bin/ssh",
                "/usr/bin/scp",
            )

        self.assertEqual(ssh_command[:5], ["/usr/bin/ssh", "-p", "2200", "-i", str(Path("~/.ssh/id_ed25519").expanduser())])
        self.assertEqual(
            ssh_command[-3:],
            ["--", "admin@example.test", f"test -d {DESTINATION}"],
        )
        self.assertNotIn("mkdir", ssh_command[-1])
        self.assertIn("-r", scp_command)
        self.assertEqual(scp_command[-1], f"admin@example.test:{DESTINATION}/")
        self.assertIn(str(file_path), scp_command)

    def test_scp_separates_ipv6_destination_from_local_operands(self) -> None:
        server = Server("server-1", "Fixture", "2001:db8::1", "admin")
        path = Path("report:old.txt")
        ssh_command, scp_command = build_scp_commands(
            server, [path], "/usr/bin/ssh", "/usr/bin/scp",
        )
        self.assertEqual(ssh_command[-3:-1], ["--", "admin@2001:db8::1"])
        self.assertEqual(scp_command[-3:], ["--", str(path.absolute()), f"admin@[2001:db8::1]:{DESTINATION}/"])

    def test_invalid_scp_endpoint_aborts_before_host_key_lookup(self) -> None:
        controller, _, toast = self.build_controller()
        server = Server("server-1", "Fixture", "-alias", "admin")
        controller.start_upload(server, [Path("report.txt")])
        controller.inspect_known_host.assert_not_called()
        toast.set_error.assert_called_once_with("ssh_invalid_endpoint")
        self.assertTrue(controller.inactive_notified)

    def test_normalizes_absolute_remote_destinations(self) -> None:
        self.assertEqual(normalize_remote_destination(" /srv/uploads/ "), "/srv/uploads")
        self.assertEqual(normalize_remote_destination("/"), "/")

    def test_rejects_invalid_remote_destinations(self) -> None:
        for destination in ("", "relative/path", "/srv/../root", "/tmp/new\nline", "\x7f/tmp"):
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                normalize_remote_destination(destination)

    def test_formats_remote_destination_for_ssh_and_scp_without_literal_quotes(self) -> None:
        destination = "/srv/reports; touch $HOME & 'quoted'/with spaces"
        server = Server(id="server-1", name="Web", host="example.test", user="admin")

        ssh_command, scp_command = build_scp_commands(
            server,
            [Path("report.txt")],
            "/usr/bin/ssh",
            "/usr/bin/scp",
            destination=destination,
        )

        self.assertEqual(
            ssh_command[-1],
            f"test -d {shlex.quote(destination)}",
        )
        self.assertEqual(
            scp_command[-1],
            f"admin@example.test:{format_scp_remote_path(destination)}",
        )
        self.assertNotIn(shlex.quote(destination), scp_command[-1])

    def test_wraps_commands_with_sshpass_without_shell_interpolation(self) -> None:
        server = Server(id="server-1", name="Web", host="example.test", user="admin")

        ssh_command, scp_command = build_scp_commands(
            server,
            [Path("file;touch compromised")],
            "/usr/bin/ssh",
            "/usr/bin/scp",
            sshpass_path="/usr/bin/sshpass",
        )

        self.assertEqual(ssh_command[:3], ["/usr/bin/sshpass", "-d", "3"])
        self.assertEqual(scp_command[:3], ["/usr/bin/sshpass", "-d", "3"])
        self.assertIn(str(Path("file;touch compromised").absolute()), scp_command)

    def test_defers_upload_until_known_host_check_finishes(self) -> None:
        inspect_known_host = Mock()
        fetch_host_key = Mock()
        toast = Mock()
        controller = FileTransferController(
            object(),
            lambda key: key,
            toast,
            Mock(),
            inspect_known_host,
            fetch_host_key=fetch_host_key,
            ui=Mock(),
        )
        controller.show_transfer_dialog = Mock()

        with patch(
            "termia.file_transfer.GLib.find_program_in_path",
            side_effect=lambda program: f"/usr/bin/{program}",
        ):
            controller.start_upload(
                Server(id="server-1", name="Web", host="example.test", user="admin"),
                [Path("report.txt")],
            )

        inspect_known_host.assert_called_once()
        controller.show_transfer_dialog.assert_not_called()
        callback = inspect_known_host.call_args.args[2]
        callback(False)
        fetch_host_key.assert_called_once()
        fingerprint_callback = fetch_host_key.call_args.args[2]
        fingerprint_callback([])
        toast.set_error.assert_called_once_with("send_files_to_server_fingerprint_failed")
        controller.show_transfer_dialog.assert_not_called()

    def test_accepting_scanned_fingerprint_saves_key_and_retries_upload(self) -> None:
        controller, _parent, _toast = self.build_controller()
        scanned = [ScannedHostKey("example.test", "ssh-ed25519", "c3ludGhldGlj", "SHA256:test")]
        controller.write_host_key = Mock(return_value=True)
        controller.start_upload = Mock()
        dialog = Mock()
        controller.pending_fingerprint_dialog = dialog
        server = Server(id="server-1", name="Web", host="example.test", user="admin")
        local_paths = [Path("report.txt")]

        controller.on_fingerprint_dialog_response(
            dialog,
            Gtk.ResponseType.OK,
            server,
            local_paths,
            DESTINATION,
            scanned,
        )

        dialog.destroy.assert_called_once_with()
        controller.write_host_key.assert_called_once_with(scanned)
        controller.start_upload.assert_called_once_with(server, local_paths, DESTINATION)

    def test_authentication_failure_opens_native_password_dialog(self) -> None:
        controller, _parent, _toast = self.build_controller()
        controller.show_password_dialog = Mock()
        state = self.build_state(phase="prepare")
        server = Server(id="server-1", name="Web", host="example.test", user="admin")
        scp_command = ["/usr/bin/scp", "source", "target"]

        controller.on_initial_prepare_failure(
            server,
            scp_command,
            state,
            True,
        )

        controller.show_password_dialog.assert_called_once_with(server, scp_command, state)

    def test_password_dialog_retries_prepare_with_sshpass_without_logging_secret(self) -> None:
        controller, _parent, _toast = self.build_controller()
        dialog = Mock()
        password = Mock()
        password.get_text.return_value = "temporary-secret"
        error = Mock()
        state = self.build_state(phase="prepare", ssh_command=["/usr/bin/ssh", "host", "test -d /tmp"])
        controller.pending_password_dialog = dialog
        controller.run_command = Mock()
        server = Server(id="server-1", name="Web", host="example.test", user="admin")
        scp_command = ["/usr/bin/scp", "source", "target"]

        with patch("termia.file_transfer.GLib.find_program_in_path", return_value="/usr/bin/sshpass"):
            controller.on_password_dialog_response(
                dialog,
                Gtk.ResponseType.OK,
                server,
                scp_command,
                state,
                password,
                error,
            )

        dialog.destroy.assert_called_once_with()
        controller.run_command.assert_called_once()
        command, secret = controller.run_command.call_args.args[:2]
        self.assertEqual(command, ["/usr/bin/sshpass", "-d", "3", "/usr/bin/ssh", "host", "test -d /tmp"])
        self.assertEqual(secret, "temporary-secret")
        self.assertNotIn("temporary-secret", command)

    def test_cancelling_scanned_fingerprint_does_not_write_key(self) -> None:
        controller, _parent, _toast = self.build_controller()
        scanned = [ScannedHostKey("example.test", "ssh-ed25519", "c3ludGhldGlj", "SHA256:test")]
        controller.write_host_key = Mock(return_value=True)
        dialog = Mock()
        controller.pending_fingerprint_dialog = dialog
        server = Server(id="server-1", name="Web", host="example.test", user="admin")

        controller.on_fingerprint_dialog_response(
            dialog,
            Gtk.ResponseType.CANCEL,
            server,
            [Path("report.txt")],
            DESTINATION,
            scanned,
        )

        controller.write_host_key.assert_not_called()
        self.assertIsNone(controller.pending_fingerprint_dialog)

    def test_accepted_selection_passes_only_local_paths_to_the_destination(self):
        controller, _parent, _toast = self.build_controller()
        chooser = controller.ui.select_files.return_value
        items = [Gio.File.new_for_path("/synthetic/item"), Gio.File.new_for_uri("https://example.invalid/item")]
        chooser.get_files.return_value.get_n_items.return_value = len(items)
        chooser.get_files.return_value.get_item.side_effect = items
        server = Server("one", "One", "fixture.test", "test")
        controller.show_destination_dialog = Mock()
        controller.open_file_selection(server)
        controller._on_files_selected(chooser, Gtk.ResponseType.ACCEPT, server)
        controller.show_destination_dialog.assert_called_once_with(server, [Path("/synthetic/item")])
        chooser.destroy.assert_called_once_with()
        controller._on_files_selected(chooser, Gtk.ResponseType.ACCEPT, server)
        self.assertEqual(controller.show_destination_dialog.call_count, 1)

    def test_broken_plugin_destination_releases_the_operation(self):
        controller, _parent, toast = self.build_controller()
        controller.ui.destination.side_effect = RuntimeError("synthetic UI failure")
        controller.on_inactive = Mock()
        with patch("termia.file_transfer.DialogWindow") as dialog:
            controller.show_destination_dialog(Server("one", "One", "fixture.test", "test"), [])
        dialog.return_value.destroy.assert_called_once_with()
        toast.set_error.assert_called_once_with("addon_open_failed")
        controller.on_inactive.assert_called_once_with(controller)

    def test_destination_dialog_rejects_invalid_path_without_starting_upload(self) -> None:
        controller, _parent, _toast = self.build_controller()
        dialog = Mock()
        entry = Mock()
        entry.get_text.return_value = "relative/path"
        error = Mock()
        controller.start_upload = Mock()

        controller.on_destination_dialog_response(
            dialog,
            Gtk.ResponseType.OK,
            Server(id="server-1", name="Web", host="example.test", user="admin"),
            [Path("report.txt")],
            entry,
            error,
        )

        controller.start_upload.assert_not_called()
        dialog.destroy.assert_not_called()
        error.set_label.assert_called_once_with("send_files_to_server_destination_invalid")
        error.set_visible.assert_called_once_with(True)

    def test_destination_dialog_starts_upload_with_normalized_path(self) -> None:
        controller, _parent, _toast = self.build_controller()
        dialog = Mock()
        entry = Mock()
        entry.get_text.return_value = " /srv/uploads/ "
        error = Mock()
        server = Server(id="server-1", name="Web", host="example.test", user="admin")
        local_paths = [Path("report.txt")]
        controller.start_upload = Mock()
        controller.pending_destination_dialog = dialog

        controller.on_destination_dialog_response(
            dialog,
            Gtk.ResponseType.OK,
            server,
            local_paths,
            entry,
            error,
        )

        dialog.destroy.assert_called_once_with()
        controller.start_upload.assert_called_once_with(server, local_paths, "/srv/uploads")
        self.assertIsNone(controller.pending_destination_dialog)

    def test_run_command_uses_an_isolated_session_and_captures_identity(self) -> None:
        controller, _parent, _toast = self.build_controller()
        state = self.build_state(phase="prepare")
        launcher = Mock()
        process = Mock()
        process.get_identifier.return_value = "321"
        launcher.spawnv.return_value = process
        identity = TerminalProcess(321, 321, 321, "start")

        with (
            patch("termia.file_transfer.GLib.find_program_in_path", return_value="/usr/bin/setsid"),
            patch("termia.file_transfer.Gio.SubprocessLauncher.new", return_value=launcher),
            patch("termia.file_transfer.capture_terminal_process", return_value=identity),
        ):
            command = ["sshpass", "-d", "3", "/usr/bin/scp", "source", "target"]
            controller.run_command(command, "synthetic", state, Mock())

        reader, target = launcher.take_fd.call_args.args
        with os.fdopen(reader, "rb") as stream:
            self.assertEqual(stream.read(), b"synthetic\n")
        self.assertEqual(target, 3)
        launcher.unsetenv.assert_any_call("SSHPASS")
        launcher.setenv.assert_not_called()
        launcher.spawnv.assert_called_once_with(["/usr/bin/setsid", "--wait", *command])
        launcher.close.assert_called_once()
        self.assertIs(state["process"], process)
        self.assertEqual(state["process_identity"], identity)
        process.get_stderr_pipe.return_value.read_bytes_async.assert_called_once()

    def test_passwordless_prepare_disables_interactive_subprocess_input(self) -> None:
        controller, _parent, _toast = self.build_controller()
        state = self.build_state(phase="prepare")
        launcher = Mock()
        process = Mock()
        process.get_identifier.return_value = "321"
        launcher.spawnv.return_value = process
        identity = TerminalProcess(321, 321, 321, "start")

        with (
            patch("termia.file_transfer.GLib.find_program_in_path", return_value="/usr/bin/setsid"),
            patch("termia.file_transfer.Gio.SubprocessLauncher.new", return_value=launcher) as new_launcher,
            patch("termia.file_transfer.capture_terminal_process", return_value=identity),
        ):
            controller.run_command(
                ["/usr/bin/ssh", "host", "test -d /tmp"],
                "",
                state,
                Mock(),
                disable_askpass=True,
            )

        flags = new_launcher.call_args.args[0]
        self.assertEqual(flags, Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_PIPE)
        launcher.set_stdin_file_path.assert_called_once_with(os.devnull)
        launcher.unsetenv.assert_any_call("SSH_ASKPASS")
        launcher.unsetenv.assert_any_call("DISPLAY")
        launcher.unsetenv.assert_any_call("SSHPASS")
        launcher.take_fd.assert_not_called()

    def test_cancel_requests_bounded_process_tree_termination_once(self) -> None:
        controller, _parent, toast = self.build_controller()
        identity = TerminalProcess(321, 321, 321, "start")
        state = self.build_state(process=Mock(), process_identity=identity)

        with (
            patch.object(controller, "refresh_process_identity", return_value=identity),
            patch("termia.file_transfer.snapshot_terminal_process", return_value=identity),
            patch("termia.file_transfer.signal_terminal_process", return_value=True) as terminate,
            patch("termia.file_transfer.GLib.timeout_add", return_value=77) as timeout_add,
        ):
            controller.cancel_transfer(state)
            controller.cancel_transfer(state)

        self.assertTrue(state["cancellable"].is_cancelled())
        self.assertTrue(state["cancelled"])
        self.assertTrue(state["completed"])
        terminate.assert_called_once_with(identity, signal.SIGTERM)
        timeout_add.assert_called_once_with(500, controller.force_process_termination, state, identity)
        toast.set_label.assert_called_once_with("send_files_to_server_cancelled")
        toast.set_error.assert_not_called()

    def test_force_termination_kills_only_a_still_active_captured_session(self) -> None:
        controller, _parent, _toast = self.build_controller()
        identity = TerminalProcess(321, 321, 321, "start")
        state = self.build_state(force_termination_id=77)

        with (
            patch.object(controller, "refresh_process_identity", return_value=identity),
            patch("termia.file_transfer.terminal_process_is_active", return_value=True),
            patch("termia.file_transfer.signal_terminal_process", return_value=True) as terminate,
        ):
            result = controller.force_process_termination(state, identity)

        self.assertEqual(result, GLib.SOURCE_REMOVE)
        self.assertIsNone(state["force_termination_id"])
        terminate.assert_called_once_with(identity, signal.SIGKILL)

    def test_window_close_cancels_transfer_and_destroys_dialog(self) -> None:
        controller, _parent, _toast = self.build_controller()
        dialog = Mock()
        state = self.build_state(dialog=dialog)
        controller.cancel_transfer = Mock()

        controller.on_dialog_response(dialog, Gtk.ResponseType.DELETE_EVENT, state)

        controller.cancel_transfer.assert_called_once_with(state)
        dialog.destroy.assert_called_once_with()

    def test_registered_owner_can_cancel_the_active_transfer(self) -> None:
        controller, _parent, _toast = self.build_controller()
        state = self.build_state()
        controller.active_state = state
        controller.cancel_transfer = Mock()

        controller.cancel_active_transfer()

        controller.cancel_transfer.assert_called_once_with(state)

    def test_owner_close_destroys_pending_destination_dialog(self) -> None:
        inactive = Mock()
        controller = FileTransferController(
            Mock(),
            lambda key: key,
            Mock(),
            Mock(),
            Mock(),
            on_inactive=inactive,
            ui=Mock(),
        )
        dialog = Mock()
        controller.pending_destination_dialog = dialog

        controller.cancel_active_transfer(close_dialog=True)

        dialog.destroy.assert_called_once_with()
        self.assertIsNone(controller.pending_destination_dialog)
        inactive.assert_called_once_with(controller)

    def test_owner_close_destroys_pending_fingerprint_dialog(self) -> None:
        controller, _parent, _toast = self.build_controller()
        dialog = Mock()
        controller.pending_fingerprint_dialog = dialog

        controller.cancel_active_transfer(close_dialog=True)

        dialog.destroy.assert_called_once_with()
        self.assertIsNone(controller.pending_fingerprint_dialog)

    def test_owner_close_cancels_and_destroys_transfer_dialog_once(self) -> None:
        controller, _parent, _toast = self.build_controller()
        dialog = Mock()
        state = self.build_state(dialog=dialog)
        controller.active_state = state

        controller.cancel_active_transfer(close_dialog=True)
        controller.destroy_transfer_dialog(state)

        self.assertTrue(state["completed"])
        self.assertTrue(state["dialog_destroyed"])
        dialog.destroy.assert_called_once_with()

    def test_late_success_callback_does_not_continue_after_cancellation(self) -> None:
        controller, _parent, _toast = self.build_controller()
        process = Mock()
        process.wait_finish.return_value = True
        state = self.build_state(process=process, completed=True, cancelled=True)
        on_success = Mock()

        controller.on_command_finished(process, Mock(), state, on_success)

        on_success.assert_not_called()
        self.assertIsNone(state["process"])

    def test_shutdown_cleanup_state_tracks_captured_scp_process_until_exit(self) -> None:
        controller, _parent, _toast = self.build_controller()
        identity = TerminalProcess(321, 321, 321, "start")
        controller.shutdown_processes.add(identity)

        with patch(
            "termia.file_transfer.terminal_process_is_active",
            side_effect=[True, False],
        ):
            self.assertEqual(controller.shutdown_cleanup_state(), "pending")
            self.assertEqual(controller.shutdown_cleanup_state(), "stopped")

        self.assertEqual(controller.shutdown_processes, set())

    def test_owner_cancel_tracks_refreshed_scp_identity_until_children_exit(self) -> None:
        controller, _parent, _toast = self.build_controller()
        initial = TerminalProcess(321, None, None, "leader")
        snapshot = TerminalProcess(
            321, 321, 321, "leader", (SessionProcessIdentity(322, 322, "child"),)
        )
        state = self.build_state(process=Mock(spec=Gio.Subprocess), process_identity=initial)
        controller.active_state = state

        with (
            patch("termia.file_transfer.capture_terminal_process", return_value=snapshot),
            patch("termia.file_transfer.signal_terminal_process", return_value=True),
            patch("termia.file_transfer.GLib.timeout_add", return_value=77),
        ):
            controller.cancel_active_transfer(close_dialog=True)

        self.assertIs(state["process_identity"], snapshot)
        self.assertEqual(controller.shutdown_processes, {snapshot})
        live = {322: "child"}
        with (
            patch("termia.terminal_processes.process_start_time", side_effect=live.get),
            patch("termia.terminal_processes.os.getpgid", return_value=322),
            patch("termia.terminal_processes.os.getsid", return_value=321),
        ):
            self.assertEqual(controller.shutdown_cleanup_state(), "pending")
            live.clear()
            self.assertEqual(controller.shutdown_cleanup_state(), "stopped")

    def test_refresh_preserves_verified_scp_snapshot(self) -> None:
        snapshot = TerminalProcess(
            321, 321, 321, "leader", (SessionProcessIdentity(322, 322, "child"),)
        )
        with patch("termia.file_transfer.capture_terminal_process") as capture:
            self.assertIs(FileTransferController.refresh_process_identity(snapshot), snapshot)
        capture.assert_not_called()

    def test_owner_cancel_reports_failed_cleanup_without_process_identity(self) -> None:
        controller, _parent, _toast = self.build_controller()
        process = Mock(spec=Gio.Subprocess)
        process.get_identifier.return_value = None
        controller.active_state = self.build_state(process=process)

        controller.cancel_active_transfer(close_dialog=True)

        process.force_exit.assert_called_once_with()
        self.assertEqual(controller.shutdown_cleanup_state(), "failed")

    def test_known_host_callback_cannot_start_transfer_after_owner_shutdown(self) -> None:
        controller, _parent, _toast = self.build_controller()
        controller.cancel_active_transfer()
        controller.show_transfer_dialog = Mock()

        controller._start_upload_after_known_host_check(
            Server(id="server-1", name="Web", host="example.test", user="admin"),
            [Path("report.txt")],
            DESTINATION,
            "/usr/bin/ssh",
            "/usr/bin/scp",
            True,
        )

        controller.show_transfer_dialog.assert_not_called()

    def test_failed_and_successful_outcomes_use_distinct_notifications(self) -> None:
        controller, _parent, toast = self.build_controller()
        failed_state = self.build_state()
        successful_state = self.build_state()

        controller.finish_dialog(failed_state, "failed", outcome="failed")
        controller.finish_dialog(successful_state, "finished", outcome="success")

        toast.set_error.assert_called_once_with("failed")
        toast.set_success.assert_called_once_with("finished")
        failed_state["progress"].set_fraction.assert_called_once_with(0.0)
        successful_state["progress"].set_fraction.assert_called_once_with(1.0)

    def test_failure_message_identifies_prepare_and_copy_phases(self) -> None:
        controller, _parent, _toast = self.build_controller()

        self.assertEqual(
            controller.failure_message(self.build_state(phase="prepare")),
            "send_files_to_server_prepare_failed",
        )
        self.assertEqual(
            controller.failure_message(self.build_state(phase="copy")),
            "send_files_to_server_copy_failed",
        )
