"""Streaming authenticated encryption for temporary export archives."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.app.config import settings


EXPORT_MAGIC = b"BDCEXP1"
EXPORT_FORMAT_VERSION = 1
EXPORT_CIPHER = "AES-256-GCM-CHUNKED-EXPORT-V1"
EXPORT_HEADER_LIMIT = 64 * 1024
NONCE_PREFIX_BYTES = 8
TAG_BYTES = 16
_KEY_ENTRY = re.compile(r"^(?P<version>[1-9][0-9]{0,8}):(?P<key>[A-Za-z0-9+/_=-]+)$")


class ExportEncryptionError(RuntimeError):
    pass


class ExportDecryptionError(RuntimeError):
    pass


@dataclass(frozen=True)
class ExportKeyring:
    keys: Dict[int, bytes]
    active_version: int


@dataclass(frozen=True)
class EncryptedExport:
    key_version: int
    chunk_size: int
    chunk_count: int
    plaintext_size: int
    artifact_size: int
    artifact_sha256: str
    plaintext_sha256: str


def _decode_key(value: str) -> bytes:
    try:
        decoded = base64.b64decode(value.strip(), validate=True)
    except (binascii.Error, ValueError):
        try:
            decoded = base64.urlsafe_b64decode(value.strip())
        except (binascii.Error, ValueError) as exc:
            raise ExportEncryptionError("An export encryption key is invalid.") from exc
    if len(decoded) != 32:
        raise ExportEncryptionError(
            "Each EXPORT_ENCRYPTION_KEYS entry must decode to 32 bytes."
        )
    return decoded


def load_export_keyring() -> ExportKeyring:
    raw = (settings.EXPORT_ENCRYPTION_KEYS or "").strip()
    if not raw:
        raise ExportEncryptionError(
            "EXPORT_ENCRYPTION_KEYS is not configured; exports are unavailable."
        )
    try:
        active_version = int(settings.EXPORT_ENCRYPTION_ACTIVE_KEY_VERSION or 0)
    except (TypeError, ValueError) as exc:
        raise ExportEncryptionError(
            "EXPORT_ENCRYPTION_ACTIVE_KEY_VERSION is invalid."
        ) from exc
    if active_version < 1:
        raise ExportEncryptionError(
            "EXPORT_ENCRYPTION_ACTIVE_KEY_VERSION must be at least 1."
        )
    keys: Dict[int, bytes] = {}
    for entry in re.split(r"[,;\n]+", raw):
        entry = entry.strip()
        if not entry:
            continue
        match = _KEY_ENTRY.match(entry)
        if match is None:
            raise ExportEncryptionError(
                "EXPORT_ENCRYPTION_KEYS must use version:base64-key entries."
            )
        version = int(match.group("version"))
        if version in keys:
            raise ExportEncryptionError("Export encryption key versions are duplicate.")
        keys[version] = _decode_key(match.group("key"))
    if active_version not in keys:
        raise ExportEncryptionError("The active export encryption key is unavailable.")
    return ExportKeyring(keys=keys, active_version=active_version)


def export_encryption_status() -> dict:
    try:
        keyring = load_export_keyring()
    except ExportEncryptionError:
        return {"configured": False, "active_key_version": None}
    return {
        "configured": True,
        "active_key_version": keyring.active_version,
        "available_key_versions": sorted(keyring.keys),
    }


def _canonical_json(payload: dict) -> bytes:
    return json.dumps(
        payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _header_hash(header_bytes: bytes) -> bytes:
    hasher = hashlib.sha256()
    hasher.update(EXPORT_MAGIC)
    hasher.update(struct.pack(">I", len(header_bytes)))
    hasher.update(header_bytes)
    return hasher.digest()


def _aad(header_digest: bytes, index: int, final: bool) -> bytes:
    return (
        b"bd-copilot:export-artifact:v1:"
        + header_digest
        + b":"
        + str(index).encode("ascii")
        + (b":final" if final else b":data")
    )


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def _write_u32(handle, value: int) -> None:
    handle.write(struct.pack(">I", int(value)))


def _read_u32(handle, label: str) -> int:
    raw = handle.read(4)
    if len(raw) != 4:
        raise ExportDecryptionError(f"The export artifact {label} is truncated.")
    return struct.unpack(">I", raw)[0]


def encrypt_export_file(
    source: Path,
    destination: Path,
    *,
    export_id: str,
    scope: str,
    subject_id: int,
) -> EncryptedExport:
    keyring = load_export_keyring()
    key_version = keyring.active_version
    chunk_size = max(64 * 1024, min(16 * 1024 * 1024, settings.EXPORT_CHUNK_SIZE_BYTES))
    nonce_prefix = os.urandom(NONCE_PREFIX_BYTES)
    header = {
        "cipher": EXPORT_CIPHER,
        "format_version": EXPORT_FORMAT_VERSION,
        "export_id": export_id,
        "scope": scope,
        "subject_id": int(subject_id),
        "key_version": key_version,
        "chunk_size": chunk_size,
        "nonce_prefix": base64.b64encode(nonce_prefix).decode("ascii"),
    }
    header_bytes = _canonical_json(header)
    if len(header_bytes) > EXPORT_HEADER_LIMIT:
        raise ExportEncryptionError("The export artifact header is too large.")
    header_digest = _header_hash(header_bytes)
    cipher = AESGCM(keyring.keys[key_version])
    plaintext_hasher = hashlib.sha256()
    plaintext_size = 0
    chunk_count = 0
    descriptor = os.open(
        str(destination),
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    try:
        with os.fdopen(descriptor, "wb") as out_handle:
            out_handle.write(EXPORT_MAGIC)
            _write_u32(out_handle, len(header_bytes))
            out_handle.write(header_bytes)
            with Path(source).open("rb") as input_handle:
                while True:
                    chunk = input_handle.read(chunk_size)
                    final = len(chunk) < chunk_size
                    nonce = nonce_prefix + struct.pack(">I", chunk_count)
                    ciphertext = cipher.encrypt(
                        nonce,
                        chunk,
                        _aad(header_digest, chunk_count, final),
                    )
                    _write_u32(out_handle, len(ciphertext))
                    out_handle.write(ciphertext)
                    plaintext_hasher.update(chunk)
                    plaintext_size += len(chunk)
                    chunk_count += 1
                    if final:
                        break
            out_handle.flush()
            os.fsync(out_handle.fileno())
    except OSError as exc:
        try:
            os.unlink(destination)
        except OSError:
            pass
        raise ExportEncryptionError(
            "Unable to write the encrypted export artifact; check free disk space."
        ) from exc
    except Exception:
        try:
            os.unlink(destination)
        except OSError:
            pass
        raise
    return EncryptedExport(
        key_version=key_version,
        chunk_size=chunk_size,
        chunk_count=chunk_count,
        plaintext_size=plaintext_size,
        artifact_size=destination.stat().st_size,
        artifact_sha256=sha256_file(destination),
        plaintext_sha256=plaintext_hasher.hexdigest(),
    )


def _read_header(path: Path) -> tuple[dict, bytes, int]:
    with Path(path).open("rb") as handle:
        if handle.read(len(EXPORT_MAGIC)) != EXPORT_MAGIC:
            raise ExportDecryptionError("The export artifact header is invalid.")
        header_length = _read_u32(handle, "header")
        if header_length < 2 or header_length > EXPORT_HEADER_LIMIT:
            raise ExportDecryptionError("The export artifact header is invalid.")
        header_bytes = handle.read(header_length)
        if len(header_bytes) != header_length:
            raise ExportDecryptionError("The export artifact header is truncated.")
        try:
            header = json.loads(header_bytes.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ExportDecryptionError("The export artifact header is invalid.") from exc
        if not isinstance(header, dict):
            raise ExportDecryptionError("The export artifact header is invalid.")
        if header.get("cipher") != EXPORT_CIPHER:
            raise ExportDecryptionError("The export artifact cipher is unsupported.")
        if header.get("format_version") != EXPORT_FORMAT_VERSION:
            raise ExportDecryptionError("The export artifact format is unsupported.")
        try:
            chunk_size = int(header.get("chunk_size"))
            key_version = int(header.get("key_version"))
            nonce_prefix = base64.b64decode(
                str(header.get("nonce_prefix") or ""), validate=True
            )
        except (TypeError, ValueError, binascii.Error) as exc:
            raise ExportDecryptionError("The export encryption metadata is invalid.") from exc
        if chunk_size < 64 * 1024 or chunk_size > 16 * 1024 * 1024:
            raise ExportDecryptionError("The export chunk size is invalid.")
        if key_version < 1 or len(nonce_prefix) != NONCE_PREFIX_BYTES:
            raise ExportDecryptionError("The export encryption metadata is invalid.")
        offset = len(EXPORT_MAGIC) + 4 + len(header_bytes)
        return header, _header_hash(header_bytes), offset


def decrypt_export_file(
    artifact_path: Path,
    destination_path: Path,
    *,
    export_id: str,
    scope: str,
    subject_id: int,
    key_version: int,
) -> tuple[str, int]:
    keyring = load_export_keyring()
    key = keyring.keys.get(int(key_version))
    if key is None:
        raise ExportEncryptionError(
            "The export encryption key version is unavailable."
        )
    header, header_digest, offset = _read_header(artifact_path)
    if (
        header.get("export_id") != export_id
        or header.get("scope") != scope
        or int(header.get("subject_id")) != int(subject_id)
        or int(header.get("key_version")) != int(key_version)
    ):
        raise ExportDecryptionError("The export artifact identity is inconsistent.")
    nonce_prefix = base64.b64decode(header["nonce_prefix"], validate=True)
    cipher = AESGCM(key)
    hasher = hashlib.sha256()
    total = 0
    descriptor = os.open(
        str(destination_path),
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    output = os.fdopen(descriptor, "wb")
    try:
        with Path(artifact_path).open("rb") as handle:
            handle.seek(offset)
            index = 0
            while True:
                length = _read_u32(handle, "chunk")
                if length < TAG_BYTES or length > int(header["chunk_size"]) + TAG_BYTES:
                    raise ExportDecryptionError("The export artifact chunk is invalid.")
                ciphertext = handle.read(length)
                if len(ciphertext) != length:
                    raise ExportDecryptionError("The export artifact is truncated.")
                # The final flag is carried in associated data. The writer marks
                # the last chunk final; the reader detects EOF after the chunk.
                next_byte = handle.read(1)
                final = next_byte == b""
                handle.seek(-1, os.SEEK_CUR) if next_byte else None
                nonce = nonce_prefix + struct.pack(">I", index)
                try:
                    plaintext = cipher.decrypt(
                        nonce,
                        ciphertext,
                        _aad(header_digest, index, final),
                    )
                except InvalidTag as exc:
                    raise ExportDecryptionError(
                        "The export artifact failed authentication."
                    ) from exc
                if not final and len(plaintext) != int(header["chunk_size"]):
                    raise ExportDecryptionError("The export chunk size is invalid.")
                output.write(plaintext)
                hasher.update(plaintext)
                total += len(plaintext)
                index += 1
                if final:
                    break
        output.flush()
        os.fsync(output.fileno())
    except Exception:
        output.close()
        try:
            os.unlink(destination_path)
        except OSError:
            pass
        raise
    finally:
        if not output.closed:
            output.close()
    return hasher.hexdigest(), total
