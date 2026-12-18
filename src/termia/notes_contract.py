# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile data and write operations used by the Notes interface."""
from __future__ import annotations

from collections.abc import Callable
from copy import copy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .i18n import translate_key
from .models import Note, NoteCategory
from .notes_io import export_notes_file, import_notes_file

if TYPE_CHECKING:
    from .stores import ConnectionStore


@dataclass(frozen=True)
class NoteServer:
    id: str
    name: str


class NotesData:
    def __init__(self, store: ConnectionStore, *, remember_server: Callable[[str], None] | None = None) -> None:
        self._store = store
        self._remember_server = remember_server

    def _remember_scopes(self, records: list[Note] | list[NoteCategory]) -> None:
        if self._remember_server is not None:
            for record in records:
                if record.server_id:
                    self._remember_server(record.server_id)

    @property
    def read_only(self) -> bool:
        return self._store.read_only

    @property
    def encryption_locked(self) -> bool:
        return self._store.encryption_locked

    def notes(self) -> list[Note]:
        self._remember_scopes(self._store.data.notes)
        return [copy(note) for note in self._store.data.notes]

    def find_note(self, note_id: str) -> Note | None:
        return next((copy(note) for note in self._store.data.notes if note.id == note_id), None)

    def categories(self) -> list[NoteCategory]:
        self._remember_scopes(self._store.data.note_categories)
        return list(self._store.data.note_categories)

    def servers(self) -> list[NoteServer]:
        return [NoteServer(server.id, server.name) for server in self._store.data.servers]

    def editor_settings(self) -> dict[str, Any]:
        return self._store.data.app.notes_editor.copy()

    def update_editor_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        if self.read_only or self.encryption_locked:
            # A read-only profile may still customize this instance's view.
            self._store.data.app.notes_editor = {**self.editor_settings(), **values}
        else:
            self._store.update_notes_editor(values)
        return self.editor_settings()

    def sidebar_width(self) -> int:
        return self._store.data.app.notes_sidebar_width

    def save_sidebar_width(self, width: int) -> None:
        if self.read_only or self.encryption_locked or self.sidebar_width() == width:
            return
        self._store.data.app.notes_sidebar_width = width
        self._store.save_settings()

    def add_note(self, title: str, content: str, category: str, server_id: str | None) -> Note:
        return copy(self._store.add_note(title, content, category, server_id))

    def update_note(
        self, note_id: str, title: str, content: str, category: str, server_id: str | None,
    ) -> None:
        self._store.update_note(note_id, title, content, category, server_id)

    def delete_note(self, note_id: str) -> None:
        self._store.delete_note(note_id)

    def has_note_category(self, name: str, server_id: str | None) -> bool:
        return self._store.has_note_category(name, server_id)

    def add_note_category(self, name: str, server_id: str | None) -> None:
        self._store.add_note_category(name, server_id)

    def move_note_category(self, name: str, parent: str | None, server_id: str | None) -> None:
        self._store.move_note_category(name, parent, server_id)

    def rename_note_category(self, name: str, new_name: str, server_id: str | None) -> None:
        self._store.rename_note_category(name, new_name, server_id)

    def duplicate_note_category(self, name: str, new_name: str, server_id: str | None) -> None:
        self._store.duplicate_note_category(name, new_name, server_id)

    def delete_note_category(self, name: str, server_id: str | None) -> None:
        self._store.delete_note_category(name, server_id)

    def export_notes(self, path: Path, password: str | None) -> None:
        store = self._store
        language = store.data.app.language
        if store.notes_file_store.recovery_messages:
            raise ValueError(translate_key("profile_recovery_failed", language))
        try:
            store.checked_export_destination(path)
        except FileExistsError as error:
            raise FileExistsError(translate_key("export_exists", language)) from error
        except ValueError as error:
            raise ValueError(translate_key("export_config_incomplete", language)) from error
        # Preserve the Notes writer's atomic replacement of the chosen directory entry.
        export_notes_file(path, store.data.notes, store.data.note_categories, password)

    @staticmethod
    def read_import(path: Path, password: str | None) -> tuple[list[Note], list[NoteCategory]]:
        return import_notes_file(path, password)

    def replace_notes(self, notes: list[Note], categories: list[NoteCategory]) -> None:
        store = self._store
        store.ensure_writable()
        previous_notes = store.data.notes
        previous_categories = store.data.note_categories
        if previous_notes or previous_categories:
            store.notes_file_store.backup_current_file()
        store.data.notes = [copy(note) for note in notes]
        store.data.note_categories = list(categories)
        try:
            store.save_notes()
        except (OSError, ValueError, RuntimeError):
            store.data.notes = previous_notes
            store.data.note_categories = previous_categories
            store.notes_file_store.replace_data(previous_notes, previous_categories)
            raise
