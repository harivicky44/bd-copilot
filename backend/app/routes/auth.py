"""Local email/password authentication and session lifecycle endpoints."""

import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_session, get_current_workspace
from backend.app.auth.passwords import verify_dummy_password, verify_password
from backend.app.auth.schemas import (
    AuthResponse,
    EmailChangeRequest,
    EmailVerificationConfirmRequest,
    EmailVerificationResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    MessageResponse,
    PasswordChangeRequest,
    PasswordChangeResponse,
    ResetPasswordRequest,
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
from backend.app.email.workflows import (
    EmailWorkflowError,
    confirm_password_reset,
    request_email_change,
    request_email_verification,
    request_password_reset,
    verify_email_token,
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


def _email_workflow_error(exc: EmailWorkflowError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": str(exc)},
    )


@router.post(
    "/email-verification/request",
    response_model=EmailVerificationResponse,
)
def request_email_verification_endpoint(
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    try:
        result = request_email_verification(db, user=session.user)
    except EmailWorkflowError as exc:
        raise _email_workflow_error(exc) from exc
    user = session.user
    return EmailVerificationResponse(
        status=result["status"],
        message=result["message"],
        email=user.pending_email or user.email,
        email_verified=user.email_verified_at is not None,
        pending_email=user.pending_email,
    )


@router.post(
    "/email-verification/confirm",
    response_model=EmailVerificationResponse,
)
def confirm_email_verification_endpoint(
    payload: EmailVerificationConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    login_throttle.hit(f"verify-token:{_client_key(request)}")
    try:
        result = verify_email_token(db, payload.token)
    except EmailWorkflowError as exc:
        raise _email_workflow_error(exc) from exc
    return EmailVerificationResponse(
        status="verified",
        message="Email address verified.",
        email=result["email"],
        email_verified=True,
        promoted=bool(result.get("promoted")),
    )


@router.post("/email-change/request", response_model=EmailVerificationResponse)
def request_email_change_endpoint(
    payload: EmailChangeRequest,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    try:
        result = request_email_change(
            db,
            user=session.user,
            new_email=payload.new_email,
            current_password=payload.current_password,
        )
    except EmailWorkflowError as exc:
        raise _email_workflow_error(exc) from exc
    return EmailVerificationResponse(
        status="queued",
        message=result["message"],
        email=session.user.email,
        email_verified=session.user.email_verified_at is not None,
        pending_email=result["pending_email"],
    )


@router.post("/password-reset/request", response_model=ForgotPasswordResponse)
def request_password_reset_endpoint(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_key = _client_key(request)
    login_throttle.hit(f"forgot:{client_key}")
    try:
        result = request_password_reset(db, email=payload.email)
    except EmailWorkflowError as exc:
        # Keep the public response neutral for rate-limited and disabled email
        # configurations only where no account information is exposed.
        raise _email_workflow_error(exc) from exc
    return ForgotPasswordResponse(
        status="success",
        message=result["message"],
    )


@router.post("/password-reset/confirm", response_model=MessageResponse)
def reset_password_endpoint(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    login_throttle.hit(f"reset-token:{_client_key(request)}")
    try:
        result = confirm_password_reset(
            db,
            token=payload.token,
            new_password=payload.new_password,
            confirm_password=payload.confirm_password,
        )
    except EmailWorkflowError as exc:
        raise _email_workflow_error(exc) from exc
    return MessageResponse(
        status="success",
        message=result["message"],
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
