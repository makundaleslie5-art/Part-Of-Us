import getpass
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.database import get_connection, initialize_database
from app.core.security import hash_password


def main():
    initialize_database()

    with get_connection() as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM staff_users"
        ).fetchone()[0]

    if count:
        print("Administrator setup is locked: a staff account already exists.")
        print("Use an authorised account-management procedure instead.")
        return 1

    username = input("Choose administrator username: ").strip()

    if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", username):
        print("Use 3–40 characters: letters, numbers, dots, underscores or hyphens.")
        return 1

    password = getpass.getpass("Create password (minimum 14 characters): ")
    confirmation = getpass.getpass("Confirm password: ")

    if len(password) < 14:
        print("Password must contain at least 14 characters.")
        return 1

    if password != confirmation:
        print("Passwords do not match.")
        return 1

    hashed = hash_password(password)

    try:
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO staff_users (username, password_hash, is_active)
                VALUES (?, ?, 1)
                """,
                (username, hashed),
            )
    except Exception:
        print("Administrator creation failed. Check the database and try again.")
        return 1

    print("Administrator account created successfully.")
    print("You can now sign in at /staff/login.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
