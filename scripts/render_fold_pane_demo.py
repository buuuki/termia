#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record native fold/unfold of a live detached pane in synthetic Termia.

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
WIDTH, HEIGHT, FPS, FRAMES = 1120, 660, 24, 216
SCREEN = "1120x660x24"
DESKTOP_SIZE = (560, 330)
MAIN_SIZE = (550, 274)
DETACHED_SIZE = (550, 178)
MAIN_POSITION = (12, 12)  # physical X coordinates
DETACHED_POSITION = (10, 112)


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
            "show_session_status_bar": True,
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
            # Private desktop backdrop; the main window is hidden after
            # preparing a real, already-detached terminal for the capture.
            Gtk.Settings.get_default().set_property("gtk-enable-animations", True)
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
            self.logs.terminal.feed_child(b"PS1='$ '; clear; tail -n 3 demo.log\r")
            self.win.set_active_session(self.dev.id)
            self.original_process = self.logs.child_process
            self.original_pid = self.logs.child_pid
            # Fixture setup before recording: run Termia's actual detachment
            # operation. No detachment is shown or fabricated in this clip.
            if not self.win.detach_live_terminal_pane(self.dev, self.logs):
                raise RuntimeError("Unable to create the real detached pane")
            self.session = self.logs.session_ref()
            if self.session.detached_window is None:
                raise RuntimeError("Detached Gtk.Window missing")
            self.win.set_visible(False)
            run("xdotool", "mousemove", "900", "50")
            # Wait out the normal temporary green detachment highlight.
            GLib.timeout_add(1300, self.record)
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
                    f"location={out / 'fold-pane.webm'}",
                ],
            )
            self.window = self.session.detached_window
            self.content = self.logs.container.get_last_child()
            self.fold_button = self.logs.status_bar._termia_fold_button
            self.fold_button.set_cursor_from_name("default")
            if not self.logs.status_bar.get_visible() or not self.content.get_visible():
                raise RuntimeError(
                    "Detached pane must start expanded with its bar visible"
                )
            self.expanded_height = self.window.get_height()
            self.expanded_width = self.window.get_width()
            self.expanded_geometry = self.window.get_default_size()
            self.samples = []
            self.seen_folded = False
            self.seen_restored = False
            print(
                f"Native expanded height={self.expanded_height}, width={self.expanded_width}, default={self.expanded_geometry}",
                flush=True,
            )
            self.start_time = time.monotonic()
            GLib.timeout_add(20, self.sample)
            GLib.timeout_add(1200, self.begin_fold)
            GLib.timeout_add(3200, self.check_folded)
            GLib.timeout_add(4600, self.begin_unfold)
            GLib.timeout_add(6700, self.check_restored)
            GLib.timeout_add(9200, self.finish)
            return False

        def sample(self):
            self.samples.append(
                (
                    round(time.monotonic() - self.start_time, 3),
                    self.window.get_height(),
                    self.window.get_width(),
                    self.content.get_visible(),
                )
            )
            return not self.seen_restored

        def begin_fold(self):
            return self.move(self.fold_button, self.click_fold)

        def click_fold(self):
            run("xdotool", "click", "1")
            return False

        def check_folded(self):
            self.folded_height = self.window.get_height()
            self.seen_folded = (
                not self.content.get_visible()
                and self.logs.status_bar.get_visible()
                and self.window.termia_expanded_size == self.expanded_geometry
                and self.folded_height < self.expanded_height
                and self.window.get_width() == self.expanded_width
                and not self.window.get_resizable()
                and self.logs.child_process is self.original_process
                and self.logs.child_pid == self.original_pid
            )
            print(
                f"Native folded={self.seen_folded}; height={self.folded_height}; width={self.window.get_width()}",
                flush=True,
            )
            run("xdotool", "mousemove", "900", "50")
            return False

        def begin_unfold(self):
            if not self.seen_folded:
                return False
            return self.move(self.fold_button, self.click_fold)

        def check_restored(self):
            self.restored_height = self.window.get_height()
            self.seen_restored = (
                self.content.get_visible()
                and self.logs.status_bar.get_visible()
                and self.window.termia_expanded_size is None
                and self.restored_height == self.expanded_height
                and self.window.get_width() == self.expanded_width
                and self.window.get_resizable()
                and self.logs.child_process is self.original_process
                and self.logs.child_pid == self.original_pid
                and self.logs.session_ref() is self.session
                and len(self.session.panes) == 1
            )
            heights = sorted(
                {
                    sample[1]
                    for sample in self.samples
                    if self.folded_height < sample[1] < self.expanded_height
                }
            )
            self.seen_animation = len(heights) >= 2
            print(
                f"Native unfolded={self.seen_restored}; height={self.restored_height}; intermediate heights={heights}; same live process",
                flush=True,
            )
            (out / "height-samples.json").write_text(json.dumps(self.samples, indent=2))
            run("xdotool", "mousemove", "900", "50")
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
                and self.seen_folded
                and self.seen_restored
                and getattr(self, "seen_animation", False)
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
    if any((out / name).exists() for name in ("fold-pane.webm", "fold-pane.png")):
        parser.error("Use a separate empty output directory")
    with tempfile.TemporaryDirectory(prefix="termia-fold-pane-demo-") as directory:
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
        f"location={out / 'fold-pane.webm'}",
        "!",
        "decodebin",
        "!",
        "videoconvert",
        "!",
        "pngenc",
        "snapshot=true",
        "!",
        "filesink",
        f"location={out / 'fold-pane.png'}",
    )
    print(f"Rendered {WIDTH} × {HEIGHT} at {FPS} FPS: {out}")


if __name__ == "__main__":
    main()
