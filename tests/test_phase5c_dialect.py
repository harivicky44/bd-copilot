"""Phase 5C cross-database behavior tests.

These tests run against both the isolated SQLite test database and the
PostgreSQL application test database. They focus on ORM/SQL behavior that can
differ between the two supported databases.
"""

from __future__ import annotations

import datetime
import json
import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.models.models import (
    Activity,
    Company,
    Goal,
    Setting,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)

PASSWORD_HASH = hash_password("Phase5C-Dialect-Password!2026")


def _workspace() -> dict:
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        owner = User(
            name=f"Phase5C Dialect {suffix}",
            email=f"phase5c-dialect-{suffix}@example.test",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(owner)
        db.flush()
        workspace = Workspace(
            name=f"Phase5C Dialect {suffix}",
            slug=f"phase5c-dialect-{suffix}",
            owner_user_id=owner.id,
            is_demo=False,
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
                joined_at=utcnow(),
            )
        )
        db.commit()
        return {"workspace_id": workspace.id, "owner_id": owner.id}


def test_boolean_and_null_semantics(database_backend):
    workspace = _workspace()
    with SessionLocal() as db:
        goal = Goal(
            workspace_id=workspace["workspace_id"],
            goal_key=f"phase5c_bool_{uuid.uuid4().hex[:8]}",
            title="Boolean check",
            is_active=False,
            owner_user_id=None,
        )
        db.add(goal)
        db.commit()
        goal_id = goal.id

        stored = (
            db.query(Goal)
            .filter(
                Goal.id == goal_id,
                Goal.is_active.is_(False),
                Goal.owner_user_id.is_(None),
            )
            .one()
        )
        assert stored.is_active is False
        stored.is_active = True
        db.commit()
        assert db.get(Goal, goal_id).is_active is True


def test_datetime_persistence_and_range_comparison(database_backend):
    workspace = _workspace()
    occurred = datetime.datetime(2026, 11, 29, 12, 30, 45)
    with SessionLocal() as db:
        company = Company(
            workspace_id=workspace["workspace_id"],
            company_name="Datetime company",
        )
        db.add(company)
        db.flush()
        activity = Activity(
            workspace_id=workspace["workspace_id"],
            company_id=company.id,
            lead_id=None,
            activity_type="Note",
            description="Datetime compatibility",
            activity_date=occurred,
            created_by_user_id=workspace["owner_id"],
        )
        db.add(activity)
        db.commit()
        activity_id = activity.id

        stored = (
            db.query(Activity)
            .filter(
                Activity.id == activity_id,
                Activity.activity_date >= occurred - datetime.timedelta(seconds=1),
                Activity.activity_date < occurred + datetime.timedelta(seconds=1),
            )
            .one()
        )
        assert stored.activity_date == occurred


def test_unique_constraint_and_partial_goal_index(database_backend):
    workspace = _workspace()
    key = f"phase5c_unique_{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        db.add(
            Goal(
                workspace_id=workspace["workspace_id"],
                goal_key=key,
                title="Shared goal",
                owner_user_id=None,
            )
        )
        db.commit()

        db.add(
            Goal(
                workspace_id=workspace["workspace_id"],
                goal_key=key,
                title="Individual goal",
                owner_user_id=workspace["owner_id"],
            )
        )
        db.commit()

        db.add(
            Goal(
                workspace_id=workspace["workspace_id"],
                goal_key=key,
                title="Duplicate shared goal",
                owner_user_id=None,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(
            Goal(
                workspace_id=workspace["workspace_id"],
                goal_key=key,
                title="Duplicate individual goal",
                owner_user_id=workspace["owner_id"],
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        assert (
            db.query(Goal)
            .filter(
                Goal.workspace_id == workspace["workspace_id"],
                Goal.goal_key == key,
            )
            .count()
        ) == 2


def test_foreign_key_enforcement_and_transaction_rollback(database_backend):
    workspace = _workspace()
    with SessionLocal() as db:
        db.add(
            Company(
                workspace_id=999_999_999,
                company_name="Orphan company",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        assert (
            db.query(Company)
            .filter(Company.company_name == "Orphan company")
            .count()
        ) == 0

        company = Company(
            workspace_id=workspace["workspace_id"],
            company_name="Referenced company",
        )
        db.add(company)
        db.commit()
        company_id = company.id
        db.delete(db.get(Workspace, workspace["workspace_id"]))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        assert db.get(Company, company_id) is not None


def test_savepoint_rollback_keeps_outer_transaction(database_backend):
    workspace = _workspace()
    with SessionLocal() as db:
        first = Company(
            workspace_id=workspace["workspace_id"],
            company_name="Outer company",
        )
        db.add(first)
        db.flush()

        savepoint = db.begin_nested()
        db.add(
            Company(
                workspace_id=999_999_999,
                company_name="Nested orphan",
            )
        )
        with pytest.raises(IntegrityError):
            db.flush()
        savepoint.rollback()

        second = Company(
            workspace_id=workspace["workspace_id"],
            company_name="After savepoint",
        )
        db.add(second)
        db.commit()

        names = {
            row.company_name
            for row in db.query(Company)
            .filter(
                Company.workspace_id == workspace["workspace_id"],
                Company.company_name.in_(["Outer company", "After savepoint"]),
            )
            .all()
        }
        assert names == {"Outer company", "After savepoint"}


def test_sequence_and_text_json_roundtrip(database_backend):
    workspace = _workspace()
    payload = json.dumps(
        {"label": "Synthetic", "unicode": "café 東京", "nested": [1, 2, 3]},
        ensure_ascii=False,
    )
    with SessionLocal() as db:
        first = Company(
            workspace_id=workspace["workspace_id"],
            company_name="Sequence one",
        )
        second = Company(
            workspace_id=workspace["workspace_id"],
            company_name="Sequence two",
        )
        db.add_all([first, second])
        db.flush()
        assert first.id != second.id
        assert second.id > first.id

        setting = Setting(
            workspace_id=workspace["workspace_id"],
            key=f"phase5c_json_{uuid.uuid4().hex[:8]}",
            category="compatibility",
            value_json=payload,
        )
        db.add(setting)
        db.commit()
        assert db.get(Setting, setting.id).value_json == payload


def test_optimistic_version_conflict_raises(database_backend):
    workspace = _workspace()
    with SessionLocal() as db:
        company = Company(
            workspace_id=workspace["workspace_id"],
            company_name="Versioned company",
        )
        db.add(company)
        db.commit()
        company_id = company.id

    with SessionLocal() as first, SessionLocal() as second:
        first_record = first.get(Company, company_id)
        second_record = second.get(Company, company_id)
        assert first_record.version == 1
        assert second_record.version == 1
        first_record.company_name = "First writer"
        first.commit()

        second_record.company_name = "Second writer"
        with pytest.raises(StaleDataError):
            second.commit()
        second.rollback()

    with SessionLocal() as db:
        stored = db.get(Company, company_id)
        assert stored.company_name == "First writer"
        assert stored.version == 2
