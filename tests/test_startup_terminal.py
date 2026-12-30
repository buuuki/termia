import importlib.util
import os
import unittest
from types import MethodType, SimpleNamespace
from unittest.mock import Mock, call, patch


@unittest.skipUnless(importlib.util.find_spec("gi"), "GTK bindings are unavailable")
class LocalShellStartupTests(unittest.TestCase):
    def setUp(self) -> None:
        from termia.models import LocalTerminalProfile, TerminalSettings
        from termia.terminal_sessions import TerminalSessionsMixin

        self.settings = TerminalSettings()
        self.profile_type = LocalTerminalProfile
        self.host = TerminalSessionsMixin()
        self.host.store = SimpleNamespace(data=SimpleNamespace(terminal=self.settings))

    def test_default_bash_starts_with_custom_prompt_and_completion_hook(self) -> None:
        with patch.dict(os.environ, {"SHELL": "/bin/bash"}):
            command = self.host.build_local_terminal_command(None)

        self.assertEqual(command[:2], ["/bin/bash", "-lc"])
        self.assertIn("TERMIA_PS1=", command[2])
        self.assertIn("TERMIA_COMMAND_COMPLETION_SOCKET", command[2])

    def test_local_shell_selection_preserves_non_bash_shells(self) -> None:
        profile = self.profile_type(id="fish", name="Fish", shell="/usr/bin/fish", arguments="--login")
        with patch.dict(os.environ, {"SHELL": "/usr/bin/zsh"}):
            self.assertEqual(self.host.build_local_terminal_command(None), ["/usr/bin/zsh"])
            self.assertEqual(self.host.build_local_terminal_command(profile), ["/usr/bin/fish", "--login"])

    def test_disabled_customization_preserves_native_bash_startup(self) -> None:
        self.settings.prompt_enabled = False
        with patch.dict(os.environ, {"SHELL": "/bin/bash"}):
            self.assertEqual(self.host.build_local_terminal_command(None), ["/bin/bash"])


@unittest.skipUnless(importlib.util.find_spec("gi"), "GTK bindings are unavailable")
class StartupTerminalTests(unittest.TestCase):
    def setUp(self) -> None:
        from termia.app import TermiaApp, TermiaWindow

        self.TermiaApp = TermiaApp
        self.TermiaWindow = TermiaWindow

    def test_application_presents_new_window_and_focuses_startup_control(self) -> None:
        app = SimpleNamespace(props=SimpleNamespace(active_window=None))
        window = Mock()

        with patch("termia.app.TermiaWindow", return_value=window):
            self.TermiaApp.do_activate(app)

        self.assertEqual(
            window.method_calls,
            [call.present(), call.focus_startup_control()],
        )

    def test_application_does_not_restart_an_existing_window(self) -> None:
        window = Mock()
        app = SimpleNamespace(props=SimpleNamespace(active_window=window))

        self.TermiaApp.do_activate(app)

        self.assertEqual(window.method_calls, [call.present()])

    def test_whats_new_waits_for_monitor_assignment_at_startup(self) -> None:
        display = Mock()
        display.get_monitors.return_value.get_n_items.return_value = 2
        display.get_monitor_at_surface.return_value = None
        window = SimpleNamespace(
            whats_new_startup_checked=False,
            whats_new_startup_deadline=None,
            shutdown_in_progress=False,
            whats_new=Mock(),
            store=SimpleNamespace(read_only=False, path=Mock()),
            get_surface=Mock(return_value=Mock()),
            get_display=Mock(return_value=display),
            get_mapped=Mock(return_value=True),
            is_active=Mock(return_value=False),
            show_whats_new=Mock(),
            maybe_show_whats_new=Mock(),
        )
        with patch("termia.app.GLib.timeout_add") as retry:
            self.TermiaWindow.maybe_show_whats_new(window)
            retry.assert_called_once_with(75, window.maybe_show_whats_new)
            window.show_whats_new.assert_not_called()
            self.assertFalse(window.whats_new_startup_checked)
            display.get_monitor_at_surface.return_value = Mock()
            window.is_active.return_value = True
            self.TermiaWindow.maybe_show_whats_new(window)
        self.assertTrue(window.whats_new_startup_checked)
        window.show_whats_new.assert_called_once_with()

    def test_show_whats_new_reuses_the_independent_viewer(self) -> None:
        window = SimpleNamespace(
            shutdown_in_progress=False,
            whats_new_window=None,
            whats_new=Mock(),
            store=SimpleNamespace(read_only=False, path=Mock()),
            t=lambda key: key,
        )
        viewer = Mock()
        with patch("termia.app.build_whats_new_dialog", return_value=viewer) as build:
            self.TermiaWindow.show_whats_new(window)
            self.TermiaWindow.show_whats_new(window)
        build.assert_called_once()
        self.assertEqual(viewer.present.call_count, 2)
        self.assertIs(window.whats_new_window, viewer)
        signal, retire = viewer.connect.call_args.args
        self.assertEqual(signal, "unrealize")
        retire(viewer)
        self.assertIsNone(window.whats_new_window)

    def window(
        self,
        *,
        open_on_startup: bool,
        read_only: bool = False,
        unlock_succeeds: bool = False,
    ) -> SimpleNamespace:
        window = SimpleNamespace(
            store=SimpleNamespace(
                read_only=read_only,
                data=SimpleNamespace(
                    app=SimpleNamespace(
                        open_local_terminal_on_startup=open_on_startup,
                    )
                ),
                encryption_error="synthetic encryption error",
                unlock_connections=Mock(return_value=unlock_succeeds),
            ),
            toast_label=SimpleNamespace(set_label=Mock()),
            t=lambda key: key,
            open_startup_local_terminal=Mock(),
            maybe_show_whats_new=Mock(),
            apply_app_theme=Mock(),
            refresh_translated_chrome=Mock(),
            refresh_list=Mock(),
            unlock_panel=Mock(),
            unlock_scrim=Mock(),
            main_root=Mock(),
            toggle_sidebar_button=Mock(),
            new_tab_button=Mock(),
            main_menu_button=Mock(),
            tool_launcher=Mock(),
            unlock_password_entry=Mock(),
            unlock_error_label=Mock(),
        )
        window.unlock_password_entry.get_text.return_value = "synthetic-password"
        window.schedule_startup_local_terminal = MethodType(
            self.TermiaWindow.schedule_startup_local_terminal,
            window,
        )
        window.hide_unlock_panel = MethodType(
            self.TermiaWindow.hide_unlock_panel,
            window,
        )
        window.set_unlock_header_actions_sensitive = MethodType(
            self.TermiaWindow.set_unlock_header_actions_sensitive,
            window,
        )
        return window

    def test_unlock_panel_is_shown_inside_the_main_window(self) -> None:
        window = self.window(open_on_startup=True)

        result = self.TermiaWindow.request_unlock_connections(window)

        window.unlock_panel.set_visible.assert_called_once_with(True)
        window.unlock_scrim.set_visible.assert_called_once_with(True)
        window.main_root.set_sensitive.assert_called_once_with(False)
        window.toggle_sidebar_button.set_sensitive.assert_called_once_with(False)
        window.new_tab_button.set_sensitive.assert_called_once_with(False)
        window.main_menu_button.set_sensitive.assert_called_once_with(False)
        window.unlock_error_label.set_label.assert_called_once_with("synthetic encryption error")
        window.unlock_password_entry.grab_focus.assert_called_once_with()
        self.assertFalse(result)

    def test_cancel_schedules_startup_terminal_in_read_only_mode(self) -> None:
        window = self.window(open_on_startup=True, read_only=True)

        with patch("termia.app.GLib.idle_add") as idle_add:
            self.TermiaWindow.on_unlock_connections_cancelled(
                window,
            )

        window.unlock_panel.set_visible.assert_called_once_with(False)
        window.unlock_scrim.set_visible.assert_called_once_with(False)
        window.main_root.set_sensitive.assert_called_once_with(True)
        window.toggle_sidebar_button.set_sensitive.assert_called_once_with(True)
        window.new_tab_button.set_sensitive.assert_called_once_with(True)
        window.main_menu_button.set_sensitive.assert_called_once_with(True)
        window.toast_label.set_label.assert_called_once_with("connections_locked")
        self.assertEqual(idle_add.call_args_list, [
            call(window.open_startup_local_terminal), call(window.maybe_show_whats_new),
        ])

    def test_cancel_does_not_schedule_disabled_startup_terminal(self) -> None:
        window = self.window(open_on_startup=False, read_only=True)

        with patch("termia.app.GLib.idle_add") as idle_add:
            self.TermiaWindow.on_unlock_connections_cancelled(window)

        idle_add.assert_called_once_with(window.maybe_show_whats_new)

    def test_successful_unlock_schedules_one_startup_terminal(self) -> None:
        window = self.window(open_on_startup=True, unlock_succeeds=True)

        with patch("termia.app.GLib.idle_add") as idle_add:
            self.TermiaWindow.on_unlock_connections_requested(
                window,
            )

        window.store.unlock_connections.assert_called_once_with("synthetic-password")
        window.unlock_panel.set_visible.assert_called_once_with(False)
        window.apply_app_theme.assert_called_once_with()
        window.refresh_translated_chrome.assert_called_once_with()
        window.refresh_list.assert_called_once_with()
        self.assertEqual(idle_add.call_args_list, [
            call(window.open_startup_local_terminal), call(window.maybe_show_whats_new),
        ])
        window.unlock_password_entry.set_text.assert_not_called()

    def test_failed_unlock_keeps_panel_open_and_clears_password(self) -> None:
        window = self.window(open_on_startup=True, unlock_succeeds=False)

        with patch("termia.app.GLib.idle_add") as idle_add:
            self.TermiaWindow.on_unlock_connections_requested(window)

        window.unlock_panel.set_visible.assert_not_called()
        window.unlock_error_label.set_label.assert_called_once_with("unlock_connections_failed")
        window.unlock_password_entry.set_text.assert_called_once_with("")
        window.unlock_password_entry.grab_focus.assert_called_once_with()
        idle_add.assert_not_called()

    def test_startup_callback_does_not_duplicate_an_existing_session(self) -> None:
        opened_sessions: list[object] = []
        window = SimpleNamespace(
            session_registry=opened_sessions,
            on_open_local_terminal=lambda _button: opened_sessions.append(object()),
        )

        first_result = self.TermiaWindow.open_startup_local_terminal(window)
        second_result = self.TermiaWindow.open_startup_local_terminal(window)

        self.assertEqual(len(opened_sessions), 1)
        self.assertFalse(first_result)
        self.assertFalse(second_result)


@unittest.skipUnless(importlib.util.find_spec("gi"), "GTK bindings are unavailable")
class StartupUnlockLayoutTests(unittest.TestCase):
    def setUp(self) -> None:
        from termia.app import Gdk, Gtk, TermiaWindow

        Gtk.init_check()
        if Gdk.Display.get_default() is None:
            self.skipTest("GTK display unavailable")
        self.Gtk = Gtk
        self.host = SimpleNamespace(
            t=lambda key: key,
            on_unlock_connections_requested=Mock(),
            on_unlock_connections_cancelled=Mock(),
        )
        self.overlay = Gtk.Overlay()
        TermiaWindow._build_unlock_panel(self.host, self.overlay)
        self.content = self.host.unlock_panel.get_child()
        self.form = self.content.get_first_child()
        self.actions = self.content.get_last_child()

    def test_action_insets_are_not_added_to_container_padding(self) -> None:
        for side in ("top", "bottom", "start", "end"):
            self.assertEqual(getattr(self.content, f"get_margin_{side}")(), 0)
            self.assertEqual(getattr(self.actions, f"get_margin_{side}")(), 16)
        self.assertEqual(self.content.get_spacing(), 0)
        self.assertEqual(self.actions.get_spacing(), 8)
        self.assertEqual(self.actions.get_halign(), self.Gtk.Align.END)
        self.assertEqual(self.form.get_margin_bottom(), 0)
        self.assertEqual(self.form.get_margin_end(), 16)
        self.assertEqual(self.form.get_last_child(), self.host.unlock_error_label)

    def test_error_row_reserves_space_and_uses_normal_text(self) -> None:
        error = self.host.unlock_error_label
        self.assertTrue(error.get_visible())
        self.assertEqual(error.get_text(), "")
        self.assertFalse(error.has_css_class("error"))
        empty_height = error.measure(self.Gtk.Orientation.VERTICAL, 360).minimum
        self.assertGreater(empty_height, 0)
        for dark in (False, True):
            with self.subTest(dark=dark):
                settings = self.Gtk.Settings.get_default()
                previous = settings.get_property("gtk-application-prefer-dark-theme")
                try:
                    settings.set_property("gtk-application-prefer-dark-theme", dark)
                    error.set_label("Synthetic unlock failure")
                    self.assertFalse(error.has_css_class("error"))
                    self.assertEqual(error.get_color().to_string(),
                                     self.form.get_first_child().get_color().to_string())
                    self.assertEqual(error.measure(self.Gtk.Orientation.VERTICAL, 360).minimum, empty_height)
                finally:
                    settings.set_property("gtk-application-prefer-dark-theme", previous)

    def test_unlock_controls_keep_their_existing_handlers(self) -> None:
        cancel = self.actions.get_first_child()
        unlock = self.actions.get_last_child()
        self.assertEqual(cancel.get_label(), "cancel")
        self.assertEqual(unlock.get_label(), "unlock")
        cancel.emit("clicked")
        unlock.emit("clicked")
        self.host.unlock_password_entry.emit("activate")
        self.host.on_unlock_connections_cancelled.assert_called_once_with(cancel)
        self.assertEqual(self.host.on_unlock_connections_requested.call_args_list,
                         [call(unlock), call(self.host.unlock_password_entry)])
