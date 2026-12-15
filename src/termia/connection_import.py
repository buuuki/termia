# SPDX-License-Identifier: GPL-3.0-or-later
"""Review and merge the categories present in a connections export."""
from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
from uuid import uuid4

from .backup_selection import layout_references, required_by
from .config_io import (
    CONNECTION_STORAGE_PLAIN,
    StorageLimitError,
    connection_storage_mode_from_payload,
    connections_payload,
    decoded_connections_payload,
    parse_storage_json,
    read_connection_document,
)
from .keybindings import SNIPPET_ACTION_PREFIX, is_snippet_action
from .models import (
    CommandSnippet,
    Group,
    LocalTerminalProfile,
    Server,
    StoreData,
    Workspace,
)
from .snippets import MAX_SNIPPET_NAME_LENGTH, normalized_categories

# Category labels are separate from the on-disk keys. Older files may
# include only one of the two fields belonging to a category.
FIELDS = {
    "connections": ("groups", "servers"),
    "local_terminals": ("local_terminals",),
    "workspaces": ("workspaces",),
    "snippets": ("snippets", "snippet_categories"),
    "appearances": ("terminal_appearances",),
}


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
    for identifier in data.statistics.server_connections:
        yield "statistics", "servers", identifier


def _index(data: StoreData) -> dict[str, dict]:
    index = {}
    for fields in FIELDS.values():
        for field in fields:
            if field == "snippet_categories":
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


def import_index(data: StoreData) -> tuple[dict[str, dict], set[str]]:
    """Check imported IDs and report legacy workspaces with missing targets."""
    index = _index(data)
    _validate_groups(index["groups"])
    unavailable = set()
    for owner, target, key in _references(data):
        # Historical counters survive server removal. Still reserve those IDs
        # when appending so an old counter cannot attach to a new connection.
        if key not in index[target] and owner != "statistics":
            if owner != "workspaces":
                raise ValueError("Invalid reference in import")
            # A saved workspace can outlive a removed connection.
            unavailable.add(owner)
    return index, unavailable


def _copy_name(name: str, names: dict[str, int], limit: int | None = None) -> str:
    """Remember the next suffix for each name within its own scope."""
    key = name.strip().casefold()
    if key not in names:
        names[key] = 2
        return name
    suffix = names[key]
    while True:
        ending = f" ({suffix})"
        prefix = name if limit is None else name[:limit - len(ending)].rstrip()
        candidate = prefix + ending
        suffix += 1
        candidate_key = candidate.strip().casefold()
        if candidate_key not in names:
            names[key] = suffix
            names[candidate_key] = 2
            return candidate


def _append(
    current: StoreData, incoming: StoreData, fields: set[str], in_use: frozenset[tuple[str, str]],
) -> StoreData:
    """Reserve even orphaned IDs, so adding a record cannot reactivate a stale link."""
    reserved = {field: set(records) for field, records in _index(current).items()}
    for target, key in in_use:
        reserved[target].add(key)
    for _, target, key in _references(current):
        reserved[target].add(key)
    ids = {
        field: {item.id: str(uuid4()) if item.id in used else item.id for item in getattr(incoming, field)}
        for field, used in reserved.items() if field in fields
    }

    def mapped(field, key):
        return ids[field][key] if key else key

    def layout(node):
        if node["type"] == "split":
            return dict(node, start=layout(node["start"]), end=layout(node["end"]))
        field = "servers" if node["connection_type"] == "server" else "local_terminals"
        return dict(node, connection_id=mapped(field, node["connection_id"]))

    category_names = {}
    changes = {}
    if fields.intersection({"snippets", "snippet_categories"}):
        used = {name.casefold(): 2 for name in current.snippet_categories}
        category_names = {name: _copy_name(name, used) for name in incoming.snippet_categories}
        changes["snippet_categories"] = [*current.snippet_categories, *category_names.values()]

    def remap(field, item):
        item = replace(item, id=ids[field][item.id])
        if field == "groups":
            return replace(item, parent_id=mapped("groups", item.parent_id))
        if field == "servers":
            item = replace(item, group_id=mapped("groups", item.group_id))
        if field in ("servers", "local_terminals"):
            return replace(item, terminal_appearance_id=mapped("terminal_appearances", item.terminal_appearance_id))
        if field == "snippets":
            target = "servers" if item.scope == "server" else "groups"
            return replace(item, target_id=mapped(target, item.target_id),
                           category=category_names[item.category] if item.category else "")
        if field == "workspaces":
            return replace(item, tabs=[dict(tab, layout=layout(tab["layout"])) for tab in item.tabs])
        return item

    for field in ids:
        existing = getattr(current, field)
        scope_key = {"groups": "parent_id", "servers": "group_id", "snippets": "category"}.get(field)
        names = {}

        for item in existing:
            owner = getattr(item, scope_key) if scope_key else None
            names.setdefault(owner, {})[item.name.strip().casefold()] = 2
        additions = []
        limit = MAX_SNIPPET_NAME_LENGTH if field == "snippets" else None
        for item in getattr(incoming, field):
            copy = remap(field, item)
            owner = getattr(copy, scope_key) if scope_key else None
            name = _copy_name(copy.name, names.setdefault(owner, {}), limit)
            additions.append(replace(copy, name=name))
        changes[field] = [*existing, *additions]
    return replace(current, **changes)


class ImportTargetChanged(ValueError):
    """The destination changed after review started."""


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


class ConnectionImport:
    """Keep the original selection, its dependencies and the reviewed data separate."""

    def __init__(
        self, path: Path, password: str | None, current: StoreData, *, in_use: frozenset[tuple[str, str]],
        revision: ImportRevision | None = None,
    ):
        self.revision = revision
        self._in_use = in_use
        self._data, self._present = read_connection_document(path, password)
        self._original = deepcopy(current)
        source, self.unavailable = import_index(self._data)
        before = _index(current)

        self.counts = {
            category: {field: len(getattr(self._data, field)) for field in fields if field in self._present}
            for category, fields in FIELDS.items() if not self._present.isdisjoint(fields)
        }
        self._open_conflicts = {
            field for field, key in in_use if before[field].get(key) != source[field].get(key)
        }
        self._conflicts = {
            (owner, target) for owner, target, key in _references(current)
            if before[target].get(key) != source[target].get(key)
        }
        self.selected: set[str] = set()
        self.keep_both = True

    def dependencies(self) -> dict[str, set[str]]:
        return required_by(self._data, self.selected, self.counts.keys() - self.unavailable)

    def _fields(self) -> set[str]:
        effective = self.selected | self.dependencies().keys()
        return {field for key in effective for field in FIELDS[key] if field in self._present}

    def problem(self) -> str | None:
        fields = self._fields()
        if not fields or (self.keep_both and not any(getattr(self._data, field) for field in fields)):
            return "import_empty_selection"
        if not self.keep_both and any(target in fields and owner not in fields for owner, target in self._conflicts):
            return "import_conflict"
        if not self.keep_both and fields.intersection(self._open_conflicts):
            return "import_in_use"
        return None

    def verify_destination(self, snapshot: bytes | None, password: str | None) -> None:
        """Compare the actual transaction snapshot before any lossy startup normalization."""
        data = self._original
        if snapshot is None:
            if any(getattr(data, field) for fields in FIELDS.values() for field in fields):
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

    def merge(self, current: StoreData) -> StoreData:
        if current != self._original:
            raise ImportTargetChanged
        problem = self.problem()
        if problem:
            raise ValueError(problem)
        fields = self._fields()
        if self.keep_both:
            return _append(current, self._data, fields, self._in_use)
        candidate = replace(current, **{field: getattr(self._data, field) for field in fields})
        if fields.intersection({"snippets", "snippet_categories"}):
            candidate.snippet_categories = normalized_categories(candidate.snippet_categories, candidate.snippets)
        return candidate
