import os
import secrets
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException
from starlette.background import BackgroundTask
from starlette.responses import FileResponse

from app.core.database import DATABASE_PATH

router = APIRouter(tags=["Temporary Production Export"])

EXPORT_TOKEN_ENV = "PRODUCTION_EXPORT_TOKEN"


def production_uses_postgres():
    return bool(os.getenv("DATABASE_URL", "").strip())


def remove_backup(path: str):
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


@router.post("/internal/production-database-export")
async def export_production_database(
    export_token: str | None = Header(
        default=None,
        alias="X-Production-Export-Token",
    ),
):
    configured_token = os.getenv(EXPORT_TOKEN_ENV, "")

    # Fail closed when the temporary export credential is not configured.
    if len(configured_token) < 40:
        raise HTTPException(status_code=404, detail="Not found")

    if not export_token or not secrets.compare_digest(
        configured_token, export_token
    ):
        raise HTTPException(status_code=403, detail="Export not authorised")

    # This endpoint must never export the Neon/PostgreSQL database.
    if production_uses_postgres():
        raise HTTPException(
            status_code=409,
            detail="Production export is disabled for PostgreSQL",
        )

    database_path = Path(DATABASE_PATH)

    if not database_path.is_file():
        raise HTTPException(status_code=404, detail="Database unavailable")

    file_descriptor, backup_path = tempfile.mkstemp(
        prefix="part_of_us_production_",
        suffix=".db",
    )
    os.close(file_descriptor)

    try:
        source_uri = database_path.resolve().as_uri() + "?mode=ro"

        with closing(
            sqlite3.connect(source_uri, uri=True, timeout=30)
        ) as source:
            with closing(
                sqlite3.connect(backup_path, timeout=30)
            ) as destination:
                source.backup(destination)

                integrity = destination.execute(
                    "PRAGMA integrity_check"
                ).fetchone()

                if not integrity or integrity[0] != "ok":
                    raise RuntimeError("Backup integrity verification failed")

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"part_of_us_production_backup_{timestamp}.db"

        return FileResponse(
            path=backup_path,
            filename=filename,
            media_type="application/octet-stream",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate",
                "Pragma": "no-cache",
                "X-Content-Type-Options": "nosniff",
            },
            background=BackgroundTask(remove_backup, backup_path),
        )

    except HTTPException:
        remove_backup(backup_path)
        raise
    except Exception:
        remove_backup(backup_path)
        raise HTTPException(
            status_code=500,
            detail="Database export failed",
        )
