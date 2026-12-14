import shlex
import unittest
from pathlib import Path

from termia.models import Server
from termia.session_commands import InvalidSshEndpoint, build_ssh_command


class SessionCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = Server(
            id="server-1",
            name="Web",
            host="example.test",
            user="admin",
            port=2200,
            public_key="~/.ssh/id_ed25519",
        )

    def test_builds_ssh_command_with_identity_file(self) -> None:
        command = build_ssh_command(self.server, "/usr/bin/ssh")

        self.assertEqual(
            command,
            [
                "/usr/bin/ssh",
                "-p",
                "2200",
                "-i",
                str(Path("~/.ssh/id_ed25519").expanduser()),
                "--",
                "admin@example.test",
            ],
        )

    def test_admits_aliases_ipv6_and_qualified_logins(self) -> None:
        self.server.user = "admin@example.test"
        for saved, expected in (("local_alias", "local_alias"), ("[2001:db8::1]", "2001:db8::1"),
                                ("fe80::1%eth0", "fe80::1%eth0")):
            with self.subTest(host=saved):
                self.server.host = saved
                self.assertEqual(build_ssh_command(self.server, "/usr/bin/ssh")[-2:],
                                 ["--", f"{self.server.user}@{expected}"])

    def test_rejects_malformed_saved_endpoints(self) -> None:
        for host, user, port in [
            ("-alias", "admin", 22), ("two names", "admin", 22),
            ("[alias]", "admin", 22), ("example.test", "", 22),
            ("example.test", "-admin", 22), ("example.test", "admin", 0),
            ("example.test", "admin", True),
        ]:
            with self.subTest(host=host, user=user, port=port):
                self.server.host, self.server.user, self.server.port = host, user, port
                with self.assertRaises(InvalidSshEndpoint):
                    build_ssh_command(self.server, "/usr/bin/ssh")

    def test_wraps_ssh_command_with_sshpass_as_argv(self) -> None:
        command = build_ssh_command(self.server, "/usr/bin/ssh", sshpass_path="/usr/bin/sshpass")

        self.assertEqual(command[:3], ["/usr/bin/sshpass", "-d", "3"])
        self.assertEqual(command[-1], "admin@example.test")

    def test_runs_saved_startup_command_after_auth_and_keeps_interactive_shell(self) -> None:
        self.server.command_on_start = "cd /srv/app && ./start.sh"

        command = build_ssh_command(self.server, "/usr/bin/ssh")

        self.assertIn("-t", command)
        self.assertEqual(command[-2], "admin@example.test")
        remote_argv = shlex.split(command[-1])
        self.assertEqual(remote_argv[:2], ["sh", "-c"])
        login_argv = shlex.split(remote_argv[2])
        self.assertEqual(login_argv[0], "remote_shell=${SHELL:-/bin/sh};")
        self.assertEqual(login_argv[1:3], ["export", "SHELL=$remote_shell;"])
        self.assertEqual(login_argv[3:8], ["exec", "$remote_shell", "-l", "-i", "-c"])
        self.assertEqual(login_argv[-1], 'cd /srv/app && ./start.sh\nexec "$SHELL" -i')

    def test_startup_command_is_not_in_connection_banner_command(self) -> None:
        self.server.command_on_start = "printf 'private startup text'"

        command = build_ssh_command(self.server, "/usr/bin/ssh", include_startup_command=False)

        self.assertNotIn("-t", command)
        self.assertEqual(command[-1], "admin@example.test")
        self.assertNotIn("private startup text", " ".join(command))
