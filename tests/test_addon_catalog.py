import base64
import json
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from termia.addon_catalog import (
    CATALOG_LIMIT,
    RELEASE_PATH,
    SIGNATURE_DOMAIN,
    CatalogCache,
    CatalogError,
    verify_catalog,
)
from termia.update_service import UpdateError


def entry(identifier="fixture", api_version=2):
    version = "0.1.0"
    return {
        "id": identifier,
        "version": version,
        "api_version": api_version,
        "url": f"{RELEASE_PATH}v{version}/termia-plugin-{identifier}-{version}.tar.gz",
        "sha256": "a" * 64,
        "name": {"en": identifier},
    }


class SignedCatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key()
        self.path = Path(temporary.name) / "catalog.json"
        self.cache = CatalogCache(self.path, self.public)

    def signed(self, revision=1, *entries, key=None):
        data = {"schema": 1, "revision": revision, "addons": list(entries) or [entry()]}
        payload = json.dumps(data).encode()
        signed = (key or self.key).sign(SIGNATURE_DOMAIN + payload)
        return json.dumps({
            "payload": base64.b64encode(payload).decode("ascii"),
            "signature": base64.b64encode(signed).decode("ascii"),
        }).encode()

    def refresh(self, document):
        return self.cache.refresh(lambda _: document, Event())

    def test_verifies_and_filters_by_host_api(self):
        snapshot = self.refresh(self.signed(1, entry(), entry("future", api_version=3)))
        self.assertFalse(snapshot.stale)
        self.assertEqual([item.identifier for item in snapshot.catalog.compatible(2)], ["fixture"])
        self.assertEqual(len(snapshot.catalog.entries), 2)
        self.assertEqual(self.cache.load().refreshed_at, snapshot.refreshed_at)

    def test_untrusted_or_altered_payload_cannot_replace_verified_cache(self):
        valid = self.signed(1)
        first = self.refresh(valid)
        foreign = self.signed(2, entry("untrusted"), key=Ed25519PrivateKey.generate())
        altered = json.loads(valid)
        altered["payload"] = json.loads(self.signed(2, entry("changed")))["payload"]

        for document in (foreign, json.dumps(altered).encode(), b"x" * (CATALOG_LIMIT + 1)):
            with self.subTest(length=len(document)):
                fallback = self.refresh(document)
                self.assertTrue(fallback.stale)
                self.assertEqual(fallback.refreshed_at, first.refreshed_at)
                self.assertEqual(fallback.catalog, first.catalog)
                self.assertEqual(self.path.read_bytes(), valid)

    def test_rejects_duplicate_entries_and_nonofficial_downloads(self):
        outside = {**entry(), "url": "https://example.test/termia-plugin-fixture-0.1.0.tar.gz"}
        wrong_file = {**entry(), "url": entry()["url"].replace("fixture", "wrong")}
        for document in (self.signed(1, entry(), entry()), self.signed(1, outside), self.signed(1, wrong_file)):
            with self.subTest(document=document), self.assertRaises(CatalogError):
                verify_catalog(document, self.public)

    def test_offline_fallback_keeps_the_entire_verified_list(self):
        download = Mock(side_effect=UpdateError("update_network_failed"))
        self.assertIsNone(self.cache.refresh(download, Event()))
        first = self.refresh(self.signed(1, entry(), entry("uninstalled")))
        fallback = self.cache.refresh(download, Event())
        self.assertTrue(fallback.stale)
        self.assertEqual(fallback.catalog, first.catalog)
        self.assertEqual(fallback.refreshed_at, first.refreshed_at)

    def test_rejects_an_older_or_conflicting_signed_revision(self):
        accepted = self.signed(2, entry("accepted"))
        self.refresh(accepted)
        for document in (self.signed(1), self.signed(2, entry("conflict"))):
            with self.subTest(document=document):
                self.assertTrue(self.refresh(document).stale)
                self.assertEqual(self.path.read_bytes(), accepted)
        self.assertFalse(self.refresh(self.signed(3)).stale)

    def test_failed_write_keeps_previous_copy_and_uses_verified_catalog_in_memory(self):
        signed = self.signed()
        self.refresh(signed)
        with (patch("termia.addon_catalog.os.replace", side_effect=OSError("test failure")),
              self.assertLogs("termia.addon_catalog", level="WARNING")):
            refreshed = self.refresh(self.signed(2, entry("new")))
        self.assertFalse(refreshed.stale)
        self.assertEqual(refreshed.catalog.revision, 2)
        self.assertEqual(self.path.read_bytes(), signed)
        for document in (signed, self.signed(2, entry("conflict"))):
            with self.subTest(document=document):
                fallback = self.refresh(document)
                self.assertTrue(fallback.stale)
                self.assertEqual(fallback.catalog, refreshed.catalog)
        self.assertEqual(self.path.read_bytes(), signed)

    def test_verified_catalog_is_available_when_the_first_write_cannot_open_its_lock(self):
        self.path.with_name("catalog.json.lock").mkdir()
        with self.assertLogs("termia.addon_catalog", level="WARNING"):
            refreshed = self.refresh(self.signed())
        self.assertFalse(refreshed.stale)
        self.assertFalse(self.path.exists())
        download = Mock(side_effect=UpdateError("update_network_failed"))
        fallback = self.cache.refresh(download, Event())
        self.assertTrue(fallback.stale)
        self.assertEqual(fallback.catalog, refreshed.catalog)
        self.assertEqual(fallback.refreshed_at, refreshed.refreshed_at)

    def test_cache_is_reverified_on_read(self):
        self.refresh(self.signed())
        self.path.write_bytes(self.signed(2, key=Ed25519PrivateKey.generate()))
        self.assertIsNone(self.cache.load())

    def test_cancelled_refresh_does_not_replace_cache(self):
        signed = self.signed()
        self.refresh(signed)
        cancel = Event()

        def download(event):
            event.set()
            return self.signed(2)

        with self.assertRaises(UpdateError):
            self.cache.refresh(download, cancel)
        self.assertEqual(self.path.read_bytes(), signed)
