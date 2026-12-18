# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from pathlib import Path

import gi
import yaml

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk, Pango

from .asbru_import import extract_asbru_connections, merge_asbru_connections
from .config_io import (
    InvalidMasterPasswordError,
    MissingMasterPasswordError,
    StorageLimitError,
)
from .connection_import import ConnectionImport, ImportRevision, ImportTargetChanged
from .constants import (
    CONFIG_DIR,
    HISTORY_FILE,
    INSTANCE_LOCK_FILE,
    NOTES_FILE,
    SETTINGS_FILE,
    STATE_DIR,
    STATISTICS_FILE,
)
from .dialog_window import DialogWindow
from .import_dialog import present_sections_dialog
from .keybindings import KeybindingError
from .profile_transaction import ProfileRecoveryError


class ConfigActionsMixin:
    def on_data_locations(self) -> None:
        dialog = DialogWindow(title=self.t("data_locations_title"), transient_for=self, modal=True)
        dialog.set_default_size(680, -1)
        self.add_dialog_action_button(dialog, self.t("close"), Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda source, _response: source.destroy())

        content = dialog.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_spacing(12)

        intro = Gtk.Label(label=self.t("data_locations_detail"))
        intro.set_xalign(0)
        intro.set_wrap(True)
        intro.set_max_width_chars(80)
        content.append(intro)

        grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        grid.set_margin_top(6)
        grid.set_margin_bottom(6)
        grid.set_margin_start(6)
        grid.set_margin_end(6)

        for row, (label_key, path) in enumerate(self.data_location_paths()):
            label = Gtk.Label(label=self.t(label_key))
            label.set_xalign(0)
            label.set_valign(Gtk.Align.START)
            label.add_css_class("dim-label")
            grid.attach(label, 0, row, 1, 1)

            path_label = Gtk.Label(label=str(path))
            path_label.set_xalign(0)
            path_label.set_selectable(True)
            path_label.set_wrap(True)
            path_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            path_label.set_width_chars(40)
            path_label.set_max_width_chars(56)
            attributes = Pango.AttrList()
            attributes.insert(Pango.attr_family_new("monospace"))
            path_label.set_attributes(attributes)
            path_label.set_hexpand(True)
            grid.attach(path_label, 1, row, 1, 1)

            state = Gtk.Label(label=self.t("path_exists") if path.exists() else self.t("path_missing"))
            state.set_xalign(0)
            state.set_valign(Gtk.Align.START)
            state.add_css_class("dim-label")
            grid.attach(state, 2, row, 1, 1)

        content.append(grid)
        dialog.present()

    def data_location_paths(self) -> list[tuple[str, Path]]:
        return [
            ("config_directory", CONFIG_DIR),
            ("connections_file_path", self.store.path),
            ("notes_file_path", NOTES_FILE),
            ("settings_file_path", SETTINGS_FILE),
            ("instance_lock_file_path", INSTANCE_LOCK_FILE),
            ("state_directory", STATE_DIR / "termia"),
            ("statistics_file_path", STATISTICS_FILE),
            ("connection_history_file_path", HISTORY_FILE),
        ]

    def on_request_clear_config(self) -> None:
        dialog = Gtk.AlertDialog(message=self.t("clear_config"), detail=self.t("clear_confirm"))
        dialog.set_buttons([self.t("cancel"), self.t("clear_config")])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)
        dialog.choose(self, None, self.on_clear_config_confirmed)

    def on_clear_config_confirmed(self, dialog: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
        try:
            response = dialog.choose_finish(result)
        except GLib.Error:
            return
        if response != 1:
            return
        if not self.ensure_writable():
            return
        try:
            self.store.clear_configuration()
        except (OSError, ValueError):
            self.toast_label.set_error(self.t("clear_config_failed"))
            return
        self.selected = None
        self.refresh_list()
        self.refresh_pane_appearances()
        self.toast_label.set_label(self.t("clear_config"))

    def on_export_config(self) -> None:
        if self.store.connection_data_incomplete:
            self.toast_label.set_error(self.t("export_config_incomplete"))
            return
        if self.store.encryption_locked:
            self.toast_label.set_label(self.t("connections_locked"))
            return
        mode = self.store.data.app.connection_storage_mode

        def choose_path(categories: set[str]):
            dialog = Gtk.FileDialog(title=self.t("export_config"))
            name = next(iter(categories)) if len(categories) == 1 else "export"
            dialog.set_initial_name(f"termia-{name}.json")
            dialog.save(
                self, None, lambda source, result: self.on_export_config_selected(source, result, categories, mode),
            )

        present_sections_dialog(
            self, self.t, mode, choose_path, notes_installed=getattr(self, "notes_installed", False),
        )

    def on_export_config_selected(
        self, dialog: Gtk.FileDialog, result: Gio.AsyncResult, categories: set[str], mode: str,
    ) -> None:
        try:
            file = dialog.save_finish(result)
        except GLib.Error:
            return
        if not file or not file.get_path():
            return
        if self.store.encryption_locked:
            self.toast_label.set_label(self.t("connections_locked"))
            return
        if self.store.resource_limit_error:
            self.toast_label.set_error(self.t("storage_limit_rejected"))
            return
        # Recovery can become blocked while the file chooser is open.
        if self.store.connection_data_incomplete:
            self.toast_label.set_error(self.t("export_config_incomplete"))
            return
        if mode != self.store.data.app.connection_storage_mode:
            self.toast_label.set_error(self.t("import_changed"))
            return
        if "notes" in categories and not getattr(self, "notes_installed", False):
            self.toast_label.set_error(self.t("export_notes_unavailable"))
            return
        try:
            if "notes" in categories:
                if not self.store.read_only:
                    self.store.verified_profile_revision(include_settings=True)
                if not self.get_application().prepare_notes_transfer():
                    self.toast_label.set_error(self.t("export_notes_unsaved"))
                    return
            self.store.export_sections(Path(file.get_path()), categories)
        except ImportTargetChanged:
            self.refresh_translated_chrome()
            self.toast_label.set_error(self.t("profile_changed_on_disk"))
            return
        except FileExistsError:
            self.toast_label.set_error(self.t("export_exists"))
            return
        except StorageLimitError:
            self.toast_label.set_error(self.t("storage_limit_rejected"))
            return
        except (ValueError, TypeError, RecursionError):
            self.toast_label.set_error(self.t("export_config_incomplete"))
            return
        except OSError as exc:
            self.toast_label.set_error(f"{self.t('export_config')}: {exc.strerror or exc}")
            return
        self.toast_label.set_label(self.t("export_config_success"))

    def on_import_config(self) -> None:
        dialog = Gtk.FileDialog(title=self.t("import_config"))
        dialog.open(self, None, self.on_import_config_selected)

    def on_import_config_selected(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return
        if file and file.get_path():
            if not self.ensure_writable():
                return
            try:
                self.import_connection_file(Path(file.get_path()))
            except MissingMasterPasswordError:
                self.present_connection_import_password(Path(file.get_path()))
            except StorageLimitError:
                self.toast_label.set_error(self.t("storage_limit_rejected"))
            except (OSError, ValueError, TypeError, RecursionError):
                self.toast_label.set_error(self.t("import_config_failed").format(error=self.t("import_invalid_file")))

    def import_connection_file(
        self, path: Path, password: str | None = None, *, unlock: DialogWindow | None = None,
    ) -> None:
        def writable():
            if getattr(self, "shutdown_in_progress", False):
                return False
            manager = getattr(getattr(self, "snippet_dialogs", None), "manager_state", None)
            if manager is not None and manager.window.get_visible():
                self.toast_label.set_error(self.t("import_in_use"))
                return False
            if self.store.connection_data_incomplete:
                self.toast_label.set_error(self.t("import_incomplete"))
                return False
            return self.ensure_writable()

        if not writable():
            if unlock is not None:
                unlock.destroy()
            return

        def open_references():
            app = self.get_application()
            references = {("servers", key) for key in getattr(app, "editor_server_ids", ())}
            registry = getattr(self, "session_registry", None)
            if registry is None:
                return frozenset(references)
            for session in registry.sessions():
                for pane in session.panes.values():
                    if pane.retired:
                        continue
                    if pane.server_id:
                        references.add(("servers", pane.server_id))
                    if pane.local_profile_id:
                        references.add(("local_terminals", pane.local_profile_id))
                    if pane.appearance_profile_id:
                        references.add(("terminal_appearances", pane.appearance_profile_id))
            return frozenset(references)

        revision = self.store.import_revision()
        in_use = open_references()
        review = ConnectionImport(path, password, self.store.data, in_use=in_use, revision=revision)
        if unlock is not None:
            unlock.destroy()

        def apply(categories: set[str]):
            if not writable():
                return
            try:
                if not open_references().issubset(in_use):
                    raise ImportTargetChanged
                app = self.get_application()
                if app is not None and (review.imports_notes or review.orphan_notes):
                    # A draft or sidebar preference can be saved during preparation.
                    # Check against the loaded profile before allowing either write.
                    if self.store.verified_profile_revision(include_settings=True) != revision:
                        self.toast_label.set_error(self.t("import_review_again"))
                        return
                    if not app.prepare_notes_transfer():
                        self.toast_label.set_error(self.t("import_notes_in_use"))
                        return
                    if self.store.verified_profile_revision(include_settings=True) != revision:
                        self.toast_label.set_error(self.t("import_review_again"))
                        return
                    if not app.close_notes_editors():
                        self.toast_label.set_error(self.t("import_notes_in_use"))
                        return
                previous = self.store.data.app
                self.store.import_connections(review)
            except StorageLimitError:
                self.toast_label.set_error(self.t("storage_limit_rejected"))
                return
            except ImportTargetChanged:
                if self.store.read_only:
                    self.refresh_translated_chrome()
                self.toast_label.set_error(self.t("import_changed"))
                return
            except ProfileRecoveryError:
                self.refresh_translated_chrome()
                self.toast_label.set_error(self.t("profile_recovery_failed"))
                return
            except KeybindingError as error:
                # The shortcut string may contain arbitrary text from an external file.
                if str(error) == "snippet_shortcut_modifier_required":
                    self.toast_label.set_error(self.t("snippet_shortcut_modifier_required"))
                else:
                    self.toast_label.set_error(self.t("import_shortcut_conflict"))
                return
            except (ValueError, TypeError, RecursionError):
                self.toast_label.set_error(self.t("import_config_failed").format(error=self.t("import_invalid_file")))
                return
            except OSError:
                self.toast_label.set_error(self.t("import_write_failed"))
                return
            if "settings" in categories:
                app = self.store.data.app
                if previous.restore_sessions_on_startup != app.restore_sessions_on_startup:
                    self.pending_session_snapshot = (
                        self.session_snapshot_store.load() if app.restore_sessions_on_startup else []
                    )
                    if not app.restore_sessions_on_startup:
                        self.session_snapshot_store.clear()
                self.sidebar_width = app.connection_sidebar_width
                self.queue_sidebar_width_update(layout_changed=True)
                self.apply_app_theme()
                self.apply_terminal_settings_to_open_tabs()
                self.install_tree_styles()
                self.refresh_translated_chrome()
            if categories & {"connections", "local_terminals", "appearances"}:
                self.selected = None
                self.refresh_pane_appearances()
            self.refresh_list()
            self.toast_label.set_label(self.t("import_config_success"))

        present_sections_dialog(
            self, self.t, review.storage_mode, apply, review=review,
            notes_installed=getattr(self, "notes_installed", False),
        )

    def present_connection_import_password(self, path: Path) -> None:
        dialog = DialogWindow(title=self.t("import_config_unlock_title"), transient_for=self, modal=True)
        dialog.set_resizable(False)
        dialog.set_default_size(460, -1)
        self.add_dialog_action_buttons(dialog, self.t("continue"))
        content = dialog.get_content_area()
        content.set_spacing(12)
        for side in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{side}")(16)
        detail = Gtk.Label(label=self.t("import_config_unlock_detail"), wrap=True, xalign=0)
        content.append(detail)
        entry = Gtk.PasswordEntry(show_peek_icon=True)
        entry.connect("activate", lambda _entry: dialog.response(Gtk.ResponseType.OK))
        content.append(entry)
        error = Gtk.Label(wrap=True, xalign=0)
        content.append(error)
        try:
            revision = self.store.import_revision()
        except OSError:
            dialog.destroy()
            self.toast_label.set_error(self.t("import_changed"))
            return
        dialog.connect("response", self.on_connection_import_password_response, path, entry, error, revision)
        dialog.present()
        entry.grab_focus()

    def on_connection_import_password_response(
        self, dialog: DialogWindow, response: Gtk.ResponseType, path: Path,
        entry: Gtk.PasswordEntry, error: Gtk.Label, revision: ImportRevision,
    ) -> None:
        if response != Gtk.ResponseType.OK or not self.ensure_writable():
            entry.set_text("")
            dialog.destroy()
            return
        password = entry.get_text()
        entry.set_text("")
        if not password:
            error.set_label(self.t("import_config_unlock_required"))
            entry.grab_focus()
            return
        try:
            if self.store.import_revision() != revision:
                # A local autosave is safe here. No preview has been shown yet.
                self.store.verified_profile_revision(include_settings=True)
            self.import_connection_file(path, password, unlock=dialog)
            return
        except ImportTargetChanged:
            self.refresh_translated_chrome()
            self.toast_label.set_error(self.t("import_changed"))
        except InvalidMasterPasswordError:
            error.set_label(self.t("import_config_unlock_wrong"))
            entry.grab_focus()
            return
        except StorageLimitError:
            self.toast_label.set_error(self.t("storage_limit_rejected"))
        except (OSError, ValueError, TypeError, RecursionError):
            self.toast_label.set_error(self.t("import_config_failed").format(error=self.t("import_invalid_file")))
        dialog.destroy()

    def on_import_asbru_config(self) -> None:
        dialog = Gtk.FileDialog(title=self.t("import_asbru"))
        dialog.open(self, None, self.on_import_asbru_config_selected)

    def on_import_asbru_config_selected(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return
        if not file or not file.get_path():
            return
        try:
            payload = yaml.safe_load(Path(file.get_path()).read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            self.toast_label.set_error(self.t("import_asbru_failed").format(error=exc))
            return
        if not isinstance(payload, dict):
            self.toast_label.set_error(self.t("import_asbru_invalid"))
            return
        if "__PAC__EXPORTED__PARTIAL_CONF" in payload:
            payload = payload["__PAC__EXPORTED__PARTIAL_CONF"]
        if not self.ensure_writable():
            return
        imported_groups, imported_servers = extract_asbru_connections(payload)
        added_groups, added_servers = merge_asbru_connections(self.store.data, imported_groups, imported_servers)
        self.store.save_connections()
        self.refresh_list()
        self.toast_label.set_label(self.t("import_asbru_success").format(groups=added_groups, servers=added_servers))
