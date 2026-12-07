# SPDX-License-Identifier: GPL-3.0-or-later
"""Locate the optional Notes source used by the GTK regression tests."""
import os
from pathlib import Path

plugins_source = Path(os.environ.get(
    "TERMIA_PLUGINS_SOURCE", Path(__file__).resolve().parents[2] / "termia-plugins",
))
notes_source = plugins_source / "notes"
notes_code = notes_source / "src"
notes_source_available = (notes_code / "termia_notes" / "__init__.py").is_file()
