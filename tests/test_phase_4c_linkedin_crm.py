"""Phase 4C regression tests: user-supplied LinkedIn URLs and provenance.

No test contacts LinkedIn. URLs are validated and normalized as text only.
"""

from __future__ import annotations

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import (
    AuditEvent,
    Company,
    DataProvenance,
    Lead,
    LinkedInConnection,
    User,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.linkedin_url_service import (
    LinkedInUrlValidationError,
    linkedin_duplicate_key,
    normalize_linkedin_url,
)

PASSWORD = "Phase4C-LinkedIn-CRM-Password!2026"
PASSWORD_HASH = hash_password(PASSWORD)


def _suffix() -> str:
    return uuid.uuid4().hex[:8]


def _login(email: str) -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return client


def _create_company(client, *, name: str | None = None, **extra) -> dict:
    payload = {"company_name": name or f"Phase4C Company {_suffix()}"}
    payload.update(extra)
    response = client.post("/api/companies", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _create_lead(client, company_id: int, *, first="Phase4C", last=None, **extra) -> dict:
    payload = {
        "first_name": first,
        "last_name": last or f"Lead {_suffix()}",
        "designation": "Executive Producer",
        "company_id": company_id,
    }
    payload.update(extra)
    response = client.post("/api/leads", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _provenance_row(entity_type: str, entity_id: int, field: str) -> DataProvenance:
    with SessionLocal() as db:
        row = (
            db.query(DataProvenance)
            .filter(
                DataProvenance.entity_type == entity_type,
                DataProvenance.entity_id == entity_id,
                DataProvenance.field_name == field,
            )
            .one()
        )
        db.expunge(row)
        return row


def _audit_metadata(entity_type: str, entity_id: int, action: str) -> dict:
    with SessionLocal() as db:
        event = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.entity_type == entity_type,
                AuditEvent.entity_id == entity_id,
                AuditEvent.action == action,
            )
            .order_by(AuditEvent.id.desc())
            .first()
        )
        assert event is not None
        return json.loads(event.metadata_json or "{}")


def _new_workspace() -> dict:
    suffix = _suffix()
    email = f"phase4c-owner-{suffix}@example.test"
    with SessionLocal() as db:
        user = User(
            name=f"Phase4C Owner {suffix}",
            email=email,
            designation="Producer",
            timezone="UTC",
            password_hash=PASSWORD_HASH,
            is_active=True,
        )
        db.add(user)
        db.flush()
        workspace = Workspace(
            name=f"Phase4C Workspace {suffix}",
            slug=f"phase4c-{suffix}",
            owner_user_id=user.id,
            is_demo=False,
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
        db.commit()
        user_id = user.id
        workspace_id = workspace.id
    client = _login(email)
    response = client.get("/api/workspaces/current")
    assert response.status_code == 200, response.text
    return {
        "client": client,
        "workspace_id": workspace_id,
        "user_id": user_id,
        "email": email,
    }


def _add_workspace_user(
    workspace_id: int,
    *,
    role: str = "Member",
    user_id: int | None = None,
) -> int:
    suffix = _suffix()
    email = f"phase4c-{role.lower()}-{suffix}@example.test"
    with SessionLocal() as db:
        if user_id is None:
            user = User(
                name=f"Phase4C {role} {suffix}",
                email=email,
                designation="Producer",
                timezone="UTC",
                password_hash=PASSWORD_HASH,
                is_active=True,
            )
            db.add(user)
            db.flush()
            user_id = user.id
        db.add(
            WorkspaceMembership(
                workspace_id=workspace_id,
                user_id=user_id,
                role=role,
                status="active",
                joined_at=utcnow(),
            )
        )
        db.commit()
        return user_id


def _add_connection(workspace_id: int, user_id: int, subject: str) -> int:
    with SessionLocal() as db:
        connection = LinkedInConnection(
            workspace_id=workspace_id,
            user_id=user_id,
            provider_subject=subject,
            scopes="openid profile email",
            token_type="Bearer",
            access_token_encrypted="synthetic-encrypted-token",
            access_token_key_version=1,
            refresh_token_encrypted=None,
            refresh_token_key_version=None,
            access_token_expires_at=None,
            refresh_token_expires_at=None,
            consent_version="2026-11-28.1",
            consented_at=utcnow(),
            connected_at=utcnow(),
        )
        db.add(connection)
        db.commit()
        db.refresh(connection)
        return connection.id


def test_linkedin_url_normalization_and_validation_are_shared():
    assert (
        normalize_linkedin_url("https://WWW.LinkedIn.COM/in/Alice/?trk=profile")
        == "https://www.linkedin.com/in/Alice"
    )
    assert (
        normalize_linkedin_url("http://linkedin.com/company/Acme/?utm_source=test")
        == "https://www.linkedin.com/company/Acme"
    )
    assert (
        normalize_linkedin_url("uk.linkedin.com/in/Alice/")
        == "https://www.linkedin.com/in/Alice"
    )
    assert (
        normalize_linkedin_url("linkedin.com:443/in/Alice/")
        == "https://www.linkedin.com/in/Alice"
    )
    assert (
        normalize_linkedin_url(
            "https://www.linkedin.com/company/industrial-light-&-magic"
        )
        == "https://www.linkedin.com/company/industrial-light-&-magic"
    )
    assert (
        normalize_linkedin_url(
            "https://www.linkedin.com/in/Alice/recent-activity/all/"
        )
        == "https://www.linkedin.com/in/Alice/recent-activity/all"
    )
    assert (
        normalize_linkedin_url(
            "https://www.linkedin.com/in/Alice?trk=profile&keep=yes"
        )
        == "https://www.linkedin.com/in/Alice?keep=yes"
    )
    assert linkedin_duplicate_key(
        "https://www.linkedin.com/in/Alice/recent-activity/all/?trk=x"
    ) == linkedin_duplicate_key("http://linkedin.com/in/alice/")
    assert linkedin_duplicate_key(
        "https://www.linkedin.com/company/Acme/posts/"
    ) == linkedin_duplicate_key("https://www.linkedin.com/company/acme")


@pytest.mark.parametrize(
    ("value", "message_part"),
    [
        ("https://www.linkedin.com.attacker.example/in/Alice", "linkedin.com only"),
        ("https://linkedin.com.attacker.example/company/Acme", "linkedin.com only"),
        ("https://evil.linkedin.com/in/Alice", "linkedin.com only"),
        ("https://api.linkedin.com/in/Alice", "linkedin.com only"),
        ("javascript:alert(1)", "javascript:"),
        ("data:text/html,hello", "data:"),
        ("ftp://www.linkedin.com/in/Alice", "Only HTTP(S)"),
        ("https://user:pass@www.linkedin.com/in/Alice", "username or password"),
        ("https://www.linkedin.com/in/Alice#experience", "# fragment"),
        ("https://www.linkedin.com:8443/in/Alice", "non-standard port"),
        ("https://www.linkedin.com/in/%ZZ", "percent-encoded"),
        ("https://[::1/in/Alice", "malformed"),
        ("https://www.linkedin.com/in/", "identifier"),
        ("https://www.linkedin.com/jobs/view/123", "personal LinkedIn profile"),
    ],
)
def test_linkedin_url_rejects_deceptive_unsafe_and_malformed_values(
    value: str,
    message_part: str,
):
    with pytest.raises(LinkedInUrlValidationError) as exc:
        normalize_linkedin_url(value, expected_kind="lead")
    assert message_part in str(exc.value)


def test_linkedin_url_kind_mismatch_is_explicit():
    with pytest.raises(LinkedInUrlValidationError) as exc:
        normalize_linkedin_url(
            "https://www.linkedin.com/company/acme",
            expected_kind="lead",
        )
    assert "personal LinkedIn profile" in str(exc.value)
    with pytest.raises(LinkedInUrlValidationError) as exc:
        normalize_linkedin_url(
            "https://www.linkedin.com/in/alice",
            expected_kind="company",
        )
    assert "company page" in str(exc.value)


def test_lead_create_normalizes_and_records_field_provenance(
    auth_client,
    sample_credentials,
):
    company = _create_company(auth_client)
    lead = _create_lead(
        auth_client,
        company["id"],
        linkedin_url="http://LinkedIn.com/in/Phase4C-User/?trk=profile",
    )
    assert lead["linkedin_url"] == "https://www.linkedin.com/in/Phase4C-User"
    assert lead["provenance"]["linkedin_url"] == "user_entered"
    row = _provenance_row("lead", lead["id"], "linkedin_url")
    assert row.source == "user_entered"
    assert row.updated_by_user_id == sample_credentials["user_id"]
    metadata = _audit_metadata("lead", lead["id"], "lead.created")
    assert metadata["changes"]["linkedin_url"]["to"] == lead["linkedin_url"]


def test_lead_url_replacement_and_removal_are_audited(auth_client, sample_credentials):
    company = _create_company(auth_client)
    lead = _create_lead(
        auth_client,
        company["id"],
        linkedin_url="https://www.linkedin.com/in/phase4c-original",
    )
    updated = auth_client.put(
        f"/api/leads/{lead['id']}",
        json={
            "linkedin_url": "https://www.linkedin.com/in/phase4c-replaced/?trk=x"
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["linkedin_url"] == (
        "https://www.linkedin.com/in/phase4c-replaced"
    )
    metadata = _audit_metadata("lead", lead["id"], "lead.updated")
    change = metadata["changes"]["linkedin_url"]
    assert change["from"] == "https://www.linkedin.com/in/phase4c-original"
    assert change["to"] == "https://www.linkedin.com/in/phase4c-replaced"

    removed = auth_client.put(
        f"/api/leads/{lead['id']}",
        json={"linkedin_url": None},
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["linkedin_url"] is None
    metadata = _audit_metadata("lead", lead["id"], "lead.updated")
    assert metadata["changes"]["linkedin_url"]["to"] is None
    row = _provenance_row("lead", lead["id"], "linkedin_url")
    assert row.updated_by_user_id == sample_credentials["user_id"]


def test_company_url_create_replace_remove_and_kind_validation(
    auth_client,
    sample_credentials,
):
    company = _create_company(
        auth_client,
        linkedin_url="http://linkedin.com/company/Phase4C-Company/?trk=profile",
    )
    assert company["linkedin_url"] == (
        "https://www.linkedin.com/company/Phase4C-Company"
    )
    assert company["provenance"]["linkedin_url"] == "user_entered"
    row = _provenance_row("company", company["id"], "linkedin_url")
    assert row.updated_by_user_id == sample_credentials["user_id"]
    metadata = _audit_metadata("company", company["id"], "company.created")
    assert metadata["changes"]["linkedin_url"]["to"] == company["linkedin_url"]

    updated = auth_client.put(
        f"/api/companies/{company['id']}",
        json={"linkedin_url": "https://www.linkedin.com/company/Phase4C-Replaced/"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["linkedin_url"] == (
        "https://www.linkedin.com/company/Phase4C-Replaced"
    )
    metadata = _audit_metadata("company", company["id"], "company.updated")
    assert metadata["changes"]["linkedin_url"]["to"] == (
        "https://www.linkedin.com/company/Phase4C-Replaced"
    )

    removed = auth_client.put(
        f"/api/companies/{company['id']}",
        json={"linkedin_url": None},
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["linkedin_url"] is None
    assert _audit_metadata("company", company["id"], "company.updated")[
        "changes"
    ]["linkedin_url"]["to"] is None

    wrong_kind = auth_client.put(
        f"/api/companies/{company['id']}",
        json={"linkedin_url": "https://www.linkedin.com/in/wrong-kind"},
    )
    assert wrong_kind.status_code == 422
    assert "company page" in wrong_kind.text


def test_lead_duplicate_check_uses_normalized_url_and_allow_override(auth_client):
    company = _create_company(auth_client)
    suffix = _suffix()
    first = _create_lead(
        auth_client,
        company["id"],
        last=f"Dup One {suffix}",
        linkedin_url=f"https://www.linkedin.com/in/Phase4C-{suffix}/",
    )
    duplicate = auth_client.post(
        "/api/leads",
        json={
            "first_name": "Different",
            "last_name": f"Dup Two {suffix}",
            "designation": "Producer",
            "company_id": company["id"],
            "linkedin_url": f"http://linkedin.com/in/phase4c-{suffix}?trk=profile",
        },
    )
    assert duplicate.status_code == 409, duplicate.text
    check = duplicate.json()["detail"]["duplicate_check"]
    assert check["exact_matches"]
    assert "linkedin_url" in check["exact_matches"][0]["matched_fields"]

    allowed = auth_client.post(
        "/api/leads",
        json={
            "first_name": "Different",
            "last_name": f"Dup Three {suffix}",
            "designation": "Producer",
            "company_id": company["id"],
            "linkedin_url": f"https://www.linkedin.com/in/phase4c-{suffix}/",
            "allow_duplicate": True,
        },
    )
    assert allowed.status_code == 200, allowed.text
    assert _create_lead(
        auth_client,
        company["id"],
        last=f"Possible {suffix}",
        linkedin_url=f"https://www.linkedin.com/in/other-{suffix}",
    )
    assert first["id"] != allowed.json()["id"]


def test_company_duplicate_check_uses_normalized_url(auth_client):
    suffix = _suffix()
    _create_company(
        auth_client,
        name=f"Phase4C Company Duplicate {suffix}",
        linkedin_url=f"https://www.linkedin.com/company/phase4c-{suffix}/",
    )
    duplicate = auth_client.post(
        "/api/companies",
        json={
            "company_name": f"Phase4C Different Name {suffix}",
            "linkedin_url": f"http://linkedin.com/company/PHASE4C-{suffix}?trk=x",
        },
    )
    assert duplicate.status_code == 409, duplicate.text
    check = duplicate.json()["detail"]["duplicate_check"]
    assert "linkedin_url" in check["exact_matches"][0]["matched_fields"]


def test_cross_workspace_linkedin_duplicates_are_isolated():
    first = _new_workspace()
    second = _new_workspace()
    url = "https://www.linkedin.com/company/shared-phase4c"
    first_company = _create_company(
        first["client"],
        name="Shared Phase4C Company",
        linkedin_url=url,
    )
    second_company = _create_company(
        second["client"],
        name="Shared Phase4C Company",
        linkedin_url=url,
    )
    assert first_company["id"] != second_company["id"]
    first_duplicates = first["client"].get(
        "/api/companies/duplicates",
        params={"linkedin_url": url},
    ).json()
    second_duplicates = second["client"].get(
        "/api/companies/duplicates",
        params={"linkedin_url": url},
    ).json()
    assert [item["id"] for item in first_duplicates["exact_matches"]] == [
        first_company["id"]
    ]
    assert [item["id"] for item in second_duplicates["exact_matches"]] == [
        second_company["id"]
    ]


def test_invalid_urls_are_rejected_for_create_and_update(auth_client):
    company = _create_company(auth_client)
    invalid_lead_urls = [
        "https://www.linkedin.com.attacker.example/in/Alice",
        "https://evil.linkedin.com/in/Alice",
        "javascript:window.__xss=1",
        "data:text/html,hello",
        "https://user:pass@www.linkedin.com/in/Alice",
        "https://www.linkedin.com/company/acme",
    ]
    for value in invalid_lead_urls:
        response = auth_client.post(
            "/api/leads",
            json={
                "first_name": "Invalid",
                "last_name": _suffix(),
                "designation": "Producer",
                "company_id": company["id"],
                "linkedin_url": value,
            },
        )
        assert response.status_code == 422, (value, response.text)

    company_invalid = auth_client.post(
        "/api/companies",
        json={
            "company_name": f"Invalid Phase4C {_suffix()}",
            "linkedin_url": "https://www.linkedin.com/in/personal-not-company",
        },
    )
    assert company_invalid.status_code == 422
    assert "company page" in company_invalid.text


def test_csv_company_urls_are_normalized_validated_and_provenanced(auth_client):
    suffix = _suffix()
    valid_url = f"http://linkedin.com/company/Phase4C-CSV-{suffix}/?trk=profile"
    normalized = f"https://www.linkedin.com/company/Phase4C-CSV-{suffix}"
    csv_text = (
        "company_name,linkedin_url\n"
        f"Phase4C CSV Valid {suffix},{valid_url}\n"
        f"Phase4C CSV Invalid {suffix},https://www.linkedin.com.attacker.example/company/x\n"
    )
    preview = auth_client.post(
        "/api/import-export/import/companies?preview=true",
        files={"file": ("phase4c.csv", csv_text, "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()
    assert preview_data["failed_count"] == 1
    assert any(
        "linkedin_url" in message
        for item in preview_data["row_errors"]
        for message in item["errors"]
    )

    commit = auth_client.post(
        "/api/import-export/import/companies",
        files={"file": ("phase4c.csv", csv_text, "text/csv")},
    )
    assert commit.status_code == 200, commit.text
    data = commit.json()
    assert data["imported_count"] == 1
    assert data["failed_count"] == 1
    with SessionLocal() as db:
        imported = (
            db.query(Company)
            .filter(Company.company_name == f"Phase4C CSV Valid {suffix}")
            .one()
        )
        assert imported.linkedin_url == normalized
        provenance = (
            db.query(DataProvenance)
            .filter(
                DataProvenance.entity_type == "company",
                DataProvenance.entity_id == imported.id,
                DataProvenance.field_name == "linkedin_url",
            )
            .one()
        )
        assert provenance.source == "imported"
        assert provenance.updated_by_user_id is not None


def test_csv_intra_batch_duplicate_urls_are_detected(auth_client):
    suffix = _suffix()
    url = f"https://www.linkedin.com/company/phase4c-batch-{suffix}/"
    csv_text = (
        "company_name,linkedin_url\n"
        f"Phase4C Batch One {suffix},{url}\n"
        f"Phase4C Batch Two {suffix},http://linkedin.com/company/PHASE4C-BATCH-{suffix}?trk=x\n"
    )
    preview = auth_client.post(
        "/api/import-export/import/companies?preview=true",
        files={"file": ("batch.csv", csv_text, "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()
    assert preview_data["skipped_duplicates_count"] == 1
    assert preview_data["would_import_count"] == 1

    commit = auth_client.post(
        "/api/import-export/import/companies",
        files={"file": ("batch.csv", csv_text, "text/csv")},
    )
    assert commit.status_code == 200, commit.text
    data = commit.json()
    assert data["imported_count"] == 1
    assert data["skipped_duplicates_count"] == 1
    with SessionLocal() as db:
        imported = (
            db.query(Company)
            .filter(Company.company_name == f"Phase4C Batch One {suffix}")
            .one()
        )
        assert imported.linkedin_url == url.rstrip("/")


def test_csv_lead_urls_are_normalized_and_validated(auth_client):
    company = _create_company(auth_client, name=f"Phase4C CSV Leads {_suffix()}")
    suffix = _suffix()
    valid_url = f"http://linkedin.com/in/Phase4C-CSV-Lead-{suffix}/?trk=x"
    normalized = f"https://www.linkedin.com/in/Phase4C-CSV-Lead-{suffix}"
    csv_text = (
        "first_name,last_name,designation,company,linkedin_url\n"
        f"CSV,Valid {suffix},Producer,{company['company_name']},{valid_url}\n"
        f"CSV,Bad {suffix},Producer,{company['company_name']},https://www.linkedin.com/in.attacker.example/x\n"
    )
    response = auth_client.post(
        "/api/import-export/import/leads",
        files={"file": ("leads.csv", csv_text, "text/csv")},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["imported_count"] == 1
    assert data["failed_count"] == 1
    with SessionLocal() as db:
        imported = (
            db.query(Lead)
            .filter(Lead.last_name == f"Valid {suffix}")
            .one()
        )
        assert imported.linkedin_url == normalized
        provenance = (
            db.query(DataProvenance)
            .filter(
                DataProvenance.entity_type == "lead",
                DataProvenance.entity_id == imported.id,
                DataProvenance.field_name == "linkedin_url",
            )
            .one()
        )
        assert provenance.source == "imported"
        assert provenance.updated_by_user_id is not None


def test_membership_suspension_and_removal_clean_only_that_workspace_connection():
    first = _new_workspace()
    second = _new_workspace()
    target_user_id = _add_workspace_user(first["workspace_id"], role="Member")
    _add_workspace_user(
        second["workspace_id"],
        role="Member",
        user_id=target_user_id,
    )
    first_connection_id = _add_connection(
        first["workspace_id"],
        target_user_id,
        f"phase4c-subject-first-{_suffix()}",
    )
    second_connection_id = _add_connection(
        second["workspace_id"],
        target_user_id,
        f"phase4c-subject-second-{_suffix()}",
    )

    suspended = first["client"].patch(
        f"/api/workspaces/{first['workspace_id']}/members/{target_user_id}",
        json={"status": "suspended"},
    )
    assert suspended.status_code == 200, suspended.text
    with SessionLocal() as db:
        assert db.get(LinkedInConnection, first_connection_id) is None
        assert db.get(LinkedInConnection, second_connection_id) is not None
        audit = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == first["workspace_id"],
                AuditEvent.action == "linkedin.connection_cleaned_up",
            )
            .order_by(AuditEvent.id.desc())
            .first()
        )
        assert audit is not None
        metadata = json.loads(audit.metadata_json or "{}")
        assert metadata["reason"] == "membership_suspended"
        assert metadata["remote_revocation"] is False
        assert "synthetic-encrypted-token" not in (audit.metadata_json or "")

    reactivated = first["client"].patch(
        f"/api/workspaces/{first['workspace_id']}/members/{target_user_id}",
        json={"status": "active"},
    )
    assert reactivated.status_code == 200, reactivated.text
    with SessionLocal() as db:
        assert db.get(LinkedInConnection, first_connection_id) is None
        assert db.get(LinkedInConnection, second_connection_id) is not None

    replacement_id = _add_connection(
        first["workspace_id"],
        target_user_id,
        f"phase4c-subject-replacement-{_suffix()}",
    )
    removed = first["client"].delete(
        f"/api/workspaces/{first['workspace_id']}/members/{target_user_id}"
    )
    assert removed.status_code == 200, removed.text
    with SessionLocal() as db:
        assert db.get(LinkedInConnection, replacement_id) is None
        assert db.get(LinkedInConnection, second_connection_id) is not None
        audit = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.workspace_id == first["workspace_id"],
                AuditEvent.action == "linkedin.connection_cleaned_up",
            )
            .order_by(AuditEvent.id.desc())
            .first()
        )
        assert audit is not None
        metadata = json.loads(audit.metadata_json or "{}")
        assert metadata["reason"] == "membership_removed"
        assert metadata["remote_revocation"] is False
