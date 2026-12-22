import http.cookiejar
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import nutrition_app


class QuietKarateClubHandler(nutrition_app.KarateClubHandler):
    def log_message(self, format_string, *args):
        pass


class RegistrationRouteTests(unittest.TestCase):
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
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietKarateClubHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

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

    def request(self, client, path, payload=None):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {} if body is None else {"Content-Type": "application/json"}
        request = urllib.request.Request(
            self.base_url + path, data=body, headers=headers
        )
        try:
            response = client.open(request)
        except urllib.error.HTTPError as error:
            response = error
        raw_body = response.read()
        if response.headers.get_content_type() == "application/json":
            raw_body = json.loads(raw_body)
        return response.code, raw_body

    def test_instructor_can_sign_up_and_create_a_club(self):
        status, page = self.request(self.client(), "/instructor/register")
        self.assertEqual(status, 200)
        self.assertIn(b'data-endpoint="/api/instructors"', page)

        instructor_client = self.client()
        status, result = self.request(
            instructor_client,
            "/api/instructors",
            {
                "username": "new instructor",
                "password": "instructor-password-123",
                "role": "student",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(result["user"]["role"], "instructor")
        instructor_id = result["user"]["id"]

        status, result = self.request(
            instructor_client, "/api/instructor/club", {"name": "New Dojo"}
        )
        self.assertEqual(status, 201)
        self.assertEqual(result["club"]["instructor_id"], instructor_id)

    def test_student_signup_cannot_select_instructor_role_or_create_a_club(self):
        status, page = self.request(self.client(), "/")
        self.assertEqual(status, 200)
        self.assertIn(b'data-auth-form', page)

        student_client = self.client()
        status, result = self.request(
            student_client,
            "/api/students",
            {
                "username": "new student",
                "password": "student-password-123",
                "role": "instructor",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(result["user"]["role"], "student")

        status, page = self.request(student_client, "/")
        self.assertEqual(status, 200)
        self.assertIn(b'data-home-page', page)

        status, _ = self.request(
            student_client, "/api/instructor/club", {"name": "Unauthorized Club"}
        )
        self.assertEqual(status, 403)

    def test_instructor_can_switch_to_personal_student_view(self):
        instructor_client = self.client()
        status, result = self.request(
            instructor_client,
            "/api/instructors",
            {
                "username": "student instructor",
                "password": "instructor-password-123",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(result["user"]["role"], "instructor")
        self.assertCountEqual(result["user"]["roles"], ["instructor", "student"])

        status, result = self.request(
            instructor_client, "/api/switch-role", {"role": "student"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["user"]["role"], "student")

        status, page = self.request(instructor_client, "/student/profile")
        self.assertEqual(status, 200)
        self.assertIn(b'data-student-profile-page', page)

    def test_student_cannot_switch_to_instructor_view(self):
        student_client = self.client()
        self.request(
            student_client,
            "/api/students",
            {"username": "new student", "password": "student-password-123"},
        )
        status, _ = self.request(
            student_client, "/api/switch-role", {"role": "instructor"}
        )
        self.assertEqual(status, 403)

    def test_student_profile_checks_email_format_and_accepts_local_phone(self):
        student_client = self.client()
        self.request(
            student_client,
            "/api/students",
            {"username": "profile student", "password": "student-password-123"},
        )
        today = date.today()
        birth_date = date(
            today.year - 20, today.month, min(today.day, 28)
        ).isoformat()
        payload = {
            "height_cm": 170,
            "weight_kg": 65,
            "date_of_birth": birth_date,
            "mobile_number": "07700 900123",
            "mobile_country": "GB",
            "mobile_country_code": "+44",
            "email": "profile@example.com",
            "notifications_opt_in": False,
        }
        status, result = self.request(
            student_client, "/api/student/profile", payload
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["profile"]["mobile_number"], "07700900123")
        self.assertEqual(result["profile"]["mobile_country"], "GB")
        self.assertEqual(result["profile"]["mobile_country_code"], "+44")
        self.assertNotIn("email_verified", result["profile"])
        self.assertNotIn("verification_sent", result)
        self.assertNotIn("mobile_verified", result["profile"])

        invalid_email = {**payload, "email": "not-an-email"}
        status, _ = self.request(
            student_client, "/api/student/profile", invalid_email
        )
        self.assertEqual(status, 400)
        invalid_mobile = {**payload, "mobile_number": "123"}
        status, _ = self.request(
            student_client, "/api/student/profile", invalid_mobile
        )
        self.assertEqual(status, 400)

        status, page = self.request(student_client, "/student/dashboard")
        self.assertEqual(status, 200)
        self.assertIn(b'data-profile-summary', page)

        status, _ = self.request(
            student_client,
            "/api/student/verify-email",
            {"token": "not-a-token"},
        )
        self.assertEqual(status, 404)

    def test_authentication_forms_redirect_to_home_page(self):
        for path in (
            "/student/register",
            "/instructor/register",
            "/student/login",
            "/instructor/login",
        ):
            with self.subTest(path=path):
                status, page = self.request(self.client(), path)
                self.assertEqual(status, 200)
                self.assertIn(b'data-redirect="/"', page)

    def test_training_pages_require_authentication(self):
        routes = (
            "/",
            "/club",
            "/calendar",
            "/lesson-plans",
            "/training",
            "/kata",
            "/techniques",
            "/kumite",
            "/feedback",
            "/training-plan",
            "/nutrition",
            "/clubs/1",
            "/clubs/1/calendar",
            "/static/home.html",
        )
        for path in routes:
            with self.subTest(path=path):
                status, page = self.request(self.client(), path)
                self.assertEqual(status, 200)
                self.assertIn(b'data-auth-form', page)

        student_client = self.client()
        self.request(
            student_client,
            "/api/students",
            {"username": "route student", "password": "student-password-123"},
        )
        for path in routes:
            with self.subTest(authenticated_path=path):
                status, page = self.request(student_client, path)
                self.assertEqual(status, 200)
                self.assertIn(b'data-app-shell', page)
        status, page = self.request(student_client, "/nutrition")
        self.assertEqual(status, 200)
        self.assertIn(b"TO BE IMPLEMENTED", page)
        self.assertIn(b"data-food-photo-analysis-placeholder", page)
        self.assertNotIn(b'data-tracker-content="nutrition"', page)

    def test_app_routes_serve_their_own_single_page_templates(self):
        student_client = self.client()
        self.request(
            student_client,
            "/api/students",
            {"username": "separate page student", "password": "student-password-123"},
        )
        instructor_client = self.client()
        self.request(
            instructor_client,
            "/api/instructors",
            {
                "username": "separate page instructor",
                "password": "instructor-password-123",
            },
        )

        routes = (
            (student_client, "/", "home"),
            (student_client, "/club", "club"),
            (student_client, "/clubs/1", "club-detail"),
            (instructor_client, "/members", "members"),
            (student_client, "/calendar", "calendar"),
            (student_client, "/clubs/1/calendar", "calendar"),
            (instructor_client, "/lesson-plans", "lesson-plans"),
            (student_client, "/training", "training"),
            (student_client, "/kata", "kata"),
            (instructor_client, "/techniques", "techniques"),
            (student_client, "/kumite", "kumite"),
            (student_client, "/feedback", "feedback"),
            (student_client, "/training-plan", "training-plan"),
            (student_client, "/nutrition", "nutrition"),
        )
        for client, path, page_name in routes:
            with self.subTest(path=path):
                status, page = self.request(client, path)
                self.assertEqual(status, 200)
                self.assertIn(
                    f'data-app-page="{page_name}"'.encode("utf-8"),
                    page,
                )
                self.assertEqual(page.count(b'data-app-page='), 1)

    def test_members_page_requires_instructor_view(self):
        student_client = self.client()
        self.request(
            student_client,
            "/api/students",
            {"username": "member page student", "password": "student-password-123"},
        )
        status, page = self.request(student_client, "/members")
        self.assertEqual(status, 200)
        self.assertNotIn(b'data-app-shell', page)

        instructor_client = self.client()
        self.request(
            instructor_client,
            "/api/instructors",
            {
                "username": "member page instructor",
                "password": "instructor-password-123",
            },
        )
        status, page = self.request(instructor_client, "/members")
        self.assertEqual(status, 200)
        self.assertIn(b'data-app-shell', page)

        status, page = self.request(instructor_client, "/training")
        self.assertEqual(status, 200)
        self.assertIn(b'data-dashboard="instructor"', page)
        self.request(
            instructor_client, "/api/switch-role", {"role": "student"}
        )
        status, page = self.request(instructor_client, "/training")
        self.assertEqual(status, 200)
        self.assertIn(b'data-app-shell', page)

    def test_kata_and_technique_reference_routes_require_auth_and_serve_full_data(self):
        guest_client = self.client()
        for path in ("/api/katas", "/api/techniques"):
            with self.subTest(guest_path=path):
                status, result = self.request(guest_client, path)
                self.assertEqual(status, 401)
                self.assertEqual(result["error"], "Please sign in.")

        student_client = self.client()
        status, _ = self.request(
            student_client,
            "/api/students",
            {"username": "library student", "password": "student-password-123"},
        )
        self.assertEqual(status, 201)

        status, result = self.request(student_client, "/api/katas")
        self.assertEqual(status, 200)
        self.assertEqual(len(result["katas"]), 26)
        self.assertEqual(sum(len(kata["moves"]) for kata in result["katas"]), 956)
        self.assertEqual(result["katas"][0]["name"], "Heian Shodan")
        self.assertEqual(result["katas"][-1]["name"], "Gojushiho Dai")

        status, result = self.request(student_client, "/api/techniques")
        self.assertEqual(status, 200)
        self.assertEqual(len(result["categories"]), 6)
        self.assertEqual(
            sum(len(category["techniques"]) for category in result["categories"]),
            91,
        )

        instructor_client = self.client()
        self.request(
            instructor_client,
            "/api/instructors",
            {"username": "reference instructor", "password": "instructor-password-123"},
        )
        for path in ("/kata", "/techniques"):
            status, page = self.request(instructor_client, path)
            self.assertEqual(status, 200)
            self.assertIn(b'data-app-shell', page)
        for path in ("/api/katas", "/api/techniques"):
            status, _ = self.request(instructor_client, path)
            self.assertEqual(status, 200)
