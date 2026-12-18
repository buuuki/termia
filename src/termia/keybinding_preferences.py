# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk, Pango

from .dialog_window import DialogWindow
from .keybindings import (
    DEFAULT_KEYBINDINGS,
    KEYBINDING_ACTIONS,
    KeybindingError,
    keybinding_from_event,
    keybinding_label,
    normalize_keybinding,
    snippet_action,
)
from .stores import ReadOnlyStoreError


class KeybindingCaptureRow(Gtk.Box):
    def __init__(self, accelerator: str, disabled_label: str, capture_prompt: str, clear_label: str,
                 *, compact: bool = True) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.set_hexpand(True)
        self.set_halign(Gtk.Align.FILL if compact else Gtk.Align.END)
        self._disabled_label = disabled_label
        self._capture_prompt = capture_prompt
        self._clear_label = clear_label
        self._compact = compact
        self._accelerator = normalize_keybinding(accelerator)
        self._capturing = False
        self._capture_button = Gtk.Button()
        self._capture_button.set_hexpand(compact)
        self._capture_button.set_halign(Gtk.Align.FILL if compact else Gtk.Align.START)
        self._capture_button.connect("clicked", self.on_capture_clicked)
        key_controller = Gtk.EventControllerKey.new()
        key_controller.connect("key-pressed", self.on_key_pressed)
        self._capture_button.add_controller(key_controller)
        focus_controller = Gtk.EventControllerFocus.new()
        focus_controller.connect("leave", self.on_focus_leave)
        self._capture_button.add_controller(focus_controller)
        self._clear_button = Gtk.Button(label=self._clear_label)
        self._clear_button.connect("clicked", self.on_clear_clicked)
        self.append(self._capture_button)
        self.append(self._clear_button)
        self.update_label()

    def get_accelerator(self) -> str:
        return self._accelerator

    def set_accelerator(self, accelerator: str) -> None:
        self._accelerator = normalize_keybinding(accelerator)
        self._capturing = False
        self.update_label()

    def update_label(self) -> None:
        if self._capturing:
            self._capture_button.set_label(self._capture_prompt)
            self._capture_button.add_css_class("suggested-action")
        else:
            self._capture_button.set_label(keybinding_label(self._accelerator, self._disabled_label))
            self._capture_button.remove_css_class("suggested-action")
        label = self._capture_button.get_child()
        label.set_ellipsize(Pango.EllipsizeMode.END if self._compact else Pango.EllipsizeMode.NONE)
        label.set_max_width_chars(24 if self._compact else -1)
        if not self._compact:
            label.set_width_chars(14)
        self._capture_button.set_tooltip_text(self._capture_button.get_label())

    def on_capture_clicked(self, _button: Gtk.Button) -> None:
        self._capturing = True
        self.update_label()
        self._capture_button.grab_focus()

    def on_clear_clicked(self, _button: Gtk.Button) -> None:
        self.set_accelerator("")

    def on_focus_leave(self, _controller: Gtk.EventControllerFocus) -> None:
        if self._capturing:
            self._capturing = False
            self.update_label()

    def on_key_pressed(self, _controller: Gtk.EventControllerKey, keyval: int, _keycode: int, state: object) -> bool:
        if not self._capturing:
            return False
        if keyval == Gdk.KEY_Escape:
            self._capturing = False
            self.update_label()
            return True
        accelerator = keybinding_from_event(keyval, state)
        if not accelerator:
            return True
        self._accelerator = accelerator
        self._capturing = False
        self.update_label()
        return True


class KeybindingPreferencesMixin:
    def on_keybindings_settings(self, _button: Gtk.Button) -> None:
        if not self.ensure_writable():
            return
        dialog = DialogWindow(title=self.t("keybindings"), application=self.get_application(), modal=False)
        dialog.set_resizable(True)
        dialog.set_default_size(576, -1)
        # Keep an independent window from outliving its settings owner.
        owner_unrealize = self.connect("unrealize", lambda *_args: dialog.destroy())

        def release_owner_handler(*_args) -> None:
            if self.handler_is_connected(owner_unrealize):
                self.disconnect(owner_unrealize)

        dialog.connect("unrealize", release_owner_handler)
        self.add_dialog_action_button(dialog, self.t("cancel"), Gtk.ResponseType.CANCEL)
        self.add_dialog_action_button(dialog, self.t("save"), Gtk.ResponseType.OK)
        self.add_dialog_action_button(
            dialog,
            self.t("keybindings_restore_defaults"),
            Gtk.ResponseType.APPLY,
        )
        content = dialog.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_spacing(12)
        description = Gtk.Label(label=self.t("keybindings_description"))
        description.set_xalign(0)
        description.set_wrap(True)
        description.add_css_class("dim-label")
        content.append(description)
        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        grid.set_margin_end(24)
        rows: list[tuple[str, KeybindingCaptureRow]] = []
        previous = self.store.data.app.keybindings.copy()
        for index, (action, label_key) in enumerate(KEYBINDING_ACTIONS):
            label = Gtk.Label(label=self.t(label_key))
            label.set_xalign(0)
            label.set_wrap(True)
            label.set_max_width_chars(30)
            row = KeybindingCaptureRow(
                self.store.data.app.keybindings.get(action, DEFAULT_KEYBINDINGS[action]),
                self.t("keybinding_disabled"), self.t("keybinding_capture_prompt"), self.t("keybinding_clear"),
                compact=False,
            )
            rows.append((action, row))
            grid.attach(label, 0, index, 1, 1)
            grid.attach(row, 1, index, 1, 1)
        index = len(KEYBINDING_ACTIONS)
        grid.attach(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), 0, index, 2, 1)
        index += 1
        heading = Gtk.Label(label=self.t("snippet_keybindings"), xalign=0)
        heading.add_css_class("heading")
        grid.attach(heading, 0, index, 2, 1)
        for index, snippet in enumerate(sorted(self.store.data.snippets, key=lambda item: item.name.casefold()), index + 1):
            action = snippet_action(snippet.id)
            label = Gtk.Label(label=snippet.name, xalign=0)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(24)
            label.set_tooltip_text(snippet.name)
            row = KeybindingCaptureRow(
                previous.get(action, ""), self.t("keybinding_disabled"),
                self.t("keybinding_capture_prompt"), self.t("keybinding_clear"),
                compact=False,
            )
            rows.append((action, row))
            grid.attach(label, 0, index, 1, 1)
            grid.attach(row, 1, index, 1, 1)
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_max_content_height(560)
        scroller.set_propagate_natural_height(True)
        scroller.set_child(grid)
        content.append(scroller)
        dialog.connect("response", self.on_keybindings_settings_response, rows, previous)
        dialog.present()

    def on_keybindings_settings_response(self, dialog: DialogWindow, response: Gtk.ResponseType,
                                         rows: list[tuple[str, KeybindingCaptureRow]],
                                         previous: dict[str, str]) -> None:
        if response == Gtk.ResponseType.APPLY:
            for action, row in rows:
                row.set_accelerator(DEFAULT_KEYBINDINGS.get(action, ""))
            return
        if response == Gtk.ResponseType.OK:
            # This independent window can stay open after the profile is blocked.
            if self.store.read_only:
                self.ensure_writable()
                dialog.destroy()
                return
            keybindings = {action: row.get_accelerator() for action, row in rows}
            conflict = self.duplicate_keybinding(keybindings)
            if conflict:
                self.toast_label.set_warning(self.t("keybindings_conflict").format(shortcut=conflict))
                return
            try:
                self.store.update_keybindings(keybindings, previous=previous)
            except KeybindingError as exc:
                self.toast_label.set_warning(self.t(str(exc)).format(shortcut=exc.shortcut))
                return
            except ReadOnlyStoreError:
                self.ensure_writable()
                dialog.destroy()
                return
            self.toast_label.set_label(self.t("keybindings_settings_saved"))
        dialog.destroy()

    def duplicate_keybinding(self, keybindings: dict[str, str]) -> str:
        seen: set[str] = set()
        for shortcut in keybindings.values():
            normalized = normalize_keybinding(shortcut)
            if not normalized:
                continue
            if normalized in seen:
                return normalized
            seen.add(normalized)
        return ""
