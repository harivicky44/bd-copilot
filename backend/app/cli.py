"""Administrative CLI commands.

Includes first-owner bootstrap, operator account lifecycle commands and the
legacy local initial-password command. Passwords are read from a hidden prompt
(or a non-echoing stdin line for automation), never from command-line arguments.
"""

import argparse
import getpass
import sys

from sqlalchemy import func, inspect, text
from sqlalchemy.exc import OperationalError

from backend.app.auth.passwords import hash_password, validate_password
from backend.app.database import ALEMBIC_HEAD, SessionLocal, engine
from backend.app.email.transport import EmailConfigurationError
from backend.app.email.worker import run_worker
from backend.app.models.models import User
from backend.app.services.account_lifecycle import (
    AccountLifecycleError,
    BootstrapError,
    bootstrap_fresh_installation,
    deactivate_account,
    inspect_account,
    reactivate_account,
    reset_account_password,
)


def _database_ready() -> bool:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "users" not in tables or "alembic_version" not in tables:
        return False
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "password_hash" not in user_columns or "is_active" not in user_columns:
        return False
    try:
        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
    except Exception:
        return False
    return revision == ALEMBIC_HEAD


def _read_password(password_stdin: bool, *, confirm: bool = True) -> str:
    if password_stdin:
        value = sys.stdin.readline()
        if not value:
            raise ValueError("No password was provided on stdin.")
        return value.rstrip("\r\n")

    first = getpass.getpass("Password: ")
    if confirm:
        second = getpass.getpass("Confirm password: ")
        if first != second:
            raise ValueError("Passwords do not match.")
    return first


def _prompt_if_missing(value: str | None, label: str) -> str:
    if value and value.strip():
        return value.strip()
    entered = input(f"{label}: ").strip()
    if not entered:
        raise ValueError(f"{label} is required.")
    return entered


def _print_safe_error(message: str) -> None:
    print(message, file=sys.stderr)


def bootstrap(
    *,
    name: str | None,
    email: str | None,
    workspace: str | None,
    operator: str | None,
    reason: str,
    password_stdin: bool,
) -> int:
    if not _database_ready():
        _print_safe_error(
            "Database schema is not migrated to the required Alembic head."
        )
        return 2
    try:
        owner_name = _prompt_if_missing(name, "Owner name")
        owner_email = _prompt_if_missing(email, "Owner email")
        workspace_name = _prompt_if_missing(workspace, "Workspace name")
        operator_label = _prompt_if_missing(operator, "Operator attribution label")
        password = _read_password(password_stdin, confirm=not password_stdin)
        with SessionLocal() as db:
            result = bootstrap_fresh_installation(
                db,
                owner_name=owner_name,
                email=owner_email,
                workspace_name=workspace_name,
                password=password,
                operator_label=operator_label,
                reason=reason,
            )
    except (BootstrapError, ValueError, OperationalError) as exc:
        _print_safe_error(str(exc))
        return 2

    print(
        "First Owner bootstrap completed for "
        f"{result['email']} in workspace {result['workspace_id']}."
    )
    print("No password value was printed.")
    return 0


def set_password(email: str, password_stdin: bool = False) -> int:
    if not _database_ready():
        _print_safe_error(
            "Database schema is not migrated to the required Alembic head."
        )
        return 2

    normalized_email = email.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        _print_safe_error("A valid email address is required.")
        return 2

    with SessionLocal() as db:
        user = (
            db.query(User)
            .filter(func.lower(User.email) == normalized_email)
            .first()
        )
        if user is None:
            _print_safe_error("No user exists with that email address.")
            return 2
        if not user.is_active:
            _print_safe_error(
                "The user is inactive; activate the account before setting a password."
            )
            return 2
        if user.password_hash:
            _print_safe_error(
                "A password is already set for this user. "
                "This command will not overwrite it."
            )
            return 2

        try:
            password = _read_password(password_stdin)
            validate_password(password, user.email)
        except ValueError as exc:
            _print_safe_error(str(exc))
            return 2

        user.password_hash = hash_password(password)
        user.failed_login_count = 0
        user.locked_until = None
        db.commit()
        print(f"Password set for {user.email}. No password value was printed.")
        return 0


def inspect_user(email: str) -> int:
    if not _database_ready():
        _print_safe_error(
            "Database schema is not migrated to the required Alembic head."
        )
        return 2
    try:
        with SessionLocal() as db:
            status = inspect_account(db, email)
    except AccountLifecycleError as exc:
        _print_safe_error(str(exc))
        return 2
    print(f"User ID: {status['user_id']}")
    print(f"Name: {status['name']}")
    print(f"Email: {status['email']}")
    print(f"Active: {'yes' if status['is_active'] else 'no'}")
    print(f"Active sessions: {status['active_sessions']}")
    for membership in status["memberships"]:
        print(
            "Membership: "
            f"workspace_id={membership['workspace_id']} "
            f"role={membership['role']} status={membership['status']}"
        )
    return 0


def _operator_action(
    action: str,
    *,
    email: str,
    operator: str,
    reason: str,
    password_stdin: bool = False,
) -> int:
    if not _database_ready():
        _print_safe_error(
            "Database schema is not migrated to the required Alembic head."
        )
        return 2
    try:
        with SessionLocal() as db:
            if action == "deactivate":
                result = deactivate_account(
                    db,
                    email=email,
                    operator_label=operator,
                    reason=reason,
                )
            elif action == "reactivate":
                result = reactivate_account(
                    db,
                    email=email,
                    operator_label=operator,
                    reason=reason,
                )
            else:
                password = _read_password(password_stdin, confirm=not password_stdin)
                result = reset_account_password(
                    db,
                    email=email,
                    new_password=password,
                    operator_label=operator,
                    reason=reason,
                )
    except (AccountLifecycleError, ValueError, OperationalError) as exc:
        _print_safe_error(str(exc))
        return 2

    print(
        f"Account {result['status']} for {result['email']}. "
        f"Revoked sessions: {result.get('revoked_sessions', 0)}."
    )
    print("No password value was printed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m backend.app.cli",
        description="BD_Copilot administrative commands.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    bootstrap_parser = subparsers.add_parser(
        "bootstrap",
        help="Create the first Owner, workspace and Owner membership.",
    )
    bootstrap_parser.add_argument("--name", help="Initial Owner name.")
    bootstrap_parser.add_argument("--email", help="Initial Owner email.")
    bootstrap_parser.add_argument("--workspace", help="Initial workspace name.")
    bootstrap_parser.add_argument(
        "--operator",
        help="Operator attribution label for the security event.",
    )
    bootstrap_parser.add_argument(
        "--reason",
        default="initial production bootstrap",
        help="Reason recorded in the platform security event.",
    )
    bootstrap_parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read one password line from stdin for automation; never echoes.",
    )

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

    inspect_parser = subparsers.add_parser(
        "inspect-account",
        help="Inspect non-sensitive account status.",
    )
    inspect_parser.add_argument("--email", required=True)

    email_parser = subparsers.add_parser(
        "email-worker",
        help="Deliver queued transactional email; use --once for a single batch.",
    )
    email_parser.add_argument("--once", action="store_true")
    email_parser.add_argument("--limit", type=int, default=None)

    for command, help_text in (
        ("deactivate-account", "Deactivate an account and revoke its sessions."),
        ("reactivate-account", "Reactivate an account without restoring sessions."),
        (
            "reset-account-password",
            "Reset an account password and revoke all sessions.",
        ),
    ):
        command_parser = subparsers.add_parser(command, help=help_text)
        command_parser.add_argument("--email", required=True)
        command_parser.add_argument(
            "--operator",
            required=True,
            help="Operator attribution label; not an independent identity proof.",
        )
        command_parser.add_argument("--reason", required=True)
        if command == "reset-account-password":
            command_parser.add_argument(
                "--password-stdin",
                action="store_true",
                help="Read one password line from stdin for automation; never echoes.",
            )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "bootstrap":
        return bootstrap(
            name=args.name,
            email=args.email,
            workspace=args.workspace,
            operator=args.operator,
            reason=args.reason,
            password_stdin=args.password_stdin,
        )
    if args.command == "set-password":
        return set_password(args.email, password_stdin=args.password_stdin)
    if args.command == "inspect-account":
        return inspect_user(args.email)
    if args.command == "email-worker":
        try:
            return run_worker(once=args.once, limit=args.limit)
        except EmailConfigurationError as exc:
            _print_safe_error(str(exc))
            return 2
    if args.command == "deactivate-account":
        return _operator_action(
            "deactivate",
            email=args.email,
            operator=args.operator,
            reason=args.reason,
        )
    if args.command == "reactivate-account":
        return _operator_action(
            "reactivate",
            email=args.email,
            operator=args.operator,
            reason=args.reason,
        )
    if args.command == "reset-account-password":
        return _operator_action(
            "reset",
            email=args.email,
            operator=args.operator,
            reason=args.reason,
            password_stdin=args.password_stdin,
        )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
