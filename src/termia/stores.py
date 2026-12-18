# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import fcntl
import json
import os
import re
import time
from bisect import bisect_left, insort
from collections.abc import Callable, Iterable
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from .config_io import (
    CONNECTION_STORAGE_ENCRYPTED,
    CONNECTION_STORAGE_MODES,
    CONNECTION_STORAGE_PLAIN,
    InvalidMasterPasswordError,
    MissingMasterPasswordError,
    StorageLimitError,
    atomic_write,
    connection_records,
    connection_storage_mode_from_payload,
    connections_payload,
    decoded_connections_payload,
    encode_connections_payload,
    parse_storage_json,
    read_raw_connections_payload,
    resolve_write_path,
    snippets_from_payload,
    storage_json_bytes,
    workspaces_from_payload,
    write_connections_file,
)
from .connection_import import (
    FIELDS,
    ConnectionImport,
    ImportRevision,
    ImportTargetChanged,
)
from .constants import (
    APP_THEMES,
    DARK_GLOW_SURFACE_COLOR,
    DATA_FILE,
    DEFAULT_DARK_GLOW_BORDER_COLOR,
    DEFAULT_NOTES_EDITOR_BACKGROUND,
    DEFAULT_NOTES_EDITOR_FOREGROUND,
    DEFAULT_PROMPT_COLOR,
    DEFAULT_SPLIT_SEPARATOR_COLOR,
    DEFAULT_SPLIT_SEPARATOR_THICKNESS,
    DEFAULT_TERMINAL_BACKGROUND,
    DEFAULT_TERMINAL_FONT_FAMILY,
    DEFAULT_TERMINAL_FOREGROUND,
    HISTORY_FILE,
    INSTANCE_LOCK_FILE,
    LEGACY_DATA_FILE,
    MAX_SPLIT_SEPARATOR_THICKNESS,
    NOTES_FILE,
    SETTINGS_FILE,
    STATISTICS_FILE,
    TERMINAL_PALETTES,
)
from .debug import log_lock_failure, log_startup_context, log_store_state
from .i18n import LANGUAGES, detect_system_language
from .keybindings import (
    KeybindingError,
    is_snippet_action,
    merge_keybindings,
    normalize_keybindings,
    snippet_action,
    validate_keybindings,
)
from .migrations import (
    CURRENT_SCHEMA_VERSION,
    migrate_app_settings_payload,
    migrate_connections_payload,
    migrate_embedded_settings_payload,
    migrate_embedded_statistics_payload,
    migrate_history_event_payload,
    migrate_legacy_terminal_settings,
    migrate_settings_payload,
    migrate_statistics_payload,
)
from .models import (
    DEFAULT_ANSI_PALETTE,
    AppSettings,
    CommandSnippet,
    ConnectionHistoryEntry,
    ConnectionHistoryEvent,
    Group,
    LocalTerminalProfile,
    Note,
    NoteCategory,
    Server,
    StatisticsSettings,
    StoreData,
    TerminalAppearance,
    TerminalSettings,
    Workspace,
)
from .notes import (
    NoteError,
    normalize_note,
    normalized_note_categories,
    note_category_move_allowed,
    note_category_name,
    timestamp_now,
)
from .notes_io import decode_notes_payload, notes_from_payload
from .notes_store import NotesFileStore
from .profile_migration import migrate_data_file
from .profile_transaction import (
    FileRevision,
    ProfileRecoveryError,
    ProfileTransaction,
    file_revision,
    saved_file_revision,
)
from .snippets import (
    SnippetError,
    normalize_snippet,
    normalized_categories,
    snippet_target_exists,
)
from .terminal_appearances import find_terminal_appearance, valid_terminal_appearance
from .terminal_config import normalize_split_layout
from .ui_state import TerminalPane, TerminalSession


class ReadOnlyStoreError(RuntimeError):
    pass


class MasterPasswordRollbackError(RuntimeError):
    pass


class UnchangedMasterPasswordError(ValueError):
    pass


class InstanceWriteLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.handle = None
        self.read_only = False
        self.acquire()

    def acquire(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = self.path.open("a+", encoding="utf-8")
        except OSError:
            self.read_only = True
            log_lock_failure(self.path, "open-failed")
            return
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            self.read_only = True
            try:
                holder = self.path.read_text(encoding="utf-8").strip() or "unknown"
            except OSError:
                holder = "unknown"
            log_lock_failure(self.path, f"already-locked holder_pid={holder}")
            return
        handle.seek(0)
        handle.truncate(0)
        handle.write(f"{os.getpid()}\n")
        handle.flush()
        self.handle = handle

    def close(self) -> None:
        if self.handle is None:
            return
        try:
            fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self.handle.close()
        self.handle = None


class StatisticsStore:
    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        self.path = path
        self.read_only = read_only
        self.data = StatisticsSettings()
        self.recovery_messages: list[str] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Statistics file must contain a JSON object.")
            payload, _ = migrate_statistics_payload(payload)
            fields = StatisticsSettings.__dataclass_fields__
            self.data = StatisticsSettings(**{key: value for key, value in payload.items() if key in fields})
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            backup = backup_invalid_file(self.path, self.read_only)
            self.recovery_messages.append(str(backup or self.path))

    def save(self) -> None:
        if self.read_only:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"schema_version": CURRENT_SCHEMA_VERSION, **asdict(self.data)}, indent=2),
            encoding="utf-8",
        )
        self.path.chmod(0o600)


class ConnectionHistoryStore:
    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        self.path = path
        self.read_only = read_only
        self._entries_by_id: dict[str, ConnectionHistoryEntry] = {}
        self._entry_order: list[tuple[str, str]] = []
        self.recovery_messages: list[str] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            with self.path.open(encoding="utf-8") as history:
                for raw_line in history:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        payload = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(payload, dict):
                        continue
                    payload, _ = migrate_history_event_payload(payload)
                    fields = ConnectionHistoryEvent.__dataclass_fields__
                    event = ConnectionHistoryEvent(**{key: value for key, value in payload.items() if key in fields})
                    entry = self._entries_by_id.get(event.session_id)
                    if entry is None:
                        entry = ConnectionHistoryEntry(session_id=event.session_id)
                        self._entries_by_id[event.session_id] = entry
                    self._merge_event(entry, event)
        except OSError:
            self._entries_by_id.clear()
            self.recovery_messages.append(str(self.path))
            return
        self._entry_order = sorted(self.sort_key(entry) for entry in self._entries_by_id.values())

    @property
    def entries(self) -> list[ConnectionHistoryEntry]:
        return [self._entries_by_id[session_id] for _timestamp, session_id in reversed(self._entry_order)]

    @staticmethod
    def _merge_event(entry: ConnectionHistoryEntry, event: ConnectionHistoryEvent) -> None:
        if event.kind:
            entry.kind = event.kind
        if event.title:
            entry.title = event.title
        if event.server_id:
            entry.server_id = event.server_id
        if event.server_name:
            entry.server_name = event.server_name
        if event.host:
            entry.host = event.host
        if event.port:
            entry.port = event.port
        if event.user:
            entry.user = event.user
        if event.event == "started":
            if event.timestamp:
                entry.started_at = event.timestamp
            elif event.started_at:
                entry.started_at = event.started_at
        elif event.event == "ended":
            if event.started_at:
                entry.started_at = event.started_at
            elif event.timestamp and not entry.started_at:
                entry.started_at = event.timestamp
            if event.ended_at:
                entry.ended_at = event.ended_at
            elif event.timestamp:
                entry.ended_at = event.timestamp
            if event.result:
                entry.result = event.result
            if event.duration_seconds is not None:
                entry.duration_seconds = event.duration_seconds
            if event.detail:
                entry.detail = event.detail

    def sort_key(self, entry: ConnectionHistoryEntry) -> tuple[str, str]:
        return (entry.ended_at or entry.started_at, entry.session_id)

    def _update_entry(self, event: ConnectionHistoryEvent) -> None:
        entry = self._entries_by_id.get(event.session_id)
        if entry is None:
            entry = ConnectionHistoryEntry(session_id=event.session_id)
            self._entries_by_id[event.session_id] = entry
        else:
            previous_key = self.sort_key(entry)
            self._entry_order.pop(bisect_left(self._entry_order, previous_key))
        self._merge_event(entry, event)
        insort(self._entry_order, self.sort_key(entry))

    def append_event(self, event: ConnectionHistoryEvent) -> bool:
        return self.append_events([event])

    def append_events(self, events: list[ConnectionHistoryEvent]) -> bool:
        if self.read_only:
            return False
        if not events:
            return True
        payload = "".join(
            json.dumps(asdict(event), ensure_ascii=False, separators=(",", ":")) + "\n"
            for event in events
        ).encode("utf-8")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(self.path, os.O_APPEND | os.O_CREAT | os.O_RDWR, 0o600)
            with os.fdopen(descriptor, "a+b", buffering=0) as handle:
                os.fchmod(handle.fileno(), 0o600)
                offset = handle.seek(0, os.SEEK_END)
                if offset:
                    handle.seek(-1, os.SEEK_END)
                    if handle.read(1) != b"\n":
                        payload = b"\n" + payload
                try:
                    if handle.write(payload) != len(payload):
                        raise OSError("Incomplete history write")
                except OSError:
                    handle.truncate(offset)
                    raise
        except OSError:
            self.recovery_messages.append(str(self.path))
            return False
        for event in events:
            self._update_entry(event)
        return True

    def clear(self) -> None:
        if self.read_only:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text("", encoding="utf-8")
            self.path.chmod(0o600)
        except OSError:
            self.recovery_messages.append(str(self.path))
            return
        self._entries_by_id.clear()
        self._entry_order.clear()

    def finalize_unfinished_entries(self, *, timestamp: str | None = None) -> int:
        """Close records left open by an earlier Termia process."""
        if self.read_only:
            return 0
        ended_at = timestamp or datetime.now().astimezone().isoformat(timespec="seconds")
        events = [
            ConnectionHistoryEvent(
                event_id=str(uuid4()),
                session_id=entry.session_id,
                kind=entry.kind,
                event="ended",
                timestamp=ended_at,
                started_at=entry.started_at,
                ended_at=ended_at,
                result="interrupted",
                title=entry.title,
                server_id=entry.server_id,
                server_name=entry.server_name,
                host=entry.host,
                port=entry.port,
                user=entry.user,
            )
            for entry in self.entries if entry.started_at and not entry.ended_at
        ]
        return len(events) if self.append_events(events) else 0

    def _event_payload(
        self,
        session: TerminalSession | TerminalPane,
        kind: str,
        event: str,
        timestamp: str,
        *,
        result: str = "",
        duration_seconds: float | None = None,
        detail: str = "",
    ) -> ConnectionHistoryEvent:
        return ConnectionHistoryEvent(
            event_id=str(uuid4()),
            session_id=session.id,
            kind=kind,
            event=event,
            timestamp=timestamp,
            started_at=session.history_started_at or timestamp,
            ended_at=timestamp if event == "ended" else "",
            result=result,
            duration_seconds=duration_seconds,
            title=session.history_title or session.title,
            server_id=session.server_id or "",
            server_name=session.history_server_name,
            host=session.history_host,
            port=session.history_port,
            user=session.history_user,
            detail=detail,
        )

    def record_start(
        self,
        session: TerminalSession | TerminalPane,
        kind: str,
        *,
        server: Server | None = None,
    ) -> None:
        if self.read_only or session.history_start_recorded:
            return
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        if self.append_event(self._event_payload(session, kind, "started", timestamp)):
            session.history_start_recorded = True
            session.history_kind = kind
            session.history_started_at = timestamp
            session.history_title = session.title
            session.history_server_name = server.name if server is not None else session.title
            session.history_host = server.host if server is not None else ""
            session.history_user = server.user if server is not None else ""
            session.history_port = server.port if server is not None else 0

    def record_end(
        self,
        session: TerminalSession | TerminalPane,
        result: str,
        *,
        detail: str = "",
    ) -> None:
        self.record_ends(((session, result),), detail=detail)

    def record_ends(
        self, sessions: Iterable[tuple[TerminalSession | TerminalPane, str]], *, detail: str = "",
    ) -> None:
        if self.read_only:
            return
        pending = {}
        for session, result in sessions:
            if session.history_start_recorded and not session.history_end_recorded:
                pending.setdefault(session.id, (session, result))
        if not pending:
            return
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        now = time.monotonic()
        events = [
            self._event_payload(
                session, session.history_kind, "ended", timestamp,
                result=result, duration_seconds=max(0.0, now - session.started_at), detail=detail,
            )
            for session, result in pending.values()
        ]
        if self.append_events(events):
            for session, _result in pending.values():
                session.history_end_recorded = True

    def recent_server_ids(self, limit: int = 10) -> list[str]:
        ids: list[str] = []
        seen: set[str] = set()
        for _timestamp, session_id in reversed(self._entry_order):
            entry = self._entries_by_id[session_id]
            if entry.server_id and entry.server_id not in seen:
                seen.add(entry.server_id)
                ids.append(entry.server_id)
            if len(ids) >= limit:
                break
        return ids


class SettingsStore:
    # These choices belong to this installation, including when a user imports
    # a raw settings.json containing an old storage mode.
    LOCAL_FIELDS = (
        "connection_storage_mode", "statistics_enabled", "sftp_enabled", "debug_enabled",
        "send_password_shortcut", "send_password_enter",
    )

    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        self.path = path
        self.read_only = read_only
        self.app = normalize_app_settings(AppSettings())
        self.terminal = TerminalSettings()
        self.recovery_messages: list[str] = []
        self.load()

    def load(self) -> None:
        self.revision = saved_file_revision(self.path)
        if not self.path.exists():
            apply_terminal_theme_colors(self.app, self.terminal)
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Settings file must contain a JSON object.")
            self.app, self.terminal = self.decode(payload)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            backup = backup_invalid_file(self.path, self.read_only)
            if backup is not None:
                self.revision = (None, None)
            self.recovery_messages.append(str(backup or self.path))

        apply_terminal_theme_colors(self.app, self.terminal)

    def save(self, *, before_replace: Callable[[], None] | None = None) -> None:
        if self.read_only:
            return
        contents = self.serialize(self.app, self.terminal)
        atomic_write(self.path.resolve(), contents, before_replace=before_replace)
        self.revision = saved_file_revision(self.path, contents)

    @staticmethod
    def decode(payload: dict, *, importing: bool = False) -> tuple[AppSettings, TerminalSettings]:
        payload, _ = migrate_settings_payload(payload)
        values, _ = migrate_app_settings_payload(payload.get("app", {}))
        app = AppSettings(**{k: v for k, v in values.items() if k in AppSettings.__dataclass_fields__})
        terminal = TerminalSettings(**payload.get("terminal", {}))
        if importing:
            for model in (app, terminal):
                defaults = vars(type(model)())
                if any(type(value) is not type(defaults[key]) for key, value in vars(model).items()):
                    raise ValueError("Invalid preference type")
            if (app.theme not in APP_THEMES or app.language not in LANGUAGES
                    or not 6 <= terminal.font_size <= 72
                    or len(terminal.ansi_palette) != len(DEFAULT_ANSI_PALETTE)
                    or not all(isinstance(color, str) for color in terminal.ansi_palette)
                    or any(not 0 <= width <= 2**31 - 1 for width in (
                        app.connection_sidebar_width, app.notes_sidebar_width,
                    ))):
                raise ValueError("Invalid preference value")
        return normalize_app_settings(app), normalize_terminal_settings(
            terminal, migrate_legacy_colors=not bool(app.terminal_colors_by_theme),
        )

    @classmethod
    def portable(cls, data: StoreData, *, snippets: bool) -> dict:
        app = asdict(data.app)
        for key in cls.LOCAL_FIELDS:
            del app[key]
        app["keybindings"].pop("send_password", None)
        if not snippets:
            app["keybindings"] = {k: v for k, v in app["keybindings"].items() if not is_snippet_action(k)}
        return {"schema_version": CURRENT_SCHEMA_VERSION, "app": app, "terminal": asdict(data.terminal)}

    @classmethod
    def imported(cls, data: StoreData, payload: dict, *, snippets: bool) -> StoreData:
        if not all(isinstance(payload.get(key, {}), dict) for key in ("app", "terminal")):
            raise ValueError("Invalid preferences")
        # Legacy migration consults existing shortcuts when assigning split focus.
        # The imported password binding must never influence that choice.
        incoming = payload.get("app", {})
        bindings = incoming.get("keybindings", {})
        if not isinstance(bindings, dict) or not all(isinstance(value, str) for value in bindings.values()):
            raise TypeError("Invalid keybindings")
        bindings = {**bindings, "send_password": data.app.keybindings.get("send_password", "")}
        safe = {**payload, "app": {**incoming, "keybindings": bindings}}
        app, terminal = cls.decode(safe, importing=True)
        for key in cls.LOCAL_FIELDS:
            setattr(app, key, getattr(data.app, key))
        if not snippets:
            app.keybindings = {k: v for k, v in app.keybindings.items() if not is_snippet_action(k)}
            app.keybindings.update({k: v for k, v in data.app.keybindings.items() if is_snippet_action(k)})
        validate_keybindings(app.keybindings)
        apply_terminal_theme_colors(app, terminal)
        return replace(data, app=app, terminal=terminal)

    @staticmethod
    def serialize(app: AppSettings, terminal: TerminalSettings) -> bytes:
        remember_terminal_theme_colors(app, terminal)
        payload = {
            "schema_version": CURRENT_SCHEMA_VERSION,
            "app": asdict(app),
            "terminal": asdict(terminal),
        }
        return json.dumps(payload, indent=2).encode("utf-8")


def backup_invalid_file(path: Path, read_only: bool = False) -> Path | None:
    if not path.exists() or read_only:
        return None
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.invalid-{timestamp}")
    suffix = 1
    while backup.exists():
        backup = path.with_name(f"{path.name}.invalid-{timestamp}-{suffix}")
        suffix += 1
    try:
        path.replace(backup)
    except OSError:
        return None
    return backup


def normalize_app_settings(app: AppSettings) -> AppSettings:
    for field in ("connection_sidebar_width", "notes_sidebar_width"):
        width = getattr(app, field)
        setattr(app, field, width if type(width) is int and width >= 0 else 280)
    app.dark_glow_border_color = normalize_dark_glow_border_color(app.dark_glow_border_color)
    app.confirm_multiline_paste = app.confirm_multiline_paste is not False
    app.copy_on_selection = app.copy_on_selection is True
    app.keybindings = normalize_keybindings(app.keybindings)
    values = app.notes_editor if isinstance(app.notes_editor, dict) else {}
    size = values.get("size", 12)
    app.notes_editor = {
        "font": values.get("font") if isinstance(values.get("font"), str) else "",
        "size": max(6, min(size, 72)) if isinstance(size, int) and not isinstance(size, bool) else 12,
        "foreground": normalize_css_color(
            values.get("foreground", ""), DEFAULT_NOTES_EDITOR_FOREGROUND
        ) if isinstance(values.get("foreground", ""), str) else DEFAULT_NOTES_EDITOR_FOREGROUND,
        "background": normalize_css_color(
            values.get("background", ""), DEFAULT_NOTES_EDITOR_BACKGROUND
        ) if isinstance(values.get("background", ""), str) else DEFAULT_NOTES_EDITOR_BACKGROUND,
        "visible": values.get("visible") if isinstance(values.get("visible"), bool) else True,
        "line_numbers": values.get("line_numbers") if isinstance(values.get("line_numbers"), bool) else True,
    }
    return app


def normalize_dark_glow_border_color(value: object) -> str:
    if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value.strip()):
        return value.strip().upper()
    return DEFAULT_DARK_GLOW_BORDER_COLOR


def normalize_terminal_settings(
    terminal: TerminalSettings, *, migrate_legacy_colors: bool = True,
) -> TerminalSettings:
    terminal, _ = migrate_legacy_terminal_settings(terminal, migrate_legacy_colors=migrate_legacy_colors)
    terminal.split_separator_thickness = max(
        1,
        min(
            terminal.split_separator_thickness or DEFAULT_SPLIT_SEPARATOR_THICKNESS,
            MAX_SPLIT_SEPARATOR_THICKNESS,
        ),
    )
    terminal.split_separator_color = normalize_css_color(
        terminal.split_separator_color,
        DEFAULT_SPLIT_SEPARATOR_COLOR,
    )
    return terminal


def normalize_css_color(value: str, default: str) -> str:
    color = value.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{3,8}", color):
        return color
    if re.fullmatch(r"rgba?\([0-9., %]+\)", color):
        return color
    return default


def normalize_terminal_theme_colors(app: AppSettings, terminal: TerminalSettings) -> None:
    """Seed theme defaults while preserving saved foreground/background pairs."""
    saved = app.terminal_colors_by_theme
    saved = saved if isinstance(saved, dict) else {}
    legacy = {
        "foreground": DEFAULT_TERMINAL_FOREGROUND,
        "background": DEFAULT_TERMINAL_BACKGROUND,
    }
    for key, default in legacy.items():
        value = getattr(terminal, key)
        legacy[key] = normalize_css_color(value, default) if isinstance(value, str) else default
    solarized_foreground = TERMINAL_PALETTES["Solarized"][0]
    normalized = {}
    for theme in APP_THEMES:
        defaults = (
            {"foreground": solarized_foreground, "background": DARK_GLOW_SURFACE_COLOR}
            if theme == "dark_glow" else legacy
        )
        values = saved.get(theme)
        values = values if isinstance(values, dict) else {}
        normalized[theme] = {
            key: normalize_css_color(values[key], default)
            if isinstance(values.get(key), str) else default
            for key, default in defaults.items()
        }
    app.terminal_colors_by_theme = normalized


def remember_terminal_theme_colors(app: AppSettings, terminal: TerminalSettings) -> None:
    normalize_terminal_theme_colors(app, terminal)
    theme = app.theme if app.theme in APP_THEMES else "system"
    app.terminal_colors_by_theme[theme] = {
        "foreground": normalize_css_color(terminal.foreground, DEFAULT_TERMINAL_FOREGROUND),
        "background": normalize_css_color(terminal.background, DEFAULT_TERMINAL_BACKGROUND),
    }


def apply_terminal_theme_colors(app: AppSettings, terminal: TerminalSettings) -> None:
    normalize_terminal_theme_colors(app, terminal)
    theme = app.theme if app.theme in APP_THEMES else "system"
    colors = app.terminal_colors_by_theme[theme]
    terminal.foreground = colors["foreground"]
    terminal.background = colors["background"]


class ConnectionStore:
    def __init__(
        self,
        path: Path,
        settings_path: Path = SETTINGS_FILE,
        statistics_path: Path = STATISTICS_FILE,
        lock_path: Path = INSTANCE_LOCK_FILE,
        history_path: Path = HISTORY_FILE,
        notes_path: Path | None = None,
    ) -> None:
        self.instance_lock = InstanceWriteLock(lock_path)
        self._read_only = self.instance_lock.read_only
        self.connection_limit_error = False
        self.invalid_connection_records = False
        self._connection_load_failed = False
        notes_path = notes_path if notes_path is not None else path.with_name(NOTES_FILE.name)

        def transactions_for(target: Path):
            return (
                ProfileTransaction(target.with_name(f".{target.name}.password-change"), target, notes_path),
                ProfileTransaction(
                    target.with_name(f".{target.name}.configuration-change"), target, notes_path, settings_path,
                ),
            )

        try:
            pending = path.with_name(".profile-restore")
            if pending.exists() or pending.is_symlink():
                raise ProfileRecoveryError("Interrupted full-profile restore.")
            if path.name == DATA_FILE.name:
                old = path.with_name(LEGACY_DATA_FILE.name)

                def present(target: Path) -> bool:
                    # An interrupted transaction can exist even without a data file.
                    paths = [target, *(tx.path for tx in transactions_for(target))]
                    return any(file_revision(p, follow=False) is not None for p in paths)

                if present(old):
                    if present(path):
                        raise ProfileRecoveryError("Both legacy and current profile data exist.")
                    if self._read_only:
                        path = old
                    else:
                        for transaction in transactions_for(old):
                            transaction.restore()
                        if file_revision(old, follow=False) is not None:
                            try:
                                migrate_data_file(
                                    old, path, notes=notes_path, settings=settings_path, statistics=statistics_path,
                                )
                            except StorageLimitError:
                                # Keep the existing size warning and prevent any profile writes.
                                self.connection_limit_error = True
                                path = old
        except (OSError, ValueError) as error:
            self.instance_lock.close()
            raise ProfileRecoveryError("Cannot migrate profile data.") from error
        self.path = path
        self.password_change, self.configuration_change = transactions_for(path)
        self.profile_stale = False
        self._data_revision = ()
        self._profile_recovery_blocked = False
        transactions = (self.password_change, self.configuration_change)
        try:
            if self._read_only:
                self._profile_recovery_blocked = any(
                    file_revision(transaction.path, follow=False) is not None for transaction in transactions
                )
            else:
                for transaction in transactions:
                    transaction.restore()
        except (OSError, ValueError):
            self._profile_recovery_blocked = True
        self.settings_store = SettingsStore(settings_path, read_only=self.read_only)
        self.statistics_store = StatisticsStore(statistics_path, read_only=self.read_only)
        self.history_store = ConnectionHistoryStore(history_path, read_only=self.read_only)
        self.notes_file_store = NotesFileStore(
            notes_path,
            read_only=self.read_only,
        )
        self.recovery_messages: list[str] = [
            *self.settings_store.recovery_messages,
            *self.statistics_store.recovery_messages,
            *self.history_store.recovery_messages,
            *self.notes_file_store.recovery_messages,
        ]
        self.encryption_locked = False
        self.encryption_error = ""
        self.master_password: str | None = None
        self.data = StoreData(
            local_terminals=[],
            snippets=[],
            terminal=self.settings_store.terminal,
            app=self.settings_store.app,
            statistics=self.statistics_store.data,
        )
        log_startup_context(
            lock_path=lock_path,
            data_path=path,
            settings_path=settings_path,
            state_dir=history_path.parent,
        )
        self.load()
        self.history_store.finalize_unfinished_entries()
        log_store_state(self)

    @property
    def recovery_pending(self) -> bool:
        return self._profile_recovery_blocked and not self.profile_stale

    @property
    def connection_data_incomplete(self) -> bool:
        # A healthy secondary instance can export even when it cannot write.
        return self._profile_recovery_blocked or self._connection_load_failed or self.invalid_connection_records

    @property
    def resource_limit_error(self) -> bool:
        return self.connection_limit_error or getattr(getattr(self, "notes_file_store", None), "resource_limit_error", False)

    @property
    def read_only(self) -> bool:
        return (
            self._read_only or self._profile_recovery_blocked
            or self.resource_limit_error or self.invalid_connection_records
        )

    @read_only.setter
    def read_only(self, value: bool) -> None:
        self._read_only = value

    def _handle_connection_limit_error(self) -> None:
        self.connection_limit_error = True
        self.encryption_locked = False
        for store in (self.notes_file_store, self.settings_store, self.statistics_store, self.history_store):
            store.read_only = True

    def _load_notes(self, mode: str, password: str | None) -> str:
        notes = self.notes_file_store
        protection = notes.load(mode, password)
        if notes.recovery_messages and not self._read_only:
            # A failed load leaves an empty list that must never replace unread notes.
            self.block_stale_profile(recovery=True)
        return protection

    def load(self) -> None:
        if self._profile_recovery_blocked or self.resource_limit_error or self.invalid_connection_records:
            return
        self._data_revision = saved_file_revision(self.path)
        if not self.path.exists():
            self.settings_store.app.connection_storage_mode = self._load_notes(
                CONNECTION_STORAGE_PLAIN, self.master_password,
            )
            self.data = StoreData(
                local_terminals=[],
                snippets=[],
                notes=self.notes_file_store.notes,
                note_categories=self.notes_file_store.categories,
                terminal=self.settings_store.terminal,
                app=self.settings_store.app,
                statistics=self.statistics_store.data,
            )
            self.detach_orphaned_notes()
            self.encryption_locked = self.notes_file_store.encryption_locked
            self.encryption_error = self.notes_file_store.encryption_error
            return

        try:
            raw_payload = read_raw_connections_payload(self.path)
            file_storage_mode = connection_storage_mode_from_payload(raw_payload)
            payload = decoded_connections_payload(raw_payload, self.master_password)
            payload, connections_migrated = migrate_connections_payload(payload)
        except StorageLimitError:
            self._handle_connection_limit_error()
            return
        except MissingMasterPasswordError:
            self.encryption_locked = True
            self.encryption_error = ""
            self.data = StoreData(
                local_terminals=[],
                snippets=[],
                notes=[],
                note_categories=[],
                terminal=self.settings_store.terminal,
                app=self.settings_store.app,
                statistics=self.statistics_store.data,
            )
            self.data.app.connection_storage_mode = CONNECTION_STORAGE_ENCRYPTED
            return
        except InvalidMasterPasswordError as exc:
            self.encryption_locked = True
            self.encryption_error = str(exc)
            self.data = StoreData(
                local_terminals=[],
                snippets=[],
                notes=[],
                note_categories=[],
                terminal=self.settings_store.terminal,
                app=self.settings_store.app,
                statistics=self.statistics_store.data,
            )
            self.data.app.connection_storage_mode = CONNECTION_STORAGE_ENCRYPTED
            return
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            self._connection_load_failed = True
            backup = backup_invalid_file(self.path, self.read_only)
            self.recovery_messages.append(str(backup or self.path))
            self._load_notes(
                self.settings_store.app.connection_storage_mode,
                self.master_password,
            )
            for message in self.notes_file_store.recovery_messages:
                if message not in self.recovery_messages:
                    self.recovery_messages.append(message)
            self.data = StoreData(
                local_terminals=[],
                snippets=[],
                notes=self.notes_file_store.notes,
                note_categories=self.notes_file_store.categories,
                terminal=self.settings_store.terminal,
                app=self.settings_store.app,
                statistics=self.statistics_store.data,
            )
            self.encryption_locked = self.notes_file_store.encryption_locked
            self.encryption_error = self.notes_file_store.encryption_error
            return
        self.encryption_locked = False
        self.encryption_error = ""
        self._connection_load_failed = False
        groups, servers, profiles, appearances, invalid_records = connection_records(payload)
        raw_snippets = payload["snippets"]
        snippets = snippets_from_payload(raw_snippets, groups, servers)
        if not isinstance(raw_snippets, list) or len(snippets) != len(raw_snippets):
            invalid_records = True
        if invalid_records:
            # Keep the original file and associations intact while allowing
            # access to the profile records that can be loaded safely.
            self.invalid_connection_records = True
            for store in (self.notes_file_store, self.settings_store, self.statistics_store, self.history_store):
                store.read_only = True
        legacy_statistics, embedded_statistics_migrated = migrate_embedded_statistics_payload(payload)
        if legacy_statistics and not self.statistics_store.path.exists():
            fields = StatisticsSettings.__dataclass_fields__
            self.statistics_store.data = StatisticsSettings(
                **{key: value for key, value in legacy_statistics.items() if key in fields}
            )
            self.statistics_store.save()

        app = self.settings_store.app
        terminal = self.settings_store.terminal
        settings_migrated = False
        if not self.settings_store.path.exists():
            if "app" in payload or "terminal" in payload:
                embedded_settings, embedded_settings_migrated = migrate_embedded_settings_payload(payload)
                app, terminal = SettingsStore.decode(embedded_settings)
                settings_migrated = embedded_settings_migrated
            app.connection_storage_mode = file_storage_mode
            apply_terminal_theme_colors(app, terminal)
            self.settings_store.app = app
            self.settings_store.terminal = terminal
            self._persist_loaded_settings()
            settings_migrated = True

        # Preferences can come from another installation. Protection belongs to the files.
        app.connection_storage_mode = self._load_notes(file_storage_mode, self.master_password)
        self.data = StoreData(
            groups=groups,
            servers=servers,
            local_terminals=profiles,
            workspaces=workspaces_from_payload(payload.get("workspaces", [])),
            snippets=snippets,
            snippet_categories=normalized_categories(payload.get("snippet_categories"), snippets),
            terminal_appearances=appearances,
            notes=self.notes_file_store.notes,
            note_categories=self.notes_file_store.categories,
            terminal=terminal,
            app=app,
            statistics=self.statistics_store.data,
        )
        for message in self.notes_file_store.recovery_messages:
            if message not in self.recovery_messages:
                self.recovery_messages.append(message)
        if self.notes_file_store.encryption_locked:
            self.encryption_locked = True
            self.encryption_error = self.notes_file_store.encryption_error
        if not invalid_records:
            self.detach_orphaned_notes()
        split_layouts_normalized = self.normalize_split_layouts()
        repaired = self.repair_references()
        if invalid_records:
            return
        if (
            connections_migrated
            or embedded_statistics_migrated
            or "statistics" in payload
            or "app" in payload
            or "terminal" in payload
            or repaired
            or settings_migrated
            or app.connection_storage_mode != file_storage_mode
            or split_layouts_normalized
        ):
            try:
                self.save_connections(loading=True)
            except StorageLimitError:
                # The migrated representation can exceed the budget even when the original fits.
                self._handle_connection_limit_error()

    def close(self) -> None:
        self.instance_lock.close()

    def ensure_writable(self) -> None:
        if self.read_only:
            raise ReadOnlyStoreError("This Termia instance is read-only.")
        if self.encryption_locked:
            raise ReadOnlyStoreError("Encrypted connections are locked.")

    def unlock_connections(self, master_password: str) -> bool:
        if self._profile_recovery_blocked or self.invalid_connection_records:
            return False
        self.master_password = master_password
        self.load()
        if self.encryption_locked or self.resource_limit_error:
            self.master_password = None
            return False
        self._persist_loaded_settings()
        return True

    def repair_references(self) -> bool:
        group_ids = {group.id for group in self.data.groups}
        repaired = False
        for group in self.data.groups:
            if group.parent_id is not None and group.parent_id not in group_ids:
                group.parent_id = None
                repaired = True
        for server in self.data.servers:
            if server.group_id is not None and server.group_id not in group_ids:
                server.group_id = None
                repaired = True
        return repaired

    def normalize_split_layouts(self) -> bool:
        changed = False
        for server in self.data.servers:
            normalized = normalize_split_layout(server.split_layout)
            if normalized != server.split_layout:
                server.split_layout = normalized
                changed = True
        for profile in self.data.local_terminals:
            normalized = normalize_split_layout(profile.split_layout)
            if normalized != profile.split_layout:
                profile.split_layout = normalized
                changed = True
        return changed

    def save_connections(self, *, loading: bool = False) -> None:
        if self.read_only or self.encryption_locked:
            return
        self.data.snippet_categories = normalized_categories(
            self.data.snippet_categories, self.data.snippets,
        )
        contents = write_connections_file(
            self.path,
            self.data.groups,
            self.data.servers,
            self.data.local_terminals,
            self.data.app.connection_storage_mode,
            self.master_password,
            self.data.workspaces,
            self.data.snippets,
            self.data.snippet_categories,
            self.data.terminal_appearances,
        )
        self._data_revision = saved_file_revision(self.path, contents)
        keybindings = self.connection_keybindings(self.data)
        if keybindings != self.data.app.keybindings:
            self.data.app.keybindings = keybindings
            if loading:
                self._persist_loaded_settings()
            else:
                self.save_settings()

    @staticmethod
    def connection_keybindings(data: StoreData) -> dict[str, str]:
        live_actions = {snippet_action(snippet.id) for snippet in data.snippets}
        return {
            action: value for action, value in data.app.keybindings.items()
            if not is_snippet_action(action) or action in live_actions
        }

    def checked_export_destination(self, path: Path) -> Path:
        if self.connection_data_incomplete or self.encryption_locked or self.resource_limit_error:
            raise ValueError("Cannot export incomplete data")
        destination = resolve_write_path(path)
        root = self.path.parent.resolve()
        # Reserve recovery names even when the file is absent. A journal
        # from either generation or a restore marker can block the next start.
        journals = (
            root / f".{name}.{operation}"
            for name in (DATA_FILE.name, LEGACY_DATA_FILE.name)
            for operation in ("password-change", "configuration-change")
        )
        protected = (
            self.path, self.path.with_name(DATA_FILE.name), self.path.with_name(LEGACY_DATA_FILE.name),
            self.notes_file_store.path, self.settings_store.path, self.statistics_store.path,
            self.history_store.path, self.history_store.path.with_name("last-session.json"),
            self.path.parent / "themes" / "retron.json", self.instance_lock.path,
            self.password_change.path, self.configuration_change.path, root / ".profile-restore", *journals,
        )
        # Check both spellings: a link into a snapshot and a link inside
        # the snapshot pointing out of it must both be rejected.
        for candidate in (path.absolute(), destination):
            for directory in (self.path.parent.absolute(), root):
                if candidate.is_relative_to(directory):
                    parts = candidate.relative_to(directory).parts
                    if parts and parts[0].startswith((".before-data-", ".migrating-")):
                        raise FileExistsError("Cannot overwrite a migration backup")
        if (any(destination.is_relative_to(resolve_write_path(item)) for item in protected)
                or destination.is_relative_to((self.path.parent / "plugins").resolve())):
            raise FileExistsError("Cannot overwrite the active profile")
        return destination

    def export_sections(self, path: Path, categories: set[str]) -> None:
        if not categories or not categories <= (FIELDS.keys() | {"settings"}):
            raise ValueError("No supported export categories")
        if "notes" in categories and self.notes_file_store.recovery_messages:
            raise ValueError("Cannot export incomplete notes")
        destination = self.checked_export_destination(path)

        data = self.data
        fields = {field for name in categories for field in FIELDS.get(name, ())}
        payload = {}
        if fields:
            # Serialize only the chosen records, including for large profiles.
            selected = {
                name: getattr(data, name) if name in fields else []
                for category, names in FIELDS.items() if category != "notes" or category in categories
                for name in names
            }
            sections = connections_payload(storage_mode=CONNECTION_STORAGE_PLAIN, **selected)
            payload = {key: value for key, value in sections.items() if key == "schema_version" or key in fields}
        if "settings" in categories:
            settings = SettingsStore.portable(data, snippets="snippets" in categories)
            if fields:
                payload["settings"] = settings
            else:
                payload = settings
        document = encode_connections_payload(payload, data.app.connection_storage_mode, self.master_password)
        atomic_write(destination, storage_json_bytes(document))

    def import_revision(self, *, include_settings: bool = True) -> ImportRevision:
        """Track both directory entries and targets, including absent files."""
        paths = [self.path, self.notes_file_store.path]
        if include_settings:
            paths.append(self.settings_store.path)
        return tuple(file_revision(path, follow=follow) for path in paths for follow in (False, True))

    def _remember_writes(self, written: dict[Path, FileRevision]) -> None:
        # A rollback can also replace a file with a new inode. Only adopt
        # originals verified against the protection operation's own baseline.
        if self.path in written:
            self._data_revision = written[self.path]
        for store in (self.notes_file_store, self.settings_store):
            if store.path in written:
                store.revision = written[store.path]

    def verified_profile_revision(self, *, include_settings: bool) -> ImportRevision:
        # Never accept a change made before the operation as our starting point.
        # An unknown revision () cannot match the two observations per path.
        expected = self._data_revision + self.notes_file_store.revision
        if include_settings:
            expected += self.settings_store.revision
        try:
            current = self.import_revision(include_settings=include_settings)
        except OSError as error:
            self.block_stale_profile()
            raise ImportTargetChanged from error
        if current != expected:
            self.block_stale_profile()
            raise ImportTargetChanged
        return current

    def block_stale_profile(self, *, recovery: bool = False) -> None:
        """Prevent subsequent saves or exports from using the obsolete in-memory data."""
        self.profile_stale = not recovery
        self._profile_recovery_blocked = True
        for store in (self.notes_file_store, self.settings_store, self.statistics_store, self.history_store):
            store.read_only = True

    def check_saved_preferences(self) -> None:
        known = self.settings_store.revision
        if not known or known != saved_file_revision(self.settings_store.path):
            raise ImportTargetChanged

    def check_saved_notes(self, snapshot: bytes | None) -> None:
        notes, categories = [], []
        if snapshot is not None:
            payload = decode_notes_payload(
                parse_storage_json(snapshot, unique=True), self.master_password, validate=False, unique=True,
            )
            notes, categories = notes_from_payload(payload)
            # Older notes acquire a fresh timestamp on every read. Compare only
            # the timestamps actually stored, while still comparing every other field.
            for raw, saved, loaded in zip(payload.get("notes", []), notes, self.data.notes):
                for field in ("created_at", "modified_at"):
                    if not raw.get(field):
                        setattr(saved, field, getattr(loaded, field))
        if notes != self.data.notes or categories != self.data.note_categories:
            raise ImportTargetChanged

    def import_connections(self, review: ConnectionImport) -> None:
        self.ensure_writable()
        if self.connection_data_incomplete:
            raise ValueError("Incomplete destination profile")
        if review.revision is not None and review.revision != self.import_revision():
            self.block_stale_profile()
            raise ImportTargetChanged
        candidate = review.merge(self.data)
        if review.settings is not None:
            candidate = SettingsStore.imported(candidate, review.settings, snippets=review.imports_snippets)
            if review.settings_only:
                self._commit_configuration(
                    candidate, self.master_password, write_notes=False, write_settings=True, import_review=review,
                )
                return
        for records in (candidate.servers, candidate.local_terminals):
            if any(normalize_split_layout(item.split_layout) != item.split_layout for item in records):
                raise ValueError("Unknown split layout")
        self.replace_configuration(candidate, save_terminal_preferences=review.settings is not None, import_review=review)

    def replace_configuration(
        self, candidate: StoreData, *, save_terminal_preferences: bool = False,
        import_review: ConnectionImport | None = None,
    ) -> None:
        self.ensure_writable()
        notes, categories, detached = self.notes_without_orphaned_servers(candidate)
        notes_changed = bool(
            detached or categories != candidate.note_categories or (import_review and import_review.imports_notes)
        )
        candidate = replace(
            candidate, notes=notes, note_categories=categories,
            snippet_categories=normalized_categories(candidate.snippet_categories, candidate.snippets),
        )
        self._commit_configuration(
            candidate, self.master_password, write_notes=notes_changed, write_settings=save_terminal_preferences,
            import_review=import_review,
        )

    def _commit_configuration(
        self, candidate: StoreData, password: str | None, *, write_notes: bool, write_settings: bool,
        import_review: ConnectionImport | None = None, changing_protection: bool = False,
    ) -> None:
        # Include serialization and encryption in the protected time window.
        replacing_notes = import_review is not None and import_review.imports_notes
        if changing_protection or replacing_notes:
            # Even a notes-only import relies on the loaded profile's SSH
            # identities and protection mode, which can change before review.
            revision = self.verified_profile_revision(include_settings=True)
        else:
            revision = self.import_revision()
        if import_review is not None and import_review.revision is not None and revision != import_review.revision:
            self.block_stale_profile()
            raise ImportTargetChanged
        storage_mode = candidate.app.connection_storage_mode
        updates = {}
        if import_review is None or import_review.imports_connections_data:
            updates[self.path] = storage_json_bytes(connections_payload(
                candidate.groups, candidate.servers, candidate.local_terminals,
                storage_mode, password, candidate.workspaces,
                candidate.snippets, candidate.snippet_categories,
                candidate.terminal_appearances,
            ))
        if write_notes:
            updates[self.notes_file_store.path] = self.notes_file_store.prepare_replacement(
                candidate.notes, candidate.note_categories, storage_mode, password, backup=replacing_notes,
            )
        keybindings = self.connection_keybindings(candidate)
        if keybindings != candidate.app.keybindings:
            candidate.app = replace(candidate.app, keybindings=keybindings)
            write_settings = True
        if write_settings:
            updates[self.settings_store.path] = self.settings_store.serialize(candidate.app, candidate.terminal)

        def check_destination(path: Path, snapshot: bytes | None) -> None:
            check_revision()
            if path == self.settings_store.path:
                self.check_saved_preferences()
                return
            if path == self.notes_file_store.path:
                self.check_saved_notes(snapshot)
                return
            import_review.verify_destination(snapshot, password)
            if write_notes:
                return
            try:
                saved_links = self.notes_file_store.saved_server_ids(password)
            except StorageLimitError:
                raise
            except (OSError, ValueError, TypeError, RecursionError) as error:
                raise ImportTargetChanged from error
            reviewed_links = {
                item.server_id for item in (*self.data.notes, *self.data.note_categories) if item.server_id
            }
            if not saved_links <= reviewed_links:
                raise ImportTargetChanged
            check_revision()

        def check_revision() -> None:
            if revision != self.import_revision():
                raise ImportTargetChanged

        try:
            written = self.configuration_change.apply(
                updates, check_snapshot=check_destination if import_review is not None else None,
                check_revision=check_revision,
                on_rollback=self._remember_writes if changing_protection else None,
            )
        except (ProfileRecoveryError, ImportTargetChanged) as error:
            self.block_stale_profile(recovery=isinstance(error, ProfileRecoveryError))
            raise

        self._remember_writes(written)
        self.data = candidate
        self.master_password = password
        self._connection_load_failed = False
        if write_notes:
            self.notes_file_store.adopt_replacement(candidate.notes, candidate.note_categories)
        if write_settings:
            self.settings_store.app = candidate.app
            self.settings_store.terminal = candidate.terminal

    def clear_configuration(self) -> None:
        self.replace_configuration(replace(
            self.data, groups=[], servers=[], local_terminals=[],
            workspaces=[], snippets=[], snippet_categories=[],
            terminal_appearances=[],
        ))

    def save_notes(self) -> None:
        if self.read_only or self.encryption_locked:
            return
        self.notes_file_store.replace_data(
            self.data.notes,
            self.data.note_categories,
        )
        self.notes_file_store.save(
            self.data.app.connection_storage_mode,
            self.master_password,
        )

    def _snapshot_notes(self) -> tuple[list[Note], list[NoteCategory]]:
        return list(self.data.notes), list(self.data.note_categories)

    def _restore_notes(
        self, snapshot: tuple[list[Note], list[NoteCategory]],
    ) -> None:
        self.data.notes, self.data.note_categories = snapshot
        self.notes_file_store.replace_data(self.data.notes, self.data.note_categories)

    def add_note(
        self,
        title: str,
        content: str,
        category: str = "",
        server_id: str | None = None,
    ) -> Note:
        self.ensure_writable()
        category = category.strip()
        category = note_category_name(
            self.data.note_categories, category, server_id,
        ) or category
        note = normalize_note(str(uuid4()), title, content, category, server_id)
        if note.server_id and not any(server.id == note.server_id for server in self.data.servers):
            raise NoteError("note_server_missing")
        snapshot = self._snapshot_notes()
        if category and note_category_name(
            self.data.note_categories, category, server_id,
        ) is None:
            self.data.note_categories = normalized_note_categories(
                [*self.data.note_categories, NoteCategory(category, server_id)],
                self.data.notes,
            )
        self.data.notes.append(note)
        try:
            self.save_notes()
        except Exception:
            self._restore_notes(snapshot)
            raise
        return note

    def update_note(
        self,
        note_id: str,
        title: str,
        content: str,
        category: str,
        server_id: str | None,
    ) -> None:
        self.ensure_writable()
        category = category.strip()
        category = note_category_name(
            self.data.note_categories, category, server_id,
        ) or category
        snapshot = self._snapshot_notes()
        for index, existing in enumerate(self.data.notes):
            if existing.id != note_id:
                continue
            updated = normalize_note(
                note_id, title, content, category, server_id,
                existing.created_at, now=timestamp_now(),
            )
            if updated.server_id and not any(server.id == updated.server_id for server in self.data.servers):
                raise NoteError("note_server_missing")
            self.data.notes[index] = updated
            if category and note_category_name(
                self.data.note_categories, category, server_id,
            ) is None:
                self.data.note_categories = normalized_note_categories(
                    [*self.data.note_categories, NoteCategory(category, server_id)],
                    self.data.notes,
                )
            try:
                self.save_notes()
            except Exception:
                self._restore_notes(snapshot)
                raise
            return
        raise NoteError("note_missing")

    def delete_note(self, note_id: str) -> None:
        self.ensure_writable()
        snapshot = self._snapshot_notes()
        self.data.notes = [note for note in self.data.notes if note.id != note_id]
        try:
            self.save_notes()
        except Exception:
            self._restore_notes(snapshot)
            raise

    @staticmethod
    def notes_without_orphaned_servers(data: StoreData) -> tuple[list[Note], list[NoteCategory], int]:
        server_ids = {server.id for server in data.servers}
        updated = []
        detached = 0
        for note in data.notes:
            if note.server_id and note.server_id not in server_ids:
                note = replace(note, server_id=None, modified_at=timestamp_now())
                detached += 1
            updated.append(note)
        categories = normalized_note_categories(
            [
                NoteCategory(category.name, None)
                if category.server_id and category.server_id not in server_ids
                else category
                for category in data.note_categories
            ],
            updated,
        )
        return updated, categories, detached

    def detach_orphaned_notes(self) -> int:
        updated, categories, detached = self.notes_without_orphaned_servers(self.data)
        if detached or categories != self.data.note_categories:
            self.data.notes = updated
            self.data.note_categories = categories
            self.save_notes()
        return detached

    def add_note_category(self, name: str, server_id: str | None = None) -> None:
        self.ensure_writable()
        name = name.strip()
        if not name:
            raise NoteError("note_category_required")
        if server_id and not any(server.id == server_id for server in self.data.servers):
            raise NoteError("note_server_missing")
        if note_category_name(self.data.note_categories, name, server_id) is not None:
            raise NoteError("note_category_exists")
        snapshot = self._snapshot_notes()
        self.data.note_categories.append(NoteCategory(name, server_id))
        try:
            self.save_notes()
        except Exception:
            self._restore_notes(snapshot)
            raise

    def has_note_category(self, name: str, server_id: str | None = None) -> bool:
        return note_category_name(self.data.note_categories, name, server_id) is not None

    def move_note_category(
        self, name: str, parent: str | None, server_id: str | None = None,
    ) -> None:
        self.ensure_writable()
        if not note_category_move_allowed(self.data.note_categories, name, parent, server_id):
            raise NoteError("note_category_missing")
        snapshot = self._snapshot_notes()
        self.data.note_categories = [
            replace(item, parent=parent)
            if item.name == name and item.server_id == server_id else item
            for item in self.data.note_categories
        ]
        try:
            self.save_notes()
        except Exception:
            self._restore_notes(snapshot)
            raise

    def rename_note_category(
        self, old_name: str, new_name: str, server_id: str | None = None,
    ) -> None:
        self.ensure_writable()
        canonical_old = note_category_name(
            self.data.note_categories, old_name, server_id,
        )
        if canonical_old is None:
            raise NoteError("note_category_missing")
        new_name = new_name.strip()
        if not new_name:
            raise NoteError("note_category_required")
        existing_new = note_category_name(
            self.data.note_categories, new_name, server_id,
        )
        if existing_new is not None and existing_new != canonical_old:
            raise NoteError("note_category_exists")
        if canonical_old == new_name:
            return
        snapshot = self._snapshot_notes()
        self.data.note_categories = [
            replace(item,
                    name=new_name if item.name == canonical_old else item.name,
                    parent=new_name if item.parent == canonical_old else item.parent)
            if item.server_id == (server_id or None)
            else item
            for item in self.data.note_categories
        ]
        self.data.notes = [
            replace(note, category=new_name, modified_at=timestamp_now())
            if note.category == canonical_old and note.server_id == (server_id or None)
            else note
            for note in self.data.notes
        ]
        try:
            self.save_notes()
        except Exception:
            self._restore_notes(snapshot)
            raise

    def duplicate_note_category(
        self, name: str, new_name: str, server_id: str | None = None,
    ) -> None:
        self.ensure_writable()
        canonical_name = note_category_name(
            self.data.note_categories, name, server_id,
        )
        if canonical_name is None:
            raise NoteError("note_category_missing")
        new_name = new_name.strip()
        if not new_name:
            raise NoteError("note_category_required")
        if note_category_name(self.data.note_categories, new_name, server_id) is not None:
            raise NoteError("note_category_exists")
        snapshot = self._snapshot_notes()
        stamp = timestamp_now()
        copies = [
            replace(note, id=str(uuid4()), category=new_name, created_at=stamp, modified_at=stamp)
            for note in self.data.notes
            if note.category == canonical_name and note.server_id == (server_id or None)
        ]
        parent = next(item.parent for item in self.data.note_categories
                      if item.name == canonical_name and item.server_id == (server_id or None))
        self.data.note_categories.append(NoteCategory(new_name, server_id, parent))
        self.data.notes.extend(copies)
        try:
            self.save_notes()
        except Exception:
            self._restore_notes(snapshot)
            raise

    def delete_note_category(
        self, name: str, server_id: str | None = None,
    ) -> None:
        self.ensure_writable()
        canonical_name = note_category_name(
            self.data.note_categories, name, server_id,
        )
        if canonical_name is None:
            raise NoteError("note_category_missing")
        snapshot = self._snapshot_notes()
        parent = next(item.parent for item in self.data.note_categories
                      if item.name == canonical_name and item.server_id == (server_id or None))
        self.data.note_categories = [
            replace(category, parent=parent)
            if category.server_id == (server_id or None) and category.parent == canonical_name
            else category
            for category in self.data.note_categories
            if not (
                category.name == canonical_name
                and category.server_id == (server_id or None)
            )
        ]
        self.data.notes = [
            replace(note, category="", modified_at=timestamp_now())
            if note.category == canonical_name and note.server_id == (server_id or None)
            else note
            for note in self.data.notes
        ]
        try:
            self.save_notes()
        except Exception:
            self._restore_notes(snapshot)
            raise

    def _persist_loaded_settings(self) -> None:
        # Unlock may also save embedded preferences during load. Never
        # recreate a deleted file or replace someone else's edit in either path.
        if self.read_only:
            return
        try:
            self.check_saved_preferences()
            self.settings_store.save(before_replace=self.check_saved_preferences)
        except ImportTargetChanged:
            self.block_stale_profile()

    def save_settings(self) -> None:
        if self.read_only:
            return
        self.settings_store.app = self.data.app
        self.settings_store.terminal = self.data.terminal
        self.settings_store.save()

    def save(self) -> None:
        if self.read_only:
            return
        self.save_connections()
        self.save_settings()

    def save_statistics(self) -> None:
        if self.read_only:
            return
        self.statistics_store.data = self.data.statistics
        self.statistics_store.save()

    def clear_history(self) -> None:
        self.ensure_writable()
        self.history_store.clear()

    def record_history_start(
        self,
        session: TerminalSession | TerminalPane,
        kind: str,
        server: Server | None = None,
    ) -> None:
        self.history_store.record_start(session, kind, server=server)

    def record_history_end(
        self,
        session: TerminalSession | TerminalPane,
        result: str,
        *,
        detail: str = "",
    ) -> None:
        self.history_store.record_end(session, result, detail=detail)

    def record_history_ends(self, sessions: Iterable[tuple[TerminalSession | TerminalPane, str]]) -> None:
        self.history_store.record_ends(sessions)

    def recent_server_ids(self, limit: int = 10) -> list[str]:
        return self.history_store.recent_server_ids(limit)

    def update_connection_storage_mode(self, storage_mode: str, master_password: str | None = None) -> None:
        self.ensure_writable()
        current = self.data.app.connection_storage_mode
        if storage_mode == current and current in CONNECTION_STORAGE_MODES:
            return
        if storage_mode not in (CONNECTION_STORAGE_PLAIN, CONNECTION_STORAGE_ENCRYPTED):
            raise ValueError("Unsupported storage mode.")
        if self.connection_data_incomplete or self.notes_file_store.recovery_messages:
            raise ValueError("Cannot change protection for an incomplete profile.")
        password = master_password if storage_mode == CONNECTION_STORAGE_ENCRYPTED else None
        if storage_mode == CONNECTION_STORAGE_ENCRYPTED and not password:
            raise MissingMasterPasswordError("Encrypted connections require a master password.")

        # Stage all three files before publishing the new mode or password in memory.
        candidate = replace(self.data, app=replace(self.data.app, connection_storage_mode=storage_mode))
        self._commit_configuration(
            candidate, password, write_notes=True, write_settings=True, changing_protection=True,
        )

    def change_master_password(
        self, current_password: str, new_password: str,
    ) -> None:
        """Re-encrypt connections and notes with a verified replacement password."""
        self.ensure_writable()
        if self.data.app.connection_storage_mode != CONNECTION_STORAGE_ENCRYPTED:
            raise ValueError("The connection store is not encrypted.")
        if self.connection_data_incomplete or self.notes_file_store.recovery_messages:
            raise ValueError("Cannot change protection for an incomplete profile.")
        if len(new_password) < 8:
            raise ValueError("Master passwords must contain at least 8 characters.")

        revision = self.verified_profile_revision(include_settings=False)

        def check_revision() -> None:
            if self.import_revision(include_settings=False) != revision:
                raise ImportTargetChanged

        raw_connections = read_raw_connections_payload(self.path)
        if connection_storage_mode_from_payload(raw_connections) != CONNECTION_STORAGE_ENCRYPTED:
            raise ValueError("Connections are not stored in encrypted format.")
        decoded_connections_payload(raw_connections, current_password)
        if current_password == new_password:
            raise UnchangedMasterPasswordError(
                "The new master password must differ from the current password."
            )

        from .notes_io import (
            encode_notes_payload,
            notes_payload,
            read_notes_file,
        )

        notes_path = self.notes_file_store.path
        notes_exist = notes_path.exists()
        if notes_exist:
            read_notes_file(notes_path, current_password)

        connection_bytes = storage_json_bytes(
            connections_payload(
                self.data.groups,
                self.data.servers,
                self.data.local_terminals,
                CONNECTION_STORAGE_ENCRYPTED,
                new_password,
                self.data.workspaces,
                self.data.snippets,
                self.data.snippet_categories,
                self.data.terminal_appearances,
            ),
        )
        notes_bytes = None
        if notes_exist:
            notes_bytes = storage_json_bytes(
                encode_notes_payload(
                    notes_payload(self.data.notes, self.data.note_categories),
                    CONNECTION_STORAGE_ENCRYPTED,
                    new_password,
                ),
            )

        updates = {self.path: connection_bytes}
        if notes_bytes is not None:
            updates[notes_path] = notes_bytes
        try:
            written = self.password_change.apply(
                updates, check_revision=check_revision, on_rollback=self._remember_writes,
            )
        except (ProfileRecoveryError, ImportTargetChanged) as error:
            self.block_stale_profile(recovery=isinstance(error, ProfileRecoveryError))
            raise MasterPasswordRollbackError(
                "Master password change could not be confirmed or rolled back."
            ) from error
        self._remember_writes(written)
        self.master_password = new_password

    def add_group(self, name: str, parent_id: str | None = None) -> Group:
        self.ensure_writable()
        group = Group(id=str(uuid4()), name=name.strip(), parent_id=parent_id)
        self.data.groups.append(group)
        self.save_connections()
        return group

    def update_group(self, group_id: str, name: str, parent_id: str | None = None) -> None:
        self.ensure_writable()
        for group in self.data.groups:
            if group.id == group_id:
                group.name = name.strip()
                group.parent_id = parent_id
                break
        self.save_connections()

    def delete_group(self, group_id: str) -> None:
        self.ensure_writable()
        group_ids = {group_id}
        pending = [group_id]
        while pending:
            parent_id = pending.pop()
            child_ids = [
                group.id for group in self.data.groups
                if group.parent_id == parent_id and group.id not in group_ids
            ]
            group_ids.update(child_ids)
            pending.extend(child_ids)
        self.data.groups = [group for group in self.data.groups if group.id not in group_ids]
        removed_server_ids = {
            server.id for server in self.data.servers if server.group_id in group_ids
        }
        notes_changed = False
        for index, note in enumerate(self.data.notes):
            if note.server_id in removed_server_ids:
                self.data.notes[index] = replace(
                    note, server_id=None, modified_at=timestamp_now(),
                )
                notes_changed = True
        self.data.servers = [server for server in self.data.servers if server.id not in removed_server_ids]
        self.data.snippets = [
            snippet for snippet in self.data.snippets
            if not (
                (snippet.scope == "group" and snippet.target_id in group_ids)
                or (snippet.scope == "server" and snippet.target_id in removed_server_ids)
            )
        ]
        self.save_connections()
        if notes_changed:
            self.save_notes()

    def add_server(
        self,
        name: str,
        host: str,
        user: str,
        port: int,
        group_id: str | None,
        favorite: bool = False,
        password: str | None = None,
        public_key: str = "",
        split_layout: str = "none",
        command_on_start: str = "",
        *,
        terminal_appearance_id: str | None = None,
    ) -> Server:
        self.ensure_writable()
        server = Server(
            id=str(uuid4()),
            name=name.strip(),
            host=host.strip(),
            user=user.strip(),
            port=port,
            group_id=group_id,
            favorite=favorite,
            password=password or "",
            public_key=public_key,
            split_layout=normalize_split_layout(split_layout),
            command_on_start=command_on_start.strip(),
            terminal_appearance_id=self.known_terminal_appearance_id(terminal_appearance_id),
        )
        self.data.servers.append(server)
        self.save_connections()
        return server

    def update_server(
        self,
        server_id: str,
        name: str,
        host: str,
        user: str,
        port: int,
        group_id: str | None,
        favorite: bool,
        password: str | None = None,
        public_key: str = "",
        split_layout: str = "none",
        command_on_start: str = "",
        *,
        terminal_appearance_id: str | None = None,
    ) -> None:
        self.ensure_writable()
        for server in self.data.servers:
            if server.id == server_id:
                server.name = name.strip()
                server.host = host.strip()
                server.user = user.strip()
                server.port = port
                server.group_id = group_id
                server.favorite = favorite
                server.password = password or ""
                server.public_key = public_key
                server.split_layout = normalize_split_layout(split_layout)
                server.command_on_start = command_on_start.strip()
                server.terminal_appearance_id = self.known_terminal_appearance_id(terminal_appearance_id)
                break
        self.save_connections()

    def update_server_favorite(self, server_id: str, favorite: bool) -> None:
        self.ensure_writable()
        for server in self.data.servers:
            if server.id == server_id:
                server.favorite = favorite
                break
        self.save_connections()

    def can_move_server_to_group(self, server_id: str, group_id: str | None) -> bool:
        if self.read_only or self.encryption_locked:
            return False
        server = next((item for item in self.data.servers if item.id == server_id), None)
        if server is None or server.group_id == group_id:
            return False
        return group_id is None or any(group.id == group_id for group in self.data.groups)

    def move_server_to_group(self, server_id: str, group_id: str | None) -> bool:
        self.ensure_writable()
        if not self.can_move_server_to_group(server_id, group_id):
            return False
        server = next(item for item in self.data.servers if item.id == server_id)
        previous_group_id = server.group_id
        server.group_id = group_id
        try:
            self.save_connections()
        except Exception:
            server.group_id = previous_group_id
            raise
        return True

    def delete_server(self, server_id: str) -> None:
        self.ensure_writable()
        self.data.servers = [server for server in self.data.servers if server.id != server_id]
        self.data.snippets = [
            snippet for snippet in self.data.snippets
            if not (snippet.scope == "server" and snippet.target_id == server_id)
        ]
        self.data.notes = [
            replace(note, server_id=None, modified_at=timestamp_now())
            if note.server_id == server_id else note
            for note in self.data.notes
        ]
        self.data.note_categories = normalized_note_categories(
            [
                NoteCategory(category.name, None)
                if category.server_id == server_id else category
                for category in self.data.note_categories
            ],
            self.data.notes,
        )
        self.save_connections()
        self.save_notes()

    def add_local_terminal(
        self,
        name: str,
        working_directory: str,
        shell: str,
        arguments: str,
        command_on_start: str,
        tab_title: str,
        split_layout: str = "none",
        password: str | None = None,
        *,
        terminal_appearance_id: str | None = None,
    ) -> LocalTerminalProfile:
        self.ensure_writable()
        profile = LocalTerminalProfile(
            id=str(uuid4()),
            name=name.strip(),
            working_directory=working_directory.strip(),
            shell=shell.strip(),
            arguments=arguments.strip(),
            command_on_start=command_on_start.strip(),
            tab_title=tab_title.strip(),
            split_layout=normalize_split_layout(split_layout),
        )
        profile.password = password or ""
        profile.terminal_appearance_id = self.known_terminal_appearance_id(terminal_appearance_id)
        self.data.local_terminals.append(profile)
        self.save_connections()
        return profile

    def update_local_terminal(
        self,
        profile_id: str,
        name: str,
        working_directory: str,
        shell: str,
        arguments: str,
        command_on_start: str,
        tab_title: str,
        split_layout: str = "none",
        password: str | None = None,
        *,
        terminal_appearance_id: str | None = None,
    ) -> None:
        self.ensure_writable()
        updated = False
        for profile in self.data.local_terminals:
            if profile.id == profile_id:
                profile.name = name.strip()
                profile.working_directory = working_directory.strip()
                profile.shell = shell.strip()
                profile.arguments = arguments.strip()
                profile.command_on_start = command_on_start.strip()
                profile.tab_title = tab_title.strip()
                profile.split_layout = normalize_split_layout(split_layout)
                profile.password = password or ""
                profile.terminal_appearance_id = self.known_terminal_appearance_id(terminal_appearance_id)
                updated = True
                break
        if updated:
            self.save_connections()

    def delete_local_terminal(self, profile_id: str) -> None:
        self.ensure_writable()
        original_count = len(self.data.local_terminals)
        self.data.local_terminals = [profile for profile in self.data.local_terminals if profile.id != profile_id]
        if len(self.data.local_terminals) != original_count:
            self.save_connections()

    def add_workspace(self, name: str, tabs: list[dict[str, object]]) -> Workspace:
        self.ensure_writable()
        workspace = Workspace(id=str(uuid4()), name=name.strip(), tabs=tabs)
        self.data.workspaces.append(workspace)
        self.save_connections()
        return workspace

    def update_workspace(self, workspace_id: str, name: str, tabs: list[dict[str, object]]) -> None:
        self.ensure_writable()
        for workspace in self.data.workspaces:
            if workspace.id == workspace_id:
                workspace.name = name.strip()
                workspace.tabs = tabs
                self.save_connections()
                return

    def rename_workspace(self, workspace_id: str, name: str) -> None:
        self.ensure_writable()
        for workspace in self.data.workspaces:
            if workspace.id == workspace_id:
                workspace.name = name.strip()
                self.save_connections()
                return

    def delete_workspace(self, workspace_id: str) -> None:
        self.ensure_writable()
        previous_count = len(self.data.workspaces)
        self.data.workspaces = [workspace for workspace in self.data.workspaces if workspace.id != workspace_id]
        if len(self.data.workspaces) != previous_count:
            self.save_connections()

    def add_snippet(
        self, name: str, content: str, category: str = "", scope: str = "global", target_id: str = "",
        *, shortcut: str = "",
    ) -> CommandSnippet:
        self.ensure_writable()
        snippet = normalize_snippet(str(uuid4()), name, content, category, scope, target_id)
        if not snippet_target_exists(snippet, self.data.groups, self.data.servers):
            raise SnippetError("snippet_scope_target_required")
        keybindings = merge_keybindings(self.data.app.keybindings, {snippet_action(snippet.id): shortcut})
        self.data.snippets.append(snippet)
        self.save_connections()
        if shortcut:
            self.data.app.keybindings = keybindings
            self.save_settings()
        return snippet

    def update_snippet(
        self, snippet_id: str, name: str, content: str, category: str = "", scope: str = "global", target_id: str = "",
        *, shortcut: str | None = None, previous_shortcut: str | None = None,
    ) -> None:
        self.ensure_writable()
        updated = normalize_snippet(snippet_id, name, content, category, scope, target_id)
        if not snippet_target_exists(updated, self.data.groups, self.data.servers):
            raise SnippetError("snippet_scope_target_required")
        for index, snippet in enumerate(self.data.snippets):
            if snippet.id == snippet_id:
                action = snippet_action(snippet_id)
                keybindings = merge_keybindings(
                    self.data.app.keybindings,
                    {action: shortcut} if shortcut is not None else {},
                    {action: previous_shortcut} if previous_shortcut is not None else None,
                )
                self.data.snippets[index] = updated
                self.save_connections()
                if keybindings != self.data.app.keybindings:
                    self.data.app.keybindings = keybindings
                    self.save_settings()
                return
        raise KeybindingError("keybindings_changed")

    def delete_snippet(self, snippet_id: str) -> None:
        self.ensure_writable()
        before = len(self.data.snippets)
        self.data.snippets = [snippet for snippet in self.data.snippets if snippet.id != snippet_id]
        if len(self.data.snippets) != before:
            self.save_connections()

    def _new_category_name(self, name: str, previous: str | None = None) -> str:
        name = name.strip()
        if not name:
            raise SnippetError("snippet_category_required")
        if any(
            existing != previous and existing.casefold() == name.casefold()
            for existing in self.data.snippet_categories
        ):
            raise SnippetError("snippet_category_exists")
        return name

    def _require_category(self, name: str) -> None:
        if not name or name not in self.data.snippet_categories:
            raise SnippetError("snippet_category_missing")

    def add_snippet_category(self, name: str) -> None:
        self.ensure_writable()
        self.data.snippet_categories.append(self._new_category_name(name))
        self.save_connections()

    def rename_snippet_category(self, old_name: str, new_name: str) -> None:
        self.ensure_writable()
        self._require_category(old_name)
        new_name = self._new_category_name(new_name, old_name)
        if old_name == new_name:
            return
        self.data.snippet_categories = [
            new_name if name == old_name else name for name in self.data.snippet_categories
        ]
        self.data.snippets = [
            replace(snippet, category=new_name) if snippet.category == old_name else snippet
            for snippet in self.data.snippets
        ]
        self.save_connections()

    def duplicate_snippet_category(self, name: str, new_name: str) -> None:
        self.ensure_writable()
        self._require_category(name)
        new_name = self._new_category_name(new_name)
        copies = [
            replace(snippet, id=str(uuid4()), category=new_name)
            for snippet in self.data.snippets if snippet.category == name
        ]
        self.data.snippet_categories.append(new_name)
        self.data.snippets.extend(copies)
        self.save_connections()

    def delete_snippet_category(self, name: str) -> None:
        self.ensure_writable()
        self._require_category(name)
        self.data.snippet_categories.remove(name)
        self.data.snippets = [
            replace(snippet, category="") if snippet.category == name else snippet
            for snippet in self.data.snippets
        ]
        self.save_connections()

    def known_terminal_appearance_id(self, appearance_id: str | None) -> str | None:
        appearance = find_terminal_appearance(self.data.terminal_appearances, appearance_id)
        return appearance.id if appearance is not None else None

    @staticmethod
    def validate_terminal_appearances(appearances: list[TerminalAppearance]) -> None:
        ids = {item.id for item in appearances}
        names = {item.name.strip().casefold() for item in appearances}
        if (len(ids) != len(appearances) or len(names) != len(appearances)
                or not all(valid_terminal_appearance(item) for item in appearances)):
            raise ValueError("Invalid terminal appearance")

    def configuration_with_terminal_appearances(self, appearances: list[TerminalAppearance]) -> StoreData:
        self.validate_terminal_appearances(appearances)
        removed = {item.id for item in self.data.terminal_appearances} - {item.id for item in appearances}
        if not removed:
            return replace(self.data, terminal_appearances=appearances)
        return replace(
            self.data,
            terminal_appearances=appearances,
            servers=[
                replace(server, terminal_appearance_id=None) if server.terminal_appearance_id in removed else server
                for server in self.data.servers
            ],
            local_terminals=[
                replace(terminal, terminal_appearance_id=None) if terminal.terminal_appearance_id in removed else terminal
                for terminal in self.data.local_terminals
            ],
        )

    def save_terminal_appearances(self, appearances: list[TerminalAppearance]) -> None:
        self.replace_configuration(self.configuration_with_terminal_appearances(appearances))

    def update_terminal_settings(
        self,
        font_family: str,
        font_size: int,
        foreground: str,
        background: str,
        split_separator_color: str | None = None,
        split_separator_thickness: int | None = None,
        ls_colors: str | None = None,
        prompt_enabled: bool | None = None,
        prompt_template: str | None = None,
        prompt_color: str | None = None,
        show_session_status_bar: bool | None = None,
        show_status_bar_button: bool | None = None,
        terminal_appearances: list[TerminalAppearance] | None = None,
    ) -> None:
        self.ensure_writable()
        current = self.data.terminal
        terminal = TerminalSettings(
            show_status_bar_button=(current.show_status_bar_button
                                    if show_status_bar_button is None else show_status_bar_button),
            font_family=font_family.strip() or DEFAULT_TERMINAL_FONT_FAMILY,
            font_size=max(6, min(font_size, 72)),
            foreground=foreground.strip() or DEFAULT_TERMINAL_FOREGROUND,
            background=background.strip() or DEFAULT_TERMINAL_BACKGROUND,
            split_separator_color=(
                split_separator_color if split_separator_color is not None else current.split_separator_color
            ).strip() or DEFAULT_SPLIT_SEPARATOR_COLOR,
            split_separator_thickness=max(
                1,
                min(
                    split_separator_thickness if split_separator_thickness is not None else current.split_separator_thickness,
                    MAX_SPLIT_SEPARATOR_THICKNESS,
                ),
            ),
            ls_colors=ls_colors if ls_colors is not None else current.ls_colors,
            ansi_palette=current.ansi_palette or DEFAULT_ANSI_PALETTE.copy(),
            prompt_enabled=current.prompt_enabled if prompt_enabled is None else prompt_enabled,
            prompt_template=(prompt_template if prompt_template is not None else current.prompt_template) if (prompt_template if prompt_template is not None else current.prompt_template).strip() else r"\u@\h:\w\$ ",
            prompt_color=(prompt_color if prompt_color is not None else current.prompt_color).strip() or DEFAULT_PROMPT_COLOR,
        )
        app = replace(
            self.data.app,
            terminal_colors_by_theme=self.data.app.terminal_colors_by_theme.copy(),
        )
        if show_session_status_bar is not None:
            app.show_session_status_bar = show_session_status_bar
        if terminal_appearances is not None and terminal_appearances != self.data.terminal_appearances:
            candidate = self.configuration_with_terminal_appearances(terminal_appearances)
            self.replace_configuration(
                replace(candidate, terminal=terminal, app=app),
                save_terminal_preferences=True,
            )
            return
        contents = self.settings_store.serialize(app, terminal)
        atomic_write(self.settings_store.path.resolve(), contents)
        self.settings_store.revision = saved_file_revision(self.settings_store.path, contents)
        self.data.app = self.settings_store.app = app
        self.data.terminal = self.settings_store.terminal = terminal

    def update_app_settings(self, app: AppSettings, *, dark_glow_border_color: str | None = None) -> None:
        self.ensure_writable()
        current = self.data.app
        remember_terminal_theme_colors(current, self.data.terminal)
        self.data.app = AppSettings(
            theme=app.theme if app.theme in APP_THEMES else "system",
            dark_glow_border_color=normalize_dark_glow_border_color(
                current.dark_glow_border_color if dark_glow_border_color is None else dark_glow_border_color
            ),
            terminal_colors_by_theme={
                theme: colors.copy() for theme, colors in current.terminal_colors_by_theme.items()
            },
            language=app.language if app.language in LANGUAGES else detect_system_language(),
            close_tab_on_disconnect=app.close_tab_on_disconnect,
            close_tab_on_ssh_exit=app.close_tab_on_ssh_exit,
            open_local_terminal_on_startup=app.open_local_terminal_on_startup,
            restore_sessions_on_startup=app.restore_sessions_on_startup,
            show_sidebar_on_startup=app.show_sidebar_on_startup,
            connection_sidebar_width=current.connection_sidebar_width,
            notes_sidebar_width=current.notes_sidebar_width,
            show_session_status_bar=app.show_session_status_bar,
            audible_bell=app.audible_bell,
            confirm_multiline_paste=app.confirm_multiline_paste is not False,
            copy_on_selection=app.copy_on_selection is True,
            confirm_disconnect=app.confirm_disconnect,
            confirm_close_app=app.confirm_close_app,
            send_password_shortcut=app.send_password_shortcut,
            send_password_enter=app.send_password_enter,
            connection_storage_mode=current.connection_storage_mode,
            statistics_enabled=current.statistics_enabled,
            sftp_enabled=current.sftp_enabled,
            debug_enabled=app.debug_enabled,
            notes_editor=current.notes_editor.copy(),
            keybindings=normalize_keybindings(current.keybindings),
        )
        apply_terminal_theme_colors(self.data.app, self.data.terminal)
        self.save_settings()

    def update_notes_editor(self, values: dict[str, Any]) -> None:
        self.ensure_writable()
        candidate = replace(self.data.app, notes_editor={**self.data.app.notes_editor, **values})
        self.data.app = normalize_app_settings(candidate)
        self.save_settings()

    def update_optional_tools(self, *, statistics_enabled: bool, sftp_enabled: bool) -> None:
        self.ensure_writable()
        self.data.app.statistics_enabled = statistics_enabled
        self.data.app.sftp_enabled = sftp_enabled
        self.save_settings()

    def update_keybindings(self, keybindings: dict[str, str], *, previous: dict[str, str] | None = None) -> None:
        self.ensure_writable()
        live_actions = {snippet_action(snippet.id) for snippet in self.data.snippets}
        for action, value in keybindings.items():
            if (is_snippet_action(action) and action not in live_actions and value
                    and (previous is None or value != previous.get(action, ""))):
                raise KeybindingError("keybindings_changed")
        current = {action: value for action, value in self.data.app.keybindings.items()
                   if not is_snippet_action(action) or action in live_actions}
        updates = {action: value for action, value in keybindings.items()
                   if not is_snippet_action(action) or action in live_actions}
        self.data.app.keybindings = merge_keybindings(current, updates, previous)
        self.save_settings()
