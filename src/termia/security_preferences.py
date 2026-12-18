# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from .choice_widgets import (
    append_choice,
    choice_id,
    select_choice,
    text_choice,
)
from .config_io import (
    CONNECTION_STORAGE_ENCRYPTED,
    CONNECTION_STORAGE_OBFUSCATED,
    CONNECTION_STORAGE_PLAIN,
    InvalidMasterPasswordError,
)
from .dialog_actions import add_dialog_action_button
from .dialog_window import DialogWindow
from .profile_transaction import ImportTargetChanged, ProfileRecoveryError
from .stores import (
    MasterPasswordRollbackError,
    ReadOnlyStoreError,
    UnchangedMasterPasswordError,
)


class SecurityPreferencesMixin:
    def on_security_settings(self, _button: Gtk.Button) -> None:
        if not self.ensure_writable():
            return
        dialog = DialogWindow(title=self.t("security"), transient_for=self, modal=True)
        dialog.set_resizable(False)
        dialog.set_default_size(460, -1)
        self.add_dialog_action_buttons(dialog, self.t("save"))
        content = dialog.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_spacing(12)
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        current = self.store.data.app.connection_storage_mode
        storage_combo = text_choice()
        append_choice(storage_combo, CONNECTION_STORAGE_PLAIN, self.t("connection_storage_plain"))
        if current == CONNECTION_STORAGE_OBFUSCATED:
            append_choice(storage_combo, CONNECTION_STORAGE_OBFUSCATED, self.t("connection_storage_obfuscated"))
        append_choice(storage_combo, CONNECTION_STORAGE_ENCRYPTED, self.t("connection_storage_encrypted"))
        if not select_choice(storage_combo, current):
            storage_combo.set_selected(Gtk.INVALID_LIST_POSITION)
        storage_combo.set_hexpand(True)
        label = Gtk.Label(label=self.t("connection_storage_mode"))
        label.set_xalign(0)
        grid.attach(label, 0, 0, 1, 1)
        grid.attach(storage_combo, 1, 0, 1, 1)
        content.append(grid)
        if current == CONNECTION_STORAGE_OBFUSCATED:
            warning = Gtk.Label(label=self.t("connection_storage_obfuscated_warning"), xalign=0, wrap=True)
            warning.add_css_class("dim-label")
            content.append(warning)
        if current == CONNECTION_STORAGE_ENCRYPTED:
            change_password = Gtk.Button(label=self.t("change_master_credential"))
            change_password.set_halign(Gtk.Align.START)
            change_password.connect(
                "clicked", self.on_change_master_password_clicked, dialog,
            )
            content.append(change_password)
        dialog.connect("response", self.on_security_settings_response, storage_combo)
        dialog.present()

    def on_change_master_password_clicked(
        self, _button: Gtk.Button, settings_dialog: DialogWindow,
    ) -> None:
        if not self.ensure_writable():
            return
        settings_dialog.destroy()
        self.present_change_master_password_dialog()

    def present_change_master_password_dialog(self) -> None:
        dialog = DialogWindow(
            title=self.t("change_master_credential_title"),
            transient_for=self,
            modal=True,
        )
        dialog.set_resizable(False)
        dialog.set_default_size(460, -1)
        add_dialog_action_button(dialog, self.t("cancel"), Gtk.ResponseType.CANCEL)
        add_dialog_action_button(
            dialog, self.t("change_master_credential"), Gtk.ResponseType.OK,
        )
        content = dialog.get_content_area()
        for side in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{side}")(16)
        content.set_spacing(12)
        detail = Gtk.Label(label=self.t("change_master_credential_detail"), xalign=0, wrap=True)
        content.append(detail)

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        current_entry = Gtk.PasswordEntry(show_peek_icon=True)
        new_entry = Gtk.PasswordEntry(show_peek_icon=True)
        confirm_entry = Gtk.PasswordEntry(show_peek_icon=True)
        for row, (key, entry) in enumerate((
            ("current_master_credential", current_entry),
            ("new_master_credential", new_entry),
            ("confirm_master_credential", confirm_entry),
        )):
            label = Gtk.Label(label=self.t(key), xalign=0)
            grid.attach(label, 0, row, 1, 1)
            grid.attach(entry, 1, row, 1, 1)
            entry.set_hexpand(True)
            entry.connect("activate", lambda _entry: dialog.response(Gtk.ResponseType.OK))
        content.append(grid)

        error = Gtk.Label(xalign=0, wrap=True)
        error.add_css_class("error")
        content.append(error)
        dialog.connect(
            "response", self.on_change_master_password_response,
            current_entry, new_entry, confirm_entry, error,
        )
        dialog.present()
        current_entry.grab_focus()

    def on_change_master_password_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        current_entry: Gtk.PasswordEntry,
        new_entry: Gtk.PasswordEntry,
        confirm_entry: Gtk.PasswordEntry,
        error: Gtk.Label,
    ) -> None:
        if response != Gtk.ResponseType.OK:
            for entry in (current_entry, new_entry, confirm_entry):
                entry.set_text("")
            dialog.destroy()
            return

        current_password = current_entry.get_text()
        new_password = new_entry.get_text()
        if not current_password:
            error.set_label(self.t("change_master_credential_current_required"))
            current_entry.grab_focus()
            return
        if len(new_password) < 8:
            error.set_label(self.t("master_credential_too_short"))
            new_entry.set_text("")
            confirm_entry.set_text("")
            new_entry.grab_focus()
            return
        if new_password != confirm_entry.get_text():
            error.set_label(self.t("master_credential_mismatch"))
            new_entry.set_text("")
            confirm_entry.set_text("")
            new_entry.grab_focus()
            return

        try:
            self.store.change_master_password(current_password, new_password)
        except (ImportTargetChanged, MasterPasswordRollbackError):
            for entry in (current_entry, new_entry, confirm_entry):
                entry.set_text("")
            dialog.destroy()
            self.refresh_translated_chrome()
            key = "profile_recovery_failed" if self.store.recovery_pending else "profile_changed_on_disk"
            self.toast_label.set_error(self.t(key))
            return
        except InvalidMasterPasswordError:
            error.set_label(self.t("change_master_credential_wrong_current"))
            for entry in (current_entry, new_entry, confirm_entry):
                entry.set_text("")
            current_entry.grab_focus()
            return
        except UnchangedMasterPasswordError:
            error.set_label(self.t("change_master_credential_same"))
            new_entry.set_text("")
            confirm_entry.set_text("")
            new_entry.grab_focus()
            return
        except ReadOnlyStoreError:
            self.toast_label.set_label(self.t("read_only_mode_enabled"))
            dialog.destroy()
            return
        except (OSError, ValueError):
            error.set_label(self.t("change_master_credential_failed"))
            for entry in (current_entry, new_entry, confirm_entry):
                entry.set_text("")
            current_entry.grab_focus()
            return

        for entry in (current_entry, new_entry, confirm_entry):
            entry.set_text("")
        dialog.destroy()
        self.toast_label.set_label(self.t("security_settings_saved"))

    def on_security_settings_response(self, dialog: DialogWindow, response: Gtk.ResponseType,
                                      storage_combo: Gtk.DropDown) -> None:
        if response == Gtk.ResponseType.OK:
            target_mode = choice_id(storage_combo)
            if target_mode is None:
                self.toast_label.set_error(self.t("security_settings_failed"))
                dialog.destroy()
                return
            if target_mode == CONNECTION_STORAGE_ENCRYPTED and self.store.data.app.connection_storage_mode != CONNECTION_STORAGE_ENCRYPTED:
                dialog.destroy()
                self.confirm_enable_connection_encryption()
                return
            self._save_storage_mode(target_mode)
        dialog.destroy()

    def confirm_enable_connection_encryption(self) -> None:
        dialog = Gtk.AlertDialog(message=self.t("enable_connection_encryption_title"), detail=self.t("enable_connection_encryption_detail"))
        dialog.set_buttons([self.t("cancel"), self.t("continue")])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)
        dialog.choose(self, None, self.on_enable_connection_encryption_confirmed)

    def on_enable_connection_encryption_confirmed(self, dialog: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
        try:
            response = dialog.choose_finish(result)
        except GLib.Error:
            return
        if response == 1:
            self.present_master_password_dialog()

    def present_master_password_dialog(self) -> None:
        dialog = DialogWindow(title=self.t("master_credential_title"), transient_for=self, modal=True)
        dialog.set_resizable(False)
        dialog.set_default_size(460, -1)
        add_dialog_action_button(dialog, self.t("cancel"), Gtk.ResponseType.CANCEL)
        add_dialog_action_button(
            dialog, self.t("enable_encryption"), Gtk.ResponseType.OK,
        )
        dialog.set_default_response(Gtk.ResponseType.OK)
        content = dialog.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_spacing(12)
        detail = Gtk.Label(label=self.t("master_credential_detail"))
        detail.set_xalign(0)
        detail.set_wrap(True)
        content.append(detail)
        password_entry = Gtk.PasswordEntry()
        password_entry.set_show_peek_icon(True)
        password_entry.connect("activate", lambda _entry: dialog.response(Gtk.ResponseType.OK))
        confirm_entry = Gtk.PasswordEntry()
        confirm_entry.set_show_peek_icon(True)
        confirm_entry.connect("activate", lambda _entry: dialog.response(Gtk.ResponseType.OK))
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        password_label = Gtk.Label(label=self.t("master_credential"))
        password_label.set_xalign(0)
        confirm_label = Gtk.Label(label=self.t("confirm_master_credential"))
        confirm_label.set_xalign(0)
        grid.attach(password_label, 0, 0, 1, 1)
        grid.attach(password_entry, 1, 0, 1, 1)
        grid.attach(confirm_label, 0, 1, 1, 1)
        grid.attach(confirm_entry, 1, 1, 1, 1)
        content.append(grid)
        error = Gtk.Label()
        error.set_xalign(0)
        error.set_wrap(True)
        error.add_css_class("error")
        content.append(error)
        dialog.connect("response", self.on_master_password_response, password_entry, confirm_entry, error)
        dialog.present()
        password_entry.grab_focus()

    def on_master_password_response(self, dialog: DialogWindow, response: Gtk.ResponseType,
                                    password_entry: Gtk.PasswordEntry, confirm_entry: Gtk.PasswordEntry,
                                    error: Gtk.Label) -> None:
        if response != Gtk.ResponseType.OK:
            password_entry.set_text("")
            confirm_entry.set_text("")
            dialog.destroy()
            return
        password = password_entry.get_text()
        if len(password) < 8:
            error.set_label(self.t("master_credential_too_short"))
            password_entry.grab_focus()
            return
        if password != confirm_entry.get_text():
            error.set_label(self.t("master_credential_mismatch"))
            confirm_entry.set_text("")
            confirm_entry.grab_focus()
            return
        password_entry.set_text("")
        confirm_entry.set_text("")
        self._save_storage_mode(CONNECTION_STORAGE_ENCRYPTED, password)
        dialog.destroy()

    def _save_storage_mode(self, mode: str, password: str | None = None) -> None:
        try:
            self.store.update_connection_storage_mode(mode, password)
        except ReadOnlyStoreError:
            self.toast_label.set_label(self.t("read_only_mode_enabled"))
        except ImportTargetChanged:
            self.refresh_translated_chrome()
            self.toast_label.set_error(self.t("profile_changed_on_disk"))
        except ProfileRecoveryError:
            self.refresh_translated_chrome()
            self.toast_label.set_error(self.t("profile_recovery_failed"))
        except (OSError, ValueError):
            self.toast_label.set_error(self.t("security_settings_failed"))
        else:
            self.toast_label.set_label(self.t("security_settings_saved"))
