# SPDX-License-Identifier: GPL-3.0-or-later
"""Native category selection and replacement preview for JSON transfers."""
from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .config_io import CONNECTION_STORAGE_ENCRYPTED, CONNECTION_STORAGE_OBFUSCATED
from .connection_import import ConnectionImport
from .dialog_actions import add_dialog_action_button, configure_dialog_content
from .dialog_window import DialogWindow

LABELS = {
    "connections": "transfer_connections",
    "local_terminals": "local_terminals",
    "workspaces": "workspaces",
    "snippets": "snippet_keybindings",
    "appearances": "import_appearances",
    "settings": "transfer_settings",
    "notes": "transfer_notes",
}


def present_sections_dialog(
    parent: Gtk.Window, translate: Callable[[str], str], storage_mode: str,
    apply: Callable[[set[str]], None], *, review: ConnectionImport | None = None,
    notes_installed: bool = False,
) -> None:
    action = translate("import_config" if review else "export_config")
    dialog = DialogWindow(title=action, transient_for=parent, modal=True, destroy_with_parent=True)
    dialog.set_default_size(490, 530)
    scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
    dialog.get_content_area().append(scroll)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    configure_dialog_content(content, spacing=10)
    scroll.set_child(content)
    cancel = add_dialog_action_button(dialog, translate("cancel"), Gtk.ResponseType.CANCEL)
    confirm = add_dialog_action_button(dialog, action, Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.CANCEL)

    def message(text: str, *, warning: bool = False) -> Gtk.Label:
        label = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=55)
        if warning:
            label.add_css_class("warning")
        content.append(label)
        return label

    message(translate("import_replace_warning" if review else "export_select"))
    checks = {}
    for category, key in LABELS.items():
        if review and category not in review.available:
            continue
        if not review and category == "notes" and not notes_installed:
            continue
        title = translate(key)
        if review:
            labels = {"groups": "import_groups", "servers": "connections",
                      "snippets": "snippet_keybindings", "snippet_categories": "import_categories",
                      "notes": "notes_title", "note_categories": "import_categories"}
            counts = []
            for field in review.available[category]:
                before, after = review.counts[field]
                label = translate(labels[field]) + " " if field in labels else ""
                counts.append(f"{label}{before} → {after}")
            if counts:
                title += "   (" + ", ".join(counts) + ")"
        check = Gtk.CheckButton(label=title, active=review is not None)
        checks[category] = check
        content.append(check)

    content.append(Gtk.Separator())
    if not review:
        message(translate("export_encrypted" if storage_mode == CONNECTION_STORAGE_ENCRYPTED
                          else "export_unprotected"), warning=storage_mode != CONNECTION_STORAGE_ENCRYPTED)
    elif storage_mode == CONNECTION_STORAGE_ENCRYPTED:
        message(translate("import_encrypted_notice"))
    elif storage_mode == CONNECTION_STORAGE_OBFUSCATED:
        message(translate("import_obfuscated_warning"), warning=True)
    else:
        message(translate("import_plain_warning"), warning=True)
    notice = message("", warning=True)

    def selected() -> set[str]:
        return {key for key, check in checks.items() if check.get_active()}

    def refresh(*_args):
        choices = selected()
        warnings = []
        confirm.set_sensitive(False)
        if review:
            try:
                review.select(choices)
            except (ValueError, TypeError, RecursionError):
                notice.set_label(translate("import_invalid_file"))
                return
            if review.orphan_notes:
                warnings.append("import_orphan_notes")
            if review.imports_notes and not notes_installed:
                warnings.append("import_notes_without_editor")
            elif notes_installed and (review.imports_notes or review.orphan_notes):
                warnings.append("import_notes_close_editor")
            if review.missing_profiles:
                warnings.append("import_missing_profiles")
            if review.missing_appearance:
                warnings.append("import_missing_appearance")
            if review.problem:
                warnings.append(review.problem)
        elif "connections" not in choices:
            if "snippets" in choices:
                warnings.append("export_snippet_target")
            if "notes" in choices:
                warnings.append("export_notes_target")
        notice.set_label("\n".join(translate(key) for key in warnings))
        confirm.set_sensitive(bool(choices) and not (review and review.problem))

    def respond(window, response):
        accepted = response == Gtk.ResponseType.OK and confirm.get_sensitive()
        choices = selected()
        confirm.set_sensitive(False)
        window.destroy()
        if accepted:
            apply(choices)

    for check in checks.values():
        check.connect("toggled", refresh)
    refresh()
    dialog.connect("response", respond)
    dialog.present()
    cancel.grab_focus()
