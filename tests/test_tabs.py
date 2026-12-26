import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from gi.repository import Gio, GObject

from termia.file_transfer import FileTransferController
from termia.session_registry import SessionRegistry
from termia.tab_lifecycle_actions import TabLifecycleActions
from termia.tabs import (
    DESKTOP_DROP_MIME_TYPE,
    TERMINAL_PANE_DND_MIME_TYPE,
    TERMINAL_TAB_DND_MIME_TYPE,
    Gdk,
    GLib,
    Graphene,
    Gtk,
    TabsMixin,
)
from termia.terminal_sessions import TerminalPaneDrag, TerminalSessionsMixin
from termia.ui_state import SignalConnections


def install_tab_strip(host, window):
    host.session_tab_controls = Gtk.Box()
    host.session_tab_bar = Gtk.Box(homogeneous=True)
    host.session_tab_bar.set_hexpand(True)
    host.session_tab_scroller = Gtk.ScrolledWindow(hexpand=True)
    host.session_tab_scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
    host.session_tab_scroller.set_overlay_scrolling(True)
    host.session_tab_scroller.set_child(host.session_tab_bar)
    target = Gtk.DropTargetAsync.new(
        Gdk.ContentFormats.new([TERMINAL_TAB_DND_MIME_TYPE]), Gdk.DragAction.MOVE)
    target.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    for signal, callback in (("accept", host.on_tab_bar_drop_accept),
                             ("drag-motion", host.on_tab_bar_drop_motion),
                             ("drag-leave", host.on_tab_bar_drop_leave),
                             ("drop", host.on_tab_bar_drop)):
        target.connect(signal, callback)
    host.session_tab_scroller.add_controller(target)
    host.session_tab_scroller.get_hadjustment().connect("changed", host.on_tab_scroll_adjustment_changed)
    host.session_tab_controls.append(host.session_tab_scroller)
    host.tab_overflow_button = Gtk.MenuButton(direction=Gtk.ArrowType.DOWN)
    host.session_tab_controls.append(host.tab_overflow_button)
    host.terminal_stack = Gtk.Stack(vexpand=True)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    content.append(host.session_tab_controls)
    content.append(host.terminal_stack)
    window.set_child(content)
    host.initialize_tab_overflow_menu()


class NativeOverflowMenuTests(unittest.TestCase):
    def setUp(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK widget integration requires a graphical display")
        self.window = Gtk.Window()
        self.button = Gtk.MenuButton(label="Tabs")
        self.window.set_child(self.button)
        self.window.present()
        self.addCleanup(self.window.destroy)
        self.host = TabsMixin()
        self.host.tab_overflow_button = self.button
        self.sessions = []
        for index in range(40):
            title = f"Session {index}: " + "long title " * 12
            label = Gtk.Box()
            label.append(Gtk.Label(label=title))
            self.sessions.append(SimpleNamespace(id=str(index), title=title,
                tab_label=label, page=Gtk.Box(), detached_window=None))
        self.host.session_registry = SessionRegistry(self.sessions)
        self.host.visible_sessions_in_tab_order = lambda: self.sessions
        self.host.terminal_stack = SimpleNamespace(get_visible_child=lambda: self.sessions[1].page)
        self.host.initialize_tab_overflow_menu()
        self.host.set_active_session = MagicMock()

    def drain(self):
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)

    def test_all_long_titles_order_state_and_selection_are_preserved(self):
        self.button.popup()
        self.drain()
        menu = self.button.get_popover()
        self.assertIsInstance(menu, Gtk.PopoverMenu)
        model = menu.get_menu_model()
        self.assertEqual(model.get_n_items(), 40)
        self.assertEqual([model.get_item_attribute_value(i, "label", None).unpack() for i in range(40)],
                         [session.title for session in self.sessions])
        labels = []
        def collect(widget):
            if isinstance(widget, Gtk.Label) and widget.get_label() in {session.title for session in self.sessions}:
                labels.append(widget)
            child = widget.get_first_child()
            while child is not None:
                collect(child)
                child = child.get_next_sibling()
        collect(menu)
        self.assertEqual(len(labels), 40)
        self.assertTrue(all(label.get_wrap() and label.get_max_width_chars() == 50 for label in labels))
        selected = next(label for label in labels if label.get_label() == self.sessions[1].title)
        self.assertTrue(selected.get_parent().get_property("active"))
        menu.activate_action("tab-overflow.select", GLib.Variant("s", "39"))
        self.drain()
        self.host.set_active_session.assert_called_once_with("39")

    def test_removed_or_detached_session_cannot_be_selected_from_stale_menu(self):
        self.button.popup()
        self.drain()
        menu = self.button.get_popover()
        menu.activate_action("tab-overflow.select", GLib.Variant("s", "2"))
        self.sessions[2].detached_window = object()
        self.drain()
        self.host.set_active_session.assert_not_called()
        menu.activate_action("tab-overflow.select", GLib.Variant("s", "3"))
        self.host.session_registry.remove("3")
        self.drain()
        self.host.set_active_session.assert_not_called()

    def test_invalidations_do_not_rebuild_until_open_and_reuse_one_popover(self):
        menu = self.button.get_popover()
        self.assertEqual(menu.get_menu_model().get_n_items(), 0)
        with patch.object(self.host, "refresh_tab_overflow_menu", wraps=self.host.refresh_tab_overflow_menu) as refresh:
            for _ in range(200):
                self.host.invalidate_tab_overflow_menu()
            refresh.assert_not_called()
            self.button.popup()
            self.drain()
            refresh.assert_called_once()
            self.assertIs(self.button.get_popover(), menu)
            self.button.popdown()
            self.sessions[0].title = "Renamed"
            self.sessions[0].tab_label.get_first_child().set_label("Renamed")
            self.sessions.reverse()
            self.host.invalidate_tab_overflow_menu()
            self.assertEqual(refresh.call_count, 1)
            self.button.popup()
            self.drain()
            self.assertEqual(refresh.call_count, 2)
            labels = [menu.get_menu_model().get_item_attribute_value(i, "label", None).unpack() for i in range(40)]
            self.assertEqual(labels, [item.title for item in self.sessions])
            self.assertIs(self.button.get_popover(), menu)


class PaneStatusBarDragTests(unittest.TestCase):
    def setUp(self):
        class Host(TabsMixin, TerminalSessionsMixin):
            shutdown_in_progress = False

        class Session(SimpleNamespace):
            pass

        self.host = Host()
        self.terminal = object()
        self.source = Session(id="source", page=object(), active_terminal_ids={id(self.terminal)})
        self.target = SimpleNamespace(id="target", page=object(), panes={})
        self.pane = SimpleNamespace(
            terminal=self.terminal, title="Demo", retired=False, minimized=False, session_ref=lambda: self.source,
        )
        self.source.pane_for_terminal = {self.terminal: self.pane}.get
        self.source.active_panes = lambda: (self.pane,)
        self.host.visible_sessions_in_tab_order = lambda: [self.target]
        self.host.visible_terminal_page = MagicMock(return_value=self.source.page)
        self.host.set_active_session = MagicMock()
        self.host.session_registry = SessionRegistry([self.source, self.target])
        self.host.pane_move_destination = MagicMock(return_value=object())
        self.host.move_terminal_pane_to_tab = MagicMock()
        drag = object()
        self.drag_handle = MagicMock()
        self.host.split_pane_drag = TerminalPaneDrag(drag, self.source, self.pane, self.drag_handle)
        self.drop = MagicMock()
        self.drop.get_drag.return_value = drag
        self.drop.get_formats.return_value = Gdk.ContentFormats.new([TERMINAL_PANE_DND_MIME_TYPE])

    def test_status_bar_drag_source_switches_only_when_independently_detached(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK drag controllers require a graphical display")
        self.pane.container = Gtk.Box()
        self.pane.ui_signals = SignalConnections()
        self.host.t = lambda key: key
        self.host.should_show_session_status_bar = lambda: True
        toolbar, status_label, timer, hide_button, disconnect_button = self.host.build_session_status_bar()
        self.pane.status_bar = toolbar
        self.pane.container.append(toolbar)
        options = Gtk.MenuButton()
        toolbar.append(options)
        self.host.configure_pane_reorder(self.source, self.pane)

        dot = toolbar._termia_connection_dot
        for widget in (dot.get_parent(), status_label, timer, hide_button, disconnect_button, options):
            self.assertFalse(any(isinstance(controller, Gtk.DragSource)
                                 for controller in widget.observe_controllers()))
        bar_sources = [c for c in toolbar.observe_controllers() if isinstance(c, Gtk.DragSource)]
        dot_sources = [c for c in dot.observe_controllers() if isinstance(c, Gtk.DragSource)]
        self.assertEqual(len(bar_sources), 1)
        self.assertEqual(len(dot_sources), 1)
        bar_source, dot_source = bar_sources[0], dot_sources[0]
        for source in (bar_source, dot_source):
            self.assertEqual(source.get_button(), Gdk.BUTTON_PRIMARY)
        for detached in (False, True, False):
            self.host.update_detached_pane_controls(toolbar, detached)
            self.assertEqual(bar_source.get_propagation_phase(),
                             Gtk.PropagationPhase.NONE if detached else Gtk.PropagationPhase.CAPTURE)
            self.assertEqual(dot_source.get_propagation_phase(),
                             Gtk.PropagationPhase.CAPTURE if detached else Gtk.PropagationPhase.NONE)

    def test_single_pane_drag_uses_a_private_format(self):
        provider = self.host.prepare_terminal_pane_drag(self.pane)
        formats = provider.ref_formats()
        self.assertTrue(formats.contain_mime_type(TERMINAL_PANE_DND_MIME_TYPE))
        self.assertFalse(formats.contain_gtype(GObject.TYPE_STRING))
        self.host.pane_move_destination.return_value = None
        self.assertIsNone(self.host.prepare_terminal_pane_drag(self.pane))

    def test_hover_reveals_destination_but_dropping_on_tab_does_not_move_pane(self):
        tab = MagicMock()
        with patch("termia.tabs.GLib.timeout_add", return_value=123) as schedule:
            self.assertEqual(self.host.on_tab_pane_drop_motion(None, self.drop, 0, 0, "target", tab),
                             Gdk.DragAction.MOVE)
        self.host.set_active_session.assert_not_called()
        delay, activate, *arguments = schedule.call_args.args
        self.assertEqual(delay, self.host.TAB_DRAG_HOVER_DELAY_MS)
        activate(*arguments)
        self.host.set_active_session.assert_called_once_with("target")

        self.assertFalse(self.host.on_tab_pane_drop(None, self.drop, 0, 0, "target", tab))
        self.drop.finish.assert_not_called()
        self.host.move_terminal_pane_to_tab.assert_not_called()

    def test_pane_drop_uses_the_same_edge_preview_as_tab_merge(self):
        self.host.visible_terminal_page.return_value = self.target.page
        self.host.terminal_stack = object()
        first = SimpleNamespace(container=MagicMock())
        second = SimpleNamespace(container=MagicMock())
        first.container.compute_bounds.return_value = (True, Graphene.Rect().init(0, 0, 100, 100))
        second.container.compute_bounds.return_value = (True, Graphene.Rect().init(100, 0, 100, 100))
        self.target.panes = {"first": first, "second": second}
        self.host.show_split_drop_preview = MagicMock(return_value=Gdk.DragAction.MOVE)
        for x, y, edge in ((102, 50, "left"), (198, 50, "right"), (150, 2, "up"), (150, 98, "down")):
            with self.subTest(edge=edge):
                self.assertEqual(self.host.on_pane_split_motion(None, self.drop, x, y), Gdk.DragAction.MOVE)
                self.host.show_split_drop_preview.assert_called_with(second, edge)

    def test_pane_motion_reuses_the_tab_merge_overlay(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK split previews require a graphical display")
        container = Gtk.Box()
        overlay = Gtk.Overlay()
        container.append(overlay)
        destination = SimpleNamespace(container=container)
        self.host.pane_split_destination = MagicMock(return_value=(None, self.target, destination, "down"))

        self.assertEqual(self.host.on_pane_split_motion(None, self.drop, 10, 10), Gdk.DragAction.MOVE)

        preview = overlay.get_last_child()
        self.assertTrue(preview.has_css_class("termia-tab-merge-preview"))
        self.assertEqual(preview.get_valign(), Gtk.Align.END)
        self.host.clear_tab_merge_preview()
        self.assertIsNone(preview.get_parent())

    def test_swap_preview_uses_the_same_overlay_style_across_the_whole_pane(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK split previews require a graphical display")
        container = Gtk.Box()
        overlay = Gtk.Overlay()
        container.append(overlay)
        destination = SimpleNamespace(container=container)

        self.assertEqual(self.host.show_split_drop_preview(destination), Gdk.DragAction.MOVE)
        preview = overlay.get_last_child()
        self.assertTrue(preview.has_css_class("termia-tab-merge-preview"))
        self.assertEqual(preview.get_halign(), Gtk.Align.FILL)
        self.assertEqual(preview.get_valign(), Gtk.Align.FILL)
        self.host.clear_pane_swap_preview(destination)
        self.assertIsNone(preview.get_parent())

        self.host.show_split_drop_preview(destination, "left")
        self.host.clear_pane_swap_preview(destination)
        self.assertTrue(overlay.get_last_child().has_css_class("termia-tab-merge-preview"))
        self.host.clear_tab_merge_preview()

    def test_visible_destination_tab_has_drag_highlight_for_panes_and_whole_tabs(self):
        for session in (self.source, self.target):
            session.tab_label = MagicMock()
            session.detached_window = None
        self.host.terminal_stack = MagicMock()
        self.host.invalidate_tab_overflow_menu = MagicMock()
        self.host.terminal_stack.get_visible_child.return_value = self.source.page
        self.host.update_session_tab_states()
        self.source.tab_label.add_css_class.assert_called_once_with("active")
        self.target.tab_label.add_css_class.assert_not_called()

        self.host.terminal_stack.get_visible_child.return_value = self.target.page
        self.host.update_session_tab_states()
        self.target.tab_label.add_css_class.assert_any_call("active")
        self.target.tab_label.add_css_class.assert_any_call("termia-tab-drag-destination")

        self.host.split_pane_drag = None
        self.target.tab_label.reset_mock()
        self.host.update_session_tab_states()
        self.target.tab_label.add_css_class.assert_called_once_with("active")
        self.target.tab_label.remove_css_class.assert_called_with("termia-tab-drag-destination")

        drag = object()
        self.host.tab_drag = drag
        self.host.tab_drag_session_id = self.source.id
        self.host.update_session_tab_states()
        self.target.tab_label.add_css_class.assert_any_call("termia-tab-drag-destination")
        self.host.stop_tab_drag_scroll = MagicMock()
        self.host.clear_tab_drag_hover = MagicMock()
        self.host.schedule_active_tab_reveal = MagicMock()
        self.target.tab_label.reset_mock()
        self.host.on_tab_drag_end(None, drag, False, self.source.id)
        self.target.tab_label.remove_css_class.assert_called_once_with("termia-tab-drag-destination")

    def test_only_tab_remains_visible_with_a_minimized_pane(self):
        self.source.detached_window = None
        self.source.panes = {"pane": self.pane}
        self.host.session_registry.remove(self.target.id)
        self.host.session_tab_controls = MagicMock()
        self.host.tab_overflow_button = MagicMock()
        self.host.invalidate_tab_overflow_menu = MagicMock()
        self.pane.minimized = True

        self.host.update_session_tab_bar_visibility()
        self.host.session_tab_controls.set_visible.assert_called_once_with(True)
        self.pane.minimized = False
        self.host.update_session_tab_bar_visibility()
        self.host.session_tab_controls.set_visible.assert_called_with(False)

    def test_minimized_grid_highlight_respects_animations_and_clears(self):
        button, count, rows = MagicMock(), MagicMock(), MagicMock()
        button._termia_minimized_notice_timeout = None
        button.weak_ref.return_value = lambda: button
        self.source.tab_label = SimpleNamespace(_termia_minimized_menu=(button, count, rows))
        self.source.panes = {id(self.terminal): self.pane}
        self.pane.minimized = True
        self.host.t = lambda key: key
        self.host.update_session_tab_bar_visibility = MagicMock()
        with patch("termia.tabs.GLib.timeout_add", return_value=123) as schedule:
            button.get_settings().get_property.return_value = False
            self.host.update_minimized_panes_menu(self.source, highlight=True)
            button.add_css_class.assert_not_called()
            schedule.assert_not_called()

            button.get_settings().get_property.return_value = True
            self.host.update_minimized_panes_menu(self.source, highlight=True)
            button.add_css_class.assert_called_once_with("termia-minimized-notice")
            count.set_label.assert_called_with("1")
            schedule.call_args.args[1]()
            button.remove_css_class.assert_called_once_with("termia-minimized-notice")
            self.assertIsNone(button._termia_minimized_notice_timeout)

    def test_minimized_row_can_restore_or_start_a_native_private_drag(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK minimized rows require a graphical display")
        self.source.detached_window = None
        self.source.panes = {id(self.terminal): self.pane}
        self.pane.minimized = True
        self.host.t = lambda key: key
        self.host.restore_minimized_terminal_pane = MagicMock()
        popover = Gtk.Popover()
        rows = Gtk.Box()
        self.host.populate_minimized_panes_menu(popover, self.source.id, rows)

        row = rows.get_first_child()
        self.assertEqual(row.get_label(), "Demo")
        controllers = row.observe_controllers()
        registered = [controllers.get_item(index) for index in range(controllers.get_n_items())]
        drag = next(controller for controller in registered if isinstance(controller, Gtk.DragSource))
        provider = drag.emit("prepare", 0.0, 0.0)
        self.assertTrue(provider.ref_formats().contain_mime_type(TERMINAL_PANE_DND_MIME_TYPE))
        row.emit("clicked")
        self.host.restore_minimized_terminal_pane.assert_called_once_with(self.source, self.pane)

    def test_pane_drop_finishes_drag_before_deferring_move_to_selected_edge(self):
        destination = object()
        target_tab = MagicMock()
        self.host.set_tab_drag_destination(target_tab)
        self.host.visible_terminal_page.return_value = self.target.page
        self.host.split_drop_location = MagicMock(return_value=(destination, "up"))
        with patch("termia.tabs.GLib.idle_add") as schedule:
            self.assertTrue(self.host.on_pane_split_drop(None, self.drop, 0, 0))
        self.drop.finish.assert_called_once_with(Gdk.DragAction.MOVE)
        self.assertIsNone(self.host.split_pane_drag)
        self.assertIsNone(self.host.tab_drag_destination)
        self.drag_handle.remove_css_class.assert_called_once_with("dragging")
        target_tab.remove_css_class.assert_called_once_with("termia-tab-drag-destination")
        self.host.move_terminal_pane_to_tab.assert_not_called()
        schedule.call_args.args[0]()
        self.host.move_terminal_pane_to_tab.assert_called_once_with(
            self.source, self.pane, "target", destination=destination, direction="up",
        )

    def test_minimized_drag_dismisses_its_menu_after_capturing_the_icon(self):
        row, popover, drag_source, drag = (MagicMock() for _ in range(4))
        drag.get_formats().contain_mime_type.return_value = False
        with (
            patch("termia.terminal_sessions.Gtk.DragSource", return_value=drag_source),
            patch("termia.terminal_sessions.Gtk.WidgetPaintable.new") as paintable,
            patch("termia.terminal_sessions.GLib.idle_add") as schedule,
        ):
            self.host.install_terminal_pane_drag(row, self.pane, popover=popover)
            begin = next(callback for (signal, callback), _ in drag_source.connect.call_args_list
                         if signal == "drag-begin")
            begin(drag_source, drag)

        paintable.assert_called_once_with(row)
        drag_source.set_icon.assert_called_once()
        popover.popdown.assert_not_called()
        self.assertIs(self.host.split_pane_drag.drag, drag)
        schedule.call_args.args[0]()
        popover.popdown.assert_called_once_with()

    def test_minimized_pane_drop_can_use_a_split_edge_in_the_original_tab(self):
        self.pane.minimized = True
        self.host.visible_sessions_in_tab_order = lambda: [self.source]
        destination = object()
        self.host.split_drop_location = MagicMock(return_value=(destination, "right"))

        with patch("termia.tabs.GLib.idle_add") as schedule:
            self.assertTrue(self.host.on_pane_split_drop(None, self.drop, 1, 0))

        self.drop.finish.assert_called_once_with(Gdk.DragAction.MOVE)
        schedule.call_args.args[0]()
        self.host.move_terminal_pane_to_tab.assert_called_once_with(
            self.source, self.pane, self.source.id, destination=destination, direction="right",
        )

    def test_pane_split_drop_rejects_foreign_drag_or_full_destination(self):
        self.host.visible_terminal_page.return_value = self.target.page
        self.host.split_drop_location = MagicMock(return_value=(object(), "left"))
        self.host.pane_move_destination.return_value = None
        self.assertFalse(self.host.on_pane_split_drop(None, self.drop, 0, 0))
        self.host.pane_move_destination.return_value = object()
        self.drop.get_drag.return_value = object()
        self.assertFalse(self.host.on_pane_split_drop(None, self.drop, 0, 0))
        self.drop.finish.assert_not_called()
        self.host.move_terminal_pane_to_tab.assert_not_called()


class PrivateTabDragTests(unittest.TestCase):
    def setUp(self):
        self.host = TabsMixin()
        self.session = SimpleNamespace(id="session-one", detached_window=None, tab_label=MagicMock())
        self.host.session_registry = SessionRegistry([self.session])
        self.host.tab_drag_session_id = self.session.id
        self.host.tab_drag = object()
        self.host.reorder_dragged_tab_at_bar_x = MagicMock()
        self.host.session_tab_bar = object()
        adjustment = SimpleNamespace(get_page_size=lambda: 400, get_value=lambda: 0)
        self.host.session_tab_scroller = SimpleNamespace(
            compute_point=lambda *_args: (True, Graphene.Point().init(100, 0)),
            get_hadjustment=lambda: adjustment)
        self.host.visible_sessions_in_tab_order = lambda: [self.session]
        self.host.schedule_active_tab_reveal = MagicMock()
        self.host.invalidate_tab_overflow_menu = MagicMock()
        self.host.set_active_session = MagicMock()
        self.drop = MagicMock()
        self.drop.get_drag.return_value = self.host.tab_drag
        self.drop.get_formats.return_value = Gdk.ContentFormats.new([TERMINAL_TAB_DND_MIME_TYPE])

    def test_source_is_private_and_not_convertible_to_text(self):
        provider = self.host.on_tab_drag_prepare(None, 0, 0, self.session.id, None)
        formats = provider.ref_formats()
        self.assertTrue(formats.contain_mime_type(TERMINAL_TAB_DND_MIME_TYPE))
        self.assertTrue(formats.contain_mime_type(DESKTOP_DROP_MIME_TYPE))
        self.assertFalse(formats.contain_gtype(GObject.TYPE_STRING))
        self.assertFalse(formats.match(Gdk.ContentProvider.new_for_value("ordinary text").ref_formats()))
        self.session.detached_window = object()
        self.assertIsNone(self.host.on_tab_drag_prepare(None, 0, 0, self.session.id, None))

    def test_accept_rejects_foreign_text_missing_and_detached_sessions(self):
        self.assertTrue(self.host.on_tab_bar_drop_accept(None, self.drop))
        for condition in ("foreign", "text", "deleted", "detached", "shutdown"):
            with (self.subTest(condition=condition),
                  patch.object(self.host, "tab_drag", object() if condition == "foreign" else self.host.tab_drag),
                  patch.object(self.drop, "get_formats", return_value=Gdk.ContentFormats.new(
                      ["text/plain"] if condition == "text" else [TERMINAL_TAB_DND_MIME_TYPE])),
                  patch.object(self.session, "detached_window", object() if condition == "detached" else None),
                  patch.object(self.host, "shutdown_in_progress", condition == "shutdown", create=True)):
                if condition == "deleted":
                    self.host.session_registry.remove(self.session.id)
                self.assertFalse(self.host.on_tab_bar_drop(None, self.drop, 20, 0))
                if condition == "deleted":
                    self.host.session_registry.register(self.session)
        self.drop.read_async.assert_not_called()

    def test_drag_icon_uses_tab_paintable_and_clears_drag_state(self):
        tab = MagicMock()
        tab.get_allocated_width.return_value = 120
        tab.get_allocated_height.return_value = 32
        self.session.tab_label = tab
        source, drag = MagicMock(), MagicMock()
        paintable = MagicMock()
        with patch.object(Gtk.WidgetPaintable, "new", return_value=paintable):
            self.host.on_tab_drag_begin(source, drag, self.session.id, tab)
        drag.connect.assert_called_once_with("dnd-finished", self.host.schedule_tab_desktop_drop)
        source.set_icon.assert_called_once_with(paintable, 60, 16)
        tab.add_css_class.assert_called_once_with("dragging")
        self.host.invalidate_tab_overflow_menu.reset_mock()
        self.host.on_tab_drag_end(source, drag, False, self.session.id)
        self.assertIsNone(self.host.tab_drag)
        self.assertIsNone(self.host.tab_drag_session_id)
        self.host.invalidate_tab_overflow_menu.assert_not_called()
        tab.remove_css_class.assert_called_once_with("dragging")

    def test_desktop_drop_defers_detach_and_rechecks_session_lifetime(self):
        for removed in (False, True):
            with self.subTest(removed=removed):
                self.setUp()
                drag = self.host.tab_drag
                self.host.detach_tab = MagicMock()
                with patch("termia.tabs.GLib.idle_add") as schedule:
                    self.assertTrue(self.host.schedule_tab_desktop_drop(drag))
                    self.assertFalse(self.host.schedule_tab_desktop_drop(drag))
                self.assertIsNone(self.host.tab_drag)
                self.host.detach_tab.assert_not_called()
                if removed:
                    self.host.session_registry.remove(self.session.id)
                schedule.call_args.args[0]()
                if removed:
                    self.host.detach_tab.assert_not_called()
                else:
                    self.host.detach_tab.assert_called_once_with(None, self.session)

    def test_cancel_only_detaches_when_no_target_is_outside(self):
        for reason, on_surface, should_detach in (
            (Gdk.DragCancelReason.USER_CANCELLED, False, False),
            (Gdk.DragCancelReason.ERROR, False, False),
            (Gdk.DragCancelReason.NO_TARGET, True, False),
            (Gdk.DragCancelReason.NO_TARGET, False, True),
        ):
            with self.subTest(reason=reason, on_surface=on_surface):
                self.setUp()
                drag = self.host.tab_drag = MagicMock()
                drag.get_formats.return_value = Gdk.ContentFormats.new([DESKTOP_DROP_MIME_TYPE])
                drag.get_device.return_value.get_surface_at_position.return_value = (
                    object() if on_surface else None, 0, 0,
                )
                with patch("termia.tabs.GLib.idle_add") as schedule:
                    self.assertEqual(self.host.on_tab_drag_cancel(None, drag, reason), should_detach)
                self.assertEqual(schedule.call_count, int(should_detach))

    def test_reorder_claims_drag_before_finishing_async_drop(self):
        drag = self.host.tab_drag
        self.assertTrue(self.host.on_tab_bar_drop(None, self.drop, 20, 0))
        context = self.drop.read_async.call_args.args[-1]
        self.drop.finish.side_effect = lambda _action: self.assertFalse(self.host.schedule_tab_desktop_drop(drag))
        self.host.finish_tab_drop(context, True)
        self.drop.finish.assert_called_once_with(Gdk.DragAction.MOVE)

    def test_merge_drop_clears_destination_before_removing_source_tab(self):
        self.session.tab_label = MagicMock()
        target_tab = MagicMock()
        self.host.set_tab_drag_destination(target_tab)
        destination = (self.session, object(), object(), "left")
        self.host.tab_merge_destination = MagicMock(return_value=destination)
        self.host.merge_terminal_tabs = MagicMock()
        old_drag = self.host.tab_drag
        self.drop.finish.side_effect = lambda _action: self.assertFalse(self.host.schedule_tab_desktop_drop(old_drag))

        with patch("termia.tabs.GLib.idle_add") as schedule:
            self.assertTrue(self.host.on_tab_merge_drop(None, self.drop, 0, 0))

        self.drop.finish.assert_called_once_with(Gdk.DragAction.MOVE)
        self.assertIsNone(self.host.tab_drag_session_id)
        self.assertIsNone(self.host.tab_drag_destination)
        target_tab.remove_css_class.assert_called_once_with("termia-tab-drag-destination")
        self.host.merge_terminal_tabs.assert_not_called()
        schedule.call_args.args[0]()
        self.host.merge_terminal_tabs.assert_called_once_with(*destination)

        new_drag = object()
        self.host.tab_drag = new_drag
        self.host.tab_drag_session_id = self.session.id
        self.host.set_tab_drag_destination(target_tab)
        self.host.on_tab_drag_end(None, old_drag, False, self.session.id)
        self.assertIs(self.host.tab_drag, new_drag)
        self.assertIs(self.host.tab_drag_destination, target_tab)

    def test_async_drop_validates_payload_and_lifetime_after_drag_end(self):
        for condition in ("valid", "wrong-id", "invalid-utf8", "stale", "deleted", "detached", "shutdown", "read-error"):
            with self.subTest(condition=condition):
                self.setUp()
                self.assertTrue(self.host.on_tab_bar_drop(None, self.drop, 20, 0))
                context = self.drop.read_async.call_args.args[-1]
                self.host.tab_drag_session_id = None
                self.host.tab_drag = None
                stream = MagicMock()
                payload = b"wrong" if condition == "wrong-id" else b"\xff" if condition == "invalid-utf8" else b"session-one"
                stream.read_bytes_finish.return_value = GLib.Bytes.new(payload)
                if condition == "stale":
                    self.host.pending_tab_drop = object()
                elif condition == "deleted":
                    self.host.session_registry.remove(self.session.id)
                elif condition == "detached":
                    self.session.detached_window = object()
                elif condition == "shutdown":
                    self.host.shutdown_in_progress = True
                elif condition == "read-error":
                    stream.read_bytes_finish.side_effect = GLib.Error("read failed")
                self.host.on_tab_bar_drop_bytes_read(stream, None, context)
                accepted = condition == "valid"
                self.drop.finish.assert_called_once_with(Gdk.DragAction.MOVE if accepted else Gdk.DragAction(0))
                self.assertEqual(self.host.set_active_session.call_count, int(accepted))
                self.assertEqual(self.host.reorder_dragged_tab_at_bar_x.call_count, int(accepted))
                stream.close_async.assert_called_once()

    def test_async_read_rejects_wrong_format_and_io_failure(self):
        for condition in ("wrong-mime", "no-stream", "error"):
            with self.subTest(condition=condition):
                self.setUp()
                self.host.on_tab_bar_drop(None, self.drop, 20, 0)
                context = self.drop.read_async.call_args.args[-1]
                stream = MagicMock()
                self.drop.read_finish.return_value = (None if condition == "no-stream" else stream, "text/plain")
                if condition == "error":
                    self.drop.read_finish.side_effect = GLib.Error("read failed")
                self.host.on_tab_bar_drop_read(self.drop, None, context)
                self.drop.finish.assert_called_once_with(Gdk.DragAction(0))
                stream.read_bytes_async.assert_not_called()

    def test_motion_previews_destination_without_reordering(self):
        self.host.schedule_tab_drag_hover = MagicMock()
        self.assertEqual(self.host.on_tab_bar_drop_motion(None, self.drop, 100, 0), Gdk.DragAction.MOVE)
        self.host.schedule_tab_drag_hover.assert_called_once_with(100, 0)
        self.host.invalidate_tab_overflow_menu.assert_not_called()
        self.drop.get_drag.return_value = object()
        self.assertEqual(self.host.on_tab_bar_drop_motion(None, self.drop, 100, 0), Gdk.DragAction(0))
        self.host.reorder_dragged_tab_at_bar_x.assert_not_called()

    def test_drag_end_invalidates_only_when_visual_order_changed(self):
        first = self.session
        first.tab_label = MagicMock()
        second = SimpleNamespace(id="second", tab_label=MagicMock())
        self.host.tab_drag_initial_order = (first.id, second.id)
        self.host.visible_sessions_in_tab_order = lambda: [second, first]
        self.host.on_tab_drag_end(None, self.host.tab_drag, False, first.id)
        self.host.invalidate_tab_overflow_menu.assert_called_once_with()
        self.assertIsNone(self.host.tab_drag_initial_order)

    def test_autoscroll_revalidates_drag_and_leave_cancels_its_timer(self):
        self.host.tab_drag_scroll_context = (None, self.drop, 2, 0)
        self.drop.get_drag.return_value = object()
        self.assertEqual(self.host.scroll_tabs_during_drag(), GLib.SOURCE_REMOVE)
        self.assertIsNone(self.host.tab_drag_scroll_context)
        self.host.tab_drag_scroll_id = GLib.timeout_add(60000, lambda: GLib.SOURCE_REMOVE)
        timer = self.host.tab_drag_scroll_id
        self.host.on_tab_bar_drop_leave()
        self.assertIsNone(self.host.tab_drag_scroll_id)
        self.assertIsNone(GLib.MainContext.default().find_source_by_id(timer))

    def test_drop_without_valid_strip_coordinates_is_rejected(self):
        self.host.session_tab_scroller.compute_point = lambda *_args: (False, None)
        self.assertEqual(self.host.on_tab_bar_drop_motion(None, self.drop, 20, 200), Gdk.DragAction(0))
        self.assertFalse(self.host.on_tab_bar_drop(None, self.drop, 20, 200))
        self.host.reorder_dragged_tab_at_bar_x.assert_not_called()
        self.drop.read_async.assert_not_called()

    def test_real_async_stream_reorders_widgets_and_preserves_visual_order(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK widget integration requires a graphical display")
        notebook = Gtk.Box()
        window = Gtk.Window()
        window.set_default_size(600, 200)
        window.set_child(notebook)
        self.addCleanup(window.destroy)
        sessions = []
        for session_id in ("first", "second", "third"):
            label = Gtk.Label(label=session_id)
            label.set_size_request(100, 30)
            page = Gtk.Box()
            notebook.append(label)
            sessions.append(SimpleNamespace(id=session_id, page=page, tab_label=label, detached_window=None))
        window.present()
        deadline = time.monotonic() + 0.2
        while time.monotonic() < deadline:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.001)
        self.host.session_tab_bar = notebook
        self.host.session_tab_scroller.compute_point = lambda _bar, point: (True, point)
        self.host.session_registry = SessionRegistry(sessions)
        self.host.tab_drag_session_id = "third"
        self.host.visible_sessions_in_tab_order = TabsMixin.visible_sessions_in_tab_order.__get__(self.host)
        self.host.reorder_dragged_tab_at_bar_x = TabsMixin.reorder_dragged_tab_at_bar_x.__get__(self.host)
        valid, bounds = sessions[0].tab_label.compute_bounds(notebook)
        self.assertTrue(valid)
        self.host.on_tab_bar_drop(None, self.drop, bounds.get_x() + 1, 0)
        context = self.drop.read_async.call_args.args[-1]
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(b"third"))
        self.drop.read_finish.return_value = (stream, TERMINAL_TAB_DND_MIME_TYPE)
        self.host.on_tab_bar_drop_read(self.drop, None, context)
        deadline = time.monotonic() + 2
        while not self.drop.finish.called and time.monotonic() < deadline:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.001)
        self.drop.finish.assert_called_once_with(Gdk.DragAction.MOVE)
        self.assertEqual([session.id for session in self.host.visible_sessions_in_tab_order()], ["third", "first", "second"])
        self.host.set_active_session.assert_called_once_with("third")


class TabContextMenuTests(unittest.TestCase):
    def setUp(self) -> None:
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK widget integration requires a graphical display")
        self.window = Gtk.Window()
        bar = Gtk.Box()
        self.tab = Gtk.Box()
        self.tab.set_size_request(220, 40)
        self.tab.append(Gtk.Label(label="Clicked tab"))
        bar.append(self.tab)
        other_tab = Gtk.Box()
        other_tab.append(Gtk.Label(label="Active tab"))
        bar.append(other_tab)
        self.window.set_child(bar)
        self.window.present()
        self.addCleanup(self.destroy_window)
        self.session = SimpleNamespace(id="clicked", tab_label=self.tab, detached_window=None)
        self.other = SimpleNamespace(id="active", tab_label=other_tab, detached_window=None)
        self.host = TabsMixin()
        self.host.t = lambda key: key
        self.host.session_registry = SessionRegistry([self.session, self.other])
        self.host.duplicate_tab = MagicMock()
        self.host.detach_tab = MagicMock()
        self.host.show_rename_tab_dialog = MagicMock()

    def destroy_window(self) -> None:
        for menu in self.menus():
            menu.popdown()
            if menu.get_parent() is not None:
                menu.unparent()
        self.window.destroy()

    def menus(self):
        result = []
        child = self.tab.get_first_child()
        while child is not None:
            if isinstance(child, Gtk.Popover):
                result.append(child)
            child = child.get_next_sibling()
        return result

    @staticmethod
    def drain_events():
        context = GLib.MainContext.default()
        for _ in range(100):
            if not context.pending():
                break
            context.iteration(False)

    def open_menu(self, x=15.0, y=20.0):
        self.host.on_tab_right_click(None, 1, x, y, self.session.id, self.tab)
        menus = self.menus()
        self.assertEqual(len(menus), 1)
        return menus[0]

    def test_menu_anchors_to_different_click_positions_and_preserves_commands(self) -> None:
        for x, y in ((5.75, 8.25), (110.0, 20.0), (190.5, 32.75)):
            with self.subTest(x=x, y=y):
                menu = self.open_menu(x, y)
                self.assertIsInstance(menu, Gtk.PopoverMenu)
                valid, rect = menu.get_pointing_to()
                self.assertTrue(valid)
                self.assertEqual((rect.x, rect.y, rect.width, rect.height),
                                 (int(x), int(y), 1, 1))
                model = menu.get_menu_model()
                self.assertEqual([
                    model.get_item_attribute_value(i, "label", None).unpack()
                    for i in range(model.get_n_items())
                ], ["duplicate_tab", "detach_tab", "rename_tab"])
                menu.popdown()
                self.drain_events()
                self.assertIsNone(menu.get_parent())
                self.assertEqual(self.menus(), [])

    def test_actions_close_menu_then_defer_dispatch_to_the_clicked_tab(self) -> None:
        for name, command in (
            ("duplicate_tab", self.host.duplicate_tab),
            ("detach_tab", self.host.detach_tab),
            ("rename_tab", self.host.show_rename_tab_dialog),
        ):
            with self.subTest(action=name):
                menu = self.open_menu()
                with patch("termia.tabs.GLib.idle_add") as schedule:
                    self.assertTrue(menu.activate_action(f"tab-menu.{name}", None))
                self.assertFalse(menu.get_visible())
                command.assert_not_called()
                release = schedule.call_args_list[0].args[0]
                self.assertEqual(release(), GLib.SOURCE_REMOVE)
                self.assertIsNone(menu.get_parent())
                deferred, callback = schedule.call_args.args
                self.assertEqual(deferred(callback), GLib.SOURCE_REMOVE)
                command.assert_called_once_with(menu, self.session)
                command.reset_mock()

    def test_pending_actions_reject_removed_replaced_detached_and_shutdown_targets(self) -> None:
        for condition in ("removed", "replaced", "detached", "new-label", "shutdown"):
            with self.subTest(condition=condition):
                self.host.session_registry = SessionRegistry([self.session, self.other])
                self.session.detached_window = None
                self.session.tab_label = self.tab
                self.host.shutdown_in_progress = False
                menu = self.open_menu()
                with patch("termia.tabs.GLib.idle_add") as schedule:
                    menu.activate_action("tab-menu.duplicate_tab", None)
                schedule.call_args_list[0].args[0]()
                deferred, callback = schedule.call_args.args
                if condition in ("removed", "replaced"):
                    self.host.session_registry.remove(self.session.id)
                    if condition == "replaced":
                        self.host.session_registry.register(SimpleNamespace(
                            id=self.session.id, tab_label=self.tab, detached_window=None,
                        ))
                elif condition == "detached":
                    self.session.detached_window = object()
                elif condition == "new-label":
                    self.session.tab_label = Gtk.Box()
                else:
                    self.host.shutdown_in_progress = True
                self.assertEqual(deferred(callback), GLib.SOURCE_REMOVE)
                self.host.duplicate_tab.assert_not_called()

    def test_invalid_targets_do_not_open_a_menu(self) -> None:
        for condition in ("missing", "detached", "new-label", "shutdown"):
            with self.subTest(condition=condition):
                self.host.session_registry = SessionRegistry([self.session, self.other])
                self.session.detached_window = None
                self.session.tab_label = self.tab
                self.host.shutdown_in_progress = False
                if condition == "missing":
                    self.host.session_registry.remove(self.session.id)
                elif condition == "detached":
                    self.session.detached_window = object()
                elif condition == "new-label":
                    self.session.tab_label = Gtk.Box()
                else:
                    self.host.shutdown_in_progress = True
                self.host.on_tab_right_click(None, 1, 10, 20, self.session.id, self.tab)
                self.assertEqual(self.menus(), [])

    def test_real_menu_entries_dispatch_after_gtk_closes_the_popover(self) -> None:
        def find_entry(widget, label):
            if isinstance(widget, Gtk.Label) and widget.get_label() == label:
                return widget.get_parent()
            child = widget.get_first_child()
            while child is not None:
                entry = find_entry(child, label)
                if entry is not None:
                    return entry
                child = child.get_next_sibling()
            return None

        for name, command in (
            ("duplicate_tab", self.host.duplicate_tab),
            ("detach_tab", self.host.detach_tab),
            ("rename_tab", self.host.show_rename_tab_dialog),
        ):
            with self.subTest(action=name):
                menu = self.open_menu()
                self.drain_events()
                entry = find_entry(menu, name)
                self.assertIsNotNone(entry)
                entry.emit("clicked")
                command.assert_not_called()
                self.drain_events()
                command.assert_called_once_with(menu, self.session)
                self.assertIsNone(menu.get_parent())
                command.reset_mock()


class FakePopover:
    def __init__(self) -> None:
        self.closed = False

    def popdown(self) -> None:
        self.closed = True


class FakeWindow:
    def __init__(self, **kwargs) -> None:
        self.properties = kwargs
        self.child = None
        self.presented = False
        self.titlebar = None
        self.title = kwargs.get("title", "")
        self.destroyed = False

    def set_handle_menubar_accel(self, _enabled: bool) -> None:
        pass

    def set_default_size(self, _width: int, _height: int) -> None:
        pass

    def set_titlebar(self, titlebar) -> None:
        self.titlebar = titlebar

    def get_titlebar(self):
        return self.titlebar

    def set_title(self, title: str) -> None:
        self.title = title

    def set_child(self, child) -> None:
        self.child = child

    def connect(self, *_args) -> None:
        pass

    def present(self) -> None:
        self.presented = True

    def destroy(self) -> None:
        self.destroyed = True


class FakeHeaderBar:
    def __init__(self) -> None:
        self.title_widget = None

    def set_title_widget(self, widget) -> None:
        self.title_widget = widget

    def get_title_widget(self):
        return self.title_widget


class FakeLabel:
    def __init__(self, *, label: str) -> None:
        self.label = label

    def set_label(self, label: str) -> None:
        self.label = label


class FakeTab:
    def __init__(self) -> None:
        self.next_sibling = None

    def get_next_sibling(self):
        return self.next_sibling


class FakeTabBar:
    def __init__(self, tabs) -> None:
        self.first_child = tabs[0] if tabs else None
        for current, following in pairwise(tabs):
            current.next_sibling = following

    def get_first_child(self):
        return self.first_child


class DetachTabTests(unittest.TestCase):
    def test_closing_detached_window_defers_session_close_until_after_signal(self) -> None:
        window = FakeWindow()
        session = SimpleNamespace(id="detached", page=object(), detached_window=window)

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.session_registry = SessionRegistry([session])
                self.requested = None

            def request_close_tab(self, session_id, page) -> None:
                self.requested = (session_id, page)

        host = Host()
        with patch("termia.tabs.GLib.idle_add") as idle_add:
            handled = host.on_detached_window_close(window, session)

        self.assertTrue(handled)
        self.assertIsNone(host.requested)
        idle_add.assert_called_once_with(host.finish_detached_window_close, window, session)
        self.assertIs(session.detached_window, window)
        self.assertIs(window.child, None)

        result = host.finish_detached_window_close(window, session)

        self.assertEqual(host.requested, (session.id, session.page))
        from gi.repository import GLib

        self.assertEqual(result, GLib.SOURCE_REMOVE)

    def test_deferred_close_ignores_session_reattached_before_callback(self) -> None:
        window = FakeWindow()
        session = SimpleNamespace(id="detached", page=object(), detached_window=window)

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.session_registry = SessionRegistry([session])
                self.requested = False

            def request_close_tab(self, _session_id, _page) -> None:
                self.requested = True

        host = Host()
        session.detached_window = None

        host.finish_detached_window_close(window, session)

        self.assertFalse(host.requested)

    def test_explicit_reattach_preserves_session_and_destroys_only_window(self) -> None:
        page = Gtk.Box()
        page.add_css_class("termia-detached-surface")
        window = FakeWindow()
        window.set_child(page)
        session = SimpleNamespace(id="detached", page=page, detached_window=window)

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.session_registry = SessionRegistry([session])
                self.attached = None

            def add_session_to_main_view(self, current_session) -> None:
                self.attached = current_session

        host = Host()
        popover = FakePopover()

        transfer = MagicMock(spec=FileTransferController, owner_session_id=session.id)
        transfer.set_parent_window.side_effect = lambda _parent: self.assertFalse(window.destroyed)
        other_transfer = MagicMock(spec=FileTransferController, owner_session_id="other")
        host.file_transfer_controllers = {transfer, other_transfer}
        host.reattach_tab(popover, session)

        transfer.set_parent_window.assert_called_once_with(host)
        other_transfer.set_parent_window.assert_not_called()
        self.assertTrue(popover.closed)
        self.assertIsNone(session.detached_window)
        self.assertIsNone(window.child)
        self.assertTrue(window.destroyed)
        self.assertIs(host.attached, session)
        self.assertFalse(page.has_css_class("termia-detached-surface"))
        self.assertTrue(host.session_registry.contains(session.id))

    def test_dialog_owner_uses_detached_window_when_available(self) -> None:
        detached_window = object()
        session = SimpleNamespace(detached_window=detached_window)
        host = TabsMixin()

        self.assertIs(host.window_for_session(session), detached_window)

    def test_dialog_owner_uses_main_window_for_attached_session(self) -> None:
        session = SimpleNamespace(detached_window=None)
        host = TabsMixin()

        self.assertIs(host.window_for_session(session), host)

    def test_detach_tab_keeps_previous_order_for_focus_selection(self) -> None:
        session = SimpleNamespace(
            id="detached",
            title="Detached",
            page=Gtk.Box(),
            detached_window=None,
        )
        previous_session = SimpleNamespace(
            id="previous",
            detached_window=None,
        )

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.application = object()
                self.session_registry = SessionRegistry([session, previous_session])
                self.focused = None
                self.removed = None
                self.visible_sessions = [previous_session, session]

            def visible_sessions_in_tab_order(self):
                return self.visible_sessions

            def get_application(self):
                return self.application

            def remove_session_from_main_view(self, current_session) -> None:
                self.removed = current_session

            def focus_available_session_after_close(self, closed_id, previous_order) -> None:
                self.focused = (closed_id, previous_order)

            def update_session_tab_bar_visibility(self) -> None:
                pass

            def sync_window_title_with_visible_session(self) -> None:
                pass

        host = Host()
        popover = FakePopover()
        with (
            patch("termia.tabs.Gtk.Window", FakeWindow),
            patch("termia.tabs.Gtk.HeaderBar", FakeHeaderBar),
            patch("termia.tabs.Gtk.Label", FakeLabel),
        ):
            host.detach_tab(popover, session)

        self.assertTrue(popover.closed)
        self.assertIs(host.removed, session)
        self.assertEqual(host.focused, (session.id, [previous_session, session]))
        self.assertIsInstance(session.detached_window, FakeWindow)
        self.assertIs(session.detached_window.properties["application"], host.application)
        self.assertNotIn("transient_for", session.detached_window.properties)
        self.assertIsInstance(session.detached_window.titlebar, FakeHeaderBar)
        self.assertEqual(session.detached_window.titlebar.title_widget.label, session.title)
        self.assertTrue(session.detached_window.presented)
        self.assertTrue(session.page.has_css_class("termia-detached-surface"))

    def test_renaming_detached_tab_updates_window_and_header_titles(self) -> None:
        window = FakeWindow(title="Old title")
        header = FakeHeaderBar()
        header.set_title_widget(FakeLabel(label="Old title"))
        window.set_titlebar(header)
        session = SimpleNamespace(
            title="Old title",
            title_locked=False,
            detached_window=window,
        )
        dialog = SimpleNamespace(destroy=lambda: setattr(dialog, "destroyed", True))
        entry = SimpleNamespace(get_text=lambda: "New title")

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.updated = None
                self.synced = False

            def update_session_tab_title(self, current_session, title) -> None:
                self.updated = (current_session, title)

            def sync_window_title_with_visible_session(self) -> None:
                self.synced = True

        from gi.repository import Gtk

        host = Host()
        with (
            patch("termia.tabs.Gtk.HeaderBar", FakeHeaderBar),
            patch("termia.tabs.Gtk.Label", FakeLabel),
        ):
            host.on_rename_tab_response(dialog, Gtk.ResponseType.OK, entry, session)

        self.assertEqual(session.title, "New title")
        self.assertTrue(session.title_locked)
        self.assertEqual(host.updated, (session, "New title"))
        self.assertEqual(window.title, "New title")
        self.assertEqual(header.title_widget.label, "New title")
        self.assertTrue(host.synced)
        self.assertTrue(dialog.destroyed)


class DuplicateTabTests(unittest.TestCase):
    def test_duplicate_tab_closes_popover_and_dispatches_lifecycle_action(self) -> None:
        session = SimpleNamespace(id="duplicate")
        duplicated = []

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.tab_lifecycle_actions = TabLifecycleActions(
                    duplicate_session=duplicated.append,
                    disconnect_session=lambda _session: True,
                    terminate_split_processes=lambda _session: True,
                    confirm_session_action=lambda *_args: None,
                )

        host = Host()
        popover = FakePopover()
        host.duplicate_tab(popover, session)

        self.assertTrue(popover.closed)
        self.assertEqual(duplicated, [session])


class CloseTabTests(unittest.TestCase):
    def test_close_tab_removes_only_the_closed_session_from_registry(self) -> None:
        page = object()
        session = SimpleNamespace(
            id="closed",
            page=page,
            connected=True,
            detached_window=None,
            retire=MagicMock(),
        )
        remaining_session = SimpleNamespace(
            id="remaining",
            detached_window=None,
        )

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.session_registry = SessionRegistry([session, remaining_session])
                self.removed = None
                self.focused = None
                self.terminated = None
                self.disconnected = None
                self.cancelled_transfers = None
                self.tab_lifecycle_actions = TabLifecycleActions(
                    duplicate_session=lambda _session: None,
                    disconnect_session=self.disconnect_session,
                    terminate_split_processes=self.terminate_split_processes,
                    confirm_session_action=lambda *_args: None,
                )

            def visible_sessions_in_tab_order(self):
                return [session, remaining_session]

            def terminate_split_processes(self, current_session) -> bool:
                self.terminated = current_session
                return True

            def disconnect_session(self, current_session) -> bool:
                self.disconnected = current_session
                current_session.connected = False
                return True

            def cancel_file_transfers(self, session_id, *, close_dialog=False) -> None:
                self.cancelled_transfers = (session_id, close_dialog)

            def remove_session_from_main_view(self, current_session) -> None:
                self.removed = current_session

            def update_session_tab_bar_visibility(self) -> None:
                pass

            def focus_available_session_after_close(self, closed_id, previous_order) -> None:
                self.focused = (closed_id, previous_order)

            def sync_window_title_with_visible_session(self) -> None:
                pass

        host = Host()
        host.close_tab(session.id, page, disconnect=True)

        self.assertIs(host.disconnected, session)
        self.assertIs(host.removed, session)
        self.assertIs(host.terminated, session)
        session.retire.assert_called_once_with()
        self.assertEqual(host.cancelled_transfers, (session.id, True))
        self.assertIsNone(host.session_registry.get(session.id))
        self.assertIs(host.session_registry.get(remaining_session.id), remaining_session)
        self.assertEqual(host.focused, (session.id, [session, remaining_session]))

    def test_failed_termination_keeps_detached_window_and_session(self):
        for disconnect in (True, False):
            with self.subTest(disconnect=disconnect):
                window = MagicMock()
                session = SimpleNamespace(
                    id="session", page=object(), connected=True, detached_window=window, retire=MagicMock(),
                )
                host = TabsMixin()
                host.session_registry = SessionRegistry([session])
                host.visible_sessions_in_tab_order = list
                host.cancel_file_transfers = MagicMock()
                host.tab_lifecycle_actions = SimpleNamespace(
                    disconnect_session=MagicMock(return_value=False),
                    terminate_split_processes=MagicMock(return_value=False),
                )

                host.close_tab(session.id, session.page, disconnect=disconnect)

                self.assertIs(host.session_registry.get(session.id), session)
                self.assertIs(session.detached_window, window)
                window.destroy.assert_not_called()
                session.retire.assert_not_called()
                host.cancel_file_transfers.assert_not_called()


class MiddleClickTabTests(unittest.TestCase):
    def test_middle_click_requests_tab_close(self) -> None:
        page = object()

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.closed = None

            def request_close_tab(self, session_id, clicked_page) -> None:
                self.closed = (session_id, clicked_page)

        host = Host()
        host.on_tab_middle_press(None, 1, 0.0, 0.0, "session", page)

        self.assertEqual(host.closed, ("session", page))


class TabOverflowTests(unittest.TestCase):
    def test_overflow_order_matches_visual_tab_order_and_skips_detached_tabs(self) -> None:
        first_tab = FakeTab()
        second_tab = FakeTab()
        detached_tab = FakeTab()
        first = SimpleNamespace(id="first", page=object(), tab_label=first_tab, detached_window=None)
        second = SimpleNamespace(id="second", page=object(), tab_label=second_tab, detached_window=None)
        detached = SimpleNamespace(id="detached", page=object(), tab_label=detached_tab, detached_window=object())

        class Host(TabsMixin):
            def __init__(self) -> None:
                self.session_registry = SessionRegistry([first, detached, second])
                labels = [second_tab, detached_tab, first_tab]
                for index, label in enumerate(labels):
                    label.get_next_sibling = lambda index=index: labels[index+1] if index+1 < len(labels) else None
                self.session_tab_bar = SimpleNamespace(get_first_child=lambda: labels[0])

        self.assertEqual(Host().visible_sessions_in_tab_order(), [second, first])

class TerminalTabStripTests(unittest.TestCase):
    def setUp(self):
        class Host(TerminalSessionsMixin, TabsMixin):
            shutdown_in_progress = False

        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK widget integration requires a graphical display")
        self.window = Gtk.Window()
        self.window.set_default_size(400, 220)
        self.host = Host()
        self.host.t = lambda key: key
        self.host.session_registry = SessionRegistry()
        self.host.sync_window_title_with_visible_session = lambda: None
        install_tab_strip(self.host, self.window)
        self.window.present()
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.host.stop_tab_drag_scroll)

    def add_session(self, name):
        page = Gtk.Box()
        terminal = Gtk.Entry()
        page.append(terminal)
        label = self.host.build_tab_label(name, name, page)
        session = SimpleNamespace(id=name, title=name, page=page, terminal=terminal,
                                  tab_label=label, detached_window=None)
        self.host.session_registry.register(session)
        self.host.add_session_to_main_view(session)
        return session

    def drain(self):
        deadline = time.monotonic() + 0.1
        while time.monotonic() < deadline:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.001)

    def test_private_drag_keeps_selected_tab(self):
        session = self.add_session("First")
        self.add_session("Second")
        self.drain()
        self.host.on_tab_drag_begin(MagicMock(), MagicMock(), session.id, session.tab_label)
        self.assertIs(self.host.visible_terminal_page(), session.page)
        self.assertTrue(session.tab_label.has_css_class("dragging"))
        self.host.on_tab_drag_end(None, self.host.tab_drag, False, session.id)
        self.assertFalse(session.tab_label.has_css_class("dragging"))

    def test_selection_order_and_removed_page_focus(self):
        first = self.add_session("first")
        second = self.add_session("second")
        self.assertTrue(self.host.session_tab_controls.get_visible())
        self.host.set_active_session("first")
        self.drain()
        self.assertIs(self.host.visible_terminal_page(), first.page)
        self.assertTrue(self.window.get_focus().is_ancestor(first.terminal))
        self.host.session_tab_bar.reorder_child_after(first.tab_label, second.tab_label)
        self.assertEqual(self.host.visible_sessions_in_tab_order(), [second, first])
        self.host.set_active_session("second")
        self.host.remove_session_from_main_view(second)
        self.host.session_registry.remove(second.id)
        self.host.update_session_tab_bar_visibility()
        self.host.set_active_session("first")
        self.drain()
        self.assertIs(self.host.visible_terminal_page(), first.page)
        self.assertFalse(self.host.session_tab_controls.get_visible())
        self.assertTrue(self.window.get_focus().is_ancestor(first.terminal))

    def test_forty_tabs_native_overflow_selection_and_empty_state(self):
        sessions = [self.add_session(str(i)) for i in range(40)]
        self.drain()
        self.assertTrue(self.host.tab_overflow_button.get_visible())
        self.assertTrue(self.host.session_tab_scroller.get_hscrollbar() is not None)
        self.host.set_active_session("0")
        self.assertIs(self.host.visible_terminal_page(), sessions[0].page)
        self.host.set_active_session("39")
        self.assertIs(self.host.visible_terminal_page(), sessions[-1].page)
        for session in sessions:
            self.host.remove_session_from_main_view(session)
            self.host.session_registry.remove(session.id)
        self.drain()
        self.assertIsNone(self.host.visible_terminal_page())
        self.assertEqual(self.host.terminal_stack.get_pages().get_n_items(), 0)

    def test_overflow_selector_tracks_native_tab_visibility_after_resize(self):
        self.window.set_default_size(800, 220)
        self.add_session("first")
        self.add_session("second")
        self.drain()
        self.assertFalse(self.host.tab_overflow_button.get_visible())
        for i in range(6):
            self.add_session(str(i))
        self.drain()
        self.assertTrue(self.host.tab_overflow_button.get_visible())
        self.window.set_default_size(1600, 220)
        self.drain()
        self.assertFalse(self.host.tab_overflow_button.get_visible())

    def test_tabs_share_full_header_width_and_shrink_when_a_tab_is_added(self):
        self.window.set_default_size(800, 220)
        first, second = [self.add_session(name) for name in ("first", "second")]
        self.drain()
        def tab_bounds(session):
            valid, bounds = session.tab_label.compute_bounds(self.host.session_tab_bar)
            self.assertTrue(valid)
            return bounds
        original_width = tab_bounds(first).get_width()
        self.assertAlmostEqual(original_width, tab_bounds(second).get_width(), delta=1)
        self.assertLessEqual(tab_bounds(first).get_x(), 16)
        self.assertGreaterEqual(tab_bounds(second).get_x() + tab_bounds(second).get_width(),
                                self.host.session_tab_bar.get_width() - 16)
        third = self.add_session("third")
        self.drain()
        widths = [tab_bounds(item).get_width() for item in (first, second, third)]
        self.assertLess(widths[0], original_width)
        self.assertLessEqual(max(widths) - min(widths), 1)
        self.assertLessEqual(tab_bounds(first).get_x(), 16)
        self.assertGreaterEqual(tab_bounds(third).get_x() + tab_bounds(third).get_width(),
                                self.host.session_tab_bar.get_width() - 16)

    def test_pointer_drag_reorders_private_notebook_tabs(self):
        if not shutil.which("xdotool"):
            self.skipTest("GTK pointer drag test requires xdotool")
        import gi
        gi.require_version("GdkX11", "4.0")
        from gi.repository import GdkX11
        self.window.set_default_size(800, 220)
        self.host.reorder_dragged_tab_at_bar_x = MagicMock(wraps=self.host.reorder_dragged_tab_at_bar_x)
        self.host.on_tab_bar_drop_accept = MagicMock(wraps=self.host.on_tab_bar_drop_accept)
        sessions = [self.add_session(name) for name in ("first", "second", "third")]
        self.drain()
        xid = GdkX11.X11Surface.get_xid(self.window.get_surface())
        def point(session):
            valid, bounds = session.tab_label.compute_bounds(self.window)
            self.assertTrue(valid)
            return int(bounds.get_x() + 20), int(bounds.get_y() + bounds.get_height() / 2)
        def pointer(*args):
            subprocess.run(["xdotool", *args], check=True, stdout=subprocess.DEVNULL)
            self.drain()
        def cleanup():
            pointer("mouseup", "1")
            pointer("mousemove", "0", "0")
        self.addCleanup(cleanup)
        x, y = point(sessions[-1])
        pointer("mousemove", "--window", str(xid), str(x), str(y))
        pointer("mousedown", "1")
        pointer("mousemove", "--window", str(xid), str(x - 30), str(y))
        target_x, target_y = point(sessions[0])
        pointer("mousemove", "--window", str(xid), str(target_x), str(target_y))
        pointer("mouseup", "1")
        self.assertEqual([item.id for item in self.host.visible_sessions_in_tab_order()],
                         ["third", "first", "second"])
        self.assertIs(self.host.visible_terminal_page(), sessions[-1].page)


    def test_repeated_overflow_drag_does_not_abort_gtk(self):
        if not shutil.which("xdotool") or not Gdk.Display.get_default().get_name().startswith("127.0.0.1:"):
            self.skipTest("GTK drag stress test requires the private display runner and xdotool")
        try:
            result = subprocess.run(
                [sys.executable, "-X", "faulthandler", "-c",
                 "from tests.test_tabs import exercise_overflow_drag; exercise_overflow_drag()"],
                check=False, capture_output=True, text=True, timeout=35,
            )
        finally:
            subprocess.run(["xdotool", "mouseup", "1", "mouseup", "3", "mousemove", "0", "0"],
                           check=True, stdout=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class TerminalTabStripApplicationTests(unittest.TestCase):
    def test_local_split_detach_reattach_and_close_keep_process_ownership(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK application integration requires a graphical display")
        if not Gdk.Display.get_default().get_name().startswith("127.0.0.1:"):
            self.skipTest("Local VTE integration requires the project's private display runner")
        from termia.app import TermiaApp, TermiaWindow
        from termia.stores import ConnectionStore
        from termia.terminal_processes import terminal_process_is_active

        def assert_stopped(processes):
            deadline = time.monotonic() + 2
            while any(terminal_process_is_active(item) for item in processes) and time.monotonic() < deadline:
                TerminalTabStripTests.drain(self)
            self.assertFalse(any(terminal_process_is_active(item) for item in processes))

        app = TermiaApp()
        app.register(None)
        for enabled in (False, True):
            with self.subTest(optional_tools=enabled), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                store = ConnectionStore(root / "connections.json", root / "settings.json",
                                        root / "statistics.json", root / "lock", root / "history")
                store.data.app.open_local_terminal_on_startup = False
                store.data.app.confirm_disconnect = False
                store.data.app.sftp_enabled = enabled
                store.data.app.statistics_enabled = enabled
                with patch("termia.app.ConnectionStore", return_value=store):
                    window = TermiaWindow(app)
                window.present()
                try:
                    self.assertTrue(window.session_tab_scroller.get_overlay_scrolling())
                    self.assertEqual(window.session_tab_scroller.get_policy(),
                                     (Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER))
                    first = window.open_process_terminal_tab("First", ["/bin/sh"], None)
                    second = window.open_process_terminal_tab("Second", ["/bin/sh"], None)
                    TerminalTabStripTests.drain(self)
                    pane = window.split_terminal_pane(first, first.terminal, "horizontal")
                    self.assertIsNotNone(pane)
                    with patch.object(window, "default_local_terminal_shell", return_value="/bin/sh"):
                        window.start_split_child_terminal(first, pane, first.terminal, None, announce=False)
                    self.assertEqual(len(first.panes), 2)
                    split = first.pane_for_terminal(pane)
                    self.assertIsNotNone(split)
                    first_processes = (first.child_process, split.child_process)
                    second_process = second.child_process
                    processes = (*first_processes, second_process)
                    for process in processes:
                        self.assertIsNotNone(process)
                    self.assertTrue(all(terminal_process_is_active(item) for item in processes))
                    self.assertEqual(len({item.pid for item in processes}), 3)
                    window.set_active_session(first.id)
                    window.move_terminal_tab_focus(first, 1)
                    self.assertIs(window.visible_terminal_page(), second.page)
                    window.detach_tab(FakePopover(), first)
                    self.assertEqual(window.terminal_stack.get_pages().get_n_items(), 1)
                    self.assertIs(first.page.get_root(), first.detached_window)
                    self.assertEqual(len(first.panes), 2)
                    TerminalTabStripTests.drain(self)
                    self.assertTrue(all(terminal_process_is_active(item) for item in processes))
                    if shutil.which("xdotool"):
                        import gi
                        gi.require_version("GdkX11", "4.0")
                        from gi.repository import GdkX11
                        detached = first.detached_window
                        valid, point = first.terminal.compute_point(detached, Graphene.Point().init(20, 20))
                        self.assertTrue(valid)
                        xid = GdkX11.X11Surface.get_xid(detached.get_surface())
                        subprocess.run(["xdotool", "mousemove", "--window", str(xid),
                                        str(int(point.x)), str(int(point.y)), "click", "3"], check=True)
                        TerminalTabStripTests.drain(self)
                    else:
                        window.on_terminal_right_click(None, 1, 20, 20, first, first.terminal)
                    menu = window._terminal_context_menus[first.detached_window]
                    def entry(widget, text):
                        if isinstance(widget, Gtk.Label) and widget.get_label() == text:
                            return widget.get_parent()
                        child = widget.get_first_child()
                        while child is not None:
                            found = entry(child, text)
                            if found is not None:
                                return found
                            child = child.get_next_sibling()
                        return None
                    reattach = entry(menu, window.t("reattach_tab"))
                    self.assertIsNotNone(reattach)
                    reattach.emit("clicked")
                    TerminalTabStripTests.drain(self)
                    TerminalTabStripTests.drain(self)
                    self.assertIsNone(first.detached_window)
                    self.assertEqual(window.terminal_stack.get_pages().get_n_items(), 2)
                    self.assertIs(first.page.get_root(), window)
                    self.assertTrue(all(terminal_process_is_active(item) for item in processes))
                    self.assertTrue(window.cycle_main_focus(1))
                    window.close_tab(first.id, first.page, disconnect=True)
                    assert_stopped(first_processes)
                    self.assertTrue(terminal_process_is_active(second_process))
                    window.close_tab(second.id, second.page, disconnect=True)
                    assert_stopped(processes)
                    self.assertEqual(window.terminal_stack.get_pages().get_n_items(), 0)
                finally:
                    if shutil.which("xdotool"):
                        subprocess.run(["xdotool", "mouseup", "1", "mouseup", "3", "mousemove", "0", "0"],
                                       check=True, stdout=subprocess.DEVNULL)
                    window.shutdown_in_progress = True
                    window.prepare_terminal_sessions_for_shutdown()
                    window.terminate_open_terminal_processes(force=True)
                    window.snippet_dialogs.shutdown()
                    for owner in tuple(getattr(window, "_terminal_context_menus", {})):
                        window.dispose_terminal_context_menu(owner)
                    for session in window.session_registry.sessions():
                        if session.detached_window is not None:
                            session.detached_window.destroy()
                            session.detached_window = None
                    window.destroy()
                    store.close()
                    TerminalTabStripTests.drain(self)


def exercise_overflow_drag():
    """Run the GTK assertion reproducer in a child process on the private display."""
    import resource

    import gi
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GdkX11

    case = TerminalTabStripTests("test_selection_order_and_removed_page_focus")
    case.setUp()
    try:
        case.window.set_default_size(800, 220)
        sessions = [case.add_session(str(i)) for i in range(12)]
        case.drain()
        adjustment = case.host.session_tab_scroller.get_hadjustment()
        case.assertGreater(adjustment.get_upper(), adjustment.get_page_size())
        dragged = sessions[-1]
        scroll_positions = set()
        xid = GdkX11.X11Surface.get_xid(case.window.get_surface())

        def drain():
            while GLib.MainContext.default().pending():
                GLib.MainContext.default().iteration(False)

        def pointer(x, y):
            subprocess.run(["xdotool", "mousemove", "--window", str(xid), str(x), str(y)], check=True)
            drain()
            if getattr(case.host, "tab_drag_session_id", None) == dragged.id:
                scroll_positions.add(adjustment.get_value())

        valid, bounds = dragged.tab_label.compute_bounds(case.window)
        case.assertTrue(valid)
        x, y = int(bounds.get_x() + 20), int(bounds.get_y() + bounds.get_height() / 2)
        pointer(x, y)
        subprocess.run(["xdotool", "mousedown", "1"], check=True)
        try:
            pointer(x - 30, y)
            for _cycle in range(10):
                for pos in [*range(770, 20, -25), *range(20, 770, 25)]:
                    pointer(pos, y)
                    time.sleep(0.008)
                pointer(20, y)
                time.sleep(0.6)
                drain()
                pointer(500, 140)
                pointer(500, y)
            pointer(20, y)
        finally:
            subprocess.run(["xdotool", "mouseup", "1", "mousemove", "0", "0"], check=True)
            case.drain()
        case.assertTrue(scroll_positions, "GTK never started dragging the target tab")
        case.assertGreater(len(scroll_positions), 1, "The tab strip never scrolled during the drag")
        deadline = time.monotonic() + 2
        while case.host.tab_drag_session_id is not None and time.monotonic() < deadline:
            case.drain()
        case.assertIsNone(case.host.tab_drag_session_id)
        case.assertEqual(sorted(item.id for item in case.host.visible_sessions_in_tab_order()),
                         sorted(str(i) for i in range(12)))
    finally:
        case.doCleanups()
