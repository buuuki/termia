# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Manage external tools and apply their preferences on Save."""

from __future__ import annotations

import logging
from collections.abc import Callable
from threading import Event, Thread

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .dialog_actions import add_dialog_action_button
from .dialog_window import DialogWindow
from .plugin_installer import OFFICIAL_ADDONS, PluginInstallError
from .stores import ConnectionStore

logger = logging.getLogger(__name__)


class OptionalToolsDialog:
    def __init__(
        self,
        parent: Gtk.Window,
        store: ConnectionStore,
        translate: Callable[[str], str],
        notify: Callable[[str], None],
        *, external_options=None, external_apply=None, installer=None, register_installed=None,
    ) -> None:
        self.parent = parent
        self.store = store
        self.translate = translate
        self.notify = notify
        self.external_options = external_options or list
        self.external_apply = external_apply
        self.installer = installer
        self.register_installed = register_installed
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
        dialog.set_default_size(578, -1)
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

        installed = {option[0]: option for option in self.external_options()}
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
        install_task = None
        closed = Event()
        hint = Gtk.Label(xalign=0, wrap=True, visible=False)
        hint.add_css_class("dim-label")
        content.append(hint)

        def refresh_actions():
            idle = install_task is None
            for identifier, button in install_buttons.items():
                button.set_sensitive(
                    idle and writable and self.installer is not None
                    and not self.installer.replacement_pending(identifier)
                )
            save.set_sensitive(idle and any(
                switch.get_sensitive() for _, switch, _ in external_rows.values()
            ))

        def render_addon(slot, identifier, option):
            previous = slot.get_first_child()
            if previous is not None:
                slot.remove(previous)
            install_buttons.pop(identifier, None)
            title = option[1] if option else self.translate(f"addon_catalog_{identifier}")
            official = identifier in OFFICIAL_ADDONS
            description = self.translate(f"addon_catalog_{identifier}_description") if official else ""
            missing = option is None or (
                official and option[2] == "addon_missing" and self.installer is not None
                and not self.installer.has_destination(identifier)
            )
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, valign=Gtk.Align.CENTER)
            action_sizes.add_widget(actions)
            if missing:
                title = self.translate(f"addon_catalog_{identifier}")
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
            status = self.add_addon_row(slot, title, description, actions, action, status_text)
            if official:
                if self.installer is not None and self.installer.replacement_pending(identifier):
                    status.set_text(self.translate("addon_install_restart"))
                    status.set_visible(True)
                    button.set_sensitive(False)
                button.connect("clicked", lambda *_: request_install(slot, identifier, title, status))
            if not missing:
                external_rows[identifier] = (title, switch, status)
            return status

        def request_install(slot, identifier, title, status):
            if self.installer is None or install_task is not None or closed.is_set() or not writable:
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
            cancel = Event()
            install_task = cancel
            status.set_text(self.translate("addon_install_in_progress"))
            status.set_visible(True)
            refresh_actions()

            def work():
                error = ""
                try:
                    self.installer.install(identifier, cancel, replacement=replacement)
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

        def close_dialog(*_args):
            closed.set()
            if install_task is not None:
                install_task.set()
            if application and getattr(application, "optional_tools_window", None) is dialog:
                application.optional_tools_window = None
            if self.window is dialog:
                self.window = None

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

        for identifier in dict.fromkeys((*OFFICIAL_ADDONS, *installed)):
            slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            rows.append(slot)
            render_addon(slot, identifier, installed.get(identifier))
        refresh_actions()
        refresh_hint()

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
        content.append(row)
        return status
