#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Private native Termia screenshots; no user profile, no install or app changes."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def run(*a):
    return subprocess.run(a, check=True, text=True, capture_output=True, timeout=30)


def child(mode, out, root):
    for name in ("config", "state", "data", "cache", "home", "plugins"):
        (root / name).mkdir()
    os.environ.update(
        TERMIA_CONFIG_DIR=str(root / "config"),
        TERMIA_STATE_DIR=str(root / "state"),
        XDG_CONFIG_HOME=str(root / "config"),
        XDG_STATE_HOME=str(root / "state"),
        XDG_DATA_HOME=str(root / "data"),
        XDG_CACHE_HOME=str(root / "cache"),
        TERMIA_PLUGINS_DIR=str(root / "plugins"),
        TERMIA_DISABLE_PLUGINS="0" if mode == "addons" else "1",
        HOME=str(root / "home"),
        LANG="C.UTF-8",
        GTK_USE_PORTAL="0",
        GIO_USE_VFS="local",
        GDK_BACKEND="x11",
        GDK_SCALE="2",
        GSK_RENDERER="cairo",
        XCURSOR_THEME="Adwaita",
        XCURSOR_SIZE="32",
    )
    if mode == "addons":
        for path in (REPO.parent / "termia-plugins").iterdir():
            if (path / "plugin.json").is_file():
                shutil.copytree(
                    path,
                    root / "plugins" / path.name,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
    (root / "config/settings.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "app": {
                    "theme": "dark",
                    "language": "en",
                    "show_sidebar_on_startup": False,
                    "open_local_terminal_on_startup": False,
                    "show_session_status_bar": True,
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
    (root / "home/app.py").write_text("# Demo file\n")
    (root / "home/README.md").write_text("Demo project\n")
    (root / "home/demo.log").write_text(
        "INFO  Service started\nINFO  Ready\nINFO  Health check OK\n"
    )
    sys.path.insert(0, str(REPO / "src"))
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GLib, Gtk

    from termia.app import TermiaApp, TermiaWindow
    from termia.choice_widgets import choice_id, select_choice
    from termia.models import TerminalAppearance

    def walk(widget):
        yield widget
        c = widget.get_first_child()
        while c is not None:
            yield from walk(c)
            c = c.get_next_sibling()

    def find(widget, predicate):
        return next((w for w in walk(widget) if predicate(w)), None)

    def geometry(window):
        xid = window.get_surface().get_xid()
        values = dict(
            line.split("=", 1)
            for line in run(
                "xdotool", "getwindowgeometry", "--shell", str(xid)
            ).stdout.splitlines()
            if "=" in line
        )
        return xid, *[int(values[key]) for key in ("X", "Y", "WIDTH", "HEIGHT")]

    def click(widget):
        if widget is None or not widget.get_mapped():
            raise RuntimeError(f"No visible widget: {widget}")
        native = widget.get_native()
        ok, bounds = widget.compute_bounds(native)
        if not ok:
            raise RuntimeError("Unable to map widget geometry")
        xid = native.get_surface().get_xid()
        scale = native.get_scale_factor()
        # GTK client-side shadows on normal toplevel windows occupy 5 logical pixels.
        offset = 5 if isinstance(native, Gtk.Window) else 0
        run(
            "xdotool",
            "mousemove",
            "--window",
            str(xid),
            str(round((bounds.get_x() + bounds.get_width() / 2 + offset) * scale)),
            str(round((bounds.get_y() + bounds.get_height() / 2 + offset) * scale)),
        )
        run("xdotool", "click", "1")

    def snapshot(window, filename, region=None, margin=0, bottom_margin=None):
        xid, x, y, _, _ = geometry(window)
        run("xdotool", "mousemove", "1650", "1360")
        if region is None:
            run("import", "-window", str(xid), str(out / filename))
        else:
            valid, bounds = region.compute_bounds(window)
            if not valid:
                raise RuntimeError("Unable to map crop region")
            scale = window.get_scale_factor()
            px = round(x + (bounds.get_x() + 5) * scale) - margin
            py = round(y + (bounds.get_y() + 5) * scale) - margin
            rw = round(bounds.get_width() * scale) + 2 * margin
            rh = (
                round(bounds.get_height() * scale)
                + margin
                + (margin if bottom_margin is None else bottom_margin)
            )
            run(
                "import",
                "-window",
                "root",
                "-crop",
                f"{rw}x{rh}+{px}+{py}",
                str(out / filename),
            )
        print("Saved", out / filename, flush=True)

    def shell(win, name):
        return win.store.add_local_terminal(
            name, str(root / "home"), "/bin/bash", "--noprofile --norc", "", name
        )

    class DemoApp(TermiaApp):
        def do_activate(self):
            Gtk.Settings.get_default().set_property("gtk-cursor-theme-name", "Adwaita")
            Gtk.Settings.get_default().set_property("gtk-cursor-theme-size", 32)
            self.win = TermiaWindow(self)
            self.win.set_cursor_from_name("default")
            self.win.set_default_size(560, 330)
            self.win.present()
            GLib.timeout_add(800, self.setup)

        def setup(self):
            self.dev = self.win.open_local_terminal_profile(
                shell(self.win, "Development")
            )
            term = self.win.split_terminal_pane(self.dev, self.dev.terminal, "down")
            self.win.start_local_split_terminal(
                self.dev, term, self.dev.terminal, profile=shell(self.win, "logs-01")
            )
            self.logs = self.dev.pane_for_terminal(term)
            self.root_pane = self.dev.pane_for_terminal(self.dev.terminal)
            self.win.open_local_terminal_profile(shell(self.win, "Database"))
            self.win.set_active_session(self.dev.id)
            GLib.timeout_add(1200, self.prepare)
            return False

        def prepare(self):
            self.dev.terminal.feed_child(b"PS1='$ '; clear; ls\r")
            self.logs.terminal.feed_child(b"PS1='$ '; clear; tail -n 2 demo.log\r")
            xid, *_ = geometry(self.win)
            run("xdotool", "windowmove", str(xid), "0", "0")
            GLib.timeout_add(700, self.start_action)
            return False

        def start_action(self):
            if mode == "lock":
                btn = find(
                    self.logs.status_bar, lambda w: w.has_css_class("termia-input-lock")
                )
                click(btn)
                GLib.timeout_add(450, self.capture_lock)
            elif mode in ("profiles", "addons"):
                if mode == "profiles":
                    self.win.store.save_terminal_appearances(
                        [
                            TerminalAppearance(
                                "dev-appearance",
                                "Development",
                                foreground="#d8dee9",
                                background="#1e2430",
                                font_size=12,
                            ),
                            TerminalAppearance(
                                "db-appearance",
                                "Database",
                                foreground="#e5e9f0",
                                background="#25302a",
                                font_size=13,
                            ),
                        ]
                    )
                click(self.win.main_menu_button)
                GLib.timeout_add(500, self.select_menu)
            return False

        def capture_lock(self):
            if (
                self.logs.terminal.get_input_enabled()
                or not self.root_pane.terminal.get_input_enabled()
            ):
                raise RuntimeError("Native input lock failed")
            print("Native lock: lower disabled, upper remains interactive", flush=True)
            snapshot(self.win, "input-lock.png")
            self.finish()
            return False

        def select_menu(self):
            pop = self.win.main_menu_button.get_popover()
            text = "Terminal" if mode == "profiles" else "Add-ons"
            label = find(
                pop,
                lambda w: (
                    isinstance(w, Gtk.Label)
                    and w.get_label() == text
                    and w.get_mapped()
                ),
            )
            if label is None:
                raise RuntimeError("Main menu entry not found: " + text)
            click(label)
            GLib.timeout_add(1200, self.capture_dialog)
            return False

        def get_dialog(self, title):
            all_windows = Gtk.Window.get_toplevels()
            windows = [
                all_windows.get_item(i) for i in range(all_windows.get_n_items())
            ]
            print(
                "Visible native windows",
                [(w.get_title(), w.get_mapped()) for w in windows],
                flush=True,
            )
            return next(
                (w for w in windows if w.get_title() == title and w.get_mapped()), None
            )

        def capture_dialog(self):
            if mode == "profiles":
                dlg = self.get_dialog("Terminal")
                if dlg is None:
                    raise RuntimeError("Terminal dialog not found")
                xid, *_ = geometry(dlg)
                run("xdotool", "windowmove", str(xid), "0", "0")
                choices = [w for w in walk(dlg) if isinstance(w, Gtk.DropDown)]
                picker = next(
                    (
                        w
                        for w in choices
                        if w.get_model() and w.get_model().get_n_items() == 3
                    ),
                    None,
                )
                if picker is None:
                    raise RuntimeError("Saved profile selector missing")
                select_choice(picker, "dev-appearance")
                if choice_id(picker) != "dev-appearance":
                    raise RuntimeError("Profile selection did not take")
                frame = find(
                    dlg,
                    lambda w: (
                        isinstance(w, Gtk.Frame)
                        and find(w, lambda c: c is picker) is not None
                    ),
                )
                print(
                    "Native Terminal preferences selected saved Development appearance",
                    flush=True,
                )

                def capture():
                    snapshot(dlg, "reusable-profiles-full.png")
                    snapshot(dlg, "reusable-profiles.png", frame)
                    click(picker)
                    GLib.timeout_add(
                        350, lambda: self.capture_profile_dropdown(dlg, frame)
                    )
                    return False

                GLib.timeout_add(300, capture)
            else:
                dlg = self.get_dialog("Add-ons")
                if dlg is None:
                    raise RuntimeError("Add-ons dialog not found")
                xid, *_ = geometry(dlg)
                run("xdotool", "windowmove", str(xid), "0", "0")
                GLib.timeout_add(2500, lambda: self.capture_addons(dlg))
            return False

        def capture_profile_dropdown(self, dlg, frame):
            snapshot(
                dlg, "reusable-profiles-choices.png", frame, margin=20, bottom_margin=8
            )
            self.finish()
            return False

        def capture_addons(self, dlg):
            # Real sibling plugins copied into this private profile, not installed
            # or altered on the host. A compact native viewport shows cards,
            # toggles, reinstall and remove controls with no invented data.
            dlg.set_default_size(620, 420)
            GLib.timeout_add(350, lambda: self.capture_addons_final(dlg))
            return False

        def capture_addons_final(self, dlg):
            cards = [
                w
                for w in walk(dlg)
                if isinstance(w, Gtk.Frame) and w.has_css_class("card")
            ]
            removes = [
                w
                for w in walk(dlg)
                if isinstance(w, Gtk.Button)
                and w.get_icon_name() == "user-trash-symbolic"
            ]
            print(
                f"Native add-on cards={len(cards)}, actual removal buttons={len(removes)}",
                flush=True,
            )
            if not cards or not removes:
                raise RuntimeError("Native installed cards or removal actions missing")
            snapshot(dlg, "manage-addons-full.png")
            run(
                "convert",
                str(out / "manage-addons-full.png"),
                "-crop",
                "1240x622+0+0",
                "+repage",
                str(out / "manage-addons.png"),
            )
            self.finish()
            return False

        def finish(self):
            self.success = True
            all_windows = Gtk.Window.get_toplevels()
            windows = [
                all_windows.get_item(i) for i in range(all_windows.get_n_items())
            ]
            for window in windows:
                if window is not self.win:
                    window.destroy()
            self.win.close()

    app = DemoApp()
    app.success = False
    app.run([])
    if not app.success:
        raise RuntimeError("Native capture failed")


def main():
    global REPO
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("lock", "profiles", "addons"))
    parser.add_argument("--repo", type=Path, default=REPO)
    parser.add_argument("output", type=Path)
    parser.add_argument("--private-render", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--profile", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--compositor", type=Path, default=shutil.which("xcompmgr"))
    a = parser.parse_args()
    REPO = a.repo.resolve()
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if not a.private_render and any(out.iterdir()):
        parser.error("Output directory must be empty")
    if a.private_render:
        if (
            not a.profile
            or os.environ.get("TERMIA_DEMO_RENDER_PROFILE") != str(a.profile)
            or not os.environ.get("DISPLAY")
            or os.environ.get("DISPLAY")
            == os.environ.get("TERMIA_DEMO_ORIGINAL_DISPLAY")
        ):
            parser.error("Use a private display")
        run("xsetroot", "-solid", "#242424", "-cursor_name", "left_ptr")
        c = subprocess.Popen([str(a.compositor), "-n"]) if a.compositor else None
        try:
            if c:
                time.sleep(0.4)
            child(a.mode, out, a.profile)
        finally:
            if c and c.poll() is None:
                c.terminate()
                c.wait(timeout=5)
        return
    with tempfile.TemporaryDirectory(prefix="termia-stills-profile-") as directory:
        subprocess.run(
            [
                "xvfb-run",
                "-a",
                "-s",
                "-screen 0 1680x1400x24",
                sys.executable,
                str(Path(__file__).resolve()),
                a.mode,
                str(out),
                "--repo",
                str(REPO),
                *(["--compositor", str(a.compositor)] if a.compositor else []),
                "--private-render",
                "--profile",
                directory,
            ],
            check=True,
            cwd=REPO,
            timeout=60,
            env={
                **os.environ,
                "TERMIA_DEMO_RENDER_PROFILE": directory,
                "TERMIA_DEMO_ORIGINAL_DISPLAY": os.environ.get("DISPLAY", ""),
            },
        )


if __name__ == "__main__":
    main()
