# SPDX-License-Identifier: GPL-3.0-or-later
"""Preserve the pre-migration files before moving a legacy connection store."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .config_io import atomic_write, read_storage_bytes
from .profile_transaction import ProfileRecoveryError, file_revision, sync_directory


def migrate_data_file(
    old: Path, new: Path, *, notes: Path, settings: Path, statistics: Path,
) -> None:
    """Called under the instance lock after recovery of legacy journals."""
    files = {
        "connections.json": old, "notes.json": notes,
        "settings.json": settings, "statistics.json": statistics,
    }

    def revisions():
        return [(file_revision(p, follow=False), file_revision(p)) for p in files.values()]

    before = revisions()
    if not old.is_file():
        raise ProfileRecoveryError("Missing or invalid legacy data file.")

    # Stage in the same directory. Copy raw bytes with their original protection,
    # including any settings that a newer schema may otherwise normalize on load.
    with tempfile.TemporaryDirectory(dir=old.parent, prefix=".migrating-") as temporary:
        stage = Path(temporary) / "originals"
        stage.mkdir(mode=0o700)
        for (name, source), (entry, _) in zip(files.items(), before, strict=True):
            if entry is not None:
                if not source.is_file():
                    raise ProfileRecoveryError("Invalid migration source.")
                atomic_write(stage / name, read_storage_bytes(source))
        sync_directory(stage)
        if revisions() != before:
            raise ProfileRecoveryError("Profile changed while copying the legacy files.")
        atomic_write(stage / "COMPLETE", b"")
        sync_directory(stage)
        backup = old.parent / Path(temporary).name.replace(".migrating-", ".before-data-", 1)
        if file_revision(backup, follow=False) is not None:
            raise ProfileRecoveryError("Migration backup already exists.")
        stage.rename(backup)
        sync_directory(old.parent)

    # link() fails if another writer created the new name. A crash before
    # unlinking leaves both names, which startup refuses to resolve silently.
    if revisions() != before:
        raise ProfileRecoveryError("Profile changed before migration.")
    os.link(old, new, follow_symlinks=False)
    sync_directory(old.parent)
    if not os.path.samestat(old.lstat(), new.lstat()):
        raise ProfileRecoveryError("Profile changed during migration.")
    old.unlink()
    sync_directory(old.parent)
