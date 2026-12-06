# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import socket
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from gi.repository import GLib

COMMAND_COMPLETION_SOCKET = "TERMIA_COMMAND_COMPLETION_SOCKET"

SEND_COMMAND_EVENT = """\
import socket
import sys

try:
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK) as channel:
        channel.sendto(sys.argv[2].encode('ascii'), sys.argv[1])
except OSError:
    pass
"""


class CommandCompletionChannel:
    """Receive command markers for one local shell over a private socket."""

    def __init__(self, on_finished: Callable[[int], object]) -> None:
        self.on_finished = on_finished
        self.started = False
        self.source_id = 0
        self.directory = None
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)
        try:
            self.directory = TemporaryDirectory(prefix="termia-ready-")
            self.path = str(Path(self.directory.name) / "shell.sock")
            self.socket.bind(self.path)
            self.source_id = GLib.io_add_watch(
                self.socket.fileno(), GLib.PRIORITY_DEFAULT,
                GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, self.read_event,
            )
        except Exception:
            self.close()
            raise

    def read_event(self, _fd, condition) -> bool:
        if condition & GLib.IO_IN:
            try:
                event = self.socket.recv(8)
            except BlockingIOError:
                return GLib.SOURCE_CONTINUE
            except OSError:
                event = None
            if event is not None:
                if event == b"start":
                    self.started = True
                elif self.started and len(event) <= 3 and event.isdigit() and (status := int(event)) <= 255:
                    self.started = False
                    self.on_finished(status)
                return GLib.SOURCE_CONTINUE

        self.source_id = 0
        self.close()
        return GLib.SOURCE_REMOVE

    def close(self) -> None:
        if self.source_id:
            GLib.source_remove(self.source_id)
            self.source_id = 0
        self.socket.close()
        if self.directory is not None:
            self.directory.cleanup()
            self.directory = None
