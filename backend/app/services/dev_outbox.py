"""Development-only invitation outbox.

In production this module must not be used. Invitation links and raw tokens
are written only to a local git-ignored file for development/test inspection;
the primary invitation table stores only token hashes.
"""

import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any

from backend.app.config import settings


_writer_lock = threading.Lock()
DEV_ENVIRONMENTS = {"development", "local", "test"}


def is_enabled() -> bool:
    return settings.ENVIRONMENT.lower() in DEV_ENVIRONMENTS


def outbox_path() -> Path:
    return Path(settings.DEV_OUTBOX_DIR) / "invitations.jsonl"


def email_outbox_path() -> Path:
    return Path(settings.DEV_OUTBOX_DIR) / "emails.jsonl"


def record_email(
    *,
    template_type: str,
    email: str,
    token: str,
    link: str,
    expires_at: str,
    user_id: int | None = None,
) -> str:
    """Write a development-only inspection record; never used in production."""
    if not is_enabled():
        raise RuntimeError("Development outbox is disabled outside development/test.")
    path = email_outbox_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    message_id = f"devmail_{uuid.uuid4().hex}"
    entry = {
        "message_id": message_id,
        "type": template_type,
        "email": email,
        "token": token,
        "link": link,
        "expires_at": expires_at,
        "user_id": user_id,
    }
    with _writer_lock:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return message_id


def read_emails() -> list[dict[str, Any]]:
    if not is_enabled():
        return []
    path = email_outbox_path()
    if not path.exists():
        return []
    messages = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            messages.append(json.loads(line))
    return messages


def latest_email_token(template_type: str, email: str) -> str | None:
    for message in reversed(read_emails()):
        if (
            message.get("type") == template_type
            and str(message.get("email", "")).lower() == email.lower()
        ):
            return message.get("token")
    return None


def record_invitation(
    *,
    invitation_id: int,
    workspace_id: int,
    email: str,
    role: str,
    token: str,
    expires_at: str,
    invited_by_user_id: int,
) -> str:
    if not is_enabled():
        raise RuntimeError("Development outbox is disabled outside development/test.")

    path = outbox_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    message_id = f"devmail_{uuid.uuid4().hex}"
    entry = {
        "message_id": message_id,
        "type": "workspace_invitation",
        "invitation_id": invitation_id,
        "workspace_id": workspace_id,
        "email": email,
        "role": role,
        "token": token,
        "expires_at": expires_at,
        "invited_by_user_id": invited_by_user_id,
    }

    with _writer_lock:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return message_id


def read_messages() -> list[dict[str, Any]]:
    if not is_enabled():
        return []
    path = outbox_path()
    if not path.exists():
        return []
    messages = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            messages.append(json.loads(line))
    return messages


def latest_token_for_invitation(invitation_id: int) -> str | None:
    for message in reversed(read_messages()):
        if message.get("invitation_id") == invitation_id:
            return message.get("token")
    return None


def clear() -> None:
    if not is_enabled():
        return
    path = outbox_path()
    if path.exists():
        path.unlink()
