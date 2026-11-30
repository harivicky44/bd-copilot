"""Phase 5F backup, encryption, storage, CLI and SQLite restore tests."""

from __future__ import annotations

import base64
import datetime
import http.server
import json
import os
import re
import secrets
import socket
import sqlite3
import threading
import urllib.parse
from pathlib import Path

import pytest

from backend.app.backup.crypto import (
    sha256_file,
    write_encrypted_manifest,
)
from backend.app.backup.errors import (
    BackupConfigurationError,
    BackupLockError,
    BackupRestoreError,
    BackupStorageConflict,
    BackupStorageError,
    BackupValidationError,
    BackupVerificationError,
)
from backend.app.backup.lock import backup_lock, backup_work_dir
from backend.app.backup.service import BackupService
from backend.app.backup.snapshots import LEGACY_ORIGINAL_DATABASE
from backend.app.backup.storage import (
    LocalBackupStorage,
    S3CompatibleStorage,
    build_backup_storage,
)
from backend.app.database import ALEMBIC_HEAD
from backend.app.config import settings
from backend.app.cli import build_parser, main


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SECRET_MARKER = "CRM-CONTENT-MUST-NOT-LEAK-5F"
PASSWORD_MARKER = "PASSWORD-MUST-NOT-LEAK-5F"


def _key(version: int = 1) -> str:
    return f"{version}:{base64.b64encode(secrets.token_bytes(32)).decode('ascii')}"


def _configure(monkeypatch, tmp_path: Path, *, chunk_size: int = 1024 * 1024) -> None:
    monkeypatch.setattr(settings, "BACKUP_STORAGE_BACKEND", "filesystem")
    monkeypatch.setattr(settings, "BACKUP_LOCAL_PATH", str(tmp_path / "backups"))
    monkeypatch.setattr(settings, "BACKUP_WORK_DIR", str(tmp_path / "backup_work"))
    monkeypatch.setattr(settings, "BACKUP_CHUNK_SIZE_BYTES", chunk_size)
    monkeypatch.setattr(settings, "BACKUP_ENCRYPTION_KEYS", _key())
    monkeypatch.setattr(settings, "BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION", 1)
    monkeypatch.setattr(settings, "BACKUP_RETENTION_DAYS", 0)
    monkeypatch.setattr(settings, "BACKUP_RETENTION_MIN_COUNT", 2)
    monkeypatch.setattr(settings, "BACKUP_PG_DUMP_PATH", "")
    monkeypatch.setattr(settings, "BACKUP_PG_RESTORE_PATH", "")


def _make_sqlite_source(path: Path, *, wal: bool = True, extra_bytes: int = 0):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    if wal:
        connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.executescript(
        """
        CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
        INSERT INTO alembic_version VALUES ('0019');
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL
        );
        CREATE TABLE workspaces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            owner_user_id INTEGER REFERENCES users(id)
        );
        CREATE TABLE workspace_memberships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id INTEGER REFERENCES workspaces(id),
            user_id INTEGER REFERENCES users(id),
            role TEXT NOT NULL
        );
        CREATE TABLE companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id INTEGER REFERENCES workspaces(id),
            company_name TEXT NOT NULL,
            notes TEXT
        );
        CREATE TABLE leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER REFERENCES companies(id),
            full_name TEXT NOT NULL
        );
        CREATE TABLE opportunities (id INTEGER PRIMARY KEY AUTOINCREMENT, company_id INTEGER REFERENCES companies(id));
        CREATE TABLE activities (id INTEGER PRIMARY KEY AUTOINCREMENT, company_id INTEGER REFERENCES companies(id));
        CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, company_id INTEGER REFERENCES companies(id));
        CREATE TABLE audit_events (id INTEGER PRIMARY KEY AUTOINCREMENT);
        CREATE TABLE platform_security_events (id INTEGER PRIMARY KEY AUTOINCREMENT);
        CREATE TABLE email_outbox (id INTEGER PRIMARY KEY AUTOINCREMENT);
        """
    )
    connection.execute(
        "INSERT INTO users (email, name) VALUES ('backup@example.test', 'Backup User')"
    )
    connection.execute(
        "INSERT INTO workspaces (name, owner_user_id) VALUES ('Backup Workspace', 1)"
    )
    connection.execute(
        "INSERT INTO workspace_memberships (workspace_id, user_id, role) VALUES (1, 1, 'Owner')"
    )
    notes = SECRET_MARKER
    if extra_bytes:
        notes += ":" + base64.b64encode(os.urandom(extra_bytes)).decode("ascii")
    connection.execute(
        "INSERT INTO companies (workspace_id, company_name, notes) VALUES (1, 'Backup Co', ?)",
        (notes,),
    )
    connection.execute(
        "INSERT INTO leads (company_id, full_name) VALUES (1, 'Recoverable Lead')"
    )
    connection.commit()
    return connection


def _url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def _artifact_files(tmp_path: Path) -> list[Path]:
    root = tmp_path / "backups"
    return sorted(root.glob("*.bdcb"))


def _manifest_files(tmp_path: Path) -> list[Path]:
    root = tmp_path / "backups"
    return sorted(root.glob("*.manifest.bdc"))


def test_sqlite_wal_backup_encrypts_verifies_and_restores_unchanged_source(
    monkeypatch, tmp_path
):
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    live = _make_sqlite_source(source)
    try:
        live.execute(
            "INSERT INTO companies (workspace_id, company_name, notes) VALUES (1, 'WAL Co', 'wal-only-row')"
        )
        live.commit()
        main_before = sha256_file(source)
        wal_path = Path(str(source) + "-wal")
        wal_before = sha256_file(wal_path) if wal_path.exists() else ""

        service = BackupService()
        manifest = service.create(database_url=_url(source), label="wal test")

        assert manifest.database_dialect == "sqlite"
        assert manifest.alembic_head == ALEMBIC_HEAD
        assert manifest.encryption_key_version == 1
        assert manifest.status == "complete"
        assert manifest.plaintext_size > 0
        assert manifest.encrypted_size > manifest.plaintext_size
        assert manifest.checksum == sha256_file(_artifact_files(tmp_path)[0])
        artifact_bytes = _artifact_files(tmp_path)[0].read_bytes()
        assert SECRET_MARKER.encode() not in artifact_bytes
        assert b"wal-only-row" not in artifact_bytes
        assert SECRET_MARKER.encode() not in _manifest_files(tmp_path)[0].read_bytes()

        report = service.verify(manifest.backup_id)
        assert report["status"] == "verified"
        assert report["checks"]["artifact_authentication"] == "ok"
        assert report["checks"]["plaintext_checksum"] == "ok"

        target = tmp_path / "restored.db"
        restored = service.restore(
            manifest.backup_id,
            target=str(target),
            confirm_target=target.name,
        )
        assert restored["status"] == "restored"
        restored_connection = sqlite3.connect(target)
        try:
            marker = restored_connection.execute(
                "SELECT notes FROM companies WHERE company_name='WAL Co'"
            ).fetchone()
            assert marker == ("wal-only-row",)
            assert restored_connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            restored_connection.close()

        assert sha256_file(source) == main_before
        if wal_before:
            assert sha256_file(wal_path) == wal_before
        assert not list(backup_work_dir().glob("bdcb-*"))
        service.verify(manifest.backup_id)
        assert not list(backup_work_dir().glob("bdcb-*"))
    finally:
        live.close()


def test_sqlite_large_database_is_chunked(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path, chunk_size=64 * 1024)
    source = tmp_path / "large.db"
    connection = _make_sqlite_source(source, extra_bytes=350_000)
    connection.close()
    service = BackupService()
    manifest = service.create(database_url=_url(source))
    assert manifest.chunk_size == 64 * 1024
    assert manifest.chunk_count >= 6
    assert manifest.plaintext_size > 300_000
    service.verify(manifest.backup_id)
    target = tmp_path / "large-restored.db"
    service.restore(manifest.backup_id, target=str(target), confirm_target=target.name)
    restored = sqlite3.connect(target)
    try:
        notes = restored.execute("SELECT notes FROM companies").fetchone()[0]
        assert notes.startswith(SECRET_MARKER)
        assert len(notes) > 300_000
    finally:
        restored.close()


def test_tampering_wrong_key_missing_key_and_rotation(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    service = BackupService()
    old_key = settings.BACKUP_ENCRYPTION_KEYS
    first = service.create(database_url=_url(source))
    assert first.encryption_key_version == 1

    artifact = _artifact_files(tmp_path)[0]
    original = artifact.read_bytes()
    artifact.write_bytes(original[:120] + bytes([original[120] ^ 0xFF]) + original[121:])
    with pytest.raises(BackupVerificationError):
        service.verify(first.backup_id)
    artifact.write_bytes(original)

    old_manifest = _manifest_files(tmp_path)[0].read_bytes()
    _manifest_files(tmp_path)[0].write_bytes(
        old_manifest[:-1] + bytes([old_manifest[-1] ^ 0xFF])
    )
    with pytest.raises(BackupVerificationError):
        service.verify(first.backup_id)
    _manifest_files(tmp_path)[0].write_bytes(old_manifest)

    monkeypatch.setattr(settings, "BACKUP_ENCRYPTION_KEYS", _key())
    monkeypatch.setattr(settings, "BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION", 1)
    with pytest.raises(BackupVerificationError):
        service.verify(first.backup_id)

    monkeypatch.setattr(
        settings,
        "BACKUP_ENCRYPTION_KEYS",
        old_key + "," + _key(2),
    )
    monkeypatch.setattr(settings, "BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION", 2)
    assert service.verify(first.backup_id)["status"] == "verified"
    second = service.create(database_url=_url(source), backup_id="rotated-key-test")
    assert second.encryption_key_version == 2
    assert service.verify(second.backup_id)["status"] == "verified"

    monkeypatch.setattr(settings, "BACKUP_ENCRYPTION_KEYS", "")
    with pytest.raises(BackupConfigurationError):
        service.verify(first.backup_id)


def test_sqlite_restore_verification_drill(monkeypatch, tmp_path, capsys):
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    monkeypatch.setattr(settings, "DATABASE_URL", _url(source))
    service = BackupService()
    manifest = service.create()

    report = service.restore_verify(manifest.backup_id)
    assert report["status"] == "restore_verified"
    assert report["checks"]["integrity_check"] == "ok"
    assert report["checks"]["foreign_key_check"] == "ok"
    assert "backup_encryption_keys" in report["encryption_dependencies"]

    assert main(["backup", "restore-verify", "--backup-id", manifest.backup_id]) == 0
    output = capsys.readouterr().out
    assert "Restore verification passed" in output
    assert "disposable SQLite" in output


def test_manifest_has_no_secrets_or_crm_content_and_logs_are_safe(
    monkeypatch, tmp_path, caplog, capsys
):
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    monkeypatch.setattr(settings, "DATABASE_URL", _url(source))
    backup_key = settings.BACKUP_ENCRYPTION_KEYS.split(":", 1)[1]
    result = main(["backup", "create", "--label", "safe-metadata"])
    assert result == 0
    stdout, stderr = capsys.readouterr()
    assert SECRET_MARKER not in stdout + stderr
    assert PASSWORD_MARKER not in stdout + stderr
    assert backup_key not in stdout + stderr
    manifest = service_manifest(tmp_path)
    payload = json.dumps(manifest.to_dict())
    assert SECRET_MARKER not in payload
    assert PASSWORD_MARKER not in payload
    assert backup_key not in payload
    assert "backup@example.test" not in payload
    captured = caplog.text
    assert SECRET_MARKER not in captured
    assert PASSWORD_MARKER not in captured
    assert backup_key not in captured


def service_manifest(tmp_path: Path):
    from backend.app.backup.service import BackupService

    manifests, errors = BackupService().list_backups()
    assert not errors
    assert len(manifests) == 1
    return manifests[0]


def test_cli_create_list_verify_restore_and_existing_target_protection(
    monkeypatch, tmp_path, capsys
):
    if not LEGACY_ORIGINAL_DATABASE.exists():
        pytest.skip("original protected database is not present in this sanitized checkout")
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    monkeypatch.setattr(settings, "DATABASE_URL", _url(source))

    assert main(["backup", "status"]) == 0
    created_text = capsys.readouterr().out
    assert "remote_capable_storage: no" in created_text

    assert main(["backup", "create", "--label", "cli-test"]) == 0
    create_output = capsys.readouterr().out
    match = re.search(r"Backup created and verified: (\S+)", create_output)
    assert match
    backup_id = match.group(1)

    assert main(["backup", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["remote_capable_storage"] is False
    assert listed["off_host_verified"] is False
    assert len(listed["backups"]) == 1
    assert listed["backups"][0]["backup_id"] == backup_id

    assert main(["backup", "verify", "--backup-id", backup_id]) == 0
    assert "WARNING" in capsys.readouterr().out

    target = tmp_path / "cli-restored.db"
    assert (
        main(
            [
                "backup",
                "restore",
                "--backup-id",
                backup_id,
                "--target",
                str(target),
                "--confirm-target",
                "wrong.db",
            ]
        )
        == 2
    )
    assert not target.exists()
    assert (
        main(
            [
                "backup",
                "restore",
                "--backup-id",
                backup_id,
                "--target",
                str(target),
                "--confirm-target",
                target.name,
            ]
        )
        == 0
    )
    assert target.exists()

    target_hash = sha256_file(target)
    assert (
        main(
            [
                "backup",
                "restore",
                "--backup-id",
                backup_id,
                "--target",
                str(target),
                "--confirm-target",
                target.name,
            ]
        )
        == 3
    )
    assert sha256_file(target) == target_hash

    original_hash = sha256_file(LEGACY_ORIGINAL_DATABASE)
    assert (
        main(
            [
                "backup",
                "restore",
                "--backup-id",
                backup_id,
                "--target",
                str(LEGACY_ORIGINAL_DATABASE),
                "--confirm-target",
                LEGACY_ORIGINAL_DATABASE.name,
            ]
        )
        == 2
    )
    assert sha256_file(LEGACY_ORIGINAL_DATABASE) == original_hash


def test_missing_key_and_missing_backup_have_safe_exit_codes(
    monkeypatch, tmp_path, capsys
):
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    monkeypatch.setattr(settings, "DATABASE_URL", _url(source))
    monkeypatch.setattr(settings, "BACKUP_ENCRYPTION_KEYS", "")
    assert main(["backup", "create"]) == 2
    assert "BACKUP_ENCRYPTION_KEYS" in capsys.readouterr().err

    _configure(monkeypatch, tmp_path)
    assert main(["backup", "verify", "--backup-id", "missing-backup"]) == 4


def test_overlapping_lock_storage_failure_and_interrupted_job(
    monkeypatch, tmp_path
):
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    source_url = _url(source)

    with backup_lock(source_url):
        with pytest.raises(BackupLockError):
            BackupService().create(database_url=source_url)
    assert not _artifact_files(tmp_path)
    assert not _manifest_files(tmp_path)
    assert not list(backup_work_dir().glob("bdcb-*"))

    failing = LocalBackupStorage(tmp_path / "failing-storage")

    def fail_put(*args, **kwargs):
        raise BackupStorageError("simulated destination failure")

    failing.put_file = fail_put  # type: ignore[method-assign]
    service = BackupService(storage=failing)
    with pytest.raises(BackupStorageError):
        service.create(database_url=source_url)
    assert failing.list_keys() == []
    assert not list(backup_work_dir().glob("bdcb-*"))

    import backend.app.backup.service as service_module

    def interrupted(*args, **kwargs):
        raise BackupRestoreError("simulated interruption")

    monkeypatch.setattr(service_module, "create_snapshot", interrupted)
    with pytest.raises(BackupRestoreError):
        BackupService().create(database_url=source_url)
    assert not _artifact_files(tmp_path)
    assert not list(backup_work_dir().glob("bdcb-*"))


def test_stale_sqlite_lock_is_recovered(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    work = backup_work_dir()
    lock_path = work / "backup.lock"
    lock_path.write_text(
        json.dumps(
            {
                "token": "stale",
                "pid": 999999,
                "hostname": socket.gethostname(),
                "created_at": "2020-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    with backup_lock("sqlite:///" + (tmp_path / "source.db").as_posix()):
        pass
    assert not lock_path.exists()


def test_original_database_is_protected_from_backup_and_fk_check_failure(
    monkeypatch, tmp_path
):
    if not LEGACY_ORIGINAL_DATABASE.exists():
        pytest.skip("original protected database is not present in this sanitized checkout")
    _configure(monkeypatch, tmp_path)
    original_hash = sha256_file(LEGACY_ORIGINAL_DATABASE)
    with pytest.raises(BackupConfigurationError):
        BackupService().create(
            database_url=f"sqlite:///{LEGACY_ORIGINAL_DATABASE.as_posix()}"
        )
    assert sha256_file(LEGACY_ORIGINAL_DATABASE) == original_hash

    source = tmp_path / "orphan.db"
    connection = _make_sqlite_source(source)
    connection.execute("PRAGMA foreign_keys=OFF")
    connection.execute(
        "INSERT INTO leads (company_id, full_name) VALUES (9999, 'Orphan Lead')"
    )
    connection.commit()
    connection.close()
    with pytest.raises(BackupVerificationError):
        BackupService().create(database_url=_url(source))
    assert not _artifact_files(tmp_path)


def test_pruning_is_dry_run_first_minimum_protected_and_preserve_aware(
    monkeypatch, tmp_path, capsys
):
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    source_url = _url(source)
    monkeypatch.setattr(settings, "DATABASE_URL", source_url)
    monkeypatch.setattr(settings, "BACKUP_RETENTION_DAYS", 30)
    monkeypatch.setattr(settings, "BACKUP_RETENTION_MIN_COUNT", 2)

    import backend.app.backup.service as service_module

    timestamps = iter(
        [
            "2020-01-01T00:00:00Z",
            "2020-06-01T00:00:00Z",
            "2020-12-01T00:00:00Z",
        ]
    )
    monkeypatch.setattr(service_module, "utc_timestamp", lambda: next(timestamps))
    service = BackupService()
    old = service.create(database_url=source_url, backup_id="old-backup")
    middle = service.create(database_url=source_url, backup_id="middle-backup")
    latest = service.create(
        database_url=source_url,
        backup_id="latest-backup",
        preserved=True,
    )
    fixed_now = datetime.datetime(2021, 1, 1, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr(service_module, "_utcnow", lambda: fixed_now)

    dry = service.prune(execute=False)
    assert dry["mode"] == "dry_run"
    assert [item["backup_id"] for item in dry["candidates"]] == ["old-backup"]
    assert main(["backup", "prune"]) == 0
    assert "Dry run only" in capsys.readouterr().out
    assert len(_manifest_files(tmp_path)) == 3

    assert main(["backup", "prune", "--execute"]) == 0
    remaining, errors = BackupService().list_backups()
    assert not errors
    assert {item.backup_id for item in remaining} == {
        middle.backup_id,
        latest.backup_id,
    }
    assert not (tmp_path / "backups" / f"{old.backup_id}.bdcb").exists()

    monkeypatch.setattr(settings, "BACKUP_RETENTION_DAYS", 0)
    with pytest.raises(BackupConfigurationError):
        BackupService().prune(execute=False)
    assert main(["backup", "prune"]) == 2


def test_local_storage_rejects_traversal_and_duplicate_writes(tmp_path):
    storage = LocalBackupStorage(tmp_path / "storage")
    with pytest.raises(BackupValidationError):
        storage.stat("../escape.bdcb")
    source = tmp_path / "payload.bin"
    source.write_bytes(b"payload")
    storage.put_file("backups/one.bdcb", source)
    with pytest.raises(BackupStorageConflict):
        storage.put_file("backups/one.bdcb", source)
    assert storage.read_bytes("backups/one.bdcb") == b"payload"
    assert storage.delete("backups/one.bdcb") is True
    assert storage.delete("backups/one.bdcb") is False


class _FakeS3Handler(http.server.BaseHTTPRequestHandler):
    objects: dict[str, bytes] = {}
    metadata: dict[str, dict[str, str]] = {}
    lock = threading.Lock()

    def log_message(self, format, *args):
        return

    def _key(self):
        parsed = urllib.parse.urlsplit(self.path)
        key = urllib.parse.unquote(parsed.path)
        if key.startswith("/test-bucket/"):
            key = key[len("/test-bucket/") :]
        return key

    def _send(self, code, body=b"", headers=None):
        self.send_response(code)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_PUT(self):
        key = self._key()
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        with self.lock:
            if self.headers.get("If-None-Match") == "*" and key in self.objects:
                self._send(412)
                return
            self.objects[key] = body
            self.metadata[key] = {
                name.lower(): value
                for name, value in self.headers.items()
                if name.lower().startswith("x-amz-meta-")
            }
        self._send(200)

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        if query.get("list-type") == ["2"]:
            prefix = query.get("prefix", [""])[0]
            items = "".join(
                f"<Contents><Key>{urllib.parse.quote(key, safe='/')}</Key>"
                f"<Size>{len(value)}</Size></Contents>"
                for key, value in sorted(self.objects.items())
                if key.startswith(prefix)
            )
            body = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                f"<IsTruncated>false</IsTruncated>{items}</ListBucketResult>"
            ).encode()
            self._send(200, body, {"Content-Type": "application/xml"})
            return
        key = self._key()
        with self.lock:
            if key not in self.objects:
                self._send(404)
                return
            body = self.objects[key]
            headers = {"Content-Type": "application/octet-stream"}
            headers.update(self.metadata.get(key, {}))
        self._send(200, body, headers)

    def do_HEAD(self):
        key = self._key()
        with self.lock:
            if key not in self.objects:
                self._send(404)
                return
            body = self.objects[key]
            headers = {"Content-Length": str(len(body))}
            headers.update(self.metadata.get(key, {}))
        self.send_response(200)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()

    def do_DELETE(self):
        key = self._key()
        with self.lock:
            existed = self.objects.pop(key, None) is not None
            self.metadata.pop(key, None)
        self._send(204 if existed else 404)


def test_s3_compatible_storage_and_backup_round_trip(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    _FakeS3Handler.objects = {}
    _FakeS3Handler.metadata = {}
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeS3Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        endpoint = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setattr(settings, "BACKUP_STORAGE_BACKEND", "s3")
        monkeypatch.setattr(settings, "BACKUP_S3_ENDPOINT_URL", endpoint)
        monkeypatch.setattr(settings, "BACKUP_S3_BUCKET", "test-bucket")
        monkeypatch.setattr(settings, "BACKUP_S3_PREFIX", "phase5f")
        monkeypatch.setattr(settings, "BACKUP_S3_REGION", "us-east-1")
        monkeypatch.setattr(settings, "BACKUP_S3_ACCESS_KEY_ID", "test-access")
        monkeypatch.setattr(settings, "BACKUP_S3_SECRET_ACCESS_KEY", "test-secret")
        monkeypatch.setattr(settings, "BACKUP_S3_SESSION_TOKEN", "")
        storage = build_backup_storage()
        assert isinstance(storage, S3CompatibleStorage)
        assert storage.is_off_host

        source = tmp_path / "source.db"
        _make_sqlite_source(source).close()
        service = BackupService(storage=storage)
        manifest = service.create(database_url=_url(source))
        assert manifest.storage_backend == "s3"
        stored_keys = storage.list_keys()
        assert f"{manifest.backup_id}.bdcb" in stored_keys
        assert f"{manifest.backup_id}.manifest.bdc" in stored_keys
        assert any(key.startswith("phase5f/") for key in _FakeS3Handler.objects)
        assert service.verify(manifest.backup_id)["remote_capable_storage"] is True
        manifests, errors = service.list_backups()
        assert not errors
        assert [item.backup_id for item in manifests] == [manifest.backup_id]

        target = tmp_path / "s3-restored.db"
        service.restore(
            manifest.backup_id,
            target=str(target),
            confirm_target=target.name,
        )
        assert target.exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_restore_rejects_backup_at_a_different_alembic_head(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    service = BackupService()
    manifest = service.create(database_url=_url(source))
    manifest.alembic_head = "0017"
    temp_manifest = tmp_path / "replacement.manifest.bdc"
    write_encrypted_manifest(manifest, temp_manifest)
    (_manifest_files(tmp_path)[0]).write_bytes(temp_manifest.read_bytes())
    with pytest.raises(BackupRestoreError):
        service.restore_verify(manifest.backup_id)


def test_secret_redaction_and_password_arguments_are_rejected(monkeypatch, tmp_path):
    from backend.app.backup.snapshots import _safe_pg_error

    redacted = _safe_pg_error("connection failed password=super-secret host=db")
    assert "super-secret" not in redacted
    assert "<redacted>" in redacted

    _configure(monkeypatch, tmp_path)
    source = tmp_path / "source.db"
    _make_sqlite_source(source).close()
    monkeypatch.setattr(settings, "DATABASE_URL", _url(source))
    assert main(["backup", "create"]) == 0
    manifest = service_manifest(tmp_path)
    target = "postgresql+psycopg://user:secret@host/bd_copilot_restore_test"
    result = main(
        [
            "backup",
            "restore",
            "--backup-id",
            manifest.backup_id,
            "--target",
            target,
            "--confirm-target",
            "bd_copilot_restore_test",
        ]
    )
    assert result == 2


def test_backup_parser_and_configuration_validation(tmp_path, monkeypatch):
    parser = build_parser()
    args = parser.parse_args(
        [
            "backup",
            "restore",
            "--backup-id",
            "demo",
            "--target",
            "restore.db",
            "--confirm-target",
            "restore.db",
        ]
    )
    assert args.command == "backup"
    assert args.backup_command == "restore"

    monkeypatch.setattr(settings, "BACKUP_STORAGE_BACKEND", "s3")
    monkeypatch.setattr(settings, "BACKUP_S3_ENDPOINT_URL", "")
    monkeypatch.setattr(settings, "BACKUP_S3_BUCKET", "")
    monkeypatch.setattr(settings, "BACKUP_S3_ACCESS_KEY_ID", "")
    monkeypatch.setattr(settings, "BACKUP_S3_SECRET_ACCESS_KEY", "")
    with pytest.raises(BackupConfigurationError):
        build_backup_storage()


def test_settings_validate_backup_configuration():
    from pydantic import ValidationError

    from backend.app.config import Settings

    base = {
        "ENVIRONMENT": "test",
        "DATABASE_URL": "sqlite:///./test.db",
        "SECRET_KEY": "test-secret",
    }
    with pytest.raises(ValidationError, match="BACKUP_STORAGE_BACKEND"):
        Settings(**base, BACKUP_STORAGE_BACKEND="cloud")
    with pytest.raises(ValidationError, match="BACKUP_CHUNK_SIZE_BYTES"):
        Settings(**base, BACKUP_CHUNK_SIZE_BYTES=1024)
    with pytest.raises(ValidationError, match="BACKUP_RETENTION_MIN_COUNT"):
        Settings(**base, BACKUP_RETENTION_MIN_COUNT=0)
    with pytest.raises(ValidationError, match="BACKUP_S3_ENDPOINT_URL"):
        Settings(**base, BACKUP_STORAGE_BACKEND="s3", BACKUP_S3_ENDPOINT_URL="ftp://x")
