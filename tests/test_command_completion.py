import unittest
from unittest.mock import patch

from gi.repository import GLib

from termia.command_completion import CommandCompletionChannel


class CommandCompletionChannelTests(unittest.TestCase):
    def test_requires_a_command_start_before_reporting_each_result(self) -> None:
        statuses: list[int] = []
        with (
            patch("termia.command_completion.socket.socket") as make_socket,
            patch("termia.command_completion.GLib.io_add_watch", return_value=0),
        ):
            channel = CommandCompletionChannel(statuses.append)
        self.addCleanup(channel.close)
        receiver = make_socket.return_value

        for event, expected in (
            (b"0", []),
            (b"start", []),
            (b"0", [0]),
            (b"1", [0]),
            (b"start", [0]),
            (b"256", [0]),
            (b"1", [0, 1]),
        ):
            with self.subTest(event=event, expected=expected):
                receiver.recv.return_value = event
                self.assertTrue(channel.read_event(None, GLib.IO_IN))
                self.assertEqual(statuses, expected)
