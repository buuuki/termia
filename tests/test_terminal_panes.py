import os
import sys
import time
import unittest
from functools import partial
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import Mock, call, patch
from weakref import ref

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk

from termia.keybindings import DEFAULT_KEYBINDINGS
from termia.models import (
    LocalTerminalProfile,
    Server,
    StoreData,
    TerminalAppearance,
    TerminalSettings,
)
from termia.session_registry import SessionRegistry
from termia.tabs import (
    DESKTOP_DROP_MIME_TYPE,
    DETACHED_PANE_WINDOW_CLASS,
    TERMINAL_PANE_DND_MIME_TYPE,
    TabsMixin,
)
from termia.terminal_processes import TerminalProcess
from termia.terminal_sessions import MAX_TERMINAL_PANES, Gtk, TerminalSessionsMixin
from termia.ui_state import TerminalPane, TerminalSession


class FakeTerminal:
    def __init__(self) -> None:
        self.output = b""
        self.focused = False

    def feed(self, payload: bytes) -> None:
        self.output += payload

    def feed_child(self, payload: bytes) -> None:
        self.output += payload

    def grab_focus(self) -> None:
        self.focused = True


class FakeControl:
    def __init__(self) -> None:
        self.label = ""
        self.sensitive = False
        self.visible = False
        self.tooltip = ""
        self.icon = ""
        self.accessible_label = ""

    def set_icon_name(self, icon: str) -> None:
        self.icon = icon

    def set_tooltip_text(self, text: str) -> None:
        self.tooltip = text

    def update_property(self, properties, values) -> None:
        self.accessible_label = values[0]

    def set_label(self, label: str) -> None:
        self.label = label

    def set_error(self, label: str) -> None:
        self.label = label

    def set_warning(self, label: str) -> None:
        self.label = label

    def set_sensitive(self, sensitive: bool) -> None:
        self.sensitive = sensitive

    def set_visible(self, visible: bool) -> None:
        self.visible = visible

    def add_css_class(self, name: str) -> None:
        pass

    def remove_css_class(self, name: str) -> None:
        pass

    def get_visible(self) -> bool:
        return self.visible


class FakeWidget:
    def __init__(self, parent=None) -> None:
        self.parent = parent

    def get_parent(self):
        return self.parent


def make_pane(
    terminal,
    pane_id: str,
    *,
    server_id: str | None = None,
    process: TerminalProcess | None = None,
) -> TerminalPane:
    label = FakeControl()
    button = FakeControl()
    return TerminalPane(
        id=pane_id,
        terminal=terminal,
        container=object(),
        status_label=label,
        timer_label=label,
        disconnect_button=button,
        status_bar=FakeControl(),
        title=pane_id,
        started_at=1.0,
        server_id=server_id,
        child_pid=process.pid if process is not None else None,
        child_process=process,
    )


def make_session(root_terminal, root_pane: TerminalPane) -> TerminalSession:
    session = TerminalSession(
        id="tab",
        server_id=root_pane.server_id,
        title="Tab",
        terminal=root_terminal,
        page=object(),
        tab_label=object(),
        status_label=root_pane.status_label,
        timer_label=root_pane.timer_label,
        disconnect_button=root_pane.disconnect_button,
        status_bar=root_pane.status_bar,
        started_at=1.0,
    )
    session.panes[id(root_terminal)] = root_pane
    session.active_terminal_ids.add(id(root_terminal))
    return session


class TerminalPaneStateTests(unittest.TestCase):
    def setUp(self):
        # These fixtures exercise lifecycle behavior; rendering has its own tests.
        renderer = patch.object(TerminalSessionsMixin, "update_pane_status", autospec=True)
        self.status_updates = renderer.start()
        self.addCleanup(renderer.stop)

    def test_disconnect_keeps_failed_processes_managed_and_retries_only_them(self):
        root_process, split_process = (
            TerminalProcess(pid, pid, pid, str(pid)) for pid in (42, 43)
        )
        root = make_pane(Mock(), "root", process=root_process)
        split = make_pane(Mock(), "split", process=split_process)
        session = make_session(root.terminal, root)
        session.child_process = root_process
        session.panes[id(split.terminal)] = split
        session.split_processes[id(split.terminal)] = split_process
        session.split_child_pids[id(split.terminal)] = split_process.pid
        host = TerminalSessionsMixin()
        host.t = lambda key: key
        host.toast_label = Mock()
        host.session_observer = Mock()
        host.update_session_tab_title = Mock()
        host.store = SimpleNamespace(data=SimpleNamespace(app=SimpleNamespace(close_tab_on_disconnect=False)))
        host.terminate_terminal_process = Mock(side_effect=(False, True, False, True))

        self.assertFalse(host.disconnect_session(session))
        self.assertFalse(session.disconnect_requested)
        self.assertFalse(root.disconnect_requested)
        self.assertFalse(split.disconnect_requested)
        self.assertTrue(session.connected)
        self.assertFalse(host.disconnect_session(session))
        self.assertTrue(root.disconnect_requested)
        self.assertFalse(split.disconnect_requested)
        self.assertTrue(session.connected)
        self.assertIs(session.split_processes[id(split.terminal)], split_process)
        self.assertEqual(session.split_child_pids[id(split.terminal)], split_process.pid)
        host.toast_label.set_error.assert_called_with("sigterm_failed")
        host.session_observer.pane_finished.assert_not_called()

        self.assertTrue(host.disconnect_session(session))
        self.assertTrue(split.disconnect_requested)
        self.assertFalse(session.connected)
        self.assertFalse(session.split_processes)
        self.assertEqual(
            [call.args[0] for call in host.terminate_terminal_process.call_args_list],
            [root_process, root_process, split_process, split_process],
        )

    def test_mixed_panes_share_named_colors_and_preserve_retron_opacity(self):
        production = TerminalAppearance("prod", "Production", "#eeeeee", "#660011", font_size=10)
        host = TerminalSessionsMixin()
        host.resolved_terminal_font_family = lambda family: family
        host.store = SimpleNamespace(data=SimpleNamespace(
            terminal=TerminalSettings(),
            terminal_appearances=[production],
            servers=[Server("ssh", "Remote", "example.invalid", "user", terminal_appearance_id="prod")],
            local_terminals=[LocalTerminalProfile("local", "Shell", terminal_appearance_id="prod")],
        ))
        host.retron_runtime = SimpleNamespace(terminal_background=lambda: {
            "background_color": "#182231", "background_opacity": 0.4,
        })
        ssh = make_pane(Mock(), "remote", server_id="ssh")
        local = make_pane(Mock(), "shell")
        local.local_profile_id = "local"
        default = make_pane(Mock(), "default")
        session = make_session(ssh.terminal, ssh)
        session.panes.update({id(pane.terminal): pane for pane in (local, default)})
        host.session_registry = SimpleNamespace(sessions=lambda: [session])

        host.refresh_pane_appearances()
        for pane, expected in ((ssh, "#660011"), (local, "#660011"), (default, "#182231")):
            color = Gdk.RGBA()
            color.parse(expected)
            applied = pane.terminal.set_color_background.call_args.args[0]
            self.assertAlmostEqual(applied.red, color.red)
            self.assertAlmostEqual(applied.green, color.green)
            self.assertAlmostEqual(applied.blue, color.blue)
            self.assertAlmostEqual(applied.alpha, 0.4)
            pane.terminal.set_colors.assert_not_called()
        self.assertIn("10", ssh.terminal.set_font.call_args.args[0].to_string())
        self.assertIn("10", local.terminal.set_font.call_args.args[0].to_string())
        default.terminal.set_font.assert_not_called()
        host.store.data.local_terminals[0].terminal_appearance_id = None
        ssh.terminal.set_color_background.reset_mock()
        host.refresh_pane_appearances(local_profile_id="local")
        ssh.terminal.set_color_background.assert_not_called()
        applied = local.terminal.set_color_background.call_args.args[0]
        self.assertAlmostEqual(applied.red, 0x18 / 255)
        self.assertIn("13", local.terminal.set_font.call_args.args[0].to_string())

    def test_local_bash_prompt_merges_each_setting_with_the_current_default(self):
        appearance = TerminalAppearance("prod", "Production", prompt_datetime="time", prompt_color="#123456")
        host = TerminalSessionsMixin()
        settings = TerminalSettings(prompt_template=r"Default \$ ")
        host.store = SimpleNamespace(data=StoreData(terminal=settings, terminal_appearances=[appearance]))
        local = LocalTerminalProfile("local", "Shell", shell="/bin/bash", terminal_appearance_id=appearance.id)
        with patch("termia.terminal_sessions.build_local_prompt_shell_command") as build_prompt:
            host.build_local_terminal_command(local)
            resolved = build_prompt.call_args.args[0]
            self.assertEqual(resolved.prompt_template, r"[\A] Default \$ ")
            self.assertEqual(resolved.prompt_color, "#123456")
            self.assertEqual(settings.prompt_template, r"Default \$ ")
            settings.prompt_template = r"Updated \$ "
            host.build_local_terminal_command(local)
            self.assertEqual(build_prompt.call_args.args[0].prompt_template, r"[\A] Updated \$ ")
            self.assertEqual(build_prompt.call_count, 2)

    def test_font_shortcuts_follow_the_focused_panes_size_source(self):
        shared = TerminalAppearance("shared", "Shared", font_size=20)
        host = TerminalSessionsMixin()
        host.store = SimpleNamespace(
            data=StoreData(terminal=TerminalSettings(font_size=13), terminal_appearances=[shared]),
            update_terminal_settings=Mock(),
        )
        host.resolved_terminal_font_family = lambda family: family
        host.ensure_writable = Mock(return_value=True)
        host.apply_terminal_settings_to_open_tabs = Mock()
        host.toast_label = FakeControl()
        host.t = lambda key: "Size {size}"
        first = make_pane(Mock(), "first")
        second = make_pane(Mock(), "second")
        first.appearance_profile_id = second.appearance_profile_id = shared.id
        session = make_session(first.terminal, first)
        session.panes[id(second.terminal)] = second

        def press(pane, key):
            self.assertTrue(host.on_terminal_key_pressed(
                None, key, 0, Gdk.ModifierType.CONTROL_MASK, session, pane.terminal,
            ))

        press(second, Gdk.KEY_plus)
        self.assertEqual(second.appearance_override.font_size, 21)
        self.assertEqual(host.toast_label.label, "Size 21")
        press(second, Gdk.KEY_minus)
        self.assertEqual(host.pane_visual_appearance(second).font_size, 20)
        self.assertIs(host.pane_visual_appearance(first), shared)
        first.terminal.set_font.assert_not_called()
        host.store.update_terminal_settings.assert_not_called()
        host.apply_terminal_settings_to_open_tabs.assert_not_called()

        host.set_pane_appearance(first, {}, profile_id="")
        press(first, Gdk.KEY_plus)
        self.assertEqual(host.store.update_terminal_settings.call_args.kwargs["font_size"], 14)
        host.apply_terminal_settings_to_open_tabs.assert_called_once_with()
        self.assertEqual(host.toast_label.label, "Size 14")

    def test_temporary_appearance_updates_only_one_pane_using_a_shared_profile(self):
        shared = TerminalAppearance("shared", "Shared", foreground="#faeedd", font_size=13)
        alternate = TerminalAppearance("alternate", "Alternate", background="#221111", font_size=21)
        profile = LocalTerminalProfile("local", "Local", terminal_appearance_id=shared.id)
        host = TerminalSessionsMixin()
        host.resolved_terminal_font_family = lambda family: family
        host.store = SimpleNamespace(data=StoreData(
            terminal_appearances=[shared, alternate], local_terminals=[profile],
        ))
        first = make_pane(Mock(), "first")
        second = make_pane(Mock(), "second")
        first.local_profile_id = second.local_profile_id = profile.id

        host.set_pane_appearance(first, {"font_size": 19})

        self.assertIn("19", first.terminal.set_font.call_args.args[0].to_string())
        second.terminal.set_font.assert_not_called()
        self.assertIs(host.terminal_appearance_for_pane(first), shared)
        self.assertEqual(host.pane_visual_appearance(first).foreground, shared.foreground)
        self.assertEqual(host.pane_visual_appearance(second).font_size, 13)
        host.set_pane_appearance(first, {}, profile_id=alternate.id)
        self.assertIs(host.pane_visual_appearance(first), alternate)
        self.assertIsNone(first.appearance_override)
        self.assertIs(host.pane_visual_appearance(second), shared)
        self.assertEqual(profile.terminal_appearance_id, shared.id)

        host.set_pane_appearance(first, {}, profile_id="")
        self.assertIsNone(host.pane_visual_appearance(first))
        self.assertFalse(first.has_appearance_font)
        self.assertEqual(host.store.data.terminal_appearances, [shared, alternate])
        first.retire()
        self.assertIsNone(first.appearance_profile_id)
        self.assertIsNone(first.appearance_override)

    def test_startup_command_checks_process_identity_and_is_cancelled_on_retirement(self):
        terminal = FakeTerminal()
        first = TerminalProcess(42, 42, 42, "synthetic")
        pane = make_pane(terminal, "root", process=first)
        host = TerminalSessionsMixin()
        with (
            patch("termia.terminal_sessions.GLib.timeout_add", side_effect=[91, 92]) as timeout_add,
            patch("termia.ui_state.GLib.source_remove") as source_remove,
        ):
            host.schedule_initial_local_command(pane, "discarded")
            pane.child_process = TerminalProcess(42, 42, 42, "synthetic")
            timeout_add.call_args.args[1]()
            self.assertEqual(terminal.output, b"")
            self.assertIsNone(pane.initial_local_command_source_id)

            host.schedule_initial_local_command(pane, "also discarded")
            pending = timeout_add.call_args.args[1]
            pane.retire()
            source_remove.assert_called_once_with(92)
            pending()
            self.assertEqual(terminal.output, b"")
            self.assertIsNone(pane.initial_local_command_source_id)

    def test_manual_disconnect_waits_for_exit_then_reopens_local_or_ssh(self):
        for server_id in (None, "server-a"):
            with self.subTest(server_id=server_id):
                terminal = FakeTerminal()
                process = TerminalProcess(42, 42, 42, "synthetic")
                pane = make_pane(terminal, "root", server_id=server_id, process=process)
                session = make_session(terminal, pane)
                host = TerminalSessionsMixin()
                host.store = SimpleNamespace(data=SimpleNamespace(app=SimpleNamespace(
                    close_tab_on_disconnect=False, confirm_disconnect=False,
                )), record_history_end=Mock())
                host.t = lambda key: key
                host.toast_label = Mock()
                host.session_observer = Mock()
                host.terminate_terminal_process = Mock(return_value=True)
                host.remove_terminal_pane_if_split = Mock()
                host.reconnect_session = Mock()
                host.retry_local_terminal_session = Mock()
                host.on_request_disconnect_pane(None, session, terminal)
                host.terminate_terminal_process.assert_called_once_with(process)
                host.reconnect_session.assert_not_called()
                host.retry_local_terminal_session.assert_not_called()
                self.assertFalse(pane.disconnect_button.sensitive)
                with patch("termia.terminal_sessions.snapshot_terminal_process", return_value=process), \
                     patch("termia.terminal_sessions.terminal_process_is_active", return_value=False):
                    if server_id is None:
                        host.on_process_terminal_exited(terminal, 0, session)
                    else:
                        host.on_terminal_exited(terminal, 0, "Example", session)
                expected = "connect" if server_id else "open_local_terminal"
                self.assertEqual(pane.disconnect_button.tooltip, expected)
                self.assertEqual(pane.disconnect_button.icon, "view-refresh-symbolic")
                self.assertTrue(pane.disconnect_button.visible)
                self.assertTrue(pane.disconnect_button.sensitive)
                self.assertIsNone(pane.child_process)
                host.on_request_disconnect_pane(None, session, terminal)
                retry = host.reconnect_session if server_id else host.retry_local_terminal_session
                retry.assert_called_once_with(session)
                self.assertTrue(session.pending_reconnect)
                self.assertTrue(terminal.focused)
                host.remove_terminal_pane_if_split.assert_not_called()

    def test_manual_disconnect_respects_automatic_tab_closure(self):
        terminal = FakeTerminal()
        pane = make_pane(terminal, "root", process=TerminalProcess(42, 42, 42, "synthetic"))
        session = make_session(terminal, pane)
        host = TerminalSessionsMixin()
        host.store = SimpleNamespace(data=SimpleNamespace(app=SimpleNamespace(close_tab_on_disconnect=True)))
        host.t = lambda key: key
        host.toast_label = Mock()
        host.terminate_terminal_process = Mock(return_value=True)
        host.close_tab = Mock()
        host.disconnect_pane(session, terminal)
        host.close_tab.assert_called_once_with(session.id, session.page, disconnect=False)

    def test_last_remaining_split_can_reopen_without_removal(self):
        terminal = FakeTerminal()
        pane = make_pane(terminal, "remaining")
        pane.disconnect_requested = True
        session = make_session(object(), pane)
        session.panes = {id(terminal): pane}
        session.active_terminal_ids = {id(terminal)}
        session.split_terminals = [terminal]
        host = TerminalSessionsMixin()
        host.store = SimpleNamespace(data=SimpleNamespace(app=SimpleNamespace(
            close_tab_on_disconnect=False,
        )), record_history_end=Mock())
        host.t = lambda key: key
        host.session_observer = Mock()
        host.retry_split_pane = Mock()
        host.close_tab = Mock()
        with patch("termia.terminal_sessions.GLib.idle_add") as idle:
            host.on_split_terminal_exited(terminal, 0, session)
            idle.assert_not_called()
        self.assertEqual(pane.disconnect_button.tooltip, "open_local_terminal")
        self.assertIn(terminal, session.split_terminals)
        host.on_request_disconnect_pane(None, session, terminal)
        host.retry_split_pane.assert_called_once_with(session, terminal)
        host.close_tab.assert_not_called()

    def test_last_split_exit_does_not_access_removed_root(self):
        for server_id in (None, "server-a"):
            with self.subTest(server_id=server_id):
                root_terminal, terminal = FakeTerminal(), FakeTerminal()
                root = make_pane(root_terminal, "removed-root")
                pane = make_pane(terminal, "remaining", server_id=server_id)
                session = make_session(root_terminal, root)
                session.panes = {id(terminal): pane}
                session.active_terminal_ids = {id(terminal)}
                session.split_terminals = [terminal]
                root.disconnect_button = Mock()
                session.disconnect_button = root.disconnect_button
                host = TerminalSessionsMixin()
                host.store = SimpleNamespace(data=SimpleNamespace(app=SimpleNamespace(
                    close_tab_on_disconnect=False, close_tab_on_ssh_exit=False,
                )), record_history_end=Mock())
                host.t = lambda key: key
                host.session_observer = Mock()
                host.update_session_tab_title = Mock()
                host.close_tab = Mock()
                self.status_updates.reset_mock()
                with patch("termia.terminal_sessions.GLib.idle_add") as idle:
                    host.on_split_terminal_exited(terminal, 0, session)
                    idle.assert_called_once_with(host.remove_split_terminal_pane, terminal, session)
                root.disconnect_button.set_sensitive.assert_not_called()
                self.status_updates.assert_called_once_with(host, pane, "session_closed_status")
                self.assertFalse(pane.connected)
                self.assertFalse(session.connected)
                self.assertFalse(session.active_terminal_ids)
                host.close_tab.assert_not_called()

    def test_invalid_ssh_endpoint_is_rejected_before_host_key_lookup(self):
        for split in (False, True):
            with self.subTest(split=split):
                terminal = FakeTerminal()
                pane = make_pane(terminal, "root", server_id="server-a")
                session = make_session(terminal, pane)
                host = TerminalSessionsMixin()
                host.t = lambda key: key
                host.store = SimpleNamespace(record_history_start=Mock())
                host.toast_label = Mock()
                host.update_session_tab_title = Mock()
                server = Server("server-a", "Synthetic", "-alias", "test", password="synthetic")
                with patch("termia.terminal_sessions.GLib.find_program_in_path") as find_program, \
                     patch("termia.terminal_sessions.inspect_known_host_async") as lookup:
                    if split:
                        host.start_ssh_split_terminal(session, terminal, server, announce=False)
                    else:
                        host.start_ssh_session(server, session)
                find_program.assert_not_called()
                lookup.assert_not_called()
                host.store.record_history_start.assert_not_called()
                host.toast_label.set_error.assert_called_once_with("ssh_invalid_endpoint")
                self.assertFalse(session.connected)
                self.assertTrue(pane.pending_reconnect)

    def test_old_host_lookup_cannot_complete_a_reopened_attempt(self):
        for split in (False, True):
            with self.subTest(split=split):
                terminal = FakeTerminal()
                pane = make_pane(terminal, "root", server_id="server-a")
                session = make_session(terminal, pane)
                host = TerminalSessionsMixin()
                host.t = lambda key: key
                host.store = SimpleNamespace(record_history_start=Mock())
                host.finish_start_ssh_session = Mock()
                host.finish_start_ssh_split_terminal = Mock()
                server = Server("server-a", "Synthetic", "example.test", "test", password="synthetic")
                with patch("termia.terminal_sessions.GLib.find_program_in_path", return_value="ssh"), \
                     patch("termia.terminal_sessions.inspect_known_host_async") as lookup:
                    start = partial(host.start_ssh_split_terminal, session, terminal, server, announce=False) \
                        if split else partial(host.start_ssh_session, server, session)
                    start()
                    old_callback = lookup.call_args.args[2]
                    host.reset_pane_connection_attempt(pane)
                    start()
                    new_callback = lookup.call_args.args[2]
                    old_callback(True)
                    host.finish_start_ssh_session.assert_not_called()
                    host.finish_start_ssh_split_terminal.assert_not_called()
                    new_callback(True)
                    finish = host.finish_start_ssh_split_terminal if split else host.finish_start_ssh_session
                    finish.assert_called_once()

    def test_pending_host_lookup_keeps_the_original_ssh_attempt_after_profile_edit(self):
        for split in (False, True):
            with self.subTest(split=split):
                terminal = FakeTerminal()
                pane = make_pane(terminal, "root", server_id="server-a")
                session = make_session(terminal, pane)
                host = TerminalSessionsMixin()
                host.t = lambda key: key
                host.store = SimpleNamespace(record_history_start=Mock())
                host.finish_start_ssh_session = Mock()
                host.finish_start_ssh_split_terminal = Mock()
                server = Server("server-a", "Synthetic", "before.example.test", "first", password="old-fixture")
                with patch("termia.terminal_sessions.GLib.find_program_in_path", return_value="ssh"), \
                     patch("termia.terminal_sessions.inspect_known_host_async") as lookup:
                    if split:
                        host.start_ssh_split_terminal(session, terminal, server, announce=False)
                    else:
                        host.start_ssh_session(server, session)
                    checked_host, checked_port, callback = lookup.call_args.args
                    server.host = "after.example.test"
                    server.port = 2222
                    server.user = "second"
                    server.password = "new-fixture"
                    callback(True)
                if split:
                    launched_server = host.finish_start_ssh_split_terminal.call_args.args[2]
                else:
                    launched_server = host.finish_start_ssh_session.call_args.args[0]
                self.assertEqual((checked_host, checked_port), (launched_server.host, launched_server.port))
                self.assertEqual((launched_server.user, launched_server.password), ("first", "old-fixture"))

    def test_split_focus_key_is_consumed_only_when_focus_moves(self):
        terminal = FakeTerminal()
        session = make_session(terminal, make_pane(terminal, "root"))
        host = TerminalSessionsMixin()
        host.store = SimpleNamespace(data=SimpleNamespace(app=SimpleNamespace(
            keybindings=DEFAULT_KEYBINDINGS.copy(), send_password_shortcut=False,
        )))
        host.terminal_shortcut_handler = Mock(return_value=False)
        host.move_split_pane_focus = Mock()
        for direction, key in (("left", Gdk.KEY_Left), ("right", Gdk.KEY_Right),
                               ("up", Gdk.KEY_Up), ("down", Gdk.KEY_Down)):
            for moved in (False, True):
                with self.subTest(direction=direction, moved=moved):
                    host.move_split_pane_focus.return_value = moved
                    handled = host.on_terminal_key_pressed(
                        None, key, 0, Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK,
                        session, terminal,
                    )
                    self.assertEqual(handled, moved)
                    host.move_split_pane_focus.assert_called_with(session, terminal, direction)
            host.move_split_pane_focus.reset_mock()
            self.assertFalse(host.on_terminal_key_pressed(
                None, key, 0, Gdk.ModifierType.CONTROL_MASK, session, terminal,
            ))
            host.move_split_pane_focus.assert_not_called()
        host.store.data.app.keybindings["focus_split_left"] = "Alt+Left"
        host.move_split_pane_focus.return_value = False
        self.assertFalse(host.on_terminal_key_pressed(
            None, Gdk.KEY_Left, 0, Gdk.ModifierType.ALT_MASK, session, terminal,
        ))
        host.move_split_pane_focus.assert_called_with(session, terminal, "left")
        host.store.data.app.keybindings["focus_split_left"] = ""
        host.move_split_pane_focus.reset_mock()
        self.assertFalse(host.on_terminal_key_pressed(
            None, Gdk.KEY_Left, 0, Gdk.ModifierType.ALT_MASK, session, terminal,
        ))
        host.move_split_pane_focus.assert_not_called()

    def test_split_focus_with_no_neighbor_does_not_take_focus(self):
        terminal = FakeTerminal()
        root = make_pane(terminal, "root")
        root.container = Mock()
        root.container.compute_bounds.return_value = (False, None)
        session = make_session(terminal, root)
        self.assertFalse(TerminalSessionsMixin().move_split_pane_focus(session, terminal, "right"))
        self.assertFalse(terminal.focused)

    def test_root_ssh_reconnect_preserves_siblings_and_accounts_each_attempt(self):
        terminal, sibling_terminal = Mock(), FakeTerminal()
        server = Server(id="server-a", name="A", host="example.test", user="test")
        root = make_pane(terminal, "root", server_id=server.id)
        sibling_process = TerminalProcess(30, 30, 30, "synthetic-sibling")
        sibling = make_pane(sibling_terminal, "sibling", process=sibling_process)
        session = make_session(terminal, root)
        session.panes[id(sibling_terminal)] = sibling
        session.split_terminals.append(sibling_terminal)
        session.split_processes[id(sibling_terminal)] = sibling_process
        session.active_terminal_ids.add(id(sibling_terminal))
        session.detached_window = object()
        page, detached = session.page, session.detached_window
        host = TerminalSessionsMixin()
        host.session_registry = {session.id: session}
        host.store = SimpleNamespace(
            data=SimpleNamespace(servers=[server], terminal=SimpleNamespace(ls_colors="")),
            record_history_start=Mock(), record_history_end=Mock(),
        )
        host.session_observer = Mock()
        host.t = lambda key: key
        host.toast_label = Mock()
        host.update_session_tab_title = Mock()
        host.close_tab = Mock()
        host.open_terminal_tab = Mock()
        ticks = []

        def schedule(_interval, callback, *args):
            ticks.append((callback, args))
            return len(ticks)

        with patch("termia.terminal_sessions.GLib.find_program_in_path", return_value="ssh"), \
             patch("termia.terminal_sessions.spawn_terminal_process",
                   return_value=TerminalProcess(42, 42, 42, "synthetic-root")), \
             patch("termia.terminal_sessions.build_terminal_environment", return_value=[]), \
             patch("termia.terminal_sessions.terminal_process_is_active", return_value=False), \
             patch("termia.terminal_sessions.GLib.timeout_add_seconds", side_effect=schedule):
            for attempt in range(3):
                session.pending_reconnect = root.pending_reconnect = True
                session.history_start_recorded = session.history_end_recorded = True
                host.reconnect_session(session)
                self.assertFalse(session.history_start_recorded)
                self.assertFalse(session.history_end_recorded)
                self.assertIs(root.child_process, session.child_process)
                self.assertEqual(root.ssh_endpoint, (server.host, server.user, server.port))
                self.assertIn(id(terminal), session.active_terminal_ids)
                self.assertEqual(terminal.connect.call_count, attempt + 1)
                if attempt:
                    callback, args = ticks[-2]
                    self.assertFalse(callback(*args))
                terminal.connect.assert_called_with(
                    "child-exited", host.on_terminal_exited, server.name, session,
                )
                host.on_terminal_exited(terminal, 255 << 8, server.name, session)
                self.assertIsNone(root.ssh_endpoint)
                self.assertTrue(root.pending_reconnect)
                self.assertFalse(root.connected)
                self.assertTrue(session.connected)
                self.assertNotIn(id(terminal), session.active_terminal_ids)
                self.assertIs(session.split_processes[id(sibling_terminal)], sibling_process)
                self.assertIn(id(sibling_terminal), session.active_terminal_ids)
                self.assertIs(session.page, page)
                self.assertIs(session.detached_window, detached)
        host.store.data.app = SimpleNamespace(confirm_disconnect=True)
        host.tab_lifecycle_actions = Mock()
        TabsMixin.request_close_tab(host, session.id, page)
        host.tab_lifecycle_actions.confirm_session_action.assert_called_once()
        host.close_tab.assert_not_called()
        host.open_terminal_tab.assert_not_called()
        self.assertEqual(host.store.record_history_start.call_count, 3)
        self.assertEqual(host.store.record_history_end.call_count, 3)
        self.assertEqual(host.session_observer.pane_finished.call_count, 3)
        self.assertEqual(terminal.disconnect.call_count, 2)

        host.mark_pane_for_reconnect(session, sibling, "failed")
        self.assertFalse(session.connected)
        TabsMixin.request_close_tab(host, session.id, page)
        host.close_tab.assert_called_once_with(session.id, page, disconnect=False)

    def test_root_local_retry_keeps_layout_and_uses_root_process_ownership(self):
        terminal, sibling_terminal = Mock(), FakeTerminal()
        root = make_pane(terminal, "root")
        sibling = make_pane(sibling_terminal, "sibling")
        session = make_session(terminal, root)
        session.panes[id(sibling_terminal)] = sibling
        session.pending_reconnect = root.pending_reconnect = True
        session.active_terminal_ids.add(id(sibling_terminal))
        page = session.page
        host = TerminalSessionsMixin()
        host.store = SimpleNamespace(
            data=SimpleNamespace(local_terminals=[], terminal=SimpleNamespace(ls_colors="")),
            record_history_start=Mock(),
        )
        host.t = lambda key: key
        host.local_terminal_session_title = Mock(return_value="Local")
        host.build_local_terminal_command = Mock(return_value=["synthetic-shell"])
        host.local_terminal_working_directory = Mock(return_value="/tmp")
        host.close_tab = Mock()
        process = TerminalProcess(42, 42, 42, "synthetic-root")
        host.update_session_tab_title = Mock()
        with patch("termia.terminal_sessions.spawn_terminal_process", return_value=process), \
             patch("termia.terminal_sessions.build_terminal_environment", return_value=[]), \
             patch("termia.terminal_sessions.GLib.timeout_add_seconds"):
            host.retry_local_terminal_session(session)
        self.assertIs(session.child_process, process)
        self.assertIs(root.child_process, process)
        self.assertNotIn(id(terminal), session.split_processes)
        self.assertIs(session.page, page)
        self.assertIs(session.panes[id(sibling_terminal)], sibling)
        self.assertFalse(root.pending_reconnect)
        host.store.record_history_start.assert_called_once_with(root, "local")
        host.close_tab.assert_not_called()

    @unittest.skipUnless(os.environ.get("DISPLAY"), "GTK display unavailable")
    def test_native_root_reconnect_preserves_split_widgets_and_live_sibling(self):
        from gi.repository import GLib, Gtk, Vte

        from termia.terminal_processes import (
            spawn_terminal_process,
            terminal_process_is_active,
        )

        terminal, sibling_terminal = Vte.Terminal(), Vte.Terminal()
        root, sibling = make_pane(terminal, "root", server_id="server-a"), make_pane(sibling_terminal, "sibling")
        session = make_session(terminal, root)
        session.panes[id(sibling_terminal)] = sibling
        session.active_terminal_ids.add(id(sibling_terminal))
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        nested = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        nested.set_start_child(terminal)
        nested.set_end_child(Vte.Terminal())
        paned.set_start_child(nested)
        paned.set_end_child(sibling_terminal)
        window = Gtk.Window()
        window.set_default_size(800, 400)
        window.set_child(paned)
        window.present()
        session.page, session.detached_window = paned, window
        server = Server(id="server-a", name="A", host="example.test", user="test")
        host = TerminalSessionsMixin()
        host.session_registry = {session.id: session}
        host.store = SimpleNamespace(
            data=SimpleNamespace(servers=[server], terminal=SimpleNamespace(ls_colors="")),
            record_history_start=Mock(), record_history_end=Mock(),
        )
        host.session_observer, host.toast_label = Mock(), Mock()
        host.t = lambda key: key
        host.update_session_tab_title = Mock()
        sibling_process = spawn_terminal_process(
            sibling_terminal, "/tmp", [sys.executable, "-c", "import time; time.sleep(30)"], [],
        )
        sibling.child_process = sibling_process
        session.split_processes[id(sibling_terminal)] = sibling_process
        command = [sys.executable, "-c", "import time; time.sleep(0.1); raise SystemExit(255)"]
        try:
            with patch("termia.terminal_sessions.GLib.find_program_in_path", return_value=sys.executable), \
                 patch("termia.terminal_sessions.build_ssh_command", return_value=command):
                for attempt in range(3):
                    session.pending_reconnect = root.pending_reconnect = True
                    paned.set_position(300)
                    nested.set_position(150)
                    host.reconnect_session(session)
                    deadline = time.monotonic() + 3
                    while host.store.record_history_end.call_count <= attempt and time.monotonic() < deadline:
                        GLib.MainContext.default().iteration(False)
                        time.sleep(0.005)
                    self.assertEqual(host.store.record_history_end.call_count, attempt + 1)
                    self.assertEqual(host.session_observer.pane_finished.call_count, attempt + 1)
                    self.assertTrue(terminal_process_is_active(sibling_process))
                    self.assertIs(paned.get_start_child(), nested)
                    self.assertIs(nested.get_start_child(), terminal)
                    self.assertIs(paned.get_end_child(), sibling_terminal)
                    self.assertEqual(paned.get_position(), 300)
                    self.assertEqual(nested.get_position(), 150)
                    self.assertIs(session.detached_window, window)
        finally:
            if root.child_process is not None:
                host.terminate_terminal_process(root.child_process, force=True)
            host.terminate_terminal_process(sibling_process, force=True)
            window.destroy()

    def test_split_dialog_revalidates_its_target_before_creating_a_pane(self):
        for state in ("closed", "replaced", "retired", "removed", "shutdown", "closing", "retained", "valid"):
            with self.subTest(state=state):
                terminal = FakeTerminal()
                root = make_pane(terminal, "root")
                session = make_session(terminal, root)
                host = TerminalSessionsMixin()
                host.session_registry = {session.id: session}
                host.shutdown_in_progress = state == "shutdown"
                if state == "closed":
                    host.session_registry.clear()
                elif state == "replaced":
                    host.session_registry[session.id] = object()
                elif state == "retired":
                    root.retired = True
                elif state == "removed":
                    session.panes.clear()
                elif state in ("closing", "retained"):
                    root.disconnect_requested = True
                    if state == "retained":
                        root.connected = session.connected = False
                        session.active_terminal_ids.clear()
                profile = LocalTerminalProfile("shell", "Shell")
                host.store = SimpleNamespace(data=StoreData(local_terminals=[profile]))
                host.selected_split_connection_id = Mock(return_value="local:shell")
                host.split_terminal_pane = Mock()
                host.start_local_split_terminal = Mock()
                dialog = Mock()
                with patch("termia.terminal_sessions.choice_id", return_value="right"):
                    host.on_split_connection_dialog_response(
                        dialog, Gtk.ResponseType.OK, session, terminal, Mock(), Mock(), {},
                    )
                dialog.destroy.assert_called_once()
                if state in ("valid", "retained"):
                    host.start_local_split_terminal.assert_called_once_with(
                        session, host.split_terminal_pane.return_value, terminal, profile=profile,
                    )
                else:
                    host.split_terminal_pane.assert_not_called()
                    host.start_local_split_terminal.assert_not_called()

    def test_saved_password_only_reaches_sshpass_for_known_hosts(self):
        for split in (False, True):
            for known in (False, True):
                with self.subTest(split=split, known=known):
                    server = Server("ssh", "SSH", "example.invalid", "synthetic", password="synthetic-secret")
                    terminal = Mock()
                    session = make_session(terminal, make_pane(terminal, "root", server_id=server.id))
                    if split:
                        terminal = Mock()
                        session.panes[id(terminal)] = make_pane(terminal, "split", server_id=server.id)
                    host = TerminalSessionsMixin()
                    host.store = SimpleNamespace(data=StoreData())
                    host.session_registry = {session.id: session}
                    host.t = lambda key: key
                    host.toast_label = Mock()
                    host.start_terminal_timer = Mock()
                    host.session_observer = Mock()
                    host.apply_split_layout = Mock()
                    with (
                        patch.dict(os.environ, {}, clear=True),
                        patch("termia.terminal_sessions.GLib.find_program_in_path", return_value="sshpass"),
                        patch("termia.terminal_sessions.spawn_terminal_process") as spawn,
                    ):
                        spawn.return_value = TerminalProcess(42, 42, 42, "synthetic")
                        if split:
                            host.finish_start_ssh_split_terminal(session, terminal, server, False, "ssh", known)
                        else:
                            host.finish_start_ssh_session(server, session, "none", "ssh", known)
                    command, environment = spawn.call_args.args[2:]
                    self.assertEqual(command[0], "sshpass" if known else "ssh")
                    self.assertNotIn(server.password, repr((command, environment)))
                    self.assertEqual(spawn.call_args.kwargs["ssh_password"], server.password if known else "")

    def test_failed_local_root_can_close_without_stopping_sibling(self):
        terminal, sibling = FakeTerminal(), FakeTerminal()
        root = make_pane(terminal, "root")
        session = make_session(terminal, root)
        session.panes[id(sibling)] = make_pane(sibling, "sibling")
        session.active_terminal_ids.add(id(sibling))
        host = TerminalSessionsMixin()
        host.store = Mock()
        host.t = lambda key: key
        host.session_observer = Mock()
        host.toast_label = Mock()
        host.discard_unstarted_split_pane = Mock()
        host.close_tab = Mock()
        host.on_process_terminal_exited(terminal, 1 << 8, session)
        self.assertTrue(root.pending_reconnect)
        self.assertTrue(root.disconnect_button.sensitive)
        host.on_request_disconnect_pane(None, session, terminal)
        host.discard_unstarted_split_pane.assert_called_once_with(session, terminal)
        host.close_tab.assert_not_called()
        self.assertEqual(session.active_terminal_ids, {id(sibling)})

    def test_closed_session_during_host_inspection_does_not_spawn_on_completion(self):
        terminal = Mock()
        root = make_pane(terminal, "root", server_id="server-a")
        session = make_session(terminal, root)
        host = TerminalSessionsMixin()
        host.session_registry = {}
        server = Server(id="server-a", name="A", host="example.test", user="test")
        with patch("termia.terminal_sessions.spawn_terminal_process") as spawn:
            host.finish_start_ssh_session(server, session, "none", "ssh", True)
        spawn.assert_not_called()

    def test_disconnect_during_startup_preserves_live_or_pending_sibling(self):
        for pending in (False, True):
            with self.subTest(pending=pending):
                terminal, sibling_terminal = FakeTerminal(), FakeTerminal()
                root, sibling = make_pane(terminal, "root"), make_pane(sibling_terminal, "sibling")
                session = make_session(terminal, root)
                session.panes[id(sibling_terminal)] = sibling
                sibling.pending_reconnect = pending
                sibling.connected = not pending
                if not pending:
                    session.active_terminal_ids.add(id(sibling_terminal))
                host = TerminalSessionsMixin()
                host.t = lambda key: key
                host.toast_label = Mock()
                host.store = SimpleNamespace(
                    data=SimpleNamespace(app=SimpleNamespace(close_tab_on_disconnect=True)),
                    record_history_end=Mock(),
                )
                host.remove_terminal_pane_if_split = Mock()
                host.close_tab = Mock()
                host.disconnect_pane(session, terminal)
                host.close_tab.assert_not_called()
                self.assertIs(session.panes[id(sibling_terminal)], sibling)
                self.assertTrue(root.disconnect_requested)

    def test_old_pane_timer_cannot_update_a_reconnected_or_retired_pane(self):
        terminal = FakeTerminal()
        root_terminal = FakeTerminal()
        root, pane = make_pane(root_terminal, "root"), make_pane(terminal, "split")
        session = make_session(root_terminal, root)
        session.panes[id(terminal)] = pane
        host = TerminalSessionsMixin()
        host.t = lambda key: key
        with patch("termia.terminal_sessions.GLib.timeout_add_seconds") as schedule:
            host.start_terminal_timer(session, terminal)
            old_args = schedule.call_args.args[2:]
            host.reset_pane_connection_attempt(pane)
            pane.connected = True
            host.start_terminal_timer(session, terminal)
            new_args = schedule.call_args.args[2:]
        self.assertFalse(host.update_terminal_timer(*old_args))
        self.assertEqual(pane.timer_label.label, "")
        self.assertTrue(host.update_terminal_timer(*new_args))
        self.assertNotEqual(pane.timer_label.label, "")
        pane.retire()
        self.assertFalse(host.update_terminal_timer(*new_args))

    def test_retirement_releases_ui_but_preserves_live_child_exit_and_foreign_handlers(self):
        from gi.repository import GObject

        class Emitter(GObject.Object):
            __gsignals__: ClassVar[dict[str, tuple]] = {
                'changed': (GObject.SignalFlags.RUN_LAST, None, ()),
                'child-exited': (GObject.SignalFlags.RUN_LAST, None, (int,)),
            }

        terminal = Emitter()
        pane = make_pane(terminal, 'retired', process=TerminalProcess(42, 42, 42, 'synthetic'))
        ui, external, exited = Mock(), Mock(), Mock()
        pane.ui_signals.connect(terminal, 'changed', ui)
        terminal.connect('changed', external)
        pane.exit_handler_id = terminal.connect('child-exited', exited)
        pane.retire()
        terminal.emit('changed')
        terminal.emit('child-exited', 0)
        ui.assert_not_called()
        external.assert_called_once()
        exited.assert_called_once()
        pane.child_process = None
        pane.retire()
        terminal.emit('child-exited', 0)
        exited.assert_called_once()
        self.assertIsNone(pane.exit_handler_id)

    @unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                         "GTK display unavailable")
    def test_real_vte_split_retries_process_each_child_exit_once(self):
        from gi.repository import GLib, Gtk, Vte

        # Exercise the SSH start/exit path with a local synthetic child; no
        # SSH host, credentials or real network connection is involved.
        def exercise_case(kind):
            with self.subTest(kind=kind):
                terminal, root_terminal = Vte.Terminal(), FakeTerminal()
                window = Gtk.Window()
                window.set_child(terminal)
                window.present()
                root = make_pane(root_terminal, "root")
                pane = make_pane(terminal, "retry-pane")
                session = make_session(root_terminal, root)
                session.panes[id(terminal)] = pane
                session.split_terminals.append(terminal)
                host = TerminalSessionsMixin()
                host.session_registry = {session.id: session}
                host.store = SimpleNamespace(
                    data=SimpleNamespace(terminal=SimpleNamespace(ls_colors="")),
                    record_history_start=Mock(), record_history_end=Mock(),
                )
                host.session_observer = Mock()
                host.t = lambda key: key
                host.toast_label = Mock()
                host.mark_pane_for_reconnect = Mock()
                command = [sys.executable, "-c", "import time; time.sleep(0.1); raise SystemExit(255)"]
                host.local_terminal_session_title = lambda _: "Synthetic"
                host.build_local_terminal_command = lambda _: command
                host.local_terminal_working_directory = lambda *_: "/tmp"
                server = Server(id="synthetic", name="Synthetic", host="example.test", user="test")
                try:
                    with patch("termia.terminal_sessions.GLib.find_program_in_path", return_value=sys.executable), \
                         patch("termia.terminal_sessions.build_ssh_command", return_value=command):
                        for attempt in range(3):
                            session.active_terminal_ids.add(id(terminal))
                            if kind == "local":
                                host.start_local_split_terminal(session, terminal, root_terminal)
                            else:
                                host.start_ssh_split_terminal(session, terminal, server, announce=False)
                            deadline = time.monotonic() + 3
                            while host.store.record_history_end.call_count <= attempt and time.monotonic() < deadline:
                                GLib.MainContext.default().iteration(False)
                                time.sleep(0.005)
                            self.assertEqual(host.store.record_history_end.call_count, attempt + 1)
                            self.assertEqual(host.mark_pane_for_reconnect.call_count, attempt + 1)
                            self.assertEqual(host.session_observer.pane_finished.call_count, attempt + 1)
                            self.assertIn(id(root_terminal), session.active_terminal_ids)
                            self.assertIsNone(pane.child_process)
                finally:
                    if pane.child_process is not None:
                        host.terminate_terminal_process(pane.child_process, force=True)
                    window.destroy()

        for kind in ("local", "ssh"):
            exercise_case(kind)

    def test_repeated_local_and_ssh_split_retries_deliver_each_exit_once(self):
        from gi.repository import GObject

        class SignalTerminal(GObject.Object):
            __gsignals__: ClassVar[dict[str, tuple]] = {"child-exited": (GObject.SignalFlags.RUN_LAST, None, (int,))}

            def feed(self, payload):
                pass

        for kind in ("local", "ssh"):
            with self.subTest(kind=kind):
                terminal, root_terminal = SignalTerminal(), FakeTerminal()
                root = make_pane(root_terminal, "root")
                pane = make_pane(terminal, "retry-pane")
                session = make_session(root_terminal, root)
                session.panes[id(terminal)] = pane
                session.split_terminals.append(terminal)
                host = TerminalSessionsMixin()
                host.session_registry = {session.id: session}
                host.store = SimpleNamespace(
                    data=SimpleNamespace(terminal=SimpleNamespace(ls_colors="")),
                    record_history_start=Mock(), record_history_end=Mock(),
                )
                host.session_observer = Mock()
                host.t = lambda key: key
                host.toast_label = Mock()
                host.local_terminal_session_title = lambda _: "Synthetic"
                host.build_local_terminal_command = lambda _: ["synthetic-shell"]
                host.local_terminal_working_directory = lambda *_: "/synthetic"
                host.mark_pane_for_reconnect = Mock()
                server = Server(id="synthetic", name="Synthetic", host="example.test", user="test")
                with patch("termia.terminal_sessions.spawn_terminal_process",
                           return_value=TerminalProcess(42, 42, 42, "synthetic-birth")), \
                     patch("termia.terminal_sessions.GLib.find_program_in_path", return_value="synthetic-ssh"), \
                     patch("termia.terminal_sessions.GLib.timeout_add_seconds", return_value=123), \
                     patch("termia.terminal_sessions.GLib.source_remove"), \
                     patch("termia.terminal_sessions.terminal_process_is_active", return_value=False), \
                     patch("termia.terminal_sessions.build_terminal_environment", return_value=[]):
                    handler_ids = []
                    for attempt in range(3):
                        session.active_terminal_ids.add(id(terminal))
                        if kind == "local":
                            host.start_local_split_terminal(session, terminal, root_terminal)
                        else:
                            host.start_ssh_split_terminal(session, terminal, server, announce=False)
                            self.assertEqual(pane.ssh_endpoint, (server.host, server.user, server.port))
                        handler_ids.append(pane.exit_handler_id)
                        terminal.emit("child-exited", 255 << 8)
                        self.assertIsNone(pane.ssh_endpoint)
                        self.assertEqual(host.store.record_history_end.call_count, attempt + 1)
                        self.assertEqual(host.session_observer.pane_finished.call_count, attempt + 1)
                        self.assertEqual(host.mark_pane_for_reconnect.call_count, attempt + 1)
                        # A repeated/late exit for the inactive attempt is ignored.
                        terminal.emit("child-exited", 255 << 8)
                        self.assertEqual(host.store.record_history_end.call_count, attempt + 1)
                    self.assertIsNotNone(handler_ids[0])
                    self.assertEqual(len(set(handler_ids)), 1)

    def test_exit_from_removed_split_does_not_touch_session(self):
        host = TerminalSessionsMixin()
        host.session_observer = Mock()
        host.store = Mock()
        terminal = FakeTerminal()
        root_terminal = FakeTerminal()
        session = make_session(root_terminal, make_pane(root_terminal, "root"))
        host.on_split_terminal_exited(terminal, 255 << 8, session)
        host.session_observer.pane_finished.assert_not_called()
        host.store.record_history_end.assert_not_called()

    def test_terminal_preferences_from_menu_use_the_clicked_pane_and_session_window(self) -> None:
        owner = object()
        root_terminal, split_terminal = Mock(), Mock()
        root = make_pane(root_terminal, "root", server_id="ssh")
        split = make_pane(split_terminal, "local")
        split.local_profile_id = "local"
        session = make_session(root_terminal, root)
        session.panes[id(split_terminal)] = split
        popover = Mock()

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.opened = []

            def window_for_session(self, current_session):
                self.assert_session = current_session
                return owner

            def on_terminal_settings(self, button, parent=None, *, pane=None):
                self.opened.append((button, parent, pane))

        host = Host()
        host.store = SimpleNamespace(data=StoreData(
            servers=[Server("ssh", "Remote", "example.invalid", "synthetic", terminal_appearance_id="prod")],
            local_terminals=[LocalTerminalProfile("local", "Shell", terminal_appearance_id="testing")],
            terminal_appearances=[
                TerminalAppearance("prod", "Production", "#ffffff", "#660011"),
                TerminalAppearance("testing", "Testing", "#ffffff", "#112266"),
            ],
        ))
        host.configure_terminal_from_menu(popover, session, split_terminal)
        host.configure_terminal_from_menu(popover, session, root_terminal)
        split.retired = True
        host.configure_terminal_from_menu(popover, session, split_terminal)

        self.assertEqual(popover.popdown.call_count, 3)
        self.assertIs(host.assert_session, session)
        self.assertEqual(host.opened, [(None, owner, split), (None, owner, root)])

    def test_scp_controller_uses_the_originating_window_and_owner(self):
        from termia.app import TermiaWindow

        for session in (None, SimpleNamespace(id="fixture")):
            with self.subTest(session=session):
                host, popover, server = Mock(), Mock(), Mock()
                host.store.encryption_locked = False
                host.store.data.app.language = "en"
                with patch("termia.app.FileTransferController") as factory:
                    TermiaWindow.on_send_files_to_server(host, popover, session, server)
                expected_parent = host if session is None else host.window_for_session.return_value
                self.assertIs(factory.call_args.args[0], expected_parent)
                self.assertEqual(factory.call_args.args[-1], session.id if session else None)
                self.assertIs(factory.call_args.kwargs["ui"], host.scp_ui.return_value.show.return_value)
                host.register_file_transfer.assert_called_once_with(factory.return_value, None)
                factory.return_value.open_file_selection.assert_called_once_with(server)

    def test_scp_shutdown_cancels_only_matching_owner_or_all_transfers(self) -> None:
        first = SimpleNamespace(owner_session_id="first", cancel_active_transfer=Mock())
        second = SimpleNamespace(owner_session_id="second", cancel_active_transfer=Mock())
        global_transfer = SimpleNamespace(owner_session_id=None, cancel_active_transfer=Mock())

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.file_transfer_controllers = (first, second, global_transfer)

        host = Host()
        host.cancel_file_transfers("first")

        first.cancel_active_transfer.assert_called_once_with(close_dialog=False)
        second.cancel_active_transfer.assert_not_called()
        global_transfer.cancel_active_transfer.assert_not_called()

        host.cancel_file_transfers(close_dialog=True)

        self.assertEqual(first.cancel_active_transfer.call_count, 2)
        first.cancel_active_transfer.assert_called_with(close_dialog=True)
        second.cancel_active_transfer.assert_called_once_with(close_dialog=True)
        global_transfer.cancel_active_transfer.assert_called_once_with(close_dialog=True)

    def test_move_live_pane_between_tabs_keeps_its_process_and_transfer(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK split layout requires a graphical display")
        for selected, direction in (("root", "up"), ("split", "right"), ("only", "down"), ("minimized", "left")):
            with self.subTest(selected=selected, direction=direction):
                panes = {}
                for index, name in enumerate(("root", "split", "target"), start=1):
                    terminal = Mock()
                    terminal.connect.return_value = index
                    process = TerminalProcess(index, index, index, str(index))
                    pane = make_pane(terminal, name, process=process)
                    pane.container = Gtk.Box()
                    panes[name] = pane

                root, split_pane, target_pane = (panes[name] for name in ("root", "split", "target"))
                source = make_session(root.terminal, root)
                source.id = root.id
                source.page = Gtk.Box()
                source.child_process = root.child_process
                source.history_start_recorded = True
                if selected == "only":
                    source.page.append(root.container)
                else:
                    split = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
                    split.set_start_child(root.container)
                    split.set_end_child(split_pane.container)
                    source.page.append(split)
                    source.panes[id(split_pane.terminal)] = split_pane
                    source.active_terminal_ids.add(id(split_pane.terminal))
                    source.split_terminals.append(split_pane.terminal)
                    source.split_processes[id(split_pane.terminal)] = split_pane.child_process
                    source.split_child_pids[id(split_pane.terminal)] = split_pane.child_pid

                target = make_session(target_pane.terminal, target_pane)
                target.id = target_pane.id
                target.page = Gtk.Box()
                target.page.append(target_pane.container)
                moving = split_pane if selected in {"split", "minimized"} else root
                remaining = root if selected in {"split", "minimized"} else split_pane
                if selected == "minimized":
                    moving.minimized = True
                    moving.container.set_visible(False)
                moving.input_locked = True
                moving_process = moving.child_process
                moving_transfer = Mock(owner_session_id=source.id)
                other_transfer = Mock(owner_session_id=source.id)
                host = TerminalSessionsMixin()
                host.session_registry = SimpleNamespace(get={source.id: source, target.id: target}.get)
                host.shutdown_in_progress = False
                host.file_transfer_panes = {moving_transfer: moving, other_transfer: remaining}
                host.file_transfer_controllers = {moving_transfer, other_transfer}
                host.set_focus = Mock()
                host.set_active_session = Mock()
                host.start_terminal_timer = Mock()
                host.update_tab_command_completion = Mock()
                host.update_session_tab_title = Mock()
                host.update_minimized_panes_menu = Mock()
                host.close_tab = Mock(
                    side_effect=lambda session_id, page, disconnect, owner=host: owner.cancel_file_transfers(session_id)
                )

                self.assertTrue(host.move_terminal_pane_to_tab(
                    source, moving, target.id, destination=target_pane, direction=direction,
                ))
                self.assertIsNone(source.pane_for_terminal(moving.terminal))
                self.assertIs(target.pane_for_terminal(moving.terminal), moving)
                self.assertIs(moving.session_ref(), target)
                self.assertIs(moving.child_process, moving_process)
                self.assertIs(target.split_processes[id(moving.terminal)], moving_process)
                destination_split = target.page.get_first_child()
                if direction in {"left", "up"}:
                    self.assertIs(destination_split.get_start_child(), moving.container)
                    self.assertIs(destination_split.get_end_child(), target_pane.container)
                else:
                    self.assertIs(destination_split.get_end_child(), moving.container)
                    self.assertIs(destination_split.get_start_child(), target_pane.container)
                expected_orientation = (
                    Gtk.Orientation.VERTICAL if direction in {"up", "down"} else Gtk.Orientation.HORIZONTAL
                )
                self.assertEqual(destination_split.get_orientation(), expected_orientation)
                self.assertTrue(moving.input_locked)
                self.assertFalse(moving.minimized)
                self.assertTrue(moving.container.get_visible())
                self.assertEqual(moving_transfer.owner_session_id, target.id)
                self.assertEqual(other_transfer.owner_session_id, source.id)
                if selected == "only":
                    host.close_tab.assert_called_once_with(source.id, source.page, disconnect=False)
                    self.assertIsNone(source.child_process)
                else:
                    host.close_tab.assert_not_called()
                    self.assertIs(source.terminal, remaining.terminal)
                    self.assertIs(source.page.get_first_child(), remaining.container)
                    self.assertIs(host.root_history_owner(source), remaining if selected == "root" else source)
                    other_transfer.cancel_active_transfer.assert_not_called()
                moving_transfer.cancel_active_transfer.assert_not_called()

                host.cancel_file_transfers(target.id, close_dialog=True)
                moving_transfer.cancel_active_transfer.assert_called_once_with(close_dialog=True)

    def test_minimized_pane_can_move_within_its_tab_without_reassigning_the_live_session(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK split layout requires a graphical display")

        for minimize_root in (False, True):
            with self.subTest(minimize_root=minimize_root):
                root = make_pane(Mock(), "root", process=TerminalProcess(1, 1, 1, "1"))
                child = make_pane(Mock(), "child", process=TerminalProcess(2, 2, 2, "2"))
                root.container, child.container = Gtk.Box(), Gtk.Box()
                old_split = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
                old_split.set_start_child(root.container)
                old_split.set_end_child(child.container)
                session = make_session(root.terminal, root)
                session.child_process = root.child_process
                session.panes[id(child.terminal)] = child
                session.active_terminal_ids.add(id(child.terminal))
                session.split_processes[id(child.terminal)] = child.child_process
                session.page = Gtk.Box()
                session.page.append(old_split)
                root.session_ref = child.session_ref = ref(session)
                moving, destination = (root, child) if minimize_root else (child, root)
                moving.input_locked = True
                moving.minimized = True
                moving.container.set_visible(False)

                host = TerminalSessionsMixin()
                host.session_registry = SessionRegistry([session])
                host.shutdown_in_progress = False
                host.set_focus = Mock()
                host.set_active_session = Mock()
                host.update_minimized_panes_menu = Mock()
                host.update_tab_command_completion = Mock()
                host.reassign_pane_transfers = Mock()

                self.assertTrue(host.move_terminal_pane_to_tab(
                    session, moving, session.id, destination=destination, direction="right",
                ))

                split = session.page.get_first_child()
                self.assertIsNot(split, old_split)
                self.assertEqual(split.get_orientation(), Gtk.Orientation.HORIZONTAL)
                self.assertIs(split.get_start_child(), destination.container)
                self.assertIs(split.get_end_child(), moving.container)
                self.assertIs(session.terminal, root.terminal)
                self.assertIs(session.child_process, root.child_process)
                self.assertIs(session.split_processes[id(child.terminal)], child.child_process)
                self.assertIs(session.pane_for_terminal(moving.terminal), moving)
                self.assertIs(moving.session_ref(), session)
                self.assertFalse(moving.minimized)
                self.assertTrue(moving.container.get_visible())
                self.assertTrue(moving.input_locked)
                host.reassign_pane_transfers.assert_not_called()
                self.assertIsNone(host.pane_move_destination(session, moving, session))

    def test_detach_eligibility_requires_a_visible_movable_pane_in_the_main_window(self):
        pane = make_pane(Mock(), "moving")
        sibling = make_pane(Mock(), "remaining")
        session = make_session(pane.terminal, pane)
        host = TerminalSessionsMixin()
        host.can_move_live_terminal_pane = Mock(return_value=True)

        self.assertTrue(host.can_detach_live_terminal_pane(session, pane))
        session.panes[id(sibling.terminal)] = sibling
        self.assertTrue(host.can_detach_live_terminal_pane(session, pane))

        pane.minimized = True
        self.assertFalse(host.can_detach_live_terminal_pane(session, pane))

        pane.minimized = False
        session.detached_window = object()
        self.assertFalse(host.can_detach_live_terminal_pane(session, pane))

        session.detached_window = None
        host.can_move_live_terminal_pane.return_value = False
        self.assertFalse(host.can_detach_live_terminal_pane(session, pane))

    def test_detaching_only_pane_moves_the_existing_session_out_of_the_main_window(self):
        class Host(TerminalSessionsMixin, TabsMixin):
            pass

        process = TerminalProcess(1, 1, 1, "1")
        pane = make_pane(Mock(), "terminal", process=process)
        session = make_session(pane.terminal, pane)
        session.child_process = process
        pane.session_ref = ref(session)
        host = Host()
        host.session_registry = SessionRegistry([session])
        host.visible_sessions_in_tab_order = Mock(return_value=[session])
        host.can_move_live_terminal_pane = Mock(return_value=True)
        host.can_open_terminal_tabs = Mock(return_value=False)
        host.remove_session_from_main_view = Mock()
        host.open_detached_session_window = Mock()

        self.assertTrue(host.detach_live_terminal_pane(session, pane))

        host.remove_session_from_main_view.assert_called_once_with(session)
        host.open_detached_session_window.assert_called_once_with(session, detached_pane=True)
        self.assertIs(host.session_registry.get(session.id), session)
        self.assertIs(pane.session_ref(), session)
        self.assertIs(session.child_process, process)
        host.can_open_terminal_tabs.assert_not_called()
        pane.terminal.grab_focus.assert_called_once_with()

    def test_only_independently_detached_panes_put_window_controls_in_the_status_bar(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK window controls require a graphical display")

        for detached_pane in (False, True):
            with self.subTest(detached_pane=detached_pane):
                pane = make_pane(Mock(), "terminal")
                session = make_session(pane.terminal, pane)
                session.page = Gtk.Box()
                terminal_host = TerminalSessionsMixin()
                terminal_host.t = lambda key: key
                terminal_host.should_show_session_status_bar = lambda: True
                terminal_host.store = SimpleNamespace(
                    data=SimpleNamespace(terminal=SimpleNamespace(show_status_bar_button=False)),
                )
                terminal_host.wrap_terminal_in_scroller = lambda widget: widget
                terminal_host.pane_visual_appearance = lambda _pane: None
                pane.status_bar, label, _, hide_bar, _ = terminal_host.build_session_status_bar()
                pane.container = terminal_host.build_terminal_pane(pane.status_bar, Gtk.Box())
                session.page.append(pane.container)
                dot = pane.status_bar._termia_connection_dot
                summary = dot.get_parent()
                metadata = pane.status_bar._termia_status_metadata
                fold_button = pane.status_bar._termia_fold_button
                host = Mock()
                host.get_application.return_value = None
                host.update_terminal_minimize_buttons = terminal_host.update_terminal_minimize_buttons

                TabsMixin.open_detached_session_window(host, session, detached_pane=detached_pane)
                window = session.detached_window
                self.addCleanup(window.destroy)
                self.assertEqual(window.has_css_class(DETACHED_PANE_WINDOW_CLASS), detached_pane)
                self.assertEqual(fold_button.get_visible(), detached_pane)
                if detached_pane:
                    self.assertFalse(window.get_titlebar().get_visible())
                    text_handle, metadata_handle, controls = pane.status_bar._termia_detached_pane_controls
                    self.assertIsInstance(text_handle, Gtk.WindowHandle)
                    self.assertIsInstance(metadata_handle, Gtk.WindowHandle)
                    self.assertIs(text_handle.get_child(), label)
                    self.assertIs(metadata_handle.get_child(), metadata)
                    self.assertIs(dot.get_parent(), summary)
                    self.assertIs(controls.get_parent(), pane.status_bar)
                    self.assertIsInstance(controls, Gtk.Box)
                    self.assertTrue(controls.get_homogeneous())
                    self.assertIs(fold_button.get_parent(), pane.status_bar)
                    self.assertIs(controls.get_next_sibling(), hide_bar)
                    self.assertIs(pane.status_bar.get_last_child(), hide_bar)
                    minimize = controls.get_first_child()
                    slot = minimize.get_next_sibling()
                    close = slot.get_next_sibling()
                    self.assertIsInstance(slot, Gtk.Stack)
                    native = slot.get_child_by_name("native")
                    maximize = slot.get_child_by_name("disabled")
                    self.assertIsInstance(native, Gtk.WindowControls)
                    self.assertEqual(native.get_decoration_layout(), ":maximize")
                    self.assertIsInstance(minimize, Gtk.WindowControls)
                    self.assertEqual(minimize.get_decoration_layout(), ":minimize")
                    self.assertIsInstance(maximize, Gtk.Button)
                    self.assertFalse(maximize.get_sensitive())
                    self.assertIsInstance(close, Gtk.WindowControls)
                    self.assertEqual(close.get_decoration_layout(), ":close")
                    centers = []
                    for resizable in (True, False, True):
                        window.set_resizable(resizable)
                        self.assertIs(slot.get_visible_child(), native if resizable else maximize)
                        self.assertTrue(minimize.get_visible())
                        self.assertTrue(close.get_visible())
                        self.assertTrue(fold_button.get_visible())
                        _, width, *_ = controls.measure(Gtk.Orientation.HORIZONTAL, -1)
                        _, height, *_ = controls.measure(Gtk.Orientation.VERTICAL, width)
                        controls.allocate(width, height, -1, None)
                        allocations = [widget.get_allocation() for widget in (minimize, slot, close)]
                        self.assertTrue(all(rect.width > 0 for rect in allocations))
                        centers.append([rect.x + rect.width / 2 for rect in allocations])
                    self.assertEqual(centers[0], centers[1])
                    self.assertEqual(centers[1], centers[2])

                    session.detached_window = None
                    host.update_terminal_minimize_buttons(session)
                    self.assertIs(label.get_parent(), summary)
                    self.assertIs(metadata.get_parent(), pane.status_bar)
                    self.assertIsNone(text_handle.get_parent())
                    self.assertIsNone(metadata_handle.get_parent())
                    self.assertIsNone(controls.get_parent())
                    self.assertIs(pane.status_bar.get_last_child(), hide_bar)
                    self.assertFalse(fold_button.get_visible())
                else:
                    self.assertIsInstance(window.get_titlebar(), Gtk.HeaderBar)
                    self.assertTrue(window.get_titlebar().get_visible())
                    self.assertIs(label.get_parent(), summary)
                    self.assertIs(metadata.get_parent(), pane.status_bar)
                    self.assertIsNone(getattr(pane.status_bar, "_termia_detached_pane_controls", None))

    def make_detached_fold_fixture(self, animate):
        surface = Mock(spec=Gdk.Toplevel)
        surface.get_state.return_value = Gdk.ToplevelState(0)
        window = Mock()
        window.termia_expanded_size = None
        window.termia_fold_preparation = None
        window.termia_unfolding = False
        window.get_surface.return_value = surface
        window.get_mapped.return_value = True
        window.get_default_size.return_value = (860, 367)
        window.get_resizable.return_value = True
        window.termia_unfolded_resizable = True
        window.get_height.return_value = 367
        window.add_tick_callback.return_value = 5
        window.get_settings.return_value.get_property.return_value = animate
        scroller = Mock(spec=Gtk.ScrolledWindow)
        scroller.get_policy.return_value = (Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        content = Mock(spec=Gtk.Overlay)
        content.get_child.return_value = scroller
        pane = make_pane(Mock(), "terminal")
        pane.container = Mock()
        pane.container.get_last_child.return_value = content
        pane.status_bar = Mock()
        pane.status_bar.get_visible.return_value = True
        pane.status_bar.measure.return_value = (38, 38, -1, -1)
        session = make_session(pane.terminal, pane)
        session.detached_window = window
        host = TabsMixin()
        host.update_detached_pane_fold_button = Mock()
        host.set_pane_status_bar_visibility = Mock()
        return host, session, pane, window, content, scroller

    def test_wayland_fold_preserves_geometry_and_scrollbar_policy(self):
        for animate, cancel in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(animate=animate, cancel=cancel):
                host, session, pane, window, content, scroller = self.make_detached_fold_fixture(animate)
                events = Mock()
                events.attach_mock(content.set_visible, "visible")
                events.attach_mock(scroller.set_policy, "policy")
                events.attach_mock(window.set_default_size, "resize")

                with (
                    patch("termia.tabs.GdkWayland", SimpleNamespace(WaylandToplevel=Gdk.Toplevel)),
                    patch("termia.tabs.GLib.timeout_add") as verify,
                ):
                    host.fold_detached_pane_content(session, pane)
                    frame = window.add_tick_callback.call_args.args[0]
                    clock = Mock()
                    clock.get_frame_time.return_value = 1_000_000
                    self.assertTrue(frame(window, clock))
                    self.assertEqual(events.mock_calls, [
                        call.policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.EXTERNAL),
                    ])

                    if animate:
                        self.assertTrue(frame(window, clock))
                        clock.get_frame_time.return_value += 50_000
                        self.assertTrue(frame(window, clock))
                        width, first_height = window.set_default_size.call_args.args
                        self.assertEqual(width, 860)
                        self.assertLess(first_height, 367)
                        clock.get_frame_time.return_value += 50_000
                        self.assertTrue(frame(window, clock))
                        width, next_height = window.set_default_size.call_args.args
                        self.assertEqual(width, 860)
                        self.assertLess(next_height, first_height)
                        self.assertGreater(next_height, 38)
                        content.set_visible.assert_not_called()
                        verify.assert_not_called()

                    events.reset_mock()
                    if cancel:
                        host.restore_detached_pane_content(window, pane)
                        window.remove_tick_callback.assert_called_once_with(5)
                        self.assertEqual(events.mock_calls, [
                            call.policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC),
                            call.visible(True),
                            call.resize(860, 367),
                        ])
                        verify.assert_not_called()
                    else:
                        clock.get_frame_time.return_value += 1_000_000
                        self.assertFalse(frame(window, clock))
                        self.assertEqual(events.mock_calls, [
                            call.visible(False),
                            call.policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC),
                            call.resize(860, -1),
                        ])
                        verify.assert_called_once()
                        window.set_resizable.assert_called_once_with(False)
                        if animate:
                            window.get_height.return_value = 38
                            host.fold_detached_pane_content(session, pane, unfold=True)
                            window.set_resizable.assert_called_with(True)
                            stale_check = verify.call_args.args[1]
                            self.assertFalse(stale_check())
                            unfold = window.add_tick_callback.call_args.args[0]
                            self.assertTrue(unfold(window, clock))
                            self.assertTrue(unfold(window, clock))
                            clock.get_frame_time.return_value += 50_000
                            self.assertTrue(unfold(window, clock))
                            _, growing_height = window.set_default_size.call_args.args
                            self.assertTrue(38 < growing_height < 367)
                            clock.get_frame_time.return_value += 500_000
                            self.assertFalse(unfold(window, clock))
                            window.set_default_size.assert_called_with(860, 367)
                            content.set_visible.assert_called_with(True)
                            pane.terminal.grab_focus.assert_called_once()

                self.assertIsNone(window.termia_fold_preparation)

    def test_unfold_can_reverse_a_partial_fold_from_the_current_height(self):
        host, session, pane, window, content, _scroller = self.make_detached_fold_fixture(True)
        clock = Mock()
        clock.get_frame_time.return_value = 1_000_000
        with patch("termia.tabs.GdkWayland", None), patch("termia.tabs.GLib.timeout_add"):
            host.fold_detached_pane_content(session, pane)
            fold = window.add_tick_callback.call_args.args[0]
            self.assertTrue(fold(window, clock))
            clock.get_frame_time.return_value += 70_000
            self.assertTrue(fold(window, clock))
            _, partial_height = window.set_default_size.call_args.args
            self.assertTrue(38 < partial_height < 367)

            window.get_height.return_value = partial_height
            window.set_default_size.reset_mock()
            host.fold_detached_pane_content(session, pane, unfold=True)
            window.remove_tick_callback.assert_called_with(5)
            self.assertFalse(fold(window, clock))
            unfold = window.add_tick_callback.call_args.args[0]
            self.assertTrue(unfold(window, clock))
            window.set_default_size.assert_called_with(860, partial_height)
            clock.get_frame_time.return_value += 50_000
            self.assertTrue(unfold(window, clock))
            _, growing_height = window.set_default_size.call_args.args
            self.assertTrue(partial_height < growing_height < 367)
            clock.get_frame_time.return_value += 500_000
            self.assertFalse(unfold(window, clock))
            window.set_default_size.assert_called_with(860, 367)
            content.set_visible.assert_called_with(True)
            self.assertIsNone(window.termia_expanded_size)

    def test_unfold_with_animations_disabled_restores_immediately(self):
        host, session, pane, window, content, _scroller = self.make_detached_fold_fixture(False)
        window.termia_expanded_size = (860, 367)
        window.termia_unfolded_bar_visible = True
        window.get_height.return_value = 38
        host.fold_detached_pane_content(session, pane, unfold=True)
        window.add_tick_callback.assert_not_called()
        content.set_visible.assert_called_with(True)
        window.set_default_size.assert_called_with(860, 367)
        self.assertIsNone(window.termia_expanded_size)

    def test_independently_detached_pane_can_redock_as_a_live_split(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK split layout requires a graphical display")

        class Host(TerminalSessionsMixin, TabsMixin):
            pass

        moving = make_pane(Mock(), "moving", process=TerminalProcess(1, 1, 1, "1"))
        destination = make_pane(Mock(), "target", process=TerminalProcess(2, 2, 2, "2"))
        for pane in (moving, destination):
            pane.container = Gtk.Box()
        moving.status_bar = Gtk.Box()
        moving.status_bar._termia_fold_button = Gtk.Button(visible=False)
        moving.container.append(moving.status_bar)
        content = Gtk.Overlay(visible=False)
        moving.container.append(content)
        source = make_session(moving.terminal, moving)
        source.id = "detached"
        source.child_process = moving.child_process
        source.child_pid = moving.child_pid
        source.page = Gtk.Box()
        source.page.append(moving.container)
        moving.session_ref = ref(source)
        moving.history_start_recorded = True
        moving.input_locked = True

        target = make_session(destination.terminal, destination)
        target.page = Gtk.Box()
        target.page.append(destination.container)
        window = Gtk.Window()
        self.addCleanup(window.destroy)
        window.set_child(source.page)
        source.detached_window = window
        window.termia_expanded_size = (860, 520)
        window.termia_unfolded_bar_visible = False

        host = Host()
        host.t = lambda key: key
        host.session_registry = SessionRegistry([source, target])
        host.shutdown_in_progress = False
        host.visible_sessions_in_tab_order = lambda: [target]
        host.set_focus = Mock()
        host.set_active_session = Mock()
        host.start_terminal_timer = Mock()
        host.update_tab_command_completion = Mock()
        host.update_session_tab_bar_visibility = Mock()
        host.focus_available_session_after_close = Mock()
        host.sync_window_title_with_visible_session = Mock()
        host.terminate_terminal_process = Mock()
        host.tab_lifecycle_actions = SimpleNamespace(terminate_split_processes=host.terminate_split_processes)
        transfer = Mock(owner_session_id=source.id)
        host.file_transfer_panes = {transfer: moving}
        host.file_transfer_controllers = {transfer}

        self.assertIsNone(host.prepare_terminal_pane_drag(moving, allow_detach=True))
        window.add_css_class(DETACHED_PANE_WINDOW_CLASS)
        formats = host.prepare_terminal_pane_drag(moving, allow_detach=True).ref_formats()
        self.assertTrue(formats.contain_mime_type(TERMINAL_PANE_DND_MIME_TYPE))
        self.assertFalse(formats.contain_mime_type(DESKTOP_DROP_MIME_TYPE))
        process = moving.child_process
        host.toast_label = Mock()
        self.assertFalse(host.move_terminal_pane_to_tab(source, moving, "missing"))
        self.assertFalse(content.get_visible())
        self.assertTrue(host.move_terminal_pane_to_tab(
            source, moving, target.id, destination=destination, direction="left",
        ))

        split = target.page.get_first_child()
        self.assertIs(split.get_start_child(), moving.container)
        self.assertIs(split.get_end_child(), destination.container)
        self.assertIs(moving.session_ref(), target)
        self.assertIs(target.split_processes[id(moving.terminal)], process)
        self.assertTrue(moving.history_start_recorded)
        self.assertTrue(moving.input_locked)
        self.assertTrue(content.get_visible())
        self.assertFalse(moving.status_bar.get_visible())
        self.assertIsNone(host.session_registry.get(source.id))
        self.assertIsNone(source.detached_window)
        self.assertIsNone(window.get_child())
        self.assertEqual(transfer.owner_session_id, target.id)
        transfer.cancel_active_transfer.assert_not_called()
        host.terminate_terminal_process.assert_not_called()

    def test_minimizing_nested_panes_hides_empty_branch_and_restores_same_terminal(self):
        if not Gtk.init_check() or Gdk.Display.get_default() is None:
            self.skipTest("GTK split layouts require a graphical display")
        first, second, remaining = [make_pane(Mock(), name) for name in ("first", "second", "remaining")]
        for pane in (first, second, remaining):
            pane.container = Gtk.Box()
        branch = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        branch.set_start_child(first.container)
        branch.set_end_child(second.container)
        root = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        root.set_start_child(branch)
        root.set_end_child(remaining.container)
        session = make_session(first.terminal, first)
        session.panes.update({id(pane.terminal): pane for pane in (second, remaining)})
        session.page = Gtk.Box()
        session.page.append(root)
        host = TerminalSessionsMixin()
        host.shutdown_in_progress = False
        host.session_registry = SimpleNamespace(get=lambda _id: session)
        host.focus_visible_session_terminal = Mock()
        host.update_minimized_panes_menu = Mock()
        host.set_active_session = Mock()

        self.assertTrue(host.minimize_terminal_pane(session, first))
        self.assertTrue(host.minimize_terminal_pane(session, second))
        self.assertFalse(branch.get_visible())
        self.assertFalse(host.minimize_terminal_pane(session, remaining))
        self.assertIs(session.pane_for_terminal(first.terminal), first)

        host.restore_minimized_terminal_pane(session, first)
        self.assertTrue(branch.get_visible())
        self.assertTrue(first.container.get_visible())
        self.assertIs(branch.get_start_child(), first.container)
        self.assertFalse(second.container.get_visible())
        first.terminal.grab_focus.assert_called_once_with()

    def test_delayed_sftp_explorer_uses_the_moved_panes_new_owner(self):
        from termia.sftp_launcher import SFTPTool
        from termia.sftp_service import Endpoint

        destination_window = Mock()
        explorer = Mock()
        create_view = Mock(return_value=explorer)
        register_transfer = Mock()
        tool = SFTPTool(
            lambda owner: owner == "destination", lambda: False, Mock(), Mock(), lambda key: key,
        )
        with patch("termia.sftp_launcher.GLib.idle_add") as schedule:
            tool.browse(
                Mock(), Mock(), "source", Endpoint("example.invalid", 22, "demo"), "Demo",
                lambda: create_view, resolve_owner=lambda: (destination_window, "destination"),
                register_transfer=register_transfer,
            )
        schedule.call_args.args[0]()

        self.assertIs(create_view.call_args.args[0], destination_window)
        self.assertEqual(create_view.call_args.args[-1], "destination")
        register_transfer.assert_called_once_with(explorer)
        tool.register_transfer.assert_not_called()

    def test_session_confirmation_uses_session_window(self) -> None:
        owner = object()
        session = SimpleNamespace()
        confirmed = Mock()

        class Host(TerminalSessionsMixin):
            def window_for_session(self, current_session):
                self.assert_session = current_session
                return owner

            def t(self, key):
                return key

        host = Host()
        dialog = Mock()
        with patch("termia.terminal_sessions.Gtk.AlertDialog", return_value=dialog):
            host.confirm_session_action(session, "Title", "Detail", "Confirm", confirmed)

        self.assertIs(host.assert_session, session)
        dialog.choose.assert_called_once_with(
            owner,
            None,
            host.on_confirm_session_action,
            (dialog, session, confirmed),
        )

    def test_confirmed_session_action_runs_after_dialog_callback(self) -> None:
        session = SimpleNamespace()
        confirmed = Mock()
        dialog = Mock()
        dialog.choose_finish.return_value = 1
        host = TerminalSessionsMixin()

        with patch("termia.terminal_sessions.GLib.idle_add") as idle_add:
            host.on_confirm_session_action(
                dialog,
                object(),
                (dialog, session, confirmed),
            )

        confirmed.assert_not_called()
        idle_add.assert_called_once_with(host.run_confirmed_session_action, confirmed)

        result = host.run_confirmed_session_action(confirmed)

        confirmed.assert_called_once_with()
        from gi.repository import GLib

        self.assertEqual(result, GLib.SOURCE_REMOVE)

    def test_split_removal_selects_focus_target_from_surviving_nested_subtree(self) -> None:
        root_terminal = FakeTerminal()
        nested_terminal = FakeTerminal()
        other_terminal = FakeTerminal()
        surviving_subtree = FakeWidget()
        nested_container = FakeWidget(surviving_subtree)
        other_container = FakeWidget(FakeWidget())
        root = make_pane(root_terminal, "root")
        nested = make_pane(nested_terminal, "nested")
        other = make_pane(other_terminal, "other")
        root.container = FakeWidget()
        nested.container = nested_container
        other.container = other_container
        session = make_session(root_terminal, root)
        session.panes[id(nested_terminal)] = nested
        session.panes[id(other_terminal)] = other
        session.active_terminal_ids.update((id(nested_terminal), id(other_terminal)))

        target = TerminalSessionsMixin().active_terminal_in_split_subtree(session, surviving_subtree)

        self.assertIs(target, nested_terminal)

    def test_restoring_split_focus_is_deferred_callback_safe(self) -> None:
        terminal = FakeTerminal()

        result = TerminalSessionsMixin().restore_terminal_focus(terminal)

        self.assertTrue(terminal.focused)
        from gi.repository import GLib

        self.assertEqual(result, GLib.SOURCE_REMOVE)

    def test_split_replacement_clears_existing_window_focus(self) -> None:
        focused = object()
        root = Mock()
        root.get_focus.return_value = focused
        paned = Mock()
        paned.get_root.return_value = root

        TerminalSessionsMixin().clear_split_focus_before_replacement(paned)

        root.set_focus.assert_called_once_with(None)

    def test_split_focus_grabs_selected_neighbor(self) -> None:
        root_terminal = FakeTerminal()
        split_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root")
        split = make_pane(split_terminal, "split")
        root.container = SimpleNamespace(
            compute_bounds=lambda _page: (
                True,
                SimpleNamespace(
                    get_x=lambda: 0,
                    get_y=lambda: 0,
                    get_width=lambda: 100,
                    get_height=lambda: 100,
                ),
            )
        )
        split.container = SimpleNamespace(
            compute_bounds=lambda _page: (
                True,
                SimpleNamespace(
                    get_x=lambda: 100,
                    get_y=lambda: 0,
                    get_width=lambda: 100,
                    get_height=lambda: 100,
                ),
            )
        )
        session = make_session(root_terminal, root)
        session.page = object()
        session.panes[id(split_terminal)] = split
        session.active_terminal_ids.add(id(split_terminal))

        moved = TerminalSessionsMixin.move_split_pane_focus(
            TerminalSessionsMixin(), session, root_terminal, "right"
        )

        self.assertTrue(moved)
        self.assertTrue(split_terminal.focused)

    def test_split_search_enter_without_a_match_keeps_dialog_open(self) -> None:
        host = TerminalSessionsMixin()
        dialog = Mock()
        connection_list = Mock()
        connection_list.get_selected_row.return_value = None

        host.on_split_connection_search_activated(
            Mock(),
            dialog,
            connection_list,
            {"visible_choices": []},
        )

        dialog.response.assert_not_called()

    def test_split_search_enter_with_a_selection_opens_connection(self) -> None:
        from gi.repository import Gtk

        host = TerminalSessionsMixin()
        dialog = Mock()
        connection_list = Mock()
        connection_list.get_selected_row.return_value = SimpleNamespace(get_index=lambda: 0)

        host.on_split_connection_search_activated(
            Mock(),
            dialog,
            connection_list,
            {"visible_choices": [SimpleNamespace(connection_id="server:example")]},
        )

        dialog.response.assert_called_once_with(Gtk.ResponseType.OK)

    def test_context_menu_toggles_only_the_selected_pane_status_bar(self) -> None:
        root_terminal = FakeTerminal()
        split_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root")
        split = make_pane(split_terminal, "split")
        session = make_session(root_terminal, root)
        session.panes[id(split_terminal)] = split
        session.active_terminal_ids.add(id(split_terminal))
        root.status_bar.set_visible(True)
        split.status_bar.set_visible(False)

        class Popover:
            def __init__(self) -> None:
                self.closed = False

            def popdown(self) -> None:
                self.closed = True

        popover = Popover()
        TerminalSessionsMixin().toggle_session_status_bar_from_menu(
            popover,
            session,
            split_terminal,
        )

        self.assertTrue(popover.closed)
        self.assertTrue(split.status_bar.visible)
        self.assertTrue(root.status_bar.visible)
        self.assertTrue(split_terminal.focused)

        TerminalSessionsMixin().toggle_session_status_bar_from_menu(
            Popover(),
            session,
            split_terminal,
        )

        self.assertFalse(split.status_bar.visible)
        self.assertTrue(root.status_bar.visible)

    def test_hiding_status_bar_uses_the_same_selected_pane_path(self) -> None:
        root_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root")
        session = make_session(root_terminal, root)
        root.status_bar.set_visible(True)

        TerminalSessionsMixin().on_hide_pane_status_bar(None, session, root_terminal)

        self.assertFalse(root.status_bar.visible)
        self.assertTrue(root_terminal.focused)

    def test_session_resolves_each_terminal_to_its_independent_pane(self) -> None:
        root_terminal = FakeTerminal()
        split_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root", server_id="server-a")
        split = make_pane(split_terminal, "split", server_id="server-b")
        session = make_session(root_terminal, root)
        session.panes[id(split_terminal)] = split
        session.active_terminal_ids.add(id(split_terminal))

        self.assertIs(session.pane_for_terminal(root_terminal), root)
        self.assertIs(session.pane_for_terminal(split_terminal), split)
        self.assertEqual(session.active_panes(), (root, split))

    def test_disconnecting_one_pane_signals_only_its_process(self) -> None:
        root_terminal = FakeTerminal()
        split_terminal = FakeTerminal()
        root_process = TerminalProcess(10, 100, 1000, "10")
        split_process = TerminalProcess(20, 200, 2000, "20")
        root = make_pane(root_terminal, "root", process=root_process)
        split = make_pane(split_terminal, "split", process=split_process)
        session = make_session(root_terminal, root)
        session.panes[id(split_terminal)] = split
        session.active_terminal_ids.add(id(split_terminal))

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.terminated = []
                self.toast_label = SimpleNamespace(set_label=lambda _label: None)

            def terminate_terminal_process(self, process, *, force=False):
                self.terminated.append((process, force))
                return True

            def t(self, key):
                return {
                    "session_disconnected_status": "{title} disconnected",
                    "session_disconnected_terminal": "Disconnected",
                    "session_disconnected_toast": "{title} disconnected",
                }[key]

        host = Host()
        host.disconnect_pane(session, split_terminal)

        self.assertEqual(host.terminated, [(split_process, False)])
        self.assertFalse(root.disconnect_requested)
        self.assertTrue(split.disconnect_requested)

    @patch("termia.terminal_processes.process_session_members", return_value=())
    @patch("termia.terminal_processes.process_start_time", return_value=None)
    def test_explicitly_disconnected_first_pane_is_removed_for_local_and_ssh(
        self, process_start_time, process_session_members,
    ) -> None:
        for kind in ("local", "ssh"):
            with self.subTest(kind=kind):
                root_terminal = FakeTerminal()
                sibling_terminal = FakeTerminal()
                root_process = TerminalProcess(10, 100, 1000, "10")
                sibling_process = TerminalProcess(20, 200, 2000, "20")
                root = make_pane(
                    root_terminal,
                    "root",
                    server_id="server-a" if kind == "ssh" else None,
                    process=root_process,
                )
                sibling = make_pane(
                    sibling_terminal,
                    "sibling",
                    server_id="server-b",
                    process=sibling_process,
                )
                session = make_session(root_terminal, root)
                session.detached_window = object()
                session.child_pid = root_process.pid
                session.child_process = root_process
                session.panes[id(sibling_terminal)] = sibling
                session.active_terminal_ids.add(id(sibling_terminal))
                session.split_child_pids[id(sibling_terminal)] = sibling_process.pid
                session.split_processes[id(sibling_terminal)] = sibling_process

                class Host(TerminalSessionsMixin):
                    def __init__(self) -> None:
                        self.store = SimpleNamespace(
                            data=SimpleNamespace(
                                app=SimpleNamespace(close_tab_on_disconnect=True)
                            ),
                            record_history_end=Mock(),
                        )
                        self.removed = []
                        self.session_observer = Mock()
                        self.terminated = []
                        self.toast_label = FakeControl()

                    def terminate_terminal_process(self, process, *, force=False):
                        self.terminated.append((process, force))
                        return True

                    def remove_terminal_pane_if_split(self, terminal, current_session):
                        self.removed.append((terminal, current_session))

                    def t(self, key):
                        return {
                            "session_disconnected_status": "{title} disconnected",
                            "session_disconnected_terminal": "Disconnected",
                            "session_disconnected_toast": "{title} disconnected",
                        }[key]

                host = Host()
                host.disconnect_pane(session, root_terminal)
                if kind == "local":
                    host.on_process_terminal_exited(root_terminal, 65280, session)
                else:
                    host.on_terminal_exited(
                        root_terminal,
                        65280,
                        "Server A",
                        session,
                    )

                self.assertEqual(host.terminated, [(root_process, False)])
                self.assertEqual(host.removed, [(root_terminal, session)])
                self.assertNotIn(id(root_terminal), session.active_terminal_ids)
                self.assertIn(id(sibling_terminal), session.active_terminal_ids)
                self.assertIsNone(root.child_pid)
                self.assertIsNone(root.child_process)
                self.assertIsNone(session.child_pid)
                self.assertIsNone(session.child_process)
                self.assertEqual(
                    session.split_processes[id(sibling_terminal)],
                    sibling_process,
                )

        process_start_time.assert_called_with(10)
        process_session_members.assert_called_with(1000)

    def test_completed_split_process_identity_is_cleared_without_touching_siblings(self) -> None:
        root_terminal = FakeTerminal()
        split_terminal = FakeTerminal()
        other_terminal = FakeTerminal()
        split_process = TerminalProcess(20, 200, 2000, "20")
        other_process = TerminalProcess(30, 300, 3000, "30")
        root = make_pane(root_terminal, "root")
        split = make_pane(split_terminal, "split", process=split_process)
        session = make_session(root_terminal, root)
        session.panes[id(split_terminal)] = split
        session.split_child_pids = {
            id(split_terminal): split_process.pid,
            id(other_terminal): other_process.pid,
        }
        session.split_processes = {
            id(split_terminal): split_process,
            id(other_terminal): other_process,
        }

        host = TerminalSessionsMixin()
        with patch("termia.terminal_sessions.terminal_process_is_active", return_value=False):
            host.clear_terminal_process_state(session, split_terminal, split)

        self.assertIsNone(split.child_pid)
        self.assertIsNone(split.child_process)
        self.assertNotIn(id(split_terminal), session.split_child_pids)
        self.assertNotIn(id(split_terminal), session.split_processes)
        self.assertEqual(session.split_child_pids[id(other_terminal)], other_process.pid)
        self.assertEqual(session.split_processes[id(other_terminal)], other_process)

    def test_failed_split_can_be_closed_instead_of_forcing_reconnect(self) -> None:
        root_terminal = FakeTerminal()
        split_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root")
        split = make_pane(split_terminal, "split", server_id="server-b")
        split.connected = False
        split.pending_reconnect = True
        session = make_session(root_terminal, root)
        session.panes[id(split_terminal)] = split
        session.active_terminal_ids.add(id(split_terminal))

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.discarded = None

            def discard_unstarted_split_pane(self, current_session, terminal):
                self.discarded = (current_session, terminal)

        host = Host()
        host.on_request_disconnect_pane(None, session, split_terminal)

        self.assertEqual(host.discarded, (session, split_terminal))

    def test_failed_pane_shows_close_action_while_waiting_for_reconnect(self) -> None:
        root_terminal = FakeTerminal()
        split_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root")
        split = make_pane(split_terminal, "split", server_id="server-b")
        session = make_session(root_terminal, root)
        session.panes[id(split_terminal)] = split
        session.active_terminal_ids.add(id(split_terminal))

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.toast_label = FakeControl()

            def t(self, key):
                return {
                    "close": "Close",
                    "reconnect_prompt": "Press Enter to reconnect",
                }[key]

        Host().mark_pane_for_reconnect(session, split, "Connection failed")

        self.assertTrue(split.pending_reconnect)
        self.assertTrue(split.status_bar.visible)
        self.assertEqual(split.disconnect_button.tooltip, "Close")
        self.assertEqual(split.disconnect_button.icon, "window-close-symbolic")
        self.assertEqual(split.disconnect_button.accessible_label, "Close")
        self.assertFalse(split.disconnect_button.visible)
        self.assertTrue(split.disconnect_button.sensitive)

    def test_close_action_closes_tab_when_failed_pane_is_the_only_pane(self) -> None:
        root_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root", server_id="server-a")
        root.connected = False
        root.pending_reconnect = True
        session = make_session(root_terminal, root)

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.closed = None

            def close_tab(self, session_id, page, *, disconnect):
                self.closed = (session_id, page, disconnect)

        host = Host()
        host.on_request_disconnect_pane(None, session, root_terminal)

        self.assertEqual(host.closed, (session.id, session.page, False))

    def test_failed_root_pane_closes_independently_while_a_sibling_remains(self) -> None:
        for sibling_pending_reconnect in (False, True):
            with self.subTest(sibling_pending_reconnect=sibling_pending_reconnect):
                root_terminal = FakeTerminal()
                sibling_terminal = FakeTerminal()
                root = make_pane(root_terminal, "root", server_id="server-a")
                sibling = make_pane(sibling_terminal, "sibling", server_id="server-b")
                root.connected = False
                root.pending_reconnect = True
                sibling.connected = not sibling_pending_reconnect
                sibling.pending_reconnect = sibling_pending_reconnect
                session = make_session(root_terminal, root)
                session.connected = sibling.connected
                session.pending_reconnect = True
                session.active_terminal_ids.discard(id(root_terminal))
                if sibling.connected:
                    session.active_terminal_ids.add(id(sibling_terminal))
                session.panes[id(sibling_terminal)] = sibling

                class Host(TerminalSessionsMixin):
                    def __init__(self) -> None:
                        self.discarded = None
                        self.closed = None

                    def discard_unstarted_split_pane(self, current_session, terminal):
                        self.discarded = (current_session, terminal)

                    def close_tab(self, session_id, page, *, disconnect):
                        self.closed = (session_id, page, disconnect)

                host = Host()
                host.on_request_disconnect_pane(None, session, root_terminal)

                self.assertEqual(host.discarded, (session, root_terminal))
                self.assertIsNone(host.closed)
                self.assertFalse(root.pending_reconnect)
                self.assertFalse(session.pending_reconnect)
                self.assertEqual(sibling.pending_reconnect, sibling_pending_reconnect)
                self.assertIn(id(sibling_terminal), session.panes)

    def test_pending_reconnect_sibling_prevents_automatic_tab_close(self) -> None:
        root_terminal = FakeTerminal()
        sibling_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root", server_id="server-a")
        sibling = make_pane(sibling_terminal, "sibling", server_id="server-b")
        root.connected = False
        sibling.connected = False
        sibling.pending_reconnect = True
        session = make_session(root_terminal, root)
        session.active_terminal_ids.clear()
        session.panes[id(sibling_terminal)] = sibling

        host = TerminalSessionsMixin()
        host.store = SimpleNamespace(
            data=SimpleNamespace(app=SimpleNamespace(close_tab_on_ssh_exit=True))
        )

        self.assertFalse(host.should_close_tab_after_terminal_exit(session))

        sibling.pending_reconnect = False

        self.assertTrue(host.should_close_tab_after_terminal_exit(session))

    def test_same_connection_split_uses_the_selected_pane_identity(self) -> None:
        root_terminal = FakeTerminal()
        source_terminal = FakeTerminal()
        target_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root", server_id="server-a")
        source = make_pane(source_terminal, "source", server_id="server-b")
        session = make_session(root_terminal, root)
        session.panes[id(source_terminal)] = source
        server_a = Server("server-a", "A", "a.example", "user")
        server_b = Server("server-b", "B", "b.example", "user")

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.store = SimpleNamespace(data=SimpleNamespace(servers=[server_a, server_b]))
                self.started = None

            def start_ssh_split_terminal(self, current_session, terminal, server, *, announce):
                self.started = (current_session, terminal, server, announce)

        host = Host()
        host.start_split_child_terminal(
            session,
            target_terminal,
            source_terminal,
            None,
            announce=True,
        )

        self.assertEqual(host.started, (session, target_terminal, server_b, True))

    def test_saved_password_uses_the_selected_pane_server(self) -> None:
        root_terminal = FakeTerminal()
        split_terminal = FakeTerminal()
        root = make_pane(root_terminal, "root", server_id="server-a")
        split = make_pane(split_terminal, "split", server_id="server-b")
        session = make_session(root_terminal, root)
        session.panes[id(split_terminal)] = split
        server_a = Server("server-a", "A", "a.example", "user", password="first")
        server_b = Server("server-b", "B", "b.example", "user", password="second")
        root.ssh_endpoint = (server_a.host, server_a.user, server_a.port)
        split.ssh_endpoint = (server_b.host, server_b.user, server_b.port)

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.store = SimpleNamespace(
                    data=SimpleNamespace(
                        servers=[server_a, server_b],
                        app=SimpleNamespace(send_password_enter=False),
                    )
                )
                self.toast_label = SimpleNamespace(set_label=lambda _label: None)

            def t(self, key):
                return {"send_credential_unavailable": "Unavailable", "send_credential_sent": "Sent"}[key]

        Host().send_saved_password(session, split_terminal)

        self.assertEqual(split_terminal.output, b"second")
        self.assertEqual(root_terminal.output, b"")

    def test_saved_ssh_password_requires_the_spawned_endpoint_to_match_the_saved_profile(self):
        terminal = FakeTerminal()
        pane = make_pane(terminal, "root", server_id="server-a")
        session = make_session(terminal, pane)
        server = Server("server-a", "A", "example.test", "fixture", password="synthetic")
        host = TerminalSessionsMixin()
        host.store = SimpleNamespace(data=SimpleNamespace(
            servers=[server], app=SimpleNamespace(send_password_enter=False),
        ))
        host.toast_label = Mock()
        host.t = lambda key: key

        for endpoint in (None, ("previous.example.test", "fixture", 22),
                         ("example.test", "previous-user", 22), ("example.test", "fixture", 2222)):
            with self.subTest(endpoint=endpoint):
                pane.ssh_endpoint = endpoint
                host.toast_label.reset_mock()
                host.send_saved_password(session, terminal)
                self.assertEqual(terminal.output, b"")
                host.toast_label.set_warning.assert_called_once_with("send_credential_unavailable")

        pane.ssh_endpoint = (server.host, server.user, server.port)
        server.password = "updated-fixture"
        host.send_saved_password(session, terminal)
        self.assertEqual(terminal.output, b"updated-fixture")

    def test_split_limit_is_enforced_before_creating_a_widget(self) -> None:
        toast = SimpleNamespace(
            value="",
            set_warning=lambda value: setattr(toast, "value", value),
        )

        class Host(TerminalSessionsMixin):
            def __init__(self) -> None:
                self.toast_label = toast

            def t(self, key):
                if key != "split_pane_limit":
                    raise AssertionError(key)
                return "Maximum {limit}"

        session = SimpleNamespace(
            active_terminal_ids=set(range(MAX_TERMINAL_PANES)),
            panes={index: object() for index in range(MAX_TERMINAL_PANES)},
        )
        result = Host().split_terminal_pane(session, object(), "right")

        self.assertIsNone(result)
        self.assertEqual(toast.value, f"Maximum {MAX_TERMINAL_PANES}")


if __name__ == "__main__":
    unittest.main()
