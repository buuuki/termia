# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from termia.choice_widgets import choice_id
from termia.models import Server
from termia.ssh_tunnel_window import SshTunnelWindow
from termia.ssh_tunnels import SshTunnels, TunnelError, forwarding_host


@unittest.skipUnless(Gtk.init_check(), "GTK display unavailable")
class SshTunnelWindowTests(unittest.TestCase):
    def test_requires_a_choice_after_searching_for_multiple_matches(self):
        servers = [
            Server("alpha", "Shared Alpha", "alpha.invalid", "alice"),
            Server("beta", "Shared Beta", "beta.invalid", "bob"),
        ]
        dialog = SshTunnelWindow(None, lambda: servers, lambda: True, str)
        self.addCleanup(dialog.shutdown)
        dialog.show("beta")
        self.assertEqual(choice_id(dialog.connection), "beta")

        dialog.connection_search.set_text("no-such-fixture")
        self.assertFalse(dialog.start_button.get_sensitive())
        dialog.connection_search.set_text("shared")
        self.assertEqual(dialog.connection.get_model().get_n_items(), 3)
        self.assertEqual(dialog.connection.get_selected_item().get_string(), "select_server")
        self.assertFalse(choice_id(dialog.connection))
        self.assertFalse(dialog.start_button.get_sensitive())

        dialog.connection.set_selected(2)
        dialog.show()
        self.assertEqual(choice_id(dialog.connection), "beta")
        self.assertTrue(dialog.start_button.get_sensitive())
        dialog.connection_search.set_text("alice alpha.invalid")
        self.assertEqual(choice_id(dialog.connection), "alpha")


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
        self.server.password = "synthetic-password"
        tunnel = self.start_fixture(
            "import subprocess, os, sys\n"
            "helper = os.environ['SSH_ASKPASS']\n"
            "assert 'TERMIA_TUNNEL_PASSWORD' not in os.environ\n"
            "assert all('synthetic-password' not in value for value in os.environ.values())\n"
            "assert all('synthetic-password' not in arg for arg in sys.argv)\n"
            "assert os.environ['SSH_ASKPASS_REQUIRE'] == 'force'\n"
            "assert subprocess.check_output([helper, 'Password: ']) == b'synthetic-password\\n'\n"
            "print('Synthetic SSH failure', file=sys.stderr)\n"
            "raise SystemExit(255)\n"
        )
        helper_directory = tunnel.askpass.helper.parent
        self.wait_until(lambda: tunnel.process is None)
        self.assertEqual(tunnel.status, "tunnel_failed")
        self.assertEqual(tunnel.detail.strip(), b"Synthetic SSH failure")
        self.assertIsNone(tunnel.askpass)
        self.assertFalse(helper_directory.exists())

    def test_removes_password_helper_when_tunnel_becomes_active(self):
        self.server.password = "synthetic-password"
        with TemporaryDirectory() as root:
            long_tmp = Path(root) / ("a" * 100)
            long_tmp.mkdir()
            with patch("tempfile.tempdir", str(long_tmp)):
                tunnel = self.start_fixture(
                    "import os, signal, subprocess\n"
                    "helper = os.environ['SSH_ASKPASS']\n"
                    "assert 'TERMIA_TUNNEL_PASSWORD' not in os.environ\n"
                    "assert subprocess.run([helper, 'Confirm host key'], capture_output=True).returncode == 1\n"
                    "assert subprocess.check_output([helper, 'Password: ']) == b'synthetic-password\\n'\n"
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
        self.server.password = "synthetic-password"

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
                tunnel = self.start_fixture("import signal\nsignal.pause()\n")
                helper_directory = tunnel.askpass.helper.parent
                interrupt(tunnel)
                self.assertIsNone(tunnel.askpass)
                self.assertFalse(helper_directory.exists())
                self.wait_until(lambda tunnel=tunnel: tunnel.process is None)
                self.assertEqual(tunnel.status, status)
                self.service.remove(tunnel)
