# SPDX-License-Identifier: GPL-3.0-or-later
"""File transactions for profile updates under the instance write lock."""
from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from functools import partial
from hashlib import sha256
from pathlib import Path
from struct import Struct

from .config_io import (
    MAX_STORAGE_BYTES,
    StorageLimitError,
    atomic_write,
    read_storage_bytes,
    resolve_write_path,
)

_SIGNATURE = b"TERMTXN2"
_LEGACY = b"TERMTXN1"
_DIGEST_SIZE = sha256().digest_size
_UNCHANGED = 0xFFFFFFFF
_ABSENT = 0xFFFFFFFE
_Revision = tuple[Path, tuple[int, ...] | None]
FileRevision = tuple[tuple[int, ...] | None, ...]


def saved_file_revision(path: Path, expected: bytes | None = None) -> FileRevision:
    """Remember both the directory entry and its target. () means unknown."""
    try:
        entry = file_revision(path, follow=False)
        target = file_revision(path)
        # Observe first. A replacement after this read must not be trusted.
        if expected is not None and read_storage_bytes(path) != expected:
            return ()
    except (OSError, StorageLimitError):
        return ()
    if (entry is None) != (target is None):
        return ()  # Dangling link or an unstable observation.
    return entry, target


class ProfileRecoveryError(OSError):
    """The profile must be reopened before another write can be attempted."""


class ImportTargetChanged(ValueError):
    """The destination changed after review started."""


def sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def file_revision(path: Path, *, follow: bool = True) -> tuple[int, ...] | None:
    try:
        info = path.stat(follow_symlinks=follow)
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _revision(path: Path) -> _Revision:
    target = resolve_write_path(path)
    return target, file_revision(target)


def _read_optional(path: Path) -> bytes | None:
    try:
        return read_storage_bytes(path)
    except FileNotFoundError:
        return None


def _confirm_files(expected: Mapping[Path, bytes | None], revisions: Mapping[Path, _Revision]) -> None:
    # A previous replacement may have changed while we wrote a later file.
    # Check contents once, then catch edits made during those bounded reads.
    observed = {path: _revision(path) for path in expected}
    for path, contents in expected.items():
        if observed[path][0] != revisions[path][0] or _read_optional(path) != contents:
            raise ProfileRecoveryError("Profile content changed before confirmation.")
    if any(_revision(path) != revision for path, revision in observed.items()):
        raise ProfileRecoveryError("Profile destination changed during confirmation.")


def _snapshot_digest(target: Path, original: bytes | None, expected: bytes) -> bytes:
    # Bind the original snapshot to its resolved destination and the proposed
    # payload digest. Detect corruption and redirects without recording paths.
    digest = sha256(os.fsencode(target) + b"\0" + expected)
    if original is not None:
        digest.update(b"\1")
        digest.update(original)
    return digest.digest()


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
        digests = []
        for path in self.files:
            if path not in updates:
                sizes.append(_UNCHANGED)
                continue
            contents = _read_optional(path)
            if contents is None:
                sizes.append(_ABSENT)
            else:
                sizes.append(len(contents))
                snapshots.append(contents)
            if check_snapshot is not None:
                check_snapshot(path, contents)
            expected = sha256(updates[path]).digest()
            digests.extend((expected, _snapshot_digest(resolve_write_path(path), contents, expected)))
        header = self.header.pack(_SIGNATURE, *sizes)
        atomic_write(self.path, header, *snapshots, *digests)
        sync_directory(self.path.parent)

    def _write(self, updates: Mapping[Path, bytes | None], guard: Callable[[Path, Path], None]) -> None:
        directories = set()
        for path, contents in updates.items():
            destination = resolve_write_path(path)
            parent = destination.parent
            while contents is not None and not parent.exists() and parent != parent.parent:
                # Persist the directory entries created by atomic_write as well.
                parent = parent.parent
                directories.add(parent)
            if contents is None:
                guard(path, destination)
                try:
                    destination.unlink()
                except FileNotFoundError:
                    if destination.parent.is_dir():
                        directories.add(destination.parent)
                    continue
            else:
                atomic_write(destination, contents, before_replace=partial(guard, path, destination))
            directories.add(destination.parent)
        for directory in sorted(directories, reverse=True):
            sync_directory(directory)

    def apply(
        self, updates: dict[Path, bytes], *, check_snapshot: Callable[[Path, bytes | None], None] | None = None,
        check_revision: Callable[[], None] | None = None,
        on_rollback: Callable[[dict[Path, FileRevision]], None] | None = None,
    ) -> dict[Path, FileRevision]:
        if not updates.keys() <= set(self.files):
            raise ValueError("Profile update includes a file outside recovery coverage.")
        if any(len(data) > MAX_STORAGE_BYTES for data in updates.values()):
            raise StorageLimitError()
        if self.path.is_symlink() or self.path.exists():
            raise ProfileRecoveryError("A previous profile transaction needs recovery.")

        revisions = {path: _revision(path) for path in updates}
        started: set[Path] = set()

        def guard(path: Path, destination: Path) -> None:
            if not started and check_revision is not None:
                check_revision()
            if destination != revisions[path][0] or _revision(path) != revisions[path]:
                if check_revision is None:
                    raise ProfileRecoveryError("Profile destination changed during replacement.")
                raise ImportTargetChanged("Profile destination changed during replacement.")
            # A failed write can also report an error just after os.replace.
            started.add(path)

        try:
            self._prepare(updates, check_snapshot)
            if check_revision is not None:
                check_revision()
            self._write(updates, guard)
            # A change after confirmation must not become the next trusted baseline.
            written = {path: saved_file_revision(path) for path in updates}
            _confirm_files(updates, revisions)
            self.path.unlink()
        except Exception:
            try:
                if started:
                    # Preserve a concurrent edit to a file we have not touched.
                    restored = self._restore(started)
                    if on_rollback is not None:
                        on_rollback(restored)
                elif self.path.exists():
                    # No target was replaced. Restoring could clobber an external edit.
                    self.path.unlink()
                    sync_directory(self.path.parent)
                # Staging can fail before the guard runs for an edited target.
                stale = any(
                    _revision(path) != revision for path, revision in revisions.items() if path not in started
                )
            except (OSError, ValueError) as error:
                raise ProfileRecoveryError("Profile rollback did not complete.") from error
            if stale:
                if check_revision is None:
                    raise ProfileRecoveryError("Profile destination changed while staging.")
                raise ImportTargetChanged("Profile destination changed while staging.")
            raise
        try:
            sync_directory(self.path.parent)
        except OSError as error:
            raise ProfileRecoveryError("Profile change could not be durably confirmed.") from error
        return written

    def restore(self) -> None:
        self._restore(None)

    def _restore(self, started: set[Path] | None) -> dict[Path, FileRevision]:
        if self.path.is_symlink():
            raise ProfileRecoveryError("Invalid profile recovery path.")
        try:
            stream = self.path.open("rb")
        except FileNotFoundError:
            if started:
                raise ProfileRecoveryError("Missing recovery file during rollback.") from None
            return {}

        snapshots = {}
        expected = {}
        with stream:
            header = stream.read(self.header.size)
            if len(header) != self.header.size:
                raise ValueError("Invalid profile recovery file.")
            signature, *sizes = self.header.unpack(header)
            if signature == b"TERMROT1" and len(sizes) == 2:
                # Earlier password-change journals used zero for missing notes.
                signature = _LEGACY
                if sizes[1] == 0:
                    sizes[1] = _UNCHANGED
            if signature not in (_SIGNATURE, _LEGACY):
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
            # Older journals have no record of the intended writes. Preserve
            # their historical recovery semantics while checking for new races.
            revisions = {path: _revision(path) for path in snapshots}
            if signature == _SIGNATURE:
                for path, original in snapshots.items():
                    digest = stream.read(_DIGEST_SIZE)
                    checksum = stream.read(_DIGEST_SIZE)
                    if len(digest) != _DIGEST_SIZE or checksum != _snapshot_digest(
                        revisions[path][0], original, digest,
                    ):
                        raise ProfileRecoveryError("Invalid or redirected profile recovery record.")
                    expected[path] = digest
            if stream.read(1):
                raise ValueError("Invalid profile recovery file.")

        # Inspect the entire rollback set before changing even its first file.
        # Interrupted recovery may have already restored some of the originals.
        if started is not None:
            snapshots = {path: data for path, data in snapshots.items() if path in started}
        pending = {}
        for path, original in snapshots.items():
            if path in expected:
                current = _read_optional(path)
                if current == original:
                    continue
                if current is None or sha256(current).digest() != expected[path]:
                    raise ProfileRecoveryError("Profile file changed outside the interrupted transaction.")
            pending[path] = original

        remaining = set(snapshots)

        def guard(path: Path, destination: Path) -> None:
            if destination != revisions[path][0] or any(_revision(other) != revisions[other] for other in remaining):
                raise ProfileRecoveryError("Profile destination changed during rollback.")
            remaining.remove(path)

        self._write(pending, guard)
        restored = {path: saved_file_revision(path) for path in snapshots}
        _confirm_files(snapshots, revisions)
        self.path.unlink()
        sync_directory(self.path.parent)
        return restored
