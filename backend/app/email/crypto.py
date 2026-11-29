"""Dedicated authenticated encryption for transactional email payloads.

Email payloads contain bearer links and are encrypted with AES-256-GCM using a
separate ``EMAIL_ENCRYPTION_KEYS`` key ring. The associated data binds ciphertext
to the outbox row and template purpose, so moving a payload to another row fails
authentication. AI credential ciphertext is never reused.
"""

from __future__ import annotations

import base64
import binascii
import os
import re
from typing import Any, Dict, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.app.config import settings


class EmailEncryptionUnavailable(RuntimeError):
    pass


class EmailDecryptionError(RuntimeError):
    pass


_KEY_ENTRY = re.compile(r"^(?P<version>[1-9][0-9]{0,8}):(?P<key>[A-Za-z0-9+/_=-]+)$")
_NONCE_BYTES = 12


def _decode_key(value: str) -> bytes:
    normalized = value.strip()
    try:
        decoded = base64.b64decode(normalized, validate=True)
    except (binascii.Error, ValueError):
        try:
            decoded = base64.urlsafe_b64decode(normalized)
        except (binascii.Error, ValueError) as exc:
            raise EmailEncryptionUnavailable(
                "Email encryption keys are invalid."
            ) from exc
    if len(decoded) != 32:
        raise EmailEncryptionUnavailable(
            "Email encryption keys must decode to 32 bytes."
        )
    return decoded


def load_email_keyring() -> Tuple[Dict[int, bytes], int]:
    raw = (settings.EMAIL_ENCRYPTION_KEYS or "").strip()
    if not raw:
        raise EmailEncryptionUnavailable(
            "Email encryption is not configured on this server."
        )
    active_version = int(settings.EMAIL_ENCRYPTION_ACTIVE_KEY_VERSION or 0)
    if active_version < 1:
        raise EmailEncryptionUnavailable(
            "Email encryption active key version is not configured."
        )
    keys: Dict[int, bytes] = {}
    for entry in re.split(r"[,;\n]+", raw):
        entry = entry.strip()
        if not entry:
            continue
        match = _KEY_ENTRY.match(entry)
        if match is None:
            raise EmailEncryptionUnavailable("Email encryption keys are invalid.")
        version = int(match.group("version"))
        if version in keys:
            raise EmailEncryptionUnavailable(
                "Email encryption key versions must be unique."
            )
        keys[version] = _decode_key(match.group("key"))
    if active_version not in keys:
        raise EmailEncryptionUnavailable(
            "The active email encryption key version is unavailable."
        )
    return keys, active_version


def _aad(purpose: str, object_id: int, key_version: int) -> bytes:
    return (
        f"bd-copilot:email:v1:{purpose}:{object_id}:{key_version}"
    ).encode("utf-8")


def encrypt_email_payload(
    payload: dict[str, Any],
    *,
    purpose: str,
    object_id: int,
) -> tuple[str, int]:
    import json

    keys, active_version = load_email_keyring()
    nonce = os.urandom(_NONCE_BYTES)
    plaintext = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ciphertext = AESGCM(keys[active_version]).encrypt(
        nonce,
        plaintext,
        _aad(purpose, object_id, active_version),
    )
    return base64.b64encode(nonce + ciphertext).decode("ascii"), active_version


def decrypt_email_payload(
    encrypted: str,
    *,
    purpose: str,
    object_id: int,
    key_version: int,
) -> dict[str, Any]:
    import json

    keys, _ = load_email_keyring()
    key = keys.get(int(key_version))
    if key is None:
        raise EmailDecryptionError(
            "The email encryption key version is unavailable."
        )
    try:
        raw = base64.b64decode(encrypted, validate=True)
        nonce, ciphertext = raw[: _NONCE_BYTES], raw[_NONCE_BYTES :]
        plaintext = AESGCM(key).decrypt(
            nonce,
            ciphertext,
            _aad(purpose, object_id, int(key_version)),
        )
        parsed = json.loads(plaintext.decode("utf-8"))
    except (InvalidTag, ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise EmailDecryptionError(
            "The encrypted email payload could not be authenticated."
        ) from exc
    if not isinstance(parsed, dict):
        raise EmailDecryptionError("The encrypted email payload is invalid.")
    return parsed


def email_encryption_status() -> dict[str, Any]:
    try:
        keys, active_version = load_email_keyring()
    except EmailEncryptionUnavailable:
        return {
            "configured": False,
            "active_key_version": None,
            "available_key_versions": [],
            "message": "Email encryption is not configured.",
        }
    return {
        "configured": True,
        "active_key_version": active_version,
        "available_key_versions": sorted(keys),
        "message": "Email payloads use dedicated authenticated encryption.",
    }
