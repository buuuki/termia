# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import os
import shlex
import signal
import time
import weakref
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from uuid import uuid4

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("Vte", "3.91")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango, Vte

from .choice_widgets import (
    append_choice,
    choice_id,
    select_choice,
    text_choice,
)
from .command_completion import COMMAND_COMPLETION_SOCKET, CommandCompletionChannel
from .connection_utils import find_local_terminal_profile, find_server
from .debug import log_event
from .dialog_actions import configure_dialog_content
from .dialog_window import DialogWindow
from .file_transfer import FileTransferController
from .keybindings import is_unmodified_function_key, keybinding_matches
from .known_hosts import inspect_known_host_async
from .models import (
    LocalTerminalProfile,
    Server,
    TerminalAppearance,
    TerminalSettings,
    Workspace,
)
from .session_commands import InvalidSshEndpoint, build_ssh_command, validated_ssh_host
from .split_connection_search import (
    SplitConnectionChoice,
    build_split_connection_choices,
    filter_split_connection_choices,
)
from .split_panes import SplitPaneController, directional_pane_neighbor
from .styles import build_pane_status_css, build_paste_preview_css
from .tabs import (
    DESKTOP_DROP_MIME_TYPE,
    DETACHED_PANE_WINDOW_CLASS,
    TERMINAL_PANE_DND_MIME_TYPE,
    is_detached_pane_session,
    is_unclaimed_desktop_drop,
)
from .terminal_appearances import (
    find_terminal_appearance,
    terminal_appearance_overrides,
)
from .terminal_config import (
    build_local_prompt_shell_command,
    build_terminal_environment,
    parse_color,
    prompt_template_with_datetime,
    rgba_to_hex,
    split_layout_plan,
    split_prompt_datetime_template,
)
from .terminal_menu_actions import can_reopen_terminal, terminal_action_label_key
from .terminal_processes import (
    TerminalProcess,
    signal_terminal_process,
    snapshot_terminal_process,
    spawn_terminal_process,
    terminal_process_is_active,
)
from .terminal_view import TerminalViewFactory
from .theme_styles import DARK_GLOW_COLORS, DARK_GLOW_THEME
from .transfer_lifecycle import ManagedTransfer
from .ui_state import TerminalPane, TerminalSession
from .workspace_layout import (
    MAX_WORKSPACE_PANES,
    normalized_workspace_tabs,
    workspace_layout_is_valid,
    workspace_pane_count,
    workspace_root_pane,
    workspace_tab_layouts,
    workspace_total_pane_count,
)

INITIAL_LOCAL_COMMAND_DELAY_MS = 300
MAX_OPEN_TABS = 40
MAX_TERMINAL_PANES = 16
ROOT_HISTORY_FIELDS = (
    "history_start_recorded", "history_end_recorded", "history_kind", "history_started_at",
    "history_title", "history_server_name", "history_host", "history_user", "history_port",
)


@dataclass(frozen=True)
class TerminalPaneDrag:
    drag: Gdk.Drag
    session: TerminalSession | None
    pane: TerminalPane
    handle: Gtk.Widget
    popover: Gtk.Popover | None = None
    internal_drop: bool = False


class TerminalSessionsMixin:
    def on_open_local_terminal(self, _button: Gtk.Button) -> None:
        self.open_local_terminal_profile(None)

    def open_local_terminal_profile(
        self,
        profile: LocalTerminalProfile | None,
        *,
        split_layout: str | None = None,
        working_directory_override: str | None = None,
    ) -> TerminalSession | None:
        title = self.local_terminal_session_title(profile)
        try:
            command = self.build_local_terminal_command(profile)
        except ValueError as exc:
            self.toast_label.set_error(self.t("local_terminal_invalid_arguments").format(error=exc))
            return None
        working_directory = (
            working_directory_override
            if working_directory_override is not None
            else self.local_terminal_profile_working_directory(profile)
        )
        return self.open_process_terminal_tab(
            title,
            command,
            None,
            working_directory=working_directory,
            local_profile_id=profile.id if profile is not None else None,
            title_locked=profile is not None,
            initial_command=profile.command_on_start if profile is not None else "",
            split_layout=split_layout if split_layout is not None else (profile.split_layout if profile is not None else "none"),
        )

    def local_terminal_session_title(self, profile: LocalTerminalProfile | None) -> str:
        if profile is None:
            return self.local_directory_title(Path.home())
        return profile.tab_title.strip() or profile.name.strip() or self.t("local_terminal")

    def local_terminal_profile_working_directory(self, profile: LocalTerminalProfile | None) -> str:
        if profile is None or not profile.working_directory.strip():
            return str(Path.home())
        return str(Path(profile.working_directory).expanduser())

    def default_local_terminal_shell(self) -> str:
        return os.environ.get("SHELL") or GLib.find_program_in_path("bash") or "/bin/sh"

    def build_local_terminal_command(self, profile: LocalTerminalProfile | None) -> list[str]:
        profile_shell = profile.shell.strip() if profile is not None else ""
        shell = profile_shell or self.default_local_terminal_shell()
        shell_arguments = shlex.split(profile.arguments) if profile is not None else []
        appearance = self.find_terminal_appearance(profile.terminal_appearance_id) if profile is not None else None
        settings = self.terminal_settings_for_appearance(appearance)
        if settings.prompt_enabled and self.local_terminal_shell_supports_prompt(shell):
            return build_local_prompt_shell_command(
                settings,
                shell,
                shell_arguments,
                report_command_completion=True,
            )
        return [shell, *shell_arguments]

    def local_terminal_shell_supports_prompt(self, shell: str) -> bool:
        return Path(shell).name == "bash"

    def spawn_local_terminal_process(
        self, pane: TerminalPane, working_directory: str | None, command: list[str], environment: list[str],
    ) -> TerminalProcess:
        pane.close_command_completion_channel()
        prefix = f"{COMMAND_COMPLETION_SOCKET}="
        environment = [assignment for assignment in environment if not assignment.startswith(prefix)]
        appearance = TerminalSessionsMixin.terminal_appearance_for_pane(self, pane)
        if self.local_terminal_shell_supports_prompt(command[0]) and getattr(
            TerminalSessionsMixin.terminal_settings_for_appearance(self, appearance), "prompt_enabled", False,
        ):
            try:
                channel = CommandCompletionChannel(lambda status: self.show_command_completion(pane, status))
            except OSError:
                log_event("command_completion.channel_unavailable")
            else:
                pane.command_completion_channel = channel
                environment.append(prefix + channel.path)
        try:
            return spawn_terminal_process(pane.terminal, working_directory, command, environment)
        except Exception:
            pane.close_command_completion_channel()
            raise

    def create_configured_terminal(self) -> Vte.Terminal:
        terminal = TerminalViewFactory(self.resolved_terminal_font_family).create(
            self.store.data.terminal,
            audible_bell=self.store.data.app.audible_bell,
        )
        TerminalSessionsMixin.apply_retron_terminal_background(self, terminal)
        return terminal

    def build_session_status_bar(
        self,
        *,
        include_margins: bool = False,
    ) -> tuple[Gtk.Box, Gtk.Label, Gtk.Label, Gtk.Button, Gtk.Button]:
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        toolbar.add_css_class("termia-pane-status")
        if include_margins:
            toolbar.set_margin_top(0)
            toolbar.set_margin_bottom(0)
            toolbar.set_margin_start(0)
            toolbar.set_margin_end(0)

        summary = Gtk.Box()
        summary.add_css_class("termia-status-summary")
        connection_dot = Gtk.Label(label="●", xalign=0, width_request=16)
        toolbar._termia_connection_dot = connection_dot
        summary.append(connection_dot)
        status_label = Gtk.Label(label=self.t("connecting"))
        status_label.set_xalign(0)
        status_label.set_size_request(0, -1)
        status_label.set_ellipsize(Pango.EllipsizeMode.END)
        status_label.add_css_class("dim-label")
        summary.append(status_label)
        toolbar._termia_status_label = status_label
        metadata = Gtk.Box(hexpand=True, spacing=4)
        metadata.add_css_class("termia-status-metadata")
        toolbar._termia_status_metadata = metadata
        metadata.append(Gtk.Box(hexpand=True))
        completion_badge = Gtk.Label(visible=False, can_target=False)
        completion_badge.add_css_class("termia-command-completion-badge")
        toolbar._termia_completion_badge = completion_badge
        timer_label = Gtk.Label(label="00:00:00")
        timer_label.add_css_class("termia-status-timer")
        focus_button = Gtk.Button()
        toolbar._termia_hide_bar_button = focus_button
        self.set_status_button_action(focus_button, self.t("hide_status_bar"), "pan-up-symbolic")
        focus_button.add_css_class("termia-status-hide")
        focus_button.set_size_request(-1, 18)
        disconnect_button = Gtk.Button()
        self.set_status_button_action(disconnect_button, self.t("disconnect"), visible=False)
        disconnect_button.add_css_class("destructive-action")
        disconnect_button.add_css_class("termia-disconnect-button")
        disconnect_button.set_size_request(-1, 18)
        toolbar.set_visible(self.should_show_session_status_bar())
        toolbar.append(summary)
        metadata.append(completion_badge)
        metadata.append(timer_label)
        toolbar.append(metadata)
        toolbar.append(disconnect_button)
        toolbar.append(focus_button)
        return toolbar, status_label, timer_label, focus_button, disconnect_button

    @staticmethod
    def set_status_button_action(
        button: Gtk.Button, label: str, icon: str = "window-close-symbolic",
        *, visible: bool | None = None,
    ) -> None:
        button.set_icon_name(icon)
        if visible is not None:
            button.set_visible(visible)
        button.set_tooltip_text(label)
        button.update_property([Gtk.AccessibleProperty.LABEL], [label])

    def update_pane_status(self, pane: TerminalPane, detail: str | None = None) -> None:
        if pane.retired:
            return
        if detail is not None:
            pane.status_detail = detail
        if pane.server_id is not None:
            connection = find_server(self.store.data.servers, pane.server_id)
            name = connection.name if connection is not None else (pane.history_server_name or pane.title)
        elif pane.local_profile_id is not None:
            profile = find_local_terminal_profile(self.store.data.local_terminals, pane.local_profile_id)
            name = profile.name if profile is not None else pane.title
        else:
            name = self.t("local_terminal")
        is_local = pane.server_id is None
        if pane.disconnect_requested or not pane.connected:
            state = self.t("local_terminal_finished" if is_local else "terminal_state_disconnected")
            color = DARK_GLOW_COLORS["muted"]
        elif pane.child_process is None:
            state = self.t("local_terminal_starting" if is_local else "connecting")
            color = DARK_GLOW_COLORS["yellow"]
        else:
            state = self.t("local_terminal_running" if is_local else "terminal_state_connected")
            color = DARK_GLOW_COLORS["green"]
        if pane.connected and not pane.disconnect_requested:
            self.set_status_button_action(
                pane.disconnect_button, self.t("end_local_terminal" if is_local else "disconnect"),
                visible=False,
            )
            pane.disconnect_button.add_css_class("destructive-action")
        text = GLib.markup_escape_text(f"{state} · {name}")
        if pane.status_label.get_label() != text:
            pane.status_label.set_markup(text)
        details = [name, state]
        if pane.status_detail:
            details.append(pane.status_detail)
        if pane.server_id is not None and pane.connected and not pane.disconnect_requested and pane.child_process is not None:
            details.append(self.t("terminal_ssh_state_detail"))
        tooltip = "\n".join(details)
        if pane.status_label.get_tooltip_text() != tooltip:
            pane.status_label.set_tooltip_text(tooltip)
        connection_dot = getattr(pane.status_bar, "_termia_connection_dot", None)
        if connection_dot is not None:
            markup = f'<span foreground="{color}">●</span>'
            if connection_dot.get_label() != markup:
                connection_dot.set_markup(markup)
            if connection_dot.get_tooltip_text() != tooltip:
                connection_dot.set_tooltip_text(tooltip)
                connection_dot.update_property([Gtk.AccessibleProperty.LABEL], [state])

    def build_terminal_pane(self, toolbar: Gtk.Widget, terminal: Vte.Terminal) -> Gtk.Box:
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        pane.add_css_class("termia-terminal-pane")
        pane.append(toolbar)
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)
        overlay.set_child(self.wrap_terminal_in_scroller(terminal))
        hide_bar_button = toolbar.get_last_child()
        options = Gtk.MenuButton(icon_name="view-more-symbolic")
        options.add_css_class("termia-status-options")
        options.set_size_request(-1, 18)
        options_label = self.t("terminal_status_options")
        options.set_tooltip_text(options_label)
        options.update_property(
            [Gtk.AccessibleProperty.LABEL], [options_label],
        )
        lock_button = Gtk.Button()
        lock_button.add_css_class("termia-status-hide")
        lock_button.add_css_class("termia-input-lock")
        lock_button.set_size_request(-1, 18)
        self.set_status_button_action(
            lock_button, self.t("lock_terminal_input"), "changes-allow-symbolic",
        )
        lock_button.connect(
            "clicked", TerminalSessionsMixin.on_toggle_terminal_input_lock,
            weakref.ref(self), terminal.weak_ref(),
        )
        minimize_button = Gtk.Button(sensitive=False)
        minimize_button.add_css_class("termia-status-hide")
        minimize_button.set_size_request(-1, 18)
        self.set_status_button_action(
            minimize_button, self.t("minimize_terminal_pane"), "window-minimize-symbolic",
        )
        host_ref, terminal_ref = weakref.ref(self), terminal.weak_ref()
        minimize_button.connect("clicked", TerminalSessionsMixin.on_minimize_terminal, host_ref, terminal_ref)
        toolbar._termia_minimize_button = minimize_button
        fold_button = Gtk.Button(visible=False)
        fold_button.add_css_class("termia-status-hide")
        fold_button.set_size_request(-1, 18)
        fold_button.connect("clicked", TerminalSessionsMixin.on_toggle_detached_pane_content, host_ref, terminal_ref)
        toolbar._termia_fold_button = fold_button
        popover = Gtk.PopoverMenu.new_from_model(Gio.Menu())
        toolbar._termia_terminal_options_popover = popover
        options.set_popover(popover)
        toolbar.insert_child_after(options, toolbar.get_first_child())
        toolbar.insert_child_after(lock_button, hide_bar_button.get_prev_sibling())
        toolbar.insert_child_after(minimize_button, hide_bar_button.get_prev_sibling())
        toolbar.insert_child_after(fold_button, minimize_button)
        reveal = Gtk.Button()
        reveal.add_css_class("termia-status-reveal")
        reveal.set_size_request(-1, 18)
        self.set_status_button_action(reveal, self.t("show_session_status_bar"), "pan-down-symbolic")
        reveal_container = Gtk.Box()
        reveal_container.add_css_class("termia-status-reveal-container")
        reveal_container.set_halign(Gtk.Align.END)
        reveal_container.set_valign(Gtk.Align.START)
        reveal_container.set_visible(self.store.data.terminal.show_status_bar_button)
        reveal_container.append(reveal)
        overlay.add_overlay(reveal_container)
        toolbar.bind_property(
            "visible", reveal, "visible",
            GObject.BindingFlags.SYNC_CREATE | GObject.BindingFlags.INVERT_BOOLEAN,
        )
        reveal.connect(
            "clicked", TerminalSessionsMixin.on_show_pane_status_bar,
            weakref.ref(self), weakref.ref(terminal),
        )
        pane.append(overlay)
        pane.set_hexpand(True)
        pane.set_vexpand(True)
        return pane

    @staticmethod
    def on_toggle_terminal_input_lock(button, host_ref, terminal_ref) -> None:
        host, terminal = host_ref(), terminal_ref()
        if host is None or terminal is None or host.shutdown_in_progress:
            return
        for session in host.session_registry.sessions():
            pane = session.pane_for_terminal(terminal)
            if pane is None or pane.retired:
                continue
            pane.input_locked = not pane.input_locked
            terminal.set_input_enabled(not pane.input_locked)
            if pane.input_locked:
                button.add_css_class("termia-input-locked")
                label, icon = host.t("unlock_terminal_input"), "changes-prevent-symbolic"
            else:
                button.remove_css_class("termia-input-locked")
                label, icon = host.t("lock_terminal_input"), "changes-allow-symbolic"
            TerminalSessionsMixin.set_status_button_action(button, label, icon)
            return

    @staticmethod
    def on_minimize_terminal(_event, host_ref, terminal_ref) -> None:
        host, terminal = host_ref(), terminal_ref()
        if host is None or terminal is None or host.shutdown_in_progress:
            return
        for session in host.session_registry.sessions():
            pane = session.pane_for_terminal(terminal)
            if pane is not None:
                host.minimize_terminal_pane(session, pane)
                return

    def minimize_terminal_pane(self, session: TerminalSession, pane: TerminalPane) -> bool:
        if (self.shutdown_in_progress or session.detached_window is not None or pane.minimized or pane.retired
                or self.session_registry.get(session.id) is not session
                or session.pane_for_terminal(pane.terminal) is not pane
                or not any(other is not pane and not other.minimized and not other.retired
                           for other in session.panes.values())):
            return False
        pane.minimized = True
        self.update_minimized_terminal_panes(session, highlight=True)
        self.focus_visible_session_terminal(session)
        return True

    def restore_minimized_terminal_pane(self, session: TerminalSession, pane: TerminalPane) -> None:
        if (self.shutdown_in_progress or not pane.minimized or pane.retired
                or self.session_registry.get(session.id) is not session
                or session.pane_for_terminal(pane.terminal) is not pane):
            return
        pane.minimized = False
        self.update_minimized_terminal_panes(session)
        self.set_active_session(session.id)
        pane.terminal.grab_focus()

    def update_minimized_terminal_panes(self, session: TerminalSession, *, highlight: bool = False) -> None:
        panes = tuple(pane for pane in session.panes.values() if not pane.retired)
        if panes and all(pane.minimized for pane in panes):
            panes[0].minimized = False
        hidden = {pane.container for pane in panes if pane.minimized}
        root = session.page.get_first_child()
        if root is not None:
            self.update_minimized_split_visibility(root, hidden)
        self.update_terminal_minimize_buttons(session)
        self.update_minimized_panes_menu(session, highlight=highlight)

    def update_terminal_minimize_buttons(self, session: TerminalSession) -> None:
        enabled = session.detached_window is None and sum(
            not pane.minimized and not pane.retired for pane in session.panes.values()
        ) > 1
        window = session.detached_window
        detached_pane = isinstance(window, Gtk.Window) and window.has_css_class(DETACHED_PANE_WINDOW_CLASS)
        for pane in session.panes.values():
            button = getattr(pane.status_bar, "_termia_minimize_button", None)
            if button is not None:
                button.set_visible(not detached_pane)
                button.set_sensitive(enabled and not pane.minimized)
            self.update_detached_pane_controls(
                pane.status_bar, detached_pane and pane.terminal is session.terminal and not pane.retired,
            )
            fold_button = getattr(pane.status_bar, "_termia_fold_button", None)
            if isinstance(fold_button, Gtk.Button):
                was_detached_pane = fold_button.get_visible()
                fold_button.set_visible(detached_pane and not pane.retired)
                self.update_detached_pane_fold_button(
                    pane, folded=(getattr(window, "termia_expanded_size", None) is not None
                                  and not getattr(window, "termia_unfolding", False)),
                )
                if detached_pane or was_detached_pane:
                    self.update_pane_status_bar_reveal(pane, self.pane_visual_appearance(pane))

    def update_detached_pane_fold_button(self, pane: TerminalPane, *, folded: bool) -> None:
        key = "restore_detached_pane_content" if folded else "fold_detached_pane_content"
        icon = "view-restore-symbolic" if folded else "go-top-symbolic"
        self.set_status_button_action(pane.status_bar._termia_fold_button, self.t(key), icon)

    @staticmethod
    def on_toggle_detached_pane_content(_button, host_ref, terminal_ref) -> None:
        host, terminal = host_ref(), terminal_ref()
        if host is None or terminal is None or host.shutdown_in_progress:
            return
        for session in host.session_registry.sessions():
            if not is_detached_pane_session(session):
                continue
            pane = session.pane_for_terminal(terminal)
            if pane is None or pane.retired:
                continue
            window = session.detached_window
            unfold = (getattr(window, "termia_expanded_size", None) is not None
                      and not getattr(window, "termia_unfolding", False))
            host.fold_detached_pane_content(session, pane, unfold=unfold)
            return

    @staticmethod
    def update_detached_pane_controls(toolbar: Gtk.Box, enabled: bool) -> None:
        TerminalSessionsMixin.set_pane_drag_mode(toolbar, detached=enabled)
        status_label = getattr(toolbar, "_termia_status_label", None)
        controls = getattr(toolbar, "_termia_detached_pane_controls", None)
        if status_label is None or enabled == (controls is not None):
            return

        if enabled:
            handles = []
            for content in (status_label, toolbar._termia_status_metadata):
                parent = content.get_parent()
                previous = content.get_prev_sibling()
                handle = Gtk.WindowHandle(hexpand=content.get_hexpand())
                parent.remove(content)
                handle.set_child(content)
                parent.insert_child_after(handle, previous)
                handles.append(handle)
            buttons = Gtk.Box(css_name="windowcontrols", homogeneous=True)
            buttons.add_css_class("end")
            hide_bar_button = toolbar._termia_hide_bar_button
            toolbar.insert_child_after(buttons, hide_bar_button.get_prev_sibling())
            # The outer row owns the theme's spacing and end margin. Each
            # action keeps its slot when GTK removes native maximize on fold.
            slot_style = Gtk.CssProvider()
            slot_style.load_from_string("windowcontrols { margin: 0; padding: 0; }")

            def native_control(action: str) -> Gtk.WindowControls:
                group = Gtk.WindowControls(side=Gtk.PackType.END, decoration_layout=f":{action}")
                group.get_style_context().add_provider(slot_style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
                return group

            buttons.append(native_control("minimize"))
            slot = Gtk.Stack()
            buttons.append(slot)
            slot.add_named(native_control("maximize"), "native")
            maximize = Gtk.Button(icon_name="window-maximize-symbolic", sensitive=False, valign=Gtk.Align.CENTER)
            maximize.set_tooltip_text(GLib.dgettext("gtk40", "Maximize"))
            maximize.add_css_class("titlebutton")
            maximize.add_css_class("maximize")
            maximize.add_css_class("termia-folded-maximize")
            provider = Gtk.CssProvider()
            provider.load_from_string(
                ".termia-folded-maximize { min-width: 0; min-height: 0; padding: 0; "
                "border: 0; box-shadow: none; background: transparent; }"
            )
            maximize.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            slot.add_named(maximize, "disabled")
            buttons.append(native_control("close"))
            window = toolbar.get_root()
            if isinstance(window, Gtk.Window):
                window.bind_property("resizable", slot, "visible-child-name", GObject.BindingFlags.SYNC_CREATE,
                                     lambda _binding, allowed: "native" if allowed else "disabled")
            toolbar._termia_detached_pane_controls = (*handles, buttons)
        else:
            text_handle, metadata_handle, buttons = controls
            for handle in (text_handle, metadata_handle):
                parent = handle.get_parent()
                previous = handle.get_prev_sibling()
                content = handle.get_child()
                handle.set_child(None)
                parent.remove(handle)
                parent.insert_child_after(content, previous)
            toolbar.remove(buttons)
            toolbar._termia_detached_pane_controls = None

    @staticmethod
    def set_pane_drag_mode(toolbar: Gtk.Box, *, detached: bool) -> None:
        # Preserve the original full-bar drag for attached panes. Only a
        # detached split needs a separate grip for docking versus window move.
        dot = getattr(toolbar, "_termia_connection_dot", None)
        if isinstance(dot, Gtk.Widget):
            dot.set_cursor_from_name("grab" if detached else None)
        for attribute, active in (("_termia_bar_drag_source", not detached),
                                  ("_termia_dot_drag_source", detached)):
            source = getattr(toolbar, attribute, None)
            if isinstance(source, Gtk.DragSource):
                phase = Gtk.PropagationPhase.CAPTURE if active else Gtk.PropagationPhase.NONE
                source.set_propagation_phase(phase)

    def update_minimized_split_visibility(self, widget: Gtk.Widget, hidden: set[Gtk.Widget]) -> bool:
        if not isinstance(widget, Gtk.Paned):
            visible = widget not in hidden
            widget.set_visible(visible)
            return visible
        start, end = widget.get_start_child(), widget.get_end_child()
        if start is None or end is None:
            return widget.get_visible()
        had_both = start.get_visible() and end.get_visible()
        saved = getattr(widget, "_termia_minimized_split_ratio", None)
        horizontal = widget.get_orientation() == Gtk.Orientation.HORIZONTAL
        size = widget.get_width() if horizontal else widget.get_height()
        position = widget.get_position()
        start_visible = self.update_minimized_split_visibility(start, hidden)
        end_visible = self.update_minimized_split_visibility(end, hidden)
        widget.set_visible(start_visible or end_visible)
        if start_visible and end_visible and saved is not None:
            widget._termia_minimized_split_ratio = None
            self.restore_workspace_split_position(widget, saved, preserve_edges=True)
        elif had_both and not (start_visible and end_visible) and saved is None and size > 0:
            widget._termia_minimized_split_ratio = position / size
        return start_visible or end_visible

    @staticmethod
    def on_show_pane_status_bar(_button, host_ref, terminal_ref) -> None:
        host, terminal = host_ref(), terminal_ref()
        if host is None or terminal is None or getattr(host, "shutdown_in_progress", False):
            return
        for session in host.session_registry.sessions():
            pane = session.pane_for_terminal(terminal)
            if pane is not None and not pane.retired:
                host.set_pane_status_bar_visibility(pane, True)
                terminal.grab_focus()
                return

    def build_terminal_page(self, pane: Gtk.Widget) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.append(pane)
        page.set_hexpand(True)
        page.set_vexpand(True)
        return page

    def create_terminal_session(
        self,
        title: str,
        server_id: str | None,
        *,
        toolbar_margins: bool = False,
        local_profile_id: str | None = None,
        title_locked: bool = False,
    ) -> tuple[TerminalSession, Gtk.Button]:
        session_id = str(uuid4())
        terminal = self.create_configured_terminal()
        toolbar, status_label, timer_label, focus_button, disconnect_button = self.build_session_status_bar(
            include_margins=toolbar_margins
        )
        pane_container = self.build_terminal_pane(toolbar, terminal)
        page = self.build_terminal_page(pane_container)
        tab_label = self.build_tab_label(title, session_id, page)
        session = TerminalSession(
            id=session_id,
            server_id=server_id,
            title=title,
            terminal=terminal,
            page=page,
            tab_label=tab_label,
            status_label=status_label,
            timer_label=timer_label,
            disconnect_button=disconnect_button,
            status_bar=toolbar,
            started_at=time.monotonic(),
            local_profile_id=local_profile_id,
            title_locked=title_locked,
        )
        session.panes[id(terminal)] = TerminalPane(
            id=session_id,
            terminal=terminal,
            container=pane_container,
            status_label=status_label,
            timer_label=timer_label,
            disconnect_button=disconnect_button,
            status_bar=toolbar,
            title=title,
            started_at=session.started_at,
            server_id=server_id,
            local_profile_id=local_profile_id,
        )
        TerminalSessionsMixin.apply_pane_appearance(self, session.panes[id(terminal)])
        self.configure_pane_reorder(session, session.panes[id(terminal)])
        self.update_pane_status(session.panes[id(terminal)], "")
        session.active_terminal_ids.add(id(terminal))
        log_event(
            "session.created",
            session_id=session.id,
            pane_id=session.id,
            kind="ssh" if server_id is not None else "local",
        )
        return session, focus_button

    def open_process_terminal_tab(
        self,
        title: str,
        command: list[str],
        server_id: str | None,
        envv: list[str] | None = None,
        working_directory: str | None = None,
        local_profile_id: str | None = None,
        title_locked: bool = False,
        initial_command: str = "",
        split_layout: str = "none",
    ) -> TerminalSession | None:
        if not self.can_open_terminal_tabs():
            return None
        session, focus_button = self.create_terminal_session(
            title,
            server_id,
            local_profile_id=local_profile_id,
            title_locked=title_locked,
        )
        terminal = session.terminal
        pane = session.pane_for_terminal(terminal)
        self.connect_pane_action(pane, focus_button, "clicked", self.on_hide_pane_status_bar, terminal)
        self.connect_pane_action(pane, session.disconnect_button, "clicked", self.on_request_disconnect_pane, terminal)
        self.configure_terminal_interactions(terminal, session)
        self.session_registry.register(session)
        self.add_session_to_main_view(session)
        self.update_local_session_directory_title(session)
        terminal.grab_focus()
        self.store.record_history_start(session, "local")
        try:
            child_process = self.spawn_local_terminal_process(
                pane,
                working_directory,
                command,
                envv or build_terminal_environment(self.store.data.terminal.ls_colors),
            )
        except GLib.Error as exc:
            message = self.t("local_terminal_start_failed").format(error=exc.message)
            retry_prompt = self.t("local_terminal_retry_prompt")
            terminal.feed(f"{message}\r\n".encode())
            terminal.feed(f"{retry_prompt}\r\n".encode())
            session.connected = False
            session.pending_reconnect = True
            self.sync_root_pane_state(session)
            self.update_pane_status(pane, message)
            self.show_pane_reconnect_controls(self.pane_state(session, terminal))
            self.store.record_history_end(session, "failed", detail=exc.message)
            self.update_session_tab_title(session, self.t("tab_error_title").format(title=session.title))
            self.toast_label.set_error(message)
            return session
        session.child_process = child_process
        session.child_pid = child_process.pid
        log_event(
            "process.started",
            session_id=session.id,
            pane_id=session.id,
            kind="local",
            pid=child_process.pid,
        )
        self.sync_root_pane_state(session)
        self.update_local_session_directory_title(session)
        self.start_terminal_timer(session, terminal)
        pane.exit_handler_id = terminal.connect("child-exited", self.on_process_terminal_exited, session)
        self.update_pane_status(pane, f"PID {child_process.pid}")
        self.apply_split_layout(session, split_layout, fallback_working_directory=working_directory)
        self.schedule_initial_local_command(pane, initial_command)
        return session

    def schedule_initial_local_command(self, pane: TerminalPane, command: str) -> None:
        pane.cancel_initial_local_command()
        command = command.strip()
        process = pane.child_process
        if not command or process is None:
            return

        def send() -> bool:
            if pane.initial_local_command_source_id != source_id:
                return GLib.SOURCE_REMOVE
            pane.initial_local_command_source_id = None
            observation = process.exit_observation
            if (
                pane.child_process is process
                and pane.connected
                and not pane.retired
                and not pane.input_locked
                and not pane.disconnect_requested
                and not getattr(self, "shutdown_in_progress", False)
                and (observation is None or observation.snapshot is None)
            ):
                pane.terminal.feed_child(f"{command}\n".encode())
            return GLib.SOURCE_REMOVE

        source_id = GLib.timeout_add(INITIAL_LOCAL_COMMAND_DELAY_MS, send)
        pane.initial_local_command_source_id = source_id

    def on_process_terminal_exited(self, terminal: Vte.Terminal, _status: int, session: TerminalSession) -> None:
        self.mark_terminal_inactive(terminal, session)
        pane = self.pane_state(session, terminal)
        self.session_observer.pane_finished(session)
        self.clear_terminal_process_state(session, terminal, pane)
        self.session_observer.flush()
        clean_exit = self.child_status_successful(_status)
        result = "disconnected" if pane.disconnect_requested else ("closed" if clean_exit else "failed")
        log_event(
            "process.exited",
            session_id=session.id,
            pane_id=pane.id,
            kind="local",
            status=_status,
            result=result,
        )
        self.store.record_history_end(self.root_history_owner(session), result)
        pane.connected = False
        if getattr(pane, "retired", False):
            pane.release_exit_handler()
        if getattr(self, "shutdown_in_progress", False):
            return
        self.update_pane_status(pane)
        pane.disconnect_button.set_sensitive(False)
        if not pane.disconnect_requested and clean_exit and session.active_terminal_ids:
            self.remove_terminal_pane_if_split(terminal, session)
            return
        session.connected = bool(session.active_terminal_ids)
        if pane.disconnect_requested:
            self.finish_disconnected_root_pane_exit(session, terminal)
            return
        if len(session.panes) > 1 and not clean_exit:
            self.mark_pane_for_reconnect(session, pane, self.t("local_terminal_closed").format(title=pane.title))
            return
        if clean_exit:
            if self.should_close_tab_after_terminal_exit(session):
                self.close_tab(session.id, session.page, disconnect=False)
                self.toast_label.set_label(self.t("local_terminal_closed").format(title=session.title))
                return
            self.remove_terminal_pane_if_split(terminal, session)
            self.update_pane_status(pane, self.t("session_closed_status").format(title=session.title))
            self.update_session_tab_title(session, self.t("tab_closed_title").format(title=session.title))

    def can_open_terminal_tabs(self, requested_tabs: int = 1) -> bool:
        if requested_tabs <= 0:
            return True
        open_tabs = len(self.session_registry.sessions())
        if open_tabs + requested_tabs <= MAX_OPEN_TABS:
            return True
        self.toast_label.set_warning(
            self.t("global_tab_limit_exceeded").format(
                limit=MAX_OPEN_TABS,
                open=open_tabs,
                requested=requested_tabs,
            )
        )
        return False

    def open_terminal_tab(
        self,
        server: Server,
        *,
        split_layout: str | None = None,
    ) -> TerminalSession | None:
        if not self.can_open_terminal_tabs():
            return None
        session, focus_button = self.create_terminal_session(server.name, server.id, toolbar_margins=True)
        pane = session.pane_for_terminal(session.terminal)
        self.connect_pane_action(pane, focus_button, "clicked", self.on_hide_pane_status_bar, session.terminal)
        self.connect_pane_action(pane, session.disconnect_button, "clicked", self.on_request_disconnect_pane, session.terminal)
        self.configure_terminal_interactions(session.terminal, session)
        self.session_registry.register(session)
        self.add_session_to_main_view(session)

        self.start_ssh_session(
            server,
            session,
            split_layout=split_layout if split_layout is not None else server.split_layout,
        )
        return session

    def duplicate_session(self, session: TerminalSession) -> None:
        if session.server_id is not None:
            server = find_server(self.store.data.servers, session.server_id)
            if server is not None:
                self.open_terminal_tab(server)
            return
        self.on_open_local_terminal(None)

    def open_workspace(self, workspace: Workspace) -> None:
        pane_count = workspace_total_pane_count(workspace.tabs)
        log_event("workspace.open_requested", workspace_id=workspace.id, panes=pane_count)
        if pane_count > MAX_WORKSPACE_PANES:
            self.toast_label.set_warning(
                self.t("workspace_pane_limit_exceeded").format(
                    count=pane_count,
                    limit=MAX_WORKSPACE_PANES,
                )
            )
            return
        layouts = workspace_tab_layouts(workspace.tabs)
        if not self.can_open_terminal_tabs(len(layouts)):
            return
        self.open_workspace_tabs(workspace)

    def open_workspace_tabs(self, workspace: Workspace) -> None:
        opened_tabs = 0
        skipped_tabs = 0
        for tab in normalized_workspace_tabs(workspace.tabs):
            layout = tab["layout"]
            if not self.workspace_layout_available(layout):
                skipped_tabs += 1
                continue
            root = workspace_root_pane(layout)
            if root is None:
                skipped_tabs += 1
                continue
            session = self.open_workspace_root(root)
            if session is None:
                skipped_tabs += 1
                continue
            self.restore_workspace_node(session, session.terminal, layout)
            self.restore_workspace_tab_title(session, tab.get("title"))
            opened_tabs += 1
        if opened_tabs:
            self.toast_label.set_label(
                self.t("workspace_opened").format(name=workspace.name, count=opened_tabs)
            )
        else:
            self.toast_label.set_warning(
                self.t("workspace_no_available_tabs").format(name=workspace.name)
            )
        if opened_tabs and skipped_tabs:
            self.toast_label.set_label(
                self.t("workspace_opened_with_skipped_tabs").format(
                    name=workspace.name,
                    count=opened_tabs,
                    skipped=skipped_tabs,
                )
            )
        log_event(
            "workspace.open_finished",
            workspace_id=workspace.id,
            opened_tabs=opened_tabs,
            skipped_tabs=skipped_tabs,
        )

    def restore_session_snapshot(self, tabs: list[dict[str, object]]) -> None:
        """Reopen the last session from safe connection references."""
        capacity = max(0, MAX_OPEN_TABS - len(self.session_registry.sessions()))
        opened_tabs = 0
        skipped_tabs = 0
        limited_tabs = 0
        for tab in normalized_workspace_tabs(tabs):
            if opened_tabs >= capacity:
                limited_tabs += 1
                continue
            layout = tab["layout"]
            if not self.workspace_layout_available(layout):
                skipped_tabs += 1
                continue
            root = workspace_root_pane(layout)
            if root is None:
                skipped_tabs += 1
                continue
            session = self.open_workspace_root(root)
            if session is None:
                skipped_tabs += 1
                continue
            self.restore_workspace_node(session, session.terminal, layout)
            self.restore_workspace_tab_title(session, tab.get("title"))
            opened_tabs += 1

        if opened_tabs:
            self.toast_label.set_label(self.t("sessions_restored").format(count=opened_tabs))
        else:
            self.toast_label.set_label(self.t("sessions_not_restored"))
        if opened_tabs and skipped_tabs:
            self.toast_label.set_label(
                self.t("sessions_restored_with_skipped").format(
                    count=opened_tabs,
                    skipped=skipped_tabs,
                )
            )
        if limited_tabs:
            self.toast_label.set_warning(
                self.t("session_restore_tab_limit").format(skipped=limited_tabs, limit=MAX_OPEN_TABS)
            )

    def workspace_layout_available(self, node: dict[str, object]) -> bool:
        if not workspace_layout_is_valid(node) or workspace_pane_count(node) > MAX_TERMINAL_PANES:
            return False
        if node["type"] == "pane":
            connection_type = node["connection_type"]
            connection_id = node["connection_id"]
            if connection_type == "server":
                return find_server(self.store.data.servers, str(connection_id)) is not None
            return not connection_id or find_local_terminal_profile(
                self.store.data.local_terminals,
                str(connection_id),
            ) is not None
        return self.workspace_layout_available(node["start"]) and self.workspace_layout_available(node["end"])

    def open_workspace_root(self, node: dict[str, object]) -> TerminalSession | None:
        connection_type = node["connection_type"]
        connection_id = str(node["connection_id"])
        if connection_type == "server":
            server = find_server(self.store.data.servers, connection_id)
            return self.open_terminal_tab(server, split_layout="none") if server is not None else None
        profile = find_local_terminal_profile(self.store.data.local_terminals, connection_id) if connection_id else None
        working_directory = self.available_workspace_working_directory(node)
        if working_directory is None:
            return self.open_local_terminal_profile(profile, split_layout="none")
        return self.open_local_terminal_profile(
            profile,
            split_layout="none",
            working_directory_override=working_directory,
        )

    @staticmethod
    def available_workspace_working_directory(node: dict[str, object]) -> str | None:
        working_directory = node.get("working_directory")
        if not isinstance(working_directory, str):
            return None
        path = Path(working_directory)
        if not path.is_absolute() or not path.is_dir() or not os.access(path, os.X_OK):
            return None
        return str(path)

    def restore_workspace_tab_title(self, session: TerminalSession, title: object) -> None:
        if not isinstance(title, str) or not title.strip():
            return
        session.title = title.strip()
        session.title_locked = True
        pane = session.pane_for_terminal(session.terminal)
        if pane is not None:
            pane.title = session.title
        self.update_session_tab_title(session, session.title)
        self.sync_window_title_with_visible_session()

    def restore_workspace_node(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
        node: dict[str, object],
    ) -> None:
        if node["type"] == "pane":
            return
        orientation = node["orientation"]
        direction = "right" if orientation == "horizontal" else "down"
        new_terminal = self.split_terminal_pane(
            session,
            terminal,
            direction,
            preserve_ancestor_positions=False,
        )
        if new_terminal is None:
            return
        end = node["end"]
        end_root = workspace_root_pane(end)
        if end_root is None or not self.start_workspace_pane(session, new_terminal, terminal, end_root):
            self.discard_unstarted_split_pane(session, new_terminal)
            return
        paned = self.terminal_pane_container(session, new_terminal).get_parent()
        self.restore_workspace_node(session, terminal, node["start"])
        self.restore_workspace_node(session, new_terminal, end)
        if isinstance(paned, Gtk.Paned):
            self.restore_workspace_split_position(paned, float(node.get("position", 0.5)))

    def start_workspace_pane(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
        source_terminal: Vte.Terminal,
        node: dict[str, object],
    ) -> bool:
        connection_type = node["connection_type"]
        connection_id = str(node["connection_id"])
        if connection_type == "server":
            server = find_server(self.store.data.servers, connection_id)
            if server is None:
                return False
            self.start_ssh_split_terminal(session, terminal, server, announce=False)
            return True
        profile = find_local_terminal_profile(self.store.data.local_terminals, connection_id) if connection_id else None
        working_directory = self.available_workspace_working_directory(node)
        self.start_local_split_terminal(
            session,
            terminal,
            source_terminal,
            profile=profile,
            working_directory_override=working_directory,
        )
        return True

    def restore_workspace_split_position(
        self, paned: Gtk.Paned, ratio: float, *, preserve_edges: bool = False,
    ) -> None:
        minimum, maximum = (0.0, 1.0) if preserve_edges else (0.1, 0.9)
        clamped_ratio = max(minimum, min(ratio, maximum))
        handlers: list[int] = []
        applied = {"done": False}

        def apply_position(current: Gtk.Paned, *_args: object) -> bool:
            if applied["done"]:
                return GLib.SOURCE_REMOVE
            if not current.get_mapped() or current.get_property("max-position") <= 0:
                return GLib.SOURCE_REMOVE
            size = current.get_width() if current.get_orientation() == Gtk.Orientation.HORIZONTAL else current.get_height()
            if size <= 0:
                return GLib.SOURCE_REMOVE
            current.set_position(round(size * clamped_ratio))
            applied["done"] = True
            for handler_id in handlers:
                current.disconnect(handler_id)
            handlers.clear()
            return GLib.SOURCE_REMOVE

        def apply_after_mapping(current: Gtk.Paned, *_args: object) -> None:
            GLib.idle_add(apply_position, current)

        handlers.append(paned.connect("map", apply_after_mapping))
        handlers.append(paned.connect("notify::max-position", apply_position))
        GLib.idle_add(apply_position, paned)

    def start_ssh_session(self, server: Server, session: TerminalSession, *, split_layout: str = "none") -> None:
        # A saved profile can be edited while the host-key lookup is pending.
        server = replace(server)
        terminal = session.terminal
        root_pane = self.pane_state(session, terminal)
        root_pane.ssh_endpoint = None
        session.started_at = time.monotonic()
        session.duration_recorded = False
        session.disconnect_requested = False
        session.pending_reconnect = False
        session.child_pid = None
        session.child_process = None
        session.connected = True
        session.active_terminal_ids.add(id(terminal))
        self.sync_root_pane_state(session)
        self.set_status_button_action(session.disconnect_button, self.t("disconnect"), visible=False)
        session.disconnect_button.set_sensitive(True)
        self.update_pane_status(root_pane, "")
        try:
            host = validated_ssh_host(server.host, server.user, server.port)
        except InvalidSshEndpoint:
            message = self.t("ssh_invalid_endpoint")
            terminal.feed(f"{message}\r\n".encode())
            self.mark_session_for_reconnect(session, message)
            return
        self.store.record_history_start(self.root_history_owner(session), "ssh", server)

        ssh_path = GLib.find_program_in_path("ssh")
        if ssh_path is None:
            message = self.t("ssh_missing")
            terminal.feed(f"{message}\r\n".encode())
            self.store.record_history_end(self.root_history_owner(session), "failed", detail=message)
            self.mark_session_for_reconnect(session, message)
            return

        if server.password:
            generation = root_pane.timer_generation
            inspect_known_host_async(
                host,
                server.port,
                lambda known: self.finish_start_ssh_session(server, session, split_layout, ssh_path, known)
                if root_pane.timer_generation == generation else None,
            )
            return
        self.finish_start_ssh_session(server, session, split_layout, ssh_path, False)

    def finish_start_ssh_session(
        self,
        server: Server,
        session: TerminalSession,
        split_layout: str,
        ssh_path: str,
        known_host: bool,
    ) -> None:
        root_pane = session.pane_for_terminal(session.terminal)
        if (
            self.session_registry.get(session.id) is not session
            or session.disconnect_requested
            or root_pane is None
            or root_pane.disconnect_requested
        ):
            return
        terminal = session.terminal
        use_sshpass = bool(server.password and known_host)
        envv = build_terminal_environment(self.store.data.terminal.ls_colors)
        if server.password and not known_host:
            message = self.t("ssh_fingerprint_manual")
            terminal.feed(f"{message}\r\n\r\n".encode())
            self.toast_label.set_label(message)
        if use_sshpass:
            sshpass_path = GLib.find_program_in_path("sshpass")
            if sshpass_path is None:
                message = self.t("sshpass_missing")
                terminal.feed(f"{message}\r\n".encode())
                self.store.record_history_end(self.root_history_owner(session), "failed", detail=message)
                self.mark_session_for_reconnect(session, message)
                return
            command = build_ssh_command(server, ssh_path, sshpass_path=sshpass_path)
            display_command = build_ssh_command(
                server,
                ssh_path,
                sshpass_path=sshpass_path,
                include_startup_command=False,
            )
        else:
            command = build_ssh_command(server, ssh_path)
            display_command = build_ssh_command(server, ssh_path, include_startup_command=False)
        terminal.feed(
            f"{self.t('ssh_connecting_command').format(command=' '.join(display_command))}\r\n\r\n".encode()
        )
        terminal.grab_focus()
        try:
            child_process = spawn_terminal_process(
                terminal, None, command, envv, ssh_password=server.password if use_sshpass else "",
            )
        except GLib.Error as exc:
            message = self.t("ssh_start_failed").format(error=exc.message)
            terminal.feed(f"{message}\r\n".encode())
            self.store.record_history_end(self.root_history_owner(session), "failed", detail=exc.message)
            self.mark_session_for_reconnect(session, self.t("ssh_start_failed_toast").format(name=server.name))
            return

        session.child_process = child_process
        session.child_pid = child_process.pid
        root_pane.ssh_endpoint = self.ssh_endpoint(server)
        log_event(
            "process.started",
            session_id=session.id,
            pane_id=session.id,
            kind="ssh",
            pid=child_process.pid,
        )
        self.sync_root_pane_state(session)
        self.start_terminal_timer(session, terminal)
        root_pane.release_exit_handler()
        root_pane.exit_handler_id = terminal.connect(
            "child-exited", self.on_terminal_exited, server.name, session,
        )
        self.session_observer.connection_started(server.id)
        self.update_pane_status(root_pane, f"PID {child_process.pid}")
        self.apply_split_layout(session, split_layout, server=server)
        self.toast_label.set_label(self.t("session_opened").format(title=session.title))

    def mark_session_for_reconnect(self, session: TerminalSession, toast: str) -> None:
        session.connected = False
        session.pending_reconnect = True
        session.active_terminal_ids.discard(id(session.terminal))
        self.sync_root_pane_state(session)
        # The root is disconnected, but live siblings still require confirmation on tab close.
        session.connected = bool(session.active_terminal_ids)
        self.update_pane_status(self.pane_state(session, session.terminal), toast)
        self.show_pane_reconnect_controls(self.pane_state(session, session.terminal))
        self.toast_label.set_error(toast)
        prompt = f"  {self.t('reconnect_prompt')}  "
        session.terminal.feed(f"\r\n\x1b[1;30;48;2;255;213;79m{prompt}\x1b[0m\r\n".encode())
        self.update_session_tab_title(session, self.t("tab_error_title").format(title=session.title))
        log_event("session.reconnect_pending", session_id=session.id, pane_id=session.id, kind="ssh")

    def reconnect_session(self, session: TerminalSession) -> None:
        if not session.pending_reconnect or session.server_id is None:
            return
        server = find_server(self.store.data.servers, session.server_id)
        if server is None:
            session.pending_reconnect = False
            self.toast_label.set_error(self.t("server_reconnect_missing"))
            return
        self.reset_pane_connection_attempt(session)
        self.reset_pane_connection_attempt(self.pane_state(session, session.terminal))
        self.update_session_tab_title(session, session.title)
        self.start_ssh_session(server, session)

    def retry_local_terminal_session(self, session: TerminalSession) -> None:
        if not session.pending_reconnect or session.server_id is not None:
            return
        profile = find_local_terminal_profile(self.store.data.local_terminals, session.local_profile_id)
        self.reset_pane_connection_attempt(session)
        self.reset_pane_connection_attempt(self.pane_state(session, session.terminal))
        session.active_terminal_ids.add(id(session.terminal))
        self.update_session_tab_title(session, session.title)
        self.start_local_split_terminal(session, session.terminal, session.terminal, profile=profile)

    def mark_pane_for_reconnect(
        self,
        session: TerminalSession,
        pane: TerminalPane,
        toast: str,
    ) -> None:
        pane.connected = False
        pane.pending_reconnect = True
        self.update_pane_status(pane, toast)
        if pane.terminal is session.terminal:
            session.pending_reconnect = True
        self.show_pane_reconnect_controls(pane)
        session.active_terminal_ids.discard(id(pane.terminal))
        session.connected = bool(session.active_terminal_ids)
        prompt = f"  {self.t('reconnect_prompt')}  "
        pane.terminal.feed(f"\r\n\x1b[1;30;48;2;255;213;79m{prompt}\x1b[0m\r\n".encode())
        self.toast_label.set_error(toast)
        log_event(
            "session.reconnect_pending",
            session_id=session.id,
            pane_id=pane.id,
            kind="ssh" if pane.server_id is not None else "local",
        )

    def show_pane_reconnect_controls(self, pane: TerminalPane) -> None:
        pane.status_bar.set_visible(True)
        self.set_status_button_action(pane.disconnect_button, self.t("close"), visible=False)
        pane.disconnect_button.set_sensitive(True)

    def reset_pane_connection_attempt(self, pane: TerminalPane | TerminalSession) -> None:
        if isinstance(pane, TerminalPane):
            pane.cancel_initial_local_command()
            pane.timer_generation += 1
            pane.ssh_endpoint = None
        pane.pending_reconnect = False
        pane.disconnect_requested = False
        self.set_status_button_action(pane.disconnect_button, self.t("disconnect"), visible=False)
        pane.disconnect_button.set_sensitive(True)
        pane.duration_recorded = False
        pane.history_start_recorded = False
        pane.history_end_recorded = False
        pane.history_kind = ""
        pane.history_started_at = ""
        pane.history_title = ""
        pane.history_server_name = ""
        pane.history_host = ""
        pane.history_user = ""
        pane.history_port = 0
        pane.child_pid = None
        pane.child_process = None

    def retry_split_pane(self, session: TerminalSession, terminal: Vte.Terminal) -> None:
        pane = self.pane_state(session, terminal)
        if not pane.pending_reconnect:
            return
        server = (
            find_server(self.store.data.servers, pane.server_id)
            if pane.server_id is not None
            else None
        )
        profile = (
            find_local_terminal_profile(self.store.data.local_terminals, pane.local_profile_id)
            if pane.local_profile_id is not None
            else None
        )
        if pane.server_id is not None and server is None:
            pane.pending_reconnect = False
            self.toast_label.set_error(self.t("server_reconnect_missing"))
            return
        self.reset_pane_connection_attempt(pane)
        session.active_terminal_ids.add(id(terminal))
        if server is not None:
            self.start_ssh_split_terminal(session, terminal, server, announce=True)
        else:
            self.start_local_split_terminal(session, terminal, terminal, profile=profile)

    def child_status_successful(self, status: int) -> bool:
        if status == 0:
            return True
        try:
            return os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0
        except ValueError:
            return False

    def ssh_status_is_clean_exit(self, status: int) -> bool:
        """Return whether an SSH child ended through its remote shell.

        OpenSSH reserves exit status 255 for local transport, authentication,
        and protocol failures. Any other normal exit status is relayed from the
        remote command or shell, including a shell that exits after its last
        command failed. Those exits must follow Termia's normal close-on-exit
        behavior rather than showing the reconnect prompt.
        """
        try:
            return os.WIFEXITED(status) and os.WEXITSTATUS(status) < 255
        except ValueError:
            return False

    def save_history_before_close(self) -> None:
        closing = []
        for session in self.session_registry.sessions():
            result = "disconnected" if session.disconnect_requested else "closed"
            closing.append((self.root_history_owner(session), result))
            for pane in session.panes.values():
                if pane.terminal is not session.terminal:
                    closing.append((pane, "disconnected" if pane.disconnect_requested else "closed"))
        self.store.record_history_ends(closing)

    @staticmethod
    def root_history_owner(session: TerminalSession) -> TerminalSession | TerminalPane:
        pane = session.pane_for_terminal(session.terminal)
        return pane if pane is not None and pane.id != session.id else session

    @staticmethod
    def connect_pane_action(pane, emitter, signal, callback, *data) -> None:
        def dispatch(*args):
            owner = pane.session_ref() if pane.session_ref is not None else None
            if owner is not None and not pane.retired:
                return callback(*args, owner, *data)
            return None

        pane.ui_signals.connect(emitter, signal, dispatch)

    def configure_terminal_interactions(self, terminal: Vte.Terminal, session: TerminalSession) -> None:
        pane = self.pane_state(session, terminal)
        pane.session_ref = weakref.ref(session)
        keys = Gtk.EventControllerKey.new()
        self.connect_pane_action(pane, keys, "key-pressed", self.on_terminal_key_pressed, terminal)
        terminal.add_controller(keys)
        focus = Gtk.EventControllerFocus.new()
        self.connect_pane_action(pane, focus, "enter", self.on_terminal_focus_enter, terminal)
        terminal.add_controller(focus)
        if isinstance(pane, TerminalPane):
            pane.ui_signals.connect(terminal, "notify::has-focus", self.on_command_completion_focus_changed, pane)
            options = getattr(pane.status_bar, "_termia_terminal_options_popover", None)
            if options is not None:
                self.connect_pane_action(pane, options, "show", self.populate_terminal_status_options_menu, terminal)
                pane.ui_signals.connect(options, "closed", self.on_native_terminal_menu_closed)
        right_click = Gtk.GestureClick.new()
        right_click.set_button(3)
        # Finish the pointer sequence before a popover takes the Wayland grab.
        self.connect_pane_action(pane, right_click, "released", self.on_terminal_right_click, terminal)
        terminal.add_controller(right_click)
        paste_state: dict[str, Any] = {}
        self.connect_pane_action(pane, terminal, "paste-clipboard", self.on_terminal_paste_requested, paste_state)
        pane.ui_signals.connect(terminal, "unrealize", self.on_terminal_paste_unrealize, paste_state)
        pane.ui_signals.connect(
            terminal, "notify::input-enabled", self.on_terminal_paste_input_changed, paste_state,
        )
        middle_click = Gtk.GestureClick.new()
        middle_click.set_button(2)
        middle_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.connect_pane_action(pane, middle_click, "pressed", self.on_terminal_primary_paste_requested, terminal, paste_state)
        terminal.add_controller(middle_click)
        self.connect_pane_action(pane, terminal, "selection-changed", self.on_terminal_selection_changed)

    def show_command_completion(self, pane: TerminalPane, status: int) -> None:
        session = pane.session_ref() if pane.session_ref is not None else None
        if (session is None or pane.retired or pane.child_process is None or pane.disconnect_requested
                or id(pane.terminal) not in session.active_terminal_ids):
            return
        root = pane.terminal.get_root()
        if not isinstance(root, Gtk.Window) or (root.is_active() and pane.terminal.has_focus()):
            return
        pane.command_completion = (time.monotonic_ns(), status)
        self.update_command_completion(session, pane)

    def on_command_completion_focus_changed(self, terminal: Vte.Terminal, _property, pane: TerminalPane) -> None:
        if pane.command_completion is None or not terminal.has_focus():
            return
        session = pane.session_ref() if pane.session_ref is not None else None
        if session is not None:
            pane.command_completion = None
            self.update_command_completion(session, pane)

    def update_command_completion(self, session: TerminalSession, pane: TerminalPane) -> None:
        status = pane.command_completion[1] if pane.command_completion is not None else None
        self.style_command_completion(pane.container, status)
        self.style_command_completion(pane.status_bar, status)
        badge = pane.status_bar._termia_completion_badge
        badge.set_label("✓" if status == 0 else "!")
        badge.set_visible(status is not None)
        if status is not None and pane.status_bar_visibility_before_completion is None:
            was_visible = pane.status_bar.get_visible()
            self.set_pane_status_bar_visibility(pane, True)
            pane.status_bar_visibility_before_completion = was_visible
        elif status is None and pane.status_bar_visibility_before_completion is not None:
            was_visible = pane.status_bar_visibility_before_completion
            pane.status_bar_visibility_before_completion = None
            self.set_pane_status_bar_visibility(pane, was_visible)
        self.update_tab_command_completion(session)

    @staticmethod
    def on_terminal_paste_input_changed(terminal: Vte.Terminal, _property, state: dict[str, Any]) -> None:
        if not terminal.get_input_enabled():
            TerminalSessionsMixin.on_terminal_paste_unrealize(terminal, state)

    @staticmethod
    def on_terminal_paste_unrealize(_terminal: Vte.Terminal, state: dict[str, Any]) -> None:
        cancellable = state.pop("cancellable", None)
        if cancellable is not None:
            cancellable.cancel()
        dialog = state.pop("dialog", None)
        if dialog is not None:
            dialog.destroy()

    def on_terminal_paste_requested(
        self, terminal: Vte.Terminal, session: TerminalSession, state: dict[str, Any]
    ) -> None:
        if not terminal.get_input_enabled():
            terminal.stop_emission_by_name("paste-clipboard")
            return
        if not self.store.data.app.confirm_multiline_paste:
            return
        terminal.stop_emission_by_name("paste-clipboard")
        self.request_protected_terminal_paste(terminal, session, state)

    def on_terminal_primary_paste_requested(
        self, gesture: Gtk.GestureClick, _presses: int, _x: float, _y: float,
        session: TerminalSession, terminal: Vte.Terminal, state: dict[str, Any],
    ) -> None:
        if not terminal.get_input_enabled():
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            return
        if not self.store.data.app.confirm_multiline_paste:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        terminal.grab_focus()
        self.request_protected_terminal_paste(terminal, session, state, primary=True)

    def paste_destination(self, pane: TerminalPane) -> Gtk.Box:
        endpoint = pane.ssh_endpoint
        remote = endpoint is not None or pane.server_id is not None
        row = Gtk.Box(spacing=12)
        icon = Gtk.Image.new_from_icon_name("network-server-symbolic" if remote else "utilities-terminal-symbolic")
        icon.set_pixel_size(24)
        row.append(icon)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        title = Gtk.Label(label=self.t("terminal_paste_target").format(name=pane.title),
                          xalign=0, ellipsize=Pango.EllipsizeMode.END, single_line_mode=True)
        title.add_css_class("heading")
        labels.append(title)
        detail = "SSH" if remote else self.t("local_terminal")
        if endpoint is not None:
            host, user, port = endpoint
            address = f"{user}@{host}" if user else host
            detail = self.t("terminal_paste_ssh").format(address=address, port=port)
        subtitle = Gtk.Label(label=detail, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        subtitle.add_css_class("dim-label")
        labels.append(subtitle)
        row.append(labels)
        return row

    def style_paste_preview(self, scroller: Gtk.ScrolledWindow, pane: TerminalPane) -> None:
        appearance = self.pane_visual_appearance(pane)
        settings = self.terminal_settings_for_appearance(appearance)
        defaults = self.store.data.terminal
        background = settings.background
        runtime = getattr(self, "retron_runtime", None)
        if runtime is not None and not (appearance and appearance.background):
            values = runtime.terminal_background()
            if values:
                background = values["background_color"]
        font = pane.terminal.get_font()
        family = font.get_family() if font else None
        size = font.get_size() / Pango.SCALE if font else 0
        css_class = f"termia-paste-{uuid4().hex}"
        scroller.add_css_class(css_class)
        provider = Gtk.CssProvider()
        provider.load_from_string(build_paste_preview_css(
            css_class, family or settings.font_family, size or settings.font_size,
            rgba_to_hex(parse_color(settings.foreground, defaults.foreground)),
            rgba_to_hex(parse_color(background, defaults.background)),
        ))

        def install(widget):
            Gtk.StyleContext.add_provider_for_display(
                widget.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 3,
            )

        def remove(widget):
            Gtk.StyleContext.remove_provider_for_display(widget.get_display(), provider)

        scroller.connect("realize", install)
        scroller.connect("unrealize", remove)

    def request_protected_terminal_paste(
        self, terminal: Vte.Terminal, session: TerminalSession,
        state: dict[str, Any], *, primary: bool = False,
    ) -> None:
        if state.get("cancellable") is not None:
            return
        pane = session.pane_for_terminal(terminal)
        root = terminal.get_root()
        if pane is None or pane.retired or not pane.connected or not isinstance(root, Gtk.Window):
            return
        owner_ref = weakref.ref(self)
        pane_ref = weakref.ref(pane)
        root_ref = weakref.ref(root)
        process = pane.child_process
        cancellable = Gio.Cancellable()
        state["cancellable"] = cancellable

        def target_is_valid() -> bool:
            current = pane_ref()
            return (
                not cancellable.is_cancelled()
                and state.get("cancellable") is cancellable
                and owner_ref() is not None
                and current is not None
                and not current.retired
                and current.connected
                and not current.pending_reconnect
                and current.child_process is process
                and root_ref() is not None
                and current.terminal.get_root() is root_ref()
                and current.terminal.get_input_enabled()
            )

        def finish_request() -> None:
            if state.get("cancellable") is cancellable:
                state.pop("cancellable", None)
                state.pop("dialog", None)

        def clipboard_ready(clipboard: Gdk.Clipboard, result: Gio.AsyncResult) -> None:
            try:
                text = clipboard.read_text_finish(result)
            except GLib.Error:
                owner = owner_ref()
                if target_is_valid() and owner is not None:
                    owner.toast_label.set_error(owner.t("terminal_paste_read_failed"))
                finish_request()
                return
            if not text or not target_is_valid():
                finish_request()
                return
            current = pane_ref()
            if "\n" not in text and "\r" not in text:
                current.terminal.grab_focus()
                current.terminal.paste_text(text)
                finish_request()
                return
            owner = owner_ref()
            dialog = DialogWindow(
                title=owner.t("terminal_paste_confirm_title"),
                transient_for=root_ref(), modal=True, destroy_with_parent=True,
            )
            dialog.set_default_size(680, 460)
            cancel, paste = owner.add_dialog_action_buttons(dialog, owner.t("paste"))
            actions = cancel.get_parent()
            actions.set_margin_top(8)
            actions.set_halign(Gtk.Align.FILL)
            count = Gtk.Label(xalign=0, hexpand=True)
            count.add_css_class("dim-label")
            actions.prepend(count)
            dialog.set_default_response(Gtk.ResponseType.OK)
            content = dialog.get_content_area()
            configure_dialog_content(content, spacing=12)
            content.append(owner.paste_destination(current))
            content.append(Gtk.Label(label=owner.t("terminal_paste_confirm_body"), wrap=True, xalign=0))
            preview = Gtk.TextView(
                editable=True, cursor_visible=True, monospace=True, accepts_tab=False,
                left_margin=16, right_margin=16, top_margin=16, bottom_margin=16,
                pixels_below_lines=4,
            )
            one_line = owner.t("terminal_paste_one_line")
            many_lines = owner.t("terminal_paste_lines")

            def update_count(buffer):
                lines = buffer.get_line_count() if buffer.get_char_count() else 0
                count.set_label(one_line if lines == 1 else many_lines.format(count=lines))

            buffer = preview.get_buffer()
            buffer.set_text(text)
            update_count(buffer)
            buffer.connect("changed", update_count)
            scroller = Gtk.ScrolledWindow()
            scroller.add_css_class("termia-terminal-paste-preview")
            owner.style_paste_preview(scroller, current)
            scroller.set_vexpand(True)
            scroller.set_child(preview)
            content.append(scroller)

            def respond(window: DialogWindow, response: int) -> None:
                valid = target_is_valid()
                target = pane_ref()
                edited_text = None
                if valid and response == Gtk.ResponseType.OK:
                    buffer = preview.get_buffer()
                    edited_text = buffer.get_text(*buffer.get_bounds(), True)
                finish_request()
                window.destroy()
                if valid and target is not None:
                    target.terminal.grab_focus()
                    if edited_text:
                        target.terminal.paste_text(edited_text)

            dialog.connect("response", respond)
            state["dialog"] = dialog
            dialog.present()
            paste.grab_focus()

        clipboard = terminal.get_primary_clipboard() if primary else terminal.get_clipboard()
        clipboard.read_text_async(cancellable, clipboard_ready)

    def on_terminal_selection_changed(
        self,
        terminal: Vte.Terminal,
        session: TerminalSession,
    ) -> None:
        if not self.store.data.app.copy_on_selection or not terminal.get_has_selection():
            return
        pane = session.pane_for_terminal(terminal)
        if pane is None or pane.retired:
            return
        owner_ref = weakref.ref(self)
        pane_ref = weakref.ref(pane)

        def copy_finished_selection() -> bool:
            owner = owner_ref()
            current = pane_ref()
            if (
                owner is not None
                and current is not None
                and not current.retired
                and owner.store.data.app.copy_on_selection
                and current.terminal.get_has_selection()
            ):
                text = current.terminal.get_text_selected(Vte.Format.TEXT)
                if not text:
                    return GLib.SOURCE_REMOVE
                clipboard = current.terminal.get_clipboard()
                provider = Gdk.ContentProvider.new_for_value(text)
                if clipboard.set_content(provider):
                    count = len(text)
                    message = "terminal_selection_copied_one" if count == 1 else "terminal_selection_copied"
                    owner.toast_label.set_success(owner.t(message).format(count=count))
                else:
                    owner.toast_label.set_error(owner.t("terminal_selection_copy_failed"))
            return GLib.SOURCE_REMOVE

        GLib.idle_add(copy_finished_selection)

    def on_terminal_focus_enter(
        self,
        _controller: Gtk.EventControllerFocus,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        for pane in session.panes.values():
            pane.status_bar.remove_css_class("active")
        pane = session.pane_for_terminal(terminal)
        if pane is not None:
            pane.status_bar.add_css_class("active")
            log_event("split.focused", session_id=session.id, pane_id=pane.id)

    def on_terminal_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> bool:
        enter_keys = {Gdk.KEY_Return, Gdk.KEY_KP_Enter, getattr(Gdk, "KEY_ISO_Enter", Gdk.KEY_Return)}
        pane = self.pane_state(session, terminal)
        if keyval in enter_keys and pane.pending_reconnect:
            if pane.input_locked:
                return True
            if terminal is session.terminal:
                if session.server_id is None:
                    self.retry_local_terminal_session(session)
                else:
                    self.reconnect_session(session)
            else:
                self.retry_split_pane(session, terminal)
            return True
        if is_unmodified_function_key(keyval, state):
            return False
        keybindings = self.store.data.app.keybindings
        if keybinding_matches(keybindings.get("copy", ""), keyval, state):
            terminal.copy_clipboard_format(Vte.Format.TEXT)
            return True
        if keybinding_matches(keybindings.get("paste", ""), keyval, state):
            terminal.paste_clipboard()
            return True
        if keybinding_matches(keybindings.get("previous_tab", ""), keyval, state):
            self.move_terminal_tab_focus(session, -1)
            return True
        if keybinding_matches(keybindings.get("next_tab", ""), keyval, state):
            self.move_terminal_tab_focus(session, 1)
            return True
        for direction in ("left", "right", "up", "down"):
            if keybinding_matches(keybindings.get(f"focus_split_{direction}", ""), keyval, state):
                return self.move_split_pane_focus(session, terminal, direction)
            if keybinding_matches(keybindings.get(f"swap_split_{direction}", ""), keyval, state):
                target = self.split_pane_neighbor(session, terminal, direction)
                return target is not None and self.swap_split_panes(
                    session, terminal, target, method="keyboard",
                )
        if keybinding_matches(keybindings.get("font_increase", ""), keyval, state):
            self.change_terminal_font_size(pane, 1)
            return True
        if keybinding_matches(keybindings.get("font_decrease", ""), keyval, state):
            self.change_terminal_font_size(pane, -1)
            return True
        if self.store.data.app.send_password_shortcut and keybinding_matches(
            keybindings.get("send_password", ""), keyval, state
        ):
            self.send_saved_password(session, terminal)
            return True
        return self.terminal_shortcut_handler(keyval, state, session, terminal)

    def move_split_pane_focus(self, session, terminal, direction) -> bool:
        target = self.split_pane_neighbor(session, terminal, direction)
        if target is None:
            return False
        target.grab_focus()
        return True

    def split_pane_neighbor(self, session, terminal, direction):
        rectangles: dict[int, tuple[float, float, float, float]] = {}
        terminals: dict[int, Vte.Terminal] = {}
        for pane in session.active_panes():
            if pane.minimized:
                continue
            ok, bounds = pane.container.compute_bounds(session.page)
            if not ok:
                continue
            pane_id = id(pane.terminal)
            rectangles[pane_id] = (
                bounds.get_x(),
                bounds.get_y(),
                bounds.get_width(),
                bounds.get_height(),
            )
            terminals[pane_id] = pane.terminal
        target_id = directional_pane_neighbor(id(terminal), direction, rectangles)
        return terminals.get(target_id)

    def pane_swap_slots(self, session, source, target):
        if (source is target or self.shutdown_in_progress
                or self.session_registry.get(session.id) is not session):
            return None
        slots = []
        for terminal in (source, target):
            pane = session.pane_for_terminal(terminal)
            if pane is None or pane.retired or pane.minimized or id(terminal) not in session.active_terminal_ids:
                return None
            child = pane.container
            parent = child.get_parent()
            if not isinstance(parent, Gtk.Paned) or not child.is_ancestor(session.page):
                return None
            setter = parent.set_start_child if parent.get_start_child() is child else parent.set_end_child
            slots.append((parent, setter, child, pane.id))
        return slots

    def swap_split_panes(self, session, source, target, *, method: str) -> bool:
        slots = self.pane_swap_slots(session, source, target)
        if slots is None:
            return False
        (parent_a, set_a, child_a, source_id), (parent_b, set_b, child_b, target_id) = slots
        fields = {
            "session_id": session.id,
            "source_pane_id": source_id,
            "target_pane_id": target_id,
            "method": method,
        }
        log_event("split.swap_started", **fields)
        parents = {parent_a, parent_b}
        positions = {parent: parent.get_position() for parent in parents}
        self.clear_split_focus_before_replacement(parent_a)
        set_a(None)
        set_b(None)
        set_a(child_b)
        set_b(child_a)
        for parent, position in positions.items():
            parent.set_position(position)
        if source.get_mapped():
            source.grab_focus()
        elif target.get_mapped():
            target.grab_focus()
        log_event("split.swap_finished", **fields)
        return True

    def install_terminal_pane_drag(
        self, handle: Gtk.Widget, pane: TerminalPane, *, popover: Gtk.Popover | None = None,
    ) -> Gtk.DragSource:
        terminal = pane.terminal
        preview_widget = pane.status_bar if popover is None else handle
        source = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        source.set_button(Gdk.BUTTON_PRIMARY)
        source.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        pressed_button = None

        def prepare(_controller, x, y):
            nonlocal pressed_button
            pressed_button = None
            widget = handle.pick(x, y, Gtk.PickFlags.DEFAULT)
            while widget is not None:
                if isinstance(widget, Gtk.WindowHandle):
                    return None
                if isinstance(widget, Gtk.Button):
                    pressed_button = widget
                    break
                if widget is handle:
                    break
                widget = widget.get_parent()
            return self.prepare_terminal_pane_drag(pane, allow_detach=popover is None)

        def begin(controller, drag):
            nonlocal pressed_button
            if pressed_button is not None:
                # The press reached the button before GTK's drag threshold.
                # Reset only its click gesture once native dragging starts.
                controllers = pressed_button.observe_controllers()
                for index in range(controllers.get_n_items()):
                    gesture = controllers.get_item(index)
                    if isinstance(gesture, Gtk.GestureClick):
                        gesture.reset()
                pressed_button = None
            self.split_pane_drag = TerminalPaneDrag(drag, pane.session_ref(), pane, preview_widget, popover)
            if drag.get_formats().contain_mime_type(DESKTOP_DROP_MIME_TYPE):
                drag.connect("dnd-finished", self.on_terminal_pane_desktop_drop)
            preview_widget.add_css_class("dragging")
            preview = Gtk.WidgetPaintable.new(preview_widget).get_current_image()
            controller.set_icon(preview, preview_widget.get_width() // 2, preview_widget.get_height() // 2)

            if popover is not None:
                # The menu's input grab can obstruct the Wayland drop target.
                # Take the drag icon snapshot before dismissing the menu.
                def dismiss_drag_menu():
                    active = self.split_pane_drag
                    if active is not None and active.drag == drag:
                        popover.popdown()
                    return GLib.SOURCE_REMOVE

                GLib.idle_add(dismiss_drag_menu)

        def end(_controller, drag, delete_data):
            active = self.finish_terminal_pane_drag(drag)
            if active is not None and not delete_data and not self.shutdown_in_progress:
                session = active.session
                if session is not None and self.session_registry.get(session.id) is session:
                    self.set_active_session(session.id)
                    if terminal.get_mapped():
                        terminal.grab_focus()

        if popover is None:
            pane.ui_signals.connect(source, "prepare", prepare)
            pane.ui_signals.connect(source, "drag-begin", begin)
            pane.ui_signals.connect(source, "drag-cancel", self.on_terminal_pane_drag_cancel)
            pane.ui_signals.connect(source, "drag-end", end)
        else:
            source.connect("prepare", prepare)
            source.connect("drag-begin", begin)
            source.connect("drag-end", end)
        handle.add_controller(source)
        return source

    def on_terminal_pane_desktop_drop(self, drag: Gdk.Drag) -> None:
        active = getattr(self, "split_pane_drag", None)
        if active is not None and active.drag == drag and not active.internal_drop:
            self.finish_terminal_pane_drag(drag)
            self.schedule_terminal_pane_detach(active)

    def on_terminal_pane_drag_cancel(self, _controller, drag: Gdk.Drag, reason: Gdk.DragCancelReason) -> bool:
        # Backends can report an explicit outside drop even without a desktop
        # target. A user cancellation or generic compositor error stays a cancel.
        if not is_unclaimed_desktop_drop(drag, reason):
            return False
        active = self.finish_terminal_pane_drag(drag)
        if active is None or active.internal_drop:
            return False
        self.schedule_terminal_pane_detach(active)
        return True

    def schedule_terminal_pane_detach(self, active: TerminalPaneDrag) -> None:
        def detach():
            session = active.session
            if (session is not None and not self.shutdown_in_progress
                    and not self.detach_live_terminal_pane(session, active.pane)):
                self.set_active_session(session.id)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(detach)

    def finish_terminal_pane_drop(self, drop: Gdk.Drop) -> None:
        drag = drop.get_drag()
        active = getattr(self, "split_pane_drag", None)
        if active is not None and active.drag == drag:
            self.split_pane_drag = replace(active, internal_drop=True)
        drop.finish(Gdk.DragAction.MOVE)
        self.finish_terminal_pane_drag(drag)

    def finish_terminal_pane_drag(self, drag: Gdk.Drag) -> TerminalPaneDrag | None:
        active = getattr(self, "split_pane_drag", None)
        if active is None or active.drag != drag:
            return None
        self.split_pane_drag = None
        active.handle.remove_css_class("dragging")
        self.clear_pane_tab_hover()
        self.clear_tab_merge_preview()
        self.set_tab_drag_destination(None)
        if active.popover is not None and active.popover.get_visible():
            active.popover.popdown()
        return active

    def configure_pane_reorder(self, session, pane):
        pane.session_ref = weakref.ref(session)
        toolbar = pane.status_bar
        toolbar._termia_bar_drag_source = self.install_terminal_pane_drag(toolbar, pane)
        toolbar._termia_dot_drag_source = self.install_terminal_pane_drag(toolbar._termia_connection_dot, pane)
        self.set_pane_drag_mode(toolbar, detached=getattr(toolbar, "_termia_detached_pane_controls", None) is not None)
        terminal = pane.terminal
        target = Gtk.DropTargetAsync.new(
            Gdk.ContentFormats.new([TERMINAL_PANE_DND_MIME_TYPE]), Gdk.DragAction.MOVE,
        )

        def valid_source(drop):
            active = self.dragged_terminal_pane(drop)
            if active is None:
                return None
            session, candidate = active
            if pane.session_ref() is not session or not self.pane_swap_slots(session, candidate.terminal, terminal):
                return None
            return session, candidate.terminal

        def hover(_controller, drop, _x, _y):
            if valid_source(drop) is not None:
                return self.show_split_drop_preview(pane)
            self.clear_pane_swap_preview(pane)
            return Gdk.DragAction(0)

        def leave(_controller, _drop):
            self.clear_pane_swap_preview(pane)

        def drop(controller, offer, _x, _y):
            leave(controller, offer)
            origin = valid_source(offer)
            if origin is None:
                return False
            session, candidate = origin
            self.finish_terminal_pane_drop(offer)

            def exchange():
                self.swap_split_panes(session, candidate, terminal, method="drag")
                return GLib.SOURCE_REMOVE

            GLib.idle_add(exchange)
            return True

        pane.ui_signals.connect(target, "accept", lambda _controller, offer: valid_source(offer) is not None)
        pane.ui_signals.connect(target, "drag-enter", hover)
        pane.ui_signals.connect(target, "drag-motion", hover)
        pane.ui_signals.connect(target, "drag-leave", leave)
        pane.ui_signals.connect(target, "drop", drop)
        pane.container.add_controller(target)

    def prepare_terminal_pane_drag(self, pane: TerminalPane, *, allow_detach: bool = False) -> Gdk.ContentProvider | None:
        session = pane.session_ref() if pane.session_ref is not None else None
        if (session is None or self.shutdown_in_progress or pane.retired
                or self.session_registry.get(session.id) is not session
                or session.pane_for_terminal(pane.terminal) is not pane
                or id(pane.terminal) not in session.active_terminal_ids):
            return None
        can_swap = not pane.minimized and sum(not item.minimized for item in session.active_panes()) > 1
        can_detach = allow_detach and self.can_detach_live_terminal_pane(session, pane)
        if not can_swap and not can_detach and not any(
            self.pane_move_destination(session, pane, target) is not None
            for target in self.visible_sessions_in_tab_order()
        ):
            return None
        internal = Gdk.ContentProvider.new_for_bytes(TERMINAL_PANE_DND_MIME_TYPE, GLib.Bytes.new(b"pane"))
        if not can_detach:
            return internal
        desktop = Gdk.ContentProvider.new_for_bytes(DESKTOP_DROP_MIME_TYPE, GLib.Bytes.new(b""))
        return Gdk.ContentProvider.new_union([internal, desktop])

    def dragged_terminal_pane(self, drop: Gdk.Drop) -> tuple[TerminalSession, TerminalPane] | None:
        active = getattr(self, "split_pane_drag", None)
        if (drop is None or active is None or drop.get_drag() != active.drag
                or not drop.get_formats().contain_mime_type(TERMINAL_PANE_DND_MIME_TYPE)):
            return None
        session, pane = active.session, active.pane
        if (session is None or self.shutdown_in_progress or pane.retired
                or self.session_registry.get(session.id) is not session
                or session.pane_for_terminal(pane.terminal) is not pane):
            return None
        return session, pane

    def can_move_live_terminal_pane(self, source: TerminalSession, pane: TerminalPane) -> bool:
        if (self.shutdown_in_progress
                or self.session_registry.get(source.id) is not source
                or source.pane_for_terminal(pane.terminal) is not pane
                or pane.retired or not pane.connected or pane.disconnect_requested
                or pane.child_process is None or id(pane.terminal) not in source.active_terminal_ids
                or not pane.container.is_ancestor(source.page)):
            return False
        if source.detached_window is not None and not is_detached_pane_session(source):
            return False
        parent = pane.container.get_parent()
        if len(source.panes) == 1:
            return parent is source.page
        if (not isinstance(parent, Gtk.Paned) or parent.get_start_child() is None
                or parent.get_end_child() is None
                or not isinstance(parent.get_parent(), (Gtk.Box, Gtk.Paned))):
            return False
        return pane.terminal is not source.terminal or self.pane_to_promote(source, pane) is not None

    def pane_move_destination(
        self, source: TerminalSession, pane: TerminalPane, target: TerminalSession | None,
        *, destination: TerminalPane | None = None,
    ) -> TerminalPane | None:
        if (target is None or target.detached_window is not None
                or self.session_registry.get(target.id) is not target
                or not self.can_move_live_terminal_pane(source, pane)):
            return None
        if target is source and not pane.minimized:
            return None
        if target is not source and len(target.panes) >= MAX_TERMINAL_PANES:
            return None
        return next((candidate for candidate in target.active_panes()
                     if (destination is None or candidate is destination)
                     and candidate.connected and not candidate.retired and not candidate.disconnect_requested
                     and candidate.child_process is not None
                     and not candidate.minimized
                     and candidate.container.is_ancestor(target.page)
                     and isinstance(candidate.container.get_parent(), (Gtk.Box, Gtk.Paned))), None)

    @staticmethod
    def pane_to_promote(session: TerminalSession, moving: TerminalPane) -> TerminalPane | None:
        return next((pane for pane in session.active_panes()
                     if pane is not moving and pane.connected and not pane.retired
                     and not pane.disconnect_requested and pane.child_process is not None), None)

    def move_terminal_pane_to_tab(
        self, source: TerminalSession, pane: TerminalPane, target_id: str,
        *, destination: TerminalPane | None = None, direction: str = "right",
    ) -> bool:
        target = self.session_registry.get(target_id)
        destination = self.pane_move_destination(source, pane, target, destination=destination)
        if destination is None:
            self.toast_label.set_warning(self.t("move_terminal_pane_unavailable"))
            return False

        terminal = pane.terminal
        container = destination.container
        horizontal = direction in {"left", "right"}
        orientation = Gtk.Orientation.HORIZONTAL if horizontal else Gtk.Orientation.VERTICAL
        size = container.get_width() if horizontal else container.get_height()
        positions = SplitPaneController.capture_ancestor_positions(container)
        split = SplitPaneController.build_paned(orientation)
        self.set_focus(None)
        if not self.replace_terminal_pane(container, split):
            return False

        if source is target:
            self.remove_live_pane_from_layout(source, pane)
            pane.minimized = False
            pane.container.add_css_class("in-split")
        else:
            if getattr(source.detached_window, "termia_expanded_size", None) is not None:
                self.restore_detached_pane_content(source.detached_window, pane)
            source_had_minimized = self.release_live_terminal_pane(source, pane)
            self.adopt_live_split_pane(target, pane)
            target.active_terminal_ids.add(id(terminal))
            self.reassign_pane_transfers(pane, target)

        container.add_css_class("in-split")
        first, second = (pane.container, container) if direction in {"left", "up"} else (container, pane.container)
        split.set_start_child(first)
        split.set_end_child(second)
        SplitPaneController.initialize_split_position(split, orientation, size)
        SplitPaneController.restore_ancestor_positions(positions)
        GLib.idle_add(SplitPaneController.restore_ancestor_positions, positions)

        if source is target:
            self.update_minimized_terminal_panes(target)
        else:
            self.refresh_source_after_pane_move(source, source_had_minimized)
            self.update_terminal_minimize_buttons(target)
        self.update_tab_command_completion(target)
        self.set_active_session(target.id)
        terminal.grab_focus()
        return True

    def remove_live_pane_from_layout(self, source: TerminalSession, pane: TerminalPane) -> None:
        if len(source.panes) == 1:
            source.page.remove(pane.container)
        else:
            parent = pane.container.get_parent()
            sibling = parent.get_end_child() if parent.get_start_child() is pane.container else parent.get_start_child()
            self.clear_split_focus_before_replacement(parent)
            self.replace_split_container(parent, sibling)
            if not isinstance(sibling, Gtk.Paned) and sibling.get_parent() is source.page:
                sibling.remove_css_class("in-split")

    def release_live_terminal_pane(self, source: TerminalSession, pane: TerminalPane) -> bool:
        terminal = pane.terminal
        was_root = terminal is source.terminal
        source_had_minimized = any(item.minimized for item in source.panes.values())
        replacement = self.pane_to_promote(source, pane) if was_root else None
        self.remove_live_pane_from_layout(source, pane)

        if was_root:
            self.save_root_history_on_pane(source, pane)
        terminal_id = id(terminal)
        source.panes.pop(terminal_id)
        source.active_terminal_ids.discard(terminal_id)
        source.split_child_pids.pop(terminal_id, None)
        source.split_processes.pop(terminal_id, None)
        if terminal in source.split_terminals:
            source.split_terminals.remove(terminal)
        source.connected = bool(source.active_terminal_ids)
        if replacement is not None:
            self.promote_moved_pane_replacement(source, replacement)
        elif was_root:
            source.child_process = None
            source.child_pid = None

        if pane.minimized:
            pane.minimized = False
            pane.container.set_visible(True)
        return source_had_minimized

    def reassign_pane_transfers(self, pane: TerminalPane, target: TerminalSession) -> None:
        for transfer, owner in getattr(self, "file_transfer_panes", {}).items():
            if owner is pane:
                self.update_file_transfer_owner(transfer, target.id)
                if isinstance(transfer, FileTransferController):
                    transfer.set_parent_window(self.window_for_session(target))

    def update_file_transfer_owner(self, transfer: ManagedTransfer, session_id: str) -> None:
        transfer.owner_session_id = session_id
        sftp_tool = getattr(self, "sftp_tool", None)
        if sftp_tool is not None:
            sftp_tool.update_transfer_owner(transfer, session_id)

    def refresh_source_after_pane_move(self, source: TerminalSession, source_had_minimized: bool) -> None:
        if not source.panes:
            self.close_tab(source.id, source.page, disconnect=False)
        else:
            if source_had_minimized:
                self.update_minimized_terminal_panes(source)
            else:
                self.update_terminal_minimize_buttons(source)
            self.update_tab_command_completion(source)

    def can_detach_live_terminal_pane(self, source: TerminalSession, pane: TerminalPane) -> bool:
        return (
            source.detached_window is None
            and not pane.minimized
            and self.can_move_live_terminal_pane(source, pane)
        )

    def detach_live_terminal_pane(self, source: TerminalSession, pane: TerminalPane) -> bool:
        if not self.can_detach_live_terminal_pane(source, pane):
            return False

        if len(source.panes) == 1:
            self.detach_tab(None, source, detached_pane=True)
            pane.terminal.grab_focus()
            return True

        if not self.can_open_terminal_tabs():
            return False

        terminal = pane.terminal
        terminal_id = id(terminal)
        session_id = str(uuid4())
        self.set_focus(None)
        source_had_minimized = self.release_live_terminal_pane(source, pane)
        pane.container.remove_css_class("in-split")
        page = self.build_terminal_page(pane.container)
        session = TerminalSession(
            id=session_id, server_id=pane.server_id, title=pane.title, terminal=terminal,
            page=page, tab_label=self.build_tab_label(pane.title, session_id, page),
            status_label=pane.status_label, timer_label=pane.timer_label, disconnect_button=pane.disconnect_button,
            status_bar=pane.status_bar, started_at=pane.started_at, local_profile_id=pane.local_profile_id,
            child_pid=pane.child_pid, child_process=pane.child_process, connected=pane.connected,
            duration_recorded=pane.duration_recorded,
            active_terminal_ids={terminal_id}, panes={terminal_id: pane},
        )
        self.session_registry.register(session)
        pane.session_ref = weakref.ref(session)
        self.connect_moved_root_exit_handler(session, pane)
        self.start_terminal_timer(session, terminal)
        self.refresh_source_after_pane_move(source, source_had_minimized)
        self.update_tab_command_completion(session)
        self.set_active_session(source.id)
        self.open_detached_session_window(session, detached_pane=True)
        self.reassign_pane_transfers(pane, session)
        terminal.grab_focus()
        return True

    @staticmethod
    def save_root_history_on_pane(session: TerminalSession, pane: TerminalPane) -> None:
        pane.duration_recorded = session.duration_recorded
        if session.id == pane.id:
            for name in ROOT_HISTORY_FIELDS:
                setattr(pane, name, getattr(session, name))

    def promote_moved_pane_replacement(self, session: TerminalSession, pane: TerminalPane) -> None:
        terminal = pane.terminal
        for name in (
            "terminal", "server_id", "local_profile_id", "status_label", "timer_label", "disconnect_button",
            "status_bar", "started_at", "child_pid", "child_process", "disconnect_requested",
            "pending_reconnect", "duration_recorded",
        ):
            setattr(session, name, getattr(pane, name))
        if session.id == pane.id:
            for name in ROOT_HISTORY_FIELDS:
                setattr(session, name, getattr(pane, name))
        session.split_terminals.remove(terminal)
        session.split_child_pids.pop(id(terminal), None)
        session.split_processes.pop(id(terminal), None)
        self.connect_moved_root_exit_handler(session, pane)
        if not session.title_locked:
            session.title = pane.title
            session.last_directory_title = ""
            self.update_session_tab_title(session, session.title)

    def connect_moved_root_exit_handler(self, session: TerminalSession, pane: TerminalPane) -> None:
        pane.release_exit_handler()
        if pane.server_id is None:
            pane.exit_handler_id = pane.terminal.connect("child-exited", self.on_process_terminal_exited, session)
        else:
            pane.exit_handler_id = pane.terminal.connect("child-exited", self.on_terminal_exited, pane.title, session)

    def adopt_live_split_pane(self, target: TerminalSession, pane: TerminalPane) -> None:
        terminal_id = id(pane.terminal)
        pane.session_ref = weakref.ref(target)
        pane.release_exit_handler()
        pane.container.add_css_class("in-split")
        pane.status_bar.remove_css_class("active")
        target.panes[terminal_id] = pane
        target.split_terminals.append(pane.terminal)
        if pane.child_process is not None:
            target.split_processes[terminal_id] = pane.child_process
            target.split_child_pids[terminal_id] = pane.child_process.pid
            self.connect_split_exit_handler(target, pane)
            self.start_terminal_timer(target, pane.terminal)

    def can_merge_terminal_tabs(
        self, source: TerminalSession, target: TerminalSession, pane: TerminalPane,
    ) -> bool:
        if (source is target or self.shutdown_in_progress
                or source.detached_window is not None or target.detached_window is not None
                or not source.panes or len(source.panes) + len(target.panes) > MAX_TERMINAL_PANES
                or self.session_registry.get(source.id) is not source
                or self.session_registry.get(target.id) is not target
                or pane.retired or pane.minimized or target.pane_for_terminal(pane.terminal) is not pane
                or not pane.container.is_ancestor(target.page)
                or (id(pane.terminal) not in target.active_terminal_ids and not pane.pending_reconnect)
                or not target.active_terminal_ids):
            return False
        # A pane waiting for a child or for removal may still have callbacks
        # bound to the old tab. Let the transition finish before moving it.
        return all(
            not item.retired and item.container.is_ancestor(source.page)
            and ((item.child_process is not None and not item.disconnect_requested)
                 or item.pending_reconnect)
            for item in source.panes.values()
        )

    def merge_terminal_tabs(
        self, source: TerminalSession, target: TerminalSession, pane: TerminalPane, direction: str,
    ) -> bool:
        if not self.can_merge_terminal_tabs(source, target, pane):
            return False
        subtree = source.page.get_first_child()
        container = pane.container
        orientation = (
            Gtk.Orientation.HORIZONTAL if direction in {"left", "right"}
            else Gtk.Orientation.VERTICAL
        )
        target_size = container.get_width() if orientation == Gtk.Orientation.HORIZONTAL else container.get_height()
        outer_positions = SplitPaneController.capture_ancestor_positions(container)
        inner_positions = []
        pending = [subtree]
        while pending:
            child = pending.pop()
            if isinstance(child, Gtk.Paned):
                start_child, end_child = child.get_start_child(), child.get_end_child()
                size = child.get_width() if child.get_orientation() == Gtk.Orientation.HORIZONTAL else child.get_height()
                if (size > 0 and start_child is not None and end_child is not None
                        and start_child.get_visible() and end_child.get_visible()):
                    inner_positions.append((child, child.get_position() / size))
                pending.extend((start_child, end_child))

        split = SplitPaneController.build_paned(orientation)
        self.set_focus(None)
        if not self.replace_terminal_pane(container, split):
            return False
        source.page.remove(subtree)
        root = source.pane_for_terminal(source.terminal)
        if root is not None:
            self.save_root_history_on_pane(source, root)

        for moved in source.panes.values():
            self.adopt_live_split_pane(target, moved)
        target.active_terminal_ids.update(source.active_terminal_ids)
        if any(moved.command_completion is not None for moved in source.panes.values()):
            self.update_tab_command_completion(target)
        for transfer in self.file_transfer_controllers:
            if transfer.owner_session_id == source.id:
                self.update_file_transfer_owner(transfer, target.id)

        container.add_css_class("in-split")
        first, second = (subtree, container) if direction in {"left", "up"} else (container, subtree)
        split.set_start_child(first)
        split.set_end_child(second)
        SplitPaneController.initialize_split_position(split, orientation, target_size)
        for child, ratio in inner_positions:
            self.restore_workspace_split_position(child, ratio, preserve_edges=True)
        SplitPaneController.restore_ancestor_positions(outer_positions)
        GLib.idle_add(SplitPaneController.restore_ancestor_positions, outer_positions)

        source.panes.clear()
        self.session_registry.remove(source.id)
        source.retire()
        self.remove_session_from_main_view(source)
        if any(item.minimized for item in target.panes.values()):
            self.update_minimized_terminal_panes(target)
        else:
            self.update_terminal_minimize_buttons(target)
        self.sync_window_title_with_visible_session()
        self.set_active_session(target.id)
        pane.terminal.grab_focus()
        return True

    def move_terminal_tab_focus(self, session: TerminalSession, delta: int) -> None:
        sessions = self.visible_sessions_in_tab_order()
        if len(sessions) <= 1:
            return
        visible = self.visible_terminal_page()
        current = 0
        for index, item in enumerate(sessions):
            if item.page is visible or item.id == session.id:
                current = index
                break
        self.set_active_session(sessions[(current + delta) % len(sessions)].id)

    def should_show_session_status_bar(self) -> bool:
        return self.store.data.app.show_session_status_bar

    def pane_state(self, session: TerminalSession, terminal: Vte.Terminal) -> TerminalPane:
        pane = session.pane_for_terminal(terminal)
        if pane is None:
            raise ValueError("Terminal pane is not registered in its session")
        return pane

    def sync_root_pane_state(self, session: TerminalSession) -> None:
        pane = session.pane_for_terminal(session.terminal)
        if pane is None:
            return
        pane.title = session.title
        pane.server_id = session.server_id
        pane.local_profile_id = session.local_profile_id
        pane.started_at = session.started_at
        pane.child_pid = session.child_pid
        pane.child_process = session.child_process
        pane.connected = session.connected
        pane.disconnect_requested = session.disconnect_requested
        pane.pending_reconnect = session.pending_reconnect

    def on_hide_pane_status_bar(
        self,
        _button: Gtk.Button,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        pane = self.pane_state(session, terminal)
        if getattr(session.detached_window, "termia_expanded_size", None) is not None:
            self.restore_detached_pane_content(session.detached_window, pane)
        self.set_pane_status_bar_visibility(pane, False)
        terminal.grab_focus()

    def set_pane_status_bar_visibility(self, pane: TerminalPane, visible: bool) -> None:
        """Toggle a pane bar without allowing its new width to move a split."""

        if isinstance(pane, TerminalPane) and pane.status_bar_visibility_before_completion is not None:
            pane.status_bar_visibility_before_completion = visible
            visible = True

        if isinstance(pane.container, Gtk.Widget):
            window = pane.container.get_root()
            if getattr(window, "termia_expanded_size", None) is not None:
                window.termia_unfolded_bar_visible = visible
                return

        parent_getter = getattr(pane.container, "get_parent", None)
        parent = parent_getter() if callable(parent_getter) else None
        ratio: float | None = None
        if isinstance(parent, Gtk.Paned):
            size = parent.get_width() if parent.get_orientation() == Gtk.Orientation.HORIZONTAL else parent.get_height()
            if size > 0:
                ratio = parent.get_position() / size

        pane.status_bar.set_visible(visible)
        if ratio is not None and isinstance(parent, Gtk.Paned):
            self.restore_split_position_after_status_bar_toggle(parent, ratio)

    def restore_split_position_after_status_bar_toggle(self, paned: Gtk.Paned, ratio: float) -> None:
        def restore_position() -> bool:
            size = paned.get_width() if paned.get_orientation() == Gtk.Orientation.HORIZONTAL else paned.get_height()
            if size > 0:
                paned.set_position(round(size * max(0.0, min(ratio, 1.0))))
            return GLib.SOURCE_REMOVE

        GLib.idle_add(restore_position)

    def apply_pane_status_bar_preferences(self, pane: TerminalPane, appearance: TerminalAppearance | None) -> None:
        show_bar = appearance.show_session_status_bar if appearance is not None else None
        if show_bar is None:
            show_bar = self.should_show_session_status_bar()
        if pane.appearance_status_bar_visible != show_bar:
            pane.appearance_status_bar_visible = show_bar
            self.set_pane_status_bar_visibility(pane, show_bar)

        self.update_pane_status_bar_reveal(pane, appearance)

    def update_pane_status_bar_reveal(self, pane: TerminalPane, appearance: TerminalAppearance | None) -> None:
        show_button = appearance.show_status_bar_button if appearance is not None else None
        if show_button is None:
            show_button = self.store.data.terminal.show_status_bar_button
        overlay = pane.container.get_last_child()
        if isinstance(overlay, Gtk.Overlay):
            container = overlay.get_last_child()
            if container is not None and container.has_css_class("termia-status-reveal-container"):
                root = pane.container.get_root()
                detached_pane = isinstance(root, Gtk.Window) and root.has_css_class(DETACHED_PANE_WINDOW_CLASS)
                container.set_visible(show_button or detached_pane)

    def change_terminal_font_size(self, pane: TerminalPane, delta: int) -> None:
        if pane.retired:
            return
        appearance = self.pane_visual_appearance(pane)
        settings = self.store.data.terminal
        pane_size = appearance.font_size if appearance is not None else None
        current_size = settings.font_size if pane_size is None else pane_size
        new_size = max(6, min(current_size + delta, 72))
        if new_size == current_size:
            return
        if pane_size is not None:
            self.set_pane_appearance(pane, {"font_size": new_size})
        else:
            if not self.ensure_writable():
                return
            self.store.update_terminal_settings(
                font_family=settings.font_family,
                font_size=new_size,
                foreground=settings.foreground,
                background=settings.background,
                ls_colors=settings.ls_colors,
            )
            self.apply_terminal_settings_to_open_tabs()
        self.toast_label.set_label(self.t("terminal_font_size_changed").format(size=new_size))

    @staticmethod
    def ssh_endpoint(server: Server) -> tuple[str, str, int]:
        return server.host, server.user, server.port

    def send_saved_password(self, session: TerminalSession, terminal: Vte.Terminal | None = None) -> None:
        target = terminal or session.terminal
        pane = self.pane_state(session, target)
        if pane.input_locked:
            self.toast_label.set_warning(self.t("send_credential_unavailable"))
            return
        if pane.server_id is not None:
            connection = find_server(self.store.data.servers, pane.server_id)
            if connection is not None and pane.ssh_endpoint != self.ssh_endpoint(connection):
                connection = None
        else:
            connection = find_local_terminal_profile(self.store.data.local_terminals, pane.local_profile_id)
        if not pane.connected or connection is None or not connection.password:
            self.toast_label.set_warning(self.t("send_credential_unavailable"))
            return
        payload = connection.password.encode()
        if self.store.data.app.send_password_enter:
            payload += b"\r"
        target.feed_child(payload)
        self.toast_label.set_label(self.t("send_credential_sent"))

    def split_terminal_pane(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
        direction: str,
        *,
        preserve_ancestor_positions: bool = True,
    ) -> Vte.Terminal | None:
        if len(session.panes) >= MAX_TERMINAL_PANES:
            self.toast_label.set_warning(self.t("split_pane_limit").format(limit=MAX_TERMINAL_PANES))
            return None
        new_terminal = SplitPaneController(
            self.create_split_terminal,
            self.terminal_pane_container,
            self.replace_terminal_pane,
        ).split_terminal(
            session,
            terminal,
            direction,
            preserve_ancestor_positions=preserve_ancestor_positions,
        )
        if new_terminal is not None:
            pane = session.pane_for_terminal(new_terminal)
            log_event(
                "split.created",
                session_id=session.id,
                pane_id=pane.id if pane is not None else None,
                direction=direction,
                pane_count=len(session.panes),
            )
        return new_terminal

    def terminal_pane_container(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> Gtk.Widget | None:
        pane = session.pane_for_terminal(terminal)
        return pane.container if pane is not None else None

    def start_split_child_terminal(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
        source_terminal: Vte.Terminal,
        server: Server | None,
        *,
        announce: bool,
        fallback_working_directory: str | None = None,
    ) -> None:
        source_pane = self.pane_state(session, source_terminal)
        selected_server = server
        if selected_server is None and source_pane.server_id is not None:
            selected_server = find_server(self.store.data.servers, source_pane.server_id)
        if selected_server is None:
            profile = (
                find_local_terminal_profile(self.store.data.local_terminals, source_pane.local_profile_id)
                if source_pane.local_profile_id is not None
                else None
            )
            self.start_local_split_terminal(
                session,
                terminal,
                source_terminal,
                fallback_working_directory,
                profile=profile,
            )
            return
        self.start_ssh_split_terminal(session, terminal, selected_server, announce=announce)

    def apply_split_layout(
        self,
        session: TerminalSession,
        layout: str,
        *,
        server: Server | None = None,
        fallback_working_directory: str | None = None,
    ) -> None:
        plan = split_layout_plan(layout)
        if not plan:
            return
        terminals: dict[str, Vte.Terminal] = {"root": session.terminal}
        for target_id, direction, new_id in plan:
            target = terminals.get(target_id)
            if target is None:
                return
            new_terminal = self.split_terminal_pane(session, target, direction)
            if new_terminal is None:
                return
            terminals[new_id] = new_terminal
            self.start_split_child_terminal(
                session,
                new_terminal,
                target,
                server,
                announce=False,
                fallback_working_directory=fallback_working_directory,
            )

    def split_terminal_from_menu(
        self,
        popover: Gtk.Popover,
        session: TerminalSession,
        terminal: Vte.Terminal,
        direction: str,
    ) -> None:
        popover.popdown()
        new_terminal = self.split_terminal_pane(session, terminal, direction)
        if new_terminal is None:
            return
        self.start_split_child_terminal(session, new_terminal, terminal, None, announce=True)

    def show_split_connection_dialog(
        self,
        popover: Gtk.Popover,
        session: TerminalSession,
        source_terminal: Vte.Terminal,
    ) -> None:
        popover.popdown()
        if len(session.panes) >= MAX_TERMINAL_PANES:
            self.toast_label.set_warning(self.t("split_pane_limit").format(limit=MAX_TERMINAL_PANES))
            return
        if not self.store.data.servers and not self.store.data.local_terminals:
            self.toast_label.set_label(self.t("split_connection_none_available"))
            return

        dialog = DialogWindow(
            title=self.t("open_connection_in_split"),
            transient_for=self.window_for_session(session),
            modal=True,
        )
        dialog.set_resizable(True)
        dialog.set_default_size(640, 460)
        _cancel_button, open_button = self.add_dialog_action_buttons(dialog, self.t("open"))

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.set_margin_top(16)
        grid.set_margin_bottom(16)
        grid.set_margin_start(16)
        grid.set_margin_end(16)

        direction_combo = text_choice()
        for direction in ("up", "down", "right", "left"):
            append_choice(direction_combo, direction, self.t(f"split_{direction}"))
        select_choice(direction_combo, "right")

        search_entry = Gtk.SearchEntry()
        search_entry.set_placeholder_text(self.t("search_connections"))
        connection_list = Gtk.ListBox()
        connection_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        connection_list.set_activate_on_single_click(False)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(260)
        scroller.add_css_class("termia-content-frame")
        scroller.set_vexpand(True)
        scroller.set_child(connection_list)
        connection_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        connection_box.set_hexpand(True)
        connection_box.append(search_entry)
        connection_box.append(scroller)
        choices = build_split_connection_choices(self.store.data.servers, self.store.data.local_terminals)
        state: dict[str, list[SplitConnectionChoice]] = {"choices": choices}
        self.refresh_split_connection_choices(connection_list, state, "", open_button)

        grid.attach(self.build_form_label(self.t("split_direction"), True), 0, 0, 1, 1)
        grid.attach(direction_combo, 1, 0, 1, 1)
        connection_label = self.build_form_label(self.t("connection"), True)
        connection_label.set_valign(Gtk.Align.START)
        grid.attach(connection_label, 0, 1, 1, 1)
        grid.attach(connection_box, 1, 1, 1, 1)
        dialog.get_content_area().append(grid)
        search_entry.connect(
            "search-changed",
            lambda entry: self.refresh_split_connection_choices(
                connection_list,
                state,
                entry.get_text(),
                open_button,
            ),
        )
        search_entry.connect(
            "activate",
            self.on_split_connection_search_activated,
            dialog,
            connection_list,
            state,
        )
        search_keys = Gtk.EventControllerKey.new()
        search_keys.connect("key-pressed", self.on_split_connection_search_key_pressed, connection_list)
        search_entry.add_controller(search_keys)
        connection_list.connect("row-activated", lambda _list, _row: dialog.response(Gtk.ResponseType.OK))
        dialog.connect(
            "response",
            self.on_split_connection_dialog_response,
            session,
            source_terminal,
            direction_combo,
            connection_list,
            state,
        )
        search_entry.grab_focus()
        dialog.present()

    def refresh_split_connection_choices(
        self,
        connection_list: Gtk.ListBox,
        state: dict[str, list[SplitConnectionChoice]],
        query: str,
        open_button: Gtk.Button,
    ) -> None:
        child = connection_list.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            connection_list.remove(child)
            child = next_child

        visible_choices = filter_split_connection_choices(state["choices"], query)
        state["visible_choices"] = visible_choices
        open_button.set_sensitive(bool(visible_choices))
        if not visible_choices:
            row = Gtk.ListBoxRow()
            label = Gtk.Label(label=self.t("no_matching_connections"))
            label.set_xalign(0)
            label.set_margin_top(8)
            label.set_margin_bottom(8)
            label.set_margin_start(8)
            label.set_margin_end(8)
            row.set_child(label)
            row.set_selectable(False)
            connection_list.append(row)
            return

        for choice in visible_choices:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.set_margin_start(8)
            box.set_margin_end(8)
            title = Gtk.Label(
                label=(
                    self.t("split_ssh_option").format(name=choice.name)
                    if choice.kind == "server"
                    else self.t("split_local_option").format(name=choice.name)
                )
            )
            title.set_xalign(0)
            box.append(title)
            row.set_child(box)
            connection_list.append(row)
        connection_list.select_row(connection_list.get_row_at_index(0))

    def on_split_connection_search_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
        connection_list: Gtk.ListBox,
    ) -> bool:
        if keyval not in {Gdk.KEY_Up, Gdk.KEY_Down}:
            return False
        selected = connection_list.get_selected_row()
        if selected is None:
            selected = connection_list.get_row_at_index(0)
        if selected is None:
            return True
        target_index = selected.get_index() + (-1 if keyval == Gdk.KEY_Up else 1)
        target = connection_list.get_row_at_index(target_index)
        if target is not None:
            connection_list.select_row(target)
        return True

    def selected_split_connection_id(
        self,
        connection_list: Gtk.ListBox,
        state: dict[str, list[SplitConnectionChoice]],
    ) -> str | None:
        selected_row = connection_list.get_selected_row()
        visible_choices = state.get("visible_choices", [])
        if selected_row is None:
            return None
        selected_index = selected_row.get_index()
        if 0 <= selected_index < len(visible_choices):
            return visible_choices[selected_index].connection_id
        return None

    def on_split_connection_search_activated(
        self,
        _entry: Gtk.SearchEntry,
        dialog: DialogWindow,
        connection_list: Gtk.ListBox,
        state: dict[str, list[SplitConnectionChoice]],
    ) -> None:
        if self.selected_split_connection_id(connection_list, state) is not None:
            dialog.response(Gtk.ResponseType.OK)

    def on_split_connection_dialog_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        session: TerminalSession,
        source_terminal: Vte.Terminal,
        direction_combo: Gtk.DropDown,
        connection_list: Gtk.ListBox,
        state: dict[str, list[SplitConnectionChoice]],
    ) -> None:
        source = session.pane_for_terminal(source_terminal)
        if (
            response != Gtk.ResponseType.OK
            or getattr(self, "shutdown_in_progress", False)
            or self.session_registry.get(session.id) is not session
            or session.disconnect_requested
            or source is None
            or source.retired
            or (source.disconnect_requested and not can_reopen_terminal(session, source))
        ):
            dialog.destroy()
            return
        direction = choice_id(direction_combo)
        connection_id = self.selected_split_connection_id(connection_list, state)
        if direction is None or connection_id is None:
            dialog.destroy()
            return

        new_terminal = self.split_terminal_pane(session, source_terminal, direction)
        if new_terminal is None:
            dialog.destroy()
            return
        kind, profile_id = connection_id.split(":", 1)
        if kind == "server":
            server = find_server(self.store.data.servers, profile_id)
            if server is not None:
                self.start_ssh_split_terminal(session, new_terminal, server, announce=True)
            else:
                self.discard_unstarted_split_pane(session, new_terminal)
        else:
            profile = find_local_terminal_profile(self.store.data.local_terminals, profile_id)
            if profile is not None:
                self.start_local_split_terminal(
                    session,
                    new_terminal,
                    source_terminal,
                    profile=profile,
                )
            else:
                self.discard_unstarted_split_pane(session, new_terminal)
        dialog.destroy()

    def discard_unstarted_split_pane(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        self.mark_terminal_inactive(terminal, session)
        if terminal in session.split_terminals:
            session.split_terminals.remove(terminal)
        GLib.idle_add(self.remove_split_terminal_pane, terminal, session)

    def create_split_terminal(self, session: TerminalSession) -> Vte.Terminal:
        terminal = self.create_configured_terminal()
        toolbar, status_label, timer_label, focus_button, disconnect_button = self.build_session_status_bar(
            include_margins=True
        )
        container = self.build_terminal_pane(toolbar, terminal)
        source = session.pane_for_terminal(session.terminal)
        pane = TerminalPane(
            id=str(uuid4()),
            terminal=terminal,
            container=container,
            status_label=status_label,
            timer_label=timer_label,
            disconnect_button=disconnect_button,
            status_bar=toolbar,
            title=source.title if source is not None else session.title,
            started_at=time.monotonic(),
            server_id=source.server_id if source is not None else session.server_id,
            local_profile_id=source.local_profile_id if source is not None else session.local_profile_id,
        )
        session.panes[id(terminal)] = pane
        self.configure_pane_reorder(session, pane)
        self.update_pane_status(pane, "")
        self.connect_pane_action(pane, focus_button, "clicked", self.on_hide_pane_status_bar, terminal)
        self.connect_pane_action(pane, disconnect_button, "clicked", self.on_request_disconnect_pane, terminal)
        self.configure_terminal_interactions(terminal, session)
        session.split_terminals.append(terminal)
        session.active_terminal_ids.add(id(terminal))
        self.update_terminal_minimize_buttons(session)
        return terminal

    def wrap_terminal_in_scroller(self, terminal: Vte.Terminal) -> Gtk.ScrolledWindow:
        scroller = Gtk.ScrolledWindow()
        scroller.set_overflow(
            Gtk.Overflow.HIDDEN if self.store.data.app.theme == DARK_GLOW_THEME else Gtk.Overflow.VISIBLE
        )
        scroller.set_child(terminal)
        scroller.set_hexpand(True)
        scroller.set_vexpand(True)
        return scroller

    def replace_terminal_pane(self, old_child: Gtk.Widget, replacement: Gtk.Widget) -> bool:
        parent = old_child.get_parent()
        if isinstance(parent, Gtk.Paned):
            if parent.get_start_child() is old_child:
                parent.set_start_child(None)
                parent.set_start_child(replacement)
                return True
            if parent.get_end_child() is old_child:
                parent.set_end_child(None)
                parent.set_end_child(replacement)
                return True
            return False
        if isinstance(parent, Gtk.Box):
            parent.remove(old_child)
            parent.append(replacement)
            return True
        return False

    def start_local_split_terminal(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
        source_terminal: Vte.Terminal,
        fallback_working_directory: str | None = None,
        *,
        profile: LocalTerminalProfile | None = None,
        working_directory_override: str | None = None,
    ) -> None:
        pane = self.pane_state(session, terminal)
        is_root = terminal is session.terminal
        history_owner = self.root_history_owner(session) if is_root else pane
        if isinstance(pane, TerminalPane):
            pane.cancel_initial_local_command()
        pane.server_id = None
        pane.ssh_endpoint = None
        pane.local_profile_id = profile.id if profile is not None else None
        TerminalSessionsMixin.apply_pane_appearance(self, pane, reset=True)
        pane.title = self.local_terminal_session_title(profile)
        pane.started_at = time.monotonic()
        pane.connected = True
        pane.pending_reconnect = False
        pane.disconnect_requested = False
        self.set_status_button_action(pane.disconnect_button, self.t("disconnect"), visible=False)
        pane.disconnect_button.set_sensitive(True)
        self.update_pane_status(pane, "")
        session.connected = True
        try:
            command = self.build_local_terminal_command(profile)
        except ValueError as exc:
            message = self.t("local_terminal_invalid_arguments").format(error=exc)
            terminal.feed(f"{message}\r\n".encode())
            pane.connected = False
            self.mark_pane_for_reconnect(session, pane, message)
            return
        working_directory = working_directory_override or (
            self.local_terminal_profile_working_directory(profile)
            if profile is not None
            else self.local_terminal_working_directory(source_terminal, fallback_working_directory)
        )
        if is_root:
            session.started_at = pane.started_at
        self.store.record_history_start(history_owner, "local")
        try:
            child_process = self.spawn_local_terminal_process(
                pane,
                working_directory,
                command,
                build_terminal_environment(self.store.data.terminal.ls_colors),
            )
        except GLib.Error as exc:
            message = self.t("local_terminal_start_failed").format(error=exc.message)
            terminal.feed(f"{message}\r\n".encode())
            pane.connected = False
            self.store.record_history_end(history_owner, "failed", detail=exc.message)
            self.mark_pane_for_reconnect(session, pane, message)
            return
        pane.child_pid = child_process.pid
        pane.child_process = child_process
        log_event(
            "process.started",
            session_id=session.id,
            pane_id=pane.id,
            kind="local",
            pid=child_process.pid,
        )
        self.update_pane_status(pane, f"PID {child_process.pid}")
        if is_root:
            session.child_pid = child_process.pid
            session.child_process = child_process
            session.started_at = pane.started_at
            session.pending_reconnect = False
            self.sync_root_pane_state(session)
            pane.release_exit_handler()
            pane.exit_handler_id = terminal.connect("child-exited", self.on_process_terminal_exited, session)
        else:
            session.split_child_pids[id(terminal)] = child_process.pid
            session.split_processes[id(terminal)] = child_process
            self.connect_split_exit_handler(session, pane)
        self.start_terminal_timer(session, terminal)
        if profile is not None:
            self.schedule_initial_local_command(pane, profile.command_on_start)

    def start_ssh_split_terminal(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
        server: Server,
        *,
        announce: bool = True,
    ) -> None:
        server = replace(server)
        pane = self.pane_state(session, terminal)
        pane.server_id = server.id
        pane.ssh_endpoint = None
        pane.local_profile_id = None
        TerminalSessionsMixin.apply_pane_appearance(self, pane, reset=True)
        pane.title = server.name
        pane.started_at = time.monotonic()
        pane.connected = True
        pane.pending_reconnect = False
        pane.disconnect_requested = False
        self.set_status_button_action(pane.disconnect_button, self.t("disconnect"), visible=False)
        pane.disconnect_button.set_sensitive(True)
        self.update_pane_status(pane, "")
        session.connected = True
        try:
            host = validated_ssh_host(server.host, server.user, server.port)
        except InvalidSshEndpoint:
            message = self.t("ssh_invalid_endpoint")
            terminal.feed(f"{message}\r\n".encode())
            self.mark_pane_for_reconnect(session, pane, message)
            session.connected = bool(session.active_terminal_ids)
            return
        self.store.record_history_start(pane, "ssh", server)
        ssh_path = GLib.find_program_in_path("ssh")
        if ssh_path is None:
            message = self.t("ssh_missing")
            terminal.feed(f"{message}\r\n".encode())
            pane.connected = False
            self.store.record_history_end(pane, "failed", detail=message)
            self.mark_pane_for_reconnect(session, pane, message)
            return

        if server.password:
            generation = pane.timer_generation
            inspect_known_host_async(
                host,
                server.port,
                lambda known: self.finish_start_ssh_split_terminal(
                    session,
                    terminal,
                    server,
                    announce,
                    ssh_path,
                    known,
                ) if pane.timer_generation == generation else None,
            )
            return
        self.finish_start_ssh_split_terminal(session, terminal, server, announce, ssh_path, False)

    def finish_start_ssh_split_terminal(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
        server: Server,
        announce: bool,
        ssh_path: str,
        known_host: bool,
    ) -> None:
        pane = session.pane_for_terminal(terminal)
        if (
            self.session_registry.get(session.id) is not session
            or pane is None
            or pane.disconnect_requested
        ):
            return
        use_sshpass = bool(server.password and known_host)
        envv = build_terminal_environment(self.store.data.terminal.ls_colors)
        if server.password and not known_host:
            message = self.t("ssh_fingerprint_manual")
            terminal.feed(f"{message}\r\n\r\n".encode())
            self.toast_label.set_warning(message)
        if use_sshpass:
            sshpass_path = GLib.find_program_in_path("sshpass")
            if sshpass_path is None:
                message = self.t("sshpass_missing")
                terminal.feed(f"{message}\r\n".encode())
                pane.connected = False
                self.store.record_history_end(pane, "failed", detail=message)
                self.mark_pane_for_reconnect(session, pane, message)
                return
            command = build_ssh_command(server, ssh_path, sshpass_path=sshpass_path)
            display_command = build_ssh_command(
                server,
                ssh_path,
                sshpass_path=sshpass_path,
                include_startup_command=False,
            )
        else:
            command = build_ssh_command(server, ssh_path)
            display_command = build_ssh_command(server, ssh_path, include_startup_command=False)
        terminal.feed(
            f"{self.t('ssh_connecting_command').format(command=' '.join(display_command))}\r\n\r\n".encode()
        )
        try:
            child_process = spawn_terminal_process(
                terminal, None, command, envv, ssh_password=server.password if use_sshpass else "",
            )
        except GLib.Error as exc:
            message = self.t("ssh_start_failed").format(error=exc.message)
            terminal.feed(f"{message}\r\n".encode())
            pane.connected = False
            self.store.record_history_end(pane, "failed", detail=exc.message)
            self.mark_pane_for_reconnect(
                session,
                pane,
                self.t("ssh_start_failed_toast").format(name=server.name),
            )
            return
        pane.child_pid = child_process.pid
        pane.child_process = child_process
        pane.ssh_endpoint = self.ssh_endpoint(server)
        log_event(
            "process.started",
            session_id=session.id,
            pane_id=pane.id,
            kind="ssh",
            pid=child_process.pid,
        )
        self.update_pane_status(pane, f"PID {child_process.pid}")
        self.start_terminal_timer(session, terminal)
        session.split_child_pids[id(terminal)] = child_process.pid
        session.split_processes[id(terminal)] = child_process
        self.connect_split_exit_handler(session, pane)
        self.session_observer.connection_started(server.id)
        if announce:
            self.toast_label.set_label(self.t("session_opened").format(title=server.name))

    def local_terminal_working_directory(
        self,
        terminal: Vte.Terminal,
        fallback_working_directory: str | None = None,
    ) -> str:
        uri = terminal.get_current_directory_uri()
        if uri:
            parsed = urlparse(uri)
            if parsed.scheme == "file":
                return unquote(parsed.path)
        if fallback_working_directory:
            return fallback_working_directory
        return str(Path.home())

    def connect_split_exit_handler(self, session: TerminalSession, pane: TerminalPane) -> None:
        """A retried VTE keeps one subscription for its owning pane/session."""
        pane.exit_processed = False
        if pane.exit_handler_id is None:
            pane.exit_handler_id = pane.terminal.connect(
                "child-exited", self.on_split_terminal_exited, session
            )

    def on_split_terminal_exited(self, terminal: Vte.Terminal, _status: int, session: TerminalSession) -> None:
        pane = session.pane_for_terminal(terminal)
        if pane is None or getattr(pane, "exit_processed", False):
            return
        pane.exit_processed = True
        self.mark_terminal_inactive(terminal, session)
        if pane is not None:
            self.session_observer.pane_finished(pane)
            self.clear_terminal_process_state(session, terminal, pane)
            clean_exit = (
                self.ssh_status_is_clean_exit(_status)
                if pane.server_id is not None
                else self.child_status_successful(_status)
            )
            result = "disconnected" if pane.disconnect_requested else (
                "closed" if clean_exit else "failed"
            )
            log_event(
                "process.exited",
                session_id=session.id,
                pane_id=pane.id,
                kind="ssh" if pane.server_id is not None else "local",
                status=_status,
                result=result,
            )
            self.store.record_history_end(pane, result)
            pane.connected = False
            if getattr(pane, "retired", False):
                pane.release_exit_handler()
        self.session_observer.flush()
        if getattr(self, "shutdown_in_progress", False):
            return
        if pane is not None:
            pane.disconnect_button.set_sensitive(False)
            self.update_pane_status(pane,
                self.t("session_disconnected_status").format(title=pane.title)
                if pane.disconnect_requested
                else self.t("session_closed_status").format(title=pane.title)
            )
        if (
            pane is not None
            and not pane.disconnect_requested
            and not clean_exit
        ):
            self.mark_pane_for_reconnect(
                session,
                pane,
                self.t("connection_failed_toast").format(title=pane.title),
            )
            return
        if can_reopen_terminal(session, pane) and not self.store.data.app.close_tab_on_disconnect:
            session.connected = False
            self.show_terminal_reopen_action(session, terminal)
            return
        if terminal in session.split_terminals:
            session.split_terminals.remove(terminal)
        if self.should_close_tab_after_terminal_exit(session):
            self.close_tab(session.id, session.page, disconnect=False)
            return
        if not session.active_terminal_ids:
            session.connected = False
            root_pane = session.pane_for_terminal(session.terminal)
            if root_pane is not None:
                root_pane.disconnect_button.set_sensitive(False)
                self.update_pane_status(
                    root_pane,
                    self.t("session_closed_status").format(title=session.title),
                )
            self.update_session_tab_title(session, self.t("tab_closed_title").format(title=session.title))
        GLib.idle_add(self.remove_split_terminal_pane, terminal, session)

    def remove_split_terminal_pane(self, terminal: Vte.Terminal, session: TerminalSession) -> bool:
        pane = session.pane_for_terminal(terminal)
        if pane is None:
            return GLib.SOURCE_REMOVE
        parent = pane.container.get_parent()
        if not isinstance(parent, Gtk.Paned):
            return GLib.SOURCE_REMOVE

        sibling = (
            parent.get_end_child()
            if parent.get_start_child() is pane.container
            else parent.get_start_child()
        )
        if sibling is None:
            return GLib.SOURCE_REMOVE
        focus_target = self.active_terminal_in_split_subtree(session, sibling)
        self.clear_split_focus_before_replacement(parent)
        self.replace_split_container(parent, sibling)
        session.panes.pop(id(terminal), None)
        pane.retire()
        if pane.minimized or any(other.minimized for other in session.panes.values()):
            self.update_minimized_terminal_panes(session)
        else:
            self.update_terminal_minimize_buttons(session)
        if pane.command_completion is not None:
            self.update_tab_command_completion(session)
        log_event(
            "split.removed",
            session_id=session.id,
            pane_id=pane.id,
            remaining_panes=len(session.panes),
        )
        if self.should_close_tab_after_terminal_exit(session):
            self.close_tab(session.id, session.page, disconnect=False)
            return GLib.SOURCE_REMOVE
        if focus_target is None:
            active_panes = [item for item in session.active_panes() if not item.minimized]
            focus_target = active_panes[-1].terminal if active_panes else None
        if focus_target is not None:
            GLib.idle_add(self.restore_terminal_focus, focus_target)
        return GLib.SOURCE_REMOVE

    def active_terminal_in_split_subtree(
        self,
        session: TerminalSession,
        subtree: Gtk.Widget,
    ) -> Vte.Terminal | None:
        for pane in session.active_panes():
            if pane.minimized:
                continue
            widget: Gtk.Widget | None = pane.container
            while widget is not None:
                if widget is subtree:
                    return pane.terminal
                widget = widget.get_parent()
        return None

    @staticmethod
    def clear_split_focus_before_replacement(paned: Gtk.Paned) -> None:
        root = paned.get_root()
        get_focus = getattr(root, "get_focus", None)
        set_focus = getattr(root, "set_focus", None)
        focused = get_focus() if callable(get_focus) else None
        if focused is not None and callable(set_focus):
            set_focus(None)

    def restore_terminal_focus(self, terminal: Vte.Terminal) -> bool:
        terminal.grab_focus()
        return GLib.SOURCE_REMOVE

    def remove_terminal_pane_if_split(self, terminal: Vte.Terminal, session: TerminalSession) -> None:
        pane = session.pane_for_terminal(terminal)
        if pane is None:
            return
        parent = pane.container.get_parent()
        if not isinstance(parent, Gtk.Paned):
            return
        GLib.idle_add(self.remove_split_terminal_pane, terminal, session)

    def mark_terminal_inactive(self, terminal: Vte.Terminal, session: TerminalSession) -> None:
        session.active_terminal_ids.discard(id(terminal))

    def clear_terminal_process_state(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
        pane: TerminalPane,
    ) -> None:
        if isinstance(pane, TerminalPane):
            pane.cancel_initial_local_command()
            pane.close_command_completion_channel()
            if pane.command_completion is not None:
                pane.command_completion = None
                self.update_command_completion(session, pane)
        process = pane.child_process
        if isinstance(process, TerminalProcess):
            retained = (
                *getattr(self, "shutdown_terminal_processes", ()),
                *getattr(self, "orphaned_terminal_processes", ()),
            )
            snapshot = next(
                (
                    candidate for candidate in retained
                    if candidate.pid == process.pid
                    and candidate.start_time == process.start_time
                    and candidate.session_members
                ),
                None,
            )
            termination_pending = snapshot is not None
            if snapshot is None:
                snapshot = snapshot_terminal_process(process)
            if terminal_process_is_active(snapshot):
                self.retain_orphaned_terminal_process(snapshot)
                if not termination_pending and not getattr(self, "shutdown_in_progress", False):
                    self.terminate_terminal_process(snapshot)
        pane.child_pid = None
        pane.child_process = None
        pane.ssh_endpoint = None
        if terminal is session.terminal:
            session.child_pid = None
            session.child_process = None
        session.split_child_pids.pop(id(terminal), None)
        session.split_processes.pop(id(terminal), None)

    def finish_disconnected_root_pane_exit(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        self.update_pane_status(self.pane_state(session, terminal),
            self.t("session_disconnected_status").format(title=session.title)
        )
        if session.active_terminal_ids:
            self.remove_terminal_pane_if_split(terminal, session)
        elif not self.store.data.app.close_tab_on_disconnect:
            self.show_terminal_reopen_action(session, terminal)

    def show_terminal_reopen_action(self, session: TerminalSession, terminal: Vte.Terminal) -> None:
        pane = self.pane_state(session, terminal)
        if can_reopen_terminal(session, pane):
            self.set_status_button_action(
                pane.disconnect_button, self.t(terminal_action_label_key(session, pane)),
                "view-refresh-symbolic", visible=True,
            )
            pane.disconnect_button.remove_css_class("destructive-action")
            pane.disconnect_button.set_sensitive(True)

    def should_close_tab_after_terminal_exit(self, session: TerminalSession) -> bool:
        has_pending_reconnect = any(pane.pending_reconnect for pane in session.panes.values())
        return (
            self.store.data.app.close_tab_on_ssh_exit
            and not session.active_terminal_ids
            and not has_pending_reconnect
        )

    def replace_split_container(self, paned: Gtk.Paned, replacement: Gtk.Widget) -> bool:
        parent = paned.get_parent()
        paned.set_start_child(None)
        paned.set_end_child(None)
        if isinstance(parent, Gtk.Paned):
            if parent.get_start_child() is paned:
                parent.set_start_child(None)
                parent.set_start_child(replacement)
                return True
            if parent.get_end_child() is paned:
                parent.set_end_child(None)
                parent.set_end_child(replacement)
                return True
            return False
        if isinstance(parent, Gtk.Box):
            parent.remove(paned)
            parent.append(replacement)
            return True
        return False

    def new_tab_from_terminal_menu(self, popover: Gtk.Popover) -> None:
        popover.popdown()
        self.on_open_local_terminal(None)

    def close_tab_from_terminal_menu(self, popover: Gtk.Popover, session: TerminalSession) -> None:
        popover.popdown()
        self.on_request_close_tab(None, session.id, session.page)

    def toggle_session_status_bar_from_menu(
        self,
        popover: Gtk.Popover,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        popover.popdown()
        pane = self.pane_state(session, terminal)
        self.set_pane_status_bar_visibility(pane, not pane.status_bar.get_visible())
        terminal.grab_focus()

    def disconnect_from_terminal_menu(
        self,
        popover: Gtk.Popover,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        popover.popdown()
        self.on_request_disconnect_pane(None, session, terminal)

    def copy_terminal_selection(self, popover: Gtk.Popover, terminal: Vte.Terminal) -> None:
        popover.popdown()
        terminal.copy_clipboard_format(Vte.Format.TEXT)

    def paste_terminal_clipboard(self, popover: Gtk.Popover, terminal: Vte.Terminal) -> None:
        popover.popdown()
        terminal.grab_focus()
        terminal.paste_clipboard()

    def configure_terminal_from_menu(
        self,
        popover: Gtk.Popover,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        popover.popdown()
        pane = session.pane_for_terminal(terminal)
        if pane is None or pane.retired:
            return
        self.on_terminal_settings(None, self.window_for_session(session), pane=pane)

    def unregister_file_transfer(self, controller: ManagedTransfer) -> None:
        getattr(self, "file_transfer_panes", {}).pop(controller, None)
        controllers = getattr(self, "file_transfer_controllers", None)
        if controllers is not None:
            controllers.discard(controller)

    def cancel_file_transfers(
        self,
        session_id: str | None = None,
        *,
        close_dialog: bool = False,
    ) -> None:
        controllers = tuple(getattr(self, "file_transfer_controllers", ()))
        for controller in controllers:
            if session_id is None or controller.owner_session_id == session_id:
                controller.cancel_active_transfer(close_dialog=close_dialog)

    def local_directory_title(self, path: Path) -> str:
        try:
            resolved = path.resolve()
            if resolved == Path.home().resolve():
                return "~"
            return str(resolved)
        except OSError:
            return str(path)

    def directory_title_from_uri(self, uri: str | None) -> str:
        if not uri:
            return ""
        parsed = urlparse(uri)
        if parsed.scheme != "file":
            return ""
        path = Path(unquote(parsed.path))
        return self.local_directory_title(path)

    def local_session_cwd_title(self, session: TerminalSession) -> str:
        if session.child_pid is not None:
            try:
                return self.local_directory_title(Path(os.readlink(f"/proc/{session.child_pid}/cwd")))
            except OSError:
                pass
        return self.directory_title_from_uri(session.terminal.get_current_directory_uri())

    def update_local_session_directory_title(self, session: TerminalSession) -> None:
        if session.server_id is not None or session.title_locked:
            return
        title = self.local_session_cwd_title(session)
        if not title or title == session.last_directory_title:
            return
        session.last_directory_title = title
        session.title = title
        pane = session.pane_for_terminal(session.terminal)
        if pane is not None:
            pane.title = title
        self.update_session_tab_title(session, title)

    def apply_terminal_settings(self, terminal: Vte.Terminal) -> None:
        TerminalViewFactory(self.resolved_terminal_font_family).apply_settings(
            terminal,
            self.store.data.terminal,
            audible_bell=self.store.data.app.audible_bell,
        )
        TerminalSessionsMixin.apply_retron_terminal_background(self, terminal)

    def apply_retron_terminal_background(self, terminal: Vte.Terminal, override: str | None = None) -> None:
        runtime = getattr(self, "retron_runtime", None)
        if runtime is None and override is None:
            return
        values = runtime.terminal_background() if runtime is not None else None
        default = self.store.data.terminal.background
        background = parse_color(override or (values["background_color"] if values else default), default)
        if values:
            background.alpha = values["background_opacity"]
        terminal.set_color_background(background)

    def find_terminal_appearance(self, appearance_id: str | None) -> TerminalAppearance | None:
        return find_terminal_appearance(getattr(self.store.data, "terminal_appearances", ()), appearance_id)

    def terminal_appearance_for_pane(self, pane: TerminalPane) -> TerminalAppearance | None:
        data = getattr(getattr(self, "store", None), "data", None)
        appearances = getattr(data, "terminal_appearances", ())
        if not appearances:
            return None
        if pane.server_id is not None:
            record = find_server(data.servers, pane.server_id)
        elif pane.local_profile_id is not None:
            record = find_local_terminal_profile(data.local_terminals, pane.local_profile_id)
        else:
            return None
        return find_terminal_appearance(appearances, record.terminal_appearance_id) if record is not None else None

    def terminal_settings_for_appearance(self, appearance: TerminalAppearance | None) -> TerminalSettings:
        settings = self.store.data.terminal
        overrides = terminal_appearance_overrides(appearance)
        overrides.pop("show_session_status_bar", None)
        if "prompt_template" in overrides or "prompt_datetime" in overrides:
            default_datetime, default_template = split_prompt_datetime_template(settings.prompt_template)
            overrides["prompt_template"] = prompt_template_with_datetime(
                overrides.get("prompt_template", default_template), overrides.pop("prompt_datetime", default_datetime),
            )
        return replace(settings, **overrides) if overrides else settings

    def pane_base_appearance(self, pane: TerminalPane) -> TerminalAppearance | None:
        if pane.appearance_profile_id == "":
            return None
        if pane.appearance_profile_id is not None:
            appearance = TerminalSessionsMixin.find_terminal_appearance(self, pane.appearance_profile_id)
            if appearance is not None:
                return appearance
        return TerminalSessionsMixin.terminal_appearance_for_pane(self, pane)

    def pane_visual_appearance(self, pane: TerminalPane) -> TerminalAppearance | None:
        saved = TerminalSessionsMixin.pane_base_appearance(self, pane)
        override = pane.appearance_override
        if saved is not None and override is not None:
            return replace(saved, **terminal_appearance_overrides(override))
        return override or saved

    def set_pane_appearance(
        self, pane: TerminalPane, changes: dict, *, profile_id: str | None = None,
    ) -> None:
        if pane.retired or (profile_id is None and not changes):
            return
        if profile_id is not None:
            pane.appearance_profile_id = profile_id
            pane.appearance_override = None
        if changes:
            pane.appearance_override = replace(pane.appearance_override or TerminalAppearance("", ""), **changes)
        if profile_id is not None or "show_session_status_bar" in changes:
            pane.appearance_status_bar_visible = None
        self.apply_pane_appearance(pane, reset=profile_id is not None)

    def apply_pane_appearance(self, pane: TerminalPane, *, reset: bool = False) -> None:
        data = getattr(getattr(self, "store", None), "data", None)
        settings = getattr(data, "terminal", None)
        theme_foreground = getattr(settings, "foreground", None)
        if not isinstance(theme_foreground, str):
            return
        appearance = TerminalSessionsMixin.pane_visual_appearance(self, pane)
        foreground = appearance.foreground if appearance is not None else None
        background = appearance.background if appearance is not None else None
        if appearance is not None or reset:
            terminal_background = background
            if terminal_background is None and getattr(self, "retron_runtime", None) is None:
                terminal_background = settings.background
            pane.terminal.set_color_foreground(parse_color(foreground or theme_foreground, theme_foreground))
            TerminalSessionsMixin.apply_retron_terminal_background(self, pane.terminal, terminal_background)
        family = appearance.font_family if appearance is not None else None
        size = appearance.font_size if appearance is not None else None
        has_font_override = family is not None or size is not None
        if has_font_override or pane.has_appearance_font:
            font_family = self.resolved_terminal_font_family(family or settings.font_family)
            pane.terminal.set_font(Pango.FontDescription(f"{font_family} {size or settings.font_size}"))
            pane.has_appearance_font = has_font_override
        if isinstance(pane.container, Gtk.Box):
            if foreground or background:
                pane.set_status_bar_css(build_pane_status_css(
                    pane.status_bar_css_class,
                    rgba_to_hex(parse_color(foreground, theme_foreground)) if foreground else None,
                    rgba_to_hex(parse_color(background, settings.background)) if background else None,
                    rgba_to_hex(parse_color(theme_foreground, theme_foreground)),
                    rgba_to_hex(parse_color(settings.background, settings.background)),
                ))
            else:
                pane.set_status_bar_css(b"")
            self.apply_pane_status_bar_preferences(pane, appearance)

    def refresh_pane_appearances(self, *, server_id: str | None = None, local_profile_id: str | None = None) -> None:
        registry = getattr(self, "session_registry", None)
        if registry is None:
            return
        for session in registry.sessions():
            for pane in session.panes.values():
                if server_id is not None and pane.server_id != server_id:
                    continue
                if local_profile_id is not None and pane.local_profile_id != local_profile_id:
                    continue
                if not pane.retired:
                    self.apply_pane_appearance(pane, reset=True)

    def apply_terminal_settings_to_open_tabs(self) -> None:
        for session in self.session_registry.sessions():
            for pane in session.panes.values():
                if not pane.retired:
                    self.apply_terminal_settings(pane.terminal)
                    self.apply_pane_appearance(pane)

    def start_terminal_timer(self, session: TerminalSession, terminal: Vte.Terminal) -> None:
        pane = self.pane_state(session, terminal)
        pane.timer_generation += 1
        GLib.timeout_add_seconds(1, self.update_terminal_timer, session, terminal, pane.timer_generation)

    def update_terminal_timer(
        self, session: TerminalSession, terminal: Vte.Terminal, generation: int,
    ) -> bool:
        pane = session.pane_for_terminal(terminal)
        if pane is None or pane.retired or generation != pane.timer_generation or not pane.connected:
            return GLib.SOURCE_REMOVE
        if terminal is session.terminal:
            return self.update_session_timer(session)
        return self.update_pane_timer(session, terminal)

    def update_session_timer(self, session: TerminalSession) -> bool:
        if not session.connected:
            return GLib.SOURCE_REMOVE
        elapsed = int(time.monotonic() - session.started_at)
        hours, remainder = divmod(elapsed, 3600)
        minutes, seconds = divmod(remainder, 60)
        session.timer_label.set_label(f"{hours:02d}:{minutes:02d}:{seconds:02d}")
        self.update_local_session_directory_title(session)
        self.update_pane_status(self.pane_state(session, session.terminal))
        return GLib.SOURCE_CONTINUE

    def update_pane_timer(self, session: TerminalSession, terminal: Vte.Terminal) -> bool:
        pane = session.pane_for_terminal(terminal)
        if pane is None or not pane.connected:
            return GLib.SOURCE_REMOVE
        elapsed = int(time.monotonic() - pane.started_at)
        hours, remainder = divmod(elapsed, 3600)
        minutes, seconds = divmod(remainder, 60)
        pane.timer_label.set_label(f"{hours:02d}:{minutes:02d}:{seconds:02d}")
        self.update_pane_status(pane)
        return GLib.SOURCE_CONTINUE

    def terminate_split_processes(self, session: TerminalSession) -> bool:
        accepted = True
        for terminal_id, process in tuple(session.split_processes.items()):
            if not self.terminate_terminal_process(process):
                accepted = False
                continue
            pane = session.panes.get(terminal_id)
            if pane is not None:
                pane.disconnect_requested = True
            session.split_child_pids.pop(terminal_id, None)
            session.split_processes.pop(terminal_id, None)
        if not accepted:
            self.notify_session_termination_failed(session)
        return accepted

    def notify_session_termination_failed(self, session: TerminalSession) -> None:
        log_event("session.disconnect_failed", session_id=session.id)
        message = self.t("sigterm_failed")
        session.terminal.feed(f"{message}\r\n".encode())
        self.toast_label.set_error(message)

    def terminate_terminal_process(self, process: TerminalProcess, *, force: bool = False) -> bool:
        if not force:
            # Retain verified descendants before SIGTERM can remove the leader.
            process = snapshot_terminal_process(process)
        signum = signal.SIGKILL if force else signal.SIGTERM
        terminated = signal_terminal_process(process, signum)
        log_event(
            "process.termination_requested",
            pid=process.pid,
            signal=signum.name,
            accepted=terminated,
        )
        if terminated and not force:
            self.retain_orphaned_terminal_process(process)
        if terminated and not force and not getattr(self, "shutdown_in_progress", False):
            GLib.timeout_add(500, self.force_terminate_terminal_process, process)
        return terminated

    def retain_orphaned_terminal_process(self, process: TerminalProcess) -> None:
        identity = process.pid, process.start_time
        self.orphaned_terminal_processes = {
            candidate for candidate in getattr(self, "orphaned_terminal_processes", ())
            if (candidate.pid, candidate.start_time) != identity
        }
        self.orphaned_terminal_processes.add(process)
        if (getattr(self, "orphaned_cleanup_source", None) is None
                and not getattr(self, "shutdown_in_progress", False)):
            self.orphaned_cleanup_source = GLib.timeout_add_seconds(1, self.prune_orphaned_terminal_processes)

    def prune_orphaned_terminal_processes(self) -> bool:
        if not getattr(self, "shutdown_in_progress", False):
            self.orphaned_terminal_processes = {
                process for process in self.orphaned_terminal_processes if terminal_process_is_active(process)
            }
            if self.orphaned_terminal_processes:
                return GLib.SOURCE_CONTINUE
        self.orphaned_cleanup_source = None
        return GLib.SOURCE_REMOVE

    def stop_orphaned_terminal_cleanup(self, *_args) -> None:
        source = self.orphaned_cleanup_source
        if source is not None:
            self.orphaned_cleanup_source = None
            GLib.source_remove(source)

    def force_terminate_terminal_process(self, process: TerminalProcess) -> bool:
        if not terminal_process_is_active(process):
            orphaned = getattr(self, "orphaned_terminal_processes", None)
            if orphaned is not None:
                orphaned.discard(process)
            log_event(
                "process.force_termination_skipped",
                pid=process.pid,
                reason="already_exited",
            )
            return GLib.SOURCE_REMOVE
        self.terminate_terminal_process(process, force=True)
        return GLib.SOURCE_REMOVE

    def prepare_terminal_sessions_for_shutdown(self) -> None:
        pending_processes: set[TerminalProcess] = {
            snapshot_terminal_process(process)
            for process in getattr(self, "orphaned_terminal_processes", ())
        }
        for session in self.session_registry.sessions():
            session.disconnect_requested = True
            session.pending_reconnect = False
            process = getattr(session, "child_process", None)
            if isinstance(process, TerminalProcess):
                pending_processes.add(snapshot_terminal_process(process))
            for process in getattr(session, "split_processes", {}).values():
                if isinstance(process, TerminalProcess):
                    pending_processes.add(snapshot_terminal_process(process))
            for pane in session.panes.values():
                pane.disconnect_requested = True
                pane.pending_reconnect = False
            log_event(
                "session.shutdown_prepared",
                session_id=session.id,
                panes=len(session.panes),
            )
        self.shutdown_terminal_processes = tuple(pending_processes)

    def pending_shutdown_terminal_processes(self) -> tuple[TerminalProcess, ...]:
        candidates = set(getattr(self, "shutdown_terminal_processes", ()))
        candidates.update(getattr(self, "orphaned_terminal_processes", ()))
        pending = tuple(
            process
            for process in candidates
            if terminal_process_is_active(process)
        )
        self.shutdown_terminal_processes = pending
        self.orphaned_terminal_processes = set(pending)
        return pending

    def terminate_open_terminal_processes(self, *, force: bool = False) -> None:
        if getattr(self, "shutdown_in_progress", False):
            for process in self.pending_shutdown_terminal_processes():
                self.terminate_terminal_process(process, force=force)
            return
        for session in self.session_registry.sessions():
            if session.child_process is not None:
                self.terminate_terminal_process(session.child_process, force=force)
            for process in tuple(session.split_processes.values()):
                self.terminate_terminal_process(process, force=force)

    def close_pending_reconnect_pane(
        self,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        pane = self.pane_state(session, terminal)
        pane.pending_reconnect = False
        if len(session.panes) > 1:
            if terminal is session.terminal:
                session.pending_reconnect = False
            self.discard_unstarted_split_pane(session, terminal)
            return
        self.close_tab(session.id, session.page, disconnect=False)

    def on_request_disconnect_pane(
        self,
        _button: Gtk.Button | None,
        session: TerminalSession,
        terminal: Vte.Terminal,
    ) -> None:
        pane = self.pane_state(session, terminal)
        if can_reopen_terminal(session, pane):
            if getattr(self, "shutdown_in_progress", False):
                return
            pane.pending_reconnect = True
            if terminal is session.terminal:
                session.pending_reconnect = True
                if pane.server_id is None:
                    self.retry_local_terminal_session(session)
                else:
                    self.reconnect_session(session)
            else:
                self.retry_split_pane(session, terminal)
            terminal.grab_focus()
            return
        if not pane.connected:
            if pane.pending_reconnect:
                self.close_pending_reconnect_pane(session, terminal)
            return
        if not self.store.data.app.confirm_disconnect:
            self.disconnect_pane(session, terminal)
            return
        self.confirm_session_action(
            session,
            self.t("end_local_terminal" if pane.server_id is None else "disconnect_session_title"),
            self.t("end_local_terminal_detail" if pane.server_id is None else "disconnect_session_detail").format(title=pane.title),
            self.t("end_local_terminal" if pane.server_id is None else "disconnect_session_confirm"),
            lambda: self.disconnect_pane(session, terminal),
        )

    def disconnect_pane(self, session: TerminalSession, terminal: Vte.Terminal) -> None:
        pane = self.pane_state(session, terminal)
        if not pane.connected:
            if pane.pending_reconnect:
                self.close_pending_reconnect_pane(session, terminal)
            return
        pane.disconnect_requested = True
        log_event("split.disconnect_requested", session_id=session.id, pane_id=pane.id)
        process = pane.child_process
        if process is not None and not self.terminate_terminal_process(process):
            log_event("split.disconnect_failed", session_id=session.id, pane_id=pane.id)
            message = self.t("sigterm_failed")
            terminal.feed(f"{message}\r\n".encode())
            self.toast_label.set_error(message)
            pane.disconnect_requested = False
            return
        pane.disconnect_button.set_sensitive(False)
        self.update_pane_status(pane, self.t("session_disconnected_status").format(title=pane.title))
        terminal.feed(f"\r\n{self.t('session_disconnected_terminal')}\r\n".encode())
        self.toast_label.set_label(self.t("session_disconnected_toast").format(title=pane.title))
        if process is None:
            self.mark_terminal_inactive(terminal, session)
            pane.connected = False
            if terminal is session.terminal:
                session.connected = bool(session.active_terminal_ids)
            self.store.record_history_end(pane, "disconnected")
            log_event("split.disconnect_finished", session_id=session.id, pane_id=pane.id)
            self.remove_terminal_pane_if_split(terminal, session)
            if not self.store.data.app.close_tab_on_disconnect:
                self.show_terminal_reopen_action(session, terminal)
        if (
            not (session.active_terminal_ids - {id(terminal)})
            and not any(
                other.pending_reconnect for other in session.panes.values() if other is not pane
            )
            and self.store.data.app.close_tab_on_disconnect
        ):
            self.close_tab(session.id, session.page, disconnect=False)

    def disconnect_session(self, session: TerminalSession) -> bool:
        if not session.connected:
            return True
        log_event("session.disconnect_requested", session_id=session.id, panes=len(session.panes))
        root = session.pane_for_terminal(session.terminal)
        if (session.child_process is not None and not session.disconnect_requested
                and not (root is not None and root.disconnect_requested)
                and not self.terminate_terminal_process(session.child_process)):
            self.notify_session_termination_failed(session)
            return False
        session.disconnect_requested = True
        if root is not None:
            root.disconnect_requested = True
        if not self.terminate_split_processes(session):
            return False
        for pane in session.panes.values():
            pane.disconnect_requested = True
        self.session_observer.pane_finished(session)
        self.session_observer.flush()
        session.connected = False
        session.disconnect_button.set_sensitive(False)
        for pane in session.panes.values():
            self.update_pane_status(pane, self.t("session_disconnected_status").format(title=pane.title))
        session.terminal.feed(f"\r\n{self.t('session_disconnected_terminal')}\r\n".encode())
        self.update_session_tab_title(session, self.t("tab_disconnected_title").format(title=session.title))
        self.toast_label.set_label(self.t("session_disconnected_toast").format(title=session.title))
        if self.store.data.app.close_tab_on_disconnect:
            self.close_tab(session.id, session.page, disconnect=False)
        return True

    def confirm_session_action(
        self,
        session: TerminalSession,
        title: str,
        message: str,
        confirm_label: str,
        on_confirm: Any,
    ) -> None:
        dialog = Gtk.AlertDialog(message=title, detail=message)
        dialog.set_buttons([self.t("cancel"), confirm_label])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)
        dialog.choose(
            self.window_for_session(session),
            None,
            self.on_confirm_session_action,
            (dialog, session, on_confirm),
        )

    def on_confirm_session_action(
        self,
        _source: Gtk.AlertDialog,
        result: Gio.AsyncResult,
        data: tuple[Gtk.AlertDialog, TerminalSession, Any],
    ) -> None:
        dialog, _session, on_confirm = data
        try:
            response = dialog.choose_finish(result)
        except GLib.Error:
            return
        if response == 1:
            GLib.idle_add(self.run_confirmed_session_action, on_confirm)

    def run_confirmed_session_action(self, on_confirm: Any) -> bool:
        on_confirm()
        return GLib.SOURCE_REMOVE

    def on_terminal_exited(
        self,
        terminal: Vte.Terminal,
        _status: int,
        server_name: str,
        session: TerminalSession,
    ) -> None:
        self.mark_terminal_inactive(terminal, session)
        pane = self.pane_state(session, terminal)
        self.session_observer.pane_finished(session)
        self.clear_terminal_process_state(session, terminal, pane)
        self.session_observer.flush()
        clean_exit = self.ssh_status_is_clean_exit(_status)
        result = "disconnected" if pane.disconnect_requested else (
            "closed" if clean_exit else "failed"
        )
        log_event(
            "process.exited",
            session_id=session.id,
            pane_id=pane.id,
            kind="ssh",
            status=_status,
            result=result,
        )
        self.store.record_history_end(self.root_history_owner(session), result)
        pane.connected = False
        if getattr(pane, "retired", False):
            pane.release_exit_handler()
        if getattr(self, "shutdown_in_progress", False):
            return
        self.update_pane_status(pane)
        pane.disconnect_button.set_sensitive(False)
        if not pane.disconnect_requested and clean_exit and session.active_terminal_ids:
            self.remove_terminal_pane_if_split(terminal, session)
            return
        session.connected = bool(session.active_terminal_ids)
        if pane.disconnect_requested:
            self.finish_disconnected_root_pane_exit(session, terminal)
            return
        if clean_exit:
            if self.should_close_tab_after_terminal_exit(session):
                self.close_tab(session.id, session.page, disconnect=False)
                self.toast_label.set_label(self.t("session_closed_toast").format(title=server_name))
                return
            self.remove_terminal_pane_if_split(terminal, session)
            self.update_pane_status(pane, self.t("session_closed_status").format(title=session.title))
            self.update_session_tab_title(session, self.t("tab_closed_title").format(title=session.title))
            self.toast_label.set_label(self.t("session_closed_toast").format(title=server_name))
            return
        self.mark_session_for_reconnect(session, self.t("connection_failed_toast").format(title=server_name))
