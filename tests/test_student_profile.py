import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import nutrition_app


class StudentProfileTests(unittest.TestCase):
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
        self.student = nutrition_app.create_user(
            "profile student", "safe-password-123", "student"
        )

    def tearDown(self):
        for database_patch in reversed(self.database_patches):
            database_patch.stop()
        self.temp_dir.cleanup()

    def profile_payload(self):
        today = date.today()
        date_of_birth = date(
            today.year - 20, today.month, min(today.day, 28)
        ).isoformat()
        return {
            "height_cm": 170,
            "weight_kg": 65.5,
            "date_of_birth": date_of_birth,
            "mobile_number": "07700 900123",
            "mobile_country": "GB",
            "mobile_country_code": "+44",
            "email": "Student@example.com",
            "notifications_opt_in": True,
        }

    def test_profile_saves_and_calculates_age_from_date_of_birth(self):
        profile = nutrition_app.save_student_profile(
            self.student["id"], self.profile_payload()
        )

        self.assertEqual(
            profile["age"],
            nutrition_app.calculate_age(self.profile_payload()["date_of_birth"]),
        )
        self.assertEqual(profile["email"], "student@example.com")
        self.assertEqual(profile["height_cm"], 170)
        self.assertEqual(profile["mobile_number"], "07700900123")
        self.assertEqual(profile["mobile_country"], "GB")
        self.assertEqual(profile["mobile_country_code"], "+44")
        self.assertTrue(profile["notifications_opt_in"])

    def test_profile_migrates_existing_database_without_email_verification_column(self):
        with nutrition_app.get_connection(nutrition_app.LOGIN_DB_PATH) as connection:
            connection.execute("DROP TABLE student_profiles")
            connection.execute("""
                CREATE TABLE student_profiles (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    height_cm REAL NOT NULL,
                    weight_kg REAL NOT NULL,
                    date_of_birth TEXT NOT NULL,
                    mobile_number TEXT NOT NULL,
                    email TEXT NOT NULL COLLATE NOCASE,
                    notifications_opt_in INTEGER NOT NULL DEFAULT 0,
                    mobile_verified INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

        nutrition_app.init_database()
        profile = nutrition_app.save_student_profile(
            self.student["id"], self.profile_payload()
        )
        self.assertEqual(profile["email"], "student@example.com")
        self.assertEqual(profile["mobile_country"], "GB")
        self.assertEqual(profile["mobile_country_code"], "+44")
        self.assertNotIn("email_verified", profile)

    def test_profile_saves_local_mobile_number_with_selected_country(self):
        payload = self.profile_payload()
        payload.update(
            mobile_number="415 555 2671",
            mobile_country="US",
            mobile_country_code="+1",
        )
        profile = nutrition_app.save_student_profile(self.student["id"], payload)
        self.assertEqual(profile["mobile_number"], "4155552671")
        self.assertEqual(profile["mobile_country"], "US")
        self.assertEqual(profile["mobile_country_code"], "+1")

    def test_profile_rejects_future_birth_date_and_invalid_contact_formats(self):
        payload = self.profile_payload()
        payload["date_of_birth"] = date(date.today().year + 1, 1, 1).isoformat()
        with self.assertRaisesRegex(ValueError, "within the last 120 years"):
            nutrition_app.validate_student_profile(payload)

        for invalid_mobile in ("123", "1234567890123456", "07700-ABC"):
            payload = self.profile_payload()
            payload["mobile_number"] = invalid_mobile
            with self.subTest(mobile=invalid_mobile):
                with self.assertRaisesRegex(ValueError, "local mobile number"):
                    nutrition_app.validate_student_profile(payload)

        payload = self.profile_payload()
        payload["mobile_country_code"] = "+1"
        with self.assertRaisesRegex(ValueError, "Select your country"):
            nutrition_app.validate_student_profile(payload)

        for invalid_email in (
            "student",
            "student@example",
            "student..name@example.com",
            "student@-example.com",
        ):
            payload = self.profile_payload()
            payload["email"] = invalid_email
            with self.subTest(email=invalid_email):
                with self.assertRaisesRegex(ValueError, "valid email"):
                    nutrition_app.validate_student_profile(payload)

    def test_notification_preference_cannot_be_updated_before_profile_exists(self):
        with self.assertRaisesRegex(ValueError, "Complete your student profile"):
            nutrition_app.update_notification_preference(self.student["id"], True)

        nutrition_app.save_student_profile(self.student["id"], self.profile_payload())
        with self.assertRaises(ValueError):
            nutrition_app.update_notification_preference(self.student["id"], "yes")
        profile = nutrition_app.update_notification_preference(self.student["id"], False)
        self.assertFalse(profile["notifications_opt_in"])

if __name__ == "__main__":
    unittest.main()
