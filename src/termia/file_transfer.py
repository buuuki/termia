# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import logging
import os
import shlex
import signal
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

import gi

gi.require_version("Gio", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from .debug import log_event
from .dialog_window import DialogWindow
from .known_hosts import ScannedHostKey, append_scanned_host_keys, scan_host_key_async
from .models import Server
from .session_commands import (
    SSHPASS_FD,
    InvalidSshEndpoint,
    validated_ssh_host,
    with_sshpass,
)
from .terminal_processes import (
    TerminalProcess,
    capture_terminal_process,
    signal_terminal_process,
    snapshot_terminal_process,
    sshpass_pipe,
    terminal_process_is_active,
)

logger = logging.getLogger(__name__)

DESTINATION = "/tmp/.termia"
SCP_OUTPUT_CHUNK_BYTES = 8192
SCP_STDERR_TAIL_BYTES = 8192
_SCP_AUTH_FAILURE_MARKERS = (
    b"permission denied (",
    b"authentication that can continue",
    b"no supported authentication methods available",
)


@dataclass
class ScpDiagnostics:
    tail: bytes = b""
    authentication_failed: bool = False

    def append(self, chunk: bytes) -> None:
        output = self.tail + chunk
        if not self.authentication_failed:
            lowered = output.lower()
            self.authentication_failed = any(marker in lowered for marker in _SCP_AUTH_FAILURE_MARKERS)
        self.tail = output[-SCP_STDERR_TAIL_BYTES:]


def normalize_remote_destination(value: str) -> str:
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError("destination contains control characters")
    destination = value.strip()
    if not destination or not destination.startswith("/"):
        raise ValueError("destination must be an absolute path")
    if ".." in destination.split("/"):
        raise ValueError("destination contains a parent traversal segment")
    return destination.rstrip("/") or "/"


def format_scp_remote_path(destination: str) -> str:
    return f"{destination.rstrip('/')}/" if destination != "/" else "/"


def build_scp_commands(
    server: Server,
    local_paths: list[Path],
    ssh_path: str,
    scp_path: str,
    *,
    sshpass_path: str | None = None,
    destination: str = DESTINATION,
) -> tuple[list[str], list[str]]:
    destination = normalize_remote_destination(destination)
    host = validated_ssh_host(server.host, server.user, server.port)
    ssh_target = f"{server.user}@{host}"
    scp_host = f"[{host}]" if ":" in host else host
    ssh_command = [ssh_path, "-p", str(server.port)]
    scp_command = [scp_path, "-P", str(server.port)]
    if server.public_key:
        identity_file = str(Path(server.public_key).expanduser())
        ssh_command.extend(["-i", identity_file])
        scp_command.extend(["-i", identity_file])
    if any(path.is_dir() for path in local_paths):
        scp_command.append("-r")
    ssh_command.extend(["--", ssh_target, f"test -d {shlex.quote(destination)}"])
    scp_command.append("--")
    scp_command.extend(str(path.absolute()) for path in local_paths)
    # Gio launches SCP directly without a local shell. Keep its remote path in
    # one argv element, but do not add shell quotes that SFTP-mode SCP can treat
    # as literal filename characters.
    scp_command.append(f"{server.user}@{scp_host}:{format_scp_remote_path(destination)}")
    if sshpass_path is not None:
        ssh_command = with_sshpass(sshpass_path, ssh_command)
        scp_command = with_sshpass(sshpass_path, scp_command)
    return ssh_command, scp_command


ActionButton = Callable[[DialogWindow, str, Gtk.ResponseType], Gtk.Button]


class SCPUploadViews(Protocol):
    def select_files(self) -> Gtk.FileChooserNative: ...

    def destination(
        self, dialog: DialogWindow, add_button: ActionButton, default_destination: str,
    ) -> tuple[Gtk.Entry, Gtk.Label]: ...

    def progress(
        self, dialog: DialogWindow, add_button: ActionButton, name: str, destination: str, file_list: str,
    ) -> tuple[Gtk.Button, Gtk.ProgressBar, Gtk.Label]: ...


class FileTransferController:
    def __init__(
        self,
        parent: Gtk.Window,
        translate: Callable[[str], str],
        toast_label: Gtk.Label,
        add_dialog_action_button: Callable[..., Gtk.Button],
        inspect_known_host: Callable[[str, int, Callable[[bool], None]], None],
        on_inactive: Callable[[FileTransferController], None] | None = None,
        owner_session_id: str | None = None,
        fetch_host_key: Callable[[str, int, Callable[[list[ScannedHostKey]], None]], None] = scan_host_key_async,
        write_host_key: Callable[[list[ScannedHostKey]], bool] = append_scanned_host_keys,
        *, ui: SCPUploadViews,
    ) -> None:
        self.ui = ui
        self.parent = parent
        self.t = translate
        self.toast_label = toast_label
        self.add_dialog_action_button = add_dialog_action_button
        self.inspect_known_host = inspect_known_host
        self.on_inactive = on_inactive
        self.owner_session_id = owner_session_id
        self.fetch_host_key = fetch_host_key
        self.write_host_key = write_host_key
        self.file_chooser: Gtk.FileChooserNative | None = None
        self.pending_destination_dialog: DialogWindow | None = None
        self.pending_fingerprint_dialog: DialogWindow | None = None
        self.pending_password_dialog: DialogWindow | None = None
        self.active_state: dict[str, Any] | None = None
        self.inactive_notified = False
        self.cancelled = False
        self.shutdown_processes: set[TerminalProcess] = set()
        self.shutdown_cleanup_unverified = False

    def set_parent_window(self, parent: Gtk.Window) -> None:
        if parent is self.parent:
            return
        self.parent = parent
        for dialog in (self.file_chooser, self.pending_destination_dialog,
                       self.pending_fingerprint_dialog, self.pending_password_dialog):
            if dialog is not None:
                dialog.set_transient_for(parent)
        state = self.active_state
        if state is not None and not state["dialog_destroyed"]:
            state["dialog"].set_transient_for(parent)

    def open_file_selection(self, server: Server) -> None:
        chooser = self.ui.select_files()
        self.file_chooser = chooser
        chooser.set_transient_for(self.parent)
        chooser.connect("response", self._on_files_selected, server)
        chooser.show()

    def _on_files_selected(self, chooser: Gtk.FileChooserNative, response: int, server: Server) -> None:
        if chooser is not self.file_chooser:
            return
        self.file_chooser = None
        model = chooser.get_files() if response == Gtk.ResponseType.ACCEPT else None
        chooser.destroy()
        if self.cancelled or model is None:
            self.mark_inactive()
            return

        local_paths: list[Path] = []
        for index in range(model.get_n_items()):
            item = model.get_item(index)
            if item is None:
                continue
            path = item.get_path()
            if path:
                local_paths.append(Path(path).expanduser())
        if local_paths:
            self.show_destination_dialog(server, local_paths)
            return
        self.mark_inactive()

    def show_destination_dialog(self, server: Server, local_paths: list[Path]) -> None:
        dialog = DialogWindow(
            title=self.t("send_files_to_server_destination_title").format(name=server.name),
            transient_for=self.parent,
            modal=True,
        )
        try:
            entry, error = self.ui.destination(dialog, self.add_dialog_action_button, DESTINATION)
        except Exception:
            logger.exception("Cannot build SCP destination view")
            self.on_view_failed(dialog)
            return
        self.pending_destination_dialog = dialog
        dialog.connect(
            "response",
            self.on_destination_dialog_response,
            server,
            local_paths,
            entry,
            error,
        )
        dialog.present()
        entry.grab_focus()
        entry.select_region(0, -1)

    def on_destination_dialog_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        server: Server,
        local_paths: list[Path],
        entry: Gtk.Entry,
        error: Gtk.Label,
    ) -> None:
        if response != Gtk.ResponseType.OK:
            self.pending_destination_dialog = None
            dialog.destroy()
            self.mark_inactive()
            return
        try:
            destination = normalize_remote_destination(entry.get_text())
        except ValueError:
            error.set_label(self.t("send_files_to_server_destination_invalid"))
            error.set_visible(True)
            entry.grab_focus()
            return
        self.pending_destination_dialog = None
        dialog.destroy()
        self.start_upload(server, local_paths, destination)

    def start_upload(
        self,
        server: Server,
        local_paths: list[Path],
        destination: str = DESTINATION,
    ) -> None:
        if self.cancelled:
            return
        server = replace(server)
        try:
            host = validated_ssh_host(server.host, server.user, server.port)
        except InvalidSshEndpoint:
            self.toast_label.set_error(self.t("ssh_invalid_endpoint"))
            self.mark_inactive()
            return
        destination = normalize_remote_destination(destination)
        ssh_path = GLib.find_program_in_path("ssh")
        scp_path = GLib.find_program_in_path("scp")
        if ssh_path is None or scp_path is None:
            self.toast_label.set_error(self.t("send_files_to_server_missing"))
            self.mark_inactive()
            return
        self.inspect_known_host(
            host,
            server.port,
            lambda known: self._start_upload_after_known_host_check(
                server,
                local_paths,
                destination,
                ssh_path,
                scp_path,
                known,
            ),
        )

    def _start_upload_after_known_host_check(
        self,
        server: Server,
        local_paths: list[Path],
        destination: str,
        ssh_path: str,
        scp_path: str,
        known_host: bool,
    ) -> None:
        if self.cancelled:
            self.mark_inactive()
            return
        if not known_host:
            self.fetch_host_key(
                validated_ssh_host(server.host, server.user, server.port),
                server.port,
                lambda scanned_keys: self.on_scanned_host_keys(
                    server,
                    local_paths,
                    destination,
                    scanned_keys,
                ),
            )
            return

        sshpass_path = None
        if server.password:
            sshpass_path = GLib.find_program_in_path("sshpass")
            if sshpass_path is None:
                self.toast_label.set_error(self.t("sshpass_missing"))
                self.mark_inactive()
                return
        ssh_command, scp_command = build_scp_commands(
            server,
            local_paths,
            ssh_path,
            scp_path,
            sshpass_path=sshpass_path,
            destination=destination,
        )
        file_list = ", ".join(path.name for path in local_paths)
        dialog_state = self.show_transfer_dialog(server, destination, file_list)
        if dialog_state is None:
            return
        dialog_state["phase"] = "prepare"
        dialog_state["transfer_password"] = server.password if sshpass_path else ""
        dialog_state["use_password"] = bool(sshpass_path)
        dialog_state["ssh_command"] = ssh_command
        dialog_state["scp_command"] = scp_command
        log_event(
            "scp.transfer_started",
            authentication="password" if sshpass_path else "key_or_agent",
            item_count=len(local_paths),
        )
        dialog_state["status"].set_label(self.t("send_files_to_server_prepare_remote"))
        log_event("scp.transfer_phase", phase="prepare")
        if sshpass_path:
            self.run_command(
                ssh_command,
                server.password,
                dialog_state,
                lambda: self._start_copy_step(server, scp_command, dialog_state, True),
            )
        else:
            publickey_command = [
                ssh_command[0],
                "-o",
                "BatchMode=yes",
                "-o",
                "PreferredAuthentications=publickey",
                *ssh_command[1:],
            ]
            self.run_command(
                publickey_command,
                "",
                dialog_state,
                lambda: self._start_copy_step(server, scp_command, dialog_state, False),
                on_failure=lambda authentication_failed: self.on_initial_prepare_failure(
                    server,
                    scp_command,
                    dialog_state,
                    authentication_failed,
                ),
                disable_askpass=True,
            )
        self.toast_label.set_label(self.t("send_files_to_server_started").format(name=server.name))

    def on_initial_prepare_failure(
        self,
        server: Server,
        scp_command: list[str],
        state: dict[str, Any],
        authentication_failed: bool,
    ) -> None:
        if authentication_failed:
            self.show_password_dialog(server, scp_command, state)
            return
        self.finish_dialog(state, self.failure_message(state), outcome="failed")

    def show_password_dialog(
        self,
        server: Server,
        scp_command: list[str],
        state: dict[str, Any],
    ) -> None:
        dialog = DialogWindow(
            title=self.t("send_files_to_server_credential_title"),
            transient_for=self.parent,
            modal=True,
        )
        dialog.set_resizable(False)
        self.add_dialog_action_button(dialog, self.t("cancel"), Gtk.ResponseType.CANCEL)
        self.add_dialog_action_button(
            dialog,
            self.t("send_files_to_server_credential_confirm"),
            Gtk.ResponseType.OK,
        )
        content = dialog.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_spacing(8)
        detail = Gtk.Label(
            label=self.t("send_files_to_server_credential_detail").format(
                user=server.user,
                host=server.host,
            )
        )
        detail.set_xalign(0)
        password = Gtk.PasswordEntry()
        password.set_show_peek_icon(True)
        error = Gtk.Label(label="")
        error.set_xalign(0)
        error.add_css_class("error")
        error.set_visible(False)
        content.append(detail)
        content.append(password)
        content.append(error)
        self.pending_password_dialog = dialog
        dialog.connect(
            "response",
            self.on_password_dialog_response,
            server,
            scp_command,
            state,
            password,
            error,
        )
        dialog.present()
        password.grab_focus()

    def on_password_dialog_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        server: Server,
        scp_command: list[str],
        state: dict[str, Any],
        password: Gtk.PasswordEntry,
        error: Gtk.Label,
    ) -> None:
        if response != Gtk.ResponseType.OK:
            self.pending_password_dialog = None
            dialog.destroy()
            self.cancel_transfer(state)
            return
        secret = password.get_text()
        if not secret:
            error.set_label(self.t("send_files_to_server_credential_empty"))
            error.set_visible(True)
            password.grab_focus()
            return
        self.pending_password_dialog = None
        dialog.destroy()
        sshpass_path = GLib.find_program_in_path("sshpass")
        if sshpass_path is None:
            self.finish_dialog(state, self.t("sshpass_missing"), outcome="failed")
            return
        state["transfer_password"] = secret
        state["use_password"] = True
        state["password_attempted"] = True
        ssh_command = with_sshpass(sshpass_path, state["ssh_command"])
        scp_command = with_sshpass(sshpass_path, scp_command)
        self.run_command(
            ssh_command,
            secret,
            state,
            lambda: self._start_copy_step(server, scp_command, state, True),
            on_failure=lambda authentication_failed: self.on_password_prepare_failure(state, authentication_failed),
        )

    def on_password_prepare_failure(self, state: dict[str, Any], authentication_failed: bool) -> None:
        message = self.t("send_files_to_server_auth_failed") if authentication_failed else self.failure_message(state)
        self.finish_dialog(state, message, outcome="failed")

    def on_scanned_host_keys(
        self,
        server: Server,
        local_paths: list[Path],
        destination: str,
        scanned_keys: list[ScannedHostKey],
    ) -> None:
        if self.cancelled:
            self.mark_inactive()
            return
        if not scanned_keys:
            self.toast_label.set_error(self.t("send_files_to_server_fingerprint_failed"))
            self.mark_inactive()
            return
        self.show_fingerprint_dialog(server, local_paths, destination, scanned_keys)

    def show_fingerprint_dialog(
        self,
        server: Server,
        local_paths: list[Path],
        destination: str,
        scanned_keys: list[ScannedHostKey],
    ) -> None:
        dialog = DialogWindow(
            title=self.t("send_files_to_server_fingerprint_title"),
            transient_for=self.parent,
            modal=True,
        )
        dialog.set_resizable(False)
        self.add_dialog_action_button(dialog, self.t("cancel"), Gtk.ResponseType.CANCEL)
        self.add_dialog_action_button(
            dialog,
            self.t("send_files_to_server_fingerprint_accept"),
            Gtk.ResponseType.OK,
        )
        content = dialog.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_spacing(8)
        detail = Gtk.Label(
            label=self.t("send_files_to_server_fingerprint_detail").format(
                host=server.host,
                port=server.port,
                keys="\n".join(
                    f"{scanned_key.key_type}: {scanned_key.fingerprint}"
                    for scanned_key in scanned_keys
                ),
            )
        )
        detail.set_xalign(0)
        detail.set_wrap(True)
        warning = Gtk.Label(label=self.t("send_files_to_server_fingerprint_warning"))
        warning.set_xalign(0)
        warning.set_wrap(True)
        warning.add_css_class("warning")
        content.append(detail)
        content.append(warning)
        self.pending_fingerprint_dialog = dialog
        dialog.connect(
            "response",
            self.on_fingerprint_dialog_response,
            server,
            local_paths,
            destination,
            scanned_keys,
        )
        dialog.present()

    def on_fingerprint_dialog_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        server: Server,
        local_paths: list[Path],
        destination: str,
        scanned_keys: list[ScannedHostKey],
    ) -> None:
        self.pending_fingerprint_dialog = None
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            self.mark_inactive()
            return
        if self.cancelled:
            return
        if not self.write_host_key(scanned_keys):
            self.toast_label.set_error(self.t("send_files_to_server_fingerprint_save_failed"))
            self.mark_inactive()
            return
        self.start_upload(server, local_paths, destination)

    def show_transfer_dialog(self, server: Server, destination: str, file_list: str) -> dict[str, Any] | None:
        dialog = DialogWindow(
            title=self.t("send_files_to_server_title").format(name=server.name),
            transient_for=self.parent,
            modal=False,
        )
        try:
            cancel, progress, status = self.ui.progress(
                dialog, self.add_dialog_action_button, server.name, destination, file_list,
            )
        except Exception:
            logger.exception("Cannot build SCP progress view")
            self.on_view_failed(dialog)
            return None
        state: dict[str, Any] = {
            "dialog": dialog,
            "cancel": cancel,
            "progress": progress,
            "status": status,
            "cancellable": Gio.Cancellable(),
            "process": None,
            "process_identity": None,
            "force_termination_id": None,
            "pulse_id": None,
            "completed": False,
            "cancelled": False,
            "dialog_destroyed": False,
            "phase": "select",
        }
        self.active_state = state
        state["pulse_id"] = GLib.timeout_add(120, self.pulse_progress, state)
        dialog.connect("response", self.on_dialog_response, state)
        dialog.present()
        return state

    def on_view_failed(self, dialog: DialogWindow) -> None:
        dialog.destroy()
        self.toast_label.set_error(self.t("addon_open_failed"))
        self.mark_inactive()

    def pulse_progress(self, state: dict[str, Any]) -> bool:
        progress = state.get("progress")
        if isinstance(progress, Gtk.ProgressBar):
            progress.pulse()
        return GLib.SOURCE_CONTINUE

    def on_dialog_response(self, dialog: DialogWindow, response: Gtk.ResponseType, state: dict[str, Any]) -> None:
        if state.get("completed"):
            self.cleanup_dialog(state)
            self.destroy_transfer_dialog(state)
            return
        self.cancel_transfer(state)
        if response != Gtk.ResponseType.CANCEL:
            self.destroy_transfer_dialog(state)

    def cancel_transfer(self, state: dict[str, Any]) -> None:
        if state.get("completed"):
            return
        state["cancelled"] = True
        self.cancelled = True
        cancellable = state.get("cancellable")
        if isinstance(cancellable, Gio.Cancellable):
            cancellable.cancel()
        self.request_process_termination(state)
        self.finish_dialog(
            state,
            self.t("send_files_to_server_cancelled"),
            outcome="cancelled",
        )

    def cancel_active_transfer(self, *, close_dialog: bool = False) -> None:
        self.cancelled = True
        if self.file_chooser is not None:
            chooser, self.file_chooser = self.file_chooser, None
            chooser.destroy()
        if self.pending_destination_dialog is not None:
            dialog = self.pending_destination_dialog
            self.pending_destination_dialog = None
            dialog.destroy()
        if self.pending_fingerprint_dialog is not None:
            dialog = self.pending_fingerprint_dialog
            self.pending_fingerprint_dialog = None
            dialog.destroy()
        if self.pending_password_dialog is not None:
            dialog = self.pending_password_dialog
            self.pending_password_dialog = None
            dialog.destroy()
        state = self.active_state
        if state is not None:
            self.cancel_transfer(state)
            if close_dialog:
                self.destroy_transfer_dialog(state)
            return
        self.mark_inactive()

    def shutdown_cleanup_state(self) -> str:
        self.shutdown_processes = {
            process for process in self.shutdown_processes if terminal_process_is_active(process)
        }
        if self.shutdown_processes:
            return "pending"
        return "failed" if self.shutdown_cleanup_unverified else "stopped"

    @staticmethod
    def destroy_transfer_dialog(state: dict[str, Any]) -> None:
        if state.get("dialog_destroyed"):
            return
        state["dialog_destroyed"] = True
        dialog = state.get("dialog")
        destroy = getattr(dialog, "destroy", None)
        if callable(destroy):
            destroy()

    def mark_inactive(self) -> None:
        if self.inactive_notified:
            return
        self.inactive_notified = True
        if self.on_inactive is not None:
            self.on_inactive(self)

    def _start_copy_step(
        self,
        server: Server,
        scp_command: list[str],
        state: dict[str, Any],
        use_sshpass: bool,
    ) -> None:
        if state.get("completed"):
            return
        state["phase"] = "copy"
        state["status"].set_label(self.t("send_files_to_server_copying"))
        log_event("scp.transfer_phase", phase="copy")
        self.run_command(
            scp_command,
            state.get("transfer_password", "") if use_sshpass else "",
            state,
            lambda: self.finish_dialog(
                state,
                self.t("send_files_to_server_finished").format(name=server.name),
                outcome="success",
            ),
        )

    def run_command(
        self,
        command: list[str],
        password: str,
        state: dict[str, Any],
        on_success: Callable[[], None],
        on_failure: Callable[[bool], None] | None = None,
        disable_askpass: bool = False,
    ) -> None:
        if state.get("completed"):
            return
        setsid_path = GLib.find_program_in_path("setsid")
        if setsid_path is None:
            self.finish_dialog(
                state,
                self.t("send_files_to_server_missing"),
                outcome="failed",
            )
            return
        try:
            flags = Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_PIPE
            launcher = Gio.SubprocessLauncher.new(flags)
            launcher.unsetenv("SSHPASS")
            if disable_askpass:
                launcher.setenv("SSH_ASKPASS_REQUIRE", "never", True)
                launcher.unsetenv("SSH_ASKPASS")
                launcher.unsetenv("DISPLAY")
                launcher.set_stdin_file_path(os.devnull)
            try:
                if password:
                    with sshpass_pipe(password) as reader:
                        launcher.take_fd(reader, SSHPASS_FD)
                process = launcher.spawnv([setsid_path, "--wait", *command])
            finally:
                launcher.close()
        except GLib.Error as exc:
            self.finish_dialog(
                state,
                self.t("send_files_to_server_start_failed").format(error=exc.message),
                outcome="failed",
            )
            return
        state["process"] = process
        state["process_identity"] = self.capture_subprocess_identity(process)
        log_event("scp.process_started", phase=state.get("phase"))
        self.drain_command_stderr(process, state, on_success, on_failure)

    def drain_command_stderr(
        self,
        process: Gio.Subprocess,
        state: dict[str, Any],
        on_success: Callable[[], None],
        on_failure: Callable[[bool], None] | None,
    ) -> None:
        stream = process.get_stderr_pipe()
        diagnostics = ScpDiagnostics()
        cancellable = state["cancellable"]

        def read_ready(source: Gio.InputStream, result: Gio.AsyncResult) -> None:
            try:
                chunk = source.read_bytes_finish(result).get_data()
            except GLib.Error:
                if not state.get("completed") and not cancellable.is_cancelled():
                    self.request_process_termination(state)
                    self.finish_dialog(state, self.failure_message(state), outcome="failed")
                self.clear_process_state(state, process)
                return
            if chunk:
                diagnostics.append(chunk)
                source.read_bytes_async(SCP_OUTPUT_CHUNK_BYTES, GLib.PRIORITY_DEFAULT, cancellable, read_ready)
                return

            process.wait_async(
                cancellable,
                lambda current, status: self.on_command_finished(
                    current, status, state, on_success, on_failure, diagnostics.authentication_failed,
                ),
            )

        stream.read_bytes_async(SCP_OUTPUT_CHUNK_BYTES, GLib.PRIORITY_DEFAULT, cancellable, read_ready)

    def on_command_finished(
        self,
        process: Gio.Subprocess,
        result: Gio.AsyncResult,
        state: dict[str, Any],
        on_success: Callable[[], None],
        on_failure: Callable[[bool], None] | None = None,
        authentication_failed: bool = False,
    ) -> None:
        self.clear_process_state(state, process)
        try:
            process.wait_finish(result)
        except GLib.Error:
            if state.get("completed") or state["cancellable"].is_cancelled():
                return
            self.finish_dialog(
                state,
                self.failure_message(state),
                outcome="failed",
            )
            return
        if state.get("completed"):
            return
        if not process.get_successful():
            if on_failure is not None:
                on_failure(authentication_failed)
                return
            self.finish_dialog(
                state,
                self.failure_message(state),
                outcome="failed",
            )
            return
        on_success()

    def failure_message(self, state: dict[str, Any]) -> str:
        if state.get("phase") == "prepare":
            return self.t("send_files_to_server_prepare_failed")
        if state.get("phase") == "copy":
            return self.t("send_files_to_server_copy_failed")
        return self.t("send_files_to_server_failed_generic")

    @staticmethod
    def capture_subprocess_identity(process: Gio.Subprocess) -> TerminalProcess | None:
        identifier = process.get_identifier()
        if identifier is None:
            return None
        try:
            return capture_terminal_process(int(identifier))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def refresh_process_identity(process: TerminalProcess) -> TerminalProcess:
        if process.session_members or process.session_unverified:
            return process
        current = capture_terminal_process(process.pid)
        if process.start_time is not None and current.start_time != process.start_time:
            return process
        return current

    def request_process_termination(self, state: dict[str, Any]) -> None:
        process = state.get("process")
        identity = state.get("process_identity")
        if isinstance(process, Gio.Subprocess) and not isinstance(identity, TerminalProcess):
            identity = self.capture_subprocess_identity(process)
        accepted = False
        termination_signal = "SIGTERM"
        if isinstance(identity, TerminalProcess):
            identity = snapshot_terminal_process(self.refresh_process_identity(identity))
            state["process_identity"] = identity
            self.shutdown_processes = {
                candidate for candidate in self.shutdown_processes
                if (candidate.pid, candidate.start_time) != (identity.pid, identity.start_time)
            }
            self.shutdown_processes.add(identity)
            accepted = signal_terminal_process(identity, signal.SIGTERM)
        elif isinstance(process, Gio.Subprocess):
            self.shutdown_cleanup_unverified = True
        if not accepted and isinstance(process, Gio.Subprocess):
            process.force_exit()
            accepted = True
            termination_signal = "force_exit"
        log_event(
            "scp.process_termination_requested",
            accepted=accepted,
            phase=state.get("phase"),
            signal=termination_signal,
        )
        if isinstance(identity, TerminalProcess) and accepted:
            state["force_termination_id"] = GLib.timeout_add(
                500,
                self.force_process_termination,
                state,
                identity,
            )

    def force_process_termination(
        self,
        state: dict[str, Any],
        identity: TerminalProcess,
    ) -> bool:
        if state.get("force_termination_id") is not None:
            state["force_termination_id"] = None
        identity = self.refresh_process_identity(identity)
        if not terminal_process_is_active(identity):
            log_event("scp.process_force_termination_skipped", reason="already_exited")
            return GLib.SOURCE_REMOVE
        accepted = signal_terminal_process(identity, signal.SIGKILL)
        log_event(
            "scp.process_termination_requested",
            accepted=accepted,
            phase=state.get("phase"),
            signal="SIGKILL",
        )
        return GLib.SOURCE_REMOVE

    @staticmethod
    def clear_process_state(state: dict[str, Any], process: Gio.Subprocess) -> None:
        if state.get("process") is process:
            state["process"] = None
            state["process_identity"] = None

    def finish_dialog(self, state: dict[str, Any], message: str, *, outcome: str) -> None:
        if state.get("completed"):
            return
        self.cleanup_dialog(state)
        state["completed"] = True
        state["status"].set_label(message)
        state["progress"].set_fraction(1.0 if outcome == "success" else 0.0)
        state["cancel"].set_label(self.t("close"))
        if outcome == "failed":
            self.toast_label.set_error(message)
        elif outcome == "cancelled":
            self.toast_label.set_label(message)
        else:
            self.toast_label.set_success(message)
        log_event("scp.transfer_finished", outcome=outcome, phase=state.get("phase"))
        self.active_state = None
        self.mark_inactive()

    def cleanup_dialog(self, state: dict[str, Any]) -> None:
        pulse_id = state.get("pulse_id")
        if pulse_id is not None:
            GLib.source_remove(pulse_id)
            state["pulse_id"] = None
