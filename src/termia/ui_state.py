# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from weakref import ReferenceType

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Vte", "3.91")
from gi.repository import GLib, GObject, Gtk, Vte

from .command_completion import CommandCompletionChannel
from .models import TerminalAppearance
from .sidebar_projection import SidebarRow as RowObject
from .terminal_processes import TerminalProcess

__all__ = ["RowObject", "SignalConnections", "TerminalPane", "TerminalSession"]


@dataclass
class SignalConnections:
    """Own only our handlers, without keeping native emitters alive."""

    handlers: list[tuple[Callable, int]] = field(default_factory=list, repr=False)

    def connect(self, emitter: GObject.Object, signal: str, callback: Callable, *data) -> int:
        handler = emitter.connect(signal, callback, *data)
        self.handlers.append((emitter.weak_ref(), handler))
        return handler

    def disconnect(self) -> None:
        handlers, self.handlers = self.handlers, []
        for reference, handler in handlers:
            emitter = reference()
            if emitter is not None and emitter.handler_is_connected(handler):
                GObject.Object.disconnect(emitter, handler)


@dataclass
class TerminalPane:
    id: str
    terminal: Vte.Terminal
    container: Gtk.Widget
    status_label: Gtk.Label
    timer_label: Gtk.Label
    disconnect_button: Gtk.Button
    status_bar: Gtk.Widget
    title: str
    started_at: float
    server_id: str | None = None
    local_profile_id: str | None = None
    exit_handler_id: int | None = None
    exit_processed: bool = False
    child_pid: int | None = None
    child_process: TerminalProcess | None = None
    connected: bool = True
    disconnect_requested: bool = False
    pending_reconnect: bool = False
    input_locked: bool = False
    minimized: bool = False
    duration_recorded: bool = False
    history_start_recorded: bool = False
    history_end_recorded: bool = False
    history_kind: str = ""
    history_started_at: str = ""
    history_title: str = ""
    history_server_name: str = ""
    history_host: str = ""
    history_user: str = ""
    history_port: int = 0
    ui_signals: SignalConnections = field(default_factory=SignalConnections, repr=False)
    retired: bool = False
    timer_generation: int = 0
    initial_local_command_source_id: int | None = None
    status_detail: str = ""
    command_completion_channel: CommandCompletionChannel | None = field(default=None, repr=False, compare=False)
    command_completion: tuple[int, int] | None = None
    status_bar_visibility_before_completion: bool | None = None
    appearance_status_bar_visible: bool | None = None
    # None inherits the saved assignment; an empty ID explicitly selects Default.
    appearance_profile_id: str | None = None
    appearance_override: TerminalAppearance | None = None
    has_appearance_font: bool = False
    _status_bar_css: bytes = field(default=b"", init=False, repr=False, compare=False)
    _status_bar_provider: Gtk.CssProvider | None = field(default=None, init=False, repr=False, compare=False)
    session_ref: ReferenceType[TerminalSession] | None = field(default=None, repr=False, compare=False)
    ssh_endpoint: tuple[str, str, int] | None = field(default=None, repr=False)

    @property
    def status_bar_css_class(self) -> str:
        return f"termia-pane-colors-{id(self.container):x}"

    def set_status_bar_css(self, css: bytes) -> None:
        if css == self._status_bar_css:
            return
        display = self.container.get_display()
        if not css:
            self.container.remove_css_class(self.status_bar_css_class)
            if self._status_bar_provider is not None:
                Gtk.StyleContext.remove_provider_for_display(display, self._status_bar_provider)
            self._status_bar_provider = None
        elif self._status_bar_provider is None:
            provider = Gtk.CssProvider()
            provider.load_from_data(css)
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 3)
            self.container.add_css_class(self.status_bar_css_class)
            self._status_bar_provider = provider
        else:
            self._status_bar_provider.load_from_data(css)
        self._status_bar_css = css

    def release_exit_handler(self) -> None:
        if self.exit_handler_id is not None:
            if self.terminal.handler_is_connected(self.exit_handler_id):
                self.terminal.disconnect(self.exit_handler_id)
            self.exit_handler_id = None

    def retire(self) -> None:
        self.retired = True
        self.appearance_profile_id = None
        self.appearance_override = None
        self.set_status_bar_css(b"")
        self.cancel_initial_local_command()
        self.ui_signals.disconnect()
        self.close_command_completion_channel()
        # A live child still needs its final accounting callback.
        if self.child_process is None:
            self.release_exit_handler()

    def cancel_initial_local_command(self) -> None:
        source_id = self.initial_local_command_source_id
        self.initial_local_command_source_id = None
        if source_id is not None:
            GLib.source_remove(source_id)

    def close_command_completion_channel(self) -> None:
        if self.command_completion_channel is not None:
            self.command_completion_channel.close()
            self.command_completion_channel = None


@dataclass
class TerminalSession:
    id: str
    server_id: str | None
    title: str
    terminal: Vte.Terminal
    page: Gtk.Widget
    tab_label: Gtk.Widget
    status_label: Gtk.Label
    timer_label: Gtk.Label
    disconnect_button: Gtk.Button
    status_bar: Gtk.Widget
    started_at: float
    title_locked: bool = False
    last_directory_title: str = ""
    local_profile_id: str | None = None
    detached_window: Gtk.Window | None = None
    child_pid: int | None = None
    child_process: TerminalProcess | None = None
    connected: bool = True
    disconnect_requested: bool = False
    pending_reconnect: bool = False
    duration_recorded: bool = False
    history_start_recorded: bool = False
    history_end_recorded: bool = False
    history_kind: str = ""
    history_started_at: str = ""
    history_title: str = ""
    history_server_name: str = ""
    history_host: str = ""
    history_user: str = ""
    history_port: int = 0
    split_terminals: list[Vte.Terminal] = field(default_factory=list)
    split_child_pids: dict[int, int] = field(default_factory=dict)
    split_processes: dict[int, TerminalProcess] = field(default_factory=dict)
    active_terminal_ids: set[int] = field(default_factory=set)
    panes: dict[int, TerminalPane] = field(default_factory=dict)

    def retire(self) -> None:
        signals = getattr(self.tab_label, "_termia_signals", None)
        if signals is not None:
            signals.disconnect()
        for pane in self.panes.values():
            pane.retire()

    def pane_for_terminal(self, terminal: Vte.Terminal) -> TerminalPane | None:
        return self.panes.get(id(terminal))

    def active_panes(self) -> tuple[TerminalPane, ...]:
        return tuple(
            pane
            for terminal_id, pane in self.panes.items()
            if terminal_id in self.active_terminal_ids
        )
