import sqlite3
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import nutrition_app


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        temp_path = Path(self.temp_dir.name)
        self.login_database_path = temp_path / "login.db"
        self.clubs_database_path = temp_path / "clubs.db"
        self.legacy_database_path = temp_path / "legacy.db"
        self.database_patches = [
            patch.object(nutrition_app, "LOGIN_DB_PATH", self.login_database_path),
            patch.object(nutrition_app, "CLUBS_DB_PATH", self.clubs_database_path),
            patch.object(nutrition_app, "LEGACY_DB_PATH", self.legacy_database_path),
        ]
        for database_patch in self.database_patches:
            database_patch.start()
        nutrition_app.init_database()

    def tearDown(self):
        for database_patch in reversed(self.database_patches):
            database_patch.stop()
        self.temp_dir.cleanup()

    def test_password_is_hashed_and_student_can_sign_in(self):
        account = nutrition_app.create_user("student.one", "safe-password-123", "student")

        with nutrition_app.get_connection(nutrition_app.LOGIN_DB_PATH) as connection:
            stored_hash = connection.execute(
                "SELECT password_hash FROM users WHERE id = ?", (account["id"],)
            ).fetchone()["password_hash"]

        self.assertNotEqual(stored_hash, "safe-password-123")
        self.assertEqual(
            nutrition_app.authenticate_user(
                "STUDENT.ONE", "safe-password-123", "student"
            ),
            account,
        )

    def test_student_credentials_do_not_authenticate_as_instructor(self):
        nutrition_app.create_user("student.one", "safe-password-123", "student")

        self.assertIsNone(
            nutrition_app.authenticate_user(
                "student.one", "safe-password-123", "instructor"
            )
        )

    def test_full_name_username_with_spaces_can_sign_in(self):
        account = nutrition_app.create_user("  Thomas   White  ", "safe-password-123", "student")

        self.assertEqual(account["username"], "Thomas White")
        self.assertEqual(
            nutrition_app.authenticate_user(
                "Thomas   White", "safe-password-123", "student"
            ),
            account,
        )

    def test_usernames_are_unique_without_case_sensitivity(self):
        nutrition_app.create_user("Student.One", "safe-password-123", "student")

        with self.assertRaises(sqlite3.IntegrityError):
            nutrition_app.create_user("student.one", "another-password-456", "student")

    def test_session_token_is_opaque_and_can_be_revoked(self):
        account = nutrition_app.create_user("student.one", "safe-password-123", "student")
        token = nutrition_app.create_session(account["id"], "student")

        self.assertEqual(nutrition_app.get_session_user(token), account)
        with nutrition_app.get_connection(nutrition_app.LOGIN_DB_PATH) as connection:
            stored_token = connection.execute(
                "SELECT token_hash FROM sessions"
            ).fetchone()["token_hash"]
        self.assertNotEqual(stored_token, token)

        nutrition_app.delete_session(token)
        self.assertIsNone(nutrition_app.get_session_user(token))

    def test_existing_accounts_and_sessions_migrate_to_login_database(self):
        legacy_token = "previous-session-token"
        password = "safe-password-123"
        with nutrition_app.get_connection(self.legacy_database_path) as connection:
            connection.execute("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL
                )
            """)
            connection.execute(
                "INSERT INTO users VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)",
                (42, "legacy student", nutrition_app.hash_password(password), "student"),
            )
            connection.execute(
                "INSERT INTO sessions VALUES (?, ?, ?)",
                (hashlib.sha256(legacy_token.encode("ascii")).hexdigest(), 42, 4_000_000_000),
            )

        with patch.object(
            nutrition_app, "LOGIN_DB_PATH", Path(self.temp_dir.name) / "migrated-login.db"
        ):
            with patch.object(
                nutrition_app, "CLUBS_DB_PATH", Path(self.temp_dir.name) / "migrated-clubs.db"
            ):
                nutrition_app.init_database()
                self.assertEqual(
                    nutrition_app.authenticate_user(
                        "legacy student", password, "student"
                    )["id"],
                    42,
                )
                self.assertEqual(nutrition_app.get_session_user(legacy_token)["id"], 42)


if __name__ == "__main__":
    unittest.main()
