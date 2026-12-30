#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record native detach and re-dock of a live split in synthetic Termia.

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
WIDTH, HEIGHT, FPS, FRAMES = 1120, 660, 24, 276
SCREEN = "1440x848x24"
DESKTOP_SIZE = (720, 424)
MAIN_SIZE = (550, 274)
DETACHED_SIZE = (550, 130)
MAIN_POSITION = (12, 12)  # physical X coordinates
DETACHED_POSITION = (326, 576)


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
    gi.require_version("Gdk", "4.0")
    gi.require_version("GdkX11", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    from termia.app import TermiaApp, TermiaWindow

    def shell(win, name):
        # A saved *synthetic* local profile keeps the native status name even
        # when the detached pane becomes a root local session.
        return win.store.add_local_terminal(
            name, str(home), "/bin/bash", "--noprofile --norc", "", name
        )

    class DemoApp(TermiaApp):
        def do_activate(self):
            Gtk.Settings.get_default().set_property("gtk-cursor-theme-name", "Adwaita")
            Gtk.Settings.get_default().set_property("gtk-cursor-theme-size", 32)
            # A private native GTK desktop target. Unlike bare Xvfb's X11
            # root-window protocol, it accepts exactly Termia's advertised
            # desktop-drop MIME through standard GTK DnD. The real Termia
            # drag source and dnd-finished callback perform the detachment.
            self.desktop = Gtk.Window(application=self, decorated=False)
            self.desktop.set_default_size(*DESKTOP_SIZE)
            self.desktop.set_cursor_from_name("default")
            background = Gtk.Box()
            background.add_css_class("demo-desktop")
            css = Gtk.CssProvider()
            css.load_from_data(
                b".demo-desktop, .demo-desktop:drop(active) { background: #242424; outline: none; box-shadow: none; border: 0; }"
            )
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            desktop_mime = "application/x-rootwindow-drop"
            target = Gtk.DropTargetAsync.new(
                Gdk.ContentFormats.new([desktop_mime]), Gdk.DragAction.MOVE
            )
            target.connect("drag-enter", lambda *_: Gdk.DragAction.MOVE)
            target.connect("drag-motion", lambda *_: Gdk.DragAction.MOVE)

            def desktop_drop(_target, drop, _x, _y):
                self.seen_desktop_drop = True
                print("Private desktop accepted native pane drop", flush=True)
                drop.finish(Gdk.DragAction.MOVE)
                return True

            target.connect("drop", desktop_drop)
            background.add_controller(target)
            self.desktop.set_child(background)
            self.desktop.present()
            self.win = TermiaWindow(self)
            self.win.set_cursor_from_name("default")
            self.win.set_default_size(*MAIN_SIZE)
            self.win.present()
            self.connect("window-added", self.window_added)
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
            self.win.open_local_terminal_profile(shell(self.win, "Database"))
            self.win.set_active_session(self.dev.id)
            GLib.timeout_add(1200, self.prepare)
            return False

        def prepare(self):
            self.dev.terminal.feed_child(b"PS1='$ '; clear; ls\r")
            self.logs.terminal.feed_child(b"PS1='$ '; clear; tail -n 1 demo.log\r")
            self.win.set_active_session(self.dev.id)
            surface = self.win.get_surface()
            self.xid = surface.get_xid()
            run(
                "xdotool",
                "windowmove",
                str(self.xid),
                *(str(value) for value in MAIN_POSITION),
            )
            run("xdotool", "mousemove", "550", "65")
            GLib.timeout_add(1000, self.record)
            return False

        def position(self, widget, x_fraction=0.5, y_fraction=0.5):
            window = widget.get_root()
            ok, bounds = widget.compute_bounds(window)
            if not ok or bounds.get_width() <= 0 or bounds.get_height() <= 0:
                raise RuntimeError("The native action is not visible")
            scale = window.get_scale_factor()
            xid = window.get_surface().get_xid()
            geo = dict(
                line.split("=", 1)
                for line in run(
                    "xdotool", "getwindowgeometry", "--shell", str(xid)
                ).stdout.splitlines()
                if "=" in line
            )
            # GTK's client-side shadow is 5 logical pixels around the root.
            return (
                round(
                    int(geo["X"])
                    + (bounds.get_x() + bounds.get_width() * x_fraction + 5) * scale
                ),
                round(
                    int(geo["Y"])
                    + (bounds.get_y() + bounds.get_height() * y_fraction + 5) * scale
                ),
            )

        @staticmethod
        def mouse():
            coords = dict(
                line.split("=", 1)
                for line in run(
                    "xdotool", "getmouselocation", "--shell"
                ).stdout.splitlines()
            )
            return int(coords["X"]), int(coords["Y"])

        def move_to(self, point, on_arrival=None, milliseconds=500):
            tx, ty = point
            x, y = self.mouse()
            steps = 18
            for i in range(1, steps + 1):
                fraction = i / steps
                smooth = fraction * fraction * (3 - 2 * fraction)
                px = round(x + (tx - x) * smooth)
                py = round(y + (ty - y) * smooth)

                def step(px=px, py=py):
                    run("xdotool", "mousemove", str(px), str(py))
                    return False

                GLib.timeout_add(round(milliseconds * i / steps), step)
            if on_arrival:
                GLib.timeout_add(milliseconds + 70, on_arrival)
            return False

        def move(self, widget, on_arrival=None):
            return self.move_to(self.position(widget), on_arrival)

        def window_added(self, _application, window):
            if window is self.win or window is self.desktop:
                return
            # Preset only the private capture's geometry as soon as the real
            # detach creates its new Gtk.Window, before the first map.
            window.connect("notify::default-width", self.prepare_geometry)
            window.connect("notify::default-height", self.prepare_geometry)
            window.connect("map", self.arrange_detached)

        def prepare_geometry(self, window, _property):
            if (
                not window.get_mapped()
                and window.has_css_class("termia-detached-pane-window")
                and window.get_default_size() != DETACHED_SIZE
            ):
                window.set_default_size(*DETACHED_SIZE)

        def arrange_detached(self, window):
            if not window.has_css_class("termia-detached-pane-window"):
                return False
            xid = window.get_surface().get_xid()
            run(
                "xdotool",
                "windowmove",
                str(xid),
                *(str(value) for value in DETACHED_POSITION),
            )
            self.detached_window = window
            print(
                "arranged detached window",
                xid,
                "geometry",
                window.get_default_size(),
                flush=True,
            )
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
                    "!",
                    f"video/x-raw,framerate={FPS}/1",
                    "!",
                    "videorate",
                    "!",
                    f"video/x-raw,framerate={FPS}/1",
                    "!",
                    "identity",
                    f"eos-after={FRAMES + 1}",
                    "!",
                    "videoscale",
                    "method=lanczos",
                    "!",
                    f"video/x-raw,width={WIDTH},height={HEIGHT},pixel-aspect-ratio=1/1",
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
                    f"location={out / 'detach-split.webm'}",
                ],
            )
            self.original_process = self.logs.child_process
            self.original_pid = self.logs.child_pid
            self.root_pane = self.dev.pane_for_terminal(self.dev.terminal)
            if (
                self.logs.status_bar.get_visible()
                or self.root_pane.status_bar.get_visible()
            ):
                raise RuntimeError("Both status bars must start hidden")
            self.seen_revealed = False
            self.seen_desktop_drop = False
            self.seen_detached = False
            self.seen_restored = False
            self.detached_window = None
            self.detached_session = None
            GLib.timeout_add(800, self.show_reveal)
            GLib.timeout_add(2400, self.start_detach)
            GLib.timeout_add(4800, self.check_detached)
            GLib.timeout_add(6900, self.start_redock)
            GLib.timeout_add(9400, self.check_redocked)
            GLib.timeout_add(11700, self.finish)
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

        def start_detach(self):
            self.seen_revealed = (
                self.logs.status_bar.get_visible()
                and not self.root_pane.status_bar.get_visible()
            )
            if not self.seen_revealed:
                raise RuntimeError("Only the selected status bar should be revealed")
            self.move_to(
                self.position(self.logs.status_bar._termia_status_label),
                self.press_detach,
            )
            return False

        def press_detach(self):
            run("xdotool", "mousedown", "1")
            GLib.timeout_add(150, lambda: self.move_to((1350, 730), self.release, 950))
            return False

        def release(self):
            run("xdotool", "mouseup", "1")
            return False

        def check_detached(self):
            session = self.logs.session_ref()
            self.seen_detached = bool(
                self.seen_desktop_drop
                and session is not self.dev
                and session.detached_window is not None
                and self.logs.child_process is self.original_process
                and self.logs.child_pid == self.original_pid
                and len(self.dev.panes) == 1
                and len(session.panes) == 1
            )
            if not self.seen_detached:
                print("DETACH FAILED; native drag not accepted", flush=True)
                return False
            self.detached_session = session
            if self.detached_window is not session.detached_window:
                self.arrange_detached(session.detached_window)
            print(
                "Native detach=True; source=1 detached=1; process preserved", flush=True
            )
            run("xdotool", "mousemove", "1150", "475")
            return False

        def start_redock(self):
            if not self.seen_detached:
                return False
            dot = self.logs.status_bar._termia_connection_dot
            self.move(dot, self.press_redock)
            return False

        def press_redock(self):
            run("xdotool", "mousedown", "1")
            # Leave the detached window and
            # reach the lower edge of the source pane: GTK supplies preview.
            GLib.timeout_add(
                150, lambda: self.move_to((560, 536), self.pause_redock, 700)
            )
            return False

        def pause_redock(self):
            GLib.timeout_add(450, self.release)
            return False

        def check_redocked(self):
            if not self.seen_detached:
                return False
            self.seen_restored = (
                self.logs.session_ref() is self.dev
                and self.logs.child_process is self.original_process
                and self.logs.child_pid == self.original_pid
                and len(self.dev.panes) == 2
                and self.detached_session.detached_window is None
            )
            print(
                f"Native redock={self.seen_restored}; source panes={len(self.dev.panes)}",
                flush=True,
            )
            run("xdotool", "mousemove", "550", "65")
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
                and self.seen_desktop_drop
                and self.seen_detached
                and self.seen_restored
                and len(self.dev.panes) == 2
            )
            for window in tuple(self.get_windows()):
                if window is not self.win:
                    window.close()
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
            subprocess.Popen([str(args.compositor), "-n"]) if args.compositor else None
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
    if any((out / name).exists() for name in ("detach-split.webm", "detach-split.png")):
        parser.error("Use a separate empty output directory")
    with tempfile.TemporaryDirectory(prefix="termia-detach-split-demo-") as directory:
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
        f"location={out / 'detach-split.webm'}",
        "!",
        "decodebin",
        "!",
        "videoconvert",
        "!",
        "pngenc",
        "snapshot=true",
        "!",
        "filesink",
        f"location={out / 'detach-split.png'}",
    )
    print(f"Rendered {WIDTH} × {HEIGHT} at {FPS} FPS: {out}")


if __name__ == "__main__":
    main()
