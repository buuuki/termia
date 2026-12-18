# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Versioned and protected persistence for the separate notes file."""
from __future__ import annotations

import base64
import json
import zlib
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .config_io import (
    CONNECTION_STORAGE_ENCRYPTED,
    CONNECTION_STORAGE_MODES,
    CONNECTION_STORAGE_OBFUSCATED,
    CONNECTION_STORAGE_PLAIN,
    MAX_STORAGE_BYTES,
    StorageLimitError,
    atomic_write,
    bounded_decompress,
    decoded_json_bytes,
    decrypt_envelope,
    encrypted_envelope,
    read_storage_json,
    storage_json_bytes,
    unique_json_fields,
)
from .models import Note, NoteCategory
from .notes import (
    normalize_note,
    normalized_note_categories,
    note_category_move_allowed,
)

CURRENT_NOTES_SCHEMA_VERSION = 3
NOTES_OBFUSCATED_FORMAT = "termia-notes-obfuscated-v1"
NOTES_ENCRYPTED_FORMAT = "termia-notes-encrypted-v1"
NOTES_EXPORT_FORMAT = "termia-notes-export-v1"
NOTES_EXPORT_ENCRYPTED_FORMAT = "termia-notes-export-encrypted-v1"
NOTES_TRANSFER_FORMATS = (
    NOTES_EXPORT_FORMAT, NOTES_EXPORT_ENCRYPTED_FORMAT, NOTES_ENCRYPTED_FORMAT, NOTES_OBFUSCATED_FORMAT,
)


def notes_payload(
    notes: list[Note], categories: list[NoteCategory],
) -> dict[str, Any]:
    return {
        "schema_version": CURRENT_NOTES_SCHEMA_VERSION,
        "categories": [
            asdict(category)
            for category in normalized_note_categories(categories, notes)
        ],
        "notes": [asdict(note) for note in notes],
    }


def encode_notes_payload(
    payload: dict[str, Any], storage_mode: str, password: str | None = None,
) -> dict[str, Any]:
    mode = storage_mode if storage_mode in CONNECTION_STORAGE_MODES else CONNECTION_STORAGE_PLAIN
    raw = decoded_json_bytes(payload)
    if mode == CONNECTION_STORAGE_OBFUSCATED:
        return {
            "format": NOTES_OBFUSCATED_FORMAT,
            "encoding": "zlib+base64",
            "payload": base64.b64encode(zlib.compress(raw)).decode("ascii"),
        }
    if mode == CONNECTION_STORAGE_ENCRYPTED:
        return encrypted_envelope(raw, password, NOTES_ENCRYPTED_FORMAT)
    return payload


def encode_notes_export(
    notes: list[Note], categories: list[NoteCategory], password: str | None = None,
) -> dict[str, Any]:
    payload = notes_payload(notes, categories)
    raw = decoded_json_bytes(payload)
    if password:
        return encrypted_envelope(raw, password, NOTES_EXPORT_ENCRYPTED_FORMAT)
    return {"format": NOTES_EXPORT_FORMAT, **payload}


def decode_notes_payload(
    raw_payload: dict[str, Any], password: str | None = None, *, validate: bool = True,
    unique: bool = False,
) -> dict[str, Any]:
    if not isinstance(raw_payload, dict):
        raise ValueError("Notes payload must contain a JSON object.")
    format_name = raw_payload.get("format")
    hook = unique_json_fields if unique else None
    if format_name in {NOTES_ENCRYPTED_FORMAT, NOTES_EXPORT_ENCRYPTED_FORMAT}:
        raw = decrypt_envelope(raw_payload, password)
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=hook)
    elif format_name == NOTES_OBFUSCATED_FORMAT:
        encoded = raw_payload.get("payload")
        if not isinstance(encoded, str):
            raise ValueError("Obfuscated notes payload is invalid.")
        try:
            if len(encoded) > MAX_STORAGE_BYTES:
                raise StorageLimitError()
            raw = bounded_decompress(base64.b64decode(encoded, validate=True))
            payload = json.loads(raw.decode("utf-8"), object_pairs_hook=hook)
        except StorageLimitError:
            raise
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("Could not decode obfuscated notes.") from exc
    elif format_name == NOTES_EXPORT_FORMAT:
        payload = {key: value for key, value in raw_payload.items() if key != "format"}
    elif format_name is None:
        decoded_json_bytes(raw_payload)
        payload = raw_payload
    else:
        raise ValueError("Unsupported notes file format.")
    if not isinstance(payload, dict):
        raise ValueError("Notes payload must contain a JSON object.")
    decoded_json_bytes(payload)
    return validate_notes_payload(payload) if validate else payload


def validate_notes_payload(payload: dict[str, Any]) -> dict[str, Any]:
    version = payload.get("schema_version", 0)
    if not isinstance(version, int) or version < 0 or version > CURRENT_NOTES_SCHEMA_VERSION:
        raise ValueError("Notes file uses an unsupported schema version.")
    raw_notes = payload.get("notes", [])
    raw_categories = payload.get("categories", [])
    if not isinstance(raw_notes, list) or not isinstance(raw_categories, list):
        raise ValueError("Notes and categories must be lists.")
    notes: list[Note] = []
    ids: set[str] = set()
    for item in raw_notes:
        if not isinstance(item, dict):
            raise ValueError("A note entry is invalid.")
        try:
            note = normalize_note(
                item.get("id", "") if isinstance(item.get("id", ""), str) else "",
                item.get("title", "") if isinstance(item.get("title", ""), str) else "",
                item.get("content", "") if isinstance(item.get("content", ""), str) else "",
                item.get("category", "") if isinstance(item.get("category", ""), str) else "",
                item.get("server_id") if isinstance(item.get("server_id"), str) else None,
                item.get("created_at") if isinstance(item.get("created_at"), str) else None,
                item.get("modified_at") if isinstance(item.get("modified_at"), str) else None,
            )
        except ValueError as exc:
            raise ValueError("A note entry is invalid or incomplete.") from exc
        if note.id in ids:
            raise ValueError("Notes file contains duplicate note IDs.")
        ids.add(note.id)
        notes.append(note)
    if version < 2:
        if any(not isinstance(item, str) for item in raw_categories):
            raise ValueError("Legacy note categories must be names.")
        legacy_keys = [item.strip().casefold() for item in raw_categories]
        if any(not item for item in legacy_keys) or len(set(legacy_keys)) != len(legacy_keys):
            raise ValueError("Notes file contains invalid or duplicate categories.")
    categories = normalized_note_categories(raw_categories, notes)
    if version >= 2:
        if any(
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or (item.get("server_id") is not None and not isinstance(item.get("server_id"), str))
            for item in raw_categories
        ):
            raise ValueError("Scoped note categories are invalid.")
        raw_keys = [
            (
                (item.get("server_id") or None), item["name"].strip().casefold(),
            )
            for item in raw_categories
        ]
        if any(not name for _scope, name in raw_keys) or len(set(raw_keys)) != len(raw_keys):
            raise ValueError("Notes file contains invalid or duplicate categories.")
    if version < 3:
        categories = [NoteCategory(item.name, item.server_id) for item in categories]
    else:
        if any(
            item.get("parent") is not None
            and (not isinstance(item["parent"], str) or not item["parent"].strip())
            for item in raw_categories
        ):
            raise ValueError("Note category parents are invalid.")
        names = {(item.server_id, item.name.casefold()): item.name for item in categories}
        categories = [
            NoteCategory(item.name, item.server_id,
                         names.get((item.server_id, item.parent.casefold()), item.parent)
                         if item.parent else None)
            for item in categories
        ]
        if any(not note_category_move_allowed(categories, item.name, item.parent, item.server_id)
               for item in categories):
            raise ValueError("Note category hierarchy contains missing parents or cycles.")
    canonical = {
        (category.server_id, category.name.casefold()): category.name
        for category in categories
    }
    for note in notes:
        if note.category:
            note.category = canonical[(note.server_id, note.category.casefold())]
    return {
        "schema_version": CURRENT_NOTES_SCHEMA_VERSION,
        "categories": [asdict(category) for category in categories],
        "notes": [asdict(note) for note in notes],
    }


def notes_from_payload(
    payload: dict[str, Any],
) -> tuple[list[Note], list[NoteCategory]]:
    validated = validate_notes_payload(payload)
    notes = [Note(**item) for item in validated["notes"]]
    return notes, [NoteCategory(**item) for item in validated["categories"]]


def transfer_notes_from_payload(payload: dict) -> tuple[list[Note], list[NoteCategory]]:
    """Reject malformed fields before the compatibility reader can coerce or omit them."""
    version = payload.get("schema_version", 0)
    if type(version) is not int or not 0 <= version <= CURRENT_NOTES_SCHEMA_VERSION:
        raise ValueError("Unsupported notes schema.")
    if payload.keys() - {"schema_version", "notes", "categories"}:
        raise ValueError("Unexpected notes fields.")
    notes, categories = payload.get("notes"), payload.get("categories")
    if not isinstance(notes, list) or not isinstance(categories, list):
        raise TypeError("Notes and categories must both be present.")
    for model, records in ((Note, notes), (NoteCategory, categories if version >= 2 else [])):
        for item in records:
            if not isinstance(item, dict) or item.keys() - model.__dataclass_fields__.keys():
                raise ValueError("Invalid note or category record.")
            for key, value in item.items():
                if key in ("server_id", "parent") and value is None:
                    continue
                if not isinstance(value, str):
                    raise TypeError("Invalid note or category field.")
                if key in ("id", "server_id") and (not value or value != value.strip()):
                    raise ValueError("Invalid note or server identifier.")
                if key == "parent" and version < 3:
                    raise ValueError("Legacy categories cannot have a parent.")
    records, groups = notes_from_payload(payload)
    if version >= 2 and len(groups) != len(categories):
        raise ValueError("A note refers to a missing category.")
    return records, groups


def read_notes_file(
    path: Path, password: str | None = None,
) -> tuple[list[Note], list[NoteCategory]]:
    payload = read_storage_json(path)
    if not isinstance(payload, dict):
        raise ValueError("Notes file must contain a JSON object.")
    return notes_from_payload(decode_notes_payload(payload, password))


def write_notes_file(
    path: Path,
    notes: list[Note],
    categories: list[NoteCategory],
    storage_mode: str,
    password: str | None = None,
) -> bytes:
    contents = stored_notes_bytes(notes, categories, storage_mode, password)
    atomic_write(path, contents)
    return contents


def stored_notes_bytes(
    notes: list[Note],
    categories: list[NoteCategory],
    storage_mode: str,
    password: str | None,
) -> bytes:
    return storage_json_bytes(encode_notes_payload(notes_payload(notes, categories), storage_mode, password))


def export_notes_file(
    path: Path, notes: list[Note], categories: list[NoteCategory],
    password: str | None = None,
) -> None:
    encoded = encode_notes_export(notes, categories, password)
    atomic_write(path, storage_json_bytes(encoded))


def import_notes_file(
    path: Path, password: str | None = None,
) -> tuple[list[Note], list[NoteCategory]]:
    return read_notes_file(path, password)
