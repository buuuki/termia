#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record the native live split move between tabs in a compact, synthetic Termia.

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
WIDTH, HEIGHT, FPS, FRAMES = 1120, 660, 24, 288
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
            self.db = self.win.open_local_terminal_profile(shell("Database"))
            self.db_pane = self.db.pane_for_terminal(self.db.terminal)
            self.win.set_active_session(self.dev.id)
            GLib.timeout_add(1200, self.prepare)
            return False

        def prepare(self):
            self.dev.terminal.feed_child(b"PS1='$ '; clear; ls\r")
            self.logs.terminal.feed_child(b"PS1='$ '; clear; tail -n 1 demo.log\r")
            self.db.terminal.feed_child(
                b"PS1='$ '; clear; printf 'Database ready\\n'\r"
            )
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
            return self.move_to(*self.position(widget), on_arrival=on_arrival)

        def move_to(self, tx, ty, on_arrival=None):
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
                    f"location={out / 'move-split.webm'}",
                ],
            )
            self.logs.status_bar.set_cursor_from_name("default")
            self.original_process = self.logs.child_process
            self.root_pane = self.dev.pane_for_terminal(self.dev.terminal)
            if (
                self.logs.status_bar.get_visible()
                or self.root_pane.status_bar.get_visible()
            ):
                raise RuntimeError("Both status bars must start hidden")
            self.seen_revealed = False
            self.seen_drag = False
            self.seen_hover = False
            self.seen_zone = False
            self.seen_move = False
            self.seen_source = False
            self.seen_destination = False
            GLib.timeout_add(1100, self.show_reveal)
            GLib.timeout_add(2300, self.show_drag)
            GLib.timeout_add(12200, self.finish)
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

        def show_drag(self):
            self.seen_revealed = (
                self.logs.status_bar.get_visible()
                and not self.root_pane.status_bar.get_visible()
                and not self.db_pane.status_bar.get_visible()
            )
            if not self.seen_revealed:
                raise RuntimeError("Only the intended status bar should be revealed")
            # The native metadata box begins with an expanding, empty
            # Gtk.Box. Grab that free strip of the status bar rather than
            # the terminal name, connection dot, timer, or action buttons.
            toolbar = self.logs.status_bar
            metadata = toolbar._termia_status_metadata
            empty_strip = metadata.get_first_child()
            if (
                not isinstance(empty_strip, Gtk.Box)
                or empty_strip.get_first_child() is not None
                or empty_strip.get_width() < 24
            ):
                raise RuntimeError("The native status bar has no readable free strip")
            self.grab_strip = empty_strip
            self.move(empty_strip, self.press)
            return False

        def press(self):
            toolbar = self.logs.status_bar
            ok, bounds = self.grab_strip.compute_bounds(toolbar)
            if not ok:
                raise RuntimeError("The empty strip is not inside the status bar")
            widget = toolbar.pick(
                bounds.get_x() + bounds.get_width() / 2,
                bounds.get_y() + bounds.get_height() / 2,
                Gtk.PickFlags.DEFAULT,
            )
            if widget not in (
                self.grab_strip,
                toolbar._termia_status_metadata,
                toolbar,
            ):
                raise RuntimeError(
                    "The drag start is not an empty part of the status bar"
                )
            print(
                f"Native drag source=empty status-bar strip; width={bounds.get_width():.1f}",
                flush=True,
            )
            run("xdotool", "mousedown", "1")
            # Pause on the empty strip before moving so the filmed gesture
            # makes the chosen source explicit.
            GLib.timeout_add(320, self.drag_to_database)
            return False

        def drag_to_database(self):
            ok, bounds = self.db.tab_label.compute_bounds(self.win)
            if not ok:
                raise RuntimeError("Database tab has no mapped bounds")
            scale = self.win.get_scale_factor()
            # Hover near the tab's upper-left interior, rather than its
            # center: the real floating full-width status bar remains mostly
            # in frame and the target tab name remains easier to read.
            x = round((bounds.get_x() + bounds.get_width() * 0.10 + 5) * scale)
            y = round((bounds.get_y() + bounds.get_height() * 0.10 + 5) * scale)
            self.move_to(x, y, self.check_hover)
            return False

        def check_hover(self):
            active = getattr(self.win, "split_pane_drag", None)
            self.seen_drag = active is not None and active.pane is self.logs
            self.seen_hover = self.win.visible_terminal_page() is self.db.page
            print(
                f"Native drag started={self.seen_drag}; hover switched={self.seen_hover}",
                flush=True,
            )
            if not self.seen_drag:
                run("xdotool", "mouseup", "1")
                return False
            if not self.seen_hover:
                GLib.timeout_add(700, self.check_hover_again)
            else:
                self.target_zone()
            return False

        def check_hover_again(self):
            self.seen_hover = self.win.visible_terminal_page() is self.db.page
            print(f"Native hover switched={self.seen_hover}", flush=True)
            if not self.seen_hover:
                run("xdotool", "mouseup", "1")
                return False
            self.target_zone()
            return False

        def target_zone(self):
            ok, bounds = self.db_pane.container.compute_bounds(self.win)
            if not ok:
                raise RuntimeError("Target pane has no mapped bounds")
            scale = self.win.get_scale_factor()
            # Hover the lower edge so the native preview shows a bottom split.
            x = round((bounds.get_x() + bounds.get_width() * 0.50 + 5) * scale)
            y = round((bounds.get_y() + bounds.get_height() * 0.85 + 5) * scale)
            self.move_to(x, y, self.confirm_drop_zone)
            return False

        def confirm_drop_zone(self):
            preview = getattr(self.win, "tab_merge_preview", None)
            self.seen_zone = preview is not None and preview[0][1] == "down"
            print(f"Native bottom drop preview={self.seen_zone}", flush=True)
            GLib.timeout_add(1050, self.release)
            return False

        def release(self):
            run("xdotool", "mouseup", "1")
            GLib.timeout_add(400, self.check_moved)
            return False

        def check_moved(self):
            self.seen_move = (
                len(self.dev.panes) == 1
                and len(self.db.panes) == 2
                and self.db.pane_for_terminal(self.logs.terminal) is self.logs
                and self.logs.child_process is self.original_process
                and self.win.visible_terminal_page() is self.db.page
            )
            print(
                f"Native move={self.seen_move}; Development={len(self.dev.panes)}; Database={len(self.db.panes)}; same process={self.logs.child_process is self.original_process}",
                flush=True,
            )
            if not self.seen_move:
                return False
            GLib.timeout_add(1200, self.show_source)
            return False

        def show_source(self):
            self.move(self.dev.tab_label, self.select_source)
            return False

        def select_source(self):
            run("xdotool", "click", "1")
            GLib.timeout_add(450, self.check_source)
            return False

        def check_source(self):
            self.seen_source = (
                self.win.visible_terminal_page() is self.dev.page
                and len(self.dev.panes) == 1
            )
            print(f"Native source one pane visible={self.seen_source}", flush=True)
            GLib.timeout_add(950, self.show_destination)
            return False

        def show_destination(self):
            self.move(self.db.tab_label, self.select_destination)
            return False

        def select_destination(self):
            run("xdotool", "click", "1")
            GLib.timeout_add(400, self.check_destination)
            return False

        def check_destination(self):
            self.seen_destination = (
                self.win.visible_terminal_page() is self.db.page
                and len(self.db.panes) == 2
                and self.logs.child_process is self.original_process
            )
            print(
                f"Native destination two panes visible={self.seen_destination}; pid={self.logs.child_pid}",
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
                and self.seen_drag
                and self.seen_hover
                and self.seen_zone
                and self.seen_move
                and self.seen_source
                and self.seen_destination
                and len(self.dev.panes) == 1
                and len(self.db.panes) == 2
            )
            self.win.close()
            return False

    application = DemoApp()
    application.success = False
    application.run([])
    if not application.success:
        raise RuntimeError("Native capture or action failed")


def cap_duration(movie: Path) -> None:
    """Remove only surplus encoded tail frames when X11 capture runs slowly."""
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import Gst

    Gst.init(None)
    decoder = Gst.parse_launch(
        f'filesrc location="{movie}" ! matroskademux ! appsink name=s sync=false'
    )
    sink = decoder.get_by_name("s")
    decoder.set_state(Gst.State.PLAYING)
    sample = sink.emit("try-pull-sample", 5 * Gst.SECOND)
    valid, duration = decoder.query_duration(Gst.Format.TIME)
    if not valid or sample is None:
        decoder.set_state(Gst.State.NULL)
        raise RuntimeError("Cannot inspect captured stream")
    limit = round(FRAMES * Gst.SECOND / FPS)
    if duration <= limit + Gst.SECOND / FPS:
        decoder.set_state(Gst.State.NULL)
        return
    temporary = movie.with_name(movie.stem + "-trimmed.webm")
    mux = Gst.parse_launch(
        f'appsrc name=packets format=time is-live=false ! webmmux ! filesink location="{temporary}"'
    )
    source = mux.get_by_name("packets")
    source.set_property("caps", sample.get_caps())
    mux.set_state(Gst.State.PLAYING)
    try:
        while sample is not None:
            buffer = sample.get_buffer()
            if buffer.pts >= limit:
                break
            source.emit("push-buffer", buffer.copy())
            sample = sink.emit("try-pull-sample", 5 * Gst.SECOND)
        source.emit("end-of-stream")
        result = mux.get_bus().timed_pop_filtered(
            10 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS
        )
        if result is None or result.type == Gst.MessageType.ERROR:
            raise RuntimeError("Cannot remux captured stream")
    finally:
        mux.set_state(Gst.State.NULL)
        decoder.set_state(Gst.State.NULL)
    temporary.replace(movie)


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
    if any((out / name).exists() for name in ("move-split.webm", "move-split.png")):
        parser.error("Use a separate empty output directory")
    with tempfile.TemporaryDirectory(prefix="termia-move-demo-") as directory:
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
    cap_duration(out / "move-split.webm")
    run(
        "gst-launch-1.0",
        "-q",
        "filesrc",
        f"location={out / 'move-split.webm'}",
        "!",
        "decodebin",
        "!",
        "videoconvert",
        "!",
        "pngenc",
        "snapshot=true",
        "!",
        "filesink",
        f"location={out / 'move-split.png'}",
    )
    print(f"Rendered {WIDTH} × {HEIGHT} at {FPS} FPS: {out}")


if __name__ == "__main__":
    main()
