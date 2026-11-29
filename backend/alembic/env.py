from logging.config import fileConfig
import os
import sys
from sqlalchemy import engine_from_config
from sqlalchemy import pool
from alembic import context

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from backend.app.config import settings
from backend.app.database import Base, assert_database_url_is_safe
from backend.app.models.models import *

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """Return a driver-qualified URL for both app and Alembic configs.

    A raw ``postgresql://`` URL would select psycopg2, which is not part of the
    supported dependency set. Normalize it to the pinned psycopg 3 driver so a
    normal ``DATABASE_URL`` copied from a hosting provider works for migrations.
    """
    url = (config.get_main_option("sqlalchemy.url") or settings.DATABASE_URL).strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def run_migrations_offline() -> None:
    url = _database_url()
    assert_database_url_is_safe(url)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online() -> None:
    url = _database_url()
    assert_database_url_is_safe(url)
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = url
    engine_options = {}
    if url.startswith("sqlite"):
        engine_options["connect_args"] = {
            "check_same_thread": False,
            "timeout": max(0.0, settings.SQLITE_BUSY_TIMEOUT_MS / 1000),
        }
    else:
        engine_options["connect_args"] = {
            "connect_timeout": max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS),
        }
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        **engine_options,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=True,
        )

        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
