import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import nutrition_app


class ClubTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        temp_path = Path(self.temp_dir.name)
        self.database_patches = [
            patch.object(nutrition_app, "LOGIN_DB_PATH", temp_path / "login.db"),
            patch.object(nutrition_app, "CLUBS_DB_PATH", temp_path / "clubs.db"),
            patch.object(nutrition_app, "MEMBERS_DB_PATH", temp_path / "members.db"),
            patch.object(
                nutrition_app, "LESSON_PLANS_DB_PATH", temp_path / "lesson_plans.db"
            ),
        ]
        for database_patch in self.database_patches:
            database_patch.start()
        nutrition_app.init_database()
        self.instructor = nutrition_app.create_user(
            "instructor.one", "safe-password-123", "instructor"
        )
        self.student = nutrition_app.create_user(
            "student.one", "safe-password-456", "student"
        )

    def tearDown(self):
        for database_patch in reversed(self.database_patches):
            database_patch.stop()
        self.temp_dir.cleanup()

    def test_club_and_membership_are_separate_and_invite_links_student(self):
        club = nutrition_app.create_club(self.instructor["id"], "Northside Karate")
        joined_club = nutrition_app.join_club(
            self.student["id"], club["invite_code"].lower()
        )

        self.assertEqual(joined_club["id"], club["id"])
        self.assertEqual(
            nutrition_app.get_instructor_club(self.instructor["id"])["members"][0][
                "username"
            ],
            self.student["username"],
        )
        self.assertEqual(
            nutrition_app.list_student_clubs(self.student["id"])[0]["name"],
            "Northside Karate",
        )
        member = nutrition_app.get_club_members(club["id"])[0]
        self.assertEqual(member["club_role"], "student")
        self.assertEqual(member["grade"], "10th Kyu")
        self.assertFalse(member["can_view_plans"])
        self.assertFalse(
            nutrition_app.get_club_access(self.student["id"], club["id"])[
                "can_view_plans"
            ]
        )

        with nutrition_app.get_connection(nutrition_app.LOGIN_DB_PATH) as connection:
            login_tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        with nutrition_app.get_connection(nutrition_app.CLUBS_DB_PATH) as connection:
            club_tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        with nutrition_app.get_connection(nutrition_app.MEMBERS_DB_PATH) as connection:
            member_tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        self.assertIn("users", login_tables)
        self.assertNotIn("clubs", login_tables)
        self.assertIn("clubs", club_tables)
        self.assertNotIn("memberships", club_tables)
        self.assertIn("memberships", member_tables)
        self.assertNotIn("users", club_tables)

    def test_one_instructor_can_only_create_one_club(self):
        nutrition_app.create_club(self.instructor["id"], "Northside Karate")

        with self.assertRaises(sqlite3.IntegrityError):
            nutrition_app.create_club(self.instructor["id"], "Second Club")

    def test_only_students_can_join_with_an_existing_invite(self):
        club = nutrition_app.create_club(self.instructor["id"], "Northside Karate")

        with self.assertRaises(ValueError):
            nutrition_app.join_club(self.instructor["id"], club["invite_code"])
        with self.assertRaises(ValueError):
            nutrition_app.join_club(self.student["id"], "00000000")

    def test_student_cannot_create_a_club(self):
        with self.assertRaises(ValueError):
            nutrition_app.create_club(self.student["id"], "Not Allowed Karate")


if __name__ == "__main__":
    unittest.main()
