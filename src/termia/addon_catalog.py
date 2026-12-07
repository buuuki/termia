# SPDX-License-Identifier: GPL-3.0-or-later
"""Verification and local storage for the official add-on catalog."""
from __future__ import annotations

import base64
import fcntl
import json
import logging
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event, Lock
from types import MappingProxyType

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .update_service import UpdateError, check_cancel

logger = logging.getLogger(__name__)

CATALOG_LIMIT = 512 * 1024
SIGNATURE_DOMAIN = b"termia-addon-catalog-v1\x00"
OFFICIAL_CATALOG_URL = "https://github.com/buuuki/termia-plugins/releases/download/addon-catalog/catalog.json"
RELEASE_PATH = "https://github.com/buuuki/termia-plugins/releases/download/"


class CatalogError(ValueError):
    """The catalog cannot be trusted or used."""


@dataclass(frozen=True)
class CatalogEntry:
    identifier: str
    version: str
    api_version: int
    url: str
    sha256: str
    names: Mapping[str, str]
    descriptions: Mapping[str, str]
    signed_document: bytes = field(default=b"", compare=False, repr=False)


@dataclass(frozen=True)
class VerifiedCatalog:
    revision: int
    entries: tuple[CatalogEntry, ...]

    def compatible(self, api_version: int) -> tuple[CatalogEntry, ...]:
        return tuple(entry for entry in self.entries if entry.api_version == api_version)


@dataclass(frozen=True)
class CatalogSnapshot:
    catalog: VerifiedCatalog
    refreshed_at: datetime
    stale: bool


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise CatalogError("Duplicate catalog field")
        result[key] = value
    return result


def _json_object(data: bytes) -> dict[str, object]:
    result = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
    if not isinstance(result, dict):
        raise CatalogError("Expected a catalog object")
    return result


def _localized_strings(value: object, *, required: bool) -> Mapping[str, str]:
    if not isinstance(value, dict) or any(
        not isinstance(text, str) or not text.strip() for text in value.values()
    ):
        raise CatalogError("Invalid catalog translations")
    if required and "en" not in value:
        raise CatalogError("Missing English catalog name")
    return MappingProxyType(value)


def _entry(raw: object, document: bytes) -> CatalogEntry:
    if not isinstance(raw, dict):
        raise CatalogError("Invalid catalog entry")
    identifier, version, api_version, url, digest = (
        raw.get("id"), raw.get("version"), raw.get("api_version"),
        raw.get("url"), raw.get("sha256"),
    )
    if not isinstance(identifier, str) or not re.fullmatch(r"[a-z][a-z0-9_-]*", identifier):
        raise CatalogError("Invalid add-on identifier")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+-]*", version):
        raise CatalogError("Invalid add-on version")
    if type(api_version) is not int or api_version < 1:
        raise CatalogError("Invalid add-on API version")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise CatalogError("Invalid add-on checksum")
    filename = f"termia-plugin-{identifier}-{version}.tar.gz"
    if not isinstance(url, str) or not re.fullmatch(
        re.escape(RELEASE_PATH) + r"[A-Za-z0-9][A-Za-z0-9.+_-]*/" + re.escape(filename), url,
    ):
        raise CatalogError("Invalid official download URL")
    return CatalogEntry(
        identifier, version, api_version, url, digest,
        _localized_strings(raw.get("name"), required=True),
        _localized_strings(raw.get("description", {}), required=False), document,
    )


def verify_catalog(document: bytes, public_key: Ed25519PublicKey) -> VerifiedCatalog:
    if len(document) > CATALOG_LIMIT:
        raise CatalogError("Catalog exceeds the size limit")
    try:
        envelope = _json_object(document)
        if set(envelope) != {"payload", "signature"}:
            raise CatalogError("Invalid signed catalog envelope")
        payload = base64.b64decode(envelope["payload"], validate=True)
        signature = base64.b64decode(envelope["signature"], validate=True)
        public_key.verify(signature, SIGNATURE_DOMAIN + payload)
        decoded = _json_object(payload)
    except (InvalidSignature, ValueError, TypeError, RecursionError) as error:
        raise CatalogError("Could not verify the signed catalog") from error

    schema = decoded.get("schema")
    revision = decoded.get("revision")
    packages = decoded.get("addons")
    if type(schema) is not int or schema != 1:
        raise CatalogError("Unsupported catalog schema")
    if type(revision) is not int or revision < 1 or not isinstance(packages, list):
        raise CatalogError("Invalid catalog revision or add-on list")
    entries = tuple(_entry(package, document) for package in packages)
    if len({entry.identifier for entry in entries}) != len(entries):
        raise CatalogError("Duplicate add-on identifier")
    return VerifiedCatalog(revision, entries)


class CatalogCache:
    def __init__(self, path: Path, public_key: Ed25519PublicKey) -> None:
        self.path = path
        self.public_key = public_key
        self._lock = Lock()
        self._in_memory: CatalogSnapshot | None = None

    def load(self) -> CatalogSnapshot | None:
        with self._lock:
            saved = self._read_disk()
            if self._in_memory is not None and (
                saved is None or self._in_memory.catalog.revision >= saved.catalog.revision
            ):
                return replace(self._in_memory, stale=True)
            return saved

    def _read_disk(self) -> CatalogSnapshot | None:
        try:
            with self.path.open("rb") as stream:
                catalog = verify_catalog(stream.read(CATALOG_LIMIT + 1), self.public_key)
                modified = os.fstat(stream.fileno()).st_mtime
            return CatalogSnapshot(catalog, datetime.fromtimestamp(modified, timezone.utc), stale=True)
        except (CatalogError, OSError):
            return None

    def refresh(self, download: Callable[[Event], bytes], cancel: Event) -> CatalogSnapshot | None:
        check_cancel(cancel)
        try:
            document = download(cancel)
            catalog = verify_catalog(document, self.public_key)
            with self._lock:
                check_cancel(cancel)
                return self._accept(document, catalog, cancel)
        except (CatalogError, OSError, UpdateError):
            check_cancel(cancel)
            return self.load()

    def _check_revision(self, catalog: VerifiedCatalog) -> None:
        for current in (self._read_disk(), self._in_memory):
            if current is not None and (
                catalog.revision < current.catalog.revision
                or (catalog.revision == current.catalog.revision and catalog != current.catalog)
            ):
                raise CatalogError("Rejected an older or conflicting catalog revision")

    def _accept(self, document: bytes, catalog: VerifiedCatalog, cancel: Event) -> CatalogSnapshot:
        try:
            self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            with self.path.with_name(self.path.name + ".lock").open("a+b") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                check_cancel(cancel)
                self._check_revision(catalog)
                refreshed_at = self._write(document, cancel)
        except OSError as error:
            check_cancel(cancel)
            self._check_revision(catalog)
            logger.warning("Could not save the verified add-on catalog: %s", error)
            self._in_memory = CatalogSnapshot(catalog, datetime.now(timezone.utc), stale=False)
            return self._in_memory

        self._in_memory = None
        return CatalogSnapshot(catalog, refreshed_at, stale=False)

    def _write(self, document: bytes, cancel: Event) -> datetime:
        temporary = None
        try:
            with NamedTemporaryFile(mode="wb", dir=self.path.parent, delete=False) as stream:
                temporary = stream.name
                stream.write(document)
                stream.flush()
                os.fsync(stream.fileno())
                modified = os.fstat(stream.fileno()).st_mtime
            check_cancel(cancel)
            os.replace(temporary, self.path)
            temporary = None
        finally:
            if temporary is not None:
                os.unlink(temporary)
        return datetime.fromtimestamp(modified, timezone.utc)
