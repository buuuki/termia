# SPDX-License-Identifier: GPL-3.0-or-later
"""Review categories before applying a connections import."""
from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .connection_import import ConnectionImport
from .dialog_actions import add_dialog_action_button, configure_dialog_content
from .dialog_window import DialogWindow


def present_import_dialog(
    parent: Gtk.Window, translate: Callable[[str], str], review: ConnectionImport,
    apply: Callable[[], None],
) -> None:
    dialog = DialogWindow(
        title=translate("import_config"), transient_for=parent, modal=True, destroy_with_parent=True,
    )
    dialog.set_default_size(490, 520)
    scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
    dialog.get_content_area().append(scroll)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    configure_dialog_content(content, spacing=10)
    scroll.set_child(content)
    cancel = add_dialog_action_button(dialog, translate("cancel"), Gtk.ResponseType.CANCEL)
    confirm = add_dialog_action_button(dialog, translate("import_config"), Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.CANCEL)

    def message(text):
        label = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=55)
        content.append(label)
        return label

    def label_for(key):
        return translate(key if key in {"local_terminals", "workspaces"} else "import_" + key)

    message(translate("import_choose"))
    checks = {}
    field_labels = {
        "servers": "connections",
        "groups": "import_groups",
        "snippets": "snippet_keybindings",
        "snippet_categories": "import_categories",
        "terminal_appearances": "import_appearances",
    }
    for key, counts in review.counts.items():
        label = " · ".join(
            f"{translate(field_labels.get(field, field))} ({count})" for field, count in counts.items()
        )
        check = Gtk.CheckButton(label=label)
        content.append(check)
        checks[key] = check
    if review.unavailable:
        message(translate("import_missing_profiles"))

    content.append(Gtk.Separator())
    keep = Gtk.CheckButton(label=translate("import_keep"), active=True)
    overwrite = Gtk.CheckButton(label=translate("import_replace"))
    overwrite.set_group(keep)
    content.append(keep)
    content.append(overwrite)
    detail = message("")
    warning = message("")
    warning.add_css_class("warning")
    updating = False

    def refresh(*_args):
        nonlocal updating
        review.keep_both = keep.get_active()
        locks = review.dependencies()
        reasons = []
        updating = True
        try:
            for key, check in checks.items():
                check.set_active(key in review.selected or key in locks)
                check.set_sensitive(key not in locks and key not in review.unavailable)
                reason = ""
                if key in review.unavailable:
                    reason = translate("import_missing_profiles")
                elif key in locks:
                    labels = ", ".join(label_for(source) for source in sorted(locks[key]))
                    reason = translate("import_required").format(category=label_for(key), sources=labels)
                    reasons.append(reason)
                check.update_property([Gtk.AccessibleProperty.DESCRIPTION], [reason])
        finally:
            updating = False
        detail.set_label("\n".join(reasons))
        detail.set_visible(bool(reasons))
        problem = review.problem()
        notice = ""
        if review.selected and problem:
            notice = translate(problem)
        elif review.selected and not review.keep_both:
            notice = translate("import_replace_warning")
        warning.set_label(notice)
        warning.set_visible(bool(notice))
        confirm.set_sensitive(problem is None)

    def toggled(button, key):
        if updating:
            return
        if button.get_active():
            review.selected.add(key)
        else:
            review.selected.discard(key)
        refresh()

    def respond(window, response):
        accepted = response == Gtk.ResponseType.OK and confirm.get_sensitive()
        confirm.set_sensitive(False)
        window.destroy()
        if accepted:
            apply()

    for key, check in checks.items():
        check.connect("toggled", toggled, key)
    keep.connect("toggled", refresh)
    dialog.connect("response", respond)
    refresh()
    dialog.present()
    cancel.grab_focus()
