import shutil
import subprocess
import unittest
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

from termia.choice_widgets import choice_id, choice_text, select_choice
from termia.config_io import connection_records
from termia.connection_dialogs import ConnectionDialogsMixin
from termia.dialog_window import DialogWindow
from termia.i18n import translate_key
from termia.models import (
    LocalTerminalProfile,
    Server,
    StoreData,
    TerminalAppearance,
    TerminalSettings,
)
from termia.prompt_preferences import (
    PromptPreferencesMixin,
    combined_terminal_preview_markup,
)
from termia.terminal_appearances import new_terminal_appearance
from termia.terminal_config import rgba_to_hex
from termia.terminal_preferences import (
    TerminalAppearanceDraft,
    TerminalPreferencesMixin,
)
from termia.terminal_sessions import TerminalSessionsMixin

DEFAULT_CONTROLS = {
    "font_family": "Monospace",
    "font_size": 13,
    "foreground": "rgb(221,221,221)",
    "background": "rgb(17,17,17)",
    "split_separator_color": "rgb(51,102,153)",
    "split_separator_thickness": 2,
    "show_session_status_bar": False,
    "show_status_bar_button": True,
    "prompt_enabled": True,
    "prompt_template": r"\u@\h:\w\$ ",
    "prompt_datetime": "none",
    "prompt_color": "#336699",
}


class PreferencesHost(TerminalPreferencesMixin, PromptPreferencesMixin, TerminalSessionsMixin, Gtk.Window):
    t = staticmethod(lambda key: key)
    ensure_writable = staticmethod(lambda: True)

    def add_dialog_action_buttons(self, dialog, label):
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(label, Gtk.ResponseType.OK)


class TerminalPreferencesTests(unittest.TestCase):
    def find_dialog(self, parent):
        dialog = next(window for window in Gtk.Window.list_toplevels()
                      if isinstance(window, DialogWindow) and window.get_transient_for() is parent)
        self.addCleanup(dialog.destroy)
        return dialog

    def test_enter_in_appearance_name_field_creates_and_selects_it(self):
        xdotool = shutil.which("xdotool")
        if xdotool is None:
            self.skipTest("GTK keyboard test requires xdotool")
        gi.require_version("GdkX11", "4.0")
        from gi.repository import GdkX11

        if not isinstance(Gdk.Display.get_default(), GdkX11.X11Display):
            self.skipTest("GTK keyboard test requires an X11 display")

        host = PreferencesHost()
        host.store = SimpleNamespace(data=StoreData(
            terminal_appearances=[TerminalAppearance("staging", "Staging", "#ffddcc", "#223344")],
        ))
        self.addCleanup(host.destroy)
        host.present()
        host.on_terminal_settings(None)
        preferences = self.find_dialog(host)
        frame = preferences.get_content_area().get_first_child().get_first_child()
        grid = frame.get_child()
        choice = grid.get_child_at(1, 0)
        select_choice(choice, "staging")
        self.assertEqual(choice_text(choice), "Staging")
        self.assertEqual(rgba_to_hex(grid.get_child_at(1, 2).get_rgba()), "#ffddcc")
        self.assertEqual(rgba_to_hex(grid.get_child_at(3, 2).get_rgba()), "#223344")
        grid.get_child_at(2, 0).get_first_child().emit("clicked")
        name_dialog = self.find_dialog(preferences)
        name = name_dialog.get_content_area().get_first_child()
        self.assertIs(name_dialog.get_default_widget(), name_dialog.get_widget_for_response(Gtk.ResponseType.OK))
        name.set_text(" Default ")
        name_dialog.get_widget_for_response(Gtk.ResponseType.OK).emit("clicked")
        self.assertTrue(name_dialog.get_visible())
        self.assertEqual(choice.get_model().get_n_items(), 2)
        self.assertEqual(name.get_next_sibling().get_label(), "terminal_appearance_reserved_name")
        name.set_text("Production")
        focus = name_dialog.get_focus()
        self.assertTrue(focus is name or (focus is not None and focus.is_ancestor(name)))

        loop = GLib.MainLoop()
        choice.connect("notify::selected", lambda *_: loop.quit())
        guard = GLib.timeout_source_new(1500)
        guard.set_callback(lambda *_: loop.quit())
        guard.attach(loop.get_context())
        self.addCleanup(guard.destroy)
        context = loop.get_context()
        while context.pending():
            context.iteration(False)
        xid = GdkX11.X11Surface.get_xid(name_dialog.get_surface())
        subprocess.run(
            [xdotool, "windowfocus", str(xid), "key", "--clearmodifiers", "Return"],
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=5,
        )
        if choice_text(choice) != "Production":
            loop.run()
        self.assertEqual(choice_text(choice), "Production")
        self.assertEqual(choice.get_model().get_n_items(), 3)
        self.assertFalse(name_dialog.get_visible())

    def test_scoped_editor_applies_or_saves_without_editing_shared_settings(self):
        staged = TerminalAppearance("staging", "Staging", background="#223344", font_size=16)
        production = TerminalAppearance("prod", "Production", background="#661122", font_size=18)
        for action in ("apply", "apply_default", "apply_profile", "edit_profile", "save_profile"):
            with self.subTest(action=action):
                host = PreferencesHost()
                self.addCleanup(host.destroy)
                profile = LocalTerminalProfile("local", "Shell", terminal_appearance_id=staged.id)
                host.store = SimpleNamespace(
                    data=StoreData(local_terminals=[profile], terminal_appearances=[staged, production]),
                    save_terminal_appearances=Mock(),
                    update_terminal_settings=Mock(),
                )

                host.store.save_terminal_appearances.side_effect = partial(
                    setattr, host.store.data, "terminal_appearances",
                )
                host.apply_pane_appearance = Mock()
                host.set_pane_appearance = Mock(wraps=host.set_pane_appearance)
                pane = SimpleNamespace(
                    appearance_profile_id=None, appearance_override=None, retired=False,
                    server_id=None, local_profile_id=profile.id,
                    status_bar=Gtk.Box(visible=False), status_bar_visibility_before_completion=None,
                )
                host.present()
                host.on_terminal_settings(None, pane=pane)
                preferences = self.find_dialog(host)
                frame = preferences.get_content_area().get_first_child().get_first_child()
                self.assertEqual(frame.get_label(), "terminal_appearance_scope")
                grid = frame.get_child()
                self.assertEqual(grid.get_child_at(0, 0).get_label(), "terminal_appearance_profile_short")
                save = grid.get_child_at(2, 0)
                self.assertEqual(save.get_label(), "terminal_appearance_save_as")
                choice = grid.get_child_at(1, 0)
                self.assertEqual(choice_text(choice), "Staging")
                size = grid.get_child_at(3, 1)
                self.assertEqual(size.get_value_as_int(), 16)
                self.assertFalse(grid.get_child_at(1, 3).get_sensitive())
                self.assertFalse(frame.get_next_sibling().get_sensitive())
                background = grid.get_child_at(3, 2)
                self.assertEqual(rgba_to_hex(background.get_rgba()), "#223344")
                select_choice(choice, "")
                self.assertEqual(size.get_value_as_int(), host.store.data.terminal.font_size)
                select_choice(choice, "profile:prod")
                self.assertEqual(choice_text(choice), "Production")
                self.assertEqual(size.get_value_as_int(), 18)
                self.assertEqual(rgba_to_hex(background.get_rgba()), "#661122")
                if action == "apply":
                    select_choice(choice, "profile:staging")
                    self.assertEqual(size.get_value_as_int(), 16)
                    self.assertEqual(rgba_to_hex(background.get_rgba()), "#223344")
                elif action == "apply_default":
                    select_choice(choice, "")
                host.set_pane_appearance.assert_not_called()
                if action in ("apply", "edit_profile", "save_profile"):
                    size.set_value(19)
                expected_size = size.get_value_as_int()

                cancel = preferences.get_widget_for_response(Gtk.ResponseType.CANCEL)
                apply = preferences.get_widget_for_response(Gtk.ResponseType.OK)
                self.assertIs(cancel.get_next_sibling(), apply)
                if action == "save_profile":
                    save.emit("clicked")
                    name_dialog = self.find_dialog(preferences)
                    name = name_dialog.get_content_area().get_first_child()
                    create = name_dialog.get_widget_for_response(Gtk.ResponseType.OK)
                    name.set_text("Per defecte")
                    create.emit("clicked")
                    self.assertTrue(name_dialog.get_visible())
                    self.assertEqual(name.get_next_sibling().get_label(), "terminal_appearance_reserved_name")
                    host.store.save_terminal_appearances.assert_not_called()
                    name.set_text("My terminal")
                    create.emit("clicked")
                    host.store.save_terminal_appearances.assert_called_once()
                    *existing, saved = host.store.save_terminal_appearances.call_args.args[0]
                    self.assertEqual(existing, [staged, production])
                    self.assertEqual((saved.name, saved.font_size, saved.background), ("My terminal", 19, "#661122"))
                    self.assertIsNone(saved.prompt_template)
                    self.assertIsNone(saved.font_family)
                    self.assertIsNone(saved.show_session_status_bar)
                    self.assertIsNone(saved.show_status_bar_button)
                    self.assertIsNone(saved.foreground)
                    host.store.data.terminal.foreground = "#abcdef"
                    self.assertEqual(host.pane_editor_settings(saved).foreground, "#abcdef")
                    expected_choice = f"profile:{saved.id}"
                    host.set_pane_appearance.assert_called_once_with(pane, {}, profile_id=saved.id)
                else:
                    apply.emit("clicked")
                    host.store.save_terminal_appearances.assert_not_called()
                    if action == "apply":
                        expected_choice = "custom"
                        host.set_pane_appearance.assert_called_once_with(pane, {"font_size": 19})
                    elif action == "apply_default":
                        expected_choice = ""
                        host.set_pane_appearance.assert_called_once_with(pane, {}, profile_id="")
                    elif action == "apply_profile":
                        expected_choice = "profile:prod"
                        host.set_pane_appearance.assert_called_once_with(pane, {}, profile_id="prod")
                    else:
                        expected_choice = "custom"
                        host.set_pane_appearance.assert_called_once_with(pane, {"font_size": 19}, profile_id="prod")
                host.store.update_terminal_settings.assert_not_called()
                self.assertEqual(profile.terminal_appearance_id, staged.id)
                self.assertFalse(preferences.get_visible())

                host.on_terminal_settings(None, pane=pane)
                reopened = self.find_dialog(host)
                grid = reopened.get_content_area().get_first_child().get_first_child().get_child()
                self.assertEqual(choice_id(grid.get_child_at(1, 0)), expected_choice)
                self.assertEqual(grid.get_child_at(3, 1).get_value_as_int(), expected_size)
                if action == "edit_profile":
                    select_choice(grid.get_child_at(1, 0), "profile:prod")
                    reopened.get_widget_for_response(Gtk.ResponseType.OK).emit("clicked")
                    self.assertIsNone(pane.appearance_override)
                    self.assertIs(host.pane_visual_appearance(pane), production)

    def test_save_custom_pane_keeps_profile_and_pane_overrides_while_inheriting_defaults(self):
        host = PreferencesHost()
        self.addCleanup(host.destroy)
        source = TerminalAppearance("prod", "Production", background="#661122", font_size=20)
        host.store = SimpleNamespace(
            data=StoreData(terminal_appearances=[source]), save_terminal_appearances=Mock(),
        )
        host.apply_pane_appearance = Mock()
        pane = SimpleNamespace(
            appearance_profile_id=source.id, appearance_override=TerminalAppearance("", "", font_size=21),
            retired=False, status_bar=Gtk.Box(visible=True), status_bar_visibility_before_completion=None,
        )
        host.present()
        host.on_terminal_settings(None, pane=pane)
        editor = self.find_dialog(host)
        grid = editor.get_content_area().get_first_child().get_first_child().get_child()
        grid.get_child_at(2, 0).emit("clicked")
        dialog = self.find_dialog(editor)
        dialog.get_content_area().get_first_child().set_text("Custom size")
        dialog.response(Gtk.ResponseType.OK)

        original, saved = host.store.save_terminal_appearances.call_args.args[0]
        self.assertEqual(original, source)
        self.assertEqual(saved, TerminalAppearance(
            saved.id, "Custom size", background=source.background, font_size=21, show_session_status_bar=True,
        ))
        self.assertEqual(pane.appearance_profile_id, saved.id)
        self.assertIsNone(pane.appearance_override)

    def test_create_reserves_builtin_appearance_names_in_all_languages(self):
        for name in (" DEFAULT ", "POR  DEFECTO", "Per defecte", " Custom ", "Personalizada", "Personalitzada"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "terminal_appearance_reserved_name"):
                new_terminal_appearance(name, [])

    def test_delete_appearance_stays_in_the_draft_until_save(self):
        appearance = TerminalAppearance("prod", "Production")
        for response in (Gtk.ResponseType.CANCEL, Gtk.ResponseType.OK):
            with self.subTest(response=response):
                host = PreferencesHost()
                self.addCleanup(host.destroy)
                host.t = lambda key: translate_key(key, "en")
                host.store = SimpleNamespace(
                    data=StoreData(
                        terminal_appearances=[appearance],
                        servers=[Server("ssh", "Remote", "example.invalid", "synthetic",
                                        terminal_appearance_id=appearance.id)],
                        local_terminals=[LocalTerminalProfile("local", "Shell", terminal_appearance_id=appearance.id)],
                    ),
                    save_terminal_appearances=Mock(),
                )
                host.confirm_terminal_appearance_action = Mock()
                host.apply_terminal_settings_to_open_tabs = Mock()
                host.toast_label = Mock()
                host.on_terminal_settings(None)
                dialog = self.find_dialog(host)
                grid = dialog.get_content_area().get_first_child().get_first_child().get_child()
                choice = grid.get_child_at(1, 0)
                delete = grid.get_child_at(2, 0).get_last_child()
                self.assertFalse(delete.get_sensitive())
                select_choice(choice, appearance.id)
                self.assertTrue(delete.get_sensitive())
                delete.emit("clicked")
                _, _, detail, confirm = host.confirm_terminal_appearance_action.call_args.args
                self.assertIn("Production", detail)
                self.assertIn("SSH connections: 1", detail)
                self.assertIn("Saved local terminals: 1", detail)
                confirm()
                self.assertEqual(choice_id(choice), "")
                self.assertFalse(select_choice(choice, appearance.id))
                host.store.save_terminal_appearances.assert_not_called()
                dialog.get_widget_for_response(response).emit("clicked")
                if response == Gtk.ResponseType.OK:
                    host.store.save_terminal_appearances.assert_called_once_with([])
                    host.apply_terminal_settings_to_open_tabs.assert_called_once_with()
                else:
                    host.store.save_terminal_appearances.assert_not_called()

    def test_reset_previews_only_font_and_active_theme_colors_until_save(self):
        host = PreferencesHost()
        self.addCleanup(host.destroy)
        settings = TerminalSettings(
            font_size=22, foreground="#dddddd", background="#111111",
            split_separator_thickness=3, show_status_bar_button=False, prompt_enabled=False,
        )
        host.store = SimpleNamespace(
            data=StoreData(terminal=settings),
            update_terminal_settings=Mock(),
        )
        host.confirm_terminal_appearance_action = Mock()
        host.apply_terminal_settings_to_open_tabs = Mock()
        host.install_tree_styles = Mock()
        host.toast_label = Mock()
        host.on_terminal_settings(None)
        dialog = self.find_dialog(host)
        grid = dialog.get_content_area().get_first_child().get_first_child().get_child()
        grid.get_child_at(0, 10).emit("clicked")
        host.confirm_terminal_appearance_action.call_args.args[-1]()
        self.assertEqual(grid.get_child_at(3, 1).get_value_as_int(), TerminalSettings().font_size)
        self.assertEqual(rgba_to_hex(grid.get_child_at(3, 2).get_rgba()), TerminalSettings().background)
        host.store.update_terminal_settings.assert_not_called()
        dialog.get_widget_for_response(Gtk.ResponseType.OK).emit("clicked")
        changes = host.store.update_terminal_settings.call_args.kwargs
        self.assertEqual(changes["split_separator_thickness"], 3)
        self.assertFalse(changes["show_status_bar_button"])
        self.assertFalse(changes["prompt_enabled"])
        self.assertIsNone(changes["terminal_appearances"])

    def test_legacy_named_default_keeps_assignment_and_is_distinguishable(self):
        _, servers, _, appearances, invalid = connection_records({
            "terminal_appearances": [{"id": "legacy", "name": "Default", "font_size": 16}],
            "servers": [{
                "id": "server", "name": "Synthetic", "host": "example.invalid", "user": "test",
                "terminal_appearance_id": "legacy",
            }],
        })
        self.assertFalse(invalid)
        self.assertEqual(servers[0].terminal_appearance_id, "legacy")
        self.assertEqual(appearances[0].name, "Default")
        host = SimpleNamespace(
            store=SimpleNamespace(data=SimpleNamespace(terminal_appearances=appearances)),
            t=lambda key: translate_key(key, "en"),
        )
        choice = ConnectionDialogsMixin.build_terminal_appearance_choice(host, servers[0].terminal_appearance_id)
        self.assertEqual(choice_text(choice), "Default (saved profile)")
        select_choice(choice, "")
        self.assertEqual(choice_text(choice), "Default")

    def test_switching_appearances_keeps_default_and_named_edits_separate(self):
        production = TerminalAppearance("prod", "Production", "#ffffff", "#660000")
        draft = TerminalAppearanceDraft(DEFAULT_CONTROLS, [production])
        draft.displayed = draft.select("prod")
        draft.capture({**draft.displayed, "font_size": 10, "prompt_datetime": "time"})
        self.assertEqual(draft.select(""), DEFAULT_CONTROLS)
        draft.capture({**DEFAULT_CONTROLS, "font_family": "Other font"})
        production_values = draft.select("prod")
        self.assertEqual(production_values["font_family"], "Other font")
        self.assertEqual(production_values["font_size"], 10)
        self.assertEqual(production_values["prompt_datetime"], "time")
        changes = draft.changes([production])
        self.assertIsNone(changes[0].font_family)
        self.assertIsNone(changes[0].prompt_template)
        with self.assertRaises(ValueError):
            draft.changes([])
        self.assertEqual(production.background, "#660000")

    def test_saving_a_named_profile_leaves_default_settings_untouched(self):
        production = TerminalAppearance("prod", "Production")
        draft = TerminalAppearanceDraft(DEFAULT_CONTROLS, [production])
        draft.displayed = draft.select("prod")
        host = SimpleNamespace(
            store=SimpleNamespace(
                update_terminal_settings=Mock(),
                save_terminal_appearances=Mock(),
                data=SimpleNamespace(terminal_appearances=[production]),
            ),
            apply_terminal_settings_to_open_tabs=Mock(), install_tree_styles=Mock(),
            toast_label=Mock(), t=lambda key: key,
        )
        TerminalPreferencesMixin.on_terminal_settings_response(
            host, Mock(), Gtk.ResponseType.OK,
            lambda: {
                **draft.displayed, "font_size": 10, "show_session_status_bar": True, "prompt_enabled": False,
            },
            draft, Mock(),
        )
        host.store.update_terminal_settings.assert_not_called()
        host.store.save_terminal_appearances.assert_called_once_with([
            TerminalAppearance("prod", "Production", font_size=10, show_session_status_bar=True, prompt_enabled=False),
        ])
        host.apply_terminal_settings_to_open_tabs.assert_called_once_with()
        host.install_tree_styles.assert_not_called()

    def test_shared_preview_combines_prompt_command_output_and_ansi_colors(self) -> None:
        markup = combined_terminal_preview_markup(
            prompt_enabled=True,
            prompt_template=r"custom \$ ",
            prompt_datetime_id="none",
            prompt_color="#abcdef",
            command_text='printf "<preview>"',
            output_text="preview output",
            ansi_palette=[f"#{index:06x}" for index in range(16)],
        )

        self.assertIn('foreground="#abcdef"', markup)
        self.assertIn("custom $", markup)
        self.assertIn("&lt;preview&gt;", markup)
        self.assertIn("preview output", markup)
        self.assertEqual(markup.count("●"), 8)

    def test_disabled_prompt_preview_uses_default_shell_prompt(self) -> None:
        markup = combined_terminal_preview_markup(
            prompt_enabled=False,
            prompt_template="custom prompt",
            prompt_datetime_id="both",
            prompt_color="#abcdef",
            command_text="command",
            output_text="output",
            ansi_palette=[],
        )

        self.assertIn("usuario@servidor", markup)
        self.assertNotIn("custom prompt", markup)

    def test_combined_save_persists_prompt_and_applies_only_appearance_live(self) -> None:
        host = SimpleNamespace(
            store=SimpleNamespace(update_terminal_settings=Mock(),
                                  data=SimpleNamespace(terminal_appearances=[])),
            apply_terminal_settings_to_open_tabs=Mock(),
            install_tree_styles=Mock(),
            toast_label=SimpleNamespace(set_label=Mock()),
            t=lambda key: key,
        )
        dialog = SimpleNamespace(destroy=Mock())
        TerminalPreferencesMixin.on_terminal_settings_response(
            host, dialog, Gtk.ResponseType.OK,
            lambda: {**DEFAULT_CONTROLS, "font_size": 12, "prompt_datetime": "time"},
            TerminalAppearanceDraft(DEFAULT_CONTROLS, []), Mock(),
        )

        saved = host.store.update_terminal_settings.call_args.kwargs
        self.assertTrue(saved["prompt_enabled"])
        self.assertIn(r"[\A]", saved["prompt_template"])
        self.assertEqual(saved["prompt_color"], "#336699")
        self.assertFalse(saved["show_session_status_bar"])
        self.assertTrue(saved["show_status_bar_button"])
        host.apply_terminal_settings_to_open_tabs.assert_called_once_with()
        host.install_tree_styles.assert_called_once_with()
        dialog.destroy.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
