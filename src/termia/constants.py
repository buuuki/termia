# SPDX-FileCopyrightText: 2026 Jordi Pons
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import os
from pathlib import Path

from gi.repository import GLib

from . import retron_style_values as retron

APP_ID = "local.termia"
APP_DIR = Path(__file__).resolve().parent
CONFIG_DIR = Path(
    os.environ.get("TERMIA_CONFIG_DIR")
    or Path(GLib.get_user_config_dir()) / "termia"
)
PLUGINS_DIR = Path(
    os.environ.get("TERMIA_PLUGINS_DIR")
    or Path(GLib.get_user_data_dir()) / "termia" / "plugins"
).expanduser().resolve()
PLUGIN_SETTINGS_DIR = CONFIG_DIR / "plugins"
DATA_FILE = CONFIG_DIR / "data.json"
LEGACY_DATA_FILE = CONFIG_DIR / "connections.json"
NOTES_FILE = CONFIG_DIR / "notes.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
RETRON_PROFILE_FILE = CONFIG_DIR / "themes" / "retron.json"
INSTANCE_LOCK_FILE = CONFIG_DIR / "instance.lock"
STATE_DIR = Path(
    os.environ.get("TERMIA_STATE_DIR")
    or os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local" / "state"))
)
STATISTICS_FILE = STATE_DIR / "termia" / "statistics.json"
HISTORY_FILE = STATE_DIR / "termia" / "connections-history.jsonl"
DEBUG_LOG_FILE = STATE_DIR / "termia" / "debug.log"
SESSION_SNAPSHOT_FILE = STATE_DIR / "termia" / "last-session.json"
ABOUT_IMAGE = APP_DIR / "assets" / "termia-about.png"
ISSUES_URL = "https://github.com/buuuki/termia/issues"
DEFAULT_TERMINAL_FONT_FAMILY = "JetBrains Mono"
DEFAULT_TERMINAL_FOREGROUND = "#d8dee9"
DEFAULT_TERMINAL_BACKGROUND = "#1f2430"
DEFAULT_DARK_GLOW_BORDER_COLOR = retron.DEFAULT_DARK_GLOW_BORDER_COLOR
DARK_GLOW_SURFACE_COLOR = retron.DARK_GLOW_SURFACE_COLOR
DEFAULT_NOTES_EDITOR_FOREGROUND = "#ffffff"
DEFAULT_NOTES_EDITOR_BACKGROUND = "#001b33"
DEFAULT_SPLIT_SEPARATOR_COLOR = "#008712"
DEFAULT_SPLIT_SEPARATOR_THICKNESS = 1
MAX_SPLIT_SEPARATOR_THICKNESS = 32
DEFAULT_PROMPT_COLOR = "#eeeeec"

LEGACY_ANSI_PALETTE = [
    "#2e3436",
    "#cc0000",
    "#4e9a06",
    "#c4a000",
    "#3465a4",
    "#75507b",
    "#06989a",
    "#d3d7cf",
    "#555753",
    "#ef2929",
    "#8ae234",
    "#fce94f",
    "#729fcf",
    "#ad7fa8",
    "#34e2e2",
    "#eeeeec",
]

TERMINAL_PALETTES = {
    "Ubuntu": ("#eeeeec", "#300a24"),
    "Polaris": ("#d8dee9", "#1f2430"),
    "Solarized": ("#839496", "#002b36"),
    "Tango": ("#eeeeec", "#2e3436"),
    "Claro": ("#2e3436", "#f6f5f4"),
}

PROMPT_PRESETS = {
    "Verde": (r"\u@\h:\w\$ ", "#8ae234"),
    "Azul": (r"\u@\h:\w\$ ", "#729fcf"),
    "Ambar": (r"\u@\h:\w\$ ", "#fce94f"),
    "Rojo": (r"\u@\h \W \$ ", "#ef2929"),
    "Blanco": (r"\u@\h:\w\$ ", "#eeeeec"),
}

APP_THEMES = ("system", "light", "dark", "dark_glow")
