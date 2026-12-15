# SPDX-License-Identifier: GPL-3.0-or-later
"""Read authenticated profile sections. This layer has no destination or plugin runtime."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from .backup_jwe import decrypt_document
from .backup_selection import CATEGORIES, layout_references, required_by
from .config_io import connection_section_data, decoded_json_bytes
from .connection_import import FIELDS, import_index
from .constants import APP_THEMES, MAX_SPLIT_SEPARATOR_THICKNESS
from .i18n import LANGUAGES
from .keybindings import (
    DEFAULT_KEYBINDINGS,
    is_snippet_action,
    normalize_keybinding,
    validate_keybindings,
)
from .models import (
    DEFAULT_ANSI_PALETTE,
    AppSettings,
    ConnectionHistoryEvent,
    Note,
    NoteCategory,
    StatisticsSettings,
    StoreData,
    TerminalSettings,
)
from .notes_io import CURRENT_NOTES_SCHEMA_VERSION, notes_from_payload
from .plugin_preferences import PLUGIN_ID
from .session_commands import validated_ssh_host
from .session_snapshot import SESSION_SNAPSHOT_SCHEMA_VERSION
from .workspace_layout import normalized_workspace_tabs

BACKUP_SCHEMA_VERSION = 1
_SEPARATE_SETTINGS = {
    "connection_storage_mode", "keybindings", "split_focus_shortcuts_version",
    "statistics_enabled", "sftp_enabled",
}


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("Invalid or unsupported backup section")


def _version(section: dict, expected: int) -> None:
    _require(type(section.get("schema_version")) is int and section["schema_version"] == expected)


def _settings(section: dict) -> None:
    _require(section.keys() == {"app", "terminal"})
    app, terminal = section["app"], section["terminal"]
    for values, defaults in ((app, vars(AppSettings())), (terminal, vars(TerminalSettings()))):
        _require(isinstance(values, dict) and values.keys() <= defaults.keys())
        _require(all(type(value) is type(defaults[key]) for key, value in values.items()))
    _require(_SEPARATE_SETTINGS.isdisjoint(app))
    _require("theme" not in app or app["theme"] in APP_THEMES)
    _require("language" not in app or app["language"] in LANGUAGES)
    for name in ("connection_sidebar_width", "notes_sidebar_width"):
        _require(app.get(name, 0) >= 0)
    _require(6 <= terminal.get("font_size", 13) <= 72)
    _require(1 <= terminal.get("split_separator_thickness", 1) <= MAX_SPLIT_SEPARATOR_THICKNESS)
    if "ansi_palette" in terminal:
        palette = terminal["ansi_palette"]
        _require(len(palette) == len(DEFAULT_ANSI_PALETTE) and all(isinstance(color, str) for color in palette))
    themes = app.get("terminal_colors_by_theme", {})
    _require(themes.keys() <= set(APP_THEMES))
    for colors in themes.values():
        _require(isinstance(colors, dict) and colors.keys() <= {"foreground", "background"})
        _require(all(isinstance(value, str) for value in colors.values()))
    editor = app.get("notes_editor", {})
    types = {"font": str, "size": int, "foreground": str, "background": str, "visible": bool, "line_numbers": bool}
    _require(all(type(value) is types.get(key) for key, value in editor.items()))
    _require(6 <= editor.get("size", 12) <= 72)


def _notes(section: dict) -> tuple[list[Note], list[NoteCategory]]:
    _require(section.keys() == {"schema_version", "notes", "categories"})
    _version(section, CURRENT_NOTES_SCHEMA_VERSION)
    decoded_json_bytes(section)
    notes, categories = notes_from_payload(section)
    # Legacy normalization can merge distinct scopes or invent a missing category.
    # Empty timestamps alone may be filled in by the notes reader.
    for raw, note in zip(section["notes"], notes, strict=True):
        for name, value in raw.items():
            if name in {"created_at", "modified_at"} and value == "":
                continue
            _require(name in vars(note) and value == vars(note)[name])
    for raw, category in zip(section["categories"], categories, strict=True):
        _require(raw.items() <= vars(category).items())
    return notes, categories


def _statistics(section: dict) -> StatisticsSettings:
    _require(section.keys() == vars(StatisticsSettings()).keys())
    counts = section["server_connections"]
    _require(isinstance(counts, dict))
    _require(all(key.strip() and type(count) is int and count >= 0 for key, count in counts.items()))
    for name in ("connections", "completed_sessions"):
        _require(type(section[name]) is int and section[name] >= 0)
    for name in ("duration_total", "duration_min", "duration_max"):
        value = section[name]
        if name != "duration_min" or value is not None:
            _require(type(value) in (float, int) and value >= 0)
    return StatisticsSettings(**section)


def _history(section: dict) -> None:
    _require(section.keys() == {"events"})
    _require(isinstance(section["events"], list))
    seen = set()
    defaults = vars(ConnectionHistoryEvent())
    for event in section["events"]:
        _require(isinstance(event, dict) and event.keys() <= defaults.keys())
        _version(event, defaults["schema_version"])
        for key, value in event.items():
            if key == "duration_seconds":
                _require(value is None or (type(value) in (int, float) and value >= 0))
            else:
                _require(type(value) is type(defaults[key]))
        _require(bool(event.get("session_id")) and event.get("event") in {"started", "ended"})
        _require(bool(event.get("event_id")) and event["event_id"] not in seen)
        seen.add(event["event_id"])


def _connections(categories: dict) -> StoreData:
    payload = {}
    for name, keys in FIELDS.items():
        if name in categories:
            section = categories[name]
            _require(section.keys() == set(keys))
            payload.update(section)
    if not payload:
        return StoreData()
    decoded_json_bytes(payload)
    data = connection_section_data(payload)
    for server in data.servers:
        validated_ssh_host(server.host, server.user, server.port)
    if data.servers or data.local_terminals:
        # Only terminal profiles need the layout registry, which also loads GDK.
        from .terminal_config import normalize_split_layout

        for records in (data.servers, data.local_terminals):
            _require(all(normalize_split_layout(item.split_layout) == item.split_layout for item in records))
    # The legacy readers tolerate omissions and can discard malformed values.
    # A new backup must preserve each supplied snippet and workspace field.
    for name in ("snippets", "workspaces"):
        for raw, record in zip(payload.get(name, []), getattr(data, name), strict=True):
            _require(raw.items() <= vars(record).items())
    if "snippet_categories" in payload:
        _require(payload["snippet_categories"] == data.snippet_categories)
    return data


def read_profile_backup(
    path: Path, password: str | None, *, validate_retron: Callable[[dict], object] | None = None,
) -> dict[str, dict]:
    """Return only the categories present in a v1 backup, including explicit empty ones."""
    document = decrypt_document(path, password)
    _require(document.keys() == {"schema_version", "categories"})
    _version(document, BACKUP_SCHEMA_VERSION)
    sections = document["categories"]
    _require(isinstance(sections, dict) and bool(sections) and sections.keys() <= CATEGORIES)
    _require(all(isinstance(section, dict) for section in sections.values()))
    data = _connections(sections)
    tabs = None
    if "notes" in sections:
        data.notes, data.note_categories = _notes(sections["notes"])
    if "settings" in sections:
        _settings(sections["settings"])
    if "keybindings" in sections:
        bindings = sections["keybindings"]
        _require(all(
            (key in DEFAULT_KEYBINDINGS or is_snippet_action(key))
            and isinstance(value, str) and (not value or normalize_keybinding(value))
            for key, value in bindings.items()
        ))
        validate_keybindings(bindings)
        data.app.keybindings = bindings
    if "plugins" in sections:
        _require(all(
            PLUGIN_ID.fullmatch(key) and type(value) is bool
            for key, value in sections["plugins"].items()
        ))
    if "history" in sections:
        _history(sections["history"])
    if "statistics" in sections:
        data.statistics = _statistics(sections["statistics"])
    if "last_session" in sections:
        session = sections["last_session"]
        _require(session.keys() == {"schema_version", "tabs"})
        _version(session, SESSION_SNAPSHOT_SCHEMA_VERSION)
        tabs = session["tabs"]
        _require(isinstance(tabs, list) and normalized_workspace_tabs(tabs) == tabs)
    if "retron" in sections:
        if validate_retron is None:
            raise ValueError("Retron validation is unavailable")
        validate_retron(sections["retron"])

    index, unavailable = import_index(data)
    _require(not unavailable)
    for tab in tabs or ():
        for field, identifier in layout_references(tab["layout"]):
            _require(identifier in index[field])
    available = set(sections)
    required_by(data, available, available, last_session=tabs)
    return sections
