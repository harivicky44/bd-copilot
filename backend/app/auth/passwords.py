"""Password hashing and password-policy helpers.

Argon2id is provided by pwdlib's recommended PasswordHash configuration.
Plaintext passwords are never persisted or logged.
"""

from pwdlib import PasswordHash

from backend.app.config import settings


_password_hash = PasswordHash.recommended()

# Used only to keep timing reasonably consistent when an account does not exist,
# is locked, or has no local password. It is not a real account credential.
_DUMMY_PASSWORD_HASH = _password_hash.hash("not-a-real-account-password-2026")


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _password_hash.verify(password, password_hash)
    except Exception:
        return False


def verify_dummy_password(password: str) -> None:
    """Perform a verification against a dummy hash for timing consistency."""
    try:
        _password_hash.verify(password, _DUMMY_PASSWORD_HASH)
    except Exception:
        pass


def validate_password(password: str, email: str | None = None) -> None:
    """Raise ValueError if a new local password does not meet policy."""
    minimum = max(8, settings.PASSWORD_MIN_LENGTH)
    if len(password) < minimum:
        raise ValueError(f"Password must be at least {minimum} characters long.")
    if email and password.strip().lower() == email.strip().lower():
        raise ValueError("Password must not be the same as the email address.")
