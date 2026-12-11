# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Manage external tools and apply their preferences on Save."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event, Thread

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .addon_catalog import CatalogEntry, CatalogSnapshot
from .dialog_actions import add_dialog_action_button
from .dialog_window import DialogWindow
from .i18n import normalize_language
from .plugin_installer import OFFICIAL_ADDONS, PluginInstallError
from .stores import ConnectionStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CatalogActions:
    api_version: int
    load: Callable[[], CatalogSnapshot | None]
    refresh: Callable[[Event], CatalogSnapshot | None]
    install: Callable[[CatalogEntry, Event, bool], None]


class OptionalToolsDialog:
    def __init__(
        self,
        parent: Gtk.Window,
        store: ConnectionStore,
        translate: Callable[[str], str],
        notify: Callable[[str], None],
        *, external_options=None, external_apply=None, installer=None, register_installed=None,
        catalog: CatalogActions | None = None,
    ) -> None:
        self.parent = parent
        self.store = store
        self.translate = translate
        self.notify = notify
        self.external_options = external_options or list
        self.external_apply = external_apply
        self.installer = installer
        self.register_installed = register_installed
        self.catalog = catalog
        self.window = None

    def show(self) -> None:
        application = self.parent.get_application()
        existing = getattr(application, "optional_tools_window", None) if application else self.window
        if existing is not None:
            existing.unminimize()
            existing.present()
            return
        dialog = DialogWindow(
            title=self.translate("optional_tools"),
            application=application,
            modal=False,
        )
        if application:
            application.optional_tools_window = dialog
        self.window = dialog
        dialog.set_resizable(True)
        dialog.set_default_size(578, 480 if self.catalog is not None else -1)
        add_dialog_action_button(
            dialog, self.translate("cancel"), Gtk.ResponseType.CANCEL,
        )
        save = add_dialog_action_button(
            dialog, self.translate("save"), Gtk.ResponseType.OK,
        )

        content = dialog.get_content_area()
        content.set_spacing(12)
        for side in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{side}")(16)

        writable = not self.store.read_only and not self.store.encryption_locked
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            propagate_natural_height=True,
            vexpand=True,
        )
        scroller.set_child(rows)
        content.append(scroller)
        action_sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        reinstall_sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        external_rows = {}
        install_buttons = {}
        remove_buttons = {}
        install_task = None
        closed = Event()
        catalog_entries: dict[str, CatalogEntry] = {}
        catalog_loading = self.catalog is not None
        catalog_fitted = False
        catalog_status = Gtk.Label(xalign=0, wrap=True, visible=catalog_loading)
        if catalog_loading:
            catalog_status.add_css_class("dim-label")
            catalog_status.set_text(self.translate("addon_catalog_loading"))
            content.append(catalog_status)
        hint = Gtk.Label(xalign=0, wrap=True, visible=False)
        hint.add_css_class("dim-label")
        content.append(hint)

        def refresh_actions():
            idle = install_task is None
            for identifier, button in install_buttons.items():
                button.set_sensitive(
                    idle and not catalog_loading and writable and self.installer is not None
                    and not self.installer.replacement_pending(identifier)
                    and not self.installer.removal_pending(identifier)
                )
            for identifier, button in remove_buttons.items():
                button.set_sensitive(
                    idle and writable and not self.installer.replacement_pending(identifier)
                    and not self.installer.removal_pending(identifier)
                )
            save.set_sensitive(idle and any(
                switch.get_sensitive() for _, switch, _ in external_rows.values()
            ))

        def render_addon(slot, identifier, option):
            previous = slot.get_first_child()
            if previous is not None:
                slot.remove(previous)
            install_buttons.pop(identifier, None)
            remove_buttons.pop(identifier, None)
            entry = catalog_entries.get(identifier)
            official = entry is not None or (self.catalog is None and identifier in OFFICIAL_ADDONS)
            if entry is not None:
                language = normalize_language(self.store.data.app.language)
                catalog_title = entry.names.get(language, entry.names["en"])
                description = entry.descriptions.get(language) or entry.descriptions.get("en", "")
                if not description and identifier in OFFICIAL_ADDONS:
                    description = self.translate(f"addon_catalog_{identifier}_description")
            elif official:
                catalog_title = self.translate(f"addon_catalog_{identifier}")
                description = self.translate(f"addon_catalog_{identifier}_description")
            else:
                catalog_title, description = identifier, ""
            title = option[1] if option else catalog_title
            missing = option is None or (
                official and option[2] == "addon_missing" and self.installer is not None
                and not self.installer.has_destination(identifier)
            )
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, valign=Gtk.Align.CENTER)
            action_sizes.add_widget(actions)
            if missing:
                title = catalog_title
                status_text = self.translate("addon_catalog_not_installed")
                action = Gtk.Button(label=self.translate("addon_install_button"))
            else:
                _, _, problem, enabled, available = option
                switch = Gtk.Switch(active=enabled, sensitive=available and writable, valign=Gtk.Align.CENTER)
                switch.set_tooltip_text(title)
                switch.connect("notify::active", refresh_hint)
                actions.append(switch)
                status_text = self.translate(problem) if problem else ""
                action = switch
            if official:
                if missing:
                    button = action
                else:
                    button = Gtk.Button(icon_name="view-refresh-symbolic")
                    reinstall_sizes.add_widget(button)
                    label = self.translate("addon_reinstall_button")
                    button.set_tooltip_text(label)
                    button.update_property([Gtk.AccessibleProperty.LABEL], [label])
                actions.append(button)
                install_buttons[identifier] = button
            installed = not missing and self.installer is not None and self.installer.has_destination(identifier)
            if installed:
                remove = Gtk.Button(icon_name="user-trash-symbolic")
                label = self.translate("addon_remove_button")
                remove.set_tooltip_text(label)
                remove.update_property([Gtk.AccessibleProperty.LABEL], [label])
                remove.connect("clicked", lambda *_: request_remove(identifier, title))
                actions.append(remove)
                remove_buttons[identifier] = remove
            status = self.add_addon_row(slot, title, description, actions, action, status_text)
            if official:
                if self.installer is not None and self.installer.replacement_pending(identifier):
                    status.set_text(self.translate("addon_install_restart"))
                    status.set_visible(True)
                    button.set_sensitive(False)
                button.connect("clicked", lambda *_: request_install(slot, identifier, title, status))
            if installed and self.installer.removal_pending(identifier):
                message = (
                    "addon_remove_retry" if identifier in self.installer.removal_failures
                    else "addon_remove_restart"
                )
                status.set_text(self.translate(message))
                status.set_visible(True)
            if not missing:
                external_rows[identifier] = (title, switch, status)
            return status

        def request_remove(identifier, title):
            if (self.installer is None or install_task is not None or closed.is_set()
                    or self.store.read_only or self.store.encryption_locked):
                return
            confirm = Gtk.AlertDialog(
                message=self.translate("addon_remove_title").format(name=title),
                detail=self.translate("addon_remove_detail"),
            )
            confirm.set_buttons([self.translate("cancel"), self.translate("addon_remove_button")])
            confirm.set_cancel_button(0)
            confirm.set_default_button(0)

            def confirmed(alert, result, *_args):
                try:
                    choice = alert.choose_finish(result)
                except GLib.Error:
                    return
                if (choice != 1 or closed.is_set() or install_task is not None
                        or self.store.read_only or self.store.encryption_locked):
                    return
                try:
                    self.installer.schedule_removal(identifier)
                except (OSError, PluginInstallError):
                    logger.exception("Could not schedule add-on removal: %s", identifier)
                    row = external_rows.get(identifier)
                    if row is not None:
                        status = row[2]
                        status.set_text(self.translate("addon_remove_failed"))
                        status.set_visible(True)
                    return
                render_rows()

            confirm.choose(dialog, None, confirmed)

        def request_install(slot, identifier, title, status):
            if (self.installer is None or install_task is not None or closed.is_set()
                    or catalog_loading or self.store.read_only or self.store.encryption_locked
                    or self.installer.removal_pending(identifier)):
                return
            if not self.installer.has_destination(identifier):
                start_install(slot, identifier, status, False)
                return
            confirm = Gtk.AlertDialog(
                message=self.translate("addon_reinstall_title").format(name=title),
                detail=self.translate("addon_reinstall_detail"),
            )
            confirm.set_buttons([self.translate("cancel"), self.translate("addon_reinstall_button")])
            confirm.set_cancel_button(0)
            confirm.set_default_button(0)

            def confirmed(alert, result, *_args):
                try:
                    choice = alert.choose_finish(result)
                except GLib.Error:
                    return
                if (choice == 1 and not closed.is_set() and install_task is None
                        and not self.store.read_only and not self.store.encryption_locked):
                    start_install(slot, identifier, status, True)

            confirm.choose(dialog, None, confirmed)

        def start_install(slot, identifier, status, replacement):
            nonlocal install_task
            entry = catalog_entries.get(identifier)
            if self.installer.removal_pending(identifier) or (self.catalog is not None and entry is None):
                return
            cancel = closed
            install_task = cancel
            status.set_text(self.translate("addon_install_in_progress"))
            status.set_visible(True)
            refresh_actions()

            def work():
                error = ""
                try:
                    if self.catalog is None:
                        self.installer.install(identifier, cancel, replacement=replacement)
                    else:
                        self.catalog.install(entry, cancel, replacement)
                except PluginInstallError as failure:
                    error = str(failure)
                except Exception:
                    logger.exception("Could not install official add-on: %s", identifier)
                    error = "addon_install_failed"
                GLib.idle_add(completed, error)

            def completed(error):
                nonlocal install_task
                install_task = None
                if not error and not replacement:
                    try:
                        self.register_installed(identifier)
                    except Exception:
                        logger.exception("Could not register installed add-on: %s", identifier)
                        error = "addon_install_register_failed"
                if closed.is_set():
                    return GLib.SOURCE_REMOVE
                if error:
                    result = error
                elif replacement:
                    install_buttons[identifier].set_sensitive(False)
                    result = "addon_install_restart"
                else:
                    option = next(option for option in self.external_options() if option[0] == identifier)
                    new_status = render_addon(slot, identifier, option)
                    new_status.set_text(self.translate("addon_install_ready"))
                    new_status.set_visible(True)
                    refresh_actions()
                    refresh_hint()
                    return GLib.SOURCE_REMOVE
                status.set_text(self.translate(result))
                status.set_visible(True)
                refresh_actions()
                return GLib.SOURCE_REMOVE

            Thread(target=work, name="termia-addon-install", daemon=True).start()

        def close_dialog(*_args, closed=closed, application=application, dialog=dialog, owner=self):
            if closed.is_set():
                return
            closed.set()
            if application and getattr(application, "optional_tools_window", None) is dialog:
                application.optional_tools_window = None
            if owner.window is dialog:
                owner.window = None

        def external_changes():
            active = {item[0]: item[3] for item in self.external_options()}
            return [
                (identifier, title, switch, status)
                for identifier, (title, switch, status) in external_rows.items()
                if switch.get_sensitive() and switch.get_active() != active.get(identifier)
            ]

        def refresh_hint(*_args):
            messages = []
            changed = external_changes()
            if changed:
                messages.append(self.translate("addon_external_pending").format(
                    addons=", ".join(item[1] for item in changed)
                ))
            hint.set_text("\n".join(messages))
            hint.set_visible(bool(messages))

        def render_rows():
            focus = dialog.get_focus()
            focused_switch = next(
                (identifier for identifier, (_, switch, _) in external_rows.items() if switch is focus), None,
            )
            focused_button = next(
                (identifier for identifier, button in install_buttons.items() if button is focus), None,
            )
            focused_remove = next(
                (identifier for identifier, button in remove_buttons.items() if button is focus), None,
            )
            pending = {identifier: switch.get_active()
                       for identifier, _, switch, _ in external_changes()}
            installed = {option[0]: option for option in self.external_options()}
            while (child := rows.get_first_child()) is not None:
                rows.remove(child)
            external_rows.clear()
            install_buttons.clear()
            remove_buttons.clear()
            available = OFFICIAL_ADDONS if self.catalog is None else catalog_entries
            for identifier in dict.fromkeys((*available, *installed)):
                slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                rows.append(slot)
                render_addon(slot, identifier, installed.get(identifier))
                if identifier in pending and identifier in external_rows:
                    external_rows[identifier][1].set_active(pending[identifier])
            refresh_actions()
            refresh_hint()
            if focused_switch in external_rows:
                external_rows[focused_switch][1].grab_focus()
            elif focused_button in install_buttons:
                install_buttons[focused_button].grab_focus()
            elif focused_remove in remove_buttons and remove_buttons[focused_remove].get_sensitive():
                remove_buttons[focused_remove].grab_focus()

        def catalog_updated(snapshot, loading):
            nonlocal catalog_loading, catalog_fitted
            if closed.is_set():
                return GLib.SOURCE_REMOVE
            catalog_loading = loading
            catalog_entries.clear()
            if snapshot is not None:
                catalog_entries.update(
                    (entry.identifier, entry) for entry in snapshot.catalog.compatible(self.catalog.api_version)
                )
            if loading:
                message = self.translate("addon_catalog_loading")
            elif snapshot is None:
                message = self.translate("addon_catalog_unavailable")
            elif snapshot.stale:
                date = snapshot.refreshed_at.astimezone().strftime("%x %X")
                message = self.translate("addon_catalog_stale").format(date=date)
            else:
                message = ""
            catalog_status.set_text(message)
            catalog_status.set_visible(bool(message))
            render_rows()
            if catalog_entries and not catalog_fitted:
                catalog_fitted = True
                width, height = dialog.get_default_size()
                width = max(width, dialog.get_width())
                natural = dialog.measure(Gtk.Orientation.VERTICAL, width).natural
                surface = dialog.get_surface()
                monitor = dialog.get_display().get_monitor_at_surface(surface) if surface else None
                if monitor is not None:
                    natural = min(natural, monitor.get_geometry().height)
                if natural > max(height, dialog.get_height()):
                    dialog.set_default_size(width, natural)
            return GLib.SOURCE_REMOVE

        def refresh_catalog():
            cached = None
            try:
                cached = self.catalog.load()
                if cached is not None and not closed.is_set():
                    GLib.idle_add(catalog_updated, cached, True)
                snapshot = self.catalog.refresh(closed)
            except Exception:
                if closed.is_set():
                    return
                logger.exception("Could not refresh the signed add-on catalog")
                snapshot = cached
            if not closed.is_set():
                GLib.idle_add(catalog_updated, snapshot, False)

        render_rows()

        def on_response(current: DialogWindow, response: Gtk.ResponseType) -> None:
            if response != Gtk.ResponseType.OK:
                close_dialog()
                current.destroy()
                return
            if install_task is not None:
                return
            changed = external_changes()
            if not changed:
                close_dialog()
                current.destroy()
                return
            if self.store.read_only or self.store.encryption_locked:
                self.notify(self.translate("read_only_mode_enabled"))
                return
            messages = []
            applied = []
            for identifier, title, switch, status in changed:
                try:
                    self.external_apply(identifier, switch.get_active())
                except Exception:
                    logger.exception("Cannot apply plugin preference: %s", identifier)
                    option = next(item for item in self.external_options() if item[0] == identifier)
                    message = (f"{title}: {self.translate(option[2])}" if option[2]
                               else self.translate("addon_external_failed").format(name=title))
                    switch.set_active(option[3])
                    switch.set_sensitive(
                        option[4] and not self.store.read_only and not self.store.encryption_locked
                    )
                    status.set_text(message)
                    status.set_visible(True)
                    if applied:
                        messages.append(self.translate("addon_external_applied").format(
                            addons=", ".join(applied)
                        ))
                    messages.append(message)
                    self.notify("\n".join(messages))
                    refresh_hint()
                    return
                else:
                    applied.append(title)
                    option = next(item for item in self.external_options() if item[0] == identifier)
                    status.set_text(self.translate(option[2]) if option[2] else "")
                    status.set_visible(bool(option[2]))
            if applied:
                messages.append(self.translate("addon_external_applied").format(addons=", ".join(applied)))
            self.notify("\n".join(messages))
            close_dialog()
            current.destroy()

        dialog.connect("destroy", close_dialog)
        dialog.connect("response", on_response)
        dialog.present()
        if self.catalog is not None:
            Thread(target=refresh_catalog, name="termia-addon-catalog", daemon=True).start()

    @staticmethod
    def add_addon_row(
        content: Gtk.Box, title: str, description: str, actions: Gtk.Box, action: Gtk.Widget, status_text: str,
    ) -> Gtk.Label:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        label = Gtk.Label(label=title, xalign=0)
        label.add_css_class("heading")
        label.set_mnemonic_widget(action)
        details.append(label)
        if description:
            details.append(Gtk.Label(label=description, xalign=0, wrap=True))
        status = Gtk.Label(label=status_text, xalign=0, wrap=True, visible=bool(status_text))
        status.add_css_class("dim-label")
        details.append(status)
        row.append(details)
        row.append(actions)
        row.set_margin_top(10)
        row.set_margin_bottom(10)
        row.set_margin_start(12)
        row.set_margin_end(12)
        frame = Gtk.Frame(child=row)
        frame.add_css_class("card")
        content.append(frame)
        return status
