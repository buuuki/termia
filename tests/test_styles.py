import unittest

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from termia.styles import build_application_css, build_paste_preview_css


class PastePreviewStyleTests(unittest.TestCase):
    def test_preview_scopes_colors_and_escapes_font_names(self):
        css = build_paste_preview_css("pane-a", 'Test "Mono"\\Family', 13.5, "#abcdef", "#102030")
        errors = []
        provider = Gtk.CssProvider()
        provider.connect("parsing-error", lambda _provider, _section, error: errors.append(str(error)))
        provider.load_from_string(css)
        self.assertEqual(errors, [])
        self.assertIn(".termia-terminal-paste-preview.pane-a textview > text", css)
        self.assertIn(r'font-family: "Test \"Mono\"\\Family", monospace', css)
        self.assertIn("font-size: 13.5pt", css)
        self.assertIn("background: #102030; color: #abcdef", css)


class SplitSeparatorStyleTests(unittest.TestCase):
    def test_visual_line_is_independent_from_the_drag_handle(self) -> None:
        css = build_application_css("#202020", "#008712", 1).decode()

        self.assertIn(".termia-split-pane.horizontal > separator", css)
        self.assertIn("min-width: 1px; margin: 0 -4px; padding: 0 4px", css)
        self.assertIn("background-size: 1px 100%", css)
        self.assertIn(".termia-split-pane.vertical > separator", css)
        self.assertIn("min-height: 1px; margin: -8px 0 0; padding: 8px 0 0", css)
        self.assertIn("background-size: 100% 1px; background-position: bottom", css)
        self.assertIn("background-image: linear-gradient(#008712, #008712)", css)
        self.assertIn(".termia-status-summary label, .termia-status-metadata label { min-width: 0; }", css)
        self.assertIn(
            ".termia-add-icon-badge { background: @theme_bg_color; border-radius: 999px; }",
            css,
        )

    def test_configured_thickness_expands_the_handle_when_needed(self) -> None:
        css = build_application_css("#202020", "#008712", 8).decode()

        self.assertIn("min-width: 8px", css)
        self.assertIn("min-height: 8px", css)
        self.assertIn("background-size: 8px 100%", css)
        self.assertIn("background-size: 100% 8px", css)

    def test_notes_editor_has_dark_default_background_and_border(self) -> None:
        css = build_application_css("#202020", "#008712", 1).decode()

        self.assertIn(
            ".termia-notes-editor { border: 1px solid @borders; border-radius: 8px; "
            "background-color: #001b33; }",
            css,
        )
        self.assertIn(
            ".termia-notes-editor textview { color: #ffffff; "
            "background-color: #001b33; }",
            css,
        )
        self.assertIn(
            ".termia-notes-editor textview text { background-color: #001b33; }",
            css,
        )

    def test_application_modes_leave_menu_and_properties_surfaces_to_gtk(self) -> None:
        css = build_application_css("#202020", "#008712", 1).decode()

        self.assertNotIn("termia_menu_bg", css)
        self.assertNotIn("termia-menu-popover > contents", css)
        self.assertNotIn("termia-menu-panel {", css)
        self.assertNotIn("window.termia-note-properties", css)

    def test_required_marker_uses_theme_colors(self) -> None:
        css = build_application_css("#202020", "#008712", 1).decode()

        self.assertIn(
            ".termia-required-marker { font-size: 1.2em; font-weight: 700; }",
            css,
        )
        self.assertIn(
            ".termia-required-hint { color: alpha(@theme_fg_color, 0.8); }",
            css,
        )
        self.assertNotIn("@error_color", css)

    def test_fixed_theme_is_opt_in_and_preserves_terminal_colors(self):
        ordinary = build_application_css("#202020", "#008712", 1)
        for theme in ("system", "light"):
            self.assertEqual(build_application_css("#202020", "#008712", 1, theme), ordinary)
        ordinary_css = ordinary.decode()
        self.assertNotIn(".termia-terminal-pane {", ordinary_css)
        self.assertIn("window:not(.termia-dark-glow) headerbar.termia-main-header", ordinary_css)
        self.assertNotIn("window.termia-dark-glow headerbar", ordinary_css)
        self.assertNotIn(".termia-menu-popover modelbutton", ordinary_css)
        css = build_application_css("#202020", "#008712", 1, "dark_glow").decode()
        self.assertIn("window.termia-dark-glow", css)
        self.assertIn("border-radius: 10px", css)
        self.assertIn("background-color: #182231", css)
        self.assertIn(
            "window.termia-dark-glow .termia-terminal-pane vte-terminal { padding: 6px 8px; }",
            css,
        )
        terminal_rules = [rule for rule in css.split("}") if "vte-terminal" in rule]
        self.assertTrue(all("color" not in rule for rule in terminal_rules))
        self.assertNotIn("backdrop-filter", css)

    def test_dark_theme_shares_menu_highlight_with_dropdown_selection(self):
        css = build_application_css("#202020", "#008712", 1, "dark").decode()
        highlight_rules = [rule for rule in css.split("}") if "background-color: #424242;" in rule]
        self.assertEqual(len(highlight_rules), 1)
        rule = highlight_rules[0]
        self.assertIn("popover.termia-menu-popover button:hover", rule)
        self.assertIn("popover.termia-menu-popover modelbutton:hover", rule)
        self.assertIn("popover.termia-menu-popover modelbutton:selected", rule)
        self.assertIn("menubutton.termia-status-options > popover modelbutton:selected", rule)
        self.assertIn("dropdown.termia-choice popover listview > row.activatable:selected", rule)
        for theme in ("system", "light", "dark_glow"):
            with self.subTest(theme=theme):
                other_css = build_application_css("#202020", "#008712", 1, theme).decode()
                self.assertNotIn("background-color: #424242;", other_css)

    def test_application_css_parses_without_errors(self):
        for theme, border_color in (
            ("system", "#55BAC9"), ("dark", "#55BAC9"),
            ("dark_glow", "#55BAC9"), ("dark_glow", "#e38dce"),
        ):
            with self.subTest(theme=theme, border_color=border_color):
                provider = Gtk.CssProvider()
                errors = []
                provider.connect("parsing-error", lambda _provider, _section, error, collected=errors: collected.append(str(error)))
                provider.load_from_string(build_application_css(
                    "#202020", "#008712", 1, theme, dark_glow_border_color=border_color,
                ).decode())
                self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
