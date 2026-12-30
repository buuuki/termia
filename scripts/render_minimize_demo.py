#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record the native minimize/restore gesture in a compact, synthetic Termia.

Developer tool: requires Xvfb, xdotool, GStreamer (VP9), and Termia's
normal Python/GI dependencies. The parent always starts a private X display.
No personal profile, SSH connection, runtime code change or audio is used.
"""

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
WIDTH, HEIGHT, FPS, FRAMES = 1120, 660, 24, 264
SCREEN = "1120x660x24"


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True, timeout=30)


def render(out: Path, profile: Path, display: str) -> None:
    for name in ("config", "state", "data", "cache", "home"):
        (profile / name).mkdir()
    os.environ.update(
        TERMIA_CONFIG_DIR=str(profile / "config"),
        TERMIA_STATE_DIR=str(profile / "state"),
        XDG_CONFIG_HOME=str(profile / "config"),
        XDG_STATE_HOME=str(profile / "state"),
        XDG_DATA_HOME=str(profile / "data"),
        XDG_CACHE_HOME=str(profile / "cache"),
        TERMIA_DISABLE_PLUGINS="1",
        HOME=str(profile / "home"),
        LANG="C.UTF-8",
        GTK_USE_PORTAL="0",
        GIO_USE_VFS="local",
        GDK_BACKEND="x11",
        GDK_SCALE="2",
        XCURSOR_THEME="Adwaita",
        XCURSOR_SIZE="32",
        GSK_RENDERER="cairo",
    )
    settings = {
        "schema_version": 1,
        "app": {
            "theme": "dark",
            "language": "en",
            "show_sidebar_on_startup": False,
            "open_local_terminal_on_startup": False,
            "show_session_status_bar": False,
            "restore_sessions_on_startup": False,
        },
        "terminal": {
            "prompt_enabled": True,
            "prompt_template": "$ ",
            "prompt_color": "#8ae234",
        },
    }
    (profile / "config/settings.json").write_text(json.dumps(settings))
    home = profile / "home"
    (home / "app.py").write_text("# Demo file\n")
    (home / "README.md").write_text("Demo project\n")
    (home / "demo.log").write_text(
        "INFO  Service started\nINFO  Ready\nINFO  Health check OK\n"
    )
    sys.path.insert(0, str(REPO / "src"))
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GLib, Gtk

    from termia.app import TermiaApp, TermiaWindow
    from termia.models import LocalTerminalProfile

    def shell(name):
        return LocalTerminalProfile(
            id=name,
            name=name,
            tab_title=name,
            working_directory=str(home),
            shell="/bin/bash",
            arguments="--noprofile --norc",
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
            self.dev = self.win.open_local_terminal_profile(shell("Development"))
            term = self.win.split_terminal_pane(self.dev, self.dev.terminal, "down")
            self.win.start_local_split_terminal(
                self.dev, term, self.dev.terminal, profile=shell("logs-01")
            )
            self.logs = self.dev.pane_for_terminal(term)
            self.win.open_local_terminal_profile(shell("Database"))
            self.win.set_active_session(self.dev.id)
            GLib.timeout_add(1200, self.prepare)
            return False

        def prepare(self):
            self.dev.terminal.feed_child(b"PS1='$ '; clear; ls\r")
            self.logs.terminal.feed_child(b"PS1='$ '; clear; tail -n 1 demo.log\r")
            self.win.set_active_session(self.dev.id)
            surface = self.win.get_surface()
            self.xid = surface.get_xid()
            run("xdotool", "windowmove", str(self.xid), "0", "0")
            run("xdotool", "mousemove", "560", "53")
            GLib.timeout_add(1000, self.record)
            return False

        def position(self, widget):
            ok, bounds = widget.compute_bounds(self.win)
            if not ok or bounds.get_width() <= 0 or bounds.get_height() <= 0:
                raise RuntimeError("The native action is not visible")
            scale = self.win.get_scale_factor()
            # GTK's client-side shadow is 5 logical pixels around the root.
            return (
                round((bounds.get_x() + bounds.get_width() / 2 + 5) * scale),
                round((bounds.get_y() + bounds.get_height() / 2 + 5) * scale),
            )

        def move(self, widget, on_arrival=None):
            tx, ty = self.position(widget)
            coords = dict(
                line.split("=", 1)
                for line in run(
                    "xdotool", "getmouselocation", "--shell"
                ).stdout.splitlines()
            )
            x, y = int(coords["X"]), int(coords["Y"])
            for i in range(1, 13):
                fraction = i / 12
                smooth = fraction * fraction * (3 - 2 * fraction)

                px = round(x + (tx - x) * smooth)
                py = round(y + (ty - y) * smooth)

                def step(px=px, py=py):
                    run("xdotool", "mousemove", str(px), str(py))
                    return False

                GLib.timeout_add(i * 35, step)
            if on_arrival:
                GLib.timeout_add(530, on_arrival)
            return False

        def record(self):
            self.capture_deadline = time.monotonic() + 30
            self.encoder = subprocess.Popen(
                [
                    "gst-launch-1.0",
                    "-q",
                    "ximagesrc",
                    f"display-name={display}",
                    "use-damage=false",
                    "show-pointer=true",
                    f"num-buffers={FRAMES}",
                    "!",
                    f"video/x-raw,framerate={FPS}/1",
                    "!",
                    "videoscale",
                    "method=lanczos",
                    "!",
                    f"video/x-raw,width={WIDTH},height={HEIGHT}",
                    "!",
                    "videoconvert",
                    "!",
                    "video/x-raw,format=I420",
                    "!",
                    "vp9enc",
                    "end-usage=cq",
                    "cq-level=4",
                    "min-quantizer=0",
                    "max-quantizer=12",
                    "deadline=1000000",
                    "cpu-used=4",
                    "row-mt=true",
                    "threads=4",
                    "!",
                    "webmmux",
                    "!",
                    "filesink",
                    f"location={out / 'minimize.webm'}",
                ],
            )
            self.logs.status_bar._termia_minimize_button.set_cursor_from_name("default")
            self.original_process = self.logs.child_process
            self.root_pane = self.dev.pane_for_terminal(self.dev.terminal)
            if (
                self.logs.status_bar.get_visible()
                or self.root_pane.status_bar.get_visible()
            ):
                raise RuntimeError("Both status bars must start hidden")
            self.seen_revealed = False
            self.seen_minimized = False
            self.seen_restored = False
            GLib.timeout_add(1100, self.show_reveal)
            GLib.timeout_add(3000, self.show_minimize)
            GLib.timeout_add(5400, self.open_grid)
            GLib.timeout_add(11200, self.finish)
            return False

        @staticmethod
        def find_reveal(widget):
            if widget.has_css_class("termia-status-reveal"):
                return widget
            child = widget.get_first_child()
            while child is not None:
                result = DemoApp.find_reveal(child)
                if result is not None:
                    return result
                child = child.get_next_sibling()
            return None

        def show_reveal(self):
            reveal = self.find_reveal(self.logs.container)
            if reveal is None or not reveal.get_visible():
                raise RuntimeError("Native reveal button not found")
            reveal.set_cursor_from_name("default")
            self.move(reveal, self.reveal)
            return False

        def reveal(self):
            run("xdotool", "click", "1")
            return False

        def show_minimize(self):
            self.seen_revealed = (
                self.logs.status_bar.get_visible()
                and not self.root_pane.status_bar.get_visible()
            )
            if not self.seen_revealed:
                raise RuntimeError("Only the selected status bar should be revealed")
            self.move(self.logs.status_bar._termia_minimize_button, self.minimize)
            return False

        def minimize(self):
            run("xdotool", "click", "1")
            return False

        def open_grid(self):
            if not self.logs.minimized:
                raise RuntimeError("Native minimize click did not minimize the split")
            self.seen_minimized = True
            button, _count, _rows = self.dev.tab_label._termia_minimized_menu
            button.set_cursor_from_name("default")
            button.get_popover().set_cursor_from_name("default")
            self.move(button, self.show_menu)
            return False

        def show_menu(self):
            run("xdotool", "click", "1")
            GLib.timeout_add(1100, self.choose_restore)
            return False

        def choose_restore(self):
            _button, _count, rows = self.dev.tab_label._termia_minimized_menu
            entry = rows.get_first_child()
            if entry is None:
                raise RuntimeError("Native grid menu lacks the minimized pane")
            # X11 popovers use a separate native surface. Translate the menu's
            # local center via its X window, not the main-window coordinates.
            pop = entry.get_native()
            surface = pop.get_surface()
            xid = surface.get_xid()
            ok, bounds = entry.compute_bounds(pop)
            if not ok:
                raise RuntimeError("Unable to find the native restore action")
            scale = self.win.get_scale_factor()
            run(
                "xdotool",
                "mousemove",
                "--window",
                str(xid),
                str(round((bounds.get_x() + bounds.get_width() / 2) * scale)),
                str(round((bounds.get_y() + bounds.get_height() / 2) * scale)),
            )
            GLib.timeout_add(450, self.restore)
            return False

        def restore(self):
            run("xdotool", "click", "1")
            GLib.timeout_add(350, self.check_restored)
            return False

        def check_restored(self):
            self.seen_restored = (
                not self.logs.minimized
                and self.logs.child_process is self.original_process
            )
            print(
                f"Native reveal={self.seen_revealed}; minimize={self.seen_minimized}; restore={self.seen_restored}; panes={len(self.dev.panes)}",
                flush=True,
            )
            run("xdotool", "mousemove", "560", "53")
            return False

        def finish(self):
            if self.encoder.poll() is None:
                if time.monotonic() < self.capture_deadline:
                    GLib.timeout_add(500, self.finish)
                    return False
                self.encoder.terminate()
                self.encoder.wait(timeout=5)
            self.success = (
                self.encoder.returncode == 0
                and self.seen_revealed
                and self.seen_minimized
                and self.seen_restored
                and len(self.dev.panes) == 2
            )
            self.win.close()
            return False

    application = DemoApp()
    application.success = False
    application.run([])
    if not application.success:
        raise RuntimeError("Native capture or action failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--compositor",
        type=Path,
        default=shutil.which("xcompmgr"),
        help="Path to xcompmgr, used only inside Xvfb",
    )
    parser.add_argument("--private-render", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--profile", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.private_render:
        if (
            not args.profile
            or not os.environ.get("DISPLAY")
            or os.environ.get("TERMIA_DEMO_RENDER_PROFILE") != str(args.profile)
            or os.environ.get("DISPLAY")
            == os.environ.get("TERMIA_DEMO_ORIGINAL_DISPLAY")
        ):
            parser.error("Use the normal launcher to create a private Xvfb display")
        run("xsetroot", "-solid", "#181818", "-cursor_name", "left_ptr")
        compositor = (
            subprocess.Popen([str(args.compositor), "-a"]) if args.compositor else None
        )
        try:
            if compositor:
                time.sleep(0.4)
            render(out, args.profile, os.environ["DISPLAY"])
        finally:
            if compositor and compositor.poll() is None:
                compositor.terminate()
                compositor.wait(timeout=5)
        return
    if any((out / name).exists() for name in ("minimize.webm", "minimize.png")):
        parser.error("Use a separate empty output directory")
    with tempfile.TemporaryDirectory(prefix="termia-min-demo-") as directory:
        subprocess.run(
            [
                "xvfb-run",
                "-a",
                "-s",
                f"-screen 0 {SCREEN}",
                sys.executable,
                str(Path(__file__).resolve()),
                str(out),
                *(["--compositor", str(args.compositor)] if args.compositor else []),
                "--private-render",
                "--profile",
                directory,
            ],
            cwd=REPO,
            check=True,
            timeout=90,
            env={
                **os.environ,
                "TERMIA_DEMO_RENDER_PROFILE": directory,
                "TERMIA_DEMO_ORIGINAL_DISPLAY": os.environ.get("DISPLAY", ""),
            },
        )
    run(
        "gst-launch-1.0",
        "-q",
        "filesrc",
        f"location={out / 'minimize.webm'}",
        "!",
        "decodebin",
        "!",
        "videoconvert",
        "!",
        "pngenc",
        "snapshot=true",
        "!",
        "filesink",
        f"location={out / 'minimize.png'}",
    )
    print(f"Rendered {WIDTH} × {HEIGHT} at {FPS} FPS: {out}")


if __name__ == "__main__":
    main()
