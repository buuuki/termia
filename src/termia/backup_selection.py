# SPDX-License-Identifier: GPL-3.0-or-later
"""Category dependencies for validated profile data, before merging with the destination."""
from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from .keybindings import is_snippet_action

if TYPE_CHECKING:
    from .models import StoreData

CATEGORIES = frozenset({
    "connections", "local_terminals", "workspaces", "notes", "snippets",
    "settings", "keybindings", "appearances", "retron", "plugins",
    "history", "statistics", "last_session",
})


def layout_references(node: dict) -> Iterator[tuple[str, str]]:
    """Yield saved targets. An unsaved local pane has no dependency."""
    if node["type"] == "split":
        yield from layout_references(node["start"])
        yield from layout_references(node["end"])
    elif node["connection_id"]:
        field = "servers" if node["connection_type"] == "server" else "local_terminals"
        yield field, node["connection_id"]


def required_by(
    data: StoreData, selected: set[str], available: set[str],
    *, last_session: list[dict] | None = None,
) -> dict[str, set[str]]:
    """Return each locked category and all the direct reasons for its lock."""
    if not selected <= available <= CATEGORIES:
        raise ValueError("Invalid backup selection")
    locks: dict[str, set[str]] = {}

    def require(source: str, target: str) -> None:
        if target not in available:
            raise ValueError(f"{source} requires {target}")
        locks.setdefault(target, set()).add(source)

    def require_tabs(source: str, tabs: list[dict]) -> None:
        for tab in tabs:
            for field, _ in layout_references(tab["layout"]):
                require(source, "connections" if field == "servers" else field)

    # Resolve chains in order: keybindings -> snippets -> connections -> appearances.
    if "keybindings" in selected and any(
        shortcut and is_snippet_action(action) for action, shortcut in data.app.keybindings.items()
    ):
        require("keybindings", "snippets")
    if ("snippets" in selected or "snippets" in locks) and any(
        s.scope in {"server", "group"} for s in data.snippets
    ):
        require("snippets", "connections")
    if "notes" in selected and (
        any(n.server_id for n in data.notes) or any(c.server_id for c in data.note_categories)
    ):
        require("notes", "connections")
    if "statistics" in selected and any(
        s.id in data.statistics.server_connections for s in data.servers
    ):
        require("statistics", "connections")
    if "workspaces" in selected:
        for workspace in data.workspaces:
            require_tabs("workspaces", workspace.tabs)
    if "last_session" in selected:
        if last_session is None:
            raise ValueError("Missing session snapshot")
        require_tabs("last_session", last_session)

    for source in ("connections", "local_terminals"):
        if source in selected or source in locks:
            profiles = data.servers if source == "connections" else data.local_terminals
            if any(p.terminal_appearance_id for p in profiles):
                require(source, "appearances")
    return locks
