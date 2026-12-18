# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistence boundary for notes and categories."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .config_io import (
    CONNECTION_STORAGE_ENCRYPTED,
    CONNECTION_STORAGE_OBFUSCATED,
    CONNECTION_STORAGE_PLAIN,
    InvalidMasterPasswordError,
    MissingMasterPasswordError,
    StorageLimitError,
    read_storage_json,
)
from .models import Note, NoteCategory
from .notes import normalized_note_categories
from .notes_io import (
    CURRENT_NOTES_SCHEMA_VERSION,
    NOTES_ENCRYPTED_FORMAT,
    NOTES_EXPORT_ENCRYPTED_FORMAT,
    NOTES_OBFUSCATED_FORMAT,
    atomic_write,
    decode_notes_payload,
    notes_from_payload,
    read_notes_file,
    stored_notes_bytes,
    write_notes_file,
)
from .profile_transaction import saved_file_revision


class NotesFileStore:
    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        self.path = path
        self.read_only = read_only
        self.notes: list[Note] = []
        self.categories: list[NoteCategory] = []
        self.recovery_messages: list[str] = []
        self.encryption_locked = False
        self.encryption_error = ""
        self._backup_before_save = False
        self.resource_limit_error = False
        self.revision = ()

    def load(self, storage_mode: str, password: str | None = None) -> str:
        if self.resource_limit_error:
            return storage_mode  # A fresh instance is required after an explicit recovery.
        self.encryption_locked = False
        self.encryption_error = ""
        self.revision = saved_file_revision(self.path)
        if not self.path.exists():
            self.notes, self.categories = [], []
            return storage_mode
        try:
            raw = read_storage_json(self.path)
            payload = decode_notes_payload(raw, password, validate=False)
            notes, categories = notes_from_payload(payload)
            self._backup_before_save = payload.get("schema_version", 0) < CURRENT_NOTES_SCHEMA_VERSION
        except StorageLimitError:
            self.resource_limit_error = True
            return storage_mode
        except MissingMasterPasswordError:
            self.encryption_locked = True
            return storage_mode
        except InvalidMasterPasswordError as exc:
            self.encryption_locked = True
            self.encryption_error = str(exc)
            return storage_mode
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            backup = self.backup_invalid_file()
            self.recovery_messages.append(str(backup or self.path))
            self.notes, self.categories = [], []
            return storage_mode
        self.notes, self.categories = notes, categories
        # Never lower the protection of existing notes during startup.
        if raw.get("format") in (NOTES_ENCRYPTED_FORMAT, NOTES_EXPORT_ENCRYPTED_FORMAT):
            return CONNECTION_STORAGE_ENCRYPTED
        if raw.get("format") == NOTES_OBFUSCATED_FORMAT:
            if storage_mode != CONNECTION_STORAGE_ENCRYPTED:
                return CONNECTION_STORAGE_OBFUSCATED
        elif storage_mode == CONNECTION_STORAGE_PLAIN:
            return storage_mode
        if not self.read_only:
            self.save(storage_mode, password)
        return storage_mode

    def save(self, storage_mode: str, password: str | None = None) -> None:
        if self.read_only or self.resource_limit_error:
            return
        if self._backup_before_save:
            self.backup_current_file()
            self._backup_before_save = False
        contents = write_notes_file(
            self.path,
            self.notes,
            self.categories,
            storage_mode,
            password,
        )
        self.revision = saved_file_revision(self.path, contents)

    def saved_server_ids(self, password: str | None) -> set[str]:
        """Read associations without reloading, migrating or saving the notes file."""
        try:
            notes, categories = read_notes_file(self.path, password)
        except FileNotFoundError:
            return set()
        return {item.server_id for item in (*notes, *categories) if item.server_id}

    def prepare_replacement(
        self, notes: list[Note], categories: list[NoteCategory], storage_mode: str, password: str | None,
        *, backup: bool = False,
    ) -> bytes:
        contents = stored_notes_bytes(notes, categories, storage_mode, password)
        if backup or self._backup_before_save:
            self.backup_current_file()
        return contents

    def adopt_replacement(self, notes: list[Note], categories: list[NoteCategory]) -> None:
        self.replace_data(notes, categories)
        self._backup_before_save = False

    def backup_invalid_file(self) -> Path | None:
        if not self.path.exists() or self.read_only:
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.invalid-{stamp}")
        suffix = 1
        while backup.exists():
            backup = self.path.with_name(f"{self.path.name}.invalid-{stamp}-{suffix}")
            suffix += 1
        try:
            atomic_write(backup, self.path.read_bytes())
        except OSError:
            return None
        return backup

    def backup_current_file(self) -> Path | None:
        if not self.path.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.backup-{stamp}")
        suffix = 1
        while backup.exists():
            backup = self.path.with_name(f"{self.path.name}.backup-{stamp}-{suffix}")
            suffix += 1
        atomic_write(backup, self.path.read_bytes())
        return backup

    def replace_data(
        self, notes: list[Note], categories: list[NoteCategory],
    ) -> None:
        self.notes = list(notes)
        self.categories = normalized_note_categories(categories, self.notes)
