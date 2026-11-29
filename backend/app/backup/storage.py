"""Provider-neutral backup storage adapters.

``filesystem`` is local-only and is not a disaster-recovery destination by
itself. ``s3`` targets any S3-compatible object store using path-style requests
and SigV4, without a vendor SDK. No provider account is provisioned here.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Dict, Optional

from backend.app.backup.crypto import sha256_file
from backend.app.backup.errors import (
    BackupConfigurationError,
    BackupStorageConflict,
    BackupStorageError,
    BackupStorageNotFound,
    BackupValidationError,
)
from backend.app.config import settings


EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OBJECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def validate_storage_key(key: str) -> str:
    if not key or len(key) > 512 or "\x00" in key or "\\" in key:
        raise BackupValidationError("The backup storage key is invalid.")
    path = PurePosixPath(key)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise BackupValidationError("The backup storage key is invalid.")
    if any(ord(char) < 32 for char in key):
        raise BackupValidationError("The backup storage key is invalid.")
    return path.as_posix()


@dataclass(frozen=True)
class StorageObject:
    key: str
    size: int
    metadata: Dict[str, str]


class BackupStorage:
    name = "abstract"
    is_off_host = False

    def put_file(
        self,
        key: str,
        source: Path,
        *,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        raise NotImplementedError

    def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        raise NotImplementedError

    def get_file(self, key: str, destination: Path) -> None:
        raise NotImplementedError

    def read_bytes(self, key: str, *, limit: int = 1024 * 1024) -> bytes:
        raise NotImplementedError

    def stat(self, key: str) -> StorageObject:
        raise NotImplementedError

    def list_keys(self, prefix: str = "") -> list[str]:
        raise NotImplementedError

    def delete(self, key: str) -> bool:
        raise NotImplementedError

    def verify(self, key: str, *, size: int, sha256: str) -> None:
        raise NotImplementedError


class LocalBackupStorage(BackupStorage):
    name = "filesystem"
    is_off_host = False

    def __init__(self, base_path: str | Path):
        self.base_path = Path(base_path).expanduser().resolve()
        self.base_path.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.base_path, 0o700)
        except OSError:
            pass

    def _path(self, key: str) -> Path:
        relative = validate_storage_key(key)
        candidate = (self.base_path / relative).resolve()
        try:
            candidate.relative_to(self.base_path)
        except ValueError as exc:
            raise BackupValidationError("The backup storage key escapes the root.") from exc
        return candidate

    def put_file(
        self,
        key: str,
        source: Path,
        *,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        destination = self._path(key)
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            descriptor = os.open(
                str(destination),
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError as exc:
            raise BackupStorageConflict(
                f"Backup object already exists: {key}"
            ) from exc
        try:
            with os.fdopen(descriptor, "wb") as output:
                with Path(source).open("rb") as input_handle:
                    shutil.copyfileobj(input_handle, output, length=1024 * 1024)
                output.flush()
                os.fsync(output.fileno())
            os.chmod(destination, 0o600)
        except OSError as exc:
            try:
                destination.unlink()
            except OSError:
                pass
            raise BackupStorageError(
                "Unable to write the backup object; check free disk space and "
                "destination permissions."
            ) from exc
        except Exception:
            try:
                destination.unlink()
            except OSError:
                pass
            raise

    def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        destination = self._path(key)
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            descriptor = os.open(
                str(destination),
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError as exc:
            raise BackupStorageConflict(
                f"Backup object already exists: {key}"
            ) from exc
        try:
            with os.fdopen(descriptor, "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
        except OSError as exc:
            try:
                destination.unlink()
            except OSError:
                pass
            raise BackupStorageError(
                "Unable to write the backup manifest; check free disk space and "
                "destination permissions."
            ) from exc
        except Exception:
            try:
                destination.unlink()
            except OSError:
                pass
            raise

    def get_file(self, key: str, destination: Path) -> None:
        source = self._path(key)
        try:
            with source.open("rb") as input_handle:
                with Path(destination).open("wb") as output:
                    shutil.copyfileobj(input_handle, output, length=1024 * 1024)
        except FileNotFoundError as exc:
            raise BackupStorageNotFound(f"Backup object not found: {key}") from exc
        except OSError as exc:
            raise BackupStorageError(f"Unable to read backup object: {key}") from exc

    def read_bytes(self, key: str, *, limit: int = 1024 * 1024) -> bytes:
        path = self._path(key)
        try:
            size = path.stat().st_size
            if size > limit:
                raise BackupStorageError("The backup object is larger than expected.")
            return path.read_bytes()
        except BackupStorageError:
            raise
        except FileNotFoundError as exc:
            raise BackupStorageNotFound(f"Backup object not found: {key}") from exc
        except OSError as exc:
            raise BackupStorageError(f"Unable to read backup object: {key}") from exc

    def stat(self, key: str) -> StorageObject:
        path = self._path(key)
        try:
            size = path.stat().st_size
        except FileNotFoundError as exc:
            raise BackupStorageNotFound(f"Backup object not found: {key}") from exc
        return StorageObject(key=key, size=size, metadata={})

    def list_keys(self, prefix: str = "") -> list[str]:
        if prefix:
            validate_storage_key(prefix.rstrip("/"))
        root = self.base_path
        if not root.exists():
            return []
        keys = []
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(self.base_path).as_posix()
            if prefix and not relative.startswith(prefix):
                continue
            keys.append(relative)
        return sorted(keys)

    def delete(self, key: str) -> bool:
        path = self._path(key)
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise BackupStorageError(f"Unable to delete backup object: {key}") from exc

    def verify(self, key: str, *, size: int, sha256: str) -> None:
        path = self._path(key)
        try:
            actual_size = path.stat().st_size
        except FileNotFoundError as exc:
            raise BackupStorageNotFound(f"Backup object not found: {key}") from exc
        if actual_size != size:
            raise BackupStorageError("The stored backup artifact size is incorrect.")
        if sha256_file(path) != sha256:
            raise BackupStorageError("The stored backup artifact checksum is incorrect.")


class S3CompatibleStorage(BackupStorage):
    """Path-style S3-compatible object storage using stdlib SigV4."""

    name = "s3"
    is_off_host = True

    def __init__(
        self,
        *,
        endpoint_url: str,
        bucket: str,
        prefix: str,
        region: str,
        access_key: str,
        secret_key: str,
        session_token: str = "",
        timeout_seconds: int = 60,
    ):
        if not endpoint_url or not bucket or not access_key or not secret_key:
            raise BackupConfigurationError(
                "S3 backup storage is missing required configuration."
            )
        parsed = urllib.parse.urlsplit(endpoint_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise BackupConfigurationError("BACKUP_S3_ENDPOINT_URL is invalid.")
        self.endpoint = endpoint_url.rstrip("/")
        self.bucket = bucket.strip("/")
        self.prefix = prefix.strip("/")
        if not self.bucket or "/" in self.bucket:
            raise BackupConfigurationError("BACKUP_S3_BUCKET is invalid.")
        if self.prefix:
            validate_storage_key(self.prefix)
        self.region = region or "us-east-1"
        self.access_key = access_key
        self.secret_key = secret_key
        self.session_token = session_token
        self.timeout_seconds = max(1, int(timeout_seconds))

    def _full_key(self, key: str) -> str:
        relative = validate_storage_key(key)
        return f"{self.prefix}/{relative}" if self.prefix else relative

    def _relative_key(self, full_key: str) -> str:
        if self.prefix and full_key.startswith(self.prefix + "/"):
            return full_key[len(self.prefix) + 1 :]
        return full_key

    def _url(self, key: str | None = None, query: Optional[dict] = None) -> str:
        parts = [self.endpoint, urllib.parse.quote(self.bucket, safe="")]
        if key:
            quoted = "/".join(
                urllib.parse.quote(segment, safe="")
                for segment in self._full_key(key).split("/")
            )
            parts.append(quoted)
        url = "/".join(part.rstrip("/") for part in parts if part)
        if query:
            encoded = urllib.parse.urlencode(
                sorted(query.items()),
                quote_via=urllib.parse.quote,
                safe="-_.~",
            )
            url = f"{url}?{encoded}"
        return url

    @staticmethod
    def _canonical_query(query: str) -> str:
        pairs = urllib.parse.parse_qsl(query, keep_blank_values=True)
        encoded = [
            (
                urllib.parse.quote(name, safe="-_.~"),
                urllib.parse.quote(value, safe="-_.~"),
            )
            for name, value in pairs
        ]
        encoded.sort()
        return "&".join(f"{name}={value}" for name, value in encoded)

    def _signed_headers(
        self,
        method: str,
        url: str,
        headers: Dict[str, str],
        payload_hash: str,
    ) -> Dict[str, str]:
        now = datetime.datetime.now(datetime.timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        parsed = urllib.parse.urlsplit(url)
        headers = dict(headers)
        headers["Host"] = parsed.netloc
        headers["x-amz-date"] = amz_date
        headers["x-amz-content-sha256"] = payload_hash
        if self.session_token:
            headers["x-amz-security-token"] = self.session_token
        signable_names = sorted(
            name.lower()
            for name in headers
            if name.lower() == "host"
            or name.lower() == "content-type"
            or name.lower() == "if-none-match"
            or name.lower().startswith("x-amz-")
        )
        canonical_headers = "".join(
            f"{name}:{' '.join(str(headers[next(key for key in headers if key.lower() == name)]).strip().split())}\n"
            for name in signable_names
        )
        signed_headers = ";".join(signable_names)
        canonical_request = "\n".join(
            [
                method,
                parsed.path or "/",
                self._canonical_query(parsed.query),
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )

        def _sign(key: bytes, message: str) -> bytes:
            return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()

        signing_key = _sign(
            _sign(
                _sign(
                    _sign(
                        ("AWS4" + self.secret_key).encode("utf-8"),
                        date_stamp,
                    ),
                    self.region,
                ),
                "s3",
            ),
            "aws4_request",
        )
        signature = hmac.new(
            signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        headers["Authorization"] = (
            "AWS4-HMAC-SHA256 "
            f"Credential={self.access_key}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return headers

    def _open(
        self,
        method: str,
        key: str | None = None,
        *,
        query: Optional[dict] = None,
        data: BinaryIO | bytes | None = None,
        headers: Optional[Dict[str, str]] = None,
        payload_hash: str = EMPTY_SHA256,
    ):
        url = self._url(key, query)
        base_headers = dict(headers or {})
        signed = self._signed_headers(method, url, base_headers, payload_hash)
        request = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers=signed,
        )
        try:
            return _OBJECT_OPENER.open(request, timeout=self.timeout_seconds)
        except urllib.error.HTTPError as exc:
            code = exc.code
            error_code = ""
            try:
                body = exc.read(2048).decode("utf-8", errors="ignore")
                start = body.find("<Code>")
                end = body.find("</Code>")
                if start >= 0 and end > start:
                    error_code = body[start + 6 : end][:80]
            except Exception:
                pass
            if code == 404:
                raise BackupStorageNotFound("The backup object was not found.") from exc
            if code in {409, 412}:
                raise BackupStorageConflict(
                    "The backup object already exists or conflicted."
                ) from exc
            suffix = f" ({error_code})" if error_code else ""
            raise BackupStorageError(
                f"Backup object storage rejected the request with HTTP {code}{suffix}."
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise BackupStorageError(
                "The backup object storage endpoint is unavailable."
            ) from exc

    def put_file(
        self,
        key: str,
        source: Path,
        *,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        source = Path(source)
        size = source.stat().st_size
        sha256 = sha256_file(source)
        headers = {
            "Content-Type": "application/octet-stream",
            "Content-Length": str(size),
            "If-None-Match": "*",
            "x-amz-meta-bdcb-sha256": sha256,
        }
        for meta_key, meta_value in (metadata or {}).items():
            safe_key = str(meta_key).lower().replace("_", "-")
            if not safe_key.replace("-", "").isalnum():
                continue
            headers[f"x-amz-meta-{safe_key}"] = str(meta_value)[:256]
        with source.open("rb") as handle:
            response = self._open(
                "PUT",
                key,
                data=handle,
                headers=headers,
                payload_hash=sha256,
            )
            response.read()
            response.close()

    def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        sha256 = hashlib.sha256(data).hexdigest()
        headers = {
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(data)),
            "If-None-Match": "*",
            "x-amz-meta-bdcb-sha256": sha256,
        }
        for meta_key, meta_value in (metadata or {}).items():
            safe_key = str(meta_key).lower().replace("_", "-")
            if not safe_key.replace("-", "").isalnum():
                continue
            headers[f"x-amz-meta-{safe_key}"] = str(meta_value)[:256]
        response = self._open(
            "PUT",
            key,
            data=data,
            headers=headers,
            payload_hash=sha256,
        )
        response.read()
        response.close()

    def get_file(self, key: str, destination: Path) -> None:
        response = self._open("GET", key)
        try:
            with Path(destination).open("wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
        finally:
            response.close()

    def read_bytes(self, key: str, *, limit: int = 1024 * 1024) -> bytes:
        response = self._open("GET", key)
        try:
            data = response.read(limit + 1)
        finally:
            response.close()
        if len(data) > limit:
            raise BackupStorageError("The backup object is larger than expected.")
        return data

    def stat(self, key: str) -> StorageObject:
        response = self._open("HEAD", key)
        try:
            size = int(response.headers.get("Content-Length", "0"))
            metadata = {
                "sha256": response.headers.get("x-amz-meta-bdcb-sha256", ""),
            }
        finally:
            response.close()
        return StorageObject(key=key, size=size, metadata=metadata)

    def list_keys(self, prefix: str = "") -> list[str]:
        keys: list[str] = []
        continuation: Optional[str] = None
        while True:
            query = {
                "list-type": "2",
                "prefix": self._full_key(prefix) if prefix else (self.prefix + "/" if self.prefix else ""),
            }
            if continuation:
                query["continuation-token"] = continuation
            response = self._open("GET", query=query)
            try:
                payload = response.read(16 * 1024 * 1024)
            finally:
                response.close()
            try:
                root = ET.fromstring(payload)
            except ET.ParseError as exc:
                raise BackupStorageError(
                    "The backup object storage list response was invalid."
                ) from exc
            namespace = ""
            if root.tag.startswith("{"):
                namespace = root.tag[1:].split("}", 1)[0]
            prefix_tag = f"{{{namespace}}}" if namespace else ""
            for item in root.findall(f"{prefix_tag}Contents"):
                key_node = item.find(f"{prefix_tag}Key")
                if key_node is not None and key_node.text:
                    keys.append(self._relative_key(urllib.parse.unquote(key_node.text)))
            truncated = root.find(f"{prefix_tag}IsTruncated")
            token = root.find(f"{prefix_tag}NextContinuationToken")
            if (
                truncated is None
                or (truncated.text or "").lower() != "true"
                or token is None
                or not token.text
            ):
                break
            continuation = token.text
        return sorted(keys)

    def delete(self, key: str) -> bool:
        try:
            response = self._open("DELETE", key)
        except BackupStorageNotFound:
            return False
        response.read()
        response.close()
        return True

    def verify(self, key: str, *, size: int, sha256: str) -> None:
        response = self._open("GET", key)
        hasher = hashlib.sha256()
        actual_size = 0
        try:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
                actual_size += len(chunk)
        finally:
            response.close()
        if actual_size != size:
            raise BackupStorageError("The stored backup artifact size is incorrect.")
        if hasher.hexdigest() != sha256:
            raise BackupStorageError("The stored backup artifact checksum is incorrect.")


def build_backup_storage() -> BackupStorage:
    if settings.BACKUP_STORAGE_BACKEND == "filesystem":
        return LocalBackupStorage(settings.BACKUP_LOCAL_PATH)
    if settings.BACKUP_STORAGE_BACKEND == "s3":
        return S3CompatibleStorage(
            endpoint_url=settings.BACKUP_S3_ENDPOINT_URL,
            bucket=settings.BACKUP_S3_BUCKET,
            prefix=settings.BACKUP_S3_PREFIX,
            region=settings.BACKUP_S3_REGION,
            access_key=settings.BACKUP_S3_ACCESS_KEY_ID,
            secret_key=settings.BACKUP_S3_SECRET_ACCESS_KEY,
            session_token=settings.BACKUP_S3_SESSION_TOKEN,
            timeout_seconds=settings.BACKUP_S3_TIMEOUT_SECONDS,
        )
    raise BackupConfigurationError("Unsupported backup storage backend.")


def storage_description(storage: BackupStorage) -> str:
    if storage.is_off_host:
        return (
            "S3-compatible object storage (configured remote-capable destination; "
            "off-host independence is not verified by this command)"
        )
    return "local filesystem (not independently off-host)"
