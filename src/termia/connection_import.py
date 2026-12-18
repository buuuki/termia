# SPDX-License-Identifier: GPL-3.0-or-later
"""Select JSON sections and review their dependencies before replacing data."""
from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path

from .config_io import (
    CONNECTION_STORAGE_PLAIN,
    StorageLimitError,
    connection_section_data,
    connection_storage_mode_from_payload,
    connections_payload,
    decoded_connections_payload,
    parse_storage_json,
    read_storage_bytes,
)
from .keybindings import SNIPPET_ACTION_PREFIX, is_snippet_action
from .migrations import (
    CURRENT_CONNECTIONS_SCHEMA_VERSION,
    migrate_connections_payload,
    migrate_embedded_settings_payload,
)
from .models import (
    CommandSnippet,
    Group,
    LocalTerminalProfile,
    Note,
    NoteCategory,
    Server,
    StoreData,
    Workspace,
)
from .notes_io import (
    CURRENT_NOTES_SCHEMA_VERSION,
    NOTES_TRANSFER_FORMATS,
    decode_notes_payload,
    transfer_notes_from_payload,
)
from .profile_transaction import ImportTargetChanged

# Category labels are separate from the on-disk keys. Older files may
# include only one of the two fields belonging to a category.
FIELDS = {
    "connections": ("groups", "servers"),
    "local_terminals": ("local_terminals",),
    "workspaces": ("workspaces",),
    "snippets": ("snippets", "snippet_categories"),
    "appearances": ("terminal_appearances",),
    "notes": ("notes", "note_categories"),
}


def layout_references(node: dict) -> Iterator[tuple[str, str]]:
    if node["type"] == "split":
        yield from layout_references(node["start"])
        yield from layout_references(node["end"])
    elif node["connection_id"]:
        field = "servers" if node["connection_type"] == "server" else "local_terminals"
        yield field, node["connection_id"]


def _references(data: StoreData) -> Iterator[tuple[str, str, str]]:
    """Yield the owning field, referenced field and referenced ID."""
    for group in data.groups:
        if group.parent_id:
            yield "groups", "groups", group.parent_id
    for server in data.servers:
        if server.group_id is not None:
            yield "servers", "groups", server.group_id
    for field in ("servers", "local_terminals"):
        for profile in getattr(data, field):
            if profile.terminal_appearance_id:
                yield field, "terminal_appearances", profile.terminal_appearance_id
    for snippet in data.snippets:
        if snippet.scope != "global":
            yield "snippets", "servers" if snippet.scope == "server" else "groups", snippet.target_id
    for workspace in data.workspaces:
        for tab in workspace.tabs:
            for target, key in layout_references(tab["layout"]):
                yield "workspaces", target, key
    for note in (*data.notes, *data.note_categories):
        if note.server_id:
            yield "notes", "servers", note.server_id
    for action, shortcut in data.app.keybindings.items():
        if shortcut and is_snippet_action(action):
            yield "keybindings", "snippets", action.removeprefix(SNIPPET_ACTION_PREFIX)


def _index(data: StoreData) -> dict[str, dict]:
    index = {}
    for fields in FIELDS.values():
        for field in fields:
            if field in ("snippet_categories", "note_categories"):
                continue
            records = getattr(data, field)
            ids = {item.id: item for item in records}
            if len(ids) != len(records) or any(not key.strip() for key in ids):
                raise ValueError("Invalid or duplicate identifier")
            index[field] = ids
    return index


# Sidebar rendering recurses for every level. Check the full depth before saving.
MAX_IMPORT_GROUP_DEPTH = 128


def _validate_groups(groups: dict) -> None:
    depths: dict[str | None, int] = {None: 0}
    for group in groups.values():
        identifier = group.id
        chain: dict[str, None] = {}
        while identifier not in depths:
            if identifier in chain or identifier not in groups or len(chain) >= MAX_IMPORT_GROUP_DEPTH:
                raise ValueError("Invalid group hierarchy")
            chain[identifier] = None
            identifier = groups[identifier].parent_id
        depth = depths[identifier]
        if depth + len(chain) > MAX_IMPORT_GROUP_DEPTH:
            raise ValueError("Group hierarchy is too deep")
        for key in reversed(chain):
            depth += 1
            depths[key] = depth


def _endpoint(server: Server) -> tuple[str, str, int]:
    return server.host, server.user, server.port


def _personal_notes(
    notes: list[Note], categories: list[NoteCategory], detached: set[str],
) -> tuple[list[Note], list[NoteCategory]]:
    """Keep distinct trees when previously separate scopes become personal."""
    used = {item.name.casefold() for item in categories if item.server_id is None}
    names = {}
    next_suffix = {}
    for item in categories:
        if item.server_id not in detached:
            continue
        name = item.name
        key = name.casefold()
        suffix = next_suffix.get(key, 2)
        while name.casefold() in used:
            name = f"{item.name} ({suffix})"
            suffix += 1
        next_suffix[key] = suffix
        used.add(name.casefold())
        names[item.server_id, item.name] = name
    # The reader canonicalizes category and parent names within the original scope.
    groups = [
        NoteCategory(
            names[item.server_id, item.name], None,
            names[item.server_id, item.parent] if item.parent else None,
        ) if item.server_id in detached else item
        for item in categories
    ]
    records = [
        replace(note, server_id=None, category=names[note.server_id, note.category] if note.category else "")
        if note.server_id in detached else note
        for note in notes
    ]
    return records, groups


def statistics_conflict(current: StoreData, incoming: StoreData) -> bool:
    """Retained counters must not move to a different SSH endpoint."""
    counts = current.statistics.server_connections
    previous = {item.id: _endpoint(item) for item in current.servers}
    return any(
        # A retained counter alone cannot prove the identity of a deleted server.
        item.id in counts and previous.get(item.id) != _endpoint(item)
        for item in incoming.servers
    )


ImportRevision = tuple[tuple[int, ...] | None, ...]


def _fill_split_positions(node: object) -> None:
    if isinstance(node, dict) and node.get("type") == "split":
        node.setdefault("position", 0.5)
        _fill_split_positions(node.get("start"))
        _fill_split_positions(node.get("end"))


def _fill_missing_defaults(stored: dict) -> None:
    """Only supply omitted defaults. Never repair, filter or trim stored values."""
    for key in ("groups", "local_terminals", "workspaces", "snippets", "snippet_categories", "terminal_appearances"):
        stored.setdefault(key, [])
    for key, model in (
        ("groups", Group), ("servers", Server), ("local_terminals", LocalTerminalProfile),
        ("snippets", CommandSnippet), ("workspaces", Workspace),
    ):
        records = stored.get(key)
        if not isinstance(records, list):
            raise ImportTargetChanged
        try:
            stored[key] = [asdict(model(**record)) for record in records]
        except (TypeError, RecursionError) as error:
            raise ImportTargetChanged from error
    for workspace in stored["workspaces"]:
        if not isinstance(workspace["tabs"], list):
            raise ImportTargetChanged
        for tab in workspace["tabs"]:
            if isinstance(tab, dict):
                _fill_split_positions(tab.get("layout"))


def verify_destination(data: StoreData, snapshot: bytes | None, password: str | None) -> None:
    """Compare the transaction snapshot before any lossy startup normalization."""
    if snapshot is None:
        if any(getattr(data, field) for name, fields in FIELDS.items() if name != "notes" for field in fields):
            raise ImportTargetChanged
        return
    try:
        raw = parse_storage_json(snapshot, unique=True)
        stored = decoded_connections_payload(raw, password, unique=True)
    except StorageLimitError:
        raise
    except (ValueError, TypeError, RecursionError) as error:
        raise ImportTargetChanged from error
    if connection_storage_mode_from_payload(raw) != data.app.connection_storage_mode:
        raise ImportTargetChanged
    expected = connections_payload(
        data.groups, data.servers, data.local_terminals, CONNECTION_STORAGE_PLAIN,
        workspaces=data.workspaces, snippets=data.snippets, snippet_categories=data.snippet_categories,
        terminal_appearances=data.terminal_appearances,
    )
    if stored == expected:
        return
    _fill_missing_defaults(stored)
    if stored != expected:
        raise ImportTargetChanged


class ConnectionImport:
    """Decode once. Only fields explicitly selected from the file may change."""

    def __init__(
        self, path: Path, password: str | None, current: StoreData, *, in_use: frozenset[tuple[str, str]],
        revision: ImportRevision | None = None,
    ):
        raw = parse_storage_json(read_storage_bytes(path), unique=True)
        note_payload = None
        if raw.get("format") in NOTES_TRANSFER_FORMATS:
            note_payload = decode_notes_payload(raw, password, validate=False, unique=True)
            payload = {}
        else:
            payload = decoded_connections_payload(raw, password, unique=True)
            if not payload.keys().isdisjoint(FIELDS["notes"]):
                # Do not mistake unrelated JSON or a partial list for a request
                # to clear the destination's notes and categories.
                if payload.get("schema_version") != CURRENT_CONNECTIONS_SCHEMA_VERSION or "categories" in payload:
                    raise ValueError("Invalid notes transfer.")
                note_payload = {
                    "schema_version": CURRENT_NOTES_SCHEMA_VERSION,
                    "notes": payload.get("notes"),
                    "categories": payload.get("note_categories"),
                }
        self.available = {
            category: tuple(field for field in fields if field in payload)
            for category, fields in FIELDS.items() if not payload.keys().isdisjoint(fields)
        }
        if "format" in payload:
            raise ValueError("Unsupported export")
        settings = payload.get("settings")
        self._incoming = StoreData()
        if self.available:
            payload, _ = migrate_connections_payload(payload)
            self._incoming = connection_section_data(payload)
            if settings is None and ("app" in payload or "terminal" in payload):
                settings, _ = migrate_embedded_settings_payload(payload)
        elif "app" in payload or "terminal" in payload:
            settings = payload
        if note_payload is not None:
            self._incoming.notes, self._incoming.note_categories = transfer_notes_from_payload(note_payload)
            self.available["notes"] = FIELDS["notes"]
        if settings is not None:
            if not isinstance(settings, dict) or settings.keys().isdisjoint({"app", "terminal"}):
                raise ValueError("Invalid preferences")
            self.available["settings"] = ()
        if not self.available:
            raise ValueError("No supported sections")
        self._source_endpoints = {server.id: _endpoint(server) for server in self._incoming.servers}
        self._settings = settings
        self.revision = revision
        self._original = deepcopy(current)
        self._in_use = in_use
        self.storage_mode = current.app.connection_storage_mode
        self.counts = {
            field: (len(getattr(current, field)), len(getattr(self._incoming, field)))
            for fields in self.available.values() for field in fields
        }
        self.select(set(self.available))

    def select(self, categories: set[str]) -> None:
        current = self._original
        self.settings = self._settings if "settings" in categories else None
        self._updates = {
            field: getattr(self._incoming, field)
            for category in categories for field in self.available[category]
        }
        self.missing_profiles = self.missing_appearance = self.orphan_notes = False
        self.problem = None
        if not self._updates:
            return

        # A connection can be shared without the appearance library. Retain the
        # link if the destination has the same ID, otherwise preview the fallback.
        appearances = {item.id for item in self._updates.get("terminal_appearances", current.terminal_appearances)}
        for field in ("servers", "local_terminals"):
            if field in self._updates:
                records = self._updates[field].copy()
                for index, item in enumerate(records):
                    if item.terminal_appearance_id is not None and item.terminal_appearance_id not in appearances:
                        self.missing_appearance = True
                        records[index] = replace(item, terminal_appearance_id=None)
                self._updates[field] = records

        if self.imports_notes:
            servers = {item.id: _endpoint(item) for item in self._updates.get("servers", current.servers)}
            detached = {
                item.server_id
                for field in FIELDS["notes"] for item in self._updates[field]
                if item.server_id and (
                    item.server_id not in servers or self._source_endpoints.get(item.server_id) != servers[item.server_id]
                )
            }
            if detached:
                self.orphan_notes = True
                self._updates["notes"], self._updates["note_categories"] = _personal_notes(
                    self._incoming.notes, self._incoming.note_categories, detached,
                )
        candidate = replace(current, **self._updates)
        before, after = _index(current), _index(candidate)
        _validate_groups(after["groups"])
        if statistics_conflict(current, candidate):
            self.problem = "import_conflict"
        for owner, target, key in _references(candidate):
            old, new = before[target].get(key), after[target].get(key)
            if owner in self._updates:
                if new is None:
                    if owner == "workspaces":
                        self.missing_profiles = True
                    elif owner == "snippets":
                        self.problem = "import_snippet_target"
                    else:
                        self.problem = "import_conflict"
                # An imported pane or snippet cannot identify a retained server by ID alone.
                elif (
                    target == "servers" and target not in self._updates
                    and self._source_endpoints.get(key) != _endpoint(new)
                ):
                    self.problem = "import_ssh_target"
                continue
            if target not in self._updates or old == new:
                continue
            # Editing a linked style or a connection's display name keeps its identity.
            if target == "terminal_appearances" and new is not None:
                continue
            # A missing SSH pane must not start resolving to a newly imported server by ID alone.
            if owner == "workspaces" and target == "local_terminals" and old is None:
                continue
            if target == "servers" and old and new and _endpoint(old) == _endpoint(new):
                continue
            if owner == "notes" and new is None:
                self.orphan_notes = True
                continue
            if owner == "keybindings" and (new is None or self.settings is not None):
                continue
            # A retained section must not silently point to a different record.
            self.problem = "import_conflict"
        if any(field in self._updates and before[field].get(key) != after[field].get(key)
               and not (field == "terminal_appearances" and key in after[field])
               for field, key in self._in_use):
            self.problem = "import_in_use"

    @property
    def imports_notes(self) -> bool:
        return "notes" in self._updates

    @property
    def imports_connections_data(self) -> bool:
        return bool(self._updates.keys() - FIELDS["notes"])

    @property
    def imports_snippets(self) -> bool:
        return "snippets" in self._updates

    @property
    def settings_only(self) -> bool:
        return self.settings is not None and not self._updates

    def verify_destination(self, snapshot: bytes | None, password: str | None) -> None:
        verify_destination(self._original, snapshot, password)

    def merge(self, current: StoreData) -> StoreData:
        # Usage counters can change while the dialog is open and are never replaced.
        if current != replace(self._original, statistics=current.statistics):
            raise ImportTargetChanged
        if self.problem or not (self._updates or self.settings):
            raise ValueError(self.problem)
        result = replace(current, **self._updates)
        if statistics_conflict(current, result):
            raise ImportTargetChanged
        return result
