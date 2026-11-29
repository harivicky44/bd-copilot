"""Phase 5D first-owner bootstrap tests."""

from __future__ import annotations

import concurrent.futures
import contextlib
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from typing import Iterator

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database import build_engine
from backend.app.models.models import (
    AIProviderCredential,
    Company,
    LinkedInConnection,
    PlatformSecurityEvent,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services import account_lifecycle
from backend.app.services.account_lifecycle import (
    APPLICATION_STATE_TABLES,
    BootstrapError,
    _freshness_conflicts,
    bootstrap_fresh_installation,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "Phase5D-Bootstrap-Password!2026"


def _alembic_config(database_url: str) -> Config:
    config = Config(str(PROJECT_ROOT / "backend" / "alembic.ini"))
    config.set_main_option(
        "script_location", str(PROJECT_ROOT / "backend" / "alembic")
    )
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def _create_postgres_database() -> str:
    configured = os.environ.get("BD_COPILOT_TEST_DATABASE_URL", "").strip()
    if not configured:
        pytest.skip("Requires BD_COPILOT_TEST_DATABASE_URL")
    base = make_url(configured)
    database_name = f"bd_copilot_bootstrap_test_{uuid.uuid4().hex[:8]}"
    database_url = base.set(database=database_name)
    admin_url = base.set(database="postgres")
    psycopg_admin = admin_url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://"
    )
    with psycopg.connect(psycopg_admin, autocommit=True) as connection:
        connection.execute(f'CREATE DATABASE "{database_name}"')
    return database_url.render_as_string(hide_password=False)


def _drop_postgres_database(database_url: str) -> None:
    base = make_url(database_url)
    database_name = base.database
    admin_url = base.set(database="postgres")
    psycopg_admin = admin_url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://"
    )
    with psycopg.connect(psycopg_admin, autocommit=True) as connection:
        connection.execute(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)')


@contextlib.contextmanager
def _fresh_database(
    backend: str, tmp_path: Path
) -> Iterator[tuple[str, object, sessionmaker]]:
    if backend == "postgresql":
        database_url = _create_postgres_database()
        cleanup = lambda: _drop_postgres_database(database_url)
    else:
        database_url = f"sqlite:///{(tmp_path / 'bootstrap.db').as_posix()}"
        cleanup = lambda: None

    engine = None
    try:
        command.upgrade(_alembic_config(database_url), "head")
        engine = build_engine(database_url)
        yield database_url, engine, sessionmaker(bind=engine)
    finally:
        if engine is not None:
            engine.dispose()
        cleanup()


def _bootstrap(session_factory: sessionmaker) -> dict:
    with session_factory() as db:
        return bootstrap_fresh_installation(
            db,
            owner_name="First Owner",
            email=f"first-owner-{uuid.uuid4().hex[:8]}@example.test",
            workspace_name="First Studio",
            password=PASSWORD,
            operator_label="deployment-operator",
            reason="phase 5d test bootstrap",
        )


def test_bootstrap_creates_user_workspace_membership_and_event(
    database_backend, tmp_path
):
    with _fresh_database(database_backend, tmp_path) as (_, _, sessions):
        result = _bootstrap(sessions)
        with sessions() as db:
            assert db.query(User).count() == 1
            assert db.query(Workspace).count() == 1
            assert db.query(WorkspaceMembership).count() == 1
            assert db.query(PlatformSecurityEvent).count() == 1
            user = db.get(User, result["user_id"])
            workspace = db.get(Workspace, result["workspace_id"])
            membership = db.get(WorkspaceMembership, result["membership_id"])
            event = db.query(PlatformSecurityEvent).one()
            assert user.is_active is True
            assert user.password_hash.startswith("$argon2id$")
            assert workspace.owner_user_id == user.id
            assert workspace.is_demo is False
            assert membership.role == "Owner"
            assert membership.status == "active"
            assert event.event_type == "platform.bootstrap"
            assert event.actor_type == "operator"
            assert event.operator_label == "deployment-operator"
            assert event.target_user_id == user.id
            assert event.workspace_id == workspace.id
            assert PASSWORD not in (event.metadata_json or "")


def test_bootstrap_refuses_repeat_and_existing_state(database_backend, tmp_path):
    with _fresh_database(database_backend, tmp_path) as (_, _, sessions):
        _bootstrap(sessions)
        with sessions() as db:
            with pytest.raises(BootstrapError, match="application data already exists"):
                bootstrap_fresh_installation(
                    db,
                    owner_name="Second Owner",
                    email="second-owner@example.test",
                    workspace_name="Second Studio",
                    password=PASSWORD,
                    operator_label="deployment-operator",
                )
        with sessions() as db:
            conflicts = _freshness_conflicts(db)
        assert any(item.startswith("users=") for item in conflicts)
        assert any(item.startswith("workspaces=") for item in conflicts)
        assert any(item.startswith("platform_security_events=") for item in conflicts)


def test_bootstrap_invalid_password_is_atomic(database_backend, tmp_path):
    with _fresh_database(database_backend, tmp_path) as (_, _, sessions):
        with sessions() as db:
            with pytest.raises(BootstrapError, match="at least"):
                bootstrap_fresh_installation(
                    db,
                    owner_name="Owner",
                    email="owner@example.test",
                    workspace_name="Studio",
                    password="short",
                    operator_label="deployment-operator",
                )
        with sessions() as db:
            assert db.query(User).count() == 0
            assert db.query(Workspace).count() == 0
            assert db.query(WorkspaceMembership).count() == 0


def test_bootstrap_database_failure_rolls_back(database_backend, tmp_path, monkeypatch):
    with _fresh_database(database_backend, tmp_path) as (_, _, sessions):
        def fail_event(*args, **kwargs):
            raise RuntimeError("synthetic event failure")

        monkeypatch.setattr(account_lifecycle, "record_operator_event", fail_event)
        with sessions() as db:
            with pytest.raises(RuntimeError, match="synthetic event failure"):
                bootstrap_fresh_installation(
                    db,
                    owner_name="Owner",
                    email="owner@example.test",
                    workspace_name="Studio",
                    password=PASSWORD,
                    operator_label="deployment-operator",
                )
        with sessions() as db:
            assert db.query(User).count() == 0
            assert db.query(Workspace).count() == 0
            assert db.query(WorkspaceMembership).count() == 0
            assert db.query(PlatformSecurityEvent).count() == 0


def test_bootstrap_migration_head_mismatch_refused(tmp_path):
    database_url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    command.upgrade(_alembic_config(database_url), "0001")
    engine = build_engine(database_url)
    try:
        sessions = sessionmaker(bind=engine)
        with sessions() as db:
            with pytest.raises(BootstrapError, match="head mismatch"):
                bootstrap_fresh_installation(
                    db,
                    owner_name="Owner",
                    email="owner@example.test",
                    workspace_name="Studio",
                    password=PASSWORD,
                    operator_label="deployment-operator",
                )
        with sessions() as db:
            assert db.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == 0
    finally:
        engine.dispose()


def test_concurrent_bootstrap_has_one_winner(database_backend, tmp_path):
    with _fresh_database(database_backend, tmp_path) as (_, _, sessions):
        barrier = threading.Barrier(2)
        emails = [f"race-{uuid.uuid4().hex[:8]}@example.test" for _ in range(2)]

        def attempt(email: str):
            with sessions() as db:
                barrier.wait()
                try:
                    result = bootstrap_fresh_installation(
                        db,
                        owner_name="Race Owner",
                        email=email,
                        workspace_name="Race Studio",
                        password=PASSWORD,
                        operator_label="deployment-operator",
                    )
                    return ("created", result["user_id"])
                except BootstrapError:
                    return ("refused", None)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, emails))
        assert [status for status, _ in results].count("created") == 1
        assert [status for status, _ in results].count("refused") == 1
        with sessions() as db:
            assert db.query(User).count() == 1
            assert db.query(Workspace).count() == 1
            assert db.query(WorkspaceMembership).count() == 1


def test_freshness_list_covers_ai_and_linkedin_tables(database_backend, tmp_path):
    with _fresh_database(database_backend, tmp_path) as (_, _, sessions):
        assert "ai_provider_credentials" in APPLICATION_STATE_TABLES
        assert "ai_usage_records" in APPLICATION_STATE_TABLES
        assert "linkedin_connections" in APPLICATION_STATE_TABLES
        assert "linkedin_oauth_transactions" in APPLICATION_STATE_TABLES
        assert "linkedin_post_publications" in APPLICATION_STATE_TABLES


def test_cli_bootstrap_does_not_echo_password(tmp_path):
    database_url = f"sqlite:///{(tmp_path / 'cli-bootstrap.db').as_posix()}"
    command.upgrade(_alembic_config(database_url), "head")
    email = f"cli-owner-{uuid.uuid4().hex[:8]}@example.test"
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": database_url,
            "ENVIRONMENT": "test",
            "PYTHONPATH": str(PROJECT_ROOT),
        }
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "backend.app.cli",
            "bootstrap",
            "--name",
            "CLI Owner",
            "--email",
            email,
            "--workspace",
            "CLI Studio",
            "--operator",
            "cli-deployment-operator",
            "--password-stdin",
        ],
        input=f"{PASSWORD}\n",
        text=True,
        capture_output=True,
        cwd=PROJECT_ROOT,
        env=env,
    )
    assert completed.returncode == 0, completed.stderr
    assert PASSWORD not in completed.stdout
    assert PASSWORD not in completed.stderr
    assert "$argon2id$" not in completed.stdout
    assert "$argon2id$" not in completed.stderr

    engine = build_engine(database_url)
    try:
        with Session(engine) as db:
            user = db.query(User).filter(User.email == email).one()
            assert user.password_hash.startswith("$argon2id$")
            assert db.query(Workspace).count() == 1
            assert db.query(WorkspaceMembership).count() == 1
            event = db.query(PlatformSecurityEvent).one()
            assert event.operator_label == "cli-deployment-operator"
    finally:
        engine.dispose()


def test_bootstrap_refuses_existing_crm_ai_and_linkedin_records(
    database_backend, tmp_path
):
    with _fresh_database(database_backend, tmp_path) as (_, _, sessions):
        with sessions() as db:
            owner = User(
                name="Existing Owner",
                email="existing-owner@example.test",
                password_hash="not-used",
                is_active=True,
            )
            db.add(owner)
            db.flush()
            workspace = Workspace(
                name="Existing Studio",
                slug="existing-studio",
                owner_user_id=owner.id,
                is_active=True,
            )
            db.add(workspace)
            db.flush()
            db.add(
                WorkspaceMembership(
                    workspace_id=workspace.id,
                    user_id=owner.id,
                    role="Owner",
                    status="active",
                )
            )
            db.add(
                Company(
                    workspace_id=workspace.id,
                    company_name="Existing Account",
                )
            )
            db.add(
                AIProviderCredential(
                    workspace_id=workspace.id,
                    provider_key="gemini",
                    allowed_models_json="[]",
                    is_enabled=False,
                )
            )
            db.add(
                LinkedInConnection(
                    workspace_id=workspace.id,
                    user_id=owner.id,
                    provider_subject="subject",
                    scopes="openid profile email",
                    access_token_encrypted="ciphertext",
                    access_token_key_version=1,
                    consent_version="v1",
                    consented_at=utcnow(),
                    connected_at=utcnow(),
                )
            )
            db.commit()
            conflicts = _freshness_conflicts(db)
            with pytest.raises(BootstrapError, match="application data already exists"):
                bootstrap_fresh_installation(
                    db,
                    owner_name="Replacement Owner",
                    email="replacement-owner@example.test",
                    workspace_name="Replacement Studio",
                    password=PASSWORD,
                    operator_label="deployment-operator",
                )
        assert any(item.startswith("companies=") for item in conflicts)
        assert any(item.startswith("ai_provider_credentials=") for item in conflicts)
        assert any(item.startswith("linkedin_connections=") for item in conflicts)
