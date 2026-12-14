# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import shlex
from os.path import expanduser
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from .choice_widgets import (
    append_choice,
    choice_id,
    constrain_choice,
    select_choice,
    text_choice,
)
from .connection_utils import group_descendant_ids, group_path_labels
from .dialog_window import DialogWindow
from .models import Group, LocalTerminalProfile, Server
from .session_commands import InvalidSshEndpoint, validated_ssh_host
from .stores import ReadOnlyStoreError
from .terminal_appearances import terminal_appearance_name_for_display
from .terminal_config import SPLIT_LAYOUT_CHOICES, normalize_split_layout


class ConnectionDialogsMixin:
    def show_group_dialog(self, group: Group | None = None, parent_group_id: str | None = None) -> None:
        if not self.ensure_writable():
            return
        dialog = DialogWindow(title=self.t("edit_group") if group else self.t("new_group"), transient_for=self, modal=True)
        dialog.set_resizable(False)
        dialog.set_default_size(360, -1)
        self.add_dialog_action_buttons(dialog, self.t("save"))

        entry = Gtk.Entry()
        entry.set_placeholder_text(self.t("name"))
        parent_combo = text_choice()
        append_choice(parent_combo, "", self.t("no_parent_group"))
        excluded_ids = group_descendant_ids(self.store.data.groups, group.id) | {group.id} if group else set()
        for candidate, path_label in group_path_labels(self.store.data.groups):
            if candidate.id not in excluded_ids:
                append_choice(parent_combo, candidate.id, path_label)
        selected_parent_id = group.parent_id if group and group.parent_id not in excluded_ids else parent_group_id or ""
        select_choice(parent_combo, selected_parent_id)
        if group:
            entry.set_text(group.name)

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.attach(Gtk.Label(label=self.t("name"), xalign=0), 0, 0, 1, 1)
        grid.attach(entry, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label=self.t("parent_group"), xalign=0), 0, 1, 1, 1)
        grid.attach(parent_combo, 1, 1, 1, 1)
        entry.set_hexpand(True)
        parent_combo.set_hexpand(True)

        content = dialog.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.append(grid)

        dialog.connect("response", self.on_group_dialog_response, entry, parent_combo, group)
        dialog.present()

    def on_group_dialog_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        entry: Gtk.Entry,
        parent_combo: Gtk.DropDown,
        group: Group | None,
    ) -> None:
        name = entry.get_text().strip()
        parent_id = choice_id(parent_combo) or None
        if response == Gtk.ResponseType.OK and name:
            try:
                if group:
                    self.store.update_group(group.id, name, parent_id)
                else:
                    self.store.add_group(name, parent_id)
            except ReadOnlyStoreError:
                self.toast_label.set_label(self.t("read_only_mode_enabled"))
                dialog.destroy()
                return
            self.refresh_list()
        dialog.destroy()

    def build_form_label(self, label_text: str, required: bool = False) -> Gtk.Widget:
        label = Gtk.Label(label=label_text, xalign=0)
        if not required:
            return label
        container = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        container.append(label)
        marker = Gtk.Label(label="*")
        marker.add_css_class("termia-required-marker")
        container.append(marker)
        return container

    def build_required_hint(self) -> Gtk.Label:
        label = Gtk.Label(label=self.t("required_field"), xalign=0)
        label.add_css_class("termia-required-hint")
        return label

    def build_split_layout_combo(self, selected_layout: str = "none") -> Gtk.DropDown:
        combo = text_choice()
        for layout_id, label_key in SPLIT_LAYOUT_CHOICES:
            append_choice(combo, layout_id, self.t(label_key))
        select_choice(combo, normalize_split_layout(selected_layout))
        return combo

    def show_server_dialog(self, server: Server | None = None) -> None:
        if not self.ensure_writable():
            return
        dialog = DialogWindow(title=self.t("edit_server") if server else self.t("new_server"), transient_for=self, modal=True)
        dialog.set_resizable(False)
        dialog.set_default_size(460, -1)
        self.add_dialog_action_buttons(dialog, self.t("save"))

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.set_margin_top(16)
        grid.set_margin_bottom(16)
        grid.set_margin_start(16)
        grid.set_margin_end(16)

        name_entry = Gtk.Entry()
        host_entry = Gtk.Entry()
        user_entry = Gtk.Entry()
        port_spin = Gtk.SpinButton.new_with_range(1, 65535, 1)
        group_combo = text_choice()
        password_entry = Gtk.PasswordEntry()
        password_entry.set_show_peek_icon(True)
        public_key_entry = Gtk.Entry()
        key_picker = Gtk.Button(icon_name="folder-open-symbolic")
        key_picker.set_tooltip_text(self.t("select_private_ssh_key"))
        key_picker.connect("clicked", lambda *_: self.select_private_ssh_key(dialog, public_key_entry))
        key_field = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        key_field.append(public_key_entry)
        key_field.append(key_picker)
        run_command_entry = Gtk.Entry()
        split_layout_combo = self.build_split_layout_combo(server.split_layout if server else "none")
        favorite_check = Gtk.CheckButton(label=self.t("favorite_server"))
        appearance = self.build_terminal_appearance_choice(server.terminal_appearance_id if server else None)
        for widget in (name_entry, host_entry, user_entry, port_spin, group_combo, password_entry, public_key_entry, run_command_entry, split_layout_combo):
            widget.set_hexpand(True)
            widget.set_size_request(260, -1)
        favorite_check.set_halign(Gtk.Align.START)

        append_choice(group_combo, "", self.t("no_group"))
        for group, path_label in group_path_labels(self.store.data.groups):
            append_choice(group_combo, group.id, path_label)
        select_choice(group_combo, "")

        if server:
            name_entry.set_text(server.name)
            host_entry.set_text(server.host)
            user_entry.set_text(server.user)
            port_spin.set_value(server.port)
            select_choice(group_combo, server.group_id or "")
            password_entry.set_text(server.password)
            public_key_entry.set_text(server.public_key)
            run_command_entry.set_text(server.command_on_start)
            favorite_check.set_active(server.favorite)
        else:
            port_spin.set_value(22)

        rows: list[tuple[str, Gtk.Widget, bool]] = [
            (self.t("name"), name_entry, True),
            (self.t("host"), host_entry, True),
            (self.t("ssh_user"), user_entry, True),
            (self.t("ssh_port"), port_spin, False),
            (self.t("group"), group_combo, False),
            (self.t("credential"), password_entry, False),
            (self.t("public_key"), key_field, False),
            (self.t("run_command_on_start"), run_command_entry, False),
            (self.t("split"), split_layout_combo, False),
            (self.t("terminal_appearance_selector"), appearance, False),
            ("", favorite_check, False),
        ]
        for index, (label_text, widget, required) in enumerate(rows):
            if label_text:
                grid.attach(self.build_form_label(label_text, required), 0, index, 1, 1)
            grid.attach(widget, 1, index, 1, 1)
        grid.attach(self.build_required_hint(), 1, len(rows), 1, 1)
        error = Gtk.Label(xalign=0, wrap=True, visible=False)
        error.add_css_class("termia-connection-error")
        grid.attach(error, 0, len(rows) + 1, 2, 1)

        dialog.get_content_area().append(grid)
        warning = Gtk.Label()
        warning.set_markup(f"<i>{GLib.markup_escape_text(self.t('credential_warning'))}</i>")
        warning.set_wrap(True)
        warning.set_max_width_chars(60)
        warning.set_xalign(0)
        warning.set_margin_start(16)
        warning.set_margin_end(16)
        warning.set_margin_bottom(14)
        warning.add_css_class("warning")
        dialog.get_content_area().append(warning)
        dialog.connect(
            "response",
            self.on_server_dialog_response,
            {
                "error": error,
                "name": name_entry,
                "host": host_entry,
                "user": user_entry,
                "port": port_spin,
                "group": group_combo,
                "password": password_entry,
                "public_key": public_key_entry,
                "command_on_start": run_command_entry,
                "split_layout": split_layout_combo,
                "favorite": favorite_check,
                "terminal_appearance": appearance,
            },
            server,
        )
        dialog.present()

    def build_terminal_appearance_choice(self, appearance_id: str | None) -> Gtk.DropDown:
        choice = text_choice()
        constrain_choice(choice, 16, 28)
        choice.set_hexpand(True)
        title = self.t("terminal_appearance_selector")
        choice.update_property([Gtk.AccessibleProperty.LABEL], [title])
        append_choice(choice, "", self.t("terminal_appearance_default"))
        appearances = getattr(self.store.data, "terminal_appearances", [])
        saved = appearances if isinstance(appearances, list) else []
        for appearance in sorted(saved, key=lambda item: item.name.casefold()):
            append_choice(choice, appearance.id, terminal_appearance_name_for_display(appearance.name, self.t))
        if not select_choice(choice, appearance_id or ""):
            select_choice(choice, "")
        return choice

    def select_private_ssh_key(self, parent: DialogWindow, entry: Gtk.Entry) -> None:
        picker = Gtk.FileDialog(title=self.t("select_private_ssh_key"), modal=True)
        current_path = entry.get_text().strip()
        if current_path:
            picker.set_initial_file(Gio.File.new_for_path(expanduser(current_path)))

        def selected(dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                file = dialog.open_finish(result)
            except GLib.Error:
                return
            if file is None or entry.get_root() is not parent or not parent.get_visible():
                return
            path = file.get_path()
            if path:
                entry.set_text(path)

        picker.open(parent, None, selected)

    def on_server_dialog_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        widgets: dict[str, Any],
        server: Server | None,
    ) -> None:
        name = widgets["name"].get_text().strip()
        host = widgets["host"].get_text().strip()
        user = widgets["user"].get_text().strip()
        port = int(widgets["port"].get_value())
        group_id = choice_id(widgets['group']) or None
        password = widgets["password"].get_text()
        public_key = widgets["public_key"].get_text().strip()
        command_on_start = widgets["command_on_start"].get_text().strip()
        split_layout = choice_id(widgets['split_layout']) or "none"
        favorite = widgets["favorite"].get_active()
        appearance_id = choice_id(widgets["terminal_appearance"]) or None
        appearance_changed = server is not None and server.terminal_appearance_id != appearance_id

        if response == Gtk.ResponseType.OK:
            if not name or not host or not user:
                widgets["error"].set_label(self.t("server_required_fields"))
                widgets["error"].set_visible(True)
                for widget in (widgets["name"], widgets["host"], widgets["user"]):
                    if not widget.get_text().strip():
                        widget.grab_focus()
                        break
                return
            try:
                validated_ssh_host(host, user, port)
                if server:
                    self.store.update_server(
                        server.id,
                        name,
                        host,
                        user,
                        port,
                        group_id,
                        favorite,
                        password,
                        public_key,
                        split_layout,
                        command_on_start,
                        terminal_appearance_id=appearance_id,
                    )
                else:
                    self.store.add_server(
                        name,
                        host,
                        user,
                        port,
                        group_id,
                        favorite,
                        password,
                        public_key,
                        split_layout,
                        command_on_start,
                        terminal_appearance_id=appearance_id,
                    )
            except InvalidSshEndpoint:
                widgets["error"].set_label(self.t("ssh_invalid_endpoint"))
                widgets["error"].set_visible(True)
                return
            except ReadOnlyStoreError:
                self.toast_label.set_label(self.t("read_only_mode_enabled"))
                dialog.destroy()
                return
            self.refresh_list()
            if appearance_changed:
                self.refresh_pane_appearances(server_id=server.id)
        dialog.destroy()

    def show_local_terminal_dialog(self, profile: LocalTerminalProfile | None = None) -> None:
        if not self.ensure_writable():
            return
        dialog = DialogWindow(
            title=self.t("edit_local_terminal") if profile else self.t("new_local_terminal"),
            transient_for=self,
            modal=True,
        )
        dialog.set_resizable(False)
        dialog.set_default_size(520, -1)
        self.add_dialog_action_buttons(dialog, self.t("save"))

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.set_margin_top(16)
        grid.set_margin_bottom(16)
        grid.set_margin_start(16)
        grid.set_margin_end(16)

        name_entry = Gtk.Entry()
        working_directory_entry = Gtk.Entry()
        shell_entry = Gtk.Entry()
        arguments_entry = Gtk.Entry()
        run_command_entry = Gtk.Entry()
        tab_title_entry = Gtk.Entry()
        password_entry = Gtk.PasswordEntry()
        password_entry.set_show_peek_icon(True)
        split_layout_combo = self.build_split_layout_combo(profile.split_layout if profile else "none")
        appearance = self.build_terminal_appearance_choice(profile.terminal_appearance_id if profile else None)

        name_entry.set_placeholder_text(self.t("name"))
        working_directory_entry.set_placeholder_text(str(Path.home()))
        shell_entry.set_placeholder_text(self.default_local_terminal_shell())
        arguments_entry.set_placeholder_text("-l")
        run_command_entry.set_placeholder_text("top")
        tab_title_entry.set_placeholder_text(self.t("title_shown_in_tab"))

        if profile is not None:
            name_entry.set_text(profile.name)
            working_directory_entry.set_text(profile.working_directory)
            shell_entry.set_text(profile.shell)
            arguments_entry.set_text(profile.arguments)
            run_command_entry.set_text(profile.command_on_start)
            tab_title_entry.set_text(profile.tab_title)
            password_entry.set_text(profile.password)
        else:
            working_directory_entry.set_text(str(Path.home()))
            shell_entry.set_text(self.default_local_terminal_shell())

        for widget in (
            name_entry,
            working_directory_entry,
            shell_entry,
            arguments_entry,
            run_command_entry,
            tab_title_entry,
            password_entry,
            split_layout_combo,
        ):
            widget.set_hexpand(True)
            widget.set_size_request(280, -1)

        rows: list[tuple[str, Gtk.Widget, bool]] = [
            (self.t("name"), name_entry, True),
            (self.t("working_directory"), working_directory_entry, False),
            (self.t("shell"), shell_entry, True),
            (self.t("arguments"), arguments_entry, False),
            (self.t("run_command_on_start"), run_command_entry, False),
            (self.t("title_shown_in_tab"), tab_title_entry, False),
            (self.t("split"), split_layout_combo, False),
            (self.t("credential"), password_entry, False),
            (self.t("terminal_appearance_selector"), appearance, False),
        ]
        for index, (label_text, widget, required) in enumerate(rows):
            grid.attach(self.build_form_label(label_text, required), 0, index, 1, 1)
            grid.attach(widget, 1, index, 1, 1)
        grid.attach(self.build_required_hint(), 1, len(rows), 1, 1)

        dialog.get_content_area().append(grid)
        warning = Gtk.Label()
        warning.set_markup(f"<i>{GLib.markup_escape_text(self.t('credential_warning'))}</i>")
        warning.set_wrap(True)
        warning.set_max_width_chars(60)
        warning.set_xalign(0)
        warning.set_margin_start(16)
        warning.set_margin_end(16)
        warning.set_margin_bottom(14)
        warning.add_css_class("warning")
        dialog.get_content_area().append(warning)
        dialog.connect(
            "response",
            self.on_local_terminal_dialog_response,
            {
                "name": name_entry,
                "working_directory": working_directory_entry,
                "shell": shell_entry,
                "arguments": arguments_entry,
                "command_on_start": run_command_entry,
                "tab_title": tab_title_entry,
                "password": password_entry,
                "split_layout": split_layout_combo,
                "terminal_appearance": appearance,
            },
            profile,
        )
        dialog.present()

    def on_local_terminal_dialog_response(
        self,
        dialog: DialogWindow,
        response: Gtk.ResponseType,
        widgets: dict[str, Any],
        profile: LocalTerminalProfile | None,
    ) -> None:
        name = widgets["name"].get_text().strip()
        working_directory = widgets["working_directory"].get_text().strip()
        shell = widgets["shell"].get_text().strip()
        arguments = widgets["arguments"].get_text().strip()
        command_on_start = widgets["command_on_start"].get_text().strip()
        tab_title = widgets["tab_title"].get_text().strip()
        split_layout = choice_id(widgets['split_layout']) or "none"
        password = widgets["password"].get_text()
        appearance_id = choice_id(widgets["terminal_appearance"]) or None
        appearance_changed = profile is not None and profile.terminal_appearance_id != appearance_id

        if response == Gtk.ResponseType.OK:
            if not name or not shell:
                self.toast_label.set_warning(self.t("local_terminal_required_fields"))
                for widget in (widgets["name"], widgets["shell"]):
                    if not widget.get_text().strip():
                        widget.grab_focus()
                        break
                return
            try:
                if arguments:
                    shlex.split(arguments)
            except ValueError as exc:
                self.toast_label.set_error(self.t("local_terminal_invalid_arguments").format(error=exc))
                widgets["arguments"].grab_focus()
                return
            try:
                if profile:
                    self.store.update_local_terminal(
                        profile.id,
                        name,
                        working_directory,
                        shell,
                        arguments,
                        command_on_start,
                        tab_title,
                        split_layout,
                        password=password,
                        terminal_appearance_id=appearance_id,
                    )
                else:
                    self.store.add_local_terminal(
                        name,
                        working_directory,
                        shell,
                        arguments,
                        command_on_start,
                        tab_title,
                        split_layout,
                        password=password,
                        terminal_appearance_id=appearance_id,
                    )
            except ReadOnlyStoreError:
                self.toast_label.set_label(self.t("read_only_mode_enabled"))
                dialog.destroy()
                return
            self.refresh_list()
            if appearance_changed:
                self.refresh_pane_appearances(local_profile_id=profile.id)
            self.toast_label.set_label(self.t("local_terminal_settings_saved"))
        dialog.destroy()
