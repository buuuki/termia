# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local release notes, optional demonstrations, and profile acknowledgement."""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Thread

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

from . import __version__
from .about_version import about_version
from .config_io import atomic_write
from .dialog_actions import add_dialog_action_button, configure_dialog_content
from .dialog_window import DialogWindow

logger = logging.getLogger(__name__)
ASSETS = Path(__file__).resolve().parent / "assets" / "whats-new"
RELEASES_URL = "https://github.com/buuuki/termia/releases"
RELEASE_PATTERN = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)(?:\.[0-9]+)?)?")


@dataclass(frozen=True)
class Feature:
    title: str
    description: str
    clip: str | None = None
    clip_aspect: float = 1120 / 566
    illustration: str | None = None


@dataclass(frozen=True)
class ReleaseSummary:
    features: tuple[Feature, ...] = ()
    fixes: tuple[str, ...] = ()


PREVIEW_SUMMARY = ReleaseSummary(
    features=(
        Feature("whats_new_minimize", "whats_new_minimize_detail", "minimize", clip_aspect=1120 / 660),
        Feature("whats_new_lock", "whats_new_lock_detail", illustration="lock"),
        Feature("whats_new_move", "whats_new_move_detail", "move-split", clip_aspect=1120 / 660),
        Feature("whats_new_detach_tab", "whats_new_detach_tab_detail", "detach-tab", clip_aspect=1120 / 660),
        Feature("whats_new_detach_split", "whats_new_detach_split_detail", "detach-split", clip_aspect=1120 / 660),
        Feature("whats_new_fold", "whats_new_fold_detail", "fold-pane", clip_aspect=1120 / 660),
        Feature("whats_new_profiles", "whats_new_profiles_detail", illustration="profiles"),
        Feature("whats_new_status_actions", "whats_new_status_actions_detail"),
        Feature("whats_new_paste", "whats_new_paste_detail", illustration="paste"),
        Feature("whats_new_transfer", "whats_new_transfer_detail", illustration="transfer"),
        Feature("whats_new_snippets", "whats_new_snippets_detail"),
        Feature("whats_new_addons", "whats_new_addons_detail", illustration="addons"),
        Feature("whats_new_delete", "whats_new_delete_detail"),
    ),
    fixes=(
        "whats_new_failed_cleanup",
        "whats_new_redraw",
        "whats_new_sidebar_target",
        "whats_new_backup",
        "whats_new_visual_refinements",
        "whats_new_security",
    ),
)

# Set the exact version during approved release preparation. Development
# builds may still declare the previous release in termia.__version__.
ANNOUNCED_RELEASE: str | None = None
RELEASE_SUMMARIES: dict[str, ReleaseSummary] = {}


@dataclass(frozen=True)
class WhatsNew:
    version: str
    published: bool
    preview: bool
    summary: ReleaseSummary

    @classmethod
    def installed(cls, *, preview: bool = False) -> WhatsNew:
        version = __version__
        published = not preview and version == ANNOUNCED_RELEASE and bool(RELEASE_PATTERN.fullmatch(version))
        summary = RELEASE_SUMMARIES.get(version, ReleaseSummary()) if published else ReleaseSummary()
        if preview:
            summary = PREVIEW_SUMMARY
        return cls(version, published, preview, summary)

    @property
    def notes_url(self) -> str:
        if self.published:
            return f"{RELEASES_URL}/tag/v{self.version}"
        return RELEASES_URL

    def _marker(self, profile: Path) -> Path:
        return profile / f".whats-new-{self.version}"

    def should_show(self, profile: Path, *, writable: bool) -> bool:
        if self.preview:
            return True
        if not self.published or not writable:
            return False
        try:
            self._marker(profile).lstat()
        except FileNotFoundError:
            return True
        except OSError:
            logger.warning("Cannot read the release acknowledgement")
        return False

    def acknowledge(self, profile: Path) -> None:
        if self.published:
            try:
                atomic_write(self._marker(profile), b"")
            except OSError:
                logger.warning("Cannot save the release acknowledgement")


Translate = Callable[[str], str]


def ordered_features(features: tuple[Feature, ...]) -> tuple[Feature, ...]:
    """Put demonstrations first, preserving the order within each group."""
    return tuple(sorted(features, key=lambda feature: feature.clip is None))


def has_demo(feature: Feature) -> bool:
    return bool(feature.clip and any((ASSETS / f"{feature.clip}.{ext}").is_file() for ext in ("webm", "png")))


def screenshot_viewer(feature: Feature, t: Translate) -> Gtk.AspectFrame | None:
    """Display an optional native screenshot without any playback controls."""
    if feature.illustration is None:
        return None
    path = ASSETS / f"{feature.illustration}.png"
    if not path.is_file():
        return None
    try:
        texture = Gdk.Texture.new_from_filename(str(path))
    except GLib.Error:
        logger.warning("Cannot display What's new screenshot: %s", path.name)
        return None
    picture = Gtk.Picture(paintable=texture, can_shrink=True, hexpand=True)
    picture.set_content_fit(Gtk.ContentFit.CONTAIN)
    picture.set_alternative_text(t(feature.description))
    frame = Gtk.Frame(child=picture)
    frame.add_css_class("termia-whats-new-video-frame")
    aspect = Gtk.AspectFrame(ratio=texture.get_width() / texture.get_height(),
                             obey_child=False, child=frame, hexpand=True)
    aspect.set_name("whats-new-screenshot")
    return aspect


class DemoViewer(Gtk.Box):
    """Inline native media surface, with a packaged still as fallback."""

    def __init__(self, feature: Feature, t: Translate) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.stream: Gtk.MediaFile | None = None
        self.media_handlers: list[int] = []
        self.controls: Gtk.MediaControls | None = None
        self.video: Gtk.Picture | None = None
        picture = Gtk.Picture(can_shrink=True, hexpand=True, vexpand=True)
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        picture.set_alternative_text(t(feature.description))
        poster = ASSETS / f"{feature.clip}.png"
        if poster.is_file():
            picture.set_filename(str(poster))
        media = Gtk.Overlay(child=picture)
        # Outline the clip itself, not the letterboxed viewport around it.
        frame = Gtk.Frame(child=media)
        frame.add_css_class("termia-whats-new-video-frame")
        aspect = Gtk.AspectFrame(ratio=feature.clip_aspect, obey_child=False,
                                 child=frame, hexpand=True)
        self.append(aspect)

        movie = ASSETS / f"{feature.clip}.webm"
        if movie.is_file():
            stream = Gtk.MediaFile.new_for_filename(str(movie))
            self.stream = stream
            stream.set_muted(True)
            self.video = Gtk.Picture(paintable=stream, can_shrink=True,
                                     hexpand=True, vexpand=True, visible=False)
            self.video.set_content_fit(Gtk.ContentFit.CONTAIN)
            self.video.set_alternative_text(t(feature.description))
            media.add_overlay(self.video)
            self.controls = Gtk.MediaControls(media_stream=stream)
            self.append(self.controls)

            def show_video(*_args) -> None:
                ready = stream.is_prepared() and stream.has_video() and stream.get_error() is None
                self.video.set_visible(ready)
                self.controls.set_visible(stream.get_error() is None)

            for prop in ("prepared", "error"):
                self.media_handlers.append(stream.connect(f"notify::{prop}", show_video))
            show_video()
            self.connect("map", self._play)
        self.connect("unmap", lambda *_: self.stop())

    def _play(self, *_args) -> None:
        if self.stream is not None:
            self.stream.play()

    def stop(self) -> None:
        if self.stream is None:
            return
        stream = self.stream
        self.stream = None
        for handler in self.media_handlers:
            stream.disconnect(handler)
        self.media_handlers.clear()
        stream.pause()
        if self.controls is not None:
            self.controls.set_media_stream(None)
        if self.video is not None:
            self.video.set_paintable(None)


def build_dialog(
    parent: Gtk.Window, t: Translate, announcement: WhatsNew, on_dismiss: Callable[[], None],
) -> DialogWindow:
    title = t("whats_new_in_version")
    # Like UpdateDialog, let the window manager place this non-modal window in
    # front of its owner. A transient relationship does not disable parent input.
    # Do not attempt to position top-level windows explicitly on Wayland.
    dialog = DialogWindow(title=title.format(version=announcement.version),
                          application=parent.get_application(), transient_for=parent,
                          modal=False, destroy_with_parent=True)
    # Match the independent keybindings window lifecycle: Gtk's transient
    # destruction can wait for the owner object to be finalized, even after
    # its native surface has disappeared.
    owner_unrealize = parent.connect("unrealize", lambda *_: dialog.destroy())

    def release_owner_handler(*_args) -> None:
        if parent.handler_is_connected(owner_unrealize):
            parent.disconnect(owner_unrealize)

    dialog.connect("unrealize", release_owner_handler)
    dialog.set_default_size(870, 565)
    close = add_dialog_action_button(dialog, t("close"), Gtk.ResponseType.CLOSE)
    dialog.set_default_response(Gtk.ResponseType.CLOSE)
    dialog.set_focus(close)

    content = dialog.get_content_area()
    configure_dialog_content(content, spacing=12)
    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    release_heading = Gtk.Label(label=f"Termia {announcement.version}", xalign=0, hexpand=True)
    release_heading.add_css_class("title-3")
    header.append(release_heading)
    counts = Gtk.Label(label=t("whats_new_counts").format(
        features=len(announcement.summary.features), fixes=len(announcement.summary.fixes),
    ))
    counts.add_css_class("dim-label")
    header.append(counts)
    content.append(header)

    if announcement.preview:
        dialog_ref = dialog.weak_ref()

        def display_checkout(version: str) -> bool:
            window = dialog_ref()
            if window is not None and window.get_mapped():
                window.set_title(title.format(version=version))
                release_heading.set_text(f"Termia {version}")
            return GLib.SOURCE_REMOVE

        def lookup_checkout() -> None:
            version, _, _ = about_version()
            GLib.idle_add(display_checkout, version)

        def start_lookup(source: DialogWindow) -> None:
            source.disconnect(map_handler)
            Thread(target=lookup_checkout, name="termia-whats-new-version", daemon=True).start()

        map_handler = dialog.connect("map", start_lookup)
    else:
        content.append(Gtk.LinkButton(
            uri=announcement.notes_url, label=t("whats_new_notes"), halign=Gtk.Align.START,
        ))

    def label(parent_box: Gtk.Box, text: str, css_class: str = "") -> Gtk.Label:
        widget = Gtk.Label(label=text, xalign=0, wrap=True)
        if css_class:
            widget.add_css_class(css_class)
        parent_box.append(widget)
        return widget

    ordered = ordered_features(announcement.summary.features)
    current_demo: DemoViewer | None = None

    def stop_demo() -> None:
        nonlocal current_demo
        if current_demo is not None:
            current_demo.stop()
            current_demo = None

    def dismiss(source: DialogWindow, _response: int) -> None:
        source.disconnect(dismiss_handler)
        stop_demo()
        on_dismiss()
        source.destroy()

    dismiss_handler = dialog.connect("response", dismiss)
    dialog.connect("unmap", lambda *_: stop_demo())

    if not ordered and not announcement.summary.fixes:
        label(content, t("whats_new_missing"), "dim-label")
        return dialog

    # Native list selection and paned geometry replace nested disclosures.
    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True, vexpand=True)
    paned.set_position(284)
    paned.set_resize_start_child(False)
    paned.set_shrink_start_child(False)
    paned.set_shrink_end_child(False)
    content.append(paned)

    side = Gtk.ScrolledWindow(vexpand=True)
    side.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    side.set_min_content_width(250)
    paned.set_start_child(side)
    listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
    listing.set_name("whats-new-feature-list")
    listing.add_css_class("boxed-list")
    side.set_child(listing)

    detail_scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
    detail_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    detail_scroll.set_min_content_width(260)
    paned.set_end_child(detail_scroll)
    detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=12)
    detail.set_name("whats-new-inline-detail")
    detail_scroll.set_child(detail)

    def append_row(text: str, icon_name: str | None = None) -> None:
        row = Gtk.ListBoxRow()
        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        line.set_margin_top(4)
        line.set_margin_bottom(4)
        line.set_margin_start(10)
        line.set_margin_end(10)
        line.append(Gtk.Label(label=text, xalign=0, hexpand=True, wrap=True))
        if icon_name:
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.add_css_class("dim-label")
            line.append(icon)
        row.set_child(line)
        listing.append(row)

    for feature in ordered:
        append_row(t(feature.title), "media-playback-start-symbolic" if has_demo(feature) else None)
    if announcement.summary.fixes:
        append_row(t("whats_new_fix_count").format(count=len(announcement.summary.fixes)),
                   "emblem-ok-symbolic")

    def navigate(index: int) -> None:
        target = listing.get_row_at_index(index)
        if target is not None:
            listing.select_row(target)
            target.grab_focus()

    def show_selection(_list: Gtk.ListBox, selected: Gtk.ListBoxRow | None) -> None:
        nonlocal current_demo
        stop_demo()
        while (child := detail.get_first_child()) is not None:
            detail.remove(child)
        if selected is None:
            return
        index = selected.get_index()
        detail_scroll.get_vadjustment().set_value(0)
        if index == len(ordered):
            label(detail, t("whats_new_fixes"), "title-2")
            for fix in announcement.summary.fixes:
                label(detail, t(fix))
            return

        feature = ordered[index]
        navigation = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        heading = label(navigation, t(feature.title), "title-2")
        heading.set_hexpand(True)
        previous = Gtk.Button(icon_name="go-previous-symbolic", sensitive=index > 0)
        previous.set_tooltip_text(t("whats_new_previous"))
        previous.connect("clicked", lambda *_: navigate(index - 1))
        following = Gtk.Button(icon_name="go-next-symbolic", sensitive=index + 1 < len(ordered))
        following.set_tooltip_text(t("whats_new_next"))
        following.connect("clicked", lambda *_: navigate(index + 1))
        navigation.append(previous)
        navigation.append(Gtk.Label(label=f"{index + 1} / {len(ordered)}"))
        navigation.append(following)
        detail.append(navigation)
        label(detail, t(feature.description))
        if has_demo(feature):
            current_demo = DemoViewer(feature, t)
            detail.append(current_demo)
        elif (screenshot := screenshot_viewer(feature, t)) is not None:
            detail.append(screenshot)

    selection_handler = listing.connect("row-selected", show_selection)

    def release_selection_handler(*_args) -> None:
        # Removing the selected row during GTK disposal must not rebuild the
        # detail pane or touch an already released media stream.
        if listing.handler_is_connected(selection_handler):
            listing.disconnect(selection_handler)

    dialog.connect("unrealize", release_selection_handler)
    listing.select_row(listing.get_row_at_index(0))
    return dialog
