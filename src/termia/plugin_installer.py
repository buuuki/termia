# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify and install the official add-on archives pinned to this build."""
from __future__ import annotations

import fcntl
import hashlib
import io
import logging
import os
import re
import shutil
import tarfile
import weakref
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from threading import Event
from urllib.parse import urlsplit

from gi.repository import Gio, GLib

from .addon_catalog import (
    CATALOG_LIMIT,
    OFFICIAL_CATALOG_URL,
    RELEASE_PATH,
    CatalogEntry,
    CatalogError,
    verify_catalog,
)
from .config_io import atomic_write
from .update_service import ReleaseClient, UpdateError, check_cancel

logger = logging.getLogger(__name__)

VERSION = "0.1.0.dev1"
DOWNLOAD_PATH = f"/buuuki/termia-plugins/releases/download/v{VERSION}/"
OFFICIAL_ADDONS = {
    "diagnostics": "cbe161d30d37c5df7c02389b4dbed87a609bd7898b4f3516132f2638bb1971a1",
    "statistics": "9a854243e7abea0dfa9ebda76d197c10d8c140b50628a4fd174806f01f8fe47f",
    "scp": "75bf473a32fa68acb2ca998a198011bcad27ae050d03e0fb40242d8b19ec59a7",
    "sftp": "ad9e59b447cd59ba5c9f5fe223ade3b9f58d6ff9921168d1ec66bdddbe5d43fb",
    "dns": "1b83c4796b40dfc7c9c71901fb4d29b1c84d7f8c491b275eb4130e43320bf361",
}
ARCHIVE_LIMIT = 8 * 1024 * 1024
EXTRACTED_LIMIT = 24 * 1024 * 1024
FILE_LIMIT = 1024
PENDING = ".pending-replacements"
SIGNED_PENDING = ".pending-catalog-replacements"
REMOVALS = ".pending-removals"
PENDING_LOCK = ".pending-operations.lock"


class PluginInstallError(Exception):
    """A translation key for the installation status."""


def allowed_download(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
        return False
    return parsed.hostname == "release-assets.githubusercontent.com" or (
        parsed.hostname == "github.com" and parsed.path.startswith(DOWNLOAD_PATH)
    )


def allowed_catalog_download(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https" and not parsed.username and not parsed.password
        and parsed.port in (None, 443)
        and (parsed.hostname == "release-assets.githubusercontent.com"
             or url == OFFICIAL_CATALOG_URL
             or (url.startswith(RELEASE_PATH) and parsed.path.endswith(".tar.gz")))
    )


class PluginInstaller:
    def __init__(self, root: Path, read_manifest, *, catalog_key=None):
        self.root = root
        self.read_manifest = read_manifest
        self.client = ReleaseClient(trusted_url=allowed_download)
        self.catalog_key = catalog_key
        self.catalog_client = ReleaseClient(trusted_url=allowed_catalog_download)
        self.release_lock = None
        self.removal_failures: set[str] = set()

    def hold_runtime(self, *, apply_pending=False) -> None:
        if self.release_lock is not None or not self.root.is_dir():
            return
        try:
            fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                if apply_pending and any((self.root / name).is_dir() for name in (PENDING, SIGNED_PENDING, REMOVALS)):
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        pass
                    else:
                        try:
                            with self.pending_operations_lock():
                                self.apply_removals()
                                self.apply_pending()
                                self.apply_signed_pending()
                        except OSError:
                            logger.exception("Could not apply pending add-on operations")
                fcntl.flock(fd, fcntl.LOCK_SH)
            except BaseException:
                os.close(fd)
                raise
        except OSError:
            logger.exception("Could not lock the add-on directory")
            return
        self.release_lock = weakref.finalize(self, os.close, fd)

    def close(self) -> None:
        if self.release_lock is not None:
            self.release_lock()
            self.release_lock = None

    def has_destination(self, identifier: str) -> bool:
        destination = self.root / identifier
        return destination.exists() or destination.is_symlink()

    def replacement_pending(self, identifier: str) -> bool:
        return any((self.root / name / identifier).is_dir() for name in (PENDING, SIGNED_PENDING))

    def removal_pending(self, identifier: str) -> bool:
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", identifier):
            return False
        directory = self.root / REMOVALS
        marker = directory / identifier
        return not directory.is_symlink() and not marker.is_symlink() and marker.is_file()

    @contextmanager
    def pending_operations_lock(self):
        # Running instances share the runtime lock. Use a separate lock to
        # serialize changes to pending operations without holding it during downloads.
        fd = os.open(self.root / PENDING_LOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def schedule_removal(self, identifier: str) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", identifier):
            raise PluginInstallError("addon_remove_failed")
        with self.pending_operations_lock():
            if self.replacement_pending(identifier):
                raise PluginInstallError("addon_remove_failed")
            destination = self.root / identifier
            if not destination.is_dir() and not destination.is_symlink():
                raise PluginInstallError("addon_remove_failed")
            directory = self.root / REMOVALS
            directory.mkdir(mode=0o700, exist_ok=True)
            if directory.is_symlink():
                raise PluginInstallError("addon_remove_failed")
            identity = destination.lstat()
            atomic_write(directory / identifier, f"{identity.st_dev}:{identity.st_ino}\n".encode("ascii"))

    def apply_removals(self) -> None:
        directory = self.root / REMOVALS
        if directory.is_symlink() or not directory.is_dir():
            return
        try:
            markers = sorted(directory.iterdir())
        except OSError:
            logger.exception("Could not read pending add-on removals")
            return
        for marker in markers:
            identifier = marker.name
            if (not re.fullmatch(r"[a-z][a-z0-9_-]*", identifier)
                    or marker.is_symlink() or not marker.is_file()):
                continue
            try:
                destination = self.root / identifier
                if self.has_destination(identifier):
                    identity = destination.lstat()
                    with marker.open("rb") as stream:
                        requested = stream.read(80)
                    # A directory replaced manually after confirmation has a different identity.
                    if requested == f"{identity.st_dev}:{identity.st_ino}\n".encode("ascii"):
                        for name in (PENDING, SIGNED_PENDING):
                            pending = self.root / name
                            if pending.is_symlink():
                                continue
                            for staged in (pending / identifier, pending / f".backup-{identifier}"):
                                if staged.exists() or staged.is_symlink():
                                    Gio.File.new_for_path(str(staged)).trash(None)
                        Gio.File.new_for_path(str(destination)).trash(None)
                marker.unlink()
                self.removal_failures.discard(identifier)
            except (OSError, GLib.Error):
                self.removal_failures.add(identifier)
                logger.exception("Could not remove add-on: %s", identifier)

    def download_catalog(self, cancel) -> bytes:
        return self.catalog_client.read(OFFICIAL_CATALOG_URL, cancel, CATALOG_LIMIT)

    def signed_entry(self, document: bytes, identifier: str) -> CatalogEntry:
        if self.catalog_key is None:
            raise PluginInstallError("addon_install_checksum_failed")
        try:
            catalog = verify_catalog(document, self.catalog_key)
        except CatalogError as error:
            raise PluginInstallError("addon_install_checksum_failed") from error
        for entry in catalog.entries:
            if entry.identifier == identifier:
                return entry
        raise PluginInstallError("addon_install_checksum_failed")

    def install_catalog_entry(self, entry: CatalogEntry, cancel, replacement=False) -> None:
        approved = self.signed_entry(entry.signed_document, entry.identifier)
        if approved != entry:
            raise PluginInstallError("addon_install_checksum_failed")
        try:
            data = self.catalog_client.read(approved.url, cancel, ARCHIVE_LIMIT)
            self.root.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=".install-", dir=self.root) as temporary:
                work = Path(temporary)
                self.extract_signed_package(data, work, approved, cancel)
                if replacement:
                    stage = work / ".receipt"
                    stage.mkdir()
                    (stage / "archive.tar.gz").write_bytes(data)
                    (stage / "catalog.json").write_bytes(approved.signed_document)
                    self.stage_replacement(stage, SIGNED_PENDING, approved.identifier, cancel)
                else:
                    check_cancel(cancel)
                    self.install_directory(work / approved.identifier, self.root / approved.identifier)
        except UpdateError as error:
            if cancel.is_set():
                raise PluginInstallError("update_cancelled") from None
            raise PluginInstallError("addon_install_download_failed") from error
        except (tarfile.TarError, EOFError):
            raise PluginInstallError("addon_install_invalid_archive") from None
        except OSError:
            raise PluginInstallError("addon_install_failed") from None

    def extract_signed_package(self, data: bytes, work: Path, entry: CatalogEntry, cancel) -> None:
        if hashlib.sha256(data).hexdigest() != entry.sha256:
            raise PluginInstallError("addon_install_checksum_failed")
        self.extract_package(data, work, entry.identifier, entry.version, cancel)

    def extract_package(self, data: bytes, work: Path, identifier: str, version: str, cancel) -> None:
        self.extract(data, work, identifier, cancel)
        try:
            plugin = self.read_manifest(work / identifier / "plugin.json")
            if plugin.version != version:
                raise ValueError("Unexpected plugin version")
        except (KeyError, OSError, TypeError, ValueError):
            raise PluginInstallError("addon_install_invalid_archive") from None

    @staticmethod
    def install_directory(source: Path, destination: Path) -> None:
        if destination.exists() or destination.is_symlink():
            raise PluginInstallError("addon_install_destination_exists")
        source.rename(destination)

    def stage_replacement(self, source: Path, pending_name: str, identifier: str, cancel: Event) -> None:
        with self.pending_operations_lock():
            check_cancel(cancel)
            if self.removal_pending(identifier):
                raise PluginInstallError("addon_remove_restart")
            if not self.has_destination(identifier):
                raise PluginInstallError("addon_install_failed")
            if self.replacement_pending(identifier):
                raise PluginInstallError("addon_install_destination_exists")
            pending = self.root / pending_name
            pending.mkdir(mode=0o700, exist_ok=True)
            if pending.is_symlink():
                raise PluginInstallError("addon_install_failed")
            self.install_directory(source, pending / identifier)

    def install(self, identifier: str, cancel, *, replacement: bool = False) -> None:
        digest = OFFICIAL_ADDONS[identifier]
        name = f"termia-plugin-{identifier}-{VERSION}.tar.gz"
        url = f"https://github.com{DOWNLOAD_PATH}{name}"
        try:
            checksum = self.client.read(url + ".sha256", cancel, 512)
            if checksum.rstrip(b"\r\n") != f"{digest}  {name}".encode("ascii"):
                raise PluginInstallError("addon_install_checksum_failed")
            data = self.client.read(url, cancel, ARCHIVE_LIMIT)
            if hashlib.sha256(data).hexdigest() != digest:
                raise PluginInstallError("addon_install_checksum_failed")
            self.root.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=".install-", dir=self.root) as temporary:
                work = Path(temporary)
                self.extract_package(data, work, identifier, VERSION, cancel)
                if replacement:
                    self.stage_replacement(work / identifier, PENDING, identifier, cancel)
                else:
                    check_cancel(cancel)
                    self.install_directory(work / identifier, self.root / identifier)
        except UpdateError as error:
            if cancel.is_set():
                raise PluginInstallError("update_cancelled") from None
            raise PluginInstallError("addon_install_download_failed") from error
        except (tarfile.TarError, EOFError):
            raise PluginInstallError("addon_install_invalid_archive") from None
        except OSError:
            raise PluginInstallError("addon_install_failed") from None

    @staticmethod
    def extract(data: bytes, work: Path, identifier: str, cancel) -> None:
        total_size = 0
        with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
            for index, member in enumerate(archive):
                check_cancel(cancel)
                path = PurePosixPath(member.name)
                total_size += member.size
                if (index >= FILE_LIMIT or total_size > EXTRACTED_LIMIT or member.size < 0
                        or not member.isfile() or path.is_absolute() or str(path) != member.name
                        or ".." in path.parts or len(path.parts) < 2 or path.parts[0] != identifier):
                    raise PluginInstallError("addon_install_invalid_archive")
                target = work.joinpath(*path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)

    def apply_pending(self) -> None:
        pending = self.root / PENDING
        if pending.is_symlink():
            return
        for identifier in OFFICIAL_ADDONS:
            if self.removal_pending(identifier):
                continue
            staged = pending / identifier
            backup = pending / f".backup-{identifier}"
            destination = self.root / identifier
            try:
                self.recover_backup(destination, backup)
                if not staged.is_dir() or staged.is_symlink():
                    continue
                plugin = self.read_manifest(staged / "plugin.json")
                if plugin.version != VERSION:
                    continue
                self.replace_on_startup(staged, destination, backup)
            except (KeyError, OSError, TypeError, ValueError):
                logger.exception("Could not apply staged plugin replacement: %s", identifier)

    def apply_signed_pending(self) -> None:
        pending = self.root / SIGNED_PENDING
        if self.catalog_key is None or not pending.is_dir() or pending.is_symlink():
            return

        identifiers = {
            child.name.removeprefix(".backup-") for child in pending.iterdir()
            if re.fullmatch(r"(?:\.backup-)?[a-z][a-z0-9_-]*", child.name)
        }
        for identifier in sorted(identifiers):
            if self.removal_pending(identifier):
                continue
            stage = pending / identifier
            backup = pending / f".backup-{identifier}"
            destination = self.root / identifier
            try:
                self.recover_backup(destination, backup)
                if not stage.is_dir() or stage.is_symlink():
                    continue
                try:
                    with (stage / "catalog.json").open("rb") as stream:
                        document = stream.read(CATALOG_LIMIT + 1)
                    with (stage / "archive.tar.gz").open("rb") as stream:
                        data = stream.read(ARCHIVE_LIMIT + 1)
                except FileNotFoundError as error:
                    raise PluginInstallError("addon_install_invalid_archive") from error
                entry = self.signed_entry(document, identifier)
                if len(data) > ARCHIVE_LIMIT:
                    raise PluginInstallError("addon_install_invalid_archive")
                with TemporaryDirectory(prefix=".install-", dir=self.root) as temporary:
                    work = Path(temporary)
                    self.extract_signed_package(data, work, entry, Event())
                    self.replace_on_startup(work / identifier, destination, backup)
                shutil.rmtree(stage)
            except (PluginInstallError, tarfile.TarError, EOFError):
                logger.exception("Rejected staged signed plugin replacement: %s", identifier)
                shutil.rmtree(stage, ignore_errors=True)
            except OSError:
                logger.exception("Could not apply staged signed plugin replacement: %s", identifier)

    @staticmethod
    def recover_backup(destination: Path, backup: Path) -> None:
        if backup.is_dir() and not backup.is_symlink():
            if not destination.exists() and not destination.is_symlink():
                backup.rename(destination)
            else:
                shutil.rmtree(backup)

    @staticmethod
    def replace_on_startup(staged: Path, destination: Path, backup: Path) -> None:
        if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
            raise OSError("Plugin destination is not a directory")
        if not destination.exists():
            staged.rename(destination)
            return
        if backup.exists() or backup.is_symlink():
            raise OSError("Plugin backup already exists")
        destination.rename(backup)
        try:
            staged.rename(destination)
        except OSError:
            backup.rename(destination)
            raise
        shutil.rmtree(backup)
