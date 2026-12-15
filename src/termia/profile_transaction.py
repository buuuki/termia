# SPDX-License-Identifier: GPL-3.0-or-later
"""File transactions for profile updates under the instance write lock."""
from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from struct import Struct

from .config_io import (
    MAX_STORAGE_BYTES,
    atomic_write,
    read_storage_bytes,
    resolve_write_path,
)

_SIGNATURE = b"TERMTXN1"
_UNCHANGED = 0xFFFFFFFF
_ABSENT = 0xFFFFFFFE


class ProfileRecoveryError(OSError):
    """The profile must be reopened before another write can be attempted."""


def sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class ProfileTransaction:
    def __init__(self, path: Path, *files: Path) -> None:
        self.path = path
        self.files = files
        self.header = Struct(f">8s{len(files)}I")

    def _prepare(
        self, updates: dict[Path, bytes], check_snapshot: Callable[[Path, bytes | None], None] | None = None,
    ) -> None:
        sizes = []
        snapshots = []
        for path in self.files:
            if path not in updates:
                sizes.append(_UNCHANGED)
                continue
            try:
                contents = read_storage_bytes(path)
            except FileNotFoundError:
                contents = None
                sizes.append(_ABSENT)
            else:
                sizes.append(len(contents))
                snapshots.append(contents)
            if check_snapshot is not None:
                check_snapshot(path, contents)
        header = self.header.pack(_SIGNATURE, *sizes)
        atomic_write(self.path, header, *snapshots)
        sync_directory(self.path.parent)

    def _write(self, updates: dict[Path, bytes | None]) -> None:
        directories = set()
        for path, contents in updates.items():
            destination = resolve_write_path(path)
            if contents is None:
                destination.unlink(missing_ok=True)
            else:
                atomic_write(destination, contents)
            directories.add(destination.parent)
        for directory in sorted(directories):
            sync_directory(directory)

    def apply(
        self, updates: dict[Path, bytes], *, check_snapshot: Callable[[Path, bytes | None], None] | None = None,
        check_revision: Callable[[], None] | None = None,
    ) -> None:
        if not updates.keys() <= set(self.files):
            raise ValueError("Profile update includes a file outside recovery coverage.")
        if check_revision is not None and len(updates) != 1:
            raise ValueError("A guarded replacement must update exactly one file.")
        started = False
        try:
            self._prepare(updates, check_snapshot)
            if check_revision is None:
                # A multi-file write can fail after replacing some of its files.
                started = True
                self._write(updates)
            else:
                path, contents = next(iter(updates.items()))
                check_revision()
                destination = resolve_write_path(path)
                atomic_write(destination, contents, before_replace=check_revision)
                started = True
                sync_directory(destination.parent)
            self.path.unlink()
        except (OSError, ValueError):
            try:
                if started:
                    self.restore()
                elif self.path.exists():
                    # No target was replaced. Restoring could clobber an external edit.
                    self.path.unlink()
                    sync_directory(self.path.parent)
            except (OSError, ValueError) as error:
                raise ProfileRecoveryError("Profile rollback did not complete.") from error
            raise
        try:
            sync_directory(self.path.parent)
        except OSError as error:
            raise ProfileRecoveryError("Profile change could not be durably confirmed.") from error

    def restore(self) -> None:
        try:
            stream = self.path.open("rb")
        except FileNotFoundError:
            return

        snapshots = {}
        with stream:
            header = stream.read(self.header.size)
            if len(header) != self.header.size:
                raise ValueError("Invalid profile recovery file.")
            signature, *sizes = self.header.unpack(header)
            if signature == b"TERMROT1" and len(sizes) == 2:
                # Earlier password-change journals used zero for missing notes.
                signature = _SIGNATURE
                if sizes[1] == 0:
                    sizes[1] = _UNCHANGED
            if signature != _SIGNATURE:
                raise ValueError("Invalid profile recovery file.")
            for path, size in zip(self.files, sizes, strict=True):
                if size == _UNCHANGED:
                    continue
                if size == _ABSENT:
                    snapshots[path] = None
                elif size <= MAX_STORAGE_BYTES:
                    contents = stream.read(size)
                    if len(contents) != size:
                        raise ValueError("Incomplete profile recovery file.")
                    snapshots[path] = contents
                else:
                    raise ValueError("Invalid profile recovery file.")
            if stream.read(1):
                raise ValueError("Invalid profile recovery file.")

        self._write(snapshots)
        self.path.unlink()
        sync_directory(self.path.parent)
