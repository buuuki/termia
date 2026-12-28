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

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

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


@dataclass(frozen=True)
class ReleaseSummary:
    features: tuple[Feature, ...] = ()
    fixes: tuple[str, ...] = ()


PREVIEW_SUMMARY = ReleaseSummary(
    features=(
        Feature("whats_new_minimize", "whats_new_minimize_detail", "minimize"),
        Feature("whats_new_lock", "whats_new_lock_detail"),
        Feature("whats_new_move", "whats_new_move_detail", "move-split"),
        Feature("whats_new_detach_tab", "whats_new_detach_tab_detail", "detach-tab"),
        Feature("whats_new_detach_split", "whats_new_detach_split_detail", "detach-split"),
        Feature("whats_new_profiles", "whats_new_profiles_detail"),
        Feature("whats_new_paste", "whats_new_paste_detail"),
        Feature("whats_new_transfer", "whats_new_transfer_detail"),
        Feature("whats_new_snippets", "whats_new_snippets_detail"),
        Feature("whats_new_addons", "whats_new_addons_detail"),
        Feature("whats_new_delete", "whats_new_delete_detail"),
    ),
    fixes=(
        "whats_new_failed_cleanup",
        "whats_new_redraw",
        "whats_new_sidebar_target",
        "whats_new_backup",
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


class DemoExpander(Gtk.Expander):
    """Load media only while this feature's disclosure is open."""

    def __init__(self, feature: Feature, t: Translate, viewport: Gtk.Adjustment, inset: int) -> None:
        super().__init__(label=t("whats_new_watch"))
        self.feature = feature
        self.t = t
        self.viewport = viewport
        self.inset = inset
        self.stream = None
        self.media_handlers = []
        self.width_handler = None
        self.connect("notify::expanded", self._toggle)
        self.connect("unmap", lambda *_: self.set_expanded(False))

    def _toggle(self, *_args) -> None:
        if not self.get_expanded():
            if self.width_handler is not None:
                self.viewport.disconnect(self.width_handler)
                self.width_handler = None
            if self.stream is not None:
                for handler in self.media_handlers:
                    self.stream.disconnect(handler)
                self.media_handlers.clear()
                self.stream.pause()
                self.stream = None
            self.set_child(None)
            self.set_label(self.t("whats_new_watch"))
            return

        self.set_label(self.t("whats_new_hide"))
        poster = ASSETS / f"{self.feature.clip}.png"
        picture = Gtk.Picture(can_shrink=True, hexpand=True)
        picture.set_alternative_text(self.t(self.feature.description))
        if poster.is_file():
            picture.set_filename(str(poster))
        media = Gtk.Overlay(child=picture, margin_top=6)
        self.set_child(media)

        def fit_width(*_args) -> None:
            width = max(1, self.viewport.get_page_size() - self.inset)
            media.set_size_request(-1, round(width * 566 / 1120))

        self.width_handler = self.viewport.connect("notify::page-size", fit_width)
        fit_width()
        movie = ASSETS / f"{self.feature.clip}.webm"
        if movie.is_file():
            stream = Gtk.MediaFile.new_for_filename(str(movie))
            self.stream = stream
            stream.set_muted(True)
            video = Gtk.Video(media_stream=stream, autoplay=True, visible=False)
            media.add_overlay(video)

            def show_video(*_args) -> None:
                video.set_visible(stream.is_prepared() and stream.has_video() and stream.get_error() is None)

            for prop in ("prepared", "error"):
                self.media_handlers.append(stream.connect(f"notify::{prop}", show_video))
            show_video()


def build_dialog(
    parent: Gtk.Window, t: Translate, announcement: WhatsNew, on_dismiss: Callable[[], None],
) -> DialogWindow:
    title = t("whats_new_in_version")
    dialog = DialogWindow(title=title.format(version=announcement.version),
                          transient_for=parent, modal=True, destroy_with_parent=True)
    dialog.set_default_size(710, 744)
    close = add_dialog_action_button(dialog, t("close"), Gtk.ResponseType.CLOSE)
    dialog.set_default_response(Gtk.ResponseType.CLOSE)

    def dismiss(source: DialogWindow, _response: int) -> None:
        source.disconnect(dismiss_handler)
        on_dismiss()
        source.destroy()

    dismiss_handler = dialog.connect("response", dismiss)
    dialog.set_focus(close)

    scroller = Gtk.ScrolledWindow(vexpand=True)
    scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    dialog.get_content_area().append(scroller)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    configure_dialog_content(content, spacing=12)
    scroller.set_child(content)

    def label(text: str, css_class: str = "") -> Gtk.Label:
        widget = Gtk.Label(label=text, xalign=0, wrap=True)
        if css_class:
            widget.add_css_class(css_class)
        content.append(widget)
        return widget

    if announcement.preview:
        dialog_ref = dialog.weak_ref()

        def display_checkout(version: str) -> bool:
            window = dialog_ref()
            if window is not None and window.get_mapped():
                window.set_title(title.format(version=version))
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

    label(t("whats_new_features"), "heading")
    features = announcement.summary.features
    for feature in features:
        entry = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_label = Gtk.Label(label=t(feature.title), xalign=0, wrap=True)
        title_label.add_css_class("heading")
        entry.append(title_label)
        entry.append(Gtk.Label(label=t(feature.description), xalign=0, wrap=True))
        if feature.clip and any((ASSETS / f"{feature.clip}.{ext}").is_file() for ext in ("webm", "png")):
            inset = content.get_margin_start() + content.get_margin_end()
            entry.append(DemoExpander(feature, t, scroller.get_hadjustment(), inset))
        content.append(entry)
    if not features:
        label(t("whats_new_missing"), "dim-label")

    label(t("whats_new_fixes"), "heading")
    for fix in announcement.summary.fixes:
        label(t(fix))
    if not announcement.summary.fixes:
        label(t("whats_new_missing"), "dim-label")
    return dialog
