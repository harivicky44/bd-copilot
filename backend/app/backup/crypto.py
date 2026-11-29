"""Streaming authenticated encryption for database backups.

Artifact format
---------------
``BDCBACK1`` + 4-byte header length + canonical JSON header, followed by
length-prefixed AES-256-GCM chunks. The final authenticated chunk is empty and
marked final, so truncation is detected. Every chunk is bound to a hash of the
artifact header and to its index/final status through associated data.

The small manifest sidecar is separately AES-256-GCM encrypted and bound to the
artifact checksum and key version. A completed backup requires both files.
"""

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
from typing import BinaryIO, Dict

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.app.backup.errors import (
    BackupConfigurationError,
    BackupEncryptionError,
    BackupVerificationError,
)
from backend.app.backup.manifest import (
    BACKUP_CIPHER,
    BACKUP_FORMAT_VERSION,
    BackupManifest,
)
from backend.app.config import settings


ARTIFACT_MAGIC = b"BDCBACK1"
MANIFEST_MAGIC = b"BDCBMAN1"
ARTIFACT_HEADER_LIMIT = 64 * 1024
MANIFEST_LIMIT = 512 * 1024
NONCE_PREFIX_BYTES = 8
MANIFEST_NONCE_BYTES = 12
TAG_BYTES = 16
_KEY_ENTRY = re.compile(r"^(?P<version>[1-9][0-9]{0,8}):(?P<key>[A-Za-z0-9+/_=-]+)$")


@dataclass(frozen=True)
class BackupKeyring:
    keys: Dict[int, bytes]
    active_version: int


@dataclass(frozen=True)
class ArtifactCryptoResult:
    key_version: int
    chunk_size: int
    chunk_count: int
    plaintext_size: int
    plaintext_sha256: str
    artifact_size: int
    artifact_sha256: str


def _decode_key(value: str) -> bytes:
    normalized = value.strip()
    try:
        decoded = base64.b64decode(normalized, validate=True)
    except (binascii.Error, ValueError):
        try:
            decoded = base64.urlsafe_b64decode(normalized)
        except (binascii.Error, ValueError) as exc:
            raise BackupConfigurationError(
                "BACKUP_ENCRYPTION_KEYS contains an invalid key."
            ) from exc
    if len(decoded) != 32:
        raise BackupConfigurationError(
            "Each BACKUP_ENCRYPTION_KEYS entry must decode to 32 bytes."
        )
    return decoded


def load_backup_keyring() -> BackupKeyring:
    raw = (settings.BACKUP_ENCRYPTION_KEYS or "").strip()
    if not raw:
        raise BackupConfigurationError(
            "BACKUP_ENCRYPTION_KEYS is not configured; encrypted backup "
            "operations are unavailable."
        )
    try:
        active_version = int(settings.BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION or 0)
    except (TypeError, ValueError) as exc:
        raise BackupConfigurationError(
            "BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION is invalid."
        ) from exc
    if active_version < 1:
        raise BackupConfigurationError(
            "BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION must be at least 1."
        )
    keys: Dict[int, bytes] = {}
    for entry in re.split(r"[,;\n]+", raw):
        entry = entry.strip()
        if not entry:
            continue
        match = _KEY_ENTRY.match(entry)
        if match is None:
            raise BackupConfigurationError(
                "BACKUP_ENCRYPTION_KEYS must use version:base64-key entries."
            )
        version = int(match.group("version"))
        if version in keys:
            raise BackupConfigurationError(
                "BACKUP_ENCRYPTION_KEYS contains duplicate versions."
            )
        keys[version] = _decode_key(match.group("key"))
    if active_version not in keys:
        raise BackupConfigurationError(
            "The active backup encryption key version is unavailable."
        )
    return BackupKeyring(keys=keys, active_version=active_version)


def backup_encryption_status() -> dict:
    try:
        keyring = load_backup_keyring()
    except BackupConfigurationError:
        return {
            "configured": False,
            "active_key_version": None,
            "available_key_versions": [],
        }
    return {
        "configured": True,
        "active_key_version": keyring.active_version,
        "available_key_versions": sorted(keyring.keys),
    }


def _keyring_for_version(key_version: int) -> bytes:
    keyring = load_backup_keyring()
    key = keyring.keys.get(int(key_version))
    if key is None:
        raise BackupConfigurationError(
            f"Backup encryption key version {int(key_version)} is unavailable."
        )
    return key


def _canonical_json(payload: dict) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _header_hash(header_bytes: bytes) -> bytes:
    hasher = hashlib.sha256()
    hasher.update(ARTIFACT_MAGIC)
    hasher.update(struct.pack(">I", len(header_bytes)))
    hasher.update(header_bytes)
    return hasher.digest()


def _chunk_aad(header_digest: bytes, index: int, final: bool) -> bytes:
    return (
        b"bd-copilot:backup-artifact:v1:"
        + header_digest
        + b":"
        + str(index).encode("ascii")
        + (b":final" if final else b":data")
    )


def _manifest_aad(key_version: int, artifact_sha256: str) -> bytes:
    return (
        b"bd-copilot:backup-manifest:v1:"
        + str(int(key_version)).encode("ascii")
        + b":"
        + artifact_sha256.encode("ascii")
    )


def _write_u32(handle: BinaryIO, value: int) -> None:
    handle.write(struct.pack(">I", int(value)))


def _read_u32(handle: BinaryIO, *, label: str) -> int:
    raw = handle.read(4)
    if len(raw) != 4:
        raise BackupVerificationError(f"The backup {label} is truncated.")
    return struct.unpack(">I", raw)[0]


def sha256_file(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    hasher = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def _write_artifact(
    plaintext_path: Path,
    artifact_path: Path,
    *,
    backup_id: str,
    chunk_size: int,
) -> ArtifactCryptoResult:
    keyring = load_backup_keyring()
    key_version = keyring.active_version
    key = keyring.keys[key_version]
    nonce_prefix = os.urandom(NONCE_PREFIX_BYTES)
    header = {
        "backup_id": backup_id,
        "cipher": BACKUP_CIPHER,
        "format_version": BACKUP_FORMAT_VERSION,
        "key_version": key_version,
        "chunk_size": int(chunk_size),
        "nonce_prefix": base64.b64encode(nonce_prefix).decode("ascii"),
    }
    header_bytes = _canonical_json(header)
    if len(header_bytes) > ARTIFACT_HEADER_LIMIT:
        raise BackupConfigurationError("Backup artifact header is too large.")
    header_digest = _header_hash(header_bytes)
    cipher = AESGCM(key)
    plaintext_hasher = hashlib.sha256()
    plaintext_size = 0
    chunk_count = 0

    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    mode = 0o600
    descriptor = os.open(str(artifact_path), flags, mode)
    try:
        with os.fdopen(descriptor, "wb") as out_handle:
            out_handle.write(ARTIFACT_MAGIC)
            _write_u32(out_handle, len(header_bytes))
            out_handle.write(header_bytes)
            with Path(plaintext_path).open("rb") as plaintext:
                while True:
                    chunk = plaintext.read(chunk_size)
                    final = len(chunk) < chunk_size
                    nonce = nonce_prefix + struct.pack(">I", chunk_count)
                    aad = _chunk_aad(header_digest, chunk_count, final)
                    ciphertext = cipher.encrypt(nonce, chunk, aad)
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
            os.unlink(artifact_path)
        except OSError:
            pass
        raise BackupEncryptionError(
            "Unable to write the encrypted backup artifact; check free disk "
            "space and temporary-directory permissions."
        ) from exc
    except Exception:
        try:
            os.unlink(artifact_path)
        except OSError:
            pass
        raise

    artifact_size = artifact_path.stat().st_size
    artifact_sha = sha256_file(artifact_path)
    return ArtifactCryptoResult(
        key_version=key_version,
        chunk_size=int(chunk_size),
        chunk_count=chunk_count,
        plaintext_size=plaintext_size,
        plaintext_sha256=plaintext_hasher.hexdigest(),
        artifact_size=artifact_size,
        artifact_sha256=artifact_sha,
    )


def encrypt_artifact(
    plaintext_path: Path,
    artifact_path: Path,
    *,
    backup_id: str,
    chunk_size: int | None = None,
) -> ArtifactCryptoResult:
    size = int(chunk_size or settings.BACKUP_CHUNK_SIZE_BYTES)
    if size < 64 * 1024 or size > 16 * 1024 * 1024:
        raise BackupConfigurationError("Backup chunk size is out of range.")
    return _write_artifact(
        Path(plaintext_path),
        Path(artifact_path),
        backup_id=backup_id,
        chunk_size=size,
    )


def read_artifact_header(artifact_path: Path) -> tuple[dict, bytes, int]:
    with Path(artifact_path).open("rb") as handle:
        magic = handle.read(len(ARTIFACT_MAGIC))
        if magic != ARTIFACT_MAGIC:
            raise BackupVerificationError("The backup artifact header is invalid.")
        header_length = _read_u32(handle, label="artifact header")
        if header_length < 2 or header_length > ARTIFACT_HEADER_LIMIT:
            raise BackupVerificationError("The backup artifact header is invalid.")
        header_bytes = handle.read(header_length)
        if len(header_bytes) != header_length:
            raise BackupVerificationError("The backup artifact header is truncated.")
        try:
            header = json.loads(header_bytes.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise BackupVerificationError(
                "The backup artifact header is not valid JSON."
            ) from exc
        if not isinstance(header, dict):
            raise BackupVerificationError("The backup artifact header is invalid.")
        if header.get("cipher") != BACKUP_CIPHER:
            raise BackupVerificationError("The backup artifact cipher is unsupported.")
        if header.get("format_version") != BACKUP_FORMAT_VERSION:
            raise BackupVerificationError(
                "The backup artifact format version is unsupported."
            )
        if not isinstance(header.get("backup_id"), str):
            raise BackupVerificationError("The backup artifact backup ID is invalid.")
        try:
            chunk_size = int(header.get("chunk_size"))
            key_version = int(header.get("key_version"))
            nonce_prefix = base64.b64decode(
                str(header.get("nonce_prefix") or ""), validate=True
            )
        except (TypeError, ValueError, binascii.Error) as exc:
            raise BackupVerificationError(
                "The backup artifact encryption metadata is invalid."
            ) from exc
        if chunk_size < 64 * 1024 or chunk_size > 16 * 1024 * 1024:
            raise BackupVerificationError("The backup artifact chunk size is invalid.")
        if key_version < 1 or len(nonce_prefix) != NONCE_PREFIX_BYTES:
            raise BackupVerificationError(
                "The backup artifact encryption metadata is invalid."
            )
        offset = len(ARTIFACT_MAGIC) + 4 + len(header_bytes)
        return header, _header_hash(header_bytes), offset


def decrypt_artifact(
    artifact_path: Path,
    manifest: BackupManifest,
    *,
    destination_path: Path | None = None,
) -> tuple[str, int]:
    """Authenticate and decrypt an artifact; return plaintext hash/size.

    ``destination_path=None`` performs a full authentication pass without
    retaining plaintext. A destination is created exclusively and is removed on
    failure.
    """
    manifest.validate()
    key = _keyring_for_version(manifest.encryption_key_version)
    header, header_digest, offset = read_artifact_header(artifact_path)
    if header.get("backup_id") != manifest.backup_id:
        raise BackupVerificationError(
            "The backup artifact does not match the manifest backup ID."
        )
    if int(header.get("key_version")) != manifest.encryption_key_version:
        raise BackupVerificationError(
            "The backup artifact key version does not match the manifest."
        )
    if int(header.get("chunk_size")) != manifest.chunk_size:
        raise BackupVerificationError(
            "The backup artifact chunk size does not match the manifest."
        )
    nonce_prefix = base64.b64decode(header["nonce_prefix"], validate=True)
    cipher = AESGCM(key)
    hasher = hashlib.sha256()
    total = 0
    destination_handle = None
    if destination_path is not None:
        descriptor = os.open(
            str(destination_path),
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        destination_handle = os.fdopen(descriptor, "wb")
    try:
        with Path(artifact_path).open("rb") as handle:
            handle.seek(offset)
            for index in range(manifest.chunk_count):
                final = index == manifest.chunk_count - 1
                length = _read_u32(handle, label="chunk")
                if length < TAG_BYTES:
                    raise BackupVerificationError("The backup artifact is truncated.")
                if final and length > manifest.chunk_size + TAG_BYTES:
                    raise BackupVerificationError(
                        "The backup artifact final chunk length is invalid."
                    )
                if not final and length > manifest.chunk_size + TAG_BYTES:
                    raise BackupVerificationError(
                        "The backup artifact chunk length is invalid."
                    )
                ciphertext = handle.read(length)
                if len(ciphertext) != length:
                    raise BackupVerificationError(
                        "The backup artifact is truncated."
                    )
                nonce = nonce_prefix + struct.pack(">I", index)
                try:
                    plaintext = cipher.decrypt(
                        nonce,
                        ciphertext,
                        _chunk_aad(header_digest, index, final),
                    )
                except InvalidTag as exc:
                    raise BackupVerificationError(
                        "The backup artifact failed authentication."
                    ) from exc
                if final:
                    if len(plaintext) > manifest.chunk_size:
                        raise BackupVerificationError(
                            "The backup artifact final chunk is invalid."
                        )
                elif len(plaintext) != manifest.chunk_size:
                    raise BackupVerificationError(
                        "The backup artifact chunk size is invalid."
                    )
                total += len(plaintext)
                hasher.update(plaintext)
                if destination_handle is not None:
                    destination_handle.write(plaintext)
            if handle.read(1) != b"":
                raise BackupVerificationError(
                    "The backup artifact contains unexpected trailing data."
                )
        if total != manifest.plaintext_size:
            raise BackupVerificationError(
                "The backup plaintext size does not match the manifest."
            )
        digest = hasher.hexdigest()
        if digest != manifest.plaintext_sha256:
            raise BackupVerificationError(
                "The backup plaintext checksum does not match the manifest."
            )
        if destination_handle is not None:
            destination_handle.flush()
            os.fsync(destination_handle.fileno())
    except Exception:
        if destination_handle is not None:
            destination_handle.close()
            destination_handle = None
        if destination_path is not None:
            try:
                os.unlink(destination_path)
            except OSError:
                pass
        raise
    finally:
        if destination_handle is not None:
            destination_handle.close()
    return digest, total


def write_encrypted_manifest(
    manifest: BackupManifest,
    destination_path: Path,
) -> None:
    manifest.validate()
    key = _keyring_for_version(manifest.encryption_key_version)
    payload = _canonical_json(manifest.to_dict())
    nonce = os.urandom(MANIFEST_NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(
        nonce,
        payload,
        _manifest_aad(manifest.encryption_key_version, manifest.checksum),
    )
    artifact_sha_bytes = bytes.fromhex(manifest.checksum)
    descriptor = os.open(
        str(destination_path),
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(MANIFEST_MAGIC)
            _write_u32(handle, manifest.encryption_key_version)
            handle.write(artifact_sha_bytes)
            handle.write(nonce)
            handle.write(ciphertext)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        try:
            os.unlink(destination_path)
        except OSError:
            pass
        raise BackupEncryptionError(
            "Unable to write the encrypted backup manifest; check free disk space."
        ) from exc
    except Exception:
        try:
            os.unlink(destination_path)
        except OSError:
            pass
        raise


def read_encrypted_manifest_bytes(data: bytes) -> BackupManifest:
    if len(data) > MANIFEST_LIMIT:
        raise BackupVerificationError("The backup manifest is too large.")
    header_size = len(MANIFEST_MAGIC) + 4 + 32 + MANIFEST_NONCE_BYTES
    if len(data) < header_size + TAG_BYTES:
        raise BackupVerificationError("The backup manifest is truncated.")
    if not data.startswith(MANIFEST_MAGIC):
        raise BackupVerificationError("The backup manifest header is invalid.")
    offset = len(MANIFEST_MAGIC)
    key_version = struct.unpack(">I", data[offset : offset + 4])[0]
    offset += 4
    artifact_sha_bytes = data[offset : offset + 32]
    offset += 32
    nonce = data[offset : offset + MANIFEST_NONCE_BYTES]
    offset += MANIFEST_NONCE_BYTES
    ciphertext = data[offset:]
    key = _keyring_for_version(key_version)
    try:
        plaintext = AESGCM(key).decrypt(
            nonce,
            ciphertext,
            _manifest_aad(key_version, artifact_sha_bytes.hex()),
        )
    except InvalidTag as exc:
        raise BackupVerificationError(
            "The backup manifest failed authentication."
        ) from exc
    try:
        payload = json.loads(plaintext.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise BackupVerificationError("The backup manifest is not valid JSON.") from exc
    manifest = BackupManifest.from_dict(payload)
    if manifest.encryption_key_version != key_version:
        raise BackupVerificationError(
            "The backup manifest key version is inconsistent."
        )
    if manifest.checksum != artifact_sha_bytes.hex():
        raise BackupVerificationError(
            "The backup manifest checksum is inconsistent."
        )
    return manifest


def read_encrypted_manifest(path: Path) -> BackupManifest:
    return read_encrypted_manifest_bytes(Path(path).read_bytes())


def manifest_key_version(path: Path) -> int | None:
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if len(data) < len(MANIFEST_MAGIC) + 4 or not data.startswith(MANIFEST_MAGIC):
        return None
    return struct.unpack(">I", data[len(MANIFEST_MAGIC) : len(MANIFEST_MAGIC) + 4])[0]
