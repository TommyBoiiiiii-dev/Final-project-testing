import http.cookiejar
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import nutrition_app


class QuietKarateClubHandler(nutrition_app.KarateClubHandler):
    def log_message(self, format_string, *args):
        pass


class ClubFeatureTests(unittest.TestCase):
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
            patch.object(nutrition_app, "LESSON_PLAN_DIR", temp_path / "lesson-plans"),
        ]
        for database_patch in self.database_patches:
            database_patch.start()
        nutrition_app.init_database()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietKarateClubHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

        self.instructor_client = self.client()
        _, result, _ = self.request(
            self.instructor_client,
            "/api/instructors",
            {
                "username": "club instructor",
                "password": "instructor-password-123",
            },
        )
        self.instructor = result["user"]
        _, result, _ = self.request(
            self.instructor_client,
            "/api/instructor/club",
            {"name": "Northside Karate"},
        )
        self.club = result["club"]

        self.student_client = self.client()
        _, result, _ = self.request(
            self.student_client,
            "/api/students",
            {"username": "club student", "password": "student-password-123"},
        )
        self.student = result["user"]
        self.request(
            self.student_client,
            "/api/student/clubs/join",
            {"invite_code": self.club["invite_code"]},
        )

        self.other_client = self.client()
        self.request(
            self.other_client,
            "/api/students",
            {"username": "other student", "password": "student-password-123"},
        )

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        for database_patch in reversed(self.database_patches):
            database_patch.stop()
        self.temp_dir.cleanup()

    def client(self):
        cookies = http.cookiejar.CookieJar()
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))

    def request(self, client, path, payload=None, body=None, headers=None, method=None):
        request_headers = dict(headers or {})
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.base_url + path,
            data=body,
            headers=request_headers,
            method=method,
        )
        try:
            response = client.open(request)
        except urllib.error.HTTPError as error:
            response = error
        raw_body = response.read()
        if response.headers.get_content_type() == "application/json":
            raw_body = json.loads(raw_body)
        return response.code, raw_body, response.headers

    def upload_request(self, filename, contents):
        boundary = "test-boundary"
        body = b"".join(
            (
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\nLesson 1\r\n".encode(),
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"description\"\r\n\r\nFootwork practice\r\n".encode(),
                (
                    f"--{boundary}\r\nContent-Disposition: form-data; "
                    f"name=\"file\"; filename=\"{filename}\"\r\n"
                    "Content-Type: application/octet-stream\r\n\r\n"
                ).encode(),
                contents,
                f"\r\n--{boundary}--\r\n".encode(),
            )
        )
        return self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/lesson-plans",
            body=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )

    def test_instructor_can_add_edit_and_delete_club_events(self):
        event_payload = {
            "title": "Saturday training",
            "description": "Bring sparring equipment.",
            "starts_at": "2026-12-26T10:00",
            "ends_at": "2026-12-26T11:30",
            "location": "Main dojo",
        }
        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/events",
            event_payload,
        )
        self.assertEqual(status, 201)
        event_id = result["event"]["id"]

        status, result, _ = self.request(
            self.student_client, f"/api/clubs/{self.club['id']}/events"
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["events"][0]["title"], "Saturday training")

        edited_payload = {
            **event_payload,
            "title": "Updated Saturday training",
            "starts_at": "2026-12-26T10:30",
        }
        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/events/{event_id}",
            edited_payload,
            method="PUT",
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["event"]["title"], "Updated Saturday training")

        status, result, _ = self.request(
            self.student_client,
            f"/api/clubs/{self.club['id']}/events/{event_id}",
            method="DELETE",
        )
        self.assertEqual(status, 403)

        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/events/{event_id}",
            method="DELETE",
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["message"], "Event deleted.")

    def test_club_instructor_assigns_fixed_karate_ranks_and_member_access(self):
        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/members",
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["grades"], list(nutrition_app.KARATE_GRADES))
        self.assertEqual(result["members"][0]["grade"], "10th Kyu")

        status, _, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/grades",
            {"grade": "9th Kyu"},
        )
        self.assertEqual(status, 404)

        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/members/{self.student['id']}",
            {
                "club_role": "coach",
                "grade": "10th Kyu",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["member"]["grade"], "10th Kyu")
        self.assertEqual(result["member"]["club_role"], "coach")

        status, _, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/members/{self.student['id']}",
            {
                "club_role": "student",
                "grade": "Brown belt",
            },
        )
        self.assertEqual(status, 400)

        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/members/{self.student['id']}",
            {
                "club_role": "instructor",
                "grade": "10th Dan",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["member"]["club_role"], "instructor")

        status, result, _ = self.request(
            self.student_client,
            f"/api/clubs/{self.club['id']}/members",
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["members"][0]["grade"], "10th Dan")
    def test_personal_events_are_private_and_do_not_change_club_events(self):
        event_payload = {
            "title": "Instructor personal event",
            "description": "",
            "starts_at": "2026-12-26T10:00",
            "ends_at": "2026-12-26T11:00",
            "location": "",
        }
        status, result, _ = self.request(
            self.instructor_client,
            "/api/personal-events",
            event_payload,
        )
        self.assertEqual(status, 201)
        instructor_event_id = result["event"]["id"]

        status, result, _ = self.request(
            self.student_client, "/api/personal-events"
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["events"], [])

        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/events",
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["events"], [])

        student_payload = {
            **event_payload,
            "title": "Student personal event",
        }
        status, result, _ = self.request(
            self.student_client, "/api/personal-events", student_payload
        )
        self.assertEqual(status, 201)
        student_event_id = result["event"]["id"]

        status, result, _ = self.request(
            self.instructor_client, "/api/personal-events"
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            [event["title"] for event in result["events"]],
            ["Instructor personal event"],
        )

        status, _, _ = self.request(
            self.instructor_client,
            f"/api/personal-events/{student_event_id}",
            {**student_payload, "title": "Changed by instructor"},
            method="PUT",
        )
        self.assertEqual(status, 404)

        status, result, _ = self.request(
            self.student_client,
            f"/api/personal-events/{student_event_id}",
            {**student_payload, "title": "Updated personal event"},
            method="PUT",
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["event"]["title"], "Updated personal event")

        status, _, _ = self.request(
            self.student_client,
            f"/api/personal-events/{instructor_event_id}",
            method="DELETE",
        )
        self.assertEqual(status, 404)

        status, _, _ = self.request(
            self.student_client,
            f"/api/personal-events/{student_event_id}",
            method="DELETE",
        )
        self.assertEqual(status, 200)

    def test_lesson_plan_access_follows_member_role(self):
        status, _, _ = self.request(
            self.student_client, f"/api/clubs/{self.club['id']}/lesson-plans"
        )
        self.assertEqual(status, 403)

        status, result, _ = self.upload_request("kata-plan.pdf", b"%PDF-1.7 sample")
        self.assertEqual(status, 201)
        plan_id = result["plan"]["id"]

        status, _, _ = self.request(
            self.student_client, f"/api/lesson-plans/{plan_id}/download"
        )
        self.assertEqual(status, 403)

        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/members/{self.student['id']}",
            {"club_role": "coach"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["member"]["club_role"], "coach")
        self.assertTrue(result["member"]["can_view_plans"])

        status, result, _ = self.request(
            self.student_client, f"/api/clubs/{self.club['id']}/lesson-plans"
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["plans"][0]["original_filename"], "kata-plan.pdf")

        status, contents, headers = self.request(
            self.student_client, f"/api/lesson-plans/{plan_id}/download"
        )
        self.assertEqual(status, 200)
        self.assertEqual(contents, b"%PDF-1.7 sample")
        self.assertIn("attachment", headers["Content-Disposition"])

        status, result, _ = self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/members/{self.student['id']}",
            {"club_role": "instructor"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(result["member"]["can_view_plans"])

        status, _, _ = self.request(
            self.student_client,
            f"/api/clubs/{self.club['id']}/lesson-plans",
        )
        self.assertEqual(status, 200)

        self.request(
            self.instructor_client,
            f"/api/clubs/{self.club['id']}/members/{self.student['id']}",
            {"club_role": "student"},
        )
        status, _, _ = self.request(
            self.student_client, f"/api/clubs/{self.club['id']}/lesson-plans"
        )
        self.assertEqual(status, 403)

    def test_lesson_plan_upload_rejects_mismatched_and_unsupported_files(self):
        status, result, _ = self.upload_request("notes.pdf", b"not a PDF")
        self.assertEqual(status, 400)
        self.assertIn("does not match", result["error"])

        status, result, _ = self.upload_request("script.exe", b"%PDF-1.7 sample")
        self.assertEqual(status, 400)
        self.assertIn("PDF, DOCX, or PPTX", result["error"])

    def test_lesson_plan_upload_accepts_word_and_powerpoint_documents(self):
        for filename, office_entry in (
            ("plan.docx", "word/document.xml"),
            ("plan.pptx", "ppt/presentation.xml"),
        ):
            package = io.BytesIO()
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr(office_entry, "<document/>")
            with self.subTest(filename=filename):
                status, result, _ = self.upload_request(filename, package.getvalue())
                self.assertEqual(status, 201)
                self.assertEqual(result["plan"]["original_filename"], filename)

    def test_instructor_accounts_always_have_a_personal_student_view(self):
        self.assertCountEqual(self.instructor["roles"], ["instructor", "student"])
        status, result, _ = self.request(
            self.instructor_client, "/api/switch-role", {"role": "student"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["user"]["role"], "student")


class ClubDatabaseMigrationTests(unittest.TestCase):
    def test_existing_memberships_and_lesson_plans_move_to_separate_databases(self):
        with tempfile.TemporaryDirectory() as directory:
            temp_path = Path(directory)
            patches = [
                patch.object(nutrition_app, "LOGIN_DB_PATH", temp_path / "login.db"),
                patch.object(nutrition_app, "CLUBS_DB_PATH", temp_path / "clubs.db"),
                patch.object(nutrition_app, "MEMBERS_DB_PATH", temp_path / "members.db"),
                patch.object(
                    nutrition_app,
                    "LESSON_PLANS_DB_PATH",
                    temp_path / "lesson_plans.db",
                ),
            ]
            for database_patch in patches:
                database_patch.start()
            try:
                with nutrition_app.get_connection(nutrition_app.CLUBS_DB_PATH) as connection:
                    connection.execute("""
                        CREATE TABLE clubs (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            instructor_id INTEGER NOT NULL UNIQUE,
                            name TEXT NOT NULL,
                            invite_code TEXT NOT NULL UNIQUE,
                            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                        )
                    """)
                    connection.execute("""
                        CREATE TABLE memberships (
                            student_id INTEGER NOT NULL,
                            club_id INTEGER NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
                            joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                            PRIMARY KEY (student_id, club_id)
                        )
                    """)
                    connection.execute("""
                        CREATE TABLE lesson_plans (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            club_id INTEGER NOT NULL,
                            title TEXT NOT NULL,
                            description TEXT NOT NULL DEFAULT '',
                            original_filename TEXT NOT NULL,
                            storage_key TEXT NOT NULL UNIQUE,
                            media_type TEXT NOT NULL,
                            created_by INTEGER NOT NULL,
                            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                        )
                    """)
                    connection.execute(
                        "INSERT INTO clubs (instructor_id, name, invite_code) "
                        "VALUES (1, 'Existing club', 'ABCD1234')"
                    )
                    connection.execute(
                        "INSERT INTO memberships (student_id, club_id) VALUES (2, 1)"
                    )
                    connection.execute(
                        """
                        INSERT INTO lesson_plans (
                            club_id, title, original_filename, storage_key,
                            media_type, created_by
                        ) VALUES (1, 'Existing plan', 'plan.pdf', ?, 'application/pdf', 1)
                        """,
                        ("a" * 32 + ".pdf",),
                    )

                nutrition_app.init_database()
                with nutrition_app.get_connection(
                    nutrition_app.MEMBERS_DB_PATH
                ) as connection:
                    membership = connection.execute(
                        "SELECT club_role, can_view_plans, grade FROM memberships "
                        "WHERE student_id = 2 AND club_id = 1"
                    ).fetchone()
                with nutrition_app.get_connection(
                    nutrition_app.LESSON_PLANS_DB_PATH
                ) as connection:
                    lesson_plan = connection.execute(
                        "SELECT title, storage_key FROM lesson_plans WHERE id = 1"
                    ).fetchone()
                with nutrition_app.get_connection(
                    nutrition_app.CLUBS_DB_PATH
                ) as connection:
                    remaining_tables = {
                        row["name"]
                        for row in connection.execute(
                            "SELECT name FROM sqlite_master WHERE type = 'table'"
                        )
                    }

                self.assertEqual(membership["club_role"], "student")
                self.assertEqual(membership["can_view_plans"], 0)
                self.assertEqual(membership["grade"], "")
                self.assertEqual(lesson_plan["title"], "Existing plan")
                self.assertEqual(lesson_plan["storage_key"], "a" * 32 + ".pdf")
                self.assertNotIn("memberships", remaining_tables)
                self.assertNotIn("lesson_plans", remaining_tables)
            finally:
                for database_patch in reversed(patches):
                    database_patch.stop()

    def test_existing_member_grade_is_preserved_as_legacy_with_fixed_grade_options(self):
        with tempfile.TemporaryDirectory() as directory:
            temp_path = Path(directory)
            patches = [
                patch.object(nutrition_app, "LOGIN_DB_PATH", temp_path / "login.db"),
                patch.object(nutrition_app, "CLUBS_DB_PATH", temp_path / "clubs.db"),
                patch.object(nutrition_app, "MEMBERS_DB_PATH", temp_path / "members.db"),
                patch.object(
                    nutrition_app,
                    "LESSON_PLANS_DB_PATH",
                    temp_path / "lesson_plans.db",
                ),
            ]
            for database_patch in patches:
                database_patch.start()
            try:
                with nutrition_app.get_connection(nutrition_app.CLUBS_DB_PATH) as connection:
                    connection.execute("""
                        CREATE TABLE clubs (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            instructor_id INTEGER NOT NULL UNIQUE,
                            name TEXT NOT NULL,
                            invite_code TEXT NOT NULL UNIQUE,
                            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                        )
                    """)
                    connection.execute("""
                        CREATE TABLE memberships (
                            student_id INTEGER NOT NULL,
                            club_id INTEGER NOT NULL,
                            joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                            club_role TEXT NOT NULL DEFAULT 'student',
                            grade TEXT NOT NULL DEFAULT '',
                            can_view_plans INTEGER NOT NULL DEFAULT 0,
                            PRIMARY KEY (student_id, club_id)
                        )
                    """)
                    connection.execute("""
                        CREATE TABLE club_grades (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            club_id INTEGER NOT NULL,
                            grade TEXT NOT NULL,
                            UNIQUE (club_id, grade)
                        )
                    """)
                    connection.execute(
                        "INSERT INTO clubs (instructor_id, name, invite_code) "
                        "VALUES (1, 'Existing club', 'ABCD1234')"
                    )
                    connection.execute(
                        """
                        INSERT INTO memberships (
                            student_id, club_id, club_role, grade, can_view_plans
                        ) VALUES (2, 1, 'coach', 'Brown belt', 1)
                        """
                    )
                    connection.execute(
                        "INSERT INTO club_grades (club_id, grade) VALUES (1, 'Brown belt')"
                    )

                nutrition_app.init_database()
                with nutrition_app.get_connection(nutrition_app.MEMBERS_DB_PATH) as connection:
                    membership = connection.execute(
                        "SELECT club_role, grade, can_view_plans FROM memberships "
                        "WHERE student_id = 2 AND club_id = 1"
                    ).fetchone()
                    tables = {
                        row["name"]
                        for row in connection.execute(
                            "SELECT name FROM sqlite_master WHERE type = 'table'"
                        )
                    }
                self.assertEqual(
                    tuple(membership), ("coach", "Brown belt", 1)
                )
                self.assertNotIn("club_grades", tables)
                self.assertEqual(
                    nutrition_app.get_karate_grades(),
                    [
                        "10th Kyu", "9th Kyu", "8th Kyu", "7th Kyu", "6th Kyu",
                        "5th Kyu", "4th Kyu", "3rd Kyu", "2nd Kyu", "1st Kyu",
                        "1st Dan", "2nd Dan", "3rd Dan", "4th Dan", "5th Dan",
                        "6th Dan", "7th Dan", "8th Dan", "9th Dan", "10th Dan",
                    ],
                )
                member = nutrition_app.update_club_member_permissions(
                    1, 1, 2, "coach", "Brown belt"
                )
                self.assertEqual(member["grade"], "Brown belt")
                member = nutrition_app.update_club_member_permissions(
                    1, 1, 2, "coach", "1st Dan"
                )
                self.assertEqual(member["grade"], "1st Dan")
            finally:
                for database_patch in reversed(patches):
                    database_patch.stop()


if __name__ == "__main__":
    unittest.main()
