#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Native paste and export UI captures; always run in private Xvfb with synthetic profile."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=30)


def child(out, profile, kind, repo):
    for name in ("config", "state", "data", "cache", "home"):
        (profile / name).mkdir()
    os.environ.update(
        TERMIA_CONFIG_DIR=str(profile / "config"),
        TERMIA_STATE_DIR=str(profile / "state"),
        XDG_CONFIG_HOME=str(profile / "config"),
        XDG_STATE_HOME=str(profile / "state"),
        XDG_DATA_HOME=str(profile / "data"),
        XDG_CACHE_HOME=str(profile / "cache"),
        HOME=str(profile / "home"),
        LANG="C.UTF-8",
        GTK_USE_PORTAL="0",
        GIO_USE_VFS="local",
        GDK_BACKEND="x11",
        GDK_SCALE="2",
        GSK_RENDERER="cairo",
        XCURSOR_THEME="Adwaita",
        XCURSOR_SIZE="32",
        TERMIA_PLUGINS_DIR=str(profile / "plugins"),
    )
    if kind == "paste":
        os.environ["TERMIA_DISABLE_PLUGINS"] = "1"
    else:
        os.environ.pop("TERMIA_DISABLE_PLUGINS", None)
        shutil.copytree(
            repo.parent / "termia-plugins" / "notes",
            profile / "plugins" / "notes",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git", ".venv"),
        )
    (profile / "config/settings.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "app": {
                    "theme": "dark",
                    "language": "en",
                    "show_sidebar_on_startup": False,
                    "open_local_terminal_on_startup": False,
                    "show_session_status_bar": False,
                    "restore_sessions_on_startup": False,
                    "confirm_multiline_paste": True,
                },
                "terminal": {
                    "prompt_enabled": True,
                    "prompt_template": "$ ",
                    "prompt_color": "#8ae234",
                },
            }
        )
    )
    (profile / "home" / "README.md").write_text("Demo project\n")
    sys.path.insert(0, str(repo / "src"))
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GLib, Gtk

    from termia.app import TermiaApp, TermiaWindow
    from termia.dialog_window import DialogWindow
    from termia.models import LocalTerminalProfile

    def descendants(widget):
        yield widget
        c = widget.get_first_child()
        while c is not None:
            yield from descendants(c)
            c = c.get_next_sibling()

    class CaptureApp(TermiaApp):
        def do_activate(self):
            self.win = TermiaWindow(self)
            self.win.set_default_size(560, 330)
            self.win.present()
            GLib.timeout_add(800, self.prepare)

        def prepare(self):
            self.dev = self.win.open_local_terminal_profile(
                LocalTerminalProfile(
                    id="development",
                    name="Development",
                    tab_title="Development",
                    working_directory=str(profile / "home"),
                    shell="/bin/bash",
                    arguments="--noprofile --norc",
                )
            )
            GLib.timeout_add(1000, self.open_dialog)
            return False

        def open_dialog(self):
            if kind == "paste":
                self.win.set_active_session(self.dev.id)
                self.dev.terminal.get_clipboard().set(
                    "pwd\nls -l\necho 'Check complete'"
                )
                self.dev.terminal.grab_focus()
                self.dev.terminal.emit("paste-clipboard")
            else:
                print(f"Native Notes installed={self.win.notes_installed}", flush=True)
                self.win.on_export_config()
            GLib.timeout_add(650, self.capture)
            return False

        def capture(self):
            candidates = [
                w
                for w in Gtk.Window.list_toplevels()
                if isinstance(w, DialogWindow) and w.get_visible()
            ]
            if len(candidates) != 1:
                print(
                    "Expected native dialog; actual",
                    [
                        (w.get_title(), w.get_visible())
                        for w in Gtk.Window.list_toplevels()
                    ],
                    flush=True,
                )
                self.quit()
                return False
            self.dialog = candidates[0]
            print("Native dialog:", self.dialog.get_title(), flush=True)
            if kind == "paste":
                self.dialog.set_default_size(560, 330)
                textviews = [
                    w for w in descendants(self.dialog) if isinstance(w, Gtk.TextView)
                ]
                assert len(textviews) == 1
                textview = textviews[0]
                buffer = textview.get_buffer()
                print(
                    "Native editable preview lines:",
                    buffer.get_line_count(),
                    flush=True,
                )
                # Show that the footer tracks edits live, using a harmless fourth line.
                buffer.insert(buffer.get_end_iter(), "\necho 'Done'")
                textview.grab_focus()
                buffer.place_cursor(buffer.get_end_iter())
                print("After live edit, lines:", buffer.get_line_count(), flush=True)
            else:
                boxes = [
                    w
                    for w in descendants(self.dialog)
                    if isinstance(w, Gtk.CheckButton)
                ]
                for b in boxes:
                    print("Category:", b.get_label(), flush=True)
                    if b.get_label() in {
                        "Connections and groups",
                        "Application and terminal preferences",
                        "Notes and categories",
                    }:
                        b.set_active(True)
                print(
                    "Active categories:",
                    [b.get_label() for b in boxes if b.get_active()],
                    flush=True,
                )
                # Keep exact native height necessary to show every row and warning.
                self.dialog.set_default_size(490, 475)
            GLib.timeout_add(400, self.save)
            return False

        def save(self):
            xid = self.dialog.get_surface().get_xid()
            run("xdotool", "windowmove", str(xid), "0", "0")
            run("xdotool", "mousemove", "1350", "1090")
            print(run("xdotool", "getwindowgeometry", str(xid)).stdout, flush=True)
            if kind == "export":
                full = out / "export-full.png"
                run("import", "-window", str(xid), str(full))
                run(
                    "convert",
                    str(full),
                    "-crop",
                    "980x590+0+0",
                    "+repage",
                    str(out / "export.png"),
                )
            else:
                run("import", "-window", str(xid), str(out / (kind + ".png")))
            self.dialog.response(Gtk.ResponseType.CANCEL)
            self.data = {"captured": True}
            self.win.close()
            return False

    app = CaptureApp()
    app.data = {}
    app.run([])
    if not app.data.get("captured"):
        raise RuntimeError("Capture failed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("kind", choices=("paste", "export"))
    parser.add_argument(
        "--repo",
        type=Path,
        default=REPO,
        help="Checkout root (when running outside scripts/)",
    )
    parser.add_argument("--private-render", action="store_true")
    parser.add_argument("--profile", type=Path)
    a = parser.parse_args()
    repo = a.repo.resolve()
    if a.private_render:
        if (
            not a.profile
            or os.environ.get("TERMIA_PRIVATE_CAPTURE") != str(a.profile)
            or not os.environ.get("DISPLAY")
            or os.environ["DISPLAY"] == os.environ.get("TERMIA_ORIGINAL_DISPLAY")
        ):
            parser.error("Use normal private Xvfb launcher")
        run("xsetroot", "-solid", "#181818")
        child(a.out, a.profile, a.kind, repo)
        return
    a.out.mkdir(exist_ok=True, parents=True)
    if (a.out / (a.kind + ".png")).exists():
        parser.error("Output already exists")
    with tempfile.TemporaryDirectory(prefix="termia-illustration-") as p:
        subprocess.run(
            [
                "xvfb-run",
                "-a",
                "-s",
                "-screen 0 1360x1100x24",
                sys.executable,
                str(Path(__file__).resolve()),
                str(a.out.resolve()),
                a.kind,
                "--repo",
                str(repo),
                "--private-render",
                "--profile",
                p,
            ],
            cwd=repo,
            check=True,
            timeout=40,
            env={
                **os.environ,
                "TERMIA_PRIVATE_CAPTURE": p,
                "TERMIA_ORIGINAL_DISPLAY": os.environ.get("DISPLAY", ""),
            },
        )


if __name__ == "__main__":
    main()
