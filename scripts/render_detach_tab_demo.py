#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record the native detach-tab gesture in a compact, synthetic Termia.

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
    gi.require_version("Gdk", "4.0")
    gi.require_version("GdkX11", "4.0")
    from gi.repository import Gdk, GLib, Gtk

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
            # A private native GTK desktop target. Unlike bare Xvfb's X11
            # root-window protocol, it accepts exactly Termia's advertised
            # desktop-drop MIME through standard GTK DnD. The real Termia
            # drag source and dnd-finished callback perform the detachment.
            self.desktop = Gtk.Window(application=self, decorated=False)
            self.desktop.set_default_size(560, 330)
            self.desktop.set_cursor_from_name("default")
            background = Gtk.Box()
            background.add_css_class("demo-desktop")
            css = Gtk.CssProvider()
            css.load_from_data(
                b".demo-desktop, .demo-desktop:drop(active) { background: #181818; outline: none; box-shadow: none; border: 0; }"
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
                print("Private desktop accepted native drop", flush=True)
                drop.finish(Gdk.DragAction.MOVE)
                return True

            target.connect("drop", desktop_drop)
            background.add_controller(target)
            self.desktop.set_child(background)
            self.desktop.present()
            self.win = TermiaWindow(self)
            self.win.set_cursor_from_name("default")
            self.win.set_default_size(535, 255)
            self.win.present()
            self.connect("window-added", self.window_added)
            GLib.timeout_add(800, self.setup)

        def setup(self):
            self.dev = self.win.open_local_terminal_profile(shell("Development"))
            term = self.win.split_terminal_pane(self.dev, self.dev.terminal, "down")
            self.win.start_local_split_terminal(
                self.dev, term, self.dev.terminal, profile=shell("logs-01")
            )
            self.logs = self.dev.pane_for_terminal(term)
            self.database = self.win.open_local_terminal_profile(shell("Database"))
            self.win.set_active_session(self.dev.id)
            GLib.timeout_add(1200, self.prepare)
            return False

        def prepare(self):
            self.dev.terminal.feed_child(b"PS1='$ '; clear; ls\r")
            self.logs.terminal.feed_child(b"PS1='$ '; clear; tail -n 1 demo.log\r")
            self.database.terminal.feed_child(
                b"PS1='$ '; clear; printf 'Database ready\\n'\r"
            )
            self.win.set_active_session(self.dev.id)
            surface = self.win.get_surface()
            self.xid = surface.get_xid()
            run("xdotool", "windowmove", str(self.xid), "5", "5")
            run("xdotool", "mousemove", "550", "46")
            GLib.timeout_add(1000, self.record)
            return False

        def position(self, widget):
            ok, bounds = widget.compute_bounds(self.win)
            if not ok or bounds.get_width() <= 0 or bounds.get_height() <= 0:
                raise RuntimeError("The native action is not visible")
            scale = self.win.get_scale_factor()
            # GTK's client-side shadow is 5 logical pixels around the root.
            return (
                round((bounds.get_x() + bounds.get_width() / 2 + 5 + 2.5) * scale),
                round((bounds.get_y() + bounds.get_height() / 2 + 5 + 2.5) * scale),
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
                    f"location={out / 'detach-tab.webm'}",
                ],
            )
            self.original_processes = {
                id(p): p.child_process for p in self.dev.panes.values()
            }
            self.seen_detached = False
            self.window_arranged = False
            GLib.timeout_add(1000, self.start_drag)
            GLib.timeout_add(5500, self.arrange_windows)
            GLib.timeout_add(11200, self.finish)
            return False

        def start_drag(self):
            self.move(self.dev.tab_label, self.press_tab)
            return False

        def drag_to(self, tx, ty, duration=1400, callback=None):
            coords = dict(
                line.split("=", 1)
                for line in run(
                    "xdotool", "getmouselocation", "--shell"
                ).stdout.splitlines()
            )
            x, y = int(coords["X"]), int(coords["Y"])
            for index in range(1, 21):
                fraction = index / 20
                smooth = fraction * fraction * (3 - 2 * fraction)
                px = round(x + (tx - x) * smooth)
                py = round(y + (ty - y) * smooth)

                def step(px=px, py=py):
                    run("xdotool", "mousemove", str(px), str(py))
                    return False

                GLib.timeout_add(round(index * duration / 20), step)
            if callback:
                GLib.timeout_add(duration + 250, callback)
            return False

        def press_tab(self):
            run("xdotool", "mousedown", "1")
            # Move past drag threshold first, then outside the native source window.
            x, y = self.position(self.dev.tab_label)
            print("Tab center:", x, y, flush=True)
            self.drag_to(x + 20, y + 28, 550, self.drag_outside)
            return False

        def drag_outside(self):
            print("Drag active", self.win.tab_drag is not None, flush=True)
            self.drag_to(700, 600, 1700, self.release_tab)
            return False

        def release_tab(self):
            print(
                "Before release Drag active", self.win.tab_drag is not None, flush=True
            )
            run("xdotool", "mouseup", "1")
            GLib.timeout_add(10, self.wait_for_window)
            return False

        def window_added(self, _app, window):
            window.connect("map", self.detached_mapped)

        def detached_mapped(self, _window):
            self.arrange_windows()

        def wait_for_window(self):
            if self.window_arranged:
                return False
            if self.dev.detached_window is None:
                return True
            return self.arrange_windows()

        def arrange_windows(self):
            if self.window_arranged:
                return False
            detached = self.dev.detached_window
            if detached is None:
                print("Detached window not yet available", flush=True)
                return False
            self.window_arranged = True
            self.seen_detached = (
                self.win.session_registry.get(self.dev.id) is self.dev
                and len(self.dev.panes) == 2
                and all(
                    self.original_processes[id(p)] is p.child_process
                    for p in self.dev.panes.values()
                )
                and len(self.database.panes) == 1
                and self.database.detached_window is None
            )
            print(
                f"Native detached={detached is not None}, same processes={self.seen_detached}, source panes={len(self.dev.panes)}, remaining panes={len(self.database.panes)}",
                flush=True,
            )
            # The actual new native window defaults to 860x520. Fit both views
            # inside the same compact video canvas, without changing application code.
            self.win.set_default_size(495, 130)
            detached.set_default_size(490, 185)
            xid = detached.get_surface().get_xid()
            run("xdotool", "windowsize", str(self.xid), "990", "260")
            run("xdotool", "windowmove", str(self.xid), "5", "5")
            run("xdotool", "windowsize", str(xid), "980", "370")
            run("xdotool", "windowmove", str(xid), "135", "285")
            GLib.timeout_add(350, self.inspect_arrangement)
            return False

        def inspect_arrangement(self):
            detached = self.dev.detached_window
            print(
                "MAIN",
                run("xdotool", "getwindowgeometry", str(self.xid)).stdout,
                "DETACHED",
                run(
                    "xdotool",
                    "getwindowgeometry",
                    str(detached.get_surface().get_xid()),
                ).stdout,
                flush=True,
            )
            run("xdotool", "mousemove", "605", "45")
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
                and self.seen_detached
                and len(self.dev.panes) == 2
            )
            if self.dev.detached_window is not None:
                self.dev.detached_window.close()
            self.win.close()
            self.desktop.close()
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
    if any((out / name).exists() for name in ("detach-tab.webm", "detach-tab.png")):
        parser.error("Use a separate empty output directory")
    with tempfile.TemporaryDirectory(prefix="termia-detach-tab-demo-") as directory:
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
        f"location={out / 'detach-tab.webm'}",
        "!",
        "decodebin",
        "!",
        "videoconvert",
        "!",
        "pngenc",
        "snapshot=true",
        "!",
        "filesink",
        f"location={out / 'detach-tab.png'}",
    )
    print(f"Rendered {WIDTH} × {HEIGHT} at {FPS} FPS: {out}")


if __name__ == "__main__":
    main()
