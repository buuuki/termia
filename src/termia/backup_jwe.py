# SPDX-License-Identifier: GPL-3.0-or-later
"""Read single-recipient flattened JWE backups (RFC 7516 §7.2.2, RFC 7518 §4.8)."""
from __future__ import annotations

import base64
import json
import math
import re
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.keywrap import InvalidUnwrap, aes_key_unwrap

from .config_io import (
    MAX_DECODED_BYTES,
    InvalidMasterPasswordError,
    MissingMasterPasswordError,
    StorageLimitError,
    check_size,
    unique_json_fields,
    validate_iterations,
)

# Separate aggregate budget for connections, notes and the rest of the profile.
MAX_DOCUMENT_BYTES = 3 * MAX_DECODED_BYTES
MAX_JSON_ITEMS = 1_000_000
MAX_FILE_BYTES = 4 * ((MAX_DOCUMENT_BYTES + 2) // 3) + 4096
_ALGORITHM = "PBES2-HS512+A256KW"


def _number(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Non-finite JSON number")
    return value


def _object(raw: bytes) -> dict:
    try:
        value = json.loads(
            raw.decode("utf-8"), object_pairs_hook=unique_json_fields,
            parse_constant=_number, parse_float=_number,
        )
    except (ValueError, RecursionError):
        raise ValueError("Invalid backup JSON") from None
    if isinstance(value, dict):
        return value
    raise ValueError("Expected a JSON object")


def _base64url(value: object, maximum: int, minimum: int | None = None) -> str:
    if not isinstance(value, str) or not value.isascii():
        raise ValueError("Invalid base64url value")
    if len(value) > (4 * maximum + 2) // 3:
        raise StorageLimitError()
    if len(value) * 3 // 4 < (maximum if minimum is None else minimum) or len(value) % 4 == 1:
        raise ValueError("Invalid base64url length")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        raise ValueError("Expected unpadded base64url")
    # Only the last partial group can have non-zero unused bits.
    if remainder := len(value) % 4:
        tail = value[-remainder:]
        if base64.urlsafe_b64encode(_decode(tail)).rstrip(b"=") != tail.encode("ascii"):
            raise ValueError("Non-canonical base64url")
    return value


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _bound_json_items(raw: bytes) -> None:
    # Each non-empty container starts one value, and each comma adds another.
    # A short array of tiny values can otherwise allocate far more than its byte limit.
    if sum(raw.count(token) for token in (b"[", b"{", b",")) <= MAX_JSON_ITEMS:
        return
    # Ignore punctuation inside strings, including escaped quotes in notes.
    remaining = MAX_JSON_ITEMS
    quoted = False
    for match in re.finditer(rb'\\.|"|[,\[{]', raw):
        if match[0] == b'"':
            quoted = not quoted
        elif not quoted:
            remaining -= 1
            if remaining < 0:
                raise StorageLimitError()


def _check_json_tree(value: object, depth: int = 0) -> None:
    if depth > 64:
        raise StorageLimitError()
    if isinstance(value, str):
        # json.loads accepts escaped lone surrogates, which cannot be stored as UTF-8.
        value.encode("utf-8")
    elif isinstance(value, dict):
        for key, item in value.items():
            key.encode("utf-8")
            _check_json_tree(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_json_tree(item, depth + 1)


def decrypt_document(path: Path, password: str | None) -> dict:
    """Authenticate the original protected header and all data before parsing any categories."""
    with path.open("rb") as stream:
        raw = check_size(stream.read(MAX_FILE_BYTES + 1), MAX_FILE_BYTES)
    # This profile allows exactly five strings. Bound the number of untrusted
    # JSON objects before parsing an unauthenticated, potentially large file.
    if raw.count(b"{") != 1 or b"[" in raw or raw.count(b",") != 4:
        raise ValueError("Unsupported JWE serialization")
    envelope = _object(raw)
    del raw
    if envelope.keys() != {"protected", "encrypted_key", "iv", "ciphertext", "tag"}:
        raise ValueError("Unsupported JWE serialization")
    protected = _base64url(envelope["protected"], 1024, 1)
    header = _object(_decode(protected))
    if (header.keys() != {"alg", "enc", "p2s", "p2c"}
            or header["alg"] != _ALGORITHM or header["enc"] != "A256GCM"):
        raise ValueError("Unsupported JWE header")
    validate_iterations(header["p2c"])
    salt = _decode(_base64url(header["p2s"], 64, 8))
    wrapped_key = _decode(_base64url(envelope["encrypted_key"], 40))
    iv = _decode(_base64url(envelope["iv"], 12))
    tag = _decode(_base64url(envelope["tag"], 16))
    # Defer the large allocation until the supplied password unwraps the key.
    _base64url(envelope["ciphertext"], MAX_DOCUMENT_BYTES, 1)
    if not password:
        raise MissingMasterPasswordError("A backup password is required")

    wrapping_key = PBKDF2HMAC(
        algorithm=hashes.SHA512(), length=32,
        salt=_ALGORITHM.encode("ascii") + b"\x00" + salt, iterations=header["p2c"],
    ).derive(password.encode("utf-8"))
    try:
        key = aes_key_unwrap(wrapping_key, wrapped_key)
        sealed = _decode(envelope.pop("ciphertext")) + tag
        plaintext = AESGCM(key).decrypt(iv, sealed, protected.encode("ascii"))
        del sealed
    except (InvalidUnwrap, InvalidTag) as error:
        raise InvalidMasterPasswordError("Incorrect backup password or damaged backup") from error
    _bound_json_items(plaintext)
    document = _object(plaintext)
    _check_json_tree(document)
    return document
