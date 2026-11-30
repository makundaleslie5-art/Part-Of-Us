from contextlib import contextmanager
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATABASE_PATH = DATA_DIR / "part_of_us.db"


@contextmanager
def get_connection():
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

                FOREIGN KEY (application_id)
                    REFERENCES applications(id),
                FOREIGN KEY (reviewed_by)
                    REFERENCES staff_users(id)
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

                FOREIGN KEY (application_id)
                    REFERENCES applications(id),
                FOREIGN KEY (recorded_by)
                    REFERENCES staff_users(id)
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

                FOREIGN KEY (application_id)
                    REFERENCES applications(id)
            );
        """)

    return DATABASE_PATH
