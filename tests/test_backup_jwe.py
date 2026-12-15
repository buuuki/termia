# SPDX-License-Identifier: GPL-3.0-or-later
"""Read flattened JWE fixtures produced independently of the Termia reader."""
import base64
import hashlib
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.keywrap import aes_key_wrap

from termia import backup_jwe
from termia.config_io import (
    InvalidMasterPasswordError,
    MissingMasterPasswordError,
    StorageLimitError,
)


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def encrypt_document(plaintext: bytes, password: str) -> bytes:
    """Create a synthetic PBES2 JWE without calling the production codecs."""
    algorithm = "PBES2-HS512+A256KW"
    salt = secrets.token_bytes(16)
    header = {"alg": algorithm, "enc": "A256GCM", "p2s": _encode(salt), "p2c": 100_000}
    protected = _encode(json.dumps(header).encode())
    wrapping_key = hashlib.pbkdf2_hmac(
        "sha512", password.encode(), algorithm.encode() + b"\0" + salt, header["p2c"], dklen=32,
    )
    key = AESGCM.generate_key(bit_length=256)
    iv = secrets.token_bytes(12)
    sealed = AESGCM(key).encrypt(iv, plaintext, protected.encode("ascii"))
    return json.dumps({
        "protected": protected,
        "encrypted_key": _encode(aes_key_wrap(wrapping_key, key)),
        "iv": _encode(iv),
        "ciphertext": _encode(sealed[:-16]),
        "tag": _encode(sealed[-16:]),
    }).encode()


class BackupJweTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = "sintètic-" + secrets.token_urlsafe()
        cls.plaintext = '{"text":"àèñ"}'.encode()
        cls.document = encrypt_document(cls.plaintext, cls.password)
        cls.envelope = json.loads(cls.document)
        encoded = cls.envelope["protected"]
        cls.header = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "backup.jwe"
        self.path.write_bytes(self.document)

    def test_password_retry_and_authenticated_utf8_document(self):
        with self.assertRaises(MissingMasterPasswordError):
            backup_jwe.decrypt_document(self.path, None)
        with self.assertRaises(InvalidMasterPasswordError):
            backup_jwe.decrypt_document(self.path, "wrong")
        self.assertEqual(backup_jwe.decrypt_document(self.path, self.password), {"text": "àèñ"})
        self.assertEqual(self.path.read_bytes(), self.document)

    def test_all_fields_are_authenticated_including_exact_header_encoding(self):
        for field, value in self.envelope.items():
            with self.subTest(field=field):
                if field == "protected":
                    changed = _encode(json.dumps(self.header, separators=(",", ":")).encode())
                else:
                    changed = ("A" if value[0] != "A" else "B") + value[1:]
                self.path.write_text(json.dumps({**self.envelope, field: changed}))
                with self.assertRaises(ValueError):
                    backup_jwe.decrypt_document(self.path, self.password)

    def assert_invalid_format(self, raw, password=None):
        self.path.write_bytes(raw)
        with self.assertRaises(ValueError) as caught:
            backup_jwe.decrypt_document(self.path, password)
        self.assertNotIsInstance(caught.exception, (MissingMasterPasswordError, InvalidMasterPasswordError))

    def test_invalid_envelope_and_duplicate_keys(self):
        self.assert_invalid_format(self.plaintext)
        self.assert_invalid_format(b'{"iv":"duplicate",' + self.document[1:])
        duplicate = b'{"alg":"duplicate",' + json.dumps(self.header).encode()[1:]
        # A non-zero unused bit must not produce an alias of the same tag.
        alias = _encode(bytes(16))[:-1] + "B"
        for changes in (
            {"tag": alias}, {"protected": _encode(duplicate)}, {"unprotected": {}}, {"aad": "AA"},
            {"iv": _encode(bytes(11))}, {"tag": _encode(bytes(15))},
            {"encrypted_key": _encode(bytes(39))}, {"ciphertext": "!!"}, {"ciphertext": "AAAAA"}, {"tag": self.envelope["tag"] + "=="},
        ):
            with self.subTest(fields=list(changes)):
                self.assert_invalid_format(json.dumps({**self.envelope, **changes}).encode())

    def with_header(self, **changes):
        protected = _encode(json.dumps({**self.header, **changes}).encode())
        return json.dumps({**self.envelope, "protected": protected}).encode()

    def test_header_policy_and_cost_are_checked_before_password(self):
        for changes in (
            {"alg": "dir"}, {"enc": "A128GCM"}, {"zip": "DEF"}, {"typ": "JWT"},
            {"p2c": True}, {"p2c": 100_000.0}, {"p2c": 99_999},
            {"p2s": _encode(bytes(7))}, {"p2s": _encode(bytes(65))},
        ):
            with self.subTest(changes=changes):
                self.assert_invalid_format(self.with_header(**changes))
        self.path.write_bytes(self.with_header(p2c=2_000_001))
        with self.assertRaises(StorageLimitError):
            backup_jwe.decrypt_document(self.path, None)
        for size in (8, 64):
            self.path.write_bytes(self.with_header(p2s=_encode(bytes(size)), p2c=2_000_000))
            with self.assertRaises(MissingMasterPasswordError):
                backup_jwe.decrypt_document(self.path, None)

    def test_file_and_plaintext_limits(self):
        with (
            patch.object(backup_jwe, "MAX_FILE_BYTES", len(self.document) - 1),
            self.assertRaises(StorageLimitError),
        ):
            backup_jwe.decrypt_document(self.path, None)
        with (
            patch.object(backup_jwe, "MAX_DOCUMENT_BYTES", len(self.plaintext) - 1),
            self.assertRaises(StorageLimitError),
        ):
            backup_jwe.decrypt_document(self.path, self.password)
        with (
            patch.object(backup_jwe, "MAX_FILE_BYTES", len(self.document)),
            patch.object(backup_jwe, "MAX_DOCUMENT_BYTES", len(self.plaintext)),
        ):
            self.assertEqual(backup_jwe.decrypt_document(self.path, self.password), {"text": "àèñ"})

    def test_item_budget_before_building_the_document_ignores_punctuation_in_text(self):
        value = {"text": ',",,,[[[{{{'}
        with patch.object(backup_jwe, "MAX_JSON_ITEMS", 3):
            self.path.write_bytes(encrypt_document(json.dumps(value).encode(), self.password))
            self.assertEqual(backup_jwe.decrypt_document(self.path, self.password), value)
            self.path.write_bytes(encrypt_document(b'{"a":[0,0,0]}', self.password))
            with self.assertRaises(StorageLimitError):
                backup_jwe.decrypt_document(self.path, self.password)

    def test_authenticated_payload_must_be_a_strict_utf8_json_object(self):
        for data in (
            b"[]", b'{"text":"\xff"}', "{}".encode("utf-16"), b'{"nested":{"id":1,"id":2}}',
            b'{"count":NaN}', b'{"count":Infinity}', b'{"count":1e9999}', b"{}{}",
            br'{"text":"\ud800"}', br'{"\udfff":"x"}', b'{"a":' + b"[" * 65 + b"]" * 65 + b"}",
        ):
            with self.subTest(data=data):
                self.assert_invalid_format(encrypt_document(data, self.password), self.password)
