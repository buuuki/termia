"""GTK regression for reordering live split pane widgets."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from termia.terminal_sessions import Gdk, Gtk, TerminalSessionsMixin
from termia.ui_state import SignalConnections


class SplitReorderTests(unittest.TestCase):
    def test_swap_between_nested_dividers_keeps_leaf_identity_and_positions(self):
        page = Gtk.Box()
        root = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        nested = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        page.append(root)
        root.set_end_child(nested)
        a, b, c = (self.make_pane(pane_id) for pane_id in ("a", "b", "c"))
        root.set_start_child(a.container)
        nested.set_start_child(b.container)
        nested.set_end_child(c.container)
        root.set_position(320)
        nested.set_position(210)

        panes = {id(pane.terminal): pane for pane in (a, b, c)}

        class Session(SimpleNamespace):
            pass

        session = Session(id="fixture", page=page, detached_window=None, active_terminal_ids=set(panes),
                          pane_for_terminal=lambda terminal: panes.get(id(terminal)))
        host = TerminalSessionsMixin()
        host.shutdown_in_progress = False
        host.session_registry = Mock()
        host.session_registry.get.return_value = session
        host.configure_pane_reorder(session, a)
        providers = [controller for controller in a.status_bar.observe_controllers()
                     if isinstance(controller, Gtk.DragSource)]
        self.assertEqual(len(providers), 1)
        session.active_panes = lambda: list(panes.values())
        provider = providers[0].emit("prepare", 1.0, 1.0)
        self.assertIsInstance(provider, Gdk.ContentProvider)

        with patch("termia.terminal_sessions.log_event") as log:
            self.assertTrue(host.swap_split_panes(session, a.terminal, b.terminal, method="keyboard"))
        fields = {
            "session_id": "fixture",
            "source_pane_id": "a",
            "target_pane_id": "b",
            "method": "keyboard",
        }
        self.assertEqual(log.call_args_list, [
            call("split.swap_started", **fields),
            call("split.swap_finished", **fields),
        ])
        self.assertIs(root.get_start_child(), b.container)
        self.assertIs(nested.get_start_child(), a.container)
        self.assertIs(nested.get_end_child(), c.container)
        self.assertEqual((root.get_position(), nested.get_position()), (320, 210))
        a.terminal.grab_focus.assert_called_once_with()
        b.retired = True
        self.assertFalse(host.swap_split_panes(session, a.terminal, b.terminal, method="drag"))
        self.assertIs(nested.get_start_child(), a.container)

    @staticmethod
    def make_pane(pane_id):
        label = Gtk.Label(label="Synthetic")
        status_bar = Gtk.Box()
        status_bar._termia_connection_dot = Gtk.Label(label="●")
        status_bar.append(status_bar._termia_connection_dot)
        status_bar.append(label)
        container = Gtk.Box()
        container.append(status_bar)
        return SimpleNamespace(id=pane_id, terminal=Mock(), container=container, status_label=label,
                               status_bar=status_bar, ui_signals=SignalConnections(), retired=False, minimized=False,
                               connected=True, disconnect_requested=False, child_process=None)
