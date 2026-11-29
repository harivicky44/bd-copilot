"""Phase 5H hardening regression tests."""

from __future__ import annotations

import base64
import http.server
import os
import threading
import uuid
from pathlib import Path

import pytest

from backend.app.auth.passwords import hash_password
from backend.app.config import settings
from backend.app.database import is_protected_database_url
from backend.app.exports.errors import ExportRateLimitError
from backend.app.exports.service import (
    create_workspace_export,
    cleanup_export_workdirs,
)
from backend.app.main import app
from backend.app.models.models import Company, User, Workspace, WorkspaceMembership, utcnow
from backend.app.database import SessionLocal


PASSWORD = "CorrectHorseBatteryStaple!2026"


def _workspace() -> tuple[int, int, str]:
    suffix = uuid.uuid4().hex[:8]
    email = f"hardening-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Hardening {suffix}",
            email=email,
            password_hash=hash_password(PASSWORD),
            is_active=True,
            email_verified_at=utcnow(),
        )
        db.add(user)
        db.flush()
        workspace = Workspace(
            name=f"Hardening Workspace {suffix}",
            slug=f"hardening-{suffix}",
            owner_user_id=user.id,
            is_active=True,
        )
        db.add(workspace)
        db.flush()
        db.add(
            WorkspaceMembership(
                workspace_id=workspace.id,
                user_id=user.id,
                role="Owner",
                status="active",
                joined_at=utcnow(),
            )
        )
        db.add(
            Company(
                workspace_id=workspace.id,
                company_name="Hardening Co",
                version=1,
            )
        )
        db.commit()
        return user.id, workspace.id, email


def test_original_database_guard_covers_sqlite_uri_aliases():
    root = Path(__file__).resolve().parents[1]
    original = (root / "bd_copilot.db").resolve()
    forms = [
        f"sqlite:///{original.as_posix()}",
        "sqlite:///./bd_copilot.db",
        f"sqlite:///{original.as_posix()}?mode=ro",
        f"sqlite:///file:{original.as_posix()}?mode=ro&uri=true",
        f"sqlite:///file:///{original.as_posix().lstrip('/')}?uri=true",
        f"sqlite:///file://localhost/{original.as_posix().lstrip('/')}?uri=true",
        f"sqlite+pysqlite:///{original.as_posix()}",
        f"sqlite:///{root / 'sub' / '..' / 'bd_copilot.db'}"
    ]
    assert all(is_protected_database_url(value) for value in forms)
    assert not is_protected_database_url("sqlite:///:memory:")
    assert not is_protected_database_url(
        f"sqlite:///{(root / 'bd_copilot.dev.db').as_posix()}"
    )


def test_original_database_guard_resolves_symlink_alias(tmp_path):
    root = Path(__file__).resolve().parents[1]
    original = (root / "bd_copilot.db").resolve()
    alias = tmp_path / "alias.db"
    try:
        os.symlink(original, alias)
    except OSError:
        pytest.skip("Symlink creation is not permitted in this environment")
    assert is_protected_database_url(f"sqlite:///{alias.as_posix()}")


def test_authenticated_api_responses_are_not_cacheable(auth_client):
    response = auth_client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"


def test_metrics_are_disabled_by_default_and_token_protected(client, monkeypatch):
    assert client.get("/metrics").status_code == 404
    monkeypatch.setattr(settings, "METRICS_TOKEN", "operator-metrics-token-32-bytes")
    assert client.get("/metrics").status_code == 403
    assert (
        client.get(
            "/metrics",
            headers={"Authorization": "Bearer operator-metrics-token-32-bytes"},
        ).status_code
        == 200
    )
    response = client.get(
        "/metrics", headers={"Authorization": "Bearer operator-metrics-token-32-bytes"}
    )
    assert response.status_code == 200
    assert "bd_copilot_http_requests_total" in response.text
    assert "bd_copilot_email_outbox" in response.text
    assert "workspace_id" not in response.text
    assert "user@" not in response.text


def test_export_request_rate_and_artifact_limits(monkeypatch):
    user_id, workspace_id, _email = _workspace()
    monkeypatch.setattr(settings, "EXPORT_REQUEST_COOLDOWN_SECONDS", 60)
    monkeypatch.setattr(settings, "EXPORT_MAX_COMPLETED_PER_SCOPE", 1)
    with SessionLocal() as db:
        user = db.get(User, user_id)
        workspace = db.get(Workspace, workspace_id)
        create_workspace_export(db, workspace=workspace, user=user)
        with pytest.raises(ExportRateLimitError):
            create_workspace_export(db, workspace=workspace, user=user)

    monkeypatch.setattr(settings, "EXPORT_REQUEST_COOLDOWN_SECONDS", 0)
    with SessionLocal() as db:
        user = db.get(User, user_id)
        workspace = db.get(Workspace, workspace_id)
        with pytest.raises(ExportRateLimitError):
            create_workspace_export(db, workspace=workspace, user=user)


def test_export_workdir_cleanup(monkeypatch, tmp_path):
    work = tmp_path / "export_work"
    work.mkdir()
    stale = work / "bdcexport-stale"
    stale.mkdir()
    old = utcnow().timestamp() - 3 * 86400
    os.utime(stale, (old, old))
    monkeypatch.setattr(settings, "EXPORT_WORK_DIR", str(work))
    assert cleanup_export_workdirs(older_than_seconds=3600) >= 1
    assert not stale.exists()


class _RedirectHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(302)
        self.send_header("Location", "https://example.invalid/redirected")
        self.end_headers()

    def log_message(self, format, *args):
        return


def test_s3_adapter_rejects_redirects_without_following(monkeypatch, tmp_path):
    from backend.app.backup.errors import BackupStorageError
    from backend.app.backup.storage import S3CompatibleStorage

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        storage = S3CompatibleStorage(
            endpoint_url=f"http://127.0.0.1:{server.server_port}",
            bucket="bucket",
            prefix="prefix",
            region="us-east-1",
            access_key="test",
            secret_key="test",
        )
        with pytest.raises(BackupStorageError):
            storage.stat("backups/a.bdcb")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
