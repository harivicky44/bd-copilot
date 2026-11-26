import datetime

from fastapi.testclient import TestClient

from backend.app.auth.passwords import verify_password
from backend.app.auth.sessions import hash_token
from backend.app.auth.throttle import login_throttle
from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models.models import Company, Lead, User, UserSession, utcnow


def _login(client, email, password):
    return client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )


def _latest_session():
    with SessionLocal() as db:
        return db.query(UserSession).order_by(UserSession.id.desc()).first()


def _user(user_id):
    with SessionLocal() as db:
        return db.get(User, user_id)


def test_successful_login_persists_session_and_does_not_return_session_token(client, sample_credentials):
    response = _login(client, sample_credentials["email"], sample_credentials["password"])
    assert response.status_code == 200
    data = response.json()
    assert data["user"]["email"] == sample_credentials["email"]
    csrf_token = data["csrf_token"]
    assert csrf_token
    assert client.cookies.get(settings.CSRF_COOKIE_NAME) == csrf_token
    assert "session_token" not in data
    assert "password_hash" not in response.text

    assert client.get("/api/auth/me").status_code == 200

    raw_session_token = client.cookies.get(settings.SESSION_COOKIE_NAME)
    assert raw_session_token
    assert raw_session_token not in response.text
    session = _latest_session()
    assert session is not None
    assert session.token_hash == hash_token(raw_session_token)
    assert session.token_hash != raw_session_token
    assert len(session.token_hash) == 64
    assert session.csrf_token_hash == hash_token(csrf_token)
    assert session.csrf_token_hash != csrf_token
    with SessionLocal() as db:
        stored_hashes = [row[0] for row in db.query(UserSession.token_hash).all()]
        assert raw_session_token not in stored_hashes

    user = _user(sample_credentials["user_id"])
    assert user.password_hash
    assert user.password_hash.startswith("$argon2id$")
    assert user.password_hash != sample_credentials["password"]
    assert verify_password(sample_credentials["password"], user.password_hash)


def test_incorrect_password_returns_generic_error(client, sample_credentials):
    response = _login(client, sample_credentials["email"], "definitely-the-wrong-password")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"

    unknown = _login(client, "unknown-user@example.test", "definitely-the-wrong-password")
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == "Invalid email or password"

    user = _user(sample_credentials["user_id"])
    assert user.failed_login_count == 1


def test_inactive_account_cannot_login(client, sample_credentials):
    with SessionLocal() as db:
        user = db.get(User, sample_credentials["user_id"])
        user.is_active = False
        db.commit()

    try:
        response = _login(client, sample_credentials["email"], sample_credentials["password"])
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password"
    finally:
        with SessionLocal() as db:
            user = db.get(User, sample_credentials["user_id"])
            user.is_active = True
            db.commit()


def test_repeated_failures_lock_the_account(client, sample_credentials):
    for _ in range(max(1, settings.LOGIN_MAX_FAILED_ATTEMPTS)):
        response = _login(client, sample_credentials["email"], "wrong-password")
        assert response.status_code == 401

    user = _user(sample_credentials["user_id"])
    assert user.failed_login_count >= settings.LOGIN_MAX_FAILED_ATTEMPTS
    assert user.locked_until is not None
    assert user.locked_until > utcnow()

    response = _login(client, sample_credentials["email"], sample_credentials["password"])
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


def test_login_throttle_limits_attempts(client, sample_credentials, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_THROTTLE_ATTEMPTS", 2)
    login_throttle.clear()
    try:
        assert _login(client, sample_credentials["email"], "wrong-password").status_code == 401
        assert _login(client, sample_credentials["email"], "wrong-password").status_code == 401
        response = _login(client, sample_credentials["email"], "wrong-password")
        assert response.status_code == 429
        assert "Too many login attempts" in response.json()["detail"]
    finally:
        login_throttle.clear()


def test_session_expiry_is_enforced(client, sample_credentials):
    assert _login(client, sample_credentials["email"], sample_credentials["password"]).status_code == 200
    session = _latest_session()
    assert session is not None
    with SessionLocal() as db:
        stored = db.get(UserSession, session.id)
        stored.expires_at = utcnow() - datetime.timedelta(seconds=1)
        db.commit()

    assert client.get("/api/auth/me").status_code == 401
    with SessionLocal() as db:
        stored = db.get(UserSession, session.id)
        assert stored.revoked_at is not None


def test_deactivating_user_revokes_existing_session(client, sample_credentials):
    assert _login(client, sample_credentials["email"], sample_credentials["password"]).status_code == 200
    session = _latest_session()
    assert session is not None
    with SessionLocal() as db:
        user = db.get(User, sample_credentials["user_id"])
        user.is_active = False
        db.commit()

    try:
        assert client.get("/api/auth/me").status_code == 401
        with SessionLocal() as db:
            stored = db.get(UserSession, session.id)
            assert stored.revoked_at is not None
    finally:
        with SessionLocal() as db:
            user = db.get(User, sample_credentials["user_id"])
            user.is_active = True
            db.commit()


def test_session_idle_expiry_is_enforced(client, sample_credentials):
    assert _login(client, sample_credentials["email"], sample_credentials["password"]).status_code == 200
    session = _latest_session()
    assert session is not None
    with SessionLocal() as db:
        stored = db.get(UserSession, session.id)
        stored.last_seen_at = utcnow() - datetime.timedelta(
            minutes=settings.SESSION_IDLE_MINUTES + 1
        )
        db.commit()

    assert client.get("/api/auth/me").status_code == 401
    with SessionLocal() as db:
        stored = db.get(UserSession, session.id)
        assert stored.revoked_at is not None


def test_logout_revokes_the_session(client, sample_credentials):
    login = _login(client, sample_credentials["email"], sample_credentials["password"])
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]
    session = _latest_session()
    assert session is not None

    response = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert response.status_code == 200
    assert client.cookies.get(settings.SESSION_COOKIE_NAME) is None
    assert client.get("/api/auth/me").status_code == 401

    with SessionLocal() as db:
        stored = db.get(UserSession, session.id)
        assert stored.revoked_at is not None


def test_csrf_token_is_required_for_unsafe_authenticated_requests(client, sample_credentials):
    login = _login(client, sample_credentials["email"], sample_credentials["password"])
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]

    assert client.post("/api/auth/logout").status_code == 403
    assert client.get("/api/auth/me").status_code == 200

    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_cookie_security_attributes(client, sample_credentials, monkeypatch):
    login = _login(client, sample_credentials["email"], sample_credentials["password"])
    assert login.status_code == 200
    cookies = login.headers.get_list("set-cookie")
    session_cookie = next(cookie for cookie in cookies if cookie.startswith(f"{settings.SESSION_COOKIE_NAME}="))
    csrf_cookie = next(cookie for cookie in cookies if cookie.startswith(f"{settings.CSRF_COOKIE_NAME}="))

    assert "HttpOnly" in session_cookie
    assert "SameSite=lax" in session_cookie
    assert "Path=/" in session_cookie
    assert "Secure" not in session_cookie
    assert "HttpOnly" not in csrf_cookie

    monkeypatch.setattr(settings, "SESSION_COOKIE_SECURE", True)
    secure_login = _login(client, sample_credentials["email"], sample_credentials["password"])
    assert secure_login.status_code == 200
    secure_cookies = secure_login.headers.get_list("set-cookie")
    secure_session = next(
        cookie for cookie in secure_cookies
        if cookie.startswith(f"{settings.SESSION_COOKIE_NAME}=")
    )
    assert "Secure" in secure_session


def test_unauthenticated_api_access_is_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/search?q=Framestore").status_code == 401
    assert client.get("/api/extension/status").status_code == 404

    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200


def test_workspace_write_requires_csrf_and_persists_owner_context(client, sample_credentials):
    login = _login(client, sample_credentials["email"], sample_credentials["password"])
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]

    company_id = client.get("/api/companies").json()[0]["id"]
    payload = {
        "first_name": "Slice",
        "last_name": "OneC",
        "company_id": company_id,
        "designation": "Producer",
    }
    assert client.post("/api/leads", json=payload).status_code == 403

    response = client.post(
        "/api/leads",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    lead_id = response.json()["id"]

    with SessionLocal() as db:
        lead = db.get(Lead, lead_id)
        assert lead is not None
        assert lead.workspace_id == 1
        assert lead.created_by_user_id == sample_credentials["user_id"]
        assert lead.owner_id == sample_credentials["user_id"]
        db.delete(lead)
        db.commit()



def test_session_rotation_revokes_the_old_token(auth_client):
    old_token = auth_client.cookies.get(settings.SESSION_COOKIE_NAME)
    assert old_token
    response = auth_client.post("/api/auth/session/rotate")
    assert response.status_code == 200

    new_token = auth_client.cookies.get(settings.SESSION_COOKIE_NAME)
    assert new_token
    assert new_token != old_token

    with SessionLocal() as db:
        old_session = db.query(UserSession).filter(UserSession.token_hash == hash_token(old_token)).first()
        new_session = db.query(UserSession).filter(UserSession.token_hash == hash_token(new_token)).first()
        assert old_session is not None and old_session.revoked_at is not None
        assert new_session is not None and new_session.revoked_at is None

    assert auth_client.get("/api/auth/me").status_code == 200

    with TestClient(app) as stale_client:
        stale_client.cookies.set(settings.SESSION_COOKIE_NAME, old_token)
        assert stale_client.get("/api/auth/me").status_code == 401
