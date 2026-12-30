# SPDX-License-Identifier: GPL-3.0-or-later
"""Native controls for local SSH tunnels."""
from __future__ import annotations

from gi.repository import Gdk, GLib, Gtk, Pango

from .connection_utils import find_server
from .split_connection_search import build_split_connection_choices
from .ssh_tunnels import SshTunnels, TunnelError


class SshTunnelWindow:
    def __init__(self, application, servers, available, translate, *, group_labels=None):
        self.application = application
        self.servers = servers
        self.available = available
        self.translate = translate
        self.group_labels = group_labels or dict
        self.service = SshTunnels()
        self.service.changed = self.refresh_tunnels
        self.window: Gtk.Window | None = None

    def show(self, server_id: str | None = None) -> None:
        if not self.available():
            return
        if self.window is None:
            self.build_window()
        if server_id is not None:
            self.connection_search.set_text("")
        self.refresh_connections(server_id or self.selected_server_id())
        self.window.unminimize()
        self.window.present()
        if server_id is None:
            self.connection_search.grab_focus()
        elif (selected := self.connection_list.get_selected_row()) is not None:
            selected.grab_focus()

    def selected_server_id(self) -> str | None:
        row = self.connection_list.get_selected_row()
        return row._termia_server_id if row is not None else None

    def refresh_connections(self, server_id: str | None = None) -> None:
        # Match the saved-connection picker used for adding a split, including
        # its endpoint labels, but show SSH connections only. Keep the existing
        # tunnel rule that ambiguous matches require an explicit choice.
        selected_id = server_id or self.selected_server_id()
        query = self.connection_search.get_text().casefold().split()
        servers = list(self.servers())
        group_labels = self.group_labels()
        by_id = {server.id: server for server in servers}
        matches = []
        for choice in build_split_connection_choices(servers, []):
            identifier = choice.connection_id.removeprefix("server:")
            group = group_labels.get(by_id[identifier].group_id, "")
            detail = f"{choice.detail} · {group}" if group else choice.detail
            if all(word in f"{choice.search_text} {detail.casefold()}" for word in query):
                matches.append((identifier, choice.name, detail))
        while (row := self.connection_list.get_row_at_index(0)) is not None:
            self.connection_list.remove(row)

        preferred = None
        for identifier, name, detail in matches:
            row = Gtk.ListBoxRow()
            row._termia_server_id = identifier
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            for edge in ("top", "bottom", "start", "end"):
                getattr(box, f"set_margin_{edge}")(6 if edge in ("top", "bottom") else 8)
            title = Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            subtitle = Gtk.Label(label=detail, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            subtitle.add_css_class("dim-label")
            box.append(title)
            box.append(subtitle)
            row.set_tooltip_text(f"{name}\n{detail}")
            row.set_child(box)
            self.connection_list.append(row)
            if identifier == selected_id:
                preferred = row

        if preferred is not None:
            self.connection_list.select_row(preferred)
        elif len(matches) == 1:
            self.connection_list.select_row(self.connection_list.get_row_at_index(0))
        else:
            self.connection_list.unselect_all()
        self.update_start_button()
        if (row := self.connection_list.get_selected_row()) is not None:
            GLib.idle_add(self.reveal_selected_row, row)

    def reveal_selected_row(self, row: Gtk.ListBoxRow) -> bool:
        if self.window is not None and row == self.connection_list.get_selected_row():
            valid, bounds = row.compute_bounds(self.connection_list)
            if valid:
                self.connection_scroll.get_vadjustment().clamp_page(
                    bounds.get_y(), bounds.get_y() + bounds.get_height(),
                )
        return GLib.SOURCE_REMOVE

    def on_search_key_pressed(self, _controller, keyval, _keycode, _state) -> bool:
        if keyval not in {Gdk.KEY_Up, Gdk.KEY_Down}:
            return False
        selected = self.connection_list.get_selected_row()
        index = 0 if selected is None else selected.get_index() + (-1 if keyval == Gdk.KEY_Up else 1)
        if index >= 0 and (row := self.connection_list.get_row_at_index(index)) is not None:
            self.connection_list.select_row(row)
            row.grab_focus()
        return True

    def focus_selected_connection(self, _entry) -> None:
        if (row := self.connection_list.get_selected_row()) is not None:
            row.grab_focus()

    def build_window(self) -> None:
        window = Gtk.Window(
            application=self.application, title=self.translate("ssh_tunnels"),
            hide_on_close=True, default_width=620, default_height=520,
        )
        self.window = window
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        content.add_css_class("termia-dialog-content")
        for edge in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{edge}")(16)
        window.set_child(content)

        form = Gtk.Grid(column_spacing=12, row_spacing=8)
        content.append(form)
        self.connection_search = Gtk.SearchEntry(
            placeholder_text=self.translate("search_connections"), hexpand=True,
        )
        self.connection_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.connection_list.add_css_class("boxed-list")
        empty_results = Gtk.Label(
            label=self.translate("no_matching_connections"), wrap=True,
            margin_top=12, margin_bottom=12, margin_start=8, margin_end=8,
        )
        empty_results.add_css_class("dim-label")
        self.connection_list.set_placeholder(empty_results)
        self.connection_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            min_content_height=164, hexpand=True, overlay_scrolling=False,
        )
        self.connection_scroll.set_child(self.connection_list)
        connection_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        connection_fields.append(self.connection_search)
        connection_fields.append(self.connection_scroll)
        self.local_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.local_port.set_value(8080)
        self.destination_host = Gtk.Entry(placeholder_text="127.0.0.1")
        self.destination_host.set_text("127.0.0.1")
        self.destination_host.set_max_length(255)
        self.destination_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.destination_port.set_value(80)
        for index, (key, control) in enumerate((
            ("connection", connection_fields),
            ("tunnel_local_port", self.local_port),
            ("tunnel_destination_host", self.destination_host),
            ("tunnel_destination_port", self.destination_port),
        )):
            label = Gtk.Label(label=self.translate(key), xalign=0, wrap=True)
            label.set_mnemonic_widget(self.connection_search if control is connection_fields else control)
            if control is connection_fields:
                label.set_valign(Gtk.Align.START)
            form.attach(label, 0, index, 1, 1)
            form.attach(control, 1, index, 1, 1)

        hint = Gtk.Label(label=self.translate("tunnel_destination_hint"), xalign=0, wrap=True)
        hint.add_css_class("dim-label")
        content.append(hint)
        self.start_button = Gtk.Button(label=self.translate("tunnel_start"), halign=Gtk.Align.END)
        self.start_button.add_css_class("suggested-action")
        self.start_button.connect("clicked", self.start_tunnel)
        self.connection_search.connect("changed", lambda _entry: self.refresh_connections())
        self.connection_search.connect("activate", self.focus_selected_connection)
        search_keys = Gtk.EventControllerKey()
        search_keys.connect("key-pressed", self.on_search_key_pressed)
        self.connection_search.add_controller(search_keys)
        self.connection_list.connect("row-selected", self.update_start_button)
        self.destination_host.connect("changed", self.update_start_button)
        content.append(self.start_button)
        self.form_error = Gtk.Label(xalign=0, wrap=True, visible=False)
        self.form_error.add_css_class("error")
        content.append(self.form_error)

        self.tunnel_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.tunnel_list.add_css_class("boxed-list")
        empty = Gtk.Label(label=self.translate("tunnel_empty"), wrap=True, margin_top=12, margin_bottom=12)
        self.tunnel_list.set_placeholder(empty)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scroller.set_min_content_height(90)
        scroller.set_child(self.tunnel_list)
        content.append(scroller)
        self.refresh_tunnels()

    def update_start_button(self, *_args) -> None:
        self.start_button.set_sensitive(
            self.available() and bool(self.selected_server_id())
            and bool(self.destination_host.get_text().strip())
        )

    def start_tunnel(self, _button: Gtk.Button) -> None:
        if not self.available():
            return
        server_id = self.selected_server_id()
        server = find_server(self.servers(), server_id) if server_id else None
        if server is None:
            self.show()
            return
        self.local_port.update()
        self.destination_port.update()
        self.form_error.set_visible(False)
        try:
            self.service.start(
                server, self.local_port.get_value_as_int(), self.destination_host.get_text(),
                self.destination_port.get_value_as_int(),
            )
        except TunnelError as exc:
            self.form_error.set_text(self.translate(str(exc)))
            self.form_error.set_visible(True)

    def refresh_tunnels(self) -> None:
        if self.window is None:
            return
        while (row := self.tunnel_list.get_row_at_index(0)) is not None:
            self.tunnel_list.remove(row)
        for tunnel in self.service.tunnels:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            for edge in ("top", "bottom", "start", "end"):
                getattr(row, f"set_margin_{edge}")(10)
            summary = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
            route = f"127.0.0.1:{tunnel.local_port} → {tunnel.destination}"
            summary.append(Gtk.Label(label=tunnel.connection_name, xalign=0, wrap=True, selectable=True))
            summary.append(Gtk.Label(label=route, xalign=0, wrap=True, selectable=True))
            status = self.translate(tunnel.status)
            if tunnel.status == "tunnel_failed" and tunnel.detail:
                detail = tunnel.detail.decode("utf-8", errors="replace").strip()
                status = f"{status}\n{detail}"
            label = Gtk.Label(label=status, xalign=0, wrap=True, selectable=True)
            label.add_css_class("dim-label")
            summary.append(label)
            row.append(summary)
            if tunnel.process is None:
                title = self.translate("tunnel_remove")
                action = self.service.remove
            else:
                title = self.translate("tunnel_stop")
                action = self.service.stop
            button = Gtk.Button(label=title, valign=Gtk.Align.CENTER)
            button.set_sensitive(tunnel.status != "tunnel_stopping")
            button.connect("clicked", lambda _button, item=tunnel, callback=action: callback(item))
            row.append(button)
            self.tunnel_list.append(row)

    def shutdown(self) -> None:
        self.service.shutdown()
        if self.window is not None:
            window, self.window = self.window, None
            window.destroy()
