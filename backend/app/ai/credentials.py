"""Authenticated encryption for workspace AI provider credentials.

The master key ring comes from the environment, never from the database and
never from a hardcoded fallback. Ciphertext is bound to the workspace and
provider through AES-GCM associated data, so copying a row to another workspace
or provider fails authentication.
"""

from __future__ import annotations

import base64
import binascii
import os
import re
from typing import Dict, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.app.config import settings


class CredentialEncryptionUnavailable(Exception):
    """Raised when the server key ring is missing or unusable."""


class CredentialDecryptionError(Exception):
    """Raised when a stored credential cannot be authenticated."""


class InvalidCredentialSecret(ValueError):
    """Raised when a submitted credential does not pass format checks."""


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
            raise CredentialEncryptionUnavailable(
                "Credential encryption keys are invalid."
            ) from exc
    if len(decoded) != 32:
        raise CredentialEncryptionUnavailable(
            "Credential encryption keys must decode to 32 bytes."
        )
    return decoded


def _load_keyring() -> Tuple[Dict[int, bytes], int]:
    raw = (settings.AI_CREDENTIAL_ENCRYPTION_KEYS or "").strip()
    if not raw:
        raise CredentialEncryptionUnavailable(
            "Credential encryption is not configured on this server."
        )

    active_version = int(settings.AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION or 0)
    if active_version < 1:
        raise CredentialEncryptionUnavailable(
            "Credential encryption active key version is not configured."
        )

    keys: Dict[int, bytes] = {}
    for entry in re.split(r"[,;\n]+", raw):
        entry = entry.strip()
        if not entry:
            continue
        match = _KEY_ENTRY.match(entry)
        if match is None:
            raise CredentialEncryptionUnavailable(
                "Credential encryption keys are invalid."
            )
        version = int(match.group("version"))
        if version in keys:
            raise CredentialEncryptionUnavailable(
                "Credential encryption key versions must be unique."
            )
        keys[version] = _decode_key(match.group("key"))

    if active_version not in keys:
        raise CredentialEncryptionUnavailable(
            "The active credential encryption key version is unavailable."
        )
    return keys, active_version


def encryption_status() -> dict:
    """Return safe key-ring metadata without exposing key material."""
    try:
        keys, active_version = _load_keyring()
    except CredentialEncryptionUnavailable:
        return {
            "configured": False,
            "active_key_version": None,
            "available_key_versions": [],
            "message": (
                "Credential encryption is not available. Configure the server "
                "key ring before saving provider credentials."
            ),
        }
    return {
        "configured": True,
        "active_key_version": active_version,
        "available_key_versions": sorted(keys),
        "message": "Workspace credentials are encrypted with authenticated encryption.",
    }


def _aad(workspace_id: int, provider_key: str, key_version: int) -> bytes:
    return (
        f"bd-copilot:ai-credential:v1:{workspace_id}:{provider_key}:{key_version}"
    ).encode("utf-8")


def validate_secret_input(secret: str) -> str:
    """Validate and clean an API key without ever echoing it."""
    if not isinstance(secret, str):
        raise InvalidCredentialSecret("API key must be text.")
    cleaned = secret.strip()
    if len(cleaned) < 8:
        raise InvalidCredentialSecret("API key must be at least 8 characters.")
    if len(cleaned) > 4096:
        raise InvalidCredentialSecret("API key must be at most 4096 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise InvalidCredentialSecret("API key cannot contain control characters.")
    if any(char.isspace() for char in cleaned):
        raise InvalidCredentialSecret("API key cannot contain whitespace.")
    return cleaned


_MAX_BOUND_TEXT_BYTES = 16 * 1024


def encrypt_bound_text(value: str, *, aad: bytes) -> tuple[str, int]:
    """Encrypt arbitrary short-lived secret text with caller-supplied AAD.

    Used for LinkedIn OAuth verifiers and provider tokens. The AAD must bind
    the ciphertext to the exact workspace, user and record that owns it.
    """
    if not isinstance(value, str) or not value:
        raise InvalidCredentialSecret("Credential value must be non-empty text.")
    if len(value.encode("utf-8")) > _MAX_BOUND_TEXT_BYTES:
        raise InvalidCredentialSecret("Credential value is too large.")
    if not isinstance(aad, (bytes, bytearray)) or not aad:
        raise ValueError("Credential associated data is required.")
    if len(aad) > 1024:
        raise ValueError("Credential associated data is too large.")

    keys, active_version = _load_keyring()
    nonce = os.urandom(_NONCE_BYTES)
    ciphertext = AESGCM(keys[active_version]).encrypt(
        nonce,
        value.encode("utf-8"),
        bytes(aad),
    )
    envelope = base64.b64encode(nonce + ciphertext).decode("ascii")
    return envelope, active_version


def decrypt_bound_text(
    envelope: str,
    *,
    key_version: int,
    aad: bytes,
) -> str:
    """Decrypt text previously encrypted with :func:`encrypt_bound_text`."""
    if not isinstance(aad, (bytes, bytearray)) or not aad:
        raise ValueError("Credential associated data is required.")
    if len(aad) > 1024:
        raise ValueError("Credential associated data is too large.")

    keys, _ = _load_keyring()
    key = keys.get(int(key_version))
    if key is None:
        raise CredentialEncryptionUnavailable(
            "The credential encryption key version needed by this record is unavailable."
        )
    try:
        payload = base64.b64decode(envelope, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise CredentialDecryptionError("Stored credential is invalid.") from exc
    if len(payload) <= _NONCE_BYTES:
        raise CredentialDecryptionError("Stored credential is invalid.")
    nonce, ciphertext = payload[:_NONCE_BYTES], payload[_NONCE_BYTES:]
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, bytes(aad))
    except InvalidTag as exc:
        raise CredentialDecryptionError("Stored credential failed authentication.") from exc
    if len(plaintext) > _MAX_BOUND_TEXT_BYTES:
        raise CredentialDecryptionError("Stored credential is invalid.")
    try:
        return plaintext.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CredentialDecryptionError("Stored credential is invalid.") from exc


def encrypt_secret(secret: str, *, workspace_id: int, provider_key: str) -> tuple[str, int]:
    cleaned = validate_secret_input(secret)
    keys, active_version = _load_keyring()
    nonce = os.urandom(_NONCE_BYTES)
    ciphertext = AESGCM(keys[active_version]).encrypt(
        nonce,
        cleaned.encode("utf-8"),
        _aad(workspace_id, provider_key, active_version),
    )
    envelope = base64.b64encode(nonce + ciphertext).decode("ascii")
    return envelope, active_version


def decrypt_secret(
    envelope: str,
    *,
    key_version: int,
    workspace_id: int,
    provider_key: str,
) -> str:
    keys, _ = _load_keyring()
    key = keys.get(int(key_version))
    if key is None:
        raise CredentialEncryptionUnavailable(
            "The credential encryption key version needed by this record is unavailable."
        )
    try:
        payload = base64.b64decode(envelope, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise CredentialDecryptionError("Stored credential is invalid.") from exc
    if len(payload) <= _NONCE_BYTES:
        raise CredentialDecryptionError("Stored credential is invalid.")
    nonce, ciphertext = payload[:_NONCE_BYTES], payload[_NONCE_BYTES:]
    try:
        plaintext = AESGCM(key).decrypt(
            nonce,
            ciphertext,
            _aad(workspace_id, provider_key, int(key_version)),
        )
    except InvalidTag as exc:
        raise CredentialDecryptionError("Stored credential failed authentication.") from exc
    try:
        return plaintext.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CredentialDecryptionError("Stored credential is invalid.") from exc


def redact_secret(value: Optional[str]) -> str:
    """Safe helper for logs and diagnostics."""
    return "[redacted]" if value else ""
