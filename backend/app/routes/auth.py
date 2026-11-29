"""Local email/password authentication and session lifecycle endpoints."""

import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_session, get_current_workspace
from backend.app.auth.passwords import verify_dummy_password, verify_password
from backend.app.auth.schemas import (
    AuthResponse,
    LoginRequest,
    MessageResponse,
    PasswordChangeRequest,
    PasswordChangeResponse,
    SessionRevokeResponse,
    UserOut,
)
from backend.app.auth.sessions import (
    clear_auth_cookies,
    create_session,
    revoke_session,
    set_auth_cookies,
)
from backend.app.auth.throttle import login_throttle
from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.models import User, UserSession, utcnow
from backend.app.services.account_lifecycle import (
    AccountLifecycleError,
    change_password,
    revoke_other_sessions,
)


router = APIRouter(prefix="/auth", tags=["Authentication"])


def _generic_login_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password",
    )


def _client_key(request: Request) -> str:
    if request.client is None or not request.client.host:
        return "unknown"
    return request.client.host


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_key = _client_key(request)
    login_throttle.hit(client_key)

    user = (
        db.query(User)
        .filter(func.lower(User.email) == payload.email)
        .first()
    )
    now = utcnow()

    if user is None:
        verify_dummy_password(payload.password)
        raise _generic_login_error()

    if user.locked_until is not None and user.locked_until > now:
        # Perform a verification anyway so locked and unknown accounts do not
        # become trivially distinguishable by response timing.
        if user.password_hash:
            verify_password(payload.password, user.password_hash)
        else:
            verify_dummy_password(payload.password)
        raise _generic_login_error()

    if not user.password_hash:
        verify_dummy_password(payload.password)
        raise _generic_login_error()

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_count = (user.failed_login_count or 0) + 1
        if user.failed_login_count >= max(1, settings.LOGIN_MAX_FAILED_ATTEMPTS):
            user.locked_until = now + datetime.timedelta(
                minutes=max(1, settings.LOGIN_LOCKOUT_MINUTES)
            )
        db.commit()
        raise _generic_login_error()

    # Do not reveal whether a valid password belongs to an inactive account.
    if not user.is_active:
        raise _generic_login_error()

    login_throttle.reset(client_key)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    db.commit()

    session, session_token, csrf_token = create_session(db, user, request)
    set_auth_cookies(response, session_token, csrf_token, session.expires_at)
    response.headers["Cache-Control"] = "no-store"

    return AuthResponse(
        user=UserOut.model_validate(user),
        csrf_token=csrf_token,
        expires_at=session.expires_at,
    )


@router.get("/me", response_model=UserOut)
def current_user(
    response: Response,
    session: UserSession = Depends(get_current_session),
):
    response.headers["Cache-Control"] = "no-store"
    return UserOut.model_validate(session.user)


@router.post("/logout", response_model=MessageResponse)
def logout(
    response: Response,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    revoke_session(db, session)
    clear_auth_cookies(response)
    response.headers["Cache-Control"] = "no-store"
    return MessageResponse(status="success", message="Logged out.")


@router.post("/password", response_model=PasswordChangeResponse)
def change_local_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    client_key = _client_key(request)
    throttle_key = f"password-change:{session.user_id}:{client_key}"
    login_throttle.hit(throttle_key)
    try:
        change_password(
            db,
            user_id=session.user_id,
            current_password=payload.current_password,
            new_password=payload.new_password,
            confirm_password=payload.confirm_password,
        )
    except AccountLifecycleError as exc:
        message = str(exc)
        status_code = (
            status.HTTP_400_BAD_REQUEST
            if message == "Current password is incorrect."
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=status_code, detail=message) from exc

    login_throttle.reset(throttle_key)
    clear_auth_cookies(response)
    response.headers["Cache-Control"] = "no-store"
    return PasswordChangeResponse(
        status="success",
        message=(
            "Password changed. All sessions were signed out; sign in again with "
            "the new password."
        ),
        reauth_required=True,
    )


@router.post("/sessions/revoke-others", response_model=SessionRevokeResponse)
def revoke_other_active_sessions(
    response: Response,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    count = revoke_other_sessions(
        db,
        user_id=session.user_id,
        current_session_id=session.id,
    )
    response.headers["Cache-Control"] = "no-store"
    return SessionRevokeResponse(
        status="success",
        message=f"Signed out {count} other active session(s).",
        revoked_count=count,
    )


@router.post("/session/rotate", response_model=AuthResponse)
def rotate_session(
    request: Request,
    response: Response,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    user = ctx.user
    session = ctx.session
    new_session, session_token, csrf_token = create_session(db, user, request)
    if ctx.workspace is not None:
        new_session.active_workspace_id = ctx.workspace.id
        db.commit()
    revoke_session(db, session)
    set_auth_cookies(response, session_token, csrf_token, new_session.expires_at)
    response.headers["Cache-Control"] = "no-store"
    return AuthResponse(
        user=UserOut.model_validate(user),
        csrf_token=csrf_token,
        expires_at=new_session.expires_at,
    )
