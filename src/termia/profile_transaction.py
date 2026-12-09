# SPDX-License-Identifier: GPL-3.0-or-later
"""File transactions for profile updates under the instance write lock."""
from __future__ import annotations

import os
from pathlib import Path
from struct import Struct

from .config_io import MAX_STORAGE_BYTES, atomic_write, read_storage_bytes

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

    def _prepare(self, updates: dict[Path, bytes]) -> None:
        sizes = []
        snapshots = []
        for path in self.files:
            if path not in updates:
                sizes.append(_UNCHANGED)
                continue
            try:
                contents = read_storage_bytes(path)
            except FileNotFoundError:
                sizes.append(_ABSENT)
            else:
                sizes.append(len(contents))
                snapshots.append(contents)
        header = self.header.pack(_SIGNATURE, *sizes)
        atomic_write(self.path, header, *snapshots)
        sync_directory(self.path.parent)

    def _write(self, updates: dict[Path, bytes | None]) -> None:
        directories = set()
        for path, contents in updates.items():
            destination = path.resolve()
            if contents is None:
                destination.unlink(missing_ok=True)
            else:
                atomic_write(destination, contents)
            directories.add(destination.parent)
        for directory in sorted(directories):
            sync_directory(directory)

    def apply(self, updates: dict[Path, bytes]) -> None:
        try:
            self._prepare(updates)
            self._write(updates)
            self.path.unlink()
        except (OSError, ValueError):
            try:
                self.restore()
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
