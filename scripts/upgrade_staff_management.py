import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.database import get_connection, using_postgres


def upgrade():
    with get_connection() as connection:
        if using_postgres():
            result = connection.execute("""
                SELECT
                    to_regclass('public.staff_audit_log') AS audit_table,
                    to_regclass('public.idx_staff_audit_created') AS audit_index
            """).fetchone()

            if not result["audit_table"] or not result["audit_index"]:
                raise RuntimeError(
                    "Neon is missing the staff audit table or its index."
                )

            print("PASS: Neon staff audit table and index verified.")
            return

        connection.execute("""
            CREATE TABLE IF NOT EXISTS staff_audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                staff_user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id INTEGER,
                details TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (staff_user_id)
                    REFERENCES staff_users(id)
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_staff_audit_created
            ON staff_audit_log(created_at)
        """)

    print("Staff audit-trail migration completed successfully.")


if __name__ == "__main__":
    upgrade()
