# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
"""Persist the safe, restorable part of the last open Termia session."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config_io import atomic_write
from .workspace_layout import normalized_workspace_tabs

SESSION_SNAPSHOT_SCHEMA_VERSION = 1


class SessionSnapshotStore:
    """Store connection references and split geometry, never terminal state."""

    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        self.path = path
        self.read_only = read_only
        self.invalid_snapshot = False

    def load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError, RecursionError):
            self.invalid_snapshot = True
            return []
        if not isinstance(payload, dict) or payload.get("schema_version") != SESSION_SNAPSHOT_SCHEMA_VERSION:
            self.invalid_snapshot = True
            return []
        tabs = payload.get("tabs")
        if not isinstance(tabs, list):
            self.invalid_snapshot = True
            return []
        normalized = normalized_workspace_tabs(tabs)
        if len(normalized) != len(tabs):
            self.invalid_snapshot = True
        return normalized

    def save(self, tabs: object) -> None:
        if self.read_only or self.invalid_snapshot:
            return
        normalized_tabs = normalized_workspace_tabs(tabs)
        if not normalized_tabs:
            self.path.unlink(missing_ok=True)
            return
        payload = {
            "schema_version": SESSION_SNAPSHOT_SCHEMA_VERSION,
            "tabs": normalized_tabs,
        }
        atomic_write(self.path, json.dumps(payload, indent=2).encode("utf-8"))

    def clear(self) -> None:
        if self.read_only or self.invalid_snapshot:
            return
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            return
