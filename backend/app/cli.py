"""Administrative CLI commands.

Slice 1B intentionally exposes only the local password bootstrap command.
It never creates a default password and refuses to overwrite an existing hash.
"""

import argparse
import getpass
import sys

from sqlalchemy import func, inspect
from sqlalchemy.exc import OperationalError

from backend.app.auth.passwords import hash_password, validate_password
from backend.app.database import SessionLocal, engine
from backend.app.models.models import User


def _database_ready() -> bool:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "users" not in tables or "alembic_version" not in tables:
        return False
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    return "password_hash" in user_columns and "is_active" in user_columns


def _read_password(password_stdin: bool) -> str:
    if password_stdin:
        value = sys.stdin.readline()
        if not value:
            raise ValueError("No password was provided on stdin.")
        return value.rstrip("\r\n")

    first = getpass.getpass("Password: ")
    second = getpass.getpass("Confirm password: ")
    if first != second:
        raise ValueError("Passwords do not match.")
    return first


def set_password(email: str, password_stdin: bool = False) -> int:
    if not _database_ready():
        print(
            "Database schema is not migrated. Apply migrations to a verified copy first.",
            file=sys.stderr,
        )
        return 2

    normalized_email = email.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        print("A valid email address is required.", file=sys.stderr)
        return 2

    with SessionLocal() as db:
        user = (
            db.query(User)
            .filter(func.lower(User.email) == normalized_email)
            .first()
        )
        if user is None:
            print("No user exists with that email address.", file=sys.stderr)
            return 2
        if not user.is_active:
            print("The user is inactive; activate the account before setting a password.", file=sys.stderr)
            return 2
        if user.password_hash:
            print(
                "A password is already set for this user. "
                "This command will not overwrite it.",
                file=sys.stderr,
            )
            return 2

        try:
            password = _read_password(password_stdin)
            validate_password(password, user.email)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2

        user.password_hash = hash_password(password)
        user.failed_login_count = 0
        user.locked_until = None
        db.commit()
        print(f"Password set for {user.email}. No password value was printed.")
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m backend.app.cli",
        description="BD_Copilot administrative commands.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    password_parser = subparsers.add_parser(
        "set-password",
        help="Set the initial local password for an existing user.",
    )
    password_parser.add_argument("--email", required=True, help="Existing user email.")
    password_parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read one password line from stdin (for automation); no echo is performed.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "set-password":
        try:
            return set_password(args.email, password_stdin=args.password_stdin)
        except OperationalError:
            print(
                "Database error while setting the password. "
                "Verify that the migrated schema is being used.",
                file=sys.stderr,
            )
            return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
