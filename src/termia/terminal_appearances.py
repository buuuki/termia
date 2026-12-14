# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import fields
from uuid import uuid4

from .i18n import TERMINAL_APPEARANCE_MESSAGES
from .models import TerminalAppearance

TERMINAL_APPEARANCE_FIELDS = tuple(field.name for field in fields(TerminalAppearance) if field.name not in {"id", "name"})


def normalized_appearance_name(name: str) -> str:
    return " ".join(name.split()).casefold()


RESERVED_APPEARANCE_NAMES = frozenset(
    normalized_appearance_name(label)
    for key in ("terminal_appearance_default", "terminal_appearance_current")
    for label in TERMINAL_APPEARANCE_MESSAGES[key].values()
)


def new_terminal_appearance(
    name: str, existing: Iterable[TerminalAppearance],
) -> TerminalAppearance:
    name = name.strip()
    normalized = normalized_appearance_name(name)
    if normalized in RESERVED_APPEARANCE_NAMES:
        raise ValueError("terminal_appearance_reserved_name")
    if not normalized or any(normalized_appearance_name(item.name) == normalized for item in existing):
        raise ValueError("terminal_appearance_invalid_name")
    return TerminalAppearance(str(uuid4()), name)


def terminal_appearance_name_for_display(name: str, translate: Callable[[str], str]) -> str:
    if normalized_appearance_name(name) in RESERVED_APPEARANCE_NAMES:
        return translate("terminal_appearance_saved_name").format(name=name)
    return name


def valid_terminal_appearance(appearance: TerminalAppearance) -> bool:
    return bool(appearance.id and appearance.name.strip()) and all(
        color is None or re.fullmatch(r"#[a-fA-F0-9]{6}", color)
        for color in (appearance.foreground, appearance.background, appearance.prompt_color)
    ) and (
        appearance.font_size is None or type(appearance.font_size) is int and 6 <= appearance.font_size <= 72
    ) and appearance.prompt_datetime in (None, "none", "time", "time_seconds", "date", "both")


def terminal_appearance_overrides(appearance: TerminalAppearance | None) -> dict:
    if appearance is None:
        return {}
    return {
        name: value for name in TERMINAL_APPEARANCE_FIELDS
        if (value := getattr(appearance, name)) is not None
    }


def find_terminal_appearance(
    appearances: Iterable[TerminalAppearance], appearance_id: str | None,
) -> TerminalAppearance | None:
    if appearance_id is None:
        return None
    return next((appearance for appearance in appearances if appearance.id == appearance_id), None)
