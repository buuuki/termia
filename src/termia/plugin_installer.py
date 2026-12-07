# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify and install the official add-on archives pinned to this build."""
from __future__ import annotations

import fcntl
import hashlib
import io
import logging
import os
import shutil
import tarfile
import weakref
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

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


class PluginInstallError(Exception):
    """A translation key for the installation status."""


def allowed_download(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
        return False
    return parsed.hostname == "release-assets.githubusercontent.com" or (
        parsed.hostname == "github.com" and parsed.path.startswith(DOWNLOAD_PATH)
    )


class PluginInstaller:
    def __init__(self, root: Path, read_manifest):
        self.root = root
        self.read_manifest = read_manifest
        self.client = ReleaseClient(trusted_url=allowed_download)
        self.release_lock = None

    def hold_runtime(self, *, apply_pending=False) -> None:
        if self.release_lock is not None or not self.root.is_dir():
            return
        try:
            fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                if apply_pending and (self.root / PENDING).is_dir():
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        pass
                    else:
                        self.apply_pending()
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
        return (self.root / PENDING / identifier).is_dir()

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
                self.extract(data, work, identifier, cancel)
                try:
                    plugin = self.read_manifest(work / identifier / "plugin.json")
                    if plugin.version != VERSION:
                        raise ValueError("Unexpected plugin version")
                except (KeyError, OSError, TypeError, ValueError):
                    raise PluginInstallError("addon_install_invalid_archive") from None
                check_cancel(cancel)
                if replacement:
                    pending = self.root / PENDING
                    pending.mkdir(mode=0o700, exist_ok=True)
                    if pending.is_symlink():
                        raise PluginInstallError("addon_install_failed")
                    destination = pending / identifier
                else:
                    destination = self.root / identifier
                if destination.exists() or destination.is_symlink():
                    raise PluginInstallError("addon_install_destination_exists")
                (work / identifier).rename(destination)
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
            staged = pending / identifier
            backup = pending / f".backup-{identifier}"
            destination = self.root / identifier
            try:
                if backup.is_dir() and not backup.is_symlink():
                    if not destination.exists() and not destination.is_symlink():
                        backup.rename(destination)
                    else:
                        shutil.rmtree(backup)
                if not staged.is_dir() or staged.is_symlink():
                    continue
                plugin = self.read_manifest(staged / "plugin.json")
                if plugin.version != VERSION:
                    continue
                self.replace_on_startup(staged, destination, backup)
            except (KeyError, OSError, TypeError, ValueError):
                logger.exception("Could not apply staged plugin replacement: %s", identifier)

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
