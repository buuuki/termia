# SPDX-License-Identifier: GPL-3.0-or-later
"""Read explicit profile choices without loading add-on code or defaults."""
import re
from collections.abc import Iterator
from pathlib import Path

PREFERENCE_SUFFIX = "-addon.disabled"
PLUGIN_ID = re.compile(r"[a-z][a-z0-9_-]*")


def saved_plugin_ids(profile: Path) -> Iterator[str]:
    for path in sorted(profile.glob(f"*{PREFERENCE_SUFFIX}")):
        identifier = path.name.removesuffix(PREFERENCE_SUFFIX)
        if PLUGIN_ID.fullmatch(identifier):
            yield identifier


def read_preference(path: Path) -> bool | None:
    if not path.exists():
        return None
    value = path.read_text(encoding="utf-8").strip()
    if value not in {"", "enabled", "disabled"}:
        raise ValueError("Invalid saved plugin preference")
    return value == "enabled"  # Legacy empty markers mean disabled.
