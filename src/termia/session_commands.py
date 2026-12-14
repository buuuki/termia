# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import ipaddress
import re
import shlex
from pathlib import Path

from .models import Server

SSHPASS_FD = 3


def with_sshpass(path: str, command: list[str]) -> list[str]:
    return [path, "-d", str(SSHPASS_FD), *command]


class InvalidSshEndpoint(ValueError):
    """The saved host, login or port cannot be used as an OpenSSH destination."""


def validated_ssh_host(host: str, user: str, port: int) -> str:
    """Validate a saved endpoint and return its host without IPv6 brackets."""
    if type(port) is not int or not 1 <= port <= 65535:
        raise InvalidSshEndpoint("Invalid SSH port")
    if not isinstance(user, str) or not re.fullmatch(r"[\w][\w.@-]*\$?", user):
        raise InvalidSshEndpoint("Invalid SSH user")
    if not isinstance(host, str):
        raise InvalidSshEndpoint("Invalid SSH host")
    bracketed = host.startswith("[") and host.endswith("]")
    candidate = host[1:-1] if bracketed else host
    if ":" in candidate:
        address, marker, zone = candidate.partition("%")
        if marker and not re.fullmatch(r"[A-Za-z0-9_.-]+", zone):
            raise InvalidSshEndpoint("Invalid IPv6 scope")
        try:
            ipaddress.IPv6Address(address)
        except ValueError:
            raise InvalidSshEndpoint("Invalid IPv6 address") from None
        return candidate
    if bracketed or not re.fullmatch(r"[\w][\w.-]{0,252}", candidate):
        raise InvalidSshEndpoint("Invalid SSH host")
    return candidate


def build_ssh_command(
    server: Server,
    ssh_path: str,
    *,
    sshpass_path: str | None = None,
    include_startup_command: bool = True,
) -> list[str]:
    host = validated_ssh_host(server.host, server.user, server.port)
    command = [ssh_path, "-p", str(server.port)]
    if server.public_key:
        command.extend(["-i", str(Path(server.public_key).expanduser())])
    startup_command = server.command_on_start.strip() if include_startup_command else ""
    if startup_command:
        command.append("-t")
    command.extend(["--", f"{server.user}@{host}"])
    if startup_command:
        command.append(build_ssh_startup_command(startup_command))
    if sshpass_path is not None:
        command = with_sshpass(sshpass_path, command)
    return command


def build_ssh_startup_command(command: str) -> str:
    """Run a saved command in the remote login shell, then keep a shell open."""
    startup_script = f'{command.strip()}\nexec "$SHELL" -i'
    login_shell_command = (
        'remote_shell="${SHELL:-/bin/sh}"; '
        'export SHELL="$remote_shell"; '
        f'exec "$remote_shell" -l -i -c {shlex.quote(startup_script)}'
    )
    return f"sh -c {shlex.quote(login_shell_command)}"
