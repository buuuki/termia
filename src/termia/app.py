#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import logging
import os
import signal
from base64 import b64decode
from dataclasses import asdict, replace
from time import monotonic
from weakref import WeakKeyDictionary

import gi
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from .addon_catalog import CatalogCache
from .config_actions import ConfigActionsMixin
from .connection_dialogs import ConnectionDialogsMixin
from .connection_history_presenter import ConnectionHistoryPresenter
from .connection_history_view import ConnectionHistoryDialog
from .connection_utils import group_path_labels
from .constants import (
    APP_ID,
    DATA_FILE,
    DEFAULT_NOTES_EDITOR_BACKGROUND,
    INSTANCE_LOCK_FILE,
    PLUGIN_SETTINGS_DIR,
    PLUGINS_DIR,
    RETRON_PROFILE_FILE,
    SESSION_SNAPSHOT_FILE,
    SETTINGS_FILE,
    STATE_DIR,
)
from .debug import (
    configure_debug_logging,
    log_event,
    log_startup_context,
    log_store_state,
)
from .diagnostics_contract import DiagnosticContext, ManagedProcess
from .dialog_actions import configure_action_area
from .file_transfer import FileTransferController
from .i18n import detect_system_language, normalize_language, translate_key
from .keybindings import keybinding_matches
from .known_hosts import inspect_known_host_async
from .main_menu import MainMenuMixin
from .main_menu_actions import MainMenuActions
from .models import Server
from .notes_contract import NotesData
from .notifications import (
    NOTIFICATION_ICONS,
    GroupedNotificationLabel,
    NotificationSeverity,
)
from .optional_tools_dialog import CatalogActions, OptionalToolsDialog
from .plugin_runtime import API_VERSION as ADDON_API_VERSION
from .plugin_runtime import PluginRuntime
from .preferences import PreferencesMixin
from .profile_transaction import ImportTargetChanged, ProfileRecoveryError
from .retron_runtime import RetronRuntime
from .retron_store import RetronStore
from .session_observer import MetricsSessionObserver
from .session_registry import SessionRegistry
from .session_snapshot import SessionSnapshotStore
from .sftp_launcher import SFTPTool
from .sftp_service import Endpoint
from .sidebar import SidebarMixin
from .snippet_dialogs import SnippetDialogs
from .snippet_presenter import SnippetPresenter
from .ssh_tunnel_window import SshTunnelWindow
from .statistics_data import StatisticsData
from .stores import ConnectionStore
from .styles import build_application_css
from .tab_lifecycle_actions import TabLifecycleActions
from .tabs import TERMINAL_TAB_DND_MIME_TYPE, TabsMixin
from .terminal_menu_actions import TerminalMenuActions
from .terminal_menus import TerminalMenusMixin
from .terminal_processes import TerminalProcess
from .terminal_sessions import TerminalSessionsMixin
from .theme_styles import DARK_GLOW_CLASS, DARK_GLOW_THEME
from .tool_launcher import Tool, ToolLauncher, ToolRegistry
from .transfer_lifecycle import ManagedTransfer
from .ui_state import RowObject, TerminalPane, TerminalSession
from .whats_new import WhatsNew
from .whats_new import build_dialog as build_whats_new_dialog

logger = logging.getLogger(__name__)

OFFICIAL_CATALOG_KEY = Ed25519PublicKey.from_public_bytes(
    b64decode("mW2L1ioQ/JullWe964kxV8WfT4SrOE7luegVluANKHc=", validate=True),
)

TOAST_VISIBLE_SECONDS = 5
SHUTDOWN_CLEANUP_DEADLINE_SECONDS = 30


def _profile_block_reason(store: ConnectionStore) -> str | None:
    if getattr(store, "recovery_pending", False):
        return "profile_recovery_failed"
    if getattr(store, "profile_stale", False):
        return "profile_changed_on_disk"
    return None


def gnome_interface_settings() -> Gio.Settings | None:
    source = Gio.SettingsSchemaSource.get_default()
    if source is None:
        return None
    schema = source.lookup("org.gnome.desktop.interface", True)
    if schema is None or not schema.has_key("color-scheme"):
        return None
    try:
        return Gio.Settings.new_full(schema, None, None)
    except GLib.Error:
        return None


def system_prefers_dark_theme(settings: Gio.Settings | None = None) -> bool | None:
    settings = settings or gnome_interface_settings()
    if settings is None:
        return None
    try:
        color_scheme = settings.get_string("color-scheme")
    except GLib.Error:
        return None
    return {
        "prefer-dark": True,
        "prefer-light": False,
    }.get(color_scheme)


def build_add_badged_icon(icon_name: str) -> Gtk.Overlay:
    overlay = Gtk.Overlay()

    icon = Gtk.Image.new_from_icon_name(icon_name)
    icon.set_pixel_size(16)
    overlay.set_child(icon)

    badge = Gtk.Image.new_from_icon_name("list-add-symbolic")
    badge.set_pixel_size(9)
    badge.set_halign(Gtk.Align.END)
    badge.set_valign(Gtk.Align.END)
    badge.add_css_class("termia-add-icon-badge")
    overlay.add_overlay(badge)
    return overlay


class TermiaWindow(
    ConfigActionsMixin,
    ConnectionDialogsMixin,
    MainMenuMixin,
    PreferencesMixin,
    SidebarMixin,
    TerminalMenusMixin,
    TerminalSessionsMixin,
    TabsMixin,
    Gtk.ApplicationWindow,
):
    def __init__(self, app: Gtk.Application) -> None:
        # Recovery must complete before registering a window or loading add-ons.
        store = ConnectionStore(DATA_FILE)
        super().__init__(application=app, title="Termia")
        self.set_default_size(744, 416)
        if hasattr(self, "set_handle_menubar_accel"):
            self.set_handle_menubar_accel(False)

        self.store = store
        self.whats_new = WhatsNew.installed(preview=getattr(app, "whats_new_preview", False))
        self.whats_new_startup_checked = False
        self.whats_new_startup_deadline: float | None = None
        self.whats_new_window: Gtk.Window | None = None
        self.connect_system_theme_changes()
        self.session_snapshot_store = SessionSnapshotStore(
            SESSION_SNAPSHOT_FILE,
            read_only=self.store.read_only,
        )
        self.pending_session_snapshot = (
            self.session_snapshot_store.load()
            if self.store.data.app.restore_sessions_on_startup
            else []
        )
        if not self.store.read_only and not self.store.data.app.restore_sessions_on_startup:
            self.session_snapshot_store.clear()
        self.startup_restore_prompt_pending = False
        self.toast_messages: list[str] = []
        self.toast_severity = NotificationSeverity.INFORMATION
        self.toast_icon = Gtk.Image.new_from_icon_name(
            NOTIFICATION_ICONS[NotificationSeverity.INFORMATION]
        )
        self.toast_icon.set_pixel_size(18)
        self.toast_label = GroupedNotificationLabel()
        self.toast_label.set_notification_handler(self.show_toast)
        self.toast_label.add_css_class("dim-label")
        self.toast_label.set_wrap(True)
        self.toast_label.set_max_width_chars(80)
        self.toast_label.set_margin_top(10)
        self.toast_label.set_margin_bottom(10)
        self.toast_hide_id: int | None = None
        app.initialize_plugins(
            self.store,
            notes_ensure_writable=self.ensure_notes_writable,
            notes_show_error=self.toast_label.set_error,
            notes_show_toast=self.toast_label.set_label,
        )
        self.session_observer = MetricsSessionObserver(app.plugins.publish_session_event)
        self.optional_tools_dialog = OptionalToolsDialog(
            self, self.store, self.t, self.toast_label.set_label,
            external_options=lambda: self.get_application().plugins.options(
                normalize_language(self.store.data.app.language)
            ),
            external_apply=self.get_application().plugins.set_enabled,
            installer=(None if self.get_application().plugins.blocked
                       else self.get_application().plugins.installer),
            register_installed=self.get_application().plugins.register_installed,
            catalog=self.get_application().addon_catalog,
        )
        self.history_presenter = ConnectionHistoryPresenter(
            lambda: self.store.history_store.entries,
            self.t,
        )
        self.connection_history_dialog = ConnectionHistoryDialog(
            self,
            self.history_presenter,
            self.t,
            self.store.clear_history,
            self.configure_write_action,
            lambda message: self.toast_label.set_label(message),
        )
        if self.store.data.app.debug_enabled:
            configure_debug_logging(True)
        log_startup_context(
            lock_path=INSTANCE_LOCK_FILE,
            data_path=self.store.path,
            settings_path=SETTINGS_FILE,
            state_dir=STATE_DIR,
        )
        log_store_state(self.store)
        log_event("application.window_created", read_only=self.store.read_only)
        self.retron_runtime = RetronRuntime(
            RetronStore(RETRON_PROFILE_FILE, lambda: not self.store.read_only and not self.store.encryption_locked),
            self.get_display(), self.retron_style_context, self.refresh_retron_terminal_backgrounds,
        )
        self.connect("destroy", lambda _window: self.retron_runtime.close())
        app.connect("shutdown", self.retron_runtime.close)
        self.apply_app_theme()
        self.selected: RowObject | None = None
        self.selected_tree_widget: Gtk.Widget | None = None
        self.group_expanded_state: dict[str, bool] = {}
        self.collapse_groups_on_startup = True
        self.tree_widgets: dict[tuple[str, str], Gtk.Widget] = {}
        self.sidebar_drag_server_id: str | None = None
        self.active_context_popover: Gtk.Popover | None = None
        self.session_registry = SessionRegistry()
        self.sync_window_title_with_visible_session()
        self.sftp_tool = SFTPTool(
            self.session_registry.contains,
            lambda: self.shutdown_in_progress,
            self.register_file_transfer,
            self.unregister_file_transfer,
            self.t,
        )
        self.snippet_presenter = SnippetPresenter(
            lambda: self.store.data.snippets,
            lambda: self.store.data.groups,
            lambda: self.store.data.servers,
            lambda: self.store.data.snippet_categories,
        )
        self.snippet_dialogs = SnippetDialogs(
            self,
            self.store,
            self.snippet_presenter,
            self.t,
            self.ensure_writable,
            self.toast_label.set_error,
            self.toast_label.set_label,
        )
        self.terminal_shortcut_handler = self.snippet_dialogs.on_terminal_shortcut
        self.tab_lifecycle_actions = TabLifecycleActions(
            duplicate_session=self.duplicate_session,
            disconnect_session=self.disconnect_session,
            terminate_split_processes=self.terminate_split_processes,
            confirm_session_action=self.confirm_session_action,
        )
        self.shutdown_in_progress = False
        self.main_menu_actions = MainMenuActions(
            general_preferences=lambda: self.on_app_preferences(None),
            terminal_settings=lambda: self.on_terminal_settings(None),
            keybinding_settings=lambda: self.on_keybindings_settings(None),
            security_settings=lambda: self.on_security_settings(None),
            optional_tools=self.optional_tools_dialog.show,
            manage_snippets=self.snippet_dialogs.show_manager,
            manage_notes=self.show_notes if self.notes_available() else None,
            statistics=self.show_statistics if self.statistics_available() else None,
            connection_history=self.connection_history_dialog.show,
            data_locations=self.on_data_locations,
            export_config=self.on_export_config,
            import_config=self.on_import_config,
            import_asbru_config=self.on_import_asbru_config,
            clear_config=self.on_request_clear_config,
            help=lambda: self.on_help(None, show_whats_new=self.show_whats_new),
            about=lambda: self.on_about(None),
        )
        self.terminal_menu_actions = TerminalMenuActions(
            disconnect=self.disconnect_from_terminal_menu,
            toggle_status_bar=self.toggle_session_status_bar_from_menu,
            copy=self.copy_terminal_selection,
            paste=self.paste_terminal_clipboard,
            send_files=self.on_send_files_to_server if self.scp_ui() is not None else None,
            browse_files=self.browse_sftp if self.sftp_plugin() is not None else None,
            configure=self.configure_terminal_from_menu,
            session_statistics=self.show_enabled_session_statistics if self.statistics_available() else None,
            split=self.split_terminal_from_menu,
            split_connection=self.show_split_connection_dialog,
            rename_tab=self.show_rename_tab_dialog,
            reattach_tab=self.reattach_tab,
            can_detach_pane=self.can_detach_live_terminal_pane,
            detach_pane=self.detach_live_terminal_pane,
            duplicate_tab=self.duplicate_tab,
            new_tab=self.new_tab_from_terminal_menu,
            close_tab=self.close_tab_from_terminal_menu,
            run_snippet=self.snippet_dialogs.show_picker,
        )
        self.close_confirmation_pending = False
        self.file_transfer_controllers: set[ManagedTransfer] = set()
        self.file_transfer_panes: dict[ManagedTransfer, TerminalPane] = {}
        self.shutdown_transfers: tuple[ManagedTransfer, ...] = ()
        self.orphaned_terminal_processes: set[TerminalProcess] = set()
        self.orphaned_cleanup_source: int | None = None
        self.shutdown_terminal_processes: tuple[TerminalProcess, ...] = ()
        self.shutdown_deadline = 0.0
        self.shutdown_force_sent = False
        self.ssh_tunnels = SshTunnelWindow(
            app, lambda: self.store.data.servers,
            lambda: not self.shutdown_in_progress and not self.store.encryption_locked,
            self.t,
            group_labels=lambda: {group.id: path for group, path in group_path_labels(self.store.data.groups)},
        )
        self.connect("close-request", self.on_main_window_close_request)
        self.connect("destroy", lambda *_args: self.ssh_tunnels.shutdown())
        self.connect("destroy", self.stop_orphaned_terminal_cleanup)
        self.connect("destroy", app.plugins.close)
        self.connect("destroy", lambda *_args: self.store.close())
        if hasattr(GLib, "unix_signal_add"):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.on_unix_termination_signal)

        self._build_ui()
        if reason := _profile_block_reason(self.store):
            self.toast_label.set_error(self.t(reason))
        elif self.store.resource_limit_error:
            self.toast_label.set_error(self.t("storage_limit_rejected"))
        elif getattr(self.store, "invalid_connection_records", False):
            self.toast_label.set_error(self.t("connection_records_invalid"))
        elif self.store.recovery_messages:
            self.toast_label.set_label(
                self.t("config_file_recovered").format(path=self.store.recovery_messages[0])
            )
        elif self.session_snapshot_store.invalid_snapshot:
            self.toast_label.set_warning(self.t("session_snapshot_invalid"))
        elif self.store.read_only:
            self.toast_label.set_label(self.t("read_only_mode_enabled"))
        self.set_sidebar_visible(False)
        self.refresh_list()
        if self.store.encryption_locked:
            self.toast_label.set_label(self.t("connections_locked"))
            self.request_unlock_connections()
        else:
            self.schedule_startup_restore_or_local()

    def schedule_startup_local_terminal(self) -> None:
        if self.store.data.app.open_local_terminal_on_startup:
            GLib.idle_add(self.open_startup_local_terminal)
        GLib.idle_add(self.maybe_show_whats_new)

    def maybe_show_whats_new(self) -> bool:
        if self.whats_new_startup_checked or self.shutdown_in_progress:
            return GLib.SOURCE_REMOVE
        if not self.whats_new.should_show(self.store.path.parent, writable=not self.store.read_only):
            self.whats_new_startup_checked = True
            return GLib.SOURCE_REMOVE

        # On multi-monitor desktops the initial mapped signal can precede
        # monitor assignment and activation. Wait for the owner's actual
        # placement before presenting its transient non-modal window.
        if self.whats_new_startup_deadline is None:
            self.whats_new_startup_deadline = monotonic() + 2.0
        surface = self.get_surface()
        display = self.get_display()
        mapped = self.get_mapped()
        placement_pending = not mapped or surface is None
        if not placement_pending and display.get_monitors().get_n_items() > 1:
            placement_pending = (
                display.get_monitor_at_surface(surface) is None or not self.is_active()
            )
        if placement_pending and monotonic() < self.whats_new_startup_deadline:
            GLib.timeout_add(75, self.maybe_show_whats_new)
            return GLib.SOURCE_REMOVE
        if mapped:
            self.whats_new_startup_checked = True
            self.show_whats_new()
        return GLib.SOURCE_REMOVE

    def show_whats_new(self) -> None:
        if self.shutdown_in_progress:
            return
        if self.whats_new_window is not None:
            self.whats_new_window.present()
            return

        def acknowledge() -> None:
            if not self.store.read_only:
                self.whats_new.acknowledge(self.store.path.parent)

        window = build_whats_new_dialog(self, self.t, self.whats_new, acknowledge)
        self.whats_new_window = window

        def retire(source: Gtk.Window) -> None:
            if self.whats_new_window is source:
                self.whats_new_window = None

        window.connect("unrealize", retire)
        window.present()

    def schedule_startup_restore_or_local(self) -> None:
        if self.store.data.app.restore_sessions_on_startup and self.pending_session_snapshot:
            GLib.idle_add(self.prompt_restore_last_session)
        else:
            self.schedule_startup_local_terminal()

    def prompt_restore_last_session(self) -> bool:
        if self.startup_restore_prompt_pending or self.session_registry:
            return GLib.SOURCE_REMOVE
        self.startup_restore_prompt_pending = True
        dialog = Gtk.AlertDialog(
            message=self.t("restore_sessions_title"),
            detail=self.t("restore_sessions_detail").format(count=len(self.pending_session_snapshot)),
        )
        dialog.set_buttons([self.t("skip_restore_sessions"), self.t("restore_sessions")])
        dialog.set_cancel_button(0)
        dialog.set_default_button(1)
        dialog.choose(self, None, self.on_restore_last_session_decided, dialog)
        return GLib.SOURCE_REMOVE

    def on_restore_last_session_decided(
        self, dialog: Gtk.AlertDialog, result: Gio.AsyncResult, _data: Gtk.AlertDialog
    ) -> None:
        self.startup_restore_prompt_pending = False
        try:
            response = dialog.choose_finish(result)
        except GLib.Error:
            return
        snapshot = self.pending_session_snapshot
        self.pending_session_snapshot = []
        self.session_snapshot_store.clear()
        if response == 1:
            self.restore_session_snapshot(snapshot)
            GLib.idle_add(self.maybe_show_whats_new)
        else:
            self.schedule_startup_local_terminal()

    def open_startup_local_terminal(self) -> bool:
        if not self.session_registry:
            self.on_open_local_terminal(None)
        return GLib.SOURCE_REMOVE

    def show_toast(
        self,
        message: str,
        severity: NotificationSeverity = NotificationSeverity.INFORMATION,
    ) -> None:
        if not message:
            return
        self.toast_messages.append(message)
        self.toast_severity = max(self.toast_severity, severity)
        self.toast_icon.set_from_icon_name(NOTIFICATION_ICONS[self.toast_severity])
        frame = getattr(self, "toast_frame", None)
        if frame is not None:
            for role in ("cyan", "green", "yellow", "red"):
                frame.remove_css_class(f"termia-role-{role}")
            role = {
                NotificationSeverity.INFORMATION: "cyan", NotificationSeverity.SUCCESS: "green",
                NotificationSeverity.WARNING: "yellow", NotificationSeverity.ERROR: "red",
            }[self.toast_severity]
            frame.add_css_class(f"termia-role-{role}")
        self.toast_label.set_grouped_text("\n".join(self.toast_messages))
        if not hasattr(self, "toast_revealer"):
            return
        if self.toast_hide_id is not None:
            GLib.source_remove(self.toast_hide_id)
            self.toast_hide_id = None
        self.toast_revealer.set_reveal_child(True)
        self.toast_hide_id = GLib.timeout_add_seconds(
            TOAST_VISIBLE_SECONDS,
            self.hide_toast,
        )

    def hide_toast(self) -> bool:
        self.toast_hide_id = None
        self.toast_revealer.set_reveal_child(False)
        self.toast_messages.clear()
        self.toast_severity = NotificationSeverity.INFORMATION
        self.toast_icon.set_from_icon_name(
            NOTIFICATION_ICONS[NotificationSeverity.INFORMATION]
        )
        self.toast_label.set_grouped_text("")
        return GLib.SOURCE_REMOVE

    def t(self, key: str) -> str:
        return translate_key(key, self.store.data.app.language)

    def ensure_notes_writable(self) -> bool:
        if not self.ensure_writable():
            return False
        # The autosave timer can fire while a transfer dialog is still open.
        try:
            self.store.verified_profile_revision(include_settings=False)
        except ImportTargetChanged:
            self.refresh_translated_chrome()
            self.toast_label.set_error(self.t("profile_changed_on_disk"))
            return False
        return True

    def ensure_writable(self) -> bool:
        if reason := _profile_block_reason(self.store):
            self.toast_label.set_error(self.t(reason))
            return False
        if getattr(self.store, "resource_limit_error", False):
            self.toast_label.set_error(self.t("storage_limit_rejected"))
            return False
        if self.store.encryption_locked:
            self.toast_label.set_label(self.t("connections_locked"))
            self.request_unlock_connections()
            return False
        if not self.store.read_only:
            return True
        self.toast_label.set_label(self.t("read_only_mode_enabled"))
        return False

    def configure_write_action(
        self,
        widget: Gtk.Widget,
        *,
        enabled_tooltip: str | None = None,
    ) -> Gtk.Widget:
        write_blocked = self.store.read_only or self.store.encryption_locked
        widget.set_sensitive(not write_blocked)
        if write_blocked:
            reason = _profile_block_reason(self.store)
            if reason is None:
                if getattr(self.store, "resource_limit_error", False):
                    reason = "storage_limit_rejected"
                elif self.store.encryption_locked:
                    reason = "connections_locked_tooltip"
                else:
                    reason = "read_only_mode_tooltip"
            widget.set_tooltip_text(self.t(reason))
        else:
            widget.set_tooltip_text(enabled_tooltip)
        return widget

    def request_unlock_connections(self) -> bool:
        self.unlock_password_entry.set_text("")
        self.unlock_error_label.set_label(self.store.encryption_error)
        self.unlock_scrim.set_visible(True)
        self.unlock_panel.set_visible(True)
        self.main_root.set_sensitive(False)
        self.set_unlock_header_actions_sensitive(False)
        self.unlock_password_entry.grab_focus()
        return GLib.SOURCE_REMOVE

    def set_unlock_header_actions_sensitive(self, sensitive: bool) -> None:
        for control in (
            self.toggle_sidebar_button,
            self.new_tab_button,
            self.main_menu_button,
            getattr(self, "tool_launcher", None),
        ):
            if control is not None:
                control.set_sensitive(sensitive)

    def hide_unlock_panel(self) -> None:
        self.unlock_panel.set_visible(False)
        self.unlock_scrim.set_visible(False)
        self.main_root.set_sensitive(True)
        self.set_unlock_header_actions_sensitive(True)

    def on_unlock_connections_cancelled(self, _button: Gtk.Button | None = None) -> None:
        self.hide_unlock_panel()
        self.toast_label.set_label(self.t("connections_locked"))
        self.pending_session_snapshot = []
        self.schedule_startup_local_terminal()

    def on_unlock_connections_requested(self, _button: Gtk.Button | None = None) -> None:
        if self.store.unlock_connections(self.unlock_password_entry.get_text()):
            self.hide_unlock_panel()
            self.apply_app_theme()
            self.refresh_translated_chrome()
            self.refresh_list()
            if reason := _profile_block_reason(self.store):
                self.unlock_password_entry.set_text("")
                self.toast_label.set_error(self.t(reason))
                self.pending_session_snapshot = []
                self.schedule_startup_local_terminal()
                return
            if getattr(self.store, "invalid_connection_records", False):
                self.toast_label.set_error(self.t("connection_records_invalid"))
            else:
                self.toast_label.set_label(self.t("connections_unlocked"))
            snapshot_store = getattr(self, "session_snapshot_store", None)
            if snapshot_store is None:
                self.schedule_startup_local_terminal()
                return
            self.pending_session_snapshot = (
                snapshot_store.load()
                if self.store.data.app.restore_sessions_on_startup
                else []
            )
            if (getattr(snapshot_store, "invalid_snapshot", False)
                    and not getattr(self.store, "invalid_connection_records", False)):
                self.toast_label.set_warning(self.t("session_snapshot_invalid"))
            self.schedule_startup_restore_or_local()
            return
        if getattr(self.store, "resource_limit_error", False):
            self.hide_unlock_panel()
            self.refresh_translated_chrome()
            self.refresh_list()
            self.toast_label.set_error(self.t("storage_limit_rejected"))
            return
        self.unlock_error_label.set_label(self.t("unlock_connections_failed"))
        self.unlock_password_entry.set_text("")
        self.unlock_password_entry.grab_focus()

    def focus_startup_control(self) -> None:
        if self.unlock_panel.get_visible():
            self.unlock_password_entry.grab_focus()

    def on_main_window_close_request(self, _window: Gtk.Window) -> bool:
        if self.shutdown_in_progress:
            return False
        if not self.store.data.app.confirm_close_app:
            self.begin_main_window_shutdown()
            return True
        if self.close_confirmation_pending:
            return True
        self.close_confirmation_pending = True
        dialog = Gtk.AlertDialog(message=self.t("close_app"), detail=self.t("close_app_confirm"))
        dialog.set_buttons([self.t("cancel"), self.t("close_app")])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)
        dialog.choose(self, None, self.on_main_window_close_confirmed, dialog)
        return True

    def on_main_window_close_confirmed(
        self, dialog: Gtk.AlertDialog, result: Gio.AsyncResult, _data: Gtk.AlertDialog
    ) -> None:
        self.close_confirmation_pending = False
        try:
            response = dialog.choose_finish(result)
        except GLib.Error:
            return
        if response == 1:
            self.begin_main_window_shutdown()

    def on_unix_termination_signal(self) -> bool:
        self.begin_main_window_shutdown()
        return GLib.SOURCE_REMOVE

    def begin_main_window_shutdown(self) -> None:
        if self.shutdown_in_progress:
            return
        blocker = self.get_application().plugins.shutdown_blocker()
        if blocker is not None:
            language = normalize_language(self.store.data.app.language)
            self.toast_label.set_error(
                self.t("addon_external_failed").format(name=blocker.name(language))
            )
            return
        self.shutdown_in_progress = True
        self.stop_tab_drag_scroll()
        self.shutdown_deadline = monotonic() + SHUTDOWN_CLEANUP_DEADLINE_SECONDS
        self.shutdown_force_sent = False
        self.shutdown_transfers = tuple(self.file_transfer_controllers)
        log_event("application.shutdown_started", sessions=len(self.session_registry.sessions()))
        self.snippet_dialogs.shutdown()
        self.ssh_tunnels.shutdown()
        self.cancel_file_transfers(close_dialog=True)
        failed_save = False
        for operation, save in (
            ("sidebar_width", self.save_sidebar_width),
            ("session_snapshot", self.save_session_snapshot_before_close),
            ("connection_history", self.save_history_before_close),
        ):
            try:
                save()
            except (OSError, TypeError, ValueError):
                logger.warning("event=application.shutdown_save_failed operation=%s", operation)
                failed_save = True
        if failed_save:
            self.toast_label.set_error(self.t("shutdown_save_failed"))
        self.session_observer.shutdown(self.session_registry.sessions())
        self.prepare_terminal_sessions_for_shutdown()
        self.terminate_open_terminal_processes()
        GLib.timeout_add(500, self.finish_main_window_shutdown)

    def register_file_transfer(self, transfer: ManagedTransfer, pane: TerminalPane | None = None) -> None:
        self.file_transfer_controllers.add(transfer)
        if pane is not None:
            self.file_transfer_panes[transfer] = pane

    def sftp_plugin(self):
        plugin = self.get_application().plugins.plugins.get("sftp")
        if plugin and "sftp_explorer" in plugin.capabilities and plugin.requested_enabled and not plugin.problem:
            return plugin.instance
        return None

    def browse_sftp(self, popover, session, server, pane: TerminalPane | None = None):
        plugin = self.sftp_plugin()
        if plugin is None or self.store.encryption_locked:
            return
        parent = self if session is None else self.window_for_session(session)
        owner_id = session.id if session is not None else None
        endpoint = Endpoint(server.host, server.port, server.user, server.public_key, server.password)
        def get_view():
            if self.sftp_plugin() is plugin and not self.store.encryption_locked:
                return plugin.show(normalize_language(self.store.data.app.language))
            return None

        if pane is None:
            self.sftp_tool.browse(popover, parent, owner_id, endpoint, server.name, get_view)
            return

        def resolve_owner():
            current = pane.session_ref() if pane.session_ref is not None else None
            if (current is None or pane.retired or self.session_registry.get(current.id) is not current
                    or current.pane_for_terminal(pane.terminal) is not pane):
                return None
            return self.window_for_session(current), current.id

        self.sftp_tool.browse(
            popover, parent, owner_id, endpoint, server.name, get_view,
            resolve_owner=resolve_owner,
            register_transfer=lambda transfer: self.register_file_transfer(transfer, pane),
        )

    def scp_ui(self):
        plugin = self.get_application().plugins.plugins.get("scp")
        if plugin and "scp_upload_ui" in plugin.capabilities and plugin.requested_enabled and not plugin.problem:
            return plugin.instance
        return None

    def on_send_files_to_server(
        self,
        popover: Gtk.Popover,
        session: TerminalSession | None,
        server: Server,
        pane: TerminalPane | None = None,
    ) -> None:
        ui = self.scp_ui()
        if ui is None or self.store.encryption_locked:
            return
        popover.popdown()
        parent = self if session is None else self.window_for_session(session)
        try:
            views = ui.show(normalize_language(self.store.data.app.language))
        except Exception:
            logger.exception("Cannot initialize SCP upload views")
            self.toast_label.set_error(self.t("addon_open_failed"))
            return
        controller = FileTransferController(
            parent,
            self.t,
            self.toast_label,
            self.add_dialog_action_button,
            inspect_known_host_async,
            self.unregister_file_transfer,
            session.id if session is not None else None,
            ui=views,
        )
        self.register_file_transfer(controller, pane)
        try:
            controller.open_file_selection(server)
        except Exception:
            logger.exception("Cannot open SCP file selector")
            controller.cancel_active_transfer(close_dialog=True)
            self.toast_label.set_error(self.t("addon_open_failed"))

    @property
    def notes_installed(self) -> bool:
        # A saved activation preference can outlive the installed add-on.
        plugin = self.get_application().plugins.plugins.get("notes")
        return bool(
            plugin and "notes_data" in plugin.capabilities
            and plugin.problem not in {"addon_missing", "addon_metadata_failed", "addon_incompatible"}
        )

    def notes_available(self) -> bool:
        plugin = self.get_application().plugins.plugins.get("notes")
        return bool(
            not self.shutdown_in_progress and plugin and "notes_data" in plugin.capabilities
            and plugin.requested_enabled and plugin.instance is not None and not plugin.problem
        )

    def show_notes(self) -> None:
        if self.notes_available():
            self.get_application().plugins.show(
                "notes", normalize_language(self.store.data.app.language)
            )

    def show_server_notes(self, server_id: str) -> None:
        if self.notes_available():
            self.get_application().editor_server_ids.add(server_id)
            self.get_application().plugins.show_session(
                "notes", normalize_language(self.store.data.app.language), server_id,
            )

    def statistics_available(self):
        plugin = self.get_application().plugins.plugins.get("statistics")
        return bool(plugin and plugin.requested_enabled and plugin.instance and not plugin.problem)

    def show_statistics(self):
        self.get_application().plugins.show("statistics", normalize_language(self.store.data.app.language))

    def show_enabled_session_statistics(self, popover, session, terminal) -> None:
        if self.statistics_available():
            popover.popdown()
            self.get_application().plugins.show_session(
                "statistics", normalize_language(self.store.data.app.language),
                self.pane_state(session, terminal).server_id,
            )

    def save_session_snapshot_before_close(self) -> None:
        if self.store.read_only or not self.store.data.app.restore_sessions_on_startup:
            return
        from .workspace_layout import capture_workspace_tabs

        visible = self.visible_sessions_in_tab_order()
        visible_ids = {session.id for session in visible}
        remaining = [session for session in self.session_registry.sessions() if session.id not in visible_ids]
        self.session_snapshot_store.save(
            capture_workspace_tabs((*visible, *remaining), include_local_context=False)
        )

    def finish_main_window_shutdown(self) -> bool:
        if not self.shutdown_force_sent:
            self.terminate_open_terminal_processes(force=True)
            self.shutdown_force_sent = True
        pending_processes = self.pending_shutdown_terminal_processes()
        transfer_states = tuple(
            transfer.shutdown_cleanup_state() for transfer in self.shutdown_transfers
        )
        pending_transfers = transfer_states.count("pending")
        failed_transfers = transfer_states.count("failed")
        tunnels = getattr(self, "ssh_tunnels", None)
        pending_tunnels = tunnels is not None and tunnels.service.shutdown_cleanup_state() == "pending"
        timed_out = monotonic() >= self.shutdown_deadline and (
            pending_processes or pending_transfers or pending_tunnels
        )
        if (pending_processes or pending_transfers or pending_tunnels) and not timed_out:
            return GLib.SOURCE_CONTINUE

        if timed_out:
            outcome = "timed_out"
        elif failed_transfers:
            outcome = "failed"
        else:
            outcome = "stopped"
        if outcome != "stopped":
            log_event(
                "application.shutdown_cleanup_unverified",
                outcome=outcome,
                terminal_processes=len(pending_processes),
                transfers_pending=pending_transfers,
                transfers_failed=failed_transfers,
                tunnels_pending=pending_tunnels,
            )
        log_event("application.shutdown_finished", cleanup=outcome)
        application = self.get_application()
        if application is not None:
            application.quit()
        return GLib.SOURCE_REMOVE

    def apply_app_theme(self) -> None:
        settings = Gtk.Settings.get_default()
        if settings is not None:
            theme = self.store.data.app.theme
            if theme in ("light", "dark"):
                # Use GTK's built-in theme instead of guessing a desktop variant.
                settings.set_property("gtk-theme-name", "Default")
                self._explicit_theme_name_override = True
            elif getattr(self, "_explicit_theme_name_override", False):
                settings.reset_property("gtk-theme-name")
                self._explicit_theme_name_override = False
            if theme == "system":
                prefers_dark = system_prefers_dark_theme(
                    getattr(self, "_gnome_interface_settings", None)
                )
                if prefers_dark is None:
                    settings.reset_property("gtk-application-prefer-dark-theme")
                else:
                    settings.set_property("gtk-application-prefer-dark-theme", prefers_dark)
            else:
                settings.set_property("gtk-application-prefer-dark-theme", theme in ("dark", DARK_GLOW_THEME))
        self.install_tree_styles()

    def connect_system_theme_changes(self) -> None:
        self._gnome_interface_settings = gnome_interface_settings()
        if self._gnome_interface_settings is not None:
            self._gnome_interface_settings.connect(
                "changed::color-scheme",
                self.on_system_color_scheme_changed,
            )

    def on_system_color_scheme_changed(self, *_args: object) -> None:
        if self.store.data.app.theme == "system":
            self.apply_app_theme()

    def install_tree_styles(self) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            return
        terminal_settings = self.store.data.terminal
        theme = self.store.data.app.theme
        sidebar = getattr(self, "sidebar", None)
        if sidebar is not None:
            inset = 0 if theme == DARK_GLOW_THEME else 12
            sidebar.set_margin_top(inset)
            sidebar.set_margin_bottom(inset)
            sidebar.set_margin_start(inset)
            sidebar.set_margin_end(0 if theme == DARK_GLOW_THEME else 12)
        registry = getattr(self, "session_registry", None)
        if registry is not None:
            overflow = Gtk.Overflow.HIDDEN if theme == DARK_GLOW_THEME else Gtk.Overflow.VISIBLE
            for session in registry.sessions():
                for pane in session.panes.values():
                    pane.container.set_overflow(Gtk.Overflow.VISIBLE)
                    scroller = pane.terminal.get_parent()
                    if isinstance(scroller, Gtk.ScrolledWindow):
                        scroller.set_overflow(overflow)
        get_application = getattr(self, "get_application", None)
        application = get_application() if get_application is not None else None
        scope = getattr(application, "_window_theme_scope", None)
        if scope is not None:
            scope.set_enabled(theme == DARK_GLOW_THEME)
        provider = Gtk.CssProvider()
        provider.load_from_data(
            build_application_css(
                terminal_settings.background,
                terminal_settings.split_separator_color,
                terminal_settings.split_separator_thickness,
                theme,
                terminal_foreground=terminal_settings.foreground,
                dark_glow_border_color=self.store.data.app.dark_glow_border_color,
                include_retron=getattr(self, "retron_runtime", None) is None,
            )
        )
        previous_provider = getattr(self, "_application_css_provider", None)
        if previous_provider is not None:
            Gtk.StyleContext.remove_provider_for_display(display, previous_provider)
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self._application_css_provider = provider
        runtime = getattr(self, "retron_runtime", None)
        if runtime is not None:
            runtime.set_enabled(theme == DARK_GLOW_THEME)
        launcher = getattr(self, "tool_launcher", None)
        if launcher is not None:
            launcher.refresh()

    def retron_style_context(self) -> dict:
        return {
            "accent": self.store.data.app.dark_glow_border_color,
            "terminal_background": self.store.data.terminal.background,
            "terminal_foreground": self.store.data.terminal.foreground,
            "notes_background": self.store.data.app.notes_editor.get("background") or DEFAULT_NOTES_EDITOR_BACKGROUND,
        }

    def on_retron_editor(self, _button=None) -> None:
        for window in self.get_application().get_windows():
            if isinstance(window, TermiaWindow) and window.retron_runtime.editor is not None:
                window.retron_runtime.editor.present()
                return
        self.retron_runtime.show_editor(self, self.t)

    def refresh_retron_terminal_backgrounds(self) -> None:
        self.refresh_pane_appearances()

    def _build_ui(self) -> None:
        self.add_css_class("termia-main-window")
        window_overlay = Gtk.Overlay()
        self.set_child(window_overlay)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.main_root = root
        root.add_css_class("termia-main-surface")
        window_overlay.set_child(root)

        window_keys = Gtk.EventControllerKey.new()
        window_keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        window_keys.connect("key-pressed", self.on_window_key_pressed)
        self.add_controller(window_keys)

        header = Gtk.HeaderBar()
        header.add_css_class("termia-main-header")
        self.header = header
        self.set_titlebar(header)
        self.tool_registry = ToolRegistry()
        self.tool_registry.register(Tool(
            "appearance", "retron_editor", "applications-graphics-symbolic", self.on_retron_editor,
            lambda: self.retron_runtime.enabled and not self.shutdown_in_progress,
        ))
        self.external_tool_ids = set()
        self.register_external_tools()
        self.tool_registry.register(Tool(
            "ssh-tunnels", "ssh_tunnels", "network-transmit-receive-symbolic",
            self.ssh_tunnels.show, self.ssh_tunnels.available,
        ))
        self.tool_launcher = ToolLauncher(self.tool_registry, self.t)
        self.tool_launcher.add_css_class("termia-tools-launcher")
        self.connect("destroy", lambda *_: self.tool_launcher.close())
        header.pack_end(self.tool_launcher)

        header_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header_actions.set_margin_start(6)

        toggle_sidebar = Gtk.Button(icon_name="sidebar-hide-symbolic")
        self.toggle_sidebar_button = toggle_sidebar
        toggle_sidebar.set_tooltip_text(self.t("servers"))
        toggle_sidebar.connect("clicked", self.on_toggle_sidebar)
        header_actions.append(toggle_sidebar)

        new_tab_button = Gtk.Button(icon_name="tab-new-symbolic")
        self.new_tab_button = new_tab_button
        new_tab_button.set_tooltip_text(self.t("open_local_terminal_tooltip"))
        new_tab_button.connect("clicked", self.on_open_local_terminal)

        menu_button = Gtk.MenuButton()
        self.main_menu_button = menu_button
        menu_button.set_tooltip_text(self.t("main_menu"))
        menu_button.set_popover(self.build_main_menu(
            self.main_menu_actions,
            write_allowed=not (self.store.read_only or self.store.encryption_locked),
        ))
        menu_button.set_child(Gtk.Image.new_from_icon_name("open-menu-symbolic"))
        header_actions.append(menu_button)
        header_actions.append(new_tab_button)
        header.pack_start(header_actions)

        self.read_only_badge = Gtk.Label(label=self.t("read_only_badge"))
        self.read_only_badge.add_css_class("dim-label")
        self.read_only_badge.add_css_class("termia-read-only-badge")
        self.read_only_badge.set_visible(self.store.read_only)
        header.pack_end(self.read_only_badge)

        body = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        body.add_css_class("termia-main-paned")
        body.set_position(self.store.data.app.connection_sidebar_width)
        body.set_wide_handle(True)
        self.body = body
        self.sidebar_visible = True
        self.sidebar_width = self.store.data.app.connection_sidebar_width
        root.append(body)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sidebar_inset = 0 if self.store.data.app.theme == DARK_GLOW_THEME else 12
        sidebar.set_margin_top(sidebar_inset)
        sidebar.set_margin_bottom(sidebar_inset)
        sidebar.set_margin_start(sidebar_inset)
        sidebar.set_margin_end(0 if self.store.data.app.theme == DARK_GLOW_THEME else 12)
        self.sidebar = sidebar
        sidebar.add_css_class("termia-sidebar")
        body.set_start_child(sidebar)
        body.set_resize_start_child(False)
        body.set_shrink_start_child(True)
        body.set_resize_end_child(True)
        body.set_shrink_end_child(True)

        sidebar_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sidebar_actions.add_css_class("termia-sidebar-actions")
        add_group = Gtk.Button(icon_name="folder-new-symbolic")
        self.add_group_button = add_group
        add_group.connect("clicked", self.on_add_group)
        self.configure_write_action(
            add_group,
            enabled_tooltip=self.t("create_group_tooltip"),
        )
        add_server = Gtk.Button(icon_name="list-add-symbolic")
        self.add_server_button = add_server
        add_server.connect("clicked", self.on_add_server)
        self.configure_write_action(
            add_server,
            enabled_tooltip=self.t("create_ssh_connection_tooltip"),
        )
        add_local_terminal = Gtk.Button()
        add_local_terminal.set_child(build_add_badged_icon("utilities-terminal-symbolic"))
        self.add_local_terminal_button = add_local_terminal
        add_local_terminal.connect("clicked", self.on_add_local_terminal)
        self.configure_write_action(
            add_local_terminal,
            enabled_tooltip=self.t("create_local_terminal_profile_tooltip"),
        )
        save_workspace = Gtk.Button(icon_name="document-save-symbolic")
        self.save_workspace_button = save_workspace
        save_workspace.connect("clicked", self.on_save_workspace)
        self.configure_write_action(
            save_workspace,
            enabled_tooltip=self.t("save_workspace"),
        )
        expand_all = Gtk.Button(icon_name="pan-down-symbolic")
        self.expand_all_button = expand_all
        expand_all.set_tooltip_text(self.t("expand_all"))
        expand_all.connect("clicked", lambda _button: self.set_all_groups_expanded(True))
        collapse_all = Gtk.Button(icon_name="pan-up-symbolic")
        self.collapse_all_button = collapse_all
        collapse_all.set_tooltip_text(self.t("collapse_all"))
        collapse_all.connect("clicked", lambda _button: self.set_all_groups_expanded(False))
        sidebar_actions.append(add_group)
        sidebar_actions.append(add_server)
        sidebar_actions.append(add_local_terminal)
        sidebar_actions.append(save_workspace)
        sidebar_actions.append(expand_all)
        sidebar_actions.append(collapse_all)
        sidebar.append(sidebar_actions)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(self.t("filter_servers"))
        self.search_entry.connect("search-changed", self.on_server_filter_changed)
        sidebar.append(self.search_entry)

        self.server_list = self.create_sidebar_tree()

        scroller = Gtk.ScrolledWindow()
        self.server_scroller = scroller
        self.scroll_restore_id: int | None = None
        scroller.set_child(self.server_list)
        scroller.set_vexpand(True)
        scroller.set_hexpand(True)
        scroller.set_min_content_width(80)
        sidebar.append(scroller)

        self.summary_label = Gtk.Label()
        self.summary_label.set_xalign(0)
        self.summary_label.add_css_class("dim-label")
        sidebar.append(self.summary_label)
        self.initialize_sidebar_width_tracking()

        detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        detail.set_margin_top(0)
        detail.set_margin_bottom(0)
        detail.set_margin_start(0)
        detail.set_margin_end(0)
        detail.set_hexpand(True)
        detail.set_vexpand(True)
        body.set_end_child(detail)

        self.title_label = Gtk.Label(label=self.t("select_server"))
        self.title_label.set_xalign(0)
        self.title_label.add_css_class("title-2")

        self.info_label = Gtk.Label(label=self.t("empty_detail_hint"))
        self.info_label.set_xalign(0)
        self.info_label.set_wrap(True)

        self.session_tab_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.session_tab_controls.add_css_class("termia-session-tab-controls")
        self.session_tab_controls.set_visible(False)

        self.session_tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.session_tab_bar.set_homogeneous(True)
        self.session_tab_bar.add_css_class("termia-session-tabs")
        self.session_tab_bar.set_hexpand(True)
        tab_bar_drop = Gtk.DropTargetAsync.new(
            Gdk.ContentFormats.new([TERMINAL_TAB_DND_MIME_TYPE]), Gdk.DragAction.MOVE
        )
        tab_bar_drop.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        tab_bar_drop.connect("accept", self.on_tab_bar_drop_accept)
        tab_bar_drop.connect("drag-enter", self.on_tab_bar_drop_motion)
        tab_bar_drop.connect("drag-motion", self.on_tab_bar_drop_motion)
        tab_bar_drop.connect("drag-leave", self.on_tab_bar_drop_leave)
        tab_bar_drop.connect("drop", self.on_tab_bar_drop)

        self.session_tab_scroller = Gtk.ScrolledWindow()
        self.session_tab_scroller.add_css_class("termia-session-tab-scroller")
        self.session_tab_scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.session_tab_scroller.set_overlay_scrolling(True)
        self.session_tab_scroller.set_propagate_natural_width(False)
        self.session_tab_scroller.set_min_content_width(0)
        self.session_tab_scroller.set_hexpand(True)
        self.session_tab_scroller.set_child(self.session_tab_bar)
        self.session_tab_scroller.add_controller(tab_bar_drop)
        self.session_tab_scroller.get_hadjustment().connect(
            "changed", self.on_tab_scroll_adjustment_changed
        )
        self.session_tab_scroller.get_hadjustment().connect(
            "notify::page-size", self.on_tab_scroll_adjustment_changed
        )
        self.session_tab_scroller.get_hadjustment().connect(
            "notify::upper", self.on_tab_scroll_adjustment_changed
        )
        self.session_tab_controls.append(self.session_tab_scroller)

        self.tab_overflow_button = Gtk.MenuButton()
        self.tab_overflow_button.add_css_class("termia-tab-overflow-button")
        self.tab_overflow_button.set_has_frame(False)
        self.tab_overflow_button.set_direction(Gtk.ArrowType.DOWN)
        self.tab_overflow_button.set_tooltip_text(self.t("tab"))
        self.session_tab_controls.append(self.tab_overflow_button)
        detail.append(self.session_tab_controls)

        self.terminal_stack = Gtk.Stack()
        self.terminal_stack.add_css_class("termia-terminal-stack")
        self.terminal_stack.set_hexpand(True)
        self.terminal_stack.set_vexpand(True)
        detail.append(self.terminal_stack)
        self.install_tab_merge_drop_target()
        self.initialize_tab_overflow_menu()

        self._build_unlock_panel(window_overlay)

        toast_revealer = Gtk.Revealer()
        self.toast_revealer = toast_revealer
        toast_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        toast_revealer.set_transition_duration(180)
        toast_revealer.set_halign(Gtk.Align.CENTER)
        toast_revealer.set_valign(Gtk.Align.END)
        toast_revealer.set_margin_bottom(18)
        toast_revealer.set_margin_start(18)
        toast_revealer.set_margin_end(18)
        toast_revealer.set_can_target(False)

        toast_frame = Gtk.Frame()
        self.toast_frame = toast_frame
        toast_frame.add_css_class("termia-notification")
        toast_frame.add_css_class("background")
        toast_frame.add_css_class("card")
        toast_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        toast_content.set_margin_start(14)
        toast_content.set_margin_end(14)
        toast_content.prepend(self.toast_icon)
        toast_content.append(self.toast_label)
        toast_frame.set_child(toast_content)
        toast_revealer.set_child(toast_frame)
        window_overlay.add_overlay(toast_revealer)

    def _build_unlock_panel(self, window_overlay: Gtk.Overlay) -> None:
        unlock_scrim = Gtk.Box()
        self.unlock_scrim = unlock_scrim
        unlock_scrim.set_halign(Gtk.Align.FILL)
        unlock_scrim.set_valign(Gtk.Align.FILL)
        unlock_scrim.set_hexpand(True)
        unlock_scrim.set_vexpand(True)
        unlock_scrim.set_visible(False)
        window_overlay.add_overlay(unlock_scrim)

        unlock_panel = Gtk.Frame()
        self.unlock_panel = unlock_panel
        unlock_panel.add_css_class("background")
        unlock_panel.add_css_class("card")
        unlock_panel.set_halign(Gtk.Align.CENTER)
        unlock_panel.set_valign(Gtk.Align.CENTER)
        unlock_panel.set_size_request(380, -1)
        unlock_panel.set_margin_top(20)
        unlock_panel.set_margin_bottom(20)
        unlock_panel.set_margin_start(20)
        unlock_panel.set_margin_end(20)
        unlock_panel.set_visible(False)

        unlock_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        unlock_panel.set_child(unlock_content)

        # Form padding must not add a second inset around the shared action row.
        unlock_form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        unlock_form.set_margin_top(16)
        unlock_form.set_margin_start(16)
        unlock_form.set_margin_end(16)
        unlock_content.append(unlock_form)

        unlock_title = Gtk.Label(label=self.t("unlock_connections_title"))
        unlock_title.set_xalign(0)
        unlock_title.add_css_class("title-2")
        unlock_form.append(unlock_title)

        unlock_detail = Gtk.Label(label=self.t("unlock_connections_detail"))
        unlock_detail.set_xalign(0)
        unlock_detail.set_wrap(True)
        unlock_form.append(unlock_detail)

        unlock_password_entry = Gtk.PasswordEntry()
        self.unlock_password_entry = unlock_password_entry
        unlock_password_entry.set_show_peek_icon(True)
        unlock_password_entry.connect("activate", self.on_unlock_connections_requested)
        unlock_form.append(unlock_password_entry)

        unlock_error = Gtk.Label()
        self.unlock_error_label = unlock_error
        unlock_error.set_xalign(0)
        unlock_error.set_wrap(True)
        unlock_form.append(unlock_error)

        unlock_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        unlock_actions.set_halign(Gtk.Align.END)
        cancel_button = Gtk.Button(label=self.t("cancel"))
        cancel_button.connect("clicked", self.on_unlock_connections_cancelled)
        unlock_actions.append(cancel_button)
        unlock_button = Gtk.Button(label=self.t("unlock"))
        unlock_button.add_css_class("suggested-action")
        unlock_button.connect("clicked", self.on_unlock_connections_requested)
        unlock_actions.append(unlock_button)
        configure_action_area(unlock_actions)
        unlock_content.append(unlock_actions)
        window_overlay.add_overlay(unlock_panel)

    def on_window_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if self.unlock_panel.get_visible():
            if keyval == Gdk.KEY_Escape:
                self.on_unlock_connections_cancelled()
                return True
            return False
        keybindings = self.store.data.app.keybindings
        if keybinding_matches(keybindings.get("filter_servers", ""), keyval, state):
            return self.focus_server_filter()
        if keybinding_matches(keybindings.get("toggle_sidebar", ""), keyval, state):
            self.on_toggle_sidebar(None)
            return True
        if keybinding_matches(keybindings.get("toggle_main_menu", ""), keyval, state):
            return self.toggle_main_menu()
        if keybinding_matches(keybindings.get("new_local_terminal", ""), keyval, state):
            self.on_open_local_terminal(None)
            return True
        if keybinding_matches(keybindings.get("focus_next_region", ""), keyval, state):
            return self.cycle_main_focus(1)
        if keybinding_matches(keybindings.get("focus_previous_region", ""), keyval, state):
            return self.cycle_main_focus(-1)
        if self.sidebar_navigation_has_focus():
            return self.on_sidebar_navigation_key_pressed(_controller, keyval, _keycode, state)
        return False

    def toggle_main_menu(self) -> bool:
        popover = self.main_menu_button.get_popover()
        if popover is None:
            return False
        if popover.get_visible():
            popover.popdown()
        else:
            popover.popup()
        return True

    def cycle_main_focus(self, delta: int) -> bool:
        focused = self.get_focus()
        regions: list[tuple[Gtk.Widget, Gtk.Widget]] = []
        if self.sidebar_visible:
            regions.append((self.sidebar, self.search_entry))

        visible_page = self.visible_terminal_page()
        active_session = next(
            (
                session
                for session in self.visible_sessions_in_tab_order()
                if session.page is visible_page
            ),
            None,
        )
        if active_session is not None:
            if self.session_tab_controls.get_visible():
                active_session.tab_label.set_focusable(True)
                regions.append((self.session_tab_bar, active_session.tab_label))
            terminal = (
                active_session.split_terminals[-1]
                if active_session.split_terminals
                else active_session.terminal
            )
            regions.append((self.terminal_stack, terminal))

        if not regions:
            return False

        current_index = next(
            (
                index
                for index, (region, _target) in enumerate(regions)
                if focused is region or (focused is not None and focused.is_ancestor(region))
            ),
            -1 if delta > 0 else 0,
        )
        target_index = (current_index + delta) % len(regions)
        regions[target_index][1].grab_focus()
        return True

    def register_external_tools(self) -> None:
        runtime = self.get_application().plugins
        for plugin in runtime.plugins.values():
            if (not plugin.module or plugin.problem == "addon_missing" or plugin.id in self.external_tool_ids
                    or {"scp_upload_ui", "sftp_explorer"}.intersection(plugin.capabilities)):
                continue
            self.tool_registry.register(Tool(
                "external:" + plugin.id,
                lambda plugin=plugin: plugin.name(normalize_language(self.store.data.app.language)),
                plugin.icon,
                lambda identifier=plugin.id: runtime.show(
                    identifier, normalize_language(self.store.data.app.language)
                ),
                lambda plugin=plugin: (not self.shutdown_in_progress
                                       and plugin.instance is not None and not plugin.problem
                                       and (plugin.id != "notes" or (
                                           self.notes_available() and not self.store.encryption_locked
                                       ))),
            ))
            self.external_tool_ids.add(plugin.id)

    def refresh_translated_chrome(self) -> None:
        self.toggle_sidebar_button.set_tooltip_text(self.t("servers"))
        self.new_tab_button.set_tooltip_text(self.t("open_local_terminal_tooltip"))
        self.tool_launcher.refresh()
        self.main_menu_button.set_tooltip_text(self.t("main_menu"))
        self.main_menu_button.set_popover(
            self.build_main_menu(
                self.main_menu_actions,
                write_allowed=not (self.store.read_only or self.store.encryption_locked),
            )
        )
        self.read_only_badge.set_label(self.t("read_only_badge"))
        self.read_only_badge.set_visible(self.store.read_only)
        self.sync_window_title_with_visible_session()
        self.configure_write_action(
            self.add_group_button,
            enabled_tooltip=self.t("create_group_tooltip"),
        )
        self.configure_write_action(
            self.add_server_button,
            enabled_tooltip=self.t("create_ssh_connection_tooltip"),
        )
        self.configure_write_action(
            self.add_local_terminal_button,
            enabled_tooltip=self.t("create_local_terminal_profile_tooltip"),
        )
        self.configure_write_action(
            self.save_workspace_button,
            enabled_tooltip=self.t("save_workspace"),
        )
        self.expand_all_button.set_tooltip_text(self.t("expand_all"))
        self.collapse_all_button.set_tooltip_text(self.t("collapse_all"))
        self.search_entry.set_placeholder_text(self.t("filter_servers"))
        for session in self.session_registry.sessions():
            for pane in session.panes.values():
                self.update_pane_status(pane)
        self.render_detail()


class WindowThemeScope:
    """Scope the process-wide theme to native top-levels, including future dialogs."""

    def __init__(self):
        self.enabled = False
        self._title_controllers = WeakKeyDictionary()
        self._held_window = None
        self._held_device = None
        self._title_poll = None
        self.model = Gtk.Window.get_toplevels()
        self.handler = self.model.connect("items-changed", self.refresh)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.refresh()

    def refresh(self, *_args) -> None:
        if self.model is None:
            return
        windows = set()
        for index in range(self.model.get_n_items()):
            window = self.model.get_item(index)
            if window is not None:
                windows.add(window)
                if self.enabled:
                    window.add_css_class(DARK_GLOW_CLASS)
                    if isinstance(window, Gtk.Window):
                        self._watch_titlebar(window)
                else:
                    window.remove_css_class(DARK_GLOW_CLASS)
                    self._unwatch_titlebar(window)
        for window in list(self._title_controllers):
            if window not in windows:
                self._unwatch_titlebar(window)

    def _watch_titlebar(self, window: Gtk.Window) -> None:
        if window in self._title_controllers:
            return
        click = Gtk.GestureClick()
        click.set_button(1)
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        pressed = click.connect("pressed", self._on_title_pressed, window.weak_ref())
        released = click.connect("released", self._on_title_released, window.weak_ref())
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_pressed = keys.connect("key-pressed", self._on_title_key, window.weak_ref())
        unmap_handler = window.connect("unmap", self._on_title_unmap)
        window.add_controller(click)
        window.add_controller(keys)
        self._title_controllers[window] = (
            ((click.weak_ref(), (pressed, released)), (keys.weak_ref(), (key_pressed,))),
            unmap_handler,
        )

    def _unwatch_titlebar(self, window: Gtk.Window) -> None:
        if self._held_window is not None and self._held_window() is window:
            self._clear_title_feedback()
        registration = self._title_controllers.pop(window, None)
        if registration is None:
            return
        controllers, unmap_handler = registration
        for controller_ref, handlers in controllers:
            controller = controller_ref()
            if controller is not None:
                for handler in handlers:
                    if controller.handler_is_connected(handler):
                        controller.disconnect(handler)
                if controller.get_widget() is window:
                    window.remove_controller(controller)
        if window.handler_is_connected(unmap_handler):
            window.disconnect(unmap_handler)

    @staticmethod
    def _is_title_target(widget: Gtk.Widget | None) -> bool:
        while widget is not None:
            if isinstance(widget, (Gtk.Button, Gtk.MenuButton, Gtk.Editable,
                                   Gtk.DropDown, Gtk.Switch, Gtk.Range, Gtk.WindowControls)):
                return False
            if isinstance(widget, Gtk.WindowHandle):
                return True
            widget = widget.get_parent()
        return False

    def _on_title_pressed(self, gesture, _count: int, x: float, y: float, window_ref) -> None:
        window = window_ref()
        if not self.enabled or window is None or window.has_css_class("message"):
            return
        device = gesture.get_current_event_device()
        if device is not None and self._is_title_target(window.pick(x, y, Gtk.PickFlags.DEFAULT)):
            self._clear_title_feedback()
            self._held_window = window_ref
            self._held_device = device
            window.add_css_class("termia-title-held")
            # Native window moves reset GTK gestures and may consume the
            # release. Query the pointer surface without claiming the gesture.
            self._title_poll = GLib.timeout_add(50, self._poll_title_feedback)

    def _on_title_released(self, _gesture, _count, _x, _y, window_ref) -> None:
        if self._held_window is not None and self._held_window() is window_ref():
            self._clear_title_feedback()

    def _on_title_key(self, _controller, keyval, _keycode, _state, window_ref) -> bool:
        if keyval == Gdk.KEY_Escape and self._held_window is not None and self._held_window() is window_ref():
            self._clear_title_feedback()
        return False

    def _poll_title_feedback(self) -> bool:
        window = self._held_window() if self._held_window is not None else None
        if not self.enabled or window is None or not window.get_mapped() or self._held_device is None:
            self._title_poll = None
            self._clear_title_feedback()
            return GLib.SOURCE_REMOVE
        surface = window.get_surface()
        if surface is None:
            self._title_poll = None
            self._clear_title_feedback()
            return GLib.SOURCE_REMOVE
        over, _x, _y, state = surface.get_device_position(self._held_device)
        # A compositor may temporarily own the pointer during native movement.
        # Wait for its return rather than treating missing surface focus as up.
        if over and not state & Gdk.ModifierType.BUTTON1_MASK:
            self._title_poll = None
            self._clear_title_feedback()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _on_title_unmap(self, window: Gtk.Window) -> None:
        if self._held_window is not None and self._held_window() is window:
            self._clear_title_feedback()

    def _clear_title_feedback(self) -> None:
        if self._title_poll is not None:
            GLib.source_remove(self._title_poll)
            self._title_poll = None
        window = self._held_window() if self._held_window is not None else None
        if window is not None:
            window.remove_css_class("termia-title-held")
        self._held_window = None
        self._held_device = None

    def close(self, *_args) -> None:
        self._clear_title_feedback()
        if self.model is not None:
            self.set_enabled(False)
            self.model.disconnect(self.handler)
            self.model = None


class TermiaApp(Gtk.Application):
    def __init__(self, *, whats_new_preview: bool = False) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.whats_new_preview = whats_new_preview

    def initialize_plugins(
        self, store, *, notes_ensure_writable=None, notes_show_error=None, notes_show_toast=None,
    ):
        def diagnostics_context():
            return asdict(self.diagnostic_context())

        capabilities = {
            "diagnostics_context": diagnostics_context,
            "context": diagnostics_context,  # Compatibility alias for API 2 plugins.
            "session_events": 1,
            "scp_upload_ui": 1,
            "sftp_explorer": 1,
            "statistics_data": StatisticsData(store),
            "attach_window": self.add_window,
            "apply_style": self.apply_addon_style,
        }
        # API 2 editors can retain unsaved tabs even when their windows are hidden.
        self.editor_server_ids: set[str] = set()
        if notes_ensure_writable is not None and notes_show_error is not None and notes_show_toast is not None:
            capabilities.update(
                notes_data=NotesData(store, remember_server=self.editor_server_ids.add),
                notes_ensure_writable=notes_ensure_writable,
                notes_show_error=notes_show_error,
                notes_show_toast=notes_show_toast,
            )
        self.plugins = PluginRuntime(
            PLUGINS_DIR, PLUGIN_SETTINGS_DIR, capabilities,
            blocked=os.environ.get("TERMIA_DISABLE_PLUGINS") == "1",
            changed=self.refresh_plugin_actions,
            catalog_key=OFFICIAL_CATALOG_KEY,
            legacy_defaults={"statistics": store.data.app.statistics_enabled,
                             "sftp": store.data.app.sftp_enabled},
        )
        self.addon_catalog = None
        if OFFICIAL_CATALOG_KEY is not None and not self.plugins.blocked:
            installer = self.plugins.installer
            cache = CatalogCache(PLUGIN_SETTINGS_DIR / "catalog.json", OFFICIAL_CATALOG_KEY)
            self.addon_catalog = CatalogActions(
                ADDON_API_VERSION,
                cache.load,
                lambda cancel: cache.refresh(installer.download_catalog, cancel),
                installer.install_catalog_entry,
            )
        self.connect("shutdown", self.plugins.close)

    @staticmethod
    def apply_addon_style(widget, role):
        roles = {
            "panel": ("termia-dialog-panel",),
            "content": ("termia-dialog-content",),
            "text_frame": ("termia-content-frame", "termia-text-surface"),
        }
        if role not in roles:
            raise ValueError(f"Unsupported add-on visual role: {role}")
        for css_class in roles[role]:
            widget.add_css_class(css_class)

    def _notes_editors(self):
        # Hidden editors may still have pending drafts.
        return [
            plugin for plugin in self.plugins.plugins.values()
            if plugin.instance is not None and "notes_data" in plugin.capabilities
        ]

    def prepare_notes_transfer(self) -> bool:
        try:
            return all(
                not plugin.problem and plugin.instance.prepare_close() is True
                for plugin in self._notes_editors()
            )
        except Exception:
            logger.exception("Cannot save pending notes before transfer")
            return False

    def close_notes_editors(self) -> bool:
        try:
            for plugin in self._notes_editors():
                plugin.instance.close()
        except Exception:
            logger.exception("Cannot close Notes before importing data")
            return False
        self.editor_server_ids.clear()
        return True

    def refresh_plugin_actions(self):
        if not any(p.instance is not None and "notes_data" in p.capabilities for p in self.plugins.plugins.values()):
            self.editor_server_ids.clear()
        for window in self.get_windows():
            if isinstance(window, TermiaWindow):
                launcher = getattr(window, "tool_launcher", None)
                if launcher is not None:
                    window.register_external_tools()
                    scp_available = window.scp_ui() is not None
                    if not scp_available:
                        for transfer in tuple(window.file_transfer_controllers):
                            if isinstance(transfer, FileTransferController):
                                transfer.cancel_active_transfer(close_dialog=True)
                    sftp_available = window.sftp_plugin() is not None
                    if not sftp_available:
                        window.sftp_tool.cancel_all()
                    available = window.statistics_available()
                    window.main_menu_actions = replace(
                        window.main_menu_actions,
                        statistics=window.show_statistics if available else None,
                        manage_notes=window.show_notes if window.notes_available() else None,
                    )
                    window.terminal_menu_actions = replace(
                        window.terminal_menu_actions,
                        browse_files=window.browse_sftp if sftp_available else None,
                        send_files=window.on_send_files_to_server if scp_available else None,
                        session_statistics=window.show_enabled_session_statistics if available else None,
                    )
                    window.refresh_translated_chrome()

    def diagnostic_context(self) -> DiagnosticContext:
        sessions = terminals = ssh = local = 0
        processes = {}

        def retain(process, kind="child", orphan=False):
            if process is None:
                return
            if process.start_time is not None:
                key = (process.pid, process.start_time)
                processes.setdefault(key, ManagedProcess(*key, kind, orphan))
            for member in process.session_members:
                key = (member.pid, member.start_time)
                processes.setdefault(key, ManagedProcess(*key, "child", orphan))

        for window in self.get_windows():
            if not isinstance(window, TermiaWindow):
                continue
            for session in window.session_registry.sessions():
                sessions += 1
                for pane in session.panes.values():
                    if pane.retired:
                        continue
                    terminals += 1
                    is_ssh = pane.server_id is not None
                    local += not is_ssh
                    ssh += bool(is_ssh and pane.connected and pane.child_process is not None)
                    retain(pane.child_process, "ssh" if is_ssh else "shell")
            for process in window.orphaned_terminal_processes:
                retain(process, orphan=True)
        return DiagnosticContext(sessions, terminals, ssh, local, tuple(processes.values()))

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        self._window_theme_scope = WindowThemeScope()
        self.connect("shutdown", self._window_theme_scope.close)
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-label-select-on-focus", False)

    def do_activate(self) -> None:
        window = self.props.active_window
        created = window is None
        if window is None:
            try:
                window = TermiaWindow(self)
            except ProfileRecoveryError:
                self.hold()
                alert = Gtk.AlertDialog(message=translate_key("profile_recovery_failed", detect_system_language()))
                alert.choose(None, None, lambda *_: self.release())
                return
        log_event("application.activated", window_created=created)
        window.present()
        if created:
            window.focus_startup_control()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Termia")
    parser.add_argument("--debug", action="store_true", help="enable diagnostic logging")
    parser.add_argument("--whats-new-preview", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    configure_debug_logging(args.debug)
    app = TermiaApp(whats_new_preview=args.whats_new_preview)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
