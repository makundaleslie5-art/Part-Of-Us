from contextlib import contextmanager
from pathlib import Path
import os
import re
import sqlite3

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATABASE_PATH = DATA_DIR / "part_of_us.db"

load_dotenv(dotenv_path=PROJECT_ROOT / ".env")


def using_postgres():
    return bool(os.getenv("DATABASE_URL", "").strip())


class HybridRow(dict):
    """Supports both row['column'] and row[0] access."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


def postgres_row_factory(cursor):
    if cursor.description is None:
        return lambda row: row

    columns = [column.name for column in cursor.description]

    def make_row(row):
        return HybridRow(zip(columns, row))

    return make_row


class PostgresConnectionAdapter:
    """Keeps existing application SQL compatible with Psycopg."""

    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, parameters=()):
        statement = sql.strip()

        if statement.upper() == "BEGIN IMMEDIATE":
            return self.connection.execute(
                "SELECT pg_advisory_xact_lock(741852963)"
            )

        sql = sql.replace("?", "%s")
        sql = re.sub(r"\bLIKE\b", "ILIKE", sql, flags=re.IGNORECASE)
        return self.connection.execute(sql, parameters)

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()


@contextmanager
def get_connection():
    if using_postgres():
        import psycopg

        raw_connection = psycopg.connect(
            os.environ["DATABASE_URL"],
            row_factory=postgres_row_factory,
        )
        connection = PostgresConnectionAdapter(raw_connection)
    else:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(DATABASE_PATH)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database():
    if using_postgres():
        required_tables = {
            "applications",
            "staff_users",
            "application_reviews",
            "membership_fees",
            "members",
            "staff_audit_log",
        }

        with get_connection() as connection:
            rows = connection.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_type = 'BASE TABLE'
                """
            ).fetchall()

            existing_tables = {row["table_name"] for row in rows}
            missing_tables = required_tables - existing_tables

            if missing_tables:
                raise RuntimeError(
                    "Neon database is missing required tables: "
                    + ", ".join(sorted(missing_tables))
                )

        print("PASS: Neon PostgreSQL database and six required tables verified.")
        return "postgresql"

    with get_connection() as connection:
        connection.execute("PRAGMA journal_mode = WAL")

        connection.executescript("""
            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reference_number TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                preferred_name TEXT,
                date_of_birth TEXT,
                age INTEGER,
                phone TEXT,
                email TEXT,
                county TEXT,
                subcounty TEXT,
                ward TEXT,
                residence TEXT,
                occupation TEXT,
                membership_category TEXT NOT NULL
                    CHECK (membership_category IN (
                        'ordinary', 'associate', 'honorary', 'other'
                    )),
                other_category TEXT,
                interests TEXT,
                skills TEXT,
                participation_areas TEXT,
                accessibility_support TEXT,
                declaration_accepted INTEGER NOT NULL DEFAULT 0
                    CHECK (declaration_accepted IN (0, 1)),
                declaration_name TEXT,
                declaration_date TEXT,
                communication_consent INTEGER
                    CHECK (communication_consent IN (0, 1)),
                media_consent INTEGER
                    CHECK (media_consent IN (0, 1)),
                application_status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (application_status IN (
                        'pending', 'approved',
                        'more_information', 'not_approved'
                    )),
                submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_applications_status
            ON applications(application_status);

            CREATE INDEX IF NOT EXISTS idx_applications_submitted
            ON applications(submitted_at);

            CREATE TABLE IF NOT EXISTS staff_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS application_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                application_id INTEGER NOT NULL,
                reviewed_by INTEGER NOT NULL,
                decision TEXT NOT NULL
                    CHECK (decision IN (
                        'approved', 'more_information', 'not_approved'
                    )),
                remarks TEXT,
                reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (application_id) REFERENCES applications(id),
                FOREIGN KEY (reviewed_by) REFERENCES staff_users(id)
            );

            CREATE TABLE IF NOT EXISTS membership_fees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                application_id INTEGER NOT NULL UNIQUE,
                amount REAL NOT NULL DEFAULT 200.00,
                payment_status TEXT NOT NULL DEFAULT 'not_received'
                    CHECK (payment_status IN (
                        'received', 'not_received', 'not_applicable'
                    )),
                payment_date TEXT,
                payment_reference TEXT,
                recorded_by INTEGER,
                recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (application_id) REFERENCES applications(id),
                FOREIGN KEY (recorded_by) REFERENCES staff_users(id)
            );

            CREATE TABLE IF NOT EXISTS members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                application_id INTEGER NOT NULL UNIQUE,
                membership_number TEXT NOT NULL UNIQUE,
                membership_category TEXT NOT NULL,
                date_registered TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                member_notified INTEGER NOT NULL DEFAULT 0
                    CHECK (member_notified IN (0, 1)),
                notification_date TEXT,
                FOREIGN KEY (application_id) REFERENCES applications(id)
            );
        """)

    return DATABASE_PATH
