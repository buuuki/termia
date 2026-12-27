# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import weakref

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, Graphene, Gtk, Pango

from .debug import log_event
from .dialog_window import DialogWindow
from .file_transfer import FileTransferController
from .menu_selection import clear_initial_menu_selection
from .styles import TERMINAL_NOTICE_DURATION_MS
from .ui_state import SignalConnections, TerminalPane, TerminalSession

try:
    gi.require_version("GdkWayland", "4.0")
    from gi.repository import GdkWayland
except (ImportError, ValueError):
    GdkWayland = None

TERMINAL_TAB_DND_MIME_TYPE = "application/x-termia-terminal-tab-id"
TERMINAL_PANE_DND_MIME_TYPE = "application/x-termia-terminal-pane"
DESKTOP_DROP_MIME_TYPE = "application/x-rootwindow-drop"
DETACHED_PANE_WINDOW_CLASS = "termia-detached-pane-window"
DETACHED_FOLD_DURATION_US = 320_000
DETACHED_PANE_CONSTRAINED_STATES = (
    Gdk.ToplevelState.MAXIMIZED | Gdk.ToplevelState.FULLSCREEN | Gdk.ToplevelState.TILED
    | Gdk.ToplevelState.TOP_TILED | Gdk.ToplevelState.BOTTOM_TILED
    | Gdk.ToplevelState.LEFT_TILED | Gdk.ToplevelState.RIGHT_TILED
)


def is_unclaimed_desktop_drop(drag: Gdk.Drag, reason: Gdk.DragCancelReason) -> bool:
    # Some backends explicitly report an outside drop without a desktop target.
    return (
        reason == Gdk.DragCancelReason.NO_TARGET
        and drag.get_formats().contain_mime_type(DESKTOP_DROP_MIME_TYPE)
        and drag.get_device().get_surface_at_position()[0] is None
    )


def is_detached_pane_session(session: TerminalSession) -> bool:
    window = session.detached_window
    return (
        isinstance(window, Gtk.Window)
        and window.has_css_class(DETACHED_PANE_WINDOW_CLASS)
        and len(session.panes) == 1
    )


class TabsMixin:
    TAB_OVERFLOW_EPSILON = 1.0
    TAB_DRAG_HOVER_DELAY_MS = 450

    def visible_terminal_page(self) -> Gtk.Widget | None:
        return self.terminal_stack.get_visible_child()

    def add_session_to_main_view(self, session: TerminalSession) -> None:
        self.terminal_stack.add_named(session.page, session.id)
        self.session_tab_bar.append(session.tab_label)
        if hasattr(session, "panes"):
            self.update_terminal_minimize_buttons(session)
        self.update_session_tab_bar_visibility()
        self.set_active_session(session.id)
        self.sync_window_title_with_visible_session()
        log_event("tab.attached", session_id=session.id)

    @staticmethod
    def tab_reveal_scroll_value(
        current: float,
        page_size: float,
        lower: float,
        upper: float,
        tab_start: float,
        tab_end: float,
    ) -> float:
        maximum = max(lower, upper - page_size)
        if tab_start < current:
            return max(lower, tab_start)
        if tab_end > current + page_size:
            return min(maximum, tab_end - page_size)
        return min(maximum, max(lower, current))

    @classmethod
    def tab_strip_has_overflow(
        cls,
        *,
        page_size: float,
        lower: float,
        upper: float,
    ) -> bool:
        """Return whether the tab strip is wider than its viewport."""
        return upper - lower > page_size + cls.TAB_OVERFLOW_EPSILON

    def visible_sessions_in_tab_order(self) -> list[TerminalSession]:
        sessions_by_label = {
            session.tab_label: session
            for session in self.session_registry.sessions()
            if session.detached_window is None
        }
        ordered: list[TerminalSession] = []
        child = self.session_tab_bar.get_first_child()
        while child is not None:
            session = sessions_by_label.get(child)
            if session is not None:
                ordered.append(session)
            child = child.get_next_sibling()
        return ordered

    def set_active_session(self, session_id: str) -> None:
        session = self.session_registry.get(session_id)
        if session is None or session.detached_window is not None:
            return
        self.terminal_stack.set_visible_child(session.page)
        self.update_session_tab_states()
        self.schedule_active_tab_reveal()
        self.focus_visible_session_terminal(session)
        log_event("tab.selected", session_id=session.id)

    @staticmethod
    def focus_visible_session_terminal(session: TerminalSession) -> None:
        panes = getattr(session, "panes", {})
        root = panes.get(id(session.terminal))
        if root is not None and not root.minimized:
            session.terminal.grab_focus()
            return
        visible = next((pane for pane in panes.values() if not pane.minimized and not pane.retired), None)
        (visible.terminal if visible is not None else session.terminal).grab_focus()

    @staticmethod
    def style_command_completion(widget: Gtk.Widget, status: int | None) -> None:
        for css_class, matches in (
            ("termia-command-succeeded", status == 0),
            ("termia-command-failed", status is not None and status != 0),
        ):
            if matches:
                widget.add_css_class(css_class)
            else:
                widget.remove_css_class(css_class)

    def update_tab_command_completion(self, session: TerminalSession) -> None:
        badge = getattr(session.tab_label, "_termia_completion_badge", None)
        if badge is None:
            return
        completion = max(
            (pane.command_completion for pane in session.active_panes() if pane.command_completion is not None),
            default=None,
        )
        status = completion[1] if completion is not None else None
        self.style_command_completion(session.tab_label, status)
        badge.set_label("✓" if status == 0 else "!")
        badge.set_visible(status is not None)

    def update_session_tab_states(self) -> None:
        visible_page = self.terminal_stack.get_visible_child()
        pane_drag = getattr(self, "split_pane_drag", None)
        drag_source = pane_drag.session if pane_drag is not None else None
        tab_drag_id = getattr(self, "tab_drag_session_id", None)
        source_id = tab_drag_id if tab_drag_id is not None and self.session_registry.contains(tab_drag_id) else None
        if (source_id is None and drag_source is not None
                and (drag_source.detached_window is None or is_detached_pane_session(drag_source))
                and self.session_registry.get(drag_source.id) is drag_source
                and drag_source.pane_for_terminal(pane_drag.pane.terminal) is pane_drag.pane):
            source_id = drag_source.id
        destination = None
        for session in self.session_registry.sessions():
            active = visible_page is session.page and session.detached_window is None
            if active:
                session.tab_label.add_css_class("active")
            else:
                session.tab_label.remove_css_class("active")
            if active and source_id is not None and session.id != source_id:
                destination = session.tab_label
        self.set_tab_drag_destination(destination)
        if tab_drag_id is None:
            self.invalidate_tab_overflow_menu()

    def set_tab_drag_destination(self, tab: Gtk.Widget | None) -> None:
        previous = getattr(self, "tab_drag_destination", None)
        if previous is tab:
            return
        if previous is not None:
            previous.remove_css_class("termia-tab-drag-destination")
        self.tab_drag_destination = tab
        if tab is not None:
            tab.add_css_class("termia-tab-drag-destination")

    def schedule_active_tab_reveal(self) -> None:
        pending_id = getattr(self, "active_tab_reveal_id", None)
        if pending_id is not None:
            GLib.source_remove(pending_id)
        self.active_tab_reveal_id = None
        if getattr(self, "tab_drag_session_id", None) is not None:
            return
        self.active_tab_reveal_id = GLib.idle_add(self.reveal_active_tab)

    def reveal_active_tab(self) -> bool:
        self.active_tab_reveal_id = None
        if getattr(self, "tab_drag_session_id", None) is not None:
            return GLib.SOURCE_REMOVE
        visible_page = self.terminal_stack.get_visible_child()
        active_session = next(
            (
                session
                for session in self.visible_sessions_in_tab_order()
                if session.page is visible_page
            ),
            None,
        )
        if active_session is None:
            return GLib.SOURCE_REMOVE
        ok, bounds = active_session.tab_label.compute_bounds(self.session_tab_bar)
        if not ok:
            return GLib.SOURCE_REMOVE
        adjustment = self.session_tab_scroller.get_hadjustment()
        adjustment.set_value(
            self.tab_reveal_scroll_value(
                adjustment.get_value(),
                adjustment.get_page_size(),
                adjustment.get_lower(),
                adjustment.get_upper(),
                bounds.get_x(),
                bounds.get_x() + bounds.get_width(),
            )
        )
        return GLib.SOURCE_REMOVE

    def on_tab_scroll_adjustment_changed(
        self,
        adjustment: Gtk.Adjustment,
        *_args: object,
    ) -> None:
        self.schedule_active_tab_reveal()
        self.schedule_tab_overflow_visibility()

    def schedule_tab_overflow_visibility(self) -> None:
        pending_id = getattr(self, "tab_overflow_visibility_id", None)
        if pending_id is not None:
            GLib.source_remove(pending_id)
        self.tab_overflow_visibility_id = GLib.idle_add(self.update_tab_overflow_visibility)

    def update_tab_overflow_visibility(self) -> bool:
        self.tab_overflow_visibility_id = None
        if not self.session_tab_controls.get_visible():
            self.tab_overflow_button.set_visible(False)
            return GLib.SOURCE_REMOVE
        adjustment = self.session_tab_scroller.get_hadjustment()
        self.tab_overflow_button.set_visible(
            self.tab_strip_has_overflow(
                page_size=adjustment.get_page_size(),
                lower=adjustment.get_lower(),
                upper=adjustment.get_upper(),
            )
        )
        return GLib.SOURCE_REMOVE

    def initialize_tab_overflow_menu(self) -> None:
        popover = Gtk.PopoverMenu.new_from_model(None)
        popover.add_css_class("termia-menu-popover")
        group = Gio.SimpleActionGroup()
        select = Gio.SimpleAction.new_stateful("select", GLib.VariantType.new("s"),
                                              GLib.Variant("s", ""))
        host_ref = weakref.ref(self)
        popover_ref = popover.weak_ref()

        def activate(_action, parameter):
            session_id = parameter.get_string()
            current = popover_ref()
            if current is None:
                return
            current.popdown()

            def dispatch():
                host = host_ref()
                if host is None or getattr(host, "shutdown_in_progress", False):
                    return GLib.SOURCE_REMOVE
                session = host.session_registry.get(session_id)
                if session is not None and session.detached_window is None:
                    host.set_active_session(session_id)
                return GLib.SOURCE_REMOVE

            GLib.idle_add(dispatch)

        def prepare_menu(_popover):
            host = host_ref()
            if host is not None:
                host.refresh_tab_overflow_menu()

        select.connect("activate", activate)
        group.add_action(select)
        popover.insert_action_group("tab-overflow", group)
        self.tab_overflow_menu = Gio.Menu()
        self.tab_overflow_select_action = select
        self.tab_overflow_entries = None
        popover.set_menu_model(self.tab_overflow_menu)
        popover.connect("show", prepare_menu)
        self.tab_overflow_button.set_popover(popover)

    def invalidate_tab_overflow_menu(self) -> None:
        """Dismiss stale contents; refresh only when GTK next shows the menu."""
        if not hasattr(self, "tab_overflow_button"):
            return
        popover = self.tab_overflow_button.get_popover()
        if popover is not None and popover.get_visible():
            popover.popdown()

    def refresh_tab_overflow_menu(self) -> None:
        sessions = self.visible_sessions_in_tab_order()
        entries = tuple((session.id, self.session_tab_display_title(session))
                        for session in sessions)
        if entries != self.tab_overflow_entries:
            self.tab_overflow_menu.remove_all()
            for session_id, title in entries:
                item = Gio.MenuItem.new(title, None)
                item.set_action_and_target_value(
                    "tab-overflow.select", GLib.Variant("s", session_id)
                )
                self.tab_overflow_menu.append_item(item)
            self.tab_overflow_entries = entries
        visible_page = self.terminal_stack.get_visible_child()
        selected_id = next((session.id for session in sessions
                            if session.page is visible_page), "")
        self.tab_overflow_select_action.set_state(GLib.Variant("s", selected_id))
        self.configure_overflow_labels(
            self.tab_overflow_button.get_popover(), {title for _id, title in entries}
        )

    @staticmethod
    def configure_overflow_labels(widget: Gtk.Widget, titles: set[str]) -> None:
        """Keep native menu labels readable for long session titles."""
        if isinstance(widget, Gtk.Label) and widget.get_label() in titles:
            widget.set_wrap(True)
            widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            widget.set_max_width_chars(50)
            widget.set_ellipsize(Pango.EllipsizeMode.NONE)
            widget.set_tooltip_text(widget.get_label())
        child = widget.get_first_child()
        while child is not None:
            TabsMixin.configure_overflow_labels(child, titles)
            child = child.get_next_sibling()

    @staticmethod
    def session_tab_display_title(session: TerminalSession) -> str:
        child = session.tab_label.get_first_child()
        if isinstance(child, Gtk.Label):
            return child.get_label()
        if isinstance(child, Gtk.Box):
            label = child.get_first_child()
            if isinstance(label, Gtk.Label):
                return label.get_label()
        return session.title

    def remove_session_from_main_view(self, session: TerminalSession) -> None:
        if getattr(self, "tab_drag_session_id", None) == session.id:
            self.stop_tab_drag_scroll()
        if session.detached_window is None:
            parent = session.tab_label.get_parent()
            if parent is self.session_tab_bar:
                self.session_tab_bar.remove(session.tab_label)
            if session.page.get_parent() is self.terminal_stack:
                self.terminal_stack.remove(session.page)
        self.update_session_tab_states()
        self.update_session_tab_bar_visibility()

    def update_session_tab_bar_visibility(self) -> None:
        visible_sessions = [session for session in self.session_registry.sessions() if session.detached_window is None]
        has_multiple_tabs = len(visible_sessions) > 1
        has_minimized = any(any(pane.minimized for pane in getattr(session, "panes", {}).values())
                            for session in visible_sessions)
        self.session_tab_controls.set_visible(has_multiple_tabs or has_minimized)
        self.tab_overflow_button.set_visible(False)
        if has_multiple_tabs:
            self.schedule_tab_overflow_visibility()
        self.invalidate_tab_overflow_menu()

    def sync_window_title_with_visible_session(self) -> None:
        visible_sessions = [session for session in self.session_registry.sessions() if session.detached_window is None]
        title = "Termia"
        if len(visible_sessions) == 1:
            session = visible_sessions[0]
            if session.server_id is None and session.title_locked:
                title = session.title
        if self.store.read_only:
            suffix = f" ({self.t('read_only_badge')})"
            if not title.endswith(suffix):
                title += suffix
        self.set_title(title)

    def focus_available_session_after_close(
        self,
        closed_session_id: str,
        previous_order: list[TerminalSession],
    ) -> None:
        closed_index = next(
            (index for index, session in enumerate(previous_order) if session.id == closed_session_id),
            -1,
        )
        if closed_index < 0:
            return
        focus_candidates = [
            *reversed(previous_order[:closed_index]),
            *previous_order[closed_index + 1 :],
        ]
        for session in focus_candidates:
            if self.session_registry.contains(session.id) and session.detached_window is None:
                self.set_active_session(session.id)
                return

    def update_session_tab_title(self, session: TerminalSession, title: str) -> None:
        child = session.tab_label.get_first_child()
        if isinstance(child, Gtk.Label):
            child.set_label(title)
        elif isinstance(child, Gtk.Box):
            label = child.get_first_child()
            if isinstance(label, Gtk.Label):
                label.set_label(title)
        self.invalidate_tab_overflow_menu()
        self.schedule_active_tab_reveal()
        self.schedule_tab_overflow_visibility()

    def build_tab_label(self, title: str, session_id: str, page: Gtk.Widget) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        signals = box._termia_signals = SignalConnections()
        box.add_css_class("termia-tab-label")
        box.set_hexpand(False)
        box.set_size_request(118, -1)
        box.set_can_target(True)
        box.set_margin_start(0)
        box.set_margin_end(0)
        label = Gtk.Label(label=title)
        label.add_css_class("termia-tab-title")
        label.set_hexpand(True)
        label.set_single_line_mode(True)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_width_chars(8)
        label.set_max_width_chars(8)
        label.set_tooltip_text(title)
        label.set_can_target(False)
        label.set_margin_start(4)
        label.set_margin_end(4)
        close_button = Gtk.Button(icon_name="window-close-symbolic")
        close_button.add_css_class("termia-tab-close")
        close_button.set_has_frame(False)
        close_button.set_tooltip_text(self.t("close_tab"))
        signals.connect(close_button, "clicked", self.on_request_close_tab, session_id, page)
        left_click = Gtk.GestureClick.new()
        left_click.set_button(1)
        signals.connect(left_click, "pressed", self.on_tab_left_press, session_id)
        box.add_controller(left_click)
        middle_click = Gtk.GestureClick.new()
        middle_click.set_button(2)
        signals.connect(middle_click, "pressed", self.on_tab_middle_press, session_id, page)
        box.add_controller(middle_click)
        drag_source = Gtk.DragSource.new()
        drag_source.set_actions(Gdk.DragAction.MOVE)
        signals.connect(drag_source, "prepare", self.on_tab_drag_prepare, session_id, box)
        signals.connect(drag_source, "drag-begin", self.on_tab_drag_begin, session_id, box)
        signals.connect(drag_source, "drag-cancel", self.on_tab_drag_cancel)
        signals.connect(drag_source, "drag-end", self.on_tab_drag_end, session_id)
        box.add_controller(drag_source)
        pane_drop_target = Gtk.DropTargetAsync.new(
            Gdk.ContentFormats.new([TERMINAL_PANE_DND_MIME_TYPE]), Gdk.DragAction.MOVE,
        )
        pane_drop_target.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        signals.connect(pane_drop_target, "accept", self.on_tab_pane_drop_accept, session_id)
        signals.connect(pane_drop_target, "drag-enter", self.on_tab_pane_drop_motion, session_id, box)
        signals.connect(pane_drop_target, "drag-motion", self.on_tab_pane_drop_motion, session_id, box)
        signals.connect(pane_drop_target, "drag-leave", self.on_tab_pane_drop_leave, box)
        signals.connect(pane_drop_target, "drop", self.on_tab_pane_drop, session_id, box)
        box.add_controller(pane_drop_target)
        right_click = Gtk.GestureClick.new()
        right_click.set_button(3)
        signals.connect(right_click, "pressed", self.on_tab_right_click, session_id, box)
        box.add_controller(right_click)
        badge = Gtk.Label(visible=False, can_target=False)
        badge.add_css_class("termia-command-completion-badge")
        box._termia_completion_badge = badge
        box.append(label)
        box.append(badge)
        minimized = Gtk.MenuButton(visible=False, has_frame=False)
        minimized.add_css_class("termia-tab-minimized")
        indicator = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        indicator.append(Gtk.Image.new_from_icon_name("view-grid-symbolic"))
        count = Gtk.Label()
        indicator.append(count)
        minimized.set_child(indicator)
        popover = Gtk.Popover()
        popover.add_css_class("termia-menu-popover")
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroll = Gtk.ScrolledWindow(max_content_height=300, propagate_natural_height=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(rows)
        popover.set_child(scroll)
        signals.connect(popover, "show", self.populate_minimized_panes_menu, session_id, rows)
        minimized.set_popover(popover)
        box._termia_minimized_menu = (minimized, count, rows)
        box.append(minimized)
        box.append(close_button)
        return box

    def update_minimized_panes_menu(self, session: TerminalSession, *, highlight: bool = False) -> None:
        menu = getattr(session.tab_label, "_termia_minimized_menu", None)
        if menu is None:
            return
        button, count, rows = menu
        total = sum(pane.minimized and not pane.retired for pane in session.panes.values())
        label = self.t("minimized_terminal_panes").format(count=total)
        count.set_label(str(total))
        button.set_tooltip_text(label)
        button.update_property([Gtk.AccessibleProperty.LABEL], [label])
        button.set_visible(total > 0)
        popover = button.get_popover()
        if total and popover.get_visible() and getattr(self, "split_pane_drag", None) is None:
            self.populate_minimized_panes_menu(popover, session.id, rows)
        self.update_session_tab_bar_visibility()
        if highlight and total and button.get_settings().get_property("gtk-enable-animations"):
            self.highlight_minimized_panes_button(button)

    @staticmethod
    def highlight_minimized_panes_button(button: Gtk.MenuButton) -> None:
        css_class = "termia-minimized-notice"
        tab_label = button.get_parent()
        timeout = getattr(button, "_termia_minimized_notice_timeout", None)
        if timeout is not None:
            GLib.source_remove(timeout)
            button.remove_css_class(css_class)
            if tab_label is not None:
                tab_label.remove_css_class(css_class)
        button.add_css_class(css_class)
        if tab_label is not None:
            tab_label.add_css_class(css_class)
        button_ref = button.weak_ref()
        tab_ref = tab_label.weak_ref() if tab_label is not None else None

        def finish():
            widget = button_ref()
            if widget is not None:
                widget._termia_minimized_notice_timeout = None
                widget.remove_css_class(css_class)
            tab = tab_ref() if tab_ref is not None else None
            if tab is not None:
                tab.remove_css_class(css_class)
            return GLib.SOURCE_REMOVE

        button._termia_minimized_notice_timeout = GLib.timeout_add(TERMINAL_NOTICE_DURATION_MS, finish)

    def populate_minimized_panes_menu(self, popover: Gtk.Popover, session_id: str, rows: Gtk.Box) -> None:
        while (child := rows.get_first_child()) is not None:
            rows.remove(child)
        session = self.session_registry.get(session_id)
        if session is None or session.detached_window is not None:
            return
        panes = [pane for pane in session.panes.values() if pane.minimized and not pane.retired]
        titles = [pane.title for pane in panes]
        for index, pane in enumerate(panes, start=1):
            title = pane.title if titles.count(pane.title) == 1 else f"{pane.title} · {index}"
            row = Gtk.Button(label=title, has_frame=False)
            row.set_tooltip_text(self.t("restore_minimized_terminal_pane").format(title=title))
            row.connect("clicked", self.on_minimized_pane_clicked, popover, session, pane)
            self.install_terminal_pane_drag(row, pane, popover=popover)
            rows.append(row)

    def on_minimized_pane_clicked(self, _button, popover, session, pane) -> None:
        popover.popdown()
        self.restore_minimized_terminal_pane(session, pane)

    def on_tab_left_press(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        _x: float,
        _y: float,
        session_id: str,
    ) -> None:
        visible_page = self.visible_terminal_page()
        previous = next(
            (session.id for session in self.visible_sessions_in_tab_order() if session.page is visible_page),
            None,
        )
        self.tab_press_selection = (session_id, previous)
        self.set_active_session(session_id)

    def on_tab_middle_press(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        _x: float,
        _y: float,
        session_id: str,
        page: Gtk.Widget,
    ) -> None:
        self.request_close_tab(session_id, page)

    def on_tab_drag_prepare(
        self,
        _source: Gtk.DragSource,
        _x: float,
        _y: float,
        session_id: str,
        _tab: Gtk.Widget,
    ) -> Gdk.ContentProvider | None:
        session = self.session_registry.get(session_id)
        if session is None or session.detached_window is not None:
            return None
        menu = getattr(_tab, "_termia_minimized_menu", None)
        if menu is not None and menu[0].get_visible():
            widget = _tab.pick(_x, _y, Gtk.PickFlags.DEFAULT)
            if widget is not None and (widget is menu[0] or widget.is_ancestor(menu[0])):
                return None
        internal = Gdk.ContentProvider.new_for_bytes(
            TERMINAL_TAB_DND_MIME_TYPE, GLib.Bytes.new(session_id.encode("utf-8"))
        )
        desktop = Gdk.ContentProvider.new_for_bytes(DESKTOP_DROP_MIME_TYPE, GLib.Bytes.new(b""))
        return Gdk.ContentProvider.new_union([internal, desktop])

    def on_tab_drag_begin(
        self,
        source: Gtk.DragSource,
        drag: Gdk.Drag,
        session_id: str,
        tab: Gtk.Widget,
    ) -> None:
        self.stop_tab_drag_scroll()
        self.clear_tab_drag_hover()
        self.tab_drag_session_id = session_id
        self.tab_drag = drag
        self.tab_drag_internal_drop = False
        if drag.get_formats().contain_mime_type(DESKTOP_DROP_MIME_TYPE):
            drag.connect("dnd-finished", self.schedule_tab_desktop_drop)
        pressed_id, previous_id = getattr(self, "tab_press_selection", (None, None))
        self.tab_press_selection = (None, None)
        previous = self.session_registry.get(previous_id) if pressed_id == session_id else None
        if previous is not None and previous.detached_window is None:
            self.set_active_session(previous.id)
        else:
            self.set_active_session(session_id)
        self.tab_drag_initial_order = tuple(
            session.id for session in self.visible_sessions_in_tab_order()
        )
        self.pending_tab_drop = None
        tab.add_css_class("dragging")
        source.set_icon(Gtk.WidgetPaintable.new(tab), tab.get_allocated_width() // 2, tab.get_allocated_height() // 2)

    def on_tab_drag_cancel(self, _source: Gtk.DragSource, drag: Gdk.Drag, reason: Gdk.DragCancelReason) -> bool:
        return is_unclaimed_desktop_drop(drag, reason) and self.schedule_tab_desktop_drop(drag)

    def schedule_tab_desktop_drop(self, drag: Gdk.Drag) -> bool:
        if (getattr(self, "tab_drag", None) != drag or getattr(self, "tab_drag_internal_drop", False)
                or getattr(self, "shutdown_in_progress", False)):
            return False
        session_id = getattr(self, "tab_drag_session_id", None)
        session = self.session_registry.get(session_id)
        if session is None or session.detached_window is not None:
            return False
        self.finish_terminal_tab_drag(drag, session_id)

        def detach():
            if (self.session_registry.get(session.id) is session and session.detached_window is None
                    and not getattr(self, "shutdown_in_progress", False)):
                self.detach_tab(None, session)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(detach)
        return True

    def on_tab_drag_end(
        self,
        _source: Gtk.DragSource,
        drag: Gdk.Drag,
        _delete_data: bool,
        session_id: str,
    ) -> None:
        self.finish_terminal_tab_drag(drag, session_id)

    def finish_terminal_tab_drag(self, drag: Gdk.Drag, session_id: str) -> None:
        if (getattr(self, "tab_drag", None) != drag
                or getattr(self, "tab_drag_session_id", None) != session_id):
            return
        self.tab_drag_session_id = None
        self.tab_drag = None
        self.stop_tab_drag_scroll()
        self.clear_tab_drag_hover()
        self.clear_tab_merge_preview()
        self.set_tab_drag_destination(None)
        session = self.session_registry.get(session_id)
        if session is not None:
            session.tab_label.remove_css_class("dragging")
        initial_order = getattr(self, "tab_drag_initial_order", None)
        self.tab_drag_initial_order = None
        final_order = tuple(session.id for session in self.visible_sessions_in_tab_order())
        if initial_order is not None and final_order != initial_order:
            self.invalidate_tab_overflow_menu()
        self.schedule_active_tab_reveal()

    def tab_pane_drop_source(self, drop: Gdk.Drop, session_id: str) -> tuple[TerminalSession, TerminalPane] | None:
        source = self.dragged_terminal_pane(drop)
        if source is None or self.pane_move_destination(*source, self.session_registry.get(session_id)) is None:
            return None
        return source

    def on_tab_pane_drop_accept(self, _controller, drop, session_id: str) -> bool:
        return self.tab_pane_drop_source(drop, session_id) is not None

    def on_tab_pane_drop_motion(self, controller, drop, _x, _y, session_id: str, tab: Gtk.Widget) -> Gdk.DragAction:
        if self.tab_pane_drop_source(drop, session_id) is None:
            self.on_tab_pane_drop_leave(controller, drop, tab)
            return Gdk.DragAction(0)
        if getattr(self, "pane_hover_tab", None) is not tab:
            self.clear_pane_tab_hover()
            self.pane_hover_tab = tab
            target = self.session_registry.get(session_id)
            if target.page is not self.visible_terminal_page():
                self.pane_tab_hover_timeout = GLib.timeout_add(
                    self.TAB_DRAG_HOVER_DELAY_MS, self.activate_hovered_pane_tab, drop, session_id, tab,
                )
        return Gdk.DragAction.MOVE

    def activate_hovered_pane_tab(self, drop: Gdk.Drop, session_id: str, tab: Gtk.Widget) -> bool:
        self.pane_tab_hover_timeout = None
        if self.pane_hover_tab is tab and self.tab_pane_drop_source(drop, session_id) is not None:
            self.set_active_session(session_id)
        return GLib.SOURCE_REMOVE

    def on_tab_pane_drop_leave(self, _controller, _drop, tab: Gtk.Widget) -> None:
        if getattr(self, "pane_hover_tab", None) is tab:
            self.clear_pane_tab_hover()

    def clear_pane_tab_hover(self) -> None:
        self.pane_hover_tab = None
        timeout = getattr(self, "pane_tab_hover_timeout", None)
        self.pane_tab_hover_timeout = None
        if timeout is not None:
            GLib.source_remove(timeout)

    def on_tab_pane_drop(self, controller, drop, _x, _y, _session_id: str, tab: Gtk.Widget) -> bool:
        self.on_tab_pane_drop_leave(controller, drop, tab)
        return False

    def install_tab_merge_drop_target(self) -> None:
        target = Gtk.DropTargetAsync.new(
            Gdk.ContentFormats.new([TERMINAL_TAB_DND_MIME_TYPE]), Gdk.DragAction.MOVE,
        )
        target.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        target.connect("accept", self.on_tab_bar_drop_accept)
        target.connect("drag-enter", self.on_tab_merge_motion)
        target.connect("drag-motion", self.on_tab_merge_motion)
        target.connect("drag-leave", self.clear_tab_merge_preview)
        target.connect("drop", self.on_tab_merge_drop)
        self.terminal_stack.add_controller(target)

        pane_target = Gtk.DropTargetAsync.new(
            Gdk.ContentFormats.new([TERMINAL_PANE_DND_MIME_TYPE]), Gdk.DragAction.MOVE,
        )
        pane_target.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        pane_target.connect("accept", self.on_pane_split_accept)
        pane_target.connect("drag-enter", self.on_pane_split_motion)
        pane_target.connect("drag-motion", self.on_pane_split_motion)
        pane_target.connect("drag-leave", self.clear_tab_merge_preview)
        pane_target.connect("drop", self.on_pane_split_drop)
        self.terminal_stack.add_controller(pane_target)

    def visible_drop_session(self) -> TerminalSession | None:
        page = self.visible_terminal_page()
        return next((session for session in self.visible_sessions_in_tab_order() if session.page is page), None)

    def tab_merge_destination(self, controller, drop, x: float, y: float):
        if not self.on_tab_bar_drop_accept(controller, drop):
            return None
        source = self.session_registry.get(self.tab_drag_session_id)
        target = self.visible_drop_session()
        if target is None or target is source:
            return None
        location = self.split_drop_location(target, x, y)
        if location is not None:
            pane, direction = location
            if self.can_merge_terminal_tabs(source, target, pane):
                return source, target, pane, direction
        return None

    def split_drop_location(self, target: TerminalSession, x: float, y: float):
        for pane in target.panes.values():
            if getattr(pane, "minimized", False):
                continue
            valid, bounds = pane.container.compute_bounds(self.terminal_stack)
            if not valid or not bounds.get_width() or not bounds.get_height():
                continue
            horizontal = (x - bounds.get_x()) / bounds.get_width()
            vertical = (y - bounds.get_y()) / bounds.get_height()
            if 0 <= horizontal <= 1 and 0 <= vertical <= 1:
                distances = (horizontal, 1 - horizontal, vertical, 1 - vertical)
                direction = ("left", "right", "up", "down")[distances.index(min(distances))]
                return pane, direction
        return None

    def on_tab_merge_motion(self, controller, drop, x: float, y: float) -> Gdk.DragAction:
        destination = self.tab_merge_destination(controller, drop, x, y)
        if destination is None:
            self.clear_tab_merge_preview()
            return Gdk.DragAction(0)
        _, _, pane, direction = destination
        return self.show_split_drop_preview(pane, direction)

    def show_split_drop_preview(self, pane: TerminalPane, direction: str | None = None) -> Gdk.DragAction:
        overlay = pane.container.get_last_child()
        if not isinstance(overlay, Gtk.Overlay):
            self.clear_tab_merge_preview()
            return Gdk.DragAction(0)
        width, height = overlay.get_width(), overlay.get_height()
        geometry = (overlay, direction, width, height)
        previous = getattr(self, "tab_merge_preview", None)
        if previous is None or previous[0] != geometry:
            self.clear_tab_merge_preview()
            preview = Gtk.Box(can_target=False)
            preview.add_css_class("termia-tab-merge-preview")
            if direction in {"left", "right"}:
                preview.set_halign(Gtk.Align.START if direction == "left" else Gtk.Align.END)
                preview.set_size_request(width // 2, -1)
            elif direction in {"up", "down"}:
                preview.set_valign(Gtk.Align.START if direction == "up" else Gtk.Align.END)
                preview.set_size_request(-1, height // 2)
            overlay.add_overlay(preview)
            self.tab_merge_preview = (geometry, preview)
        return Gdk.DragAction.MOVE

    def clear_pane_swap_preview(self, pane: TerminalPane) -> None:
        current = getattr(self, "tab_merge_preview", None)
        if current is None:
            return
        (overlay, direction, _, _), _preview = current
        if direction is None and overlay is pane.container.get_last_child():
            self.clear_tab_merge_preview()

    def clear_tab_merge_preview(self, *_args) -> None:
        previous = getattr(self, "tab_merge_preview", None)
        if previous is not None:
            self.tab_merge_preview = None
            geometry, preview = previous
            geometry[0].remove_overlay(preview)

    def on_tab_merge_drop(self, controller, drop, x: float, y: float) -> bool:
        destination = self.tab_merge_destination(controller, drop, x, y)
        self.clear_tab_merge_preview()
        if destination is None:
            return False
        # The drag was verified as this window's current tab drag. Finish it
        # before removing the widget that owns the drag source.
        drag = drop.get_drag()
        self.tab_drag_internal_drop = True
        drop.finish(Gdk.DragAction.MOVE)
        self.finish_terminal_tab_drag(drag, destination[0].id)

        def merge():
            self.merge_terminal_tabs(*destination)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(merge)
        return True

    def on_pane_split_accept(self, _controller, drop: Gdk.Drop) -> bool:
        source = self.dragged_terminal_pane(drop)
        return source is not None and self.pane_move_destination(*source, self.visible_drop_session()) is not None

    def pane_split_destination(self, drop: Gdk.Drop, x: float, y: float):
        source = self.dragged_terminal_pane(drop)
        target = self.visible_drop_session()
        if source is None or target is None:
            return None
        location = self.split_drop_location(target, x, y)
        if location is not None:
            pane, direction = location
            if self.pane_move_destination(*source, target, destination=pane) is not None:
                return source, target, pane, direction
        return None

    def on_pane_split_motion(self, _controller, drop, x: float, y: float) -> Gdk.DragAction:
        destination = self.pane_split_destination(drop, x, y)
        if destination is None:
            self.clear_tab_merge_preview()
            return Gdk.DragAction(0)
        _, _, pane, direction = destination
        return self.show_split_drop_preview(pane, direction)

    def on_pane_split_drop(self, _controller, drop, x: float, y: float) -> bool:
        location = self.pane_split_destination(drop, x, y)
        self.clear_tab_merge_preview()
        if location is None:
            return False
        (source, moving), target, destination, direction = location
        # End the native drag before reparenting the status bar that owns it.
        self.finish_terminal_pane_drop(drop)

        def move():
            if not self.move_terminal_pane_to_tab(source, moving, target.id, destination=destination, direction=direction):
                self.set_active_session(source.id)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(move)
        return True

    def on_tab_bar_drop_accept(self, _target: Gtk.DropTargetAsync, drop: Gdk.Drop) -> bool:
        session = self.session_registry.get(getattr(self, "tab_drag_session_id", None))
        return bool(
            session is not None and session.detached_window is None
            and not getattr(self, "shutdown_in_progress", False)
            and getattr(self, "tab_drag", None) is not None
            and drop.get_drag() == self.tab_drag
            and drop.get_formats().contain_mime_type(TERMINAL_TAB_DND_MIME_TYPE)
        )

    def on_tab_bar_drop_motion(self, target: Gtk.DropTargetAsync, drop: Gdk.Drop, x: float, y: float) -> Gdk.DragAction:
        if not self.on_tab_bar_drop_accept(target, drop):
            self.stop_tab_drag_scroll()
            self.clear_tab_drag_hover()
            return Gdk.DragAction(0)
        valid, point = self.session_tab_scroller.compute_point(
            self.session_tab_bar, Graphene.Point().init(x, y)
        )
        if not valid:
            self.stop_tab_drag_scroll()
            self.clear_tab_drag_hover()
            return Gdk.DragAction(0)
        adjustment = self.session_tab_scroller.get_hadjustment()
        delta = self.tab_drag_scroll_delta(x, adjustment.get_page_size())
        position = adjustment.get_value()
        can_scroll = (
            (delta < 0 and position > adjustment.get_lower())
            or (delta > 0 and position < adjustment.get_upper() - adjustment.get_page_size())
        )
        if not can_scroll:
            self.stop_tab_drag_scroll()
            self.schedule_tab_drag_hover(point.x, point.y)
        else:
            self.clear_tab_drag_hover()
            self.tab_drag_scroll_context = (target, drop, x, y)
            if getattr(self, "tab_drag_scroll_id", None) is None:
                self.tab_drag_scroll_id = GLib.timeout_add(35, self.scroll_tabs_during_drag)
        return Gdk.DragAction.MOVE

    def schedule_tab_drag_hover(self, x: float, y: float) -> None:
        for session in self.visible_sessions_in_tab_order():
            if session.id == self.tab_drag_session_id:
                continue
            valid, bounds = session.tab_label.compute_bounds(self.session_tab_bar)
            if not valid:
                continue
            if (not bounds.get_x() <= x < bounds.get_x() + bounds.get_width()
                    or not bounds.get_y() <= y < bounds.get_y() + bounds.get_height()):
                continue
            if getattr(self, "tab_drag_hover_id", None) != session.id:
                self.clear_tab_drag_hover()
                self.tab_drag_hover_id = session.id
                if session.page is not self.visible_terminal_page():
                    self.tab_drag_hover_timeout = GLib.timeout_add(
                        self.TAB_DRAG_HOVER_DELAY_MS, self.activate_hovered_tab, session.id, self.tab_drag,
                    )
            return
        self.clear_tab_drag_hover()

    def activate_hovered_tab(self, session_id: str, drag: Gdk.Drag) -> bool:
        self.tab_drag_hover_timeout = None
        session = self.session_registry.get(session_id)
        if (self.tab_drag is drag and self.tab_drag_hover_id == session_id
                and session is not None and session.detached_window is None
                and not getattr(self, "shutdown_in_progress", False)):
            self.set_active_session(session_id)
        return GLib.SOURCE_REMOVE

    def clear_tab_drag_hover(self) -> None:
        timeout = getattr(self, "tab_drag_hover_timeout", None)
        self.tab_drag_hover_timeout = None
        self.tab_drag_hover_id = None
        if timeout is not None:
            GLib.source_remove(timeout)

    @staticmethod
    def tab_drag_scroll_delta(x: float, width: float) -> float:
        if width <= 0 or x < 0 or x > width:
            return 0
        edge = min(56.0, width / 4)
        if x < edge:
            return -max(6.0, 24.0 * (edge - x) / edge)
        if x > width - edge:
            return max(6.0, 24.0 * (x - width + edge) / edge)
        return 0

    def stop_tab_drag_scroll(self) -> None:
        source_id = getattr(self, "tab_drag_scroll_id", None)
        self.tab_drag_scroll_id = None
        self.tab_drag_scroll_context = None
        if source_id is not None:
            GLib.source_remove(source_id)

    def scroll_tabs_during_drag(self) -> bool:
        context = getattr(self, "tab_drag_scroll_context", None)
        if context is None:
            self.tab_drag_scroll_id = None
            return GLib.SOURCE_REMOVE
        target, drop, x, y = context
        if not self.on_tab_bar_drop_accept(target, drop) or not self.session_tab_scroller.get_mapped():
            self.tab_drag_scroll_id = None
            self.tab_drag_scroll_context = None
            return GLib.SOURCE_REMOVE
        adjustment = self.session_tab_scroller.get_hadjustment()
        previous = adjustment.get_value()
        maximum = max(adjustment.get_lower(), adjustment.get_upper() - adjustment.get_page_size())
        value = min(maximum, max(adjustment.get_lower(), previous +
                    self.tab_drag_scroll_delta(x, adjustment.get_page_size())))
        valid, point = self.session_tab_scroller.compute_point(
            self.session_tab_bar, Graphene.Point().init(x, y)
        )
        if not valid or value == previous:
            self.tab_drag_scroll_id = None
            self.tab_drag_scroll_context = None
            if valid:
                self.schedule_tab_drag_hover(point.x, point.y)
            return GLib.SOURCE_REMOVE
        adjustment.set_value(value)
        return GLib.SOURCE_CONTINUE

    def on_tab_bar_drop_leave(self, *_args) -> None:
        self.stop_tab_drag_scroll()
        self.clear_tab_drag_hover()

    def on_tab_bar_drop(self, target: Gtk.DropTargetAsync, drop: Gdk.Drop, x: float, y: float) -> bool:
        self.stop_tab_drag_scroll()
        self.clear_tab_drag_hover()
        if not self.on_tab_bar_drop_accept(target, drop):
            return False
        valid, point = self.session_tab_scroller.compute_point(
            self.session_tab_bar, Graphene.Point().init(x, y)
        )
        if not valid:
            return False
        token = object()
        self.pending_tab_drop = token
        self.tab_drag_internal_drop = True
        drop.read_async(
            [TERMINAL_TAB_DND_MIME_TYPE], GLib.PRIORITY_DEFAULT, None,
            self.on_tab_bar_drop_read,
            (drop, self.tab_drag_session_id, target, point.x, token),
        )
        return True

    def on_tab_bar_drop_read(self, drop, result, context) -> None:
        try:
            stream, mime_type = drop.read_finish(result)
        except GLib.Error:
            self.finish_tab_drop(context, False)
            return
        if stream is None or mime_type != TERMINAL_TAB_DND_MIME_TYPE:
            if stream is not None:
                stream.close_async(GLib.PRIORITY_DEFAULT, None, None)
            self.finish_tab_drop(context, False)
            return
        stream.read_bytes_async(
            256, GLib.PRIORITY_DEFAULT, None, self.on_tab_bar_drop_bytes_read, context
        )

    def on_tab_bar_drop_bytes_read(self, stream, result, context) -> None:
        _drop, expected_id, _target, x, token = context
        try:
            received_id = stream.read_bytes_finish(result).get_data().decode("utf-8")
        except (GLib.Error, UnicodeError):
            received_id = None
        finally:
            stream.close_async(GLib.PRIORITY_DEFAULT, None, None)
        session = self.session_registry.get(expected_id)
        accepted = (
            getattr(self, "pending_tab_drop", None) is token
            and received_id == expected_id and session is not None
            and session.detached_window is None
            and not getattr(self, "shutdown_in_progress", False)
        )
        if accepted:
            self.reorder_dragged_tab_at_bar_x(x, expected_id)
            self.set_active_session(expected_id)
        self.finish_tab_drop(context, accepted)

    def finish_tab_drop(self, context, accepted: bool) -> None:
        drop, _expected_id, _target, _x, token = context
        if getattr(self, "pending_tab_drop", None) is token:
            self.pending_tab_drop = None
        drop.finish(Gdk.DragAction.MOVE if accepted else Gdk.DragAction(0))

    def reorder_dragged_tab_at_bar_x(
        self,
        pointer_x: float,
        dragged_session_id: str | None = None,
    ) -> None:
        dragged_session_id = dragged_session_id or getattr(self, "tab_drag_session_id", None)
        if not isinstance(dragged_session_id, str):
            return
        dragged = self.session_registry.get(dragged_session_id)
        if dragged is None or dragged.detached_window is not None:
            return
        sessions = self.visible_sessions_in_tab_order()
        if len(sessions) <= 1:
            return
        try:
            dragged_index = sessions.index(dragged)
        except ValueError:
            return

        first_ok, first_bounds = sessions[0].tab_label.compute_bounds(self.session_tab_bar)
        last_ok, last_bounds = sessions[-1].tab_label.compute_bounds(self.session_tab_bar)
        if first_ok and last_ok:
            pointer_x = max(first_bounds.get_x(), min(
                last_bounds.get_x() + last_bounds.get_width(), pointer_x))
        previous_sibling = dragged.tab_label.get_prev_sibling()
        for index, session in enumerate(sessions):
            if session.id == dragged_session_id:
                continue
            width = session.tab_label.get_allocated_width()
            ok, start = session.tab_label.compute_point(
                self.session_tab_bar, Graphene.Point().init(0, 0)
            )
            if not ok or pointer_x < start.x or pointer_x > start.x + width:
                continue

            if index < dragged_index:
                threshold = start.x + width * 0.8
                previous_sibling = session.tab_label.get_prev_sibling() if pointer_x < threshold else session.tab_label
            else:
                threshold = start.x + width * 0.2
                previous_sibling = session.tab_label if pointer_x > threshold else session.tab_label.get_prev_sibling()
            break

        if dragged.tab_label.get_prev_sibling() is previous_sibling:
            return
        self.session_tab_bar.reorder_child_after(dragged.tab_label, previous_sibling)
        self.schedule_active_tab_reveal()

    def on_tab_right_click(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        x: float,
        y: float,
        session_id: str,
        parent: Gtk.Widget,
    ) -> None:
        session = self.session_registry.get(session_id)
        if (
            session is None
            or session.detached_window is not None
            or session.tab_label is not parent
            or getattr(self, "shutdown_in_progress", False)
        ):
            return
        model = Gio.Menu()
        action_group = Gio.SimpleActionGroup()
        popover = Gtk.PopoverMenu.new_from_model(None)
        popover.add_css_class("termia-menu-popover")
        popover.set_has_arrow(True)
        popover.set_parent(parent)
        rect = Gdk.Rectangle()
        rect.x, rect.y = int(x), int(y)
        rect.width = rect.height = 1
        popover.set_pointing_to(rect)

        def release_popover() -> bool:
            if popover.get_parent() is not None:
                popover.unparent()
            return GLib.SOURCE_REMOVE

        # Model buttons may close their popover before activating its action.
        # Keep the action group attached until that GTK event has finished.
        popover.connect("closed", lambda *_: GLib.idle_add(release_popover))

        def run_command(callback) -> bool:
            if (
                self.session_registry.get(session_id) is session
                and session.tab_label is parent
                and session.detached_window is None
                and not getattr(self, "shutdown_in_progress", False)
            ):
                callback(popover, session)
            return GLib.SOURCE_REMOVE

        def activate_command(_action, _parameter, callback) -> None:
            popover.popdown()
            GLib.idle_add(run_command, callback)

        for name, callback in (
            ("duplicate_tab", self.duplicate_tab),
            ("detach_tab", self.detach_tab),
            ("rename_tab", self.show_rename_tab_dialog),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", activate_command, callback)
            action_group.add_action(action)
            model.append(self.t(name), f"tab-menu.{name}")
        popover.insert_action_group("tab-menu", action_group)
        popover.set_menu_model(model)
        popover.popup()
        GLib.idle_add(clear_initial_menu_selection, popover)

    def duplicate_tab(self, popover: Gtk.Popover, session: TerminalSession) -> None:
        popover.popdown()
        self.tab_lifecycle_actions.duplicate_session(session)

    def detach_tab(
        self, popover: Gtk.Popover | None, session: TerminalSession, *, detached_pane: bool = False,
    ) -> None:
        if popover is not None:
            popover.popdown()
        if session.detached_window is not None:
            return
        if any(pane.minimized for pane in getattr(session, "panes", {}).values()):
            for pane in session.panes.values():
                pane.minimized = False
            self.update_minimized_terminal_panes(session)
        previous_order = self.visible_sessions_in_tab_order()
        self.remove_session_from_main_view(session)
        self.focus_available_session_after_close(session.id, previous_order)
        self.open_detached_session_window(session, detached_pane=detached_pane)

    def open_detached_session_window(self, session: TerminalSession, *, detached_pane: bool = False) -> None:
        window = Gtk.Window(
            title=session.title,
            application=self.get_application(),
        )
        if hasattr(window, "set_handle_menubar_accel"):
            window.set_handle_menubar_accel(False)
        if detached_pane:
            # Keep GTK's client-side frame for resizing with no titlebar space.
            window.set_titlebar(Gtk.Box(visible=False))
            window.add_css_class(DETACHED_PANE_WINDOW_CLASS)
        else:
            titlebar = Gtk.HeaderBar()
            titlebar.set_title_widget(Gtk.Label(label=session.title))
            window.set_titlebar(titlebar)
        window.set_default_size(860, 520)
        session.page.add_css_class("termia-detached-surface")
        window.set_child(session.page)
        session.detached_window = window
        self.update_session_transfer_parent(session.id, window)
        if hasattr(session, "panes"):
            self.update_terminal_minimize_buttons(session)
        self.update_session_tab_bar_visibility()
        self.sync_window_title_with_visible_session()
        window.connect("close-request", self.on_detached_window_close, session)
        if detached_pane:
            window.connect("realize", self.watch_detached_pane_geometry, session)
        window.present()
        if detached_pane and window.get_settings().get_property("gtk-enable-animations"):
            self.highlight_detached_pane_window(window)
        log_event("tab.detached", session_id=session.id)

    def watch_detached_pane_geometry(self, window: Gtk.Window, session: TerminalSession) -> None:
        surface = window.get_surface()
        if isinstance(surface, Gdk.Toplevel):
            surface.connect("notify::state", self.update_detached_pane_fold_availability, session)
            self.update_detached_pane_fold_availability(surface, None, session)

    def update_detached_pane_fold_availability(self, surface, _property, session: TerminalSession) -> None:
        window = session.detached_window
        if window is None or window.get_surface() != surface:
            return
        pane = session.pane_for_terminal(session.terminal)
        if pane is None or pane.retired:
            return
        button = getattr(pane.status_bar, "_termia_fold_button", None)
        if button is None:
            return
        state = surface.get_state()
        floating = not bool(state & DETACHED_PANE_CONSTRAINED_STATES)
        preparing = getattr(window, "termia_fold_preparation", None) is not None
        if not floating or (preparing and state & Gdk.ToplevelState.MINIMIZED):
            self.restore_detached_pane_content(window, pane)
        button.set_sensitive(floating)

    def fold_detached_pane_content(
        self, session: TerminalSession, pane: TerminalPane, *, unfold: bool = False,
    ) -> None:
        window = session.detached_window
        if window is None:
            return
        surface = window.get_surface()
        if not isinstance(surface, Gdk.Toplevel) or surface.get_state() & DETACHED_PANE_CONSTRAINED_STATES:
            return
        content = pane.container.get_last_child()
        if not isinstance(content, Gtk.Overlay):
            return

        animate = window.get_settings().get_property("gtk-enable-animations")
        if unfold and not animate:
            self.restore_detached_pane_content(window, pane, focus=True)
            return

        saved = getattr(window, "termia_expanded_size", None)
        if saved is None:
            width, height = window.get_default_size()
            start_height = height
            window.termia_unfolded_bar_visible = pane.status_bar.get_visible()
            window.termia_unfolded_resizable = window.get_resizable()
        else:
            width, height = saved
            start_height = window.get_height()
            self.finish_detached_pane_fold_preparation(window, cancel_tick=True)
        # A fresh identity invalidates delayed compact checks from earlier toggles.
        expanded_size = (width, height)
        window.termia_expanded_size = expanded_size
        window.termia_unfolding = unfold
        pane.status_bar.set_visible(True)
        self.update_detached_pane_fold_button(pane, folded=not unfold)
        pane.status_bar._termia_fold_button.grab_focus()

        def verify_compact_height() -> bool:
            if (session.detached_window is window and not pane.retired and window.get_mapped()
                    and getattr(window, "termia_expanded_size", None) is expanded_size):
                _minimum, natural, *_ = session.page.measure(
                    Gtk.Orientation.VERTICAL, session.page.get_width(),
                )
                if session.page.get_height() > natural + 2:
                    self.restore_detached_pane_content(window, pane, focus=True)
            return GLib.SOURCE_REMOVE

        def compact() -> None:
            content.set_visible(False)
            self.finish_detached_pane_fold_preparation(window)
            window.set_default_size(expanded_size[0], -1)
            window.set_resizable(False)
            GLib.timeout_add(500, verify_compact_height)

        scroller = content.get_child()
        policies = None
        if (GdkWayland is not None and isinstance(surface, GdkWayland.WaylandToplevel)
                and isinstance(scroller, Gtk.ScrolledWindow)):
            original = scroller.get_policy()
            if original[1] in (Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.ALWAYS):
                policies = original

        if not animate and policies is None:
            compact()
            return

        # Advertise the smaller minimum while the terminal is still visible.
        # Request the compact geometry in the following frame so Mutter
        # processes the new minimum before constraining the new size.
        if policies is not None:
            scroller.set_policy(policies[0], Gtk.PolicyType.EXTERNAL)
            content.queue_draw()
        if unfold:
            window.set_resizable(window.termia_unfolded_resizable)
            window.set_default_size(width, start_height)
            content.set_visible(True)
        prepare_minimum = policies is not None
        start_time = None
        target_height = height
        if animate and not unfold:
            _, target_height, *_ = pane.status_bar.measure(Gtk.Orientation.VERTICAL, width)

        def advance_fold(_widget, clock) -> bool:
            nonlocal prepare_minimum, start_time
            if getattr(window, "termia_expanded_size", None) is not expanded_size:
                return GLib.SOURCE_REMOVE
            if session.detached_window is not window or pane.retired:
                self.finish_detached_pane_fold_preparation(window)
                return GLib.SOURCE_REMOVE
            if (not window.get_mapped() or window.get_surface() != surface
                    or surface.get_state() & (DETACHED_PANE_CONSTRAINED_STATES | Gdk.ToplevelState.MINIMIZED)):
                self.finish_detached_pane_fold_preparation(window)
                self.restore_detached_pane_content(window, pane)
                return GLib.SOURCE_REMOVE
            if prepare_minimum:
                prepare_minimum = False
                return GLib.SOURCE_CONTINUE
            if animate and start_height != target_height:
                now = clock.get_frame_time()
                if start_time is None:
                    start_time = now
                progress = (now - start_time) / DETACHED_FOLD_DURATION_US
                if progress < 1:
                    eased = progress * progress * (3 - 2 * progress)
                    next_height = start_height + round((target_height - start_height) * eased)
                    window.set_default_size(width, next_height)
                    return GLib.SOURCE_CONTINUE
            if unfold:
                self.finish_detached_pane_fold_preparation(window)
                self.restore_detached_pane_content(window, pane, focus=True)
            else:
                compact()
            return GLib.SOURCE_REMOVE

        tick_id = window.add_tick_callback(advance_fold)
        window.termia_fold_preparation = (tick_id, scroller, policies)

    @staticmethod
    def finish_detached_pane_fold_preparation(window: Gtk.Window, *, cancel_tick: bool = False) -> None:
        preparation = getattr(window, "termia_fold_preparation", None)
        if preparation is None:
            return
        window.termia_fold_preparation = None
        tick_id, scroller, policies = preparation
        if cancel_tick:
            window.remove_tick_callback(tick_id)
        if policies is not None:
            scroller.set_policy(*policies)

    def restore_detached_pane_content(
        self, window: Gtk.Window | None, pane: TerminalPane, *, focus: bool = False,
    ) -> None:
        expanded_size = getattr(window, "termia_expanded_size", None)
        if expanded_size is None:
            return
        window.termia_expanded_size = None
        window.termia_unfolding = False
        self.finish_detached_pane_fold_preparation(window, cancel_tick=True)
        window.set_resizable(getattr(window, "termia_unfolded_resizable", True))
        pane.container.get_last_child().set_visible(True)
        self.set_pane_status_bar_visibility(pane, window.termia_unfolded_bar_visible)
        self.update_detached_pane_fold_button(pane, folded=False)
        window.set_default_size(*expanded_size)
        if focus:
            pane.terminal.grab_focus()

    @staticmethod
    def highlight_detached_pane_window(window: Gtk.Window) -> None:
        css_class = "termia-detached-pane-notice"
        window.add_css_class(css_class)
        window_ref = window.weak_ref()

        def finish():
            widget = window_ref()
            if widget is not None:
                widget.remove_css_class(css_class)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(TERMINAL_NOTICE_DURATION_MS, finish)

    def on_detached_window_close(self, window: Gtk.Window, session: TerminalSession) -> bool:
        if session.detached_window is not window:
            return False
        if not getattr(window, "termia_close_pending", False):
            window.termia_close_pending = True
            if getattr(window, "termia_fold_preparation", None) is not None:
                pane = session.pane_for_terminal(session.terminal)
                if pane is not None:
                    self.restore_detached_pane_content(window, pane)
            GLib.idle_add(self.finish_detached_window_close, window, session)
        return True

    def finish_detached_window_close(
        self,
        window: Gtk.Window,
        session: TerminalSession,
    ) -> bool:
        window.termia_close_pending = False
        if (
            session.detached_window is window
            and self.session_registry.contains(session.id)
        ):
            self.request_close_tab(session.id, session.page)
        return GLib.SOURCE_REMOVE

    def reattach_tab(self, popover: Gtk.Popover, session: TerminalSession) -> None:
        popover.popdown()
        window = session.detached_window
        if window is None or not self.session_registry.contains(session.id):
            return
        if getattr(window, "termia_expanded_size", None) is not None:
            self.restore_detached_pane_content(window, session.pane_for_terminal(session.terminal))
        window.set_child(None)
        session.page.remove_css_class("termia-detached-surface")
        session.detached_window = None
        self.update_session_transfer_parent(session.id, self)
        window.destroy()
        self.add_session_to_main_view(session)
        log_event("tab.reattached", session_id=session.id)

    def update_session_transfer_parent(self, session_id: str, parent: Gtk.Window) -> None:
        for transfer in getattr(self, "file_transfer_controllers", ()):
            if isinstance(transfer, FileTransferController) and transfer.owner_session_id == session_id:
                transfer.set_parent_window(parent)

    def show_rename_tab_dialog(self, popover: Gtk.Popover, session: TerminalSession) -> None:
        popover.popdown()
        dialog = DialogWindow(
            title=self.t("rename_tab"),
            transient_for=self.window_for_session(session),
            modal=True,
        )
        dialog.set_resizable(False)
        self.add_dialog_action_buttons(dialog, self.t("save"))
        entry = Gtk.Entry(text=session.title)
        entry.set_margin_top(12)
        entry.set_margin_bottom(12)
        entry.set_margin_start(12)
        entry.set_margin_end(12)
        entry.connect("activate", lambda _entry: dialog.response(Gtk.ResponseType.OK))
        dialog.get_content_area().append(entry)
        dialog.connect("response", self.on_rename_tab_response, entry, session)
        dialog.present()
        entry.grab_focus()

    def window_for_session(self, session: TerminalSession) -> Gtk.Window:
        return session.detached_window or self

    def on_rename_tab_response(
        self, dialog: DialogWindow, response: Gtk.ResponseType, entry: Gtk.Entry, session: TerminalSession
    ) -> None:
        title = entry.get_text().strip()
        if response == Gtk.ResponseType.OK and title:
            session.title = title
            session.title_locked = True
            self.update_session_tab_title(session, title)
            self.update_detached_window_title(session, title)
            self.sync_window_title_with_visible_session()
        dialog.destroy()

    def update_detached_window_title(self, session: TerminalSession, title: str) -> None:
        window = session.detached_window
        if window is None:
            return
        window.set_title(title)
        titlebar = window.get_titlebar()
        if not isinstance(titlebar, Gtk.HeaderBar):
            return
        title_widget = titlebar.get_title_widget()
        if isinstance(title_widget, Gtk.Label):
            title_widget.set_label(title)

    def on_request_close_tab(self, _button: Gtk.Button, session_id: str, page: Gtk.Widget) -> None:
        self.request_close_tab(session_id, page)

    def request_close_tab(self, session_id: str, page: Gtk.Widget) -> None:
        session = self.session_registry.get(session_id)
        if session and session.page == page and session.connected:
            if not self.store.data.app.confirm_disconnect:
                self.close_tab(session_id, page, disconnect=True)
                return
            detail = self.t("close_ssh_session_confirm") if session.server_id is not None else self.t("close_local_session_confirm")
            self.tab_lifecycle_actions.confirm_session_action(
                session,
                self.t("close_session_title"),
                detail,
                self.t("close"),
                lambda: self.close_tab(session_id, page, disconnect=True),
            )
            return
        self.close_tab(session_id, page, disconnect=False)

    def close_tab(self, session_id: str, page: Gtk.Widget, disconnect: bool) -> None:
        session = self.session_registry.get(session_id)
        if disconnect and session and session.page == page and session.connected:
            if not self.tab_lifecycle_actions.disconnect_session(session):
                return
            session = self.session_registry.get(session_id)
        if session is None:
            return
        previous_order = self.visible_sessions_in_tab_order()
        if not self.tab_lifecycle_actions.terminate_split_processes(session):
            return
        self.cancel_file_transfers(session.id, close_dialog=True)
        if session.detached_window is not None:
            window = session.detached_window
            session.detached_window = None
            window.set_child(None)
            window.destroy()
        else:
            self.remove_session_from_main_view(session)
        self.session_registry.remove(session_id)
        session.retire()
        self.update_session_tab_bar_visibility()
        self.focus_available_session_after_close(session_id, previous_order)
        self.sync_window_title_with_visible_session()
        log_event("tab.closed", session_id=session_id, remaining_tabs=len(self.session_registry.sessions()))
