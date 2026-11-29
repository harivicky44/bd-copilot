"""Administrative CLI commands.

Includes first-owner bootstrap, operator account lifecycle commands and the
legacy local initial-password command. Passwords are read from a hidden prompt
(or a non-echoing stdin line for automation), never from command-line arguments.
"""

import argparse
import getpass
import json
import sys

from sqlalchemy import func, inspect, text
from sqlalchemy.exc import OperationalError

from backend.app.auth.passwords import hash_password, validate_password
from backend.app.backup.errors import BackupError, BackupValidationError
from backend.app.backup.service import BackupService, backup_capability_report
from backend.app.backup.storage import storage_description
from backend.app.database import ALEMBIC_HEAD, SessionLocal, engine
from backend.app.exports.errors import DataLifecycleError
from backend.app.exports.service import (
    cleanup_exports,
    export_status_summary,
)
from backend.app.services.data_lifecycle import (
    create_hold,
    execute_account_erasure,
    execute_workspace_deletion,
    list_holds,
    release_hold,
    cancel_account_deletion,
    workspace_deletion_preview,
    account_deletion_preview,
    deletion_status,
)
from backend.app.services.retention import (
    retention_status,
    run_retention,
    set_retention_policy,
)
from backend.app.email.transport import EmailConfigurationError
from backend.app.email.worker import run_worker
from backend.app.models.models import User, Workspace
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


def _safe_target_url(target: str) -> str:
    if "://" not in target:
        return target
    from sqlalchemy.engine import make_url

    try:
        url = make_url(target)
    except Exception as exc:
        raise BackupValidationError("The restore target URL is invalid.") from exc
    if url.password:
        raise BackupValidationError(
            "Do not put a database password in a command-line target URL. "
            "Use PGPASSWORD, .pgpass or the deployment secret store."
        )
    return target


def _backup_create(args) -> int:
    service = BackupService()
    manifest = service.create(
        backup_id=args.backup_id,
        label=args.label or "",
        backup_type=args.type,
        preserved=args.preserve,
    )
    print(f"Backup created and verified: {manifest.backup_id}")
    print(
        f"Database: {manifest.database_dialect}; "
        f"Alembic head: {manifest.alembic_head}; "
        f"plaintext bytes: {manifest.plaintext_size}; "
        f"encrypted bytes: {manifest.encrypted_size}"
    )
    print(
        f"Storage: {manifest.storage_backend}; "
        f"{storage_description(service.storage)}"
    )
    if not service.is_off_host:
        print(
            "WARNING: local filesystem backups are not independently off-host "
            "and do not satisfy disaster recovery by themselves."
        )
    else:
        print(
            "Storage independence is operator-verified; this command only verifies "
            "the configured destination."
        )
    return 0


def _backup_list(args) -> int:
    service = BackupService()
    manifests, errors = service.list_backups()
    if args.json:
        print(
            json.dumps(
                {
                    "storage_backend": service.storage.name,
                    "remote_capable_storage": service.is_off_host,
                    "off_host_verified": False,
                    "backups": [item.to_dict() for item in manifests],
                    "errors": errors,
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(
            f"Storage: {service.storage.name}; "
            f"{storage_description(service.storage)}"
        )
        if not manifests:
            print("No completed backups found.")
        for item in manifests:
            print(
                f"{item.backup_id}  {item.created_at}  {item.database_dialect}  "
                f"head={item.alembic_head}  bytes={item.encrypted_size}  "
                f"key={item.encryption_key_version}  "
                f"{'preserved' if item.preserved else item.backup_type}"
            )
        for error in errors:
            print(
                f"UNREADABLE {error['backup_id']}: {error['code']}",
                file=sys.stderr,
            )
    return 3 if errors else 0


def _backup_verify(args) -> int:
    service = BackupService()
    report = service.verify(args.backup_id)
    print(f"Backup verified: {report['backup_id']}")
    print(
        f"Artifact authentication and plaintext checksum passed; "
        f"{report['database_dialect']} head {report['alembic_head']}."
    )
    if not report["remote_capable_storage"]:
        print(
            "WARNING: this verifies a locally stored backup only; it is not "
            "independent off-host disaster recovery."
        )
    else:
        print(
            "This verifies the configured destination only; it does not prove "
            "independence from this host."
        )
    return 0


def _backup_restore(args) -> int:
    service = BackupService()
    target = _safe_target_url(args.target)
    report = service.restore(
        args.backup_id,
        target=target,
        confirm_target=args.confirm_target,
    )
    print(f"Backup restored: {report['backup_id']}")
    print(f"Target: {report['target']}")
    checks = report["checks"]
    if "foreign_key_check" in checks:
        foreign_keys = f"foreign key check {checks['foreign_key_check']}"
    else:
        foreign_keys = (
            f"{checks.get('foreign_key_count', 0)} foreign keys, "
            f"{checks.get('foreign_key_orphans', 0)} orphaned rows"
        )
    print(f"Alembic head: {checks.get('alembic_head')}; {foreign_keys}")
    print("Restore verification passed. Perform a controlled cutover and health checks.")
    return 0


def _backup_restore_verify(args) -> int:
    service = BackupService()
    url = (
        _safe_target_url(args.verification_database_url)
        if args.verification_database_url
        else None
    )
    report = service.restore_verify(
        args.backup_id,
        verification_database_url=url,
        drop_verification_database=not args.keep_target,
    )
    print(f"Restore verification passed: {report['backup_id']}")
    print(f"Target: {report['target']}")
    cleanup = report.get("cleanup") or {}
    if cleanup.get("attempted"):
        print(
            "Verification database cleanup: "
            + ("dropped" if cleanup.get("dropped") else "not dropped")
        )
        if cleanup.get("error"):
            print(f"Cleanup warning: {cleanup['error']}", file=sys.stderr)
    deps = report.get("encryption_dependencies") or {}
    absent = [name for name, available in deps.items() if not available]
    if absent:
        print(
            "Recovery dependency warning: not available in this environment: "
            + ", ".join(sorted(absent)),
            file=sys.stderr,
        )
    return 0


def _backup_prune(args) -> int:
    service = BackupService()
    report = service.prune(execute=args.execute)
    print(
        f"Backup pruning {report['mode']}: retention_days="
        f"{report['retention_days']} minimum_protected={report['minimum_protected']}"
    )
    if not report["candidates"]:
        print("No backups are eligible for pruning.")
    for item in report["candidates"]:
        verb = "deleted" if item.get("deleted") else "would delete"
        print(f"{verb}: {item['backup_id']}  created={item['created_at']}")
    for failure in report["failures"]:
        print(
            f"DELETE FAILED {failure['backup_id']}: {failure['code']}",
            file=sys.stderr,
        )
    if not args.execute:
        print("Dry run only. Re-run with --execute after reviewing this list.")
    return 3 if (report["failures"] or report["manifest_errors"]) else 0


def _backup_status() -> int:
    report = backup_capability_report()
    for key in sorted(report):
        value = report[key]
        if isinstance(value, bool):
            value = "yes" if value else "no"
        print(f"{key}: {value}")
    if report.get("local_only"):
        print(
            "WARNING: local filesystem storage is not independent off-host "
            "disaster recovery."
        )
    return 0


def backup_command(args) -> int:
    try:
        if args.backup_command == "create":
            return _backup_create(args)
        if args.backup_command == "list":
            return _backup_list(args)
        if args.backup_command == "verify":
            return _backup_verify(args)
        if args.backup_command == "restore":
            return _backup_restore(args)
        if args.backup_command == "restore-verify":
            return _backup_restore_verify(args)
        if args.backup_command == "prune":
            return _backup_prune(args)
        if args.backup_command == "status":
            return _backup_status()
    except BackupError as exc:
        _print_safe_error(f"{exc.code}: {exc}")
        return exc.exit_code
    except Exception:
        _print_safe_error(
            "Backup command failed unexpectedly; no sensitive details were printed."
        )
        return 1
    _print_safe_error("A backup subcommand is required.")
    return 2


def _exports_command(args) -> int:
    try:
        if args.exports_command == "status":
            report = export_status_summary()
            for key in sorted(report):
                print(f"{key}: {report[key]}")
            return 0
        if args.exports_command == "cleanup":
            if args.execute and not args.operator:
                _print_safe_error("Export cleanup requires an explicit --operator label.")
                return 2
            with SessionLocal() as db:
                report = cleanup_exports(
                    db,
                    execute=args.execute,
                    operator_label=args.operator,
                )
            print(f"Export cleanup {report['mode']}: {len(report['candidates'])} candidate(s)")
            for item in report["candidates"]:
                print(f"{item['action']}: {item['export_id']} ({item['scope']})")
            if not args.execute:
                print("Dry run only. Re-run with --execute after review.")
            return 0
    except DataLifecycleError as exc:
        _print_safe_error(f"{exc.code}: {exc}")
        return exc.exit_code
    return 2


def _retention_command(args) -> int:
    try:
        with SessionLocal() as db:
            if args.retention_command == "status":
                for item in retention_status(db):
                    state = "enabled" if item["enabled"] else "disabled"
                    print(
                        f"{item['category']}: {state}; days={item['retention_days']} "
                        f"minimum={item['minimum_retained']}"
                    )
                return 0
            if args.retention_command == "policy":
                result = set_retention_policy(
                    db,
                    category=args.category,
                    enabled=args.enable,
                    retention_days=args.days,
                    minimum_retained=args.minimum_retained,
                )
                print(
                    f"{result['category']}: enabled={result['enabled']} "
                    f"days={result['retention_days']} minimum={result['minimum_retained']}"
                )
                return 0
            if args.retention_command == "cleanup":
                if args.execute and not args.operator:
                    _print_safe_error(
                        "Retention execution requires an explicit --operator label."
                    )
                    return 2
                if args.category:
                    categories = [args.category]
                else:
                    categories = [
                        item["category"]
                        for item in retention_status(db)
                        if item["enabled"]
                    ]
                if not categories:
                    _print_safe_error("No retention categories are enabled.")
                    return 2
                for category in categories:
                    report = run_retention(
                        db,
                        category=category,
                        execute=args.execute,
                        operator_label=args.operator,
                        reason=args.reason,
                    )
                    print(json.dumps(report, sort_keys=True))
                if not args.execute:
                    print("Dry run only. Re-run with --execute after review.")
                return 0
    except (DataLifecycleError, ValueError) as exc:
        _print_safe_error(str(exc))
        return 2
    except BackupError as exc:
        _print_safe_error(f"{exc.code}: {exc}")
        return exc.exit_code
    except Exception:
        _print_safe_error("Retention command failed safely.")
        return 1
    return 2


def _hold_command(args) -> int:
    try:
        with SessionLocal() as db:
            if args.hold_command == "create":
                result = create_hold(
                    db,
                    scope=args.scope,
                    workspace_id=args.workspace_id,
                    user_id=args.user_id,
                    reason=args.reason,
                    operator_label=args.operator,
                )
                print(json.dumps(result, indent=2, sort_keys=True))
                return 0
            if args.hold_command == "release":
                result = release_hold(
                    db,
                    hold_id=args.hold_id,
                    operator_label=args.operator,
                    reason=args.reason,
                )
                print(json.dumps(result, indent=2, sort_keys=True))
                return 0
            if args.hold_command == "list":
                for item in list_holds(db, scope=args.scope):
                    print(json.dumps(item, sort_keys=True))
                return 0
    except DataLifecycleError as exc:
        _print_safe_error(f"{exc.code}: {exc}")
        return exc.exit_code
    except ValueError as exc:
        _print_safe_error(str(exc))
        return 2
    return 2


def _deletion_command(args) -> int:
    try:
        with SessionLocal() as db:
            if args.deletion_command == "preview":
                if args.scope == "workspace":
                    if args.workspace_id is None:
                        raise DataLifecycleError("Workspace ID is required.")
                    workspace = db.get(Workspace, args.workspace_id)
                    if workspace is None:
                        raise DataLifecycleError("Workspace not found.")
                    result = workspace_deletion_preview(db, workspace)
                else:
                    user = _user_for_deletion(db, args.email)
                    result = account_deletion_preview(db, user)
                print(json.dumps(result, indent=2, sort_keys=True))
                return 0
            if args.deletion_command == "status":
                result = deletion_status(
                    db,
                    scope=args.scope,
                    workspace_id=args.workspace_id,
                    user_id=_user_for_deletion(db, args.email).id
                    if args.email
                    else None,
                )
                print(json.dumps(result, indent=2, sort_keys=True))
                return 0
            if args.deletion_command == "execute-workspace":
                result = execute_workspace_deletion(
                    db,
                    workspace_id=args.workspace_id,
                    confirm_workspace_name=args.confirm_name,
                    operator_label=args.operator,
                    reason=args.reason,
                )
                print(json.dumps(result, indent=2, sort_keys=True))
                return 0
            if args.deletion_command == "execute-account":
                user = _user_for_deletion(db, args.email)
                result = execute_account_erasure(
                    db,
                    user_id=user.id,
                    confirm_email=args.confirm_email,
                    operator_label=args.operator,
                    reason=args.reason,
                )
                print(json.dumps(result, indent=2, sort_keys=True))
                return 0
            if args.deletion_command == "cancel-account":
                user = _user_for_deletion(db, args.email)
                result = cancel_account_deletion(
                    db,
                    user_id=user.id,
                    operator_label=args.operator,
                    reason=args.reason,
                )
                print(json.dumps(result, indent=2, sort_keys=True))
                return 0
    except DataLifecycleError as exc:
        _print_safe_error(f"{exc.code}: {exc}")
        return exc.exit_code
    except ValueError as exc:
        _print_safe_error(str(exc))
        return 2
    except Exception:
        _print_safe_error("Deletion command failed safely.")
        return 1
    return 2


def _user_for_deletion(db, email: str | None) -> User:
    if not email:
        raise DataLifecycleError("An account email is required.")
    user = (
        db.query(User)
        .filter(func.lower(User.email) == email.strip().lower())
        .first()
    )
    if user is None:
        raise DataLifecycleError("Account not found.")
    return user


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

    backup_parser = subparsers.add_parser(
        "backup",
        help="Create, verify, restore and prune encrypted database backups.",
    )
    backup_sub = backup_parser.add_subparsers(
        dest="backup_command", required=True
    )
    backup_create = backup_sub.add_parser(
        "create", help="Create and verify an encrypted backup."
    )
    backup_create.add_argument("--backup-id", default=None)
    backup_create.add_argument("--label", default="")
    backup_create.add_argument(
        "--type",
        choices=["manual", "scheduled", "incident"],
        default="manual",
    )
    backup_create.add_argument(
        "--preserve",
        action="store_true",
        help="Exclude this backup from configured retention pruning.",
    )
    backup_list = backup_sub.add_parser(
        "list", help="List completed backups using non-sensitive metadata."
    )
    backup_list.add_argument("--json", action="store_true")
    backup_verify = backup_sub.add_parser(
        "verify", help="Verify artifact integrity and decryption authentication."
    )
    backup_verify.add_argument("--backup-id", required=True)
    backup_restore = backup_sub.add_parser(
        "restore",
        help="Restore into a new, explicitly confirmed database or SQLite file.",
    )
    backup_restore.add_argument("--backup-id", required=True)
    backup_restore.add_argument(
        "--target",
        required=True,
        help="New SQLite path or PostgreSQL URL without an embedded password.",
    )
    backup_restore.add_argument(
        "--confirm-target",
        required=True,
        help="Exact target file name or database name.",
    )
    backup_restore_verify = backup_sub.add_parser(
        "restore-verify",
        help="Restore into a disposable target and verify the restored database.",
    )
    backup_restore_verify.add_argument("--backup-id", required=True)
    backup_restore_verify.add_argument(
        "--verification-database-url",
        default=None,
        help="Disposable PostgreSQL URL without an embedded password.",
    )
    backup_restore_verify.add_argument(
        "--keep-target",
        action="store_true",
        help="Keep the disposable PostgreSQL database for inspection.",
    )
    backup_prune = backup_sub.add_parser(
        "prune", help="Preview or execute owner-approved retention pruning."
    )
    backup_prune.add_argument(
        "--execute",
        action="store_true",
        help="Delete eligible backups. Without this flag pruning is a dry run.",
    )
    backup_sub.add_parser(
        "status", help="Show non-sensitive backup capability and configuration state."
    )

    exports_parser = subparsers.add_parser(
        "exports", help="Inspect or clean temporary export artifacts."
    )
    exports_sub = exports_parser.add_subparsers(
        dest="exports_command", required=True
    )
    exports_sub.add_parser("status", help="Show export capability state.")
    exports_cleanup = exports_sub.add_parser(
        "cleanup", help="Dry-run or delete expired/stale export artifacts."
    )
    exports_cleanup.add_argument("--execute", action="store_true")
    exports_cleanup.add_argument("--operator", default=None)

    retention_parser = subparsers.add_parser(
        "retention", help="Inspect or run default-disabled retention policies."
    )
    retention_sub = retention_parser.add_subparsers(
        dest="retention_command", required=True
    )
    retention_sub.add_parser("status", help="Show per-category retention policy state.")
    retention_policy = retention_sub.add_parser(
        "policy", help="Set one owner-approved retention policy."
    )
    retention_policy.add_argument("--category", required=True)
    retention_policy.add_argument("--days", type=int, default=None)
    retention_policy.add_argument("--minimum-retained", type=int, default=0)
    retention_group = retention_policy.add_mutually_exclusive_group(required=True)
    retention_group.add_argument("--enable", action="store_true")
    retention_group.add_argument("--disable", action="store_true")
    retention_cleanup = retention_sub.add_parser(
        "cleanup", help="Dry-run or execute enabled retention categories."
    )
    retention_cleanup.add_argument("--category", default=None)
    retention_cleanup.add_argument("--execute", action="store_true")
    retention_cleanup.add_argument("--operator", default=None)
    retention_cleanup.add_argument(
        "--reason", default="operator-approved retention cleanup"
    )

    hold_parser = subparsers.add_parser(
        "hold", help="Create, list or release application preservation holds."
    )
    hold_sub = hold_parser.add_subparsers(dest="hold_command", required=True)
    hold_create = hold_sub.add_parser("create", help="Create a preservation hold.")
    hold_create.add_argument("--scope", choices=["workspace", "account"], required=True)
    hold_create.add_argument("--workspace-id", type=int, default=None)
    hold_create.add_argument("--user-id", type=int, default=None)
    hold_create.add_argument("--reason", required=True)
    hold_create.add_argument("--operator", required=True)
    hold_list = hold_sub.add_parser("list", help="List preservation holds.")
    hold_list.add_argument("--scope", choices=["workspace", "account"], default=None)
    hold_release = hold_sub.add_parser("release", help="Release a preservation hold.")
    hold_release.add_argument("--hold-id", required=True)
    hold_release.add_argument("--operator", required=True)
    hold_release.add_argument("--reason", required=True)

    deletion_parser = subparsers.add_parser(
        "deletion", help="Preview, inspect or execute staged deletions."
    )
    deletion_sub = deletion_parser.add_subparsers(
        dest="deletion_command", required=True
    )
    deletion_preview = deletion_sub.add_parser("preview", help="Show deletion impact.")
    deletion_preview.add_argument("--scope", choices=["workspace", "account"], required=True)
    deletion_preview.add_argument("--workspace-id", type=int, default=None)
    deletion_preview.add_argument("--email", default=None)
    deletion_status_parser = deletion_sub.add_parser(
        "status", help="Show deletion request state."
    )
    deletion_status_parser.add_argument(
        "--scope", choices=["workspace", "account"], required=True
    )
    deletion_status_parser.add_argument("--workspace-id", type=int, default=None)
    deletion_status_parser.add_argument("--email", default=None)
    deletion_workspace = deletion_sub.add_parser(
        "execute-workspace",
        help="Permanently delete a workspace after the configured grace period.",
    )
    deletion_workspace.add_argument("--workspace-id", type=int, required=True)
    deletion_workspace.add_argument("--confirm-name", required=True)
    deletion_workspace.add_argument("--operator", required=True)
    deletion_workspace.add_argument("--reason", required=True)
    deletion_account = deletion_sub.add_parser(
        "execute-account",
        help="Erase/anonymize an account after the configured grace period.",
    )
    deletion_account.add_argument("--email", required=True)
    deletion_account.add_argument("--confirm-email", required=True)
    deletion_account.add_argument("--operator", required=True)
    deletion_account.add_argument("--reason", required=True)
    deletion_cancel_account = deletion_sub.add_parser(
        "cancel-account",
        help="Cancel a pending account deletion request and reactivate the account.",
    )
    deletion_cancel_account.add_argument("--email", required=True)
    deletion_cancel_account.add_argument("--operator", required=True)
    deletion_cancel_account.add_argument("--reason", required=True)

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
    if args.command == "backup":
        return backup_command(args)
    if args.command == "exports":
        return _exports_command(args)
    if args.command == "retention":
        return _retention_command(args)
    if args.command == "hold":
        return _hold_command(args)
    if args.command == "deletion":
        return _deletion_command(args)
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
