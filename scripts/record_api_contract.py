"""Record the current FastAPI contract against an isolated temporary database.

Usage (from the project root):

    .venv\\Scripts\\python.exe scripts\\record_api_contract.py

Writes ``docs/openapi_baseline.json``. The real ``bd_copilot.db`` is not
opened or modified.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMP_DIR = Path(tempfile.mkdtemp(prefix="bd_copilot_contract_"))

os.environ["DATABASE_URL"] = f"sqlite:///{(TEMP_DIR / 'contract.db').as_posix()}"
os.environ["ENVIRONMENT"] = "test"
sys.path.insert(0, str(ROOT))

engine = None
try:
    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "backend" / "alembic.ini"))
    config.set_main_option(
        "script_location", str(ROOT / "backend" / "alembic")
    )
    config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.upgrade(config, "head")

    from backend.app.database import engine
    from backend.app.main import app

    schema = app.openapi()
    output_path = ROOT / "docs" / "openapi_baseline.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    operation_count = sum(len(operations) for operations in schema["paths"].values())
    print(f"Recorded {len(schema['paths'])} paths / {operation_count} operations")
    print(f"Written to {output_path}")
finally:
    if engine is not None:
        engine.dispose()
    shutil.rmtree(TEMP_DIR, ignore_errors=True)
