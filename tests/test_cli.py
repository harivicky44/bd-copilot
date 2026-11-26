import os
import subprocess
import sys
import uuid
from pathlib import Path

from backend.app.auth.passwords import verify_password
from backend.app.database import SessionLocal
from backend.app.models.models import User


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _run_cli(email: str, password: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "backend.app.cli",
            "set-password",
            "--email",
            email,
            "--password-stdin",
        ],
        input=f"{password}\n",
        text=True,
        capture_output=True,
        cwd=PROJECT_ROOT,
        env=env,
    )


def test_cli_sets_password_once_and_refuses_overwrite():
    email = f"cli-{uuid.uuid4().hex}@example.test"
    password = "CLI-Only-Test-Password!2026"

    with SessionLocal() as db:
        user = User(name="CLI Test User", email=email, is_active=True)
        db.add(user)
        db.commit()
        user_id = user.id

    try:
        first = _run_cli(email, password)
        assert first.returncode == 0, first.stderr
        assert password not in first.stdout
        assert password not in first.stderr
        assert "$argon2id$" not in first.stdout
        assert "$argon2id$" not in first.stderr

        with SessionLocal() as db:
            user = db.get(User, user_id)
            first_hash = user.password_hash
            assert first_hash is not None
            assert first_hash.startswith("$argon2id$")
            assert verify_password(password, first_hash)

        second = _run_cli(email, "A-Different-Password!2026")
        assert second.returncode != 0
        assert "will not overwrite" in second.stderr
        assert password not in second.stderr

        with SessionLocal() as db:
            user = db.get(User, user_id)
            assert user.password_hash == first_hash
    finally:
        with SessionLocal() as db:
            user = db.query(User).filter(User.email == email).first()
            if user is not None:
                db.delete(user)
                db.commit()
