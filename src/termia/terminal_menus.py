# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Vte", "3.91")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, Gio, GLib, Graphene, Gtk, Vte

from .connection_utils import find_server
from .keybindings import keybinding_accelerator
from .tabs import DETACHED_PANE_WINDOW_CLASS
from .terminal_menu_actions import (
    TerminalMenuActions,
    status_bar_action_label_key,
    terminal_action_label_key,
)
from .ui_state import TerminalPane, TerminalSession


def _clear_initial_menu_selection(widget: Gtk.Widget) -> bool:
    """Clear the initial native menu highlight once, preserving later navigation."""
    if isinstance(widget, Gtk.PopoverMenu):
        if not widget.get_visible() or getattr(widget, "_termia_target", None) is None:
            return GLib.SOURCE_REMOVE
        # VTE can reclaim focus later in the same pointer event.
        # Restore it on idle before removing the initial highlight.
        focused = widget.get_root().get_focus()
        if focused is None or not focused.is_ancestor(widget):
            widget.child_focus(Gtk.DirectionType.TAB_FORWARD)
    if widget.get_css_name() == "modelbutton":
        widget.unset_state_flags(Gtk.StateFlags.SELECTED)
        return GLib.SOURCE_REMOVE
    child = widget.get_first_child()
    while child is not None:
        if child.get_css_name() == "modelbutton":
            child.unset_state_flags(Gtk.StateFlags.SELECTED)
            return GLib.SOURCE_REMOVE
        _clear_initial_menu_selection(child)
        child = child.get_next_sibling()
    return GLib.SOURCE_REMOVE


class TerminalMenusMixin:
    def on_terminal_right_click(
        self, gesture: Gtk.GestureClick, _n_press: int, x: float, y: float,
        session: TerminalSession, terminal: Vte.Terminal,
    ) -> None:
        # A release event may still carry BUTTON3_MASK. Other held buttons
        # belong to an unfinished pointer sequence (for example VTE selection).
        other_buttons = (Gdk.ModifierType.BUTTON1_MASK | Gdk.ModifierType.BUTTON2_MASK
                         | Gdk.ModifierType.BUTTON4_MASK | Gdk.ModifierType.BUTTON5_MASK)
        if gesture is not None and gesture.get_current_event_state() & other_buttons:
            return
        pane = session.pane_for_terminal(terminal)
        window = terminal.get_root()
        if pane is None or not isinstance(window, Gtk.Window):
            return
        valid, point = terminal.compute_point(window.get_child(), Graphene.Point().init(x, y))
        if not valid or self.session_registry.get(session.id) is not session:
            return
        terminal.grab_focus()
        menus = getattr(self, "_terminal_context_menus", None)
        if menus is None:
            menus = self._terminal_context_menus = {}
        popover = menus.get(window)
        if popover is None:
            popover = Gtk.PopoverMenu.new_from_model_full(Gio.Menu(), Gtk.PopoverMenuFlags.NESTED)
            popover.add_css_class("termia-menu-popover")
            popover.set_has_arrow(False)
            popover.set_cascade_popdown(False)
            popover.set_parent(window.get_child())
            popover.connect("closed", self.on_native_terminal_menu_closed)
            menus[window] = popover
            window.connect("destroy", self.on_terminal_context_window_destroy)
        popover.popdown()
        self.populate_terminal_menu(popover, session, terminal, pane, window)
        self.configure_terminal_submenu_leave(popover)
        rect = Gdk.Rectangle()
        rect.x, rect.y = int(point.x), int(point.y)
        rect.width = rect.height = 1
        popover.set_pointing_to(rect)
        popover.popup()
        GLib.idle_add(_clear_initial_menu_selection, popover)

    def populate_terminal_status_options_menu(
        self, popover: Gtk.PopoverMenu, session: TerminalSession, terminal: Vte.Terminal,
    ) -> None:
        pane = session.pane_for_terminal(terminal)
        window = terminal.get_root()
        if (pane is None or pane.retired or not isinstance(window, Gtk.Window)
                or self.session_registry.get(session.id) is not session):
            return
        self.populate_terminal_menu(popover, session, terminal, pane, window, status_options=True)
        GLib.idle_add(_clear_initial_menu_selection, popover)

    def populate_terminal_menu(
        self, popover: Gtk.PopoverMenu, session: TerminalSession, terminal: Vte.Terminal,
        pane: TerminalPane, window: Gtk.Window, *, status_options: bool = False,
    ) -> None:
        actions: TerminalMenuActions = self.terminal_menu_actions
        target = (session, terminal, pane, window)
        popover._termia_target = target
        group = Gio.SimpleActionGroup()
        menu = Gio.Menu()

        def add(model, name, label, callback, accelerator="", *, enabled=True):
            action = Gio.SimpleAction.new(name, None)
            action.set_enabled(enabled)

            def activate(_action, _parameter):
                if getattr(popover, "_termia_target", None) is not target:
                    return
                popover._termia_target = None
                popover.popdown()

                def dispatch():
                    if (
                        self.session_registry.get(session.id) is session
                        and session.pane_for_terminal(terminal) is pane
                        and terminal.get_root() is window and window.get_visible()
                        and not getattr(self, "shutdown_in_progress", False)
                    ):
                        callback()
                    return GLib.SOURCE_REMOVE

                GLib.timeout_add(100, dispatch)

            action.connect("activate", activate)
            group.add_action(action)
            item = Gio.MenuItem.new(self.t(label), f"terminal-menu.{name}")
            accelerator = keybinding_accelerator(accelerator)
            if accelerator:
                item.set_attribute_value("accel", GLib.Variant("s", accelerator))
            model.append_item(item)

        if status_options and window.has_css_class(DETACHED_PANE_WINDOW_CLASS):
            add(menu, "reattach", "reattach_tab", lambda: actions.reattach_tab(popover, session))
        add(menu, "disconnect", terminal_action_label_key(session, pane),
            lambda: actions.disconnect(popover, session, terminal))
        if not status_options:
            self.append_terminal_context_actions(menu, add, popover, session, terminal, pane)
        if actions.run_snippet is not None:
            add(menu, "snippet", "run_snippet", lambda: actions.run_snippet(popover, session, terminal))
        add(menu, "configure", "configure_terminal", lambda: actions.configure(popover, session, terminal))
        if status_options:
            minimize_button = pane.status_bar._termia_minimize_button
            add(menu, "minimize", "minimize_terminal_pane",
                lambda: self.minimize_terminal_pane(session, pane), enabled=minimize_button.get_sensitive())
            if actions.can_detach_pane(session, pane):
                add(menu, "detach-pane", "detach_terminal_pane", lambda: actions.detach_pane(session, pane))
        else:
            if actions.session_statistics is not None:
                add(menu, "statistics", "session_statistics",
                    lambda: actions.session_statistics(popover, session, terminal))
            self.append_terminal_context_submenus(menu, add, popover, session, terminal)
        popover.insert_action_group("terminal-menu", group)
        popover.set_menu_model(menu)

    def append_terminal_context_actions(self, menu, add, popover, session, terminal, pane) -> None:
        actions = self.terminal_menu_actions
        add(menu, "status", status_bar_action_label_key(pane.status_bar.get_visible()),
            lambda: actions.toggle_status_bar(popover, session, terminal))
        if session.detached_window is not None:
            add(menu, "reattach", "reattach_tab", lambda: actions.reattach_tab(popover, session))
        add(menu, "copy", "copy", lambda: actions.copy(popover, terminal),
            self.store.data.app.keybindings.get("copy", ""))
        add(menu, "paste", "paste", lambda: actions.paste(popover, terminal),
            self.store.data.app.keybindings.get("paste", ""))
        server_id = pane.server_id
        if server_id is not None and find_server(self.store.data.servers, server_id) is not None:
            def server_action(callback):
                server = find_server(self.store.data.servers, server_id)
                if server is not None:
                    callback(popover, session, server, pane)

            if actions.browse_files is not None:
                add(menu, "sftp", "sftp_browse", lambda: server_action(actions.browse_files))
            if actions.send_files is not None:
                add(menu, "send", "send_files_to_server", lambda: server_action(actions.send_files))

    def append_terminal_context_submenus(self, menu, add, popover, session, terminal) -> None:
        actions = self.terminal_menu_actions
        section = Gio.Menu()
        split = Gio.Menu()
        for direction in ("up", "down", "right", "left"):
            add(split, f"split-{direction}", f"split_{direction}",
                lambda value=direction: actions.split(popover, session, terminal, value))
        add(split, "split-connection", "open_connection_in_split",
            lambda: actions.split_connection(popover, session, terminal))
        section.append_submenu(self.t("split"), split)
        tab = Gio.Menu()
        for name, label, callback in (
            ("rename", "rename_tab", lambda: actions.rename_tab(popover, session)),
            ("duplicate", "duplicate_tab", lambda: actions.duplicate_tab(popover, session)),
            ("new", "new_tab", lambda: actions.new_tab(popover)),
        ):
            accelerator = (
                self.store.data.app.keybindings.get("new_local_terminal", "")
                if name == "new" else ""
            )
            add(tab, name, label, callback, accelerator)
        add(tab, "close", "close_tab", lambda: actions.close_tab(popover, session))
        section.append_submenu(self.t("tab"), tab)
        menu.append_section(None, section)

    def on_native_terminal_menu_closed(self, popover: Gtk.PopoverMenu) -> None:
        pending = getattr(popover, "_termia_leave_id", None)
        if pending is not None:
            GLib.source_remove(pending)
            popover._termia_leave_id = None
        target = getattr(popover, "_termia_target", None)

        def clear_target():
            if popover.get_visible():
                return GLib.SOURCE_REMOVE
            if getattr(popover, "_termia_target", None) is target:
                popover._termia_target = None
            if not popover.get_visible() and getattr(popover, "_termia_target", None) is None:
                # Hidden menus must not retain closed sessions via callbacks.
                popover.insert_action_group("terminal-menu", None)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(clear_target)

    def configure_terminal_submenu_leave(self, popover: Gtk.PopoverMenu) -> None:
        """Keep Termia's leave-to-close behavior around native nested menus."""
        hovered = set()
        popover._termia_hovered = hovered
        popover._termia_submenu_keyboard = False
        panels = []

        def watch_keyboard(widget):
            controller = Gtk.EventControllerKey.new()
            controller.set_name("termia-submenu-keyboard")
            controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

            def use_keyboard(_controller, _keyval, _keycode, _state):
                popover._termia_submenu_keyboard = True
                return False

            controller.connect("key-pressed", use_keyboard)
            widget.add_controller(controller)

        if not getattr(popover, "_termia_submenu_keys_installed", False):
            watch_keyboard(popover)
            popover._termia_submenu_keys_installed = True

        def changed(_controller, entered, widget):
            if entered:
                popover._termia_submenu_keyboard = False
                hovered.add(widget)
            else:
                hovered.discard(widget)
            pending = getattr(popover, "_termia_leave_id", None)
            if pending is not None:
                GLib.source_remove(pending)
                popover._termia_leave_id = None
            if not hovered and popover.get_visible():
                def close_if_outside():
                    popover._termia_leave_id = None
                    if getattr(popover, "_termia_hovered", None) is hovered and not hovered:
                        for panel in panels:
                            panel.popdown()
                    return GLib.SOURCE_REMOVE

                popover._termia_leave_id = GLib.timeout_add(120, close_if_outside)

        def note_pointer(*_args):
            popover._termia_submenu_keyboard = False

        def watch(widget, *, opens_submenu=False):
            controller = Gtk.EventControllerMotion()
            controller.set_name("termia-submenu-leave")
            controller.connect("enter", lambda source, _x, _y: changed(source, True, widget))
            controller.connect("leave", lambda source: changed(source, False, widget))
            controller.connect("motion", note_pointer)
            widget.add_controller(controller)
            if opens_submenu:
                click = Gtk.GestureClick.new()
                click.set_button(Gdk.BUTTON_PRIMARY)
                click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
                click.connect("pressed", note_pointer)
                widget.add_controller(click)

        def focus_submenu(panel):
            panel.child_focus(Gtk.DirectionType.TAB_FORWARD)
            if popover._termia_submenu_keyboard:
                return

            def clear_pointer_highlight():
                if (popover._termia_hovered is hovered and popover.get_visible()
                        and panel.get_visible() and not popover._termia_submenu_keyboard):
                    root = panel.get_root()
                    focused = root.get_focus() if isinstance(root, Gtk.Window) else None
                    if (focused is not None and focused.is_ancestor(panel)
                            and focused.get_css_name() == "modelbutton"
                            and not focused.get_state_flags() & Gtk.StateFlags.PRELIGHT):
                        focused.unset_state_flags(Gtk.StateFlags.SELECTED)
                return GLib.SOURCE_REMOVE

            GLib.idle_add(clear_pointer_highlight)

        def restore_parent_focus(panel):
            parent = panel.get_parent()
            root = parent.get_ancestor(Gtk.Popover) if parent is not None else None
            if root is not None and root.get_visible():
                parent.grab_focus()

        def visit(widget):
            if isinstance(widget, Gtk.Popover) and widget is not popover:
                # The root owns dismissal; nested pointer grabs would prevent
                # outside clicks from closing it after a submenu is hidden.
                widget.set_autohide(False)
                widget.connect("show", focus_submenu)
                widget.connect("closed", restore_parent_focus)
                panels.append(widget)
                watch(widget)
                watch_keyboard(widget)
            elif isinstance(widget, Gtk.Label) and widget.get_label() in {self.t("split"), self.t("tab")}:
                watch(widget.get_parent(), opens_submenu=True)
            child = widget.get_first_child()
            while child is not None:
                visit(child)
                child = child.get_next_sibling()

        visit(popover)

    def dispose_terminal_context_menu(self, window: Gtk.Window) -> None:
        popover = getattr(self, "_terminal_context_menus", {}).pop(window, None)
        if popover is not None:
            popover._termia_target = None
            popover.popdown()
            popover.insert_action_group("terminal-menu", None)
            if popover.get_parent() is not None:
                popover.unparent()

    def on_terminal_context_window_destroy(self, window: Gtk.Window) -> None:
        self.dispose_terminal_context_menu(window)
