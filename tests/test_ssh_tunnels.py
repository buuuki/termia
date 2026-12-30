# SPDX-License-Identifier: GPL-3.0-or-later
import os
import secrets
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, mock_open, patch

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from termia.models import Server
from termia.ssh_tunnel_window import SshTunnelWindow
from termia.ssh_tunnels import SshTunnels, TunnelAskpass, TunnelError, forwarding_host


@unittest.skipUnless(Gtk.init_check(), "GTK display unavailable")
class SshTunnelWindowTests(unittest.TestCase):
    def test_requires_a_choice_after_searching_for_multiple_matches(self):
        servers = [
            Server("alpha", "Shared Alpha", "alpha.invalid", "alice", 22, "prod"),
            Server("beta", "Shared Beta", "beta.invalid", "bob", 2222, "stage"),
        ]
        dialog = SshTunnelWindow(
            None, lambda: servers, lambda: True, str,
            group_labels=lambda: {"prod": "Infrastructure / Production", "stage": "Infrastructure / Staging"},
        )
        self.addCleanup(dialog.shutdown)
        dialog.show("beta")
        self.assertEqual(dialog.selected_server_id(), "beta")

        dialog.connection_search.set_text("no-such-fixture")
        self.assertIsNone(dialog.connection_list.get_row_at_index(0))
        self.assertFalse(dialog.start_button.get_sensitive())
        dialog.connection_search.set_text("shared")
        self.assertIsNotNone(dialog.connection_list.get_row_at_index(1))
        self.assertIsNone(dialog.connection_list.get_row_at_index(2))
        self.assertIsNone(dialog.selected_server_id())
        self.assertFalse(dialog.start_button.get_sensitive())

        dialog.connection_list.select_row(dialog.connection_list.get_row_at_index(1))
        dialog.show()
        self.assertEqual(dialog.selected_server_id(), "beta")
        self.assertTrue(dialog.start_button.get_sensitive())
        dialog.connection_search.set_text("shared infrastructure")
        self.assertEqual(dialog.selected_server_id(), "beta")

        dialog.connection_search.set_text("2222 STAGING")
        self.assertEqual(dialog.selected_server_id(), "beta")
        row = dialog.connection_list.get_selected_row()
        self.assertIn("bob@beta.invalid:2222", row.get_child().get_last_child().get_label())
        self.assertIn("Infrastructure / Staging", row.get_child().get_last_child().get_label())

        dialog.connection_search.set_text("alice alpha.invalid")
        self.assertEqual(dialog.selected_server_id(), "alpha")

        dialog.show("beta")
        self.assertEqual(dialog.connection_search.get_text(), "")
        self.assertEqual(dialog.selected_server_id(), "beta")

    def test_selected_id_is_resolved_when_starting_and_unavailable_blocks_start(self):
        servers = [Server("first", "First", "first.invalid", "tester")]
        available = Mock(return_value=True)
        dialog = SshTunnelWindow(None, lambda: servers, available, str)
        self.addCleanup(dialog.shutdown)
        dialog.show()
        self.assertEqual(dialog.selected_server_id(), "first")
        with patch.object(dialog.service, "start") as start:
            dialog.start_tunnel(dialog.start_button)
            start.assert_called_once_with(servers[0], 8080, "127.0.0.1", 80)
            available.return_value = False
            dialog.update_start_button()
            self.assertFalse(dialog.start_button.get_sensitive())
            dialog.start_tunnel(dialog.start_button)
            start.assert_called_once()



class SshTunnelTests(unittest.TestCase):
    def setUp(self):
        self.service = SshTunnels()
        self.server = Server("test", "Test server", "example.invalid", "tester")

    def start_fixture(self, script):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        helper = Path(directory.name) / "ssh"
        helper.write_text(f"#!{sys.executable}\n{script}", encoding="utf-8")
        helper.chmod(0o700)
        with patch("termia.ssh_tunnels.GLib.find_program_in_path", return_value=str(helper)):
            self.service.start(self.server, 8080, "::1", 80)
        self.addCleanup(self.stop_fixture)
        return self.service.tunnels[0]

    def start_password_fixture(self, script):
        self.server.password = secrets.token_hex(16)
        return self.start_fixture(f"expected = {self.server.password!r}\n" + script)

    def stop_fixture(self):
        self.service.shutdown()
        self.wait_until(lambda: self.service.shutdown_cleanup_state() == "stopped")

    def wait_until(self, predicate):
        if predicate():
            return
        loop = GLib.MainLoop()

        def check():
            if predicate():
                loop.quit()
            return GLib.SOURCE_CONTINUE

        def timeout():
            loop.quit()
            return GLib.SOURCE_CONTINUE

        sources = (GLib.timeout_add(10, check), GLib.timeout_add_seconds(5, timeout))
        try:
            loop.run()
        finally:
            for source in sources:
                GLib.source_remove(source)
        self.assertTrue(predicate(), "Tunnel did not reach the expected state")

    def test_validates_destination_and_ports(self):
        self.assertEqual(forwarding_host(" [2001:0db8::1] "), "[2001:db8::1]")
        self.assertEqual(forwarding_host("internal.example"), "internal.example")
        for value in ("localhost:80", "*", "2001:db8::1%eth0"):
            with self.subTest(value=value), self.assertRaisesRegex(TunnelError, "tunnel_invalid_host"):
                forwarding_host(value)
        with self.assertRaisesRegex(TunnelError, "tunnel_invalid_port"):
            self.service.start(self.server, 0, "127.0.0.1", 80)

    def test_reports_readiness_and_stops_the_process(self):
        self.server.command_on_start = "SYNTHETIC_START_COMMAND"
        tunnel = self.start_fixture(
            "import signal, sys\n"
            "args = sys.argv[1:]\n"
            "assert args[args.index('-L') + 1] == '127.0.0.1:8080:[::1]:80'\n"
            "assert args[-2:] == ['--', 'tester@example.invalid']\n"
            "assert '-N' in args and '-T' in args\n"
            "assert 'StrictHostKeyChecking=yes' in args and 'ExitOnForwardFailure=yes' in args\n"
            "assert 'BatchMode=yes' in args and 'SYNTHETIC_START_COMMAND' not in ' '.join(args)\n"
            "print('TERMIA_LOCAL_FORWARD_READY', flush=True)\n"
            "signal.pause()\n"
        )
        self.wait_until(lambda: tunnel.status == "tunnel_active" or tunnel.process is None)
        self.assertEqual(tunnel.status, "tunnel_active", tunnel.detail)
        with self.assertRaisesRegex(TunnelError, "tunnel_port_in_use"):
            self.service.start(self.server, 8080, "127.0.0.1", 80)
        self.service.stop(tunnel)
        self.wait_until(lambda: tunnel.process is None)
        self.assertEqual(tunnel.status, "tunnel_stopped")
        self.service.remove(tunnel)
        self.assertEqual(self.service.tunnels, [])

    def test_captures_error_and_cleans_up_password_helper(self):
        tunnel = self.start_password_fixture(
            "import subprocess, os, sys\n"
            "helper = os.environ['SSH_ASKPASS']\n"
            "assert 'TERMIA_TUNNEL_PASSWORD' not in os.environ\n"
            "assert all(expected not in value for value in os.environ.values())\n"
            "assert all(expected not in arg for arg in sys.argv)\n"
            "assert os.environ['SSH_ASKPASS_REQUIRE'] == 'force'\n"
            "assert subprocess.check_output([helper, 'Password: ']) == expected.encode() + b'\\n'\n"
            "print('Synthetic SSH failure', file=sys.stderr)\n"
            "raise SystemExit(255)\n"
        )
        helper_directory = tunnel.askpass.helper.parent
        self.wait_until(lambda: tunnel.process is None)
        self.assertEqual(tunnel.status, "tunnel_failed")
        self.assertEqual(tunnel.detail.strip(), b"Synthetic SSH failure")
        self.assertIsNone(tunnel.askpass)
        self.assertFalse(helper_directory.exists())

    def test_only_the_tunnel_child_can_request_the_password_once(self):
        tunnel = self.start_password_fixture(
            "import os, signal, subprocess, sys\n"
            "request = [os.environ['SSH_ASKPASS'], 'Password: ']\n"
            # The right helper, but launched by an unrelated parent.
            "wrapper = 'import subprocess, sys; sys.exit(subprocess.call(sys.argv[1:]))'\n"
            "other = subprocess.run([sys.executable, '-c', wrapper, *request], capture_output=True)\n"
            "assert other.returncode == 1 and not other.stdout\n"
            "assert subprocess.check_output(request) == expected.encode() + b'\\n'\n"
            "again = subprocess.run(request, capture_output=True)\n"
            "assert again.returncode == 1 and not again.stdout\n"
            "print('TERMIA_LOCAL_FORWARD_READY', flush=True)\n"
            "signal.pause()\n"
        )
        self.wait_until(lambda: tunnel.status == "tunnel_active" or tunnel.process is None)
        self.assertEqual(tunnel.status, "tunnel_active", tunnel.detail)
        self.assertIsNone(tunnel.askpass)

    def test_unverified_peers_never_receive_or_consume_the_password(self):
        helper = TunnelAskpass(secrets.token_hex(16))
        self.addCleanup(helper.close)
        process = Mock()
        command = b"/usr/bin/python3\0-I\0" + os.fsencode(helper.helper) + b"\0Password: \0"
        for case in ("unbound", "exited", "unknown", "different-user", "wrong-command",
                     "unreadable", "malformed"):
            with self.subTest(case=case):
                process.get_identifier.return_value = None if case == "exited" else "101"
                helper.process = None if case == "unbound" else process
                connection = Mock()
                credentials = connection.get_socket.return_value.get_credentials.return_value
                credentials.get_unix_pid.return_value = 102
                credentials.get_unix_user.return_value = os.geteuid()
                opened = mock_open(read_data=command if case != "wrong-command" else b"other\0")
                stat = b"102 (askpass) S 101 101" if case != "malformed" else b"invalid"
                if case == "unknown":
                    credentials.get_unix_pid.side_effect = GLib.Error("unavailable")
                elif case == "different-user":
                    credentials.get_unix_user.return_value += 1
                elif case == "unreadable":
                    opened.side_effect = PermissionError
                with patch.object(Path, "open", opened), patch.object(Path, "read_bytes", return_value=stat):
                    helper.send_password(None, connection, None)
                connection.close.assert_called_once_with(None)
                connection.get_output_stream.assert_not_called()
                self.assertIsNotNone(helper.password)

    def test_removes_password_helper_when_tunnel_becomes_active(self):
        with TemporaryDirectory() as root:
            long_tmp = Path(root) / ("a" * 100)
            long_tmp.mkdir()
            with patch("tempfile.tempdir", str(long_tmp)):
                tunnel = self.start_password_fixture(
                    "import os, signal, subprocess\n"
                    "helper = os.environ['SSH_ASKPASS']\n"
                    "assert 'TERMIA_TUNNEL_PASSWORD' not in os.environ\n"
                    "assert subprocess.run([helper, 'Confirm host key'], capture_output=True).returncode == 1\n"
                    "assert subprocess.check_output([helper, 'Password: ']) == expected.encode() + b'\\n'\n"
                    "print('TERMIA_LOCAL_FORWARD_READY', flush=True)\n"
                    "signal.pause()\n"
                )
            helper_directory = tunnel.askpass.helper.parent
            self.wait_until(lambda: tunnel.status == "tunnel_active" or tunnel.process is None)
            self.assertEqual(tunnel.status, "tunnel_active", tunnel.detail)
            self.assertIsNotNone(tunnel.process)
            self.assertIsNone(tunnel.askpass)
            self.assertFalse(helper_directory.exists())

    def test_removes_unused_password_helper_when_startup_is_interrupted(self):
        def expire(tunnel):
            self.service.remove_timer(tunnel, "start_timer")
            self.service.on_start_timeout(tunnel)

        def shutdown(_tunnel):
            self.service.shutdown()

        for interrupt, status in (
            (self.service.stop, "tunnel_stopped"),
            (expire, "tunnel_timeout"),
            (shutdown, "tunnel_stopped"),
        ):
            with self.subTest(interrupt=interrupt.__name__):
                tunnel = self.start_password_fixture("import signal\nsignal.pause()\n")
                helper_directory = tunnel.askpass.helper.parent
                interrupt(tunnel)
                self.assertIsNone(tunnel.askpass)
                self.assertFalse(helper_directory.exists())
                self.wait_until(lambda tunnel=tunnel: tunnel.process is None)
                self.assertEqual(tunnel.status, status)
                self.service.remove(tunnel)
