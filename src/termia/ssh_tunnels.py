# SPDX-License-Identifier: GPL-3.0-or-later
"""Run loopback-only local forwards in managed OpenSSH processes."""
from __future__ import annotations

import ipaddress
import re
import signal
from dataclasses import dataclass
from os import devnull
from pathlib import Path
from tempfile import TemporaryDirectory

from gi.repository import Gio, GLib

from .models import Server
from .session_commands import build_ssh_command

READY = b"TERMIA_LOCAL_FORWARD_READY"


class TunnelError(Exception):
    """Translation key for a tunnel configuration or launch error."""


def forwarding_host(value: str) -> str:
    host = value.strip()
    bracketed = host.startswith("[") and host.endswith("]")
    if bracketed:
        host = host[1:-1]
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if bracketed or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9._-]{0,252}", host):
            raise TunnelError("tunnel_invalid_host") from None
        return host
    if isinstance(address, ipaddress.IPv6Address):
        if address.scope_id is not None:
            raise TunnelError("tunnel_invalid_host")
        return f"[{address}]"
    if bracketed:
        raise TunnelError("tunnel_invalid_host")
    return str(address)


@dataclass(eq=False)
class SshTunnel:
    connection_name: str
    local_port: int
    destination: str
    process: Gio.Subprocess | None
    askpass: TemporaryDirectory | None
    status: str = "tunnel_connecting"
    detail: bytes = b""
    ready_output: bytes = b""
    start_timer: int | None = None
    stop_timer: int | None = None
    exited: bool = False
    stderr_done: bool = False
    timed_out: bool = False


class SshTunnels:
    def __init__(self) -> None:
        self.tunnels: list[SshTunnel] = []
        self.changed = lambda: None

    def start(self, server: Server, local_port: int, host: str, port: int) -> None:
        destination = f"{forwarding_host(host)}:{port}"
        if not (1 <= local_port <= 65535 and 1 <= port <= 65535):
            raise TunnelError("tunnel_invalid_port")
        if any(tunnel.local_port == local_port and tunnel.process is not None for tunnel in self.tunnels):
            raise TunnelError("tunnel_port_in_use")
        ssh = GLib.find_program_in_path("ssh")
        if ssh is None:
            raise TunnelError("ssh_missing")

        command = build_ssh_command(server, ssh, include_startup_command=False)
        endpoint = command.pop()
        command.extend([
            "-F", devnull, "-N", "-T",
            "-o", "StrictHostKeyChecking=yes",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "PermitLocalCommand=yes",
            "-o", f"LocalCommand=echo {READY.decode('ascii')}",
            "-L", f"127.0.0.1:{local_port}:{destination}",
        ])
        launcher = Gio.SubprocessLauncher.new(
            Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE
        )
        launcher.set_stdin_file_path(devnull)
        askpass = None
        try:
            if server.password:
                askpass = TemporaryDirectory(prefix="termia-tunnel-")
                helper = Path(askpass.name) / "askpass"
                helper.write_text(
                    "#!/bin/sh\n"
                    'case "$1" in\n'
                    '    *assword*) printf "%s\\n" "$TERMIA_TUNNEL_PASSWORD" ;;\n'
                    '    *) exit 1 ;;\n'
                    'esac\n',
                    encoding="utf-8",
                )
                helper.chmod(0o700)
                launcher.setenv("SSH_ASKPASS", str(helper), True)
                launcher.setenv("SSH_ASKPASS_REQUIRE", "force", True)
                launcher.setenv("TERMIA_TUNNEL_PASSWORD", server.password, True)
                command.extend(["-o", "NumberOfPasswordPrompts=1"])
            else:
                command.extend(["-o", "BatchMode=yes"])
            process = launcher.spawnv([*command, "--", endpoint])
        except (GLib.Error, OSError) as exc:
            if askpass is not None:
                askpass.cleanup()
            raise TunnelError("tunnel_launch_failed") from exc

        tunnel = SshTunnel(server.name, local_port, destination, process, askpass)
        self.tunnels.append(tunnel)
        tunnel.start_timer = GLib.timeout_add_seconds(25, self.on_start_timeout, tunnel)
        self.read_output(process.get_stdout_pipe(), tunnel, stderr=False)
        self.read_output(process.get_stderr_pipe(), tunnel, stderr=True)
        process.wait_async(None, self.on_exit, tunnel)
        self.changed()

    def read_output(self, stream, tunnel: SshTunnel, *, stderr: bool) -> None:
        def read_ready(current, result) -> None:
            try:
                content = current.read_bytes_finish(result).get_data()
            except GLib.Error:
                content = b""
            if stderr:
                if content:
                    tunnel.detail = (tunnel.detail + content)[-4096:]
                else:
                    tunnel.stderr_done = True
                    self.finish_exit(tunnel)
                    return
            elif not content:
                return
            else:
                output = tunnel.ready_output + content
                if READY in output:
                    if tunnel.status == "tunnel_connecting":
                        self.remove_timer(tunnel, "start_timer")
                        tunnel.status = "tunnel_active"
                        self.changed()
                    return
                tunnel.ready_output = output[-len(READY):]
            self.read_output(current, tunnel, stderr=stderr)

        stream.read_bytes_async(1024, GLib.PRIORITY_DEFAULT, None, read_ready)

    @staticmethod
    def remove_timer(tunnel: SshTunnel, name: str) -> None:
        source = getattr(tunnel, name)
        if source is not None:
            GLib.source_remove(source)
            setattr(tunnel, name, None)

    def on_start_timeout(self, tunnel: SshTunnel) -> bool:
        tunnel.start_timer = None
        tunnel.timed_out = True
        self.stop(tunnel)
        return GLib.SOURCE_REMOVE

    def stop(self, tunnel: SshTunnel) -> None:
        if tunnel.process is None or tunnel.exited or tunnel.status == "tunnel_stopping":
            return
        self.remove_timer(tunnel, "start_timer")
        tunnel.status = "tunnel_stopping"
        tunnel.process.send_signal(signal.SIGTERM)
        tunnel.stop_timer = GLib.timeout_add(500, self.force_stop, tunnel)
        self.changed()

    @staticmethod
    def force_stop(tunnel: SshTunnel) -> bool:
        tunnel.stop_timer = None
        if tunnel.process is not None and not tunnel.exited:
            tunnel.process.force_exit()
        return GLib.SOURCE_REMOVE

    def on_exit(self, process: Gio.Subprocess, result: Gio.AsyncResult, tunnel: SshTunnel) -> None:
        process.wait_finish(result)
        tunnel.exited = True
        self.remove_timer(tunnel, "start_timer")
        self.remove_timer(tunnel, "stop_timer")
        if tunnel.askpass is not None:
            tunnel.askpass.cleanup()
            tunnel.askpass = None
        self.finish_exit(tunnel)

    def finish_exit(self, tunnel: SshTunnel) -> None:
        if not tunnel.exited or not tunnel.stderr_done or tunnel.process is None:
            return
        tunnel.process = None
        if tunnel.timed_out:
            tunnel.status = "tunnel_timeout"
        elif tunnel.status == "tunnel_stopping":
            tunnel.status = "tunnel_stopped"
            tunnel.detail = b""
        else:
            tunnel.status = "tunnel_failed"
        self.changed()

    def remove(self, tunnel: SshTunnel) -> None:
        if tunnel.process is None:
            self.tunnels.remove(tunnel)
            self.changed()

    def shutdown(self) -> None:
        for tunnel in self.tunnels:
            self.stop(tunnel)

    def shutdown_cleanup_state(self) -> str:
        return "pending" if any(tunnel.process is not None for tunnel in self.tunnels) else "stopped"
