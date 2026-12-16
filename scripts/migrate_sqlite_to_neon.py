import os
import sqlite3
from pathlib import Path

import psycopg
from psycopg import sql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SQLITE_PATH = ROOT / "data" / "part_of_us.db"

TABLES = [
    "applications",
    "staff_users",
    "application_reviews",
    "membership_fees",
    "members",
    "staff_audit_log",
]

load_dotenv(dotenv_path=ROOT / ".env")
DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise SystemExit("STOP: DATABASE_URL is missing.")

if not SQLITE_PATH.exists():
    raise SystemExit("STOP: SQLite database was not found.")

source = sqlite3.connect(
    f"file:{SQLITE_PATH}?mode=ro",
    uri=True
)
source.row_factory = sqlite3.Row

try:
    integrity = source.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    if integrity != "ok":
        raise RuntimeError("SQLite integrity check failed.")

    violations = source.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    if violations:
        raise RuntimeError("SQLite foreign-key violations found.")

    source_data = {}
    source_columns = {}

    for table in TABLES:
        columns = [
            row["name"]
            for row in source.execute(
                f'PRAGMA table_info("{table}")'
            ).fetchall()
        ]

        if not columns:
            raise RuntimeError(f"Missing SQLite table: {table}")

        source_columns[table] = columns

        source_data[table] = source.execute(
            f'SELECT * FROM "{table}" ORDER BY id'
        ).fetchall()

    print("PASS: SQLite source validated.")
    print("Source records:", sum(len(v) for v in source_data.values()))

    with psycopg.connect(
        DATABASE_URL,
        connect_timeout=20
    ) as target:

        with target.cursor() as cur:

            # Verify all destination tables are empty.
            for table in TABLES:
                cur.execute(
                    sql.SQL("SELECT COUNT(*) FROM {}").format(
                        sql.Identifier("public", table)
                    )
                )

                if cur.fetchone()[0] != 0:
                    raise RuntimeError(
                        f"STOP: Neon table {table} is not empty."
                    )

            # Verify column names and order before inserting.
            for table in TABLES:
                cur.execute("""
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = %s
                    ORDER BY ordinal_position
                """, (table,))

                target_columns = [
                    row[0] for row in cur.fetchall()
                ]

                if target_columns != source_columns[table]:
                    raise RuntimeError(
                        f"Column mismatch detected in {table}."
                    )

            print("PASS: Destination is empty.")
            print("PASS: All six table structures match.")

            # Transfer records in foreign-key-safe order.
            for table in TABLES:
                columns = source_columns[table]
                rows = source_data[table]

                if rows:
                    statement = sql.SQL(
                        "INSERT INTO {} ({}) VALUES ({})"
                    ).format(
                        sql.Identifier("public", table),
                        sql.SQL(", ").join(
                            sql.Identifier(c) for c in columns
                        ),
                        sql.SQL(", ").join(
                            sql.Placeholder() for _ in columns
                        )
                    )

                    cur.executemany(
                        statement,
                        [tuple(row) for row in rows]
                    )

                print(f"Transferred {table}: {len(rows)} records")

            # Verify every transferred row without displaying its contents.
            for table in TABLES:
                columns = source_columns[table]

                statement = sql.SQL(
                    "SELECT {} FROM {} ORDER BY id"
                ).format(
                    sql.SQL(", ").join(
                        sql.Identifier(c) for c in columns
                    ),
                    sql.Identifier("public", table)
                )

                cur.execute(statement)
                target_rows = cur.fetchall()

                original_rows = [
                    tuple(row) for row in source_data[table]
                ]

                if target_rows != original_rows:
                    raise RuntimeError(
                        f"Data verification failed for {table}."
                    )

                if len(target_rows) != len(original_rows):
                    raise RuntimeError(
                        f"Record count mismatch for {table}."
                    )

            # Synchronise identity sequences for future inserts.
            for table in TABLES:
                cur.execute(
                    sql.SQL("SELECT MAX(id) FROM {}").format(
                        sql.Identifier("public", table)
                    )
                )
                maximum_id = cur.fetchone()[0]

                cur.execute(
                    "SELECT setval("
                    "pg_get_serial_sequence(%s, 'id'), %s, %s"
                    ")",
                    (
                        f"public.{table}",
                        maximum_id if maximum_id is not None else 1,
                        maximum_id is not None
                    )
                )

            print("PASS: All records verified.")
            print("PASS: Identity sequences synchronised.")

    print("\nSUCCESS: Migration committed.")
    print("SQLite source remains unchanged.")

except Exception as exc:
    print("\nMIGRATION STOPPED.")
    print("Error type:", type(exc).__name__)
    print("Reason:", str(exc).splitlines()[0])
    print("The Neon transaction was rolled back if it had started.")
    raise

finally:
    source.close()
