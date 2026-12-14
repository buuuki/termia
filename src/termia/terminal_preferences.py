# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .choice_widgets import (
    append_choice,
    append_choice_text,
    choice_id,
    choice_text,
    clear_choices,
    constrain_choice,
    select_choice,
    text_choice,
)
from .constants import (
    DEFAULT_PROMPT_COLOR,
    DEFAULT_SPLIT_SEPARATOR_COLOR,
    DEFAULT_SPLIT_SEPARATOR_THICKNESS,
    DEFAULT_TERMINAL_BACKGROUND,
    DEFAULT_TERMINAL_FOREGROUND,
    MAX_SPLIT_SEPARATOR_THICKNESS,
    PROMPT_PRESETS,
    TERMINAL_PALETTES,
)
from .dialog_window import DialogWindow
from .models import AppSettings, TerminalAppearance, TerminalSettings
from .prompt_preferences import combined_terminal_preview_markup
from .stores import ReadOnlyStoreError, apply_terminal_theme_colors
from .terminal_appearances import (
    TERMINAL_APPEARANCE_FIELDS,
    new_terminal_appearance,
    terminal_appearance_name_for_display,
    terminal_appearance_overrides,
)
from .terminal_config import (
    parse_color,
    prompt_template_with_datetime,
    rgba_to_hex,
    split_prompt_datetime_template,
)
from .ui_state import TerminalPane

PANE_APPEARANCE_FIELDS = (
    "font_family", "font_size", "foreground", "background",
    "show_session_status_bar", "show_status_bar_button",
)
CUSTOM_PANE_APPEARANCE_ID = "custom"


class TerminalAppearanceDraft:
    def __init__(self, defaults: dict, appearances: list[TerminalAppearance]) -> None:
        self.defaults = defaults.copy()
        self.original_defaults = defaults.copy()
        self.displayed = defaults.copy()
        self.original = appearances.copy()
        self.appearances = {appearance.id: appearance for appearance in appearances}
        self.selected = ""

    def capture(self, values: dict) -> None:
        if self.selected:
            appearance = self.appearances[self.selected]
            changes = {}
            for name in TERMINAL_APPEARANCE_FIELDS:
                value = values[name]
                if value == self.displayed[name]:
                    continue
                if value == self.defaults[name]:
                    value = None
                elif name in {"foreground", "background"}:
                    value = rgba_to_hex(parse_color(value, self.defaults[name]))
                changes[name] = value
            if changes:
                self.appearances[self.selected] = replace(appearance, **changes)
        else:
            self.defaults = values.copy()
        self.displayed = values.copy()

    def select(self, appearance_id: str) -> dict:
        self.selected = appearance_id
        return {**self.defaults, **terminal_appearance_overrides(self.appearances.get(appearance_id))}

    def changes(self, current: list[TerminalAppearance]) -> list[TerminalAppearance] | None:
        appearances = list(self.appearances.values())
        if appearances == self.original:
            return None
        if current != self.original:
            raise ValueError("Saved terminal appearances changed")
        return appearances


class TerminalPreferencesMixin:
    def on_terminal_settings(
        self,
        _button: Gtk.Button | None,
        parent: Gtk.Window | None = None,
        *,
        pane: TerminalPane | None = None,
    ) -> None:
        if pane is None and not self.ensure_writable():
            return
        owner = parent if parent is not None else self
        dialog = DialogWindow(title=self.t("terminal"), transient_for=owner, modal=True)
        dialog.set_resizable(True)
        dialog.set_default_size(760, 620)
        self.add_dialog_action_buttons(dialog, self.t("save" if pane is None else "terminal_appearance_apply"))

        settings = self.store.data.terminal
        status_bar_visible = self.store.data.app.show_session_status_bar
        initial_appearance_choice = ""
        if pane is not None:
            appearance = self.pane_visual_appearance(pane)
            if pane.appearance_override is not None:
                initial_appearance_choice = CUSTOM_PANE_APPEARANCE_ID
            elif appearance is not None:
                initial_appearance_choice = f"profile:{appearance.id}"
            settings = self.pane_editor_settings(appearance)
            status_bar_visible = pane.status_bar_visibility_before_completion
            if status_bar_visible is None:
                status_bar_visible = pane.status_bar.get_visible()
        content = dialog.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_spacing(10)
        preferences_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.append(preferences_box)
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        grid.set_margin_top(8)
        grid.set_margin_bottom(8)
        grid.set_margin_start(10)
        grid.set_margin_end(10)

        font_combo = text_choice()
        font_combo.set_halign(Gtk.Align.START)
        font_families = self.terminal_font_families()
        for font_family in font_families:
            append_choice_text(font_combo, font_family)
        active_font = self.resolved_terminal_font_family(settings.font_family)
        font_combo.set_selected(font_families.index(active_font) if active_font in font_families else 0)
        font_size_spin = Gtk.SpinButton.new_with_range(6, 72, 1)
        font_size_spin.set_value(settings.font_size)
        font_size_spin.set_width_chars(4)
        font_size_spin.set_halign(Gtk.Align.START)

        foreground_button = Gtk.ColorButton()
        foreground_button.set_halign(Gtk.Align.START)
        foreground_button.set_rgba(parse_color(settings.foreground, DEFAULT_TERMINAL_FOREGROUND))
        foreground_button.set_title(self.t("foreground"))
        background_button = Gtk.ColorButton()
        background_button.set_halign(Gtk.Align.START)
        background_button.set_rgba(parse_color(settings.background, DEFAULT_TERMINAL_BACKGROUND))
        background_button.set_title(self.t("background"))
        appearance_choice = text_choice()
        constrain_choice(appearance_choice, 14, 24)
        appearance_choice.set_halign(Gtk.Align.START)
        dropdown_width = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        dropdown_width.add_widget(font_combo)
        dropdown_width.add_widget(appearance_choice)
        appearance_title = self.t("terminal_appearance_profile" if pane is None else "terminal_appearance_profile_short")
        appearance_choice.update_property([Gtk.AccessibleProperty.LABEL], [appearance_title])
        if initial_appearance_choice == CUSTOM_PANE_APPEARANCE_ID:
            append_choice(appearance_choice, CUSTOM_PANE_APPEARANCE_ID, self.t("terminal_appearance_current"))
        saved_appearances = self.store.data.terminal_appearances

        def append_saved_appearances(appearances):
            append_choice(appearance_choice, "", self.t("terminal_appearance_default"))
            for appearance in sorted(appearances, key=lambda item: item.name.casefold()):
                appearance_id = appearance.id if pane is None else f"profile:{appearance.id}"
                label = terminal_appearance_name_for_display(appearance.name, self.t)
                append_choice(appearance_choice, appearance_id, label)

        append_saved_appearances(saved_appearances)
        select_choice(appearance_choice, initial_appearance_choice)
        new_appearance_key = "terminal_appearance_new" if pane is None else "terminal_appearance_save_as"

        def create_appearance(*_args):
            name_dialog = DialogWindow(title=self.t(new_appearance_key), transient_for=dialog, modal=True)
            self.add_dialog_action_buttons(name_dialog, self.t("terminal_appearance_create"))
            name_dialog.set_default_response(Gtk.ResponseType.OK)
            name_content = name_dialog.get_content_area()
            name_content.set_spacing(8)
            for side in ("top", "bottom", "start", "end"):
                getattr(name_content, f"set_margin_{side}")(16)
            name = Gtk.Entry(placeholder_text=self.t("name"), activates_default=True)
            name.update_property([Gtk.AccessibleProperty.LABEL], [self.t("name")])
            error = Gtk.Label(xalign=0, wrap=True, visible=False)
            error.add_css_class("error")
            name_content.append(name)
            name_content.append(error)

            def create(current, response):
                if response != Gtk.ResponseType.OK:
                    current.destroy()
                    return
                existing = self.store.data.terminal_appearances if pane is not None else draft.appearances.values()
                try:
                    appearance = new_terminal_appearance(name.get_text(), existing)
                except ValueError as exc:
                    error.set_text(self.t(str(exc)))
                    error.set_visible(True)
                    name.grab_focus()
                    return
                if pane is None:
                    draft.appearances[appearance.id] = appearance
                    append_choice(appearance_choice, appearance.id, appearance.name)
                    select_choice(appearance_choice, appearance.id)
                elif not pane.retired:
                    appearance = replace(appearance, **pane_profile_values())
                    try:
                        self.store.save_terminal_appearances([*existing, appearance])
                    except ReadOnlyStoreError:
                        error.set_text(self.t("read_only_mode_enabled"))
                        error.set_visible(True)
                        return
                    except (OSError, ValueError):
                        error.set_text(self.t("terminal_appearance_save_failed"))
                        error.set_visible(True)
                        return
                current.destroy()
                if pane is not None:
                    self.set_pane_appearance(pane, {}, profile_id=appearance.id)
                    dialog.destroy()

            name_dialog.connect("response", create)
            name_dialog.present()
            name.grab_focus()

        if pane is None:
            new_appearance = Gtk.Button(icon_name="list-add-symbolic", halign=Gtk.Align.START)
            new_appearance.set_tooltip_text(self.t(new_appearance_key))
            new_appearance.update_property([Gtk.AccessibleProperty.LABEL], [self.t(new_appearance_key)])
            delete_label = self.t("terminal_appearance_delete")
            delete_appearance = Gtk.Button(icon_name="user-trash-symbolic", halign=Gtk.Align.START, sensitive=False)
            delete_appearance.set_tooltip_text(delete_label)
            delete_appearance.update_property([Gtk.AccessibleProperty.LABEL], [delete_label])
            reset_label = self.t("terminal_appearance_reset")
            reset_appearance = Gtk.Button(label=f"{reset_label}…", halign=Gtk.Align.START)
        else:
            new_appearance = Gtk.Button(label=self.t(new_appearance_key), halign=Gtk.Align.START)
        new_appearance.connect("clicked", create_appearance)
        split_separator_color_button = Gtk.ColorButton()
        split_separator_color_button.set_halign(Gtk.Align.START)
        split_separator_color_button.set_rgba(parse_color(settings.split_separator_color, DEFAULT_SPLIT_SEPARATOR_COLOR))
        split_separator_color_button.set_title(self.t("split_separator_color"))
        split_separator_thickness_spin = Gtk.SpinButton.new_with_range(1, MAX_SPLIT_SEPARATOR_THICKNESS, 1)
        split_separator_thickness_spin.set_value(settings.split_separator_thickness or DEFAULT_SPLIT_SEPARATOR_THICKNESS)
        split_separator_thickness_spin.set_width_chars(4)

        preview = Gtk.Label()
        preview.set_use_markup(True)
        preview.set_xalign(0)
        preview.set_margin_top(10)
        preview.set_margin_bottom(10)
        preview.set_margin_start(12)
        preview.set_margin_end(12)
        preview.set_css_classes(["terminal-preview"])
        preview_overlay = Gtk.Overlay()
        preview_overlay.set_hexpand(True)
        preview_overlay.set_child(preview)
        split_preview_line = Gtk.Box()
        split_preview_line.add_css_class("termia-split-preview-line")
        split_preview_line.set_halign(Gtk.Align.END)
        split_preview_line.set_valign(Gtk.Align.FILL)
        split_preview_line.set_margin_top(10)
        split_preview_line.set_margin_bottom(10)
        split_preview_line.set_margin_end(12)
        preview_overlay.add_overlay(split_preview_line)

        preview_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(preview.get_display(), preview_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        split_preview_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            split_preview_line.get_display(), split_preview_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        display = preview.get_display()

        def cleanup_preview_providers(*_args: object) -> None:
            Gtk.StyleContext.remove_provider_for_display(display, preview_provider)
            Gtk.StyleContext.remove_provider_for_display(display, split_preview_provider)

        palette_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        palette_box.set_halign(Gtk.Align.START)
        for palette_name, (foreground, background) in TERMINAL_PALETTES.items():
            palette_button = Gtk.Button(label=palette_name)
            palette_button.set_halign(Gtk.Align.START)
            palette_button.connect(
                "clicked", self.on_terminal_palette_clicked, foreground_button, background_button, foreground, background
            )
            palette_box.append(palette_button)

        rows: list[tuple[str, Gtk.Widget, str, Gtk.Widget]] = [
            (
                self.t("terminal_appearance_font"),
                font_combo,
                self.t("terminal_appearance_size"),
                font_size_spin,
            ),
            (self.t("foreground"), foreground_button, self.t("background"), background_button),
            (
                self.t("split_separator_color"),
                split_separator_color_button,
                self.t("split_separator_thickness"),
                split_separator_thickness_spin,
            ),
        ]
        grid.attach(Gtk.Label(label=appearance_title, xalign=0), 0, 0, 1, 1)
        grid.attach(appearance_choice, 1, 0, 1, 1)
        if pane is None:
            appearance_actions = Gtk.Box(spacing=6, halign=Gtk.Align.START)
            appearance_actions.append(new_appearance)
            appearance_actions.append(delete_appearance)
            grid.attach(appearance_actions, 2, 0, 2, 1)
        else:
            grid.attach(new_appearance, 2, 0, 2, 1)
            split_separator_color_button.set_sensitive(False)
            split_separator_thickness_spin.set_sensitive(False)
        for index, (left_text, left_widget, right_text, right_widget) in enumerate(rows, start=1):
            for column, label_text, widget in (
                (0, left_text, left_widget),
                (2, right_text, right_widget),
            ):
                label = Gtk.Label(label=label_text)
                label.set_xalign(0)
                grid.attach(label, column, index, 1, 1)
                grid.attach(widget, column + 1, index, 1, 1)
        palette_label = Gtk.Label(label=self.t("palettes"))
        palette_label.set_xalign(0)
        palette_row = len(rows) + 1
        grid.attach(palette_label, 0, palette_row, 1, 1)
        grid.attach(palette_box, 1, palette_row, 3, 1)
        show_status_bar = Gtk.CheckButton(label=self.t("show_session_status_bar"))
        show_status_bar.set_active(status_bar_visible)
        show_status_button = Gtk.CheckButton(label=self.t("show_status_bar_button"))
        show_status_button.set_active(settings.show_status_bar_button)
        show_status_button.set_tooltip_text(self.t("show_status_bar_button_hint"))
        preview_title = Gtk.Label(label=self.t("terminal_preview"))
        preview_title.set_xalign(0)
        preview_title.add_css_class("heading")
        split_separator_note = Gtk.Label(label=self.t("terminal_appearance_split_separator_note"))
        split_separator_note.set_xalign(0)
        split_separator_note.set_wrap(True)
        split_separator_note.add_css_class("dim-label")
        for index, widget in enumerate(
            (show_status_bar, show_status_button, preview_title, preview_overlay, split_separator_note),
            start=palette_row + 1,
        ):
            grid.attach(widget, 0, index, 4, 1)
        if pane is None:
            grid.attach(reset_appearance, 0, palette_row + 6, 4, 1)
        frame_title = "terminal_appearance" if pane is None else "terminal_appearance_scope"
        appearance_frame = Gtk.Frame(label=self.t(frame_title))
        appearance_frame.add_css_class("termia-preference-frame")
        appearance_frame.set_child(grid)
        preferences_box.append(appearance_frame)

        prompt_enabled = Gtk.CheckButton(label=self.t("custom_prompt"))
        prompt_enabled.set_active(settings.prompt_enabled)
        prompt_enabled.set_halign(Gtk.Align.START)
        prompt_datetime_id, prompt_base_template = split_prompt_datetime_template(
            settings.prompt_template
        )
        prompt_datetime_combo = text_choice()
        prompt_datetime_combo.set_halign(Gtk.Align.START)
        for option_id in ("none", "time", "time_seconds", "date", "both"):
            append_choice(prompt_datetime_combo, option_id, self.t(f"prompt_datetime_{option_id}"))
        select_choice(prompt_datetime_combo, prompt_datetime_id)
        prompt_template_entry = Gtk.Entry()
        prompt_template_entry.set_hexpand(True)
        prompt_template_entry.set_text(prompt_base_template)
        prompt_template_entry.set_placeholder_text(r"\u@\h:\w\$ ")
        prompt_color_button = Gtk.ColorButton()
        prompt_color_button.set_halign(Gtk.Align.START)
        prompt_color_button.set_rgba(parse_color(settings.prompt_color, DEFAULT_PROMPT_COLOR))
        prompt_color_button.set_title(self.t("prompt_color"))
        prompt_preset_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        prompt_preset_box.set_halign(Gtk.Align.START)
        for preset_name, (template, color) in PROMPT_PRESETS.items():
            preset_button = Gtk.Button(label=preset_name)
            preset_button.set_halign(Gtk.Align.START)
            preset_button.add_css_class("prompt-preset-button")
            preset_button.set_size_request(-1, 24)
            preset_button.connect(
                "clicked",
                self.on_prompt_preset_clicked,
                prompt_template_entry,
                prompt_color_button,
                template,
                color,
            )
            prompt_preset_box.append(preset_button)
        prompt_controls = (
            prompt_datetime_combo,
            prompt_template_entry,
            prompt_color_button,
            prompt_preset_box,
        )
        for prompt_widget in prompt_controls:
            prompt_widget.set_sensitive(prompt_enabled.get_active())
        prompt_enabled.connect(
            "toggled",
            lambda current: [
                widget.set_sensitive(current.get_active()) for widget in prompt_controls
            ],
        )
        prompt_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        prompt_grid.set_margin_top(8)
        prompt_grid.set_margin_bottom(8)
        prompt_grid.set_margin_start(10)
        prompt_grid.set_margin_end(10)
        prompt_grid.attach(prompt_enabled, 0, 0, 4, 1)
        prompt_datetime_label = Gtk.Label(label=self.t("prompt_datetime"))
        prompt_datetime_label.set_xalign(0)
        prompt_grid.attach(prompt_datetime_label, 0, 1, 1, 1)
        prompt_grid.attach(prompt_datetime_combo, 1, 1, 1, 1)
        prompt_color_label = Gtk.Label(label=self.t("prompt_color"))
        prompt_color_label.set_xalign(0)
        prompt_grid.attach(prompt_color_label, 2, 1, 1, 1)
        prompt_grid.attach(prompt_color_button, 3, 1, 1, 1)
        prompt_template_label = Gtk.Label(label=self.t("prompt_template"))
        prompt_template_label.set_xalign(0)
        prompt_grid.attach(prompt_template_label, 0, 2, 1, 1)
        prompt_grid.attach(prompt_template_entry, 1, 2, 3, 1)
        prompt_presets_label = Gtk.Label(label=self.t("prompt_presets"))
        prompt_presets_label.set_xalign(0)
        prompt_grid.attach(prompt_presets_label, 0, 3, 1, 1)
        prompt_grid.attach(prompt_preset_box, 1, 3, 3, 1)
        prompt_note = Gtk.Label(label=self.t("prompt_new_terminals_only"))
        prompt_note.set_xalign(0)
        prompt_note.set_wrap(True)
        prompt_note.add_css_class("dim-label")
        prompt_grid.attach(prompt_note, 0, 4, 4, 1)
        prompt_frame = Gtk.Frame(label=self.t("local_prompt"))
        prompt_frame.add_css_class("termia-preference-frame")
        prompt_frame.set_child(prompt_grid)
        prompt_frame.set_sensitive(pane is None)
        preferences_box.append(prompt_frame)
        save_error = Gtk.Label(xalign=0, wrap=True, visible=False)
        save_error.add_css_class("error")
        preferences_box.append(save_error)

        def read_controls() -> dict:
            return {
                "font_family": self.selected_terminal_font_family(font_combo),
                "font_size": int(font_size_spin.get_value()),
                "foreground": foreground_button.get_rgba().to_string(),
                "background": background_button.get_rgba().to_string(),
                "split_separator_color": split_separator_color_button.get_rgba().to_string(),
                "split_separator_thickness": int(split_separator_thickness_spin.get_value()),
                "show_session_status_bar": show_status_bar.get_active(),
                "show_status_bar_button": show_status_button.get_active(),
                "prompt_enabled": prompt_enabled.get_active(),
                "prompt_template": prompt_template_entry.get_text(),
                "prompt_datetime": choice_id(prompt_datetime_combo) or "none",
                "prompt_color": rgba_to_hex(prompt_color_button.get_rgba()),
            }

        draft = TerminalAppearanceDraft(read_controls(), saved_appearances)

        def read_pane_controls() -> dict:
            values = read_controls()
            values["foreground"] = rgba_to_hex(foreground_button.get_rgba())
            values["background"] = rgba_to_hex(background_button.get_rgba())
            return {field: values[field] for field in PANE_APPEARANCE_FIELDS}

        original_pane_controls = read_pane_controls()
        selected_pane_controls = original_pane_controls

        def pane_profile_values() -> dict:
            choice = choice_id(appearance_choice) or ""
            if choice == initial_appearance_choice:
                source = self.pane_visual_appearance(pane)
            else:
                source = draft.appearances.get(choice.removeprefix("profile:"))
            overrides = terminal_appearance_overrides(source)
            values = read_pane_controls()
            return {
                field: value for field, value in values.items()
                if field in overrides or value != selected_pane_controls[field]
                or (field == "show_session_status_bar" and value != self.store.data.app.show_session_status_bar)
            }

        def on_pane_response(current, response):
            if response == Gtk.ResponseType.OK and pane is not None and not pane.retired:
                choice = choice_id(appearance_choice)
                changes = {
                    field: value for field, value in read_pane_controls().items()
                    if value != selected_pane_controls[field]
                }
                if choice is None or choice == initial_appearance_choice:
                    self.set_pane_appearance(pane, changes)
                else:
                    self.set_pane_appearance(pane, changes, profile_id=choice.removeprefix("profile:"))
            current.destroy()

        def display_visual_settings(values):
            font_family = self.resolved_terminal_font_family(values["font_family"])
            if not select_choice(font_combo, font_family):
                font_combo.set_selected(0)
            font_size_spin.set_value(values["font_size"])
            foreground_button.set_rgba(parse_color(values["foreground"], DEFAULT_TERMINAL_FOREGROUND))
            background_button.set_rgba(parse_color(values["background"], DEFAULT_TERMINAL_BACKGROUND))
            show_status_bar.set_active(values["show_session_status_bar"])
            show_status_button.set_active(values["show_status_bar_button"])

        def select_appearance(*_args):
            appearance_id = choice_id(appearance_choice) or ""
            delete_appearance.set_sensitive(bool(appearance_id))
            reset_appearance.set_visible(not appearance_id)
            if appearance_id == draft.selected:
                return
            draft.capture(read_controls())
            values = draft.select(appearance_id)
            display_visual_settings(values)
            prompt_enabled.set_active(values["prompt_enabled"])
            select_choice(prompt_datetime_combo, values["prompt_datetime"])
            prompt_template_entry.set_text(values["prompt_template"])
            prompt_color_button.set_rgba(parse_color(values["prompt_color"], DEFAULT_PROMPT_COLOR))
            split_separator_color_button.set_sensitive(not appearance_id)
            split_separator_thickness_spin.set_sensitive(not appearance_id)
            draft.displayed = read_controls()

        def delete_selected_appearance(_button):
            appearance_id = draft.selected
            if not appearance_id:
                return
            appearance = draft.appearances[appearance_id]
            data = self.store.data
            detail = self.t("terminal_appearance_delete_detail").format(
                name=appearance.name,
                servers=sum(server.terminal_appearance_id == appearance_id for server in data.servers),
                terminals=sum(terminal.terminal_appearance_id == appearance_id for terminal in data.local_terminals),
            )

            def remove_from_draft():
                select_choice(appearance_choice, "")
                del draft.appearances[appearance_id]
                clear_choices(appearance_choice)
                append_saved_appearances(draft.appearances.values())
                select_choice(appearance_choice, "")

            self.confirm_terminal_appearance_action(dialog, delete_label, detail, remove_from_draft)

        def reset_default_appearance(_button):
            def reset_controls():
                settings = TerminalSettings()
                apply_terminal_theme_colors(AppSettings(theme=self.store.data.app.theme), settings)
                values = read_controls()
                for field in ("font_family", "font_size", "foreground", "background"):
                    values[field] = getattr(settings, field)
                display_visual_settings(values)

            self.confirm_terminal_appearance_action(
                dialog, reset_label, self.t("terminal_appearance_reset_detail"), reset_controls,
            )

        def select_starting_profile(*_args):
            nonlocal selected_pane_controls
            choice = choice_id(appearance_choice)
            if choice is None:
                return
            if choice == initial_appearance_choice:
                display_visual_settings(original_pane_controls)
                selected_pane_controls = original_pane_controls
                return
            appearance = draft.appearances.get(choice.removeprefix("profile:"))
            selected_settings = self.pane_editor_settings(appearance)
            values = {
                field: getattr(selected_settings, field)
                for field in PANE_APPEARANCE_FIELDS
                if field != "show_session_status_bar"
            }
            show_bar = appearance.show_session_status_bar if appearance is not None else None
            values["show_session_status_bar"] = (
                self.store.data.app.show_session_status_bar if show_bar is None else show_bar
            )
            display_visual_settings(values)
            selected_pane_controls = read_pane_controls()

        if pane is None:
            appearance_choice.connect("notify::selected", select_appearance)
            delete_appearance.connect("clicked", delete_selected_appearance)
            reset_appearance.connect("clicked", reset_default_appearance)
        else:
            appearance_choice.connect("notify::selected", select_starting_profile)

        update_preview = lambda *_args: self.update_terminal_preview(
            preview,
            font_combo,
            font_size_spin,
            foreground_button,
            background_button,
            prompt_enabled,
            prompt_datetime_combo,
            prompt_template_entry,
            prompt_color_button,
            preview_provider,
        )
        update_preview()
        self.update_terminal_split_preview(
            split_preview_line, split_separator_color_button, split_separator_thickness_spin, split_preview_provider
        )
        font_combo.connect("notify::selected", update_preview)
        font_size_spin.connect("value-changed", update_preview)
        foreground_button.connect("notify::rgba", update_preview)
        background_button.connect("notify::rgba", update_preview)
        prompt_enabled.connect("toggled", update_preview)
        prompt_datetime_combo.connect("notify::selected", update_preview)
        prompt_template_entry.connect("changed", update_preview)
        prompt_color_button.connect("notify::rgba", update_preview)
        split_separator_color_button.connect(
            "notify::rgba",
            lambda *_args: self.update_terminal_split_preview(split_preview_line, split_separator_color_button, split_separator_thickness_spin, split_preview_provider),
        )
        split_separator_thickness_spin.connect(
            "value-changed",
            lambda *_args: self.update_terminal_split_preview(split_preview_line, split_separator_color_button, split_separator_thickness_spin, split_preview_provider),
        )
        if pane is None:
            dialog.connect(
                "response", self.on_terminal_settings_response, read_controls, draft, save_error,
            )
        else:
            dialog.connect("response", on_pane_response)
        dialog.connect("destroy", cleanup_preview_providers)
        dialog.present()

    def confirm_terminal_appearance_action(
        self, parent: DialogWindow, label: str, detail: str, confirmed: Callable[[], None],
    ) -> None:
        alert = Gtk.AlertDialog(message=label, detail=detail)
        alert.set_buttons([self.t("cancel"), label])
        alert.set_cancel_button(0)
        alert.set_default_button(0)

        def on_response(dialog, result):
            try:
                response = dialog.choose_finish(result)
            except GLib.Error:
                return
            if response == 1 and parent.get_visible():
                confirmed()

        alert.choose(parent, None, on_response)

    def pane_editor_settings(self, appearance: TerminalAppearance | None) -> TerminalSettings:
        settings = self.terminal_settings_for_appearance(appearance)
        runtime = getattr(self, "retron_runtime", None)
        if (
            runtime is not None
            and (appearance is None or appearance.background is None)
            and (background := runtime.terminal_background()) is not None
        ):
            return replace(settings, background=background["background_color"])
        return settings

    def on_terminal_palette_clicked(
        self,
        _button: Gtk.Button,
        foreground_button: Gtk.ColorButton,
        background_button: Gtk.ColorButton,
        foreground: str,
        background: str,
    ) -> None:
        foreground_button.set_rgba(parse_color(foreground, DEFAULT_TERMINAL_FOREGROUND))
        background_button.set_rgba(parse_color(background, DEFAULT_TERMINAL_BACKGROUND))

    def terminal_font_families(self) -> list[str]:
        families = [family.get_name() for family in self.get_pango_context().list_families() if family.is_monospace()]
        names = sorted(set(families), key=str.lower)
        if "Monospace" not in names:
            names.insert(0, "Monospace")
        return names or ["Monospace"]

    def resolved_terminal_font_family(self, preferred: str) -> str:
        font_families = self.terminal_font_families()
        if preferred in font_families:
            return preferred
        for fallback in ("JetBrains Mono", "Ubuntu Mono", "Monospace"):
            if fallback in font_families:
                return fallback
        return font_families[0] if font_families else "Monospace"

    def selected_terminal_font_family(self, font_combo: Gtk.DropDown) -> str:
        return choice_text(font_combo) or "Monospace"

    def update_terminal_preview(
        self,
        preview: Gtk.Label,
        font_combo: Gtk.DropDown,
        font_size_spin: Gtk.SpinButton,
        foreground_button: Gtk.ColorButton,
        background_button: Gtk.ColorButton,
        prompt_enabled: Gtk.CheckButton,
        prompt_datetime_combo: Gtk.DropDown,
        prompt_template_entry: Gtk.Entry,
        prompt_color_button: Gtk.ColorButton,
        provider: Gtk.CssProvider,
    ) -> None:
        font_family = self.selected_terminal_font_family(font_combo)
        font_size = int(font_size_spin.get_value())
        foreground = foreground_button.get_rgba().to_string()
        background = background_button.get_rgba().to_string()
        preview.set_markup(
            combined_terminal_preview_markup(
                prompt_enabled=prompt_enabled.get_active(),
                prompt_template=prompt_template_entry.get_text(),
                prompt_datetime_id=choice_id(prompt_datetime_combo) or "none",
                prompt_color=rgba_to_hex(prompt_color_button.get_rgba()),
                command_text=self.t("terminal_preview_command"),
                output_text=self.t("terminal_preview_output"),
                ansi_palette=self.store.data.terminal.ansi_palette,
            )
        )
        provider.load_from_data(
            f".terminal-preview {{font-family: '{font_family}';font-size: {font_size}pt;color: {foreground};background: {background};border-radius: 6px;}}".encode()
        )

    def update_terminal_split_preview(
        self,
        preview_line: Gtk.Widget,
        split_separator_color_button: Gtk.ColorButton,
        split_separator_thickness_spin: Gtk.SpinButton,
        provider: Gtk.CssProvider,
    ) -> None:
        split_separator_color = split_separator_color_button.get_rgba().to_string()
        split_separator_thickness = max(1, min(int(split_separator_thickness_spin.get_value()), MAX_SPLIT_SEPARATOR_THICKNESS))
        preview_line.set_size_request(split_separator_thickness, -1)
        provider.load_from_data(
            f".termia-split-preview-line {{background: {split_separator_color};background-color: {split_separator_color};border-radius: 999px;}}".encode()
        )

    def on_terminal_settings_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        read_controls: Callable[[], dict],
        draft: TerminalAppearanceDraft,
        save_error: Gtk.Label,
    ) -> None:
        if response == Gtk.ResponseType.OK:
            draft.capture(read_controls())
            defaults_changed = draft.defaults != draft.original_defaults
            try:
                appearance_changes = draft.changes(self.store.data.terminal_appearances)
                if defaults_changed:
                    defaults = draft.defaults.copy()
                    defaults["prompt_template"] = prompt_template_with_datetime(
                        defaults["prompt_template"], defaults.pop("prompt_datetime"),
                    )
                    self.store.update_terminal_settings(**defaults, terminal_appearances=appearance_changes)
                elif appearance_changes is not None:
                    self.store.save_terminal_appearances(appearance_changes)
            except ReadOnlyStoreError:
                self.toast_label.set_label(self.t("read_only_mode_enabled"))
                dialog.destroy()
                return
            except (OSError, ValueError):
                save_error.set_text(self.t("terminal_appearance_save_failed"))
                save_error.set_visible(True)
                return
            if defaults_changed or appearance_changes is not None:
                self.apply_terminal_settings_to_open_tabs()
            if defaults_changed:
                self.install_tree_styles()
            self.toast_label.set_label(self.t("terminal_settings_saved"))
        dialog.destroy()
