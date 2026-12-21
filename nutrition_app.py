import argparse
import csv
from contextlib import contextmanager
from datetime import date
import getpass
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import socket
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).parent
LOGIN_DB_PATH = ROOT / "login.db"
CLUBS_DB_PATH = ROOT / "clubs.db"
STATIC_DIR = ROOT / "static"
KATA_DATA_PATH = STATIC_DIR / "data" / "jka_shotokan_katas_complete.csv"
TECHNIQUE_DATA_PATH = STATIC_DIR / "data" / "jka_all_techniques.csv"
SESSION_COOKIE = "karate_session"
SESSION_LIFETIME = 7 * 24 * 60 * 60
MAX_REQUEST_BYTES = 16_384
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9._ -]{3,32}\Z")
EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}\Z"
)
MOBILE_NUMBER_PATTERN = re.compile(r"[0-9]{4,15}\Z")

with (STATIC_DIR / "phone-countries.json").open(encoding="utf-8") as country_file:
    PHONE_COUNTRIES = json.load(country_file)
PHONE_COUNTRY_CHOICES = {
    (country["countryCode"], country["dialCode"]) for country in PHONE_COUNTRIES
}


@contextmanager
def get_connection(database_path):
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def load_kata_library():
    katas_by_name = {}
    with KATA_DATA_PATH.open(encoding="utf-8-sig", newline="") as kata_file:
        for move in csv.DictReader(kata_file):
            kata_name = move["Kata_Name"]
            if kata_name not in katas_by_name:
                katas_by_name[kata_name] = {
                    "name": kata_name,
                    "kanji": move["Japanese_Kanji"],
                    "meaning": move["Meaning"],
                    "tier": move["JKA_Tier"],
                    "total_moves": move["Total_Moves"],
                    "embusen": move["Embusen_Pattern"],
                    "moves": [],
                }
            katas_by_name[kata_name]["moves"].append(move)
    return list(katas_by_name.values())


def load_technique_library():
    categories = {}
    with TECHNIQUE_DATA_PATH.open(encoding="utf-8-sig", newline="") as technique_file:
        for technique in csv.DictReader(technique_file):
            category = technique["Category"]
            categories.setdefault(category, []).append(technique)
    return [
        {"name": category, "techniques": techniques}
        for category, techniques in categories.items()
    ]


def init_database():
    with get_connection(LOGIN_DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('student', 'instructor')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL,
                active_role TEXT NOT NULL DEFAULT 'student'
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS user_roles (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('student', 'instructor')),
                PRIMARY KEY (user_id, role)
            )
        """)
        session_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(sessions)")
        }
        if "active_role" not in session_columns:
            connection.execute(
                "ALTER TABLE sessions ADD COLUMN active_role TEXT NOT NULL DEFAULT 'student'"
            )
            connection.execute("""
                UPDATE sessions
                SET active_role = (
                    SELECT role FROM users WHERE users.id = sessions.user_id
                )
            """)
        connection.execute("""
            INSERT OR IGNORE INTO user_roles (user_id, role)
            SELECT id, role FROM users
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at)"
        )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS student_profiles (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                height_cm REAL NOT NULL,
                weight_kg REAL NOT NULL,
                date_of_birth TEXT NOT NULL,
                mobile_number TEXT NOT NULL,
                mobile_country TEXT NOT NULL DEFAULT '',
                mobile_country_code TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL COLLATE NOCASE,
                notifications_opt_in INTEGER NOT NULL DEFAULT 0
                    CHECK (notifications_opt_in IN (0, 1)),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        profile_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(student_profiles)")
        }
        if "mobile_country" not in profile_columns:
            connection.execute("""
                ALTER TABLE student_profiles
                ADD COLUMN mobile_country TEXT NOT NULL DEFAULT ''
            """)
        if "mobile_country_code" not in profile_columns:
            connection.execute("""
                ALTER TABLE student_profiles
                ADD COLUMN mobile_country_code TEXT NOT NULL DEFAULT ''
            """)
        connection.execute("DROP TABLE IF EXISTS email_verifications")
    with get_connection(CLUBS_DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS clubs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                instructor_id INTEGER NOT NULL UNIQUE,
                name TEXT NOT NULL,
                invite_code TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS memberships (
                student_id INTEGER NOT NULL,
                club_id INTEGER NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
                joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (student_id, club_id)
            )
        """)
    with get_connection(LOGIN_DB_PATH) as connection:
        connection.execute("""
            INSERT OR IGNORE INTO user_roles (user_id, role)
            SELECT id, role FROM users
        """)


def hash_password(password):
    salt = secrets.token_bytes(16)
    password_hash = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1
    )
    return f"scrypt${salt.hex()}${password_hash.hex()}"


def verify_password(password, encoded_hash):
    try:
        algorithm, salt_hex, hash_hex = encoded_hash.split("$")
        if algorithm != "scrypt":
            return False
        expected_hash = bytes.fromhex(hash_hex)
        actual_hash = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=2**14,
            r=8,
            p=1,
            dklen=len(expected_hash),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual_hash, expected_hash)


def normalize_username(username):
    if not isinstance(username, str):
        raise ValueError(
            "Username must be 3–32 characters and use only letters, numbers, spaces, "
            "dots, hyphens, or underscores."
        )
    normalized = " ".join(username.split())
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise ValueError(
            "Username must be 3–32 characters and use only letters, numbers, spaces, "
            "dots, hyphens, or underscores."
        )
    return normalized


def validate_credentials(username, password):
    username = normalize_username(username)
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise ValueError("Password must be between 8 and 128 characters.")
    return username


def create_user(username, password, role):
    username = validate_credentials(username, password)
    if role not in ("student", "instructor"):
        raise ValueError("Invalid account role.")
    with get_connection(LOGIN_DB_PATH) as connection:
        cursor = connection.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            (username, hash_password(password), role),
        )
        connection.execute(
            "INSERT INTO user_roles (user_id, role) VALUES (?, ?)",
            (cursor.lastrowid, role),
        )
        return {
            "id": cursor.lastrowid,
            "username": username,
            "role": role,
            "roles": [role],
        }


def add_user_role(user_id, role):
    if role not in ("student", "instructor"):
        raise ValueError("Invalid account role.")
    with get_connection(LOGIN_DB_PATH) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO user_roles (user_id, role) VALUES (?, ?)",
            (user_id, role),
        )


def get_user_roles(user_id):
    with get_connection(LOGIN_DB_PATH) as connection:
        rows = connection.execute(
            "SELECT role FROM user_roles WHERE user_id = ? ORDER BY role",
            (user_id,),
        ).fetchall()
    return [row["role"] for row in rows]


def authenticate_user(username, password, required_role):
    if not isinstance(username, str) or not isinstance(password, str):
        return None
    username = " ".join(username.split())
    if not USERNAME_PATTERN.fullmatch(username) or not 8 <= len(password) <= 128:
        return None
    with get_connection(LOGIN_DB_PATH) as connection:
        user = connection.execute(
            "SELECT id, username, password_hash, role FROM users "
            "WHERE username = ? COLLATE NOCASE",
            (username,),
        ).fetchone()
    if user is None or not verify_password(password, user["password_hash"]):
        return None
    roles = get_user_roles(user["id"])
    if required_role not in roles:
        return None
    return {
        "id": user["id"],
        "username": user["username"],
        "role": required_role,
        "roles": roles,
    }


def create_session(user_id, active_role):
    if active_role not in get_user_roles(user_id):
        raise ValueError("This account cannot use that role.")
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    now = int(time.time())
    with get_connection(LOGIN_DB_PATH) as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        connection.execute(
            """
            INSERT INTO sessions (token_hash, user_id, expires_at, active_role)
            VALUES (?, ?, ?, ?)
            """,
            (token_hash, user_id, now + SESSION_LIFETIME, active_role),
        )
    return token


def get_session_user(token):
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    with get_connection(LOGIN_DB_PATH) as connection:
        user = connection.execute(
            """
            SELECT users.id, users.username, sessions.active_role AS role
            FROM sessions JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (token_hash, int(time.time())),
        ).fetchone()
    if user is None:
        return None
    return {
        **dict(user),
        "roles": get_user_roles(user["id"]),
    }


def set_session_role(token, role):
    user = get_session_user(token)
    if user is None or role not in user["roles"]:
        return None
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    with get_connection(LOGIN_DB_PATH) as connection:
        connection.execute(
            "UPDATE sessions SET active_role = ? WHERE token_hash = ?",
            (role, token_hash),
        )
    return get_session_user(token)


def delete_session(token):
    if not token:
        return
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    with get_connection(LOGIN_DB_PATH) as connection:
        connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def get_account(user_id):
    with get_connection(LOGIN_DB_PATH) as connection:
        user = connection.execute(
            "SELECT id, username, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if user is None:
        return None
    return {**dict(user), "roles": get_user_roles(user_id)}


def calculate_age(date_of_birth):
    try:
        birth_date = date.fromisoformat(date_of_birth)
    except (TypeError, ValueError) as error:
        raise ValueError("Enter a valid date of birth.") from error
    today = date.today()
    age = today.year - birth_date.year
    if (today.month, today.day) < (birth_date.month, birth_date.day):
        age -= 1
    if age < 0 or age > 120:
        raise ValueError("Date of birth must be within the last 120 years.")
    return age


def validate_student_profile(payload):
    try:
        height_cm = float(payload.get("height_cm"))
        weight_kg = float(payload.get("weight_kg"))
    except (TypeError, ValueError) as error:
        raise ValueError("Enter height in centimetres and weight in kilograms.") from error
    if not 50 <= height_cm <= 260:
        raise ValueError("Height must be between 50 and 260 cm.")
    if not 2 <= weight_kg <= 350:
        raise ValueError("Weight must be between 2 and 350 kg.")

    date_of_birth = payload.get("date_of_birth")
    age = calculate_age(date_of_birth)
    mobile_country = payload.get("mobile_country")
    mobile_country_code = payload.get("mobile_country_code")
    if (mobile_country, mobile_country_code) not in PHONE_COUNTRY_CHOICES:
        raise ValueError("Select your country or region.")

    mobile_number = payload.get("mobile_number")
    if not isinstance(mobile_number, str):
        raise ValueError("Enter a valid local mobile number.")
    mobile_number = re.sub(r"[\s().-]", "", mobile_number)
    if not MOBILE_NUMBER_PATTERN.fullmatch(mobile_number):
        raise ValueError("Enter a valid local mobile number using 4–15 digits.")

    email = payload.get("email")
    if not isinstance(email, str):
        raise ValueError("Enter a valid email address.")
    email = email.strip().lower()
    local_part = email.partition("@")[0]
    if (
        len(email) > 254
        or len(local_part) > 64
        or not EMAIL_PATTERN.fullmatch(email)
    ):
        raise ValueError("Enter a valid email address.")

    notifications_opt_in = payload.get("notifications_opt_in", False)
    if not isinstance(notifications_opt_in, bool):
        raise ValueError("Choose whether to receive club notifications.")
    return {
        "height_cm": height_cm,
        "weight_kg": weight_kg,
        "date_of_birth": date_of_birth,
        "age": age,
        "mobile_number": mobile_number,
        "mobile_country": mobile_country,
        "mobile_country_code": mobile_country_code,
        "email": email,
        "notifications_opt_in": notifications_opt_in,
    }


def get_student_profile(user_id):
    with get_connection(LOGIN_DB_PATH) as connection:
        profile = connection.execute(
            """
            SELECT height_cm, weight_kg, date_of_birth, mobile_number,
                   mobile_country, mobile_country_code, email, notifications_opt_in
            FROM student_profiles WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
    if profile is None:
        return None
    result = dict(profile)
    result["age"] = calculate_age(result["date_of_birth"])
    result["notifications_opt_in"] = bool(result["notifications_opt_in"])
    return result


def save_student_profile(user_id, payload):
    if "student" not in get_user_roles(user_id):
        raise ValueError("Only student accounts can save a student profile.")
    profile = validate_student_profile(payload)
    with get_connection(LOGIN_DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO student_profiles (
                user_id, height_cm, weight_kg, date_of_birth, mobile_number,
                mobile_country, mobile_country_code, email, notifications_opt_in
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                height_cm = excluded.height_cm,
                weight_kg = excluded.weight_kg,
                date_of_birth = excluded.date_of_birth,
                mobile_number = excluded.mobile_number,
                mobile_country = excluded.mobile_country,
                mobile_country_code = excluded.mobile_country_code,
                email = excluded.email,
                notifications_opt_in = excluded.notifications_opt_in,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                user_id,
                profile["height_cm"],
                profile["weight_kg"],
                profile["date_of_birth"],
                profile["mobile_number"],
                profile["mobile_country"],
                profile["mobile_country_code"],
                profile["email"],
                int(profile["notifications_opt_in"]),
            ),
        )
    return get_student_profile(user_id)


def update_notification_preference(user_id, opted_in):
    if not isinstance(opted_in, bool):
        raise ValueError("Choose whether to receive club notifications.")
    with get_connection(LOGIN_DB_PATH) as connection:
        result = connection.execute(
            """
            UPDATE student_profiles SET notifications_opt_in = ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (int(opted_in), user_id),
        )
        if result.rowcount == 0:
            raise ValueError("Complete your student profile first.")
    return get_student_profile(user_id)


def create_club(instructor_id, name):
    instructor = get_account(instructor_id)
    if instructor is None or "instructor" not in instructor["roles"]:
        raise ValueError("Only instructor accounts can create a club.")
    if not isinstance(name, str):
        raise ValueError("Enter a club name between 2 and 80 characters.")
    name = " ".join(name.split())
    if not 2 <= len(name) <= 80:
        raise ValueError("Enter a club name between 2 and 80 characters.")
    invite_code = secrets.token_hex(4).upper()
    with get_connection(CLUBS_DB_PATH) as connection:
        cursor = connection.execute(
            "INSERT INTO clubs (instructor_id, name, invite_code) VALUES (?, ?, ?)",
            (instructor_id, name, invite_code),
        )
        return {
            "id": cursor.lastrowid,
            "instructor_id": instructor_id,
            "name": name,
            "invite_code": invite_code,
        }


def get_instructor_club(instructor_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        club = connection.execute(
            "SELECT id, instructor_id, name, invite_code FROM clubs "
            "WHERE instructor_id = ?",
            (instructor_id,),
        ).fetchone()
        if club is None:
            return None
        members = connection.execute(
            "SELECT student_id, joined_at FROM memberships "
            "WHERE club_id = ? ORDER BY joined_at, student_id",
            (club["id"],),
        ).fetchall()
    member_ids = [member["student_id"] for member in members]
    member_accounts = {}
    if member_ids:
        placeholders = ", ".join("?" for _ in member_ids)
        with get_connection(LOGIN_DB_PATH) as connection:
            member_accounts = {
                row["id"]: row["username"]
                for row in connection.execute(
                    f"SELECT id, username FROM users WHERE id IN ({placeholders})",
                    member_ids,
                )
            }
    return {
        "id": club["id"],
        "instructor_id": club["instructor_id"],
        "name": club["name"],
        "invite_code": club["invite_code"],
        "members": [
            {
                "id": member["student_id"],
                "username": member_accounts.get(member["student_id"], "Unknown student"),
                "joined_at": member["joined_at"],
            }
            for member in members
        ],
    }


def list_student_clubs(student_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        clubs = connection.execute(
            """
            SELECT clubs.id, clubs.name, clubs.instructor_id, memberships.joined_at
            FROM memberships JOIN clubs ON clubs.id = memberships.club_id
            WHERE memberships.student_id = ?
            ORDER BY memberships.joined_at, clubs.name
            """,
            (student_id,),
        ).fetchall()
    instructor_ids = list({club["instructor_id"] for club in clubs})
    instructors = {}
    if instructor_ids:
        placeholders = ", ".join("?" for _ in instructor_ids)
        with get_connection(LOGIN_DB_PATH) as connection:
            instructors = {
                row["id"]: row["username"]
                for row in connection.execute(
                    f"SELECT id, username FROM users WHERE id IN ({placeholders})",
                    instructor_ids,
                )
            }
    return [
        {
            "id": club["id"],
            "name": club["name"],
            "instructor_id": club["instructor_id"],
            "instructor_username": instructors.get(
                club["instructor_id"], "Unknown instructor"
            ),
            "joined_at": club["joined_at"],
        }
        for club in clubs
    ]


def join_club(student_id, invite_code):
    student = get_account(student_id)
    if student is None or "student" not in student["roles"]:
        raise ValueError("Only student accounts can join a club.")
    if not isinstance(invite_code, str):
        raise ValueError("Enter a valid instructor invite code.")
    invite_code = invite_code.strip().upper()
    if not re.fullmatch(r"[A-F0-9]{8}", invite_code):
        raise ValueError("Enter a valid instructor invite code.")
    with get_connection(CLUBS_DB_PATH) as connection:
        club = connection.execute(
            "SELECT id, name FROM clubs WHERE invite_code = ?", (invite_code,)
        ).fetchone()
        if club is None:
            raise ValueError("That invite code was not found.")
        connection.execute(
            "INSERT INTO memberships (student_id, club_id) VALUES (?, ?)",
            (student_id, club["id"]),
        )
    return {"id": club["id"], "name": club["name"]}


class KarateClubHandler(BaseHTTPRequestHandler):
    def send_json(self, status, data, cookie=None):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def request_user(self):
        cookies = SimpleCookie()
        cookies.load(self.headers.get("Cookie", ""))
        morsel = cookies.get(SESSION_COOKIE)
        return get_session_user(morsel.value if morsel else "")

    def require_role(self, role):
        user = self.request_user()
        if user is None:
            self.send_json(401, {"error": "Please sign in."})
            return None
        if user["role"] != role:
            self.send_json(403, {"error": "You do not have permission to do that."})
            return None
        return user

    def read_json(self):
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise ValueError("Content-Type must be application/json.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid request length.") from error
        if length <= 0:
            raise ValueError("A JSON request body is required.")
        if length > MAX_REQUEST_BYTES:
            raise OverflowError("Request body is too large.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("Request body must be valid JSON.") from error
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def serve_static(self, filename):
        requested = (STATIC_DIR / filename).resolve()
        if STATIC_DIR.resolve() not in requested.parents or not requested.is_file():
            self.send_json(404, {"error": "Not found"})
            return
        content_types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".svg": "image/svg+xml",
            ".webmanifest": "application/manifest+json; charset=utf-8",
        }
        body = requested.read_bytes()
        self.send_response(200)
        self.send_header(
            "Content-Type", content_types.get(requested.suffix, "application/octet-stream")
        )
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if filename == "service-worker.js":
            self.send_header("Service-Worker-Allowed", "/")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        pages = {
            "/": ("home.html", "authenticated"),
            "/club": ("home.html", "authenticated"),
            "/training": ("home.html", "authenticated"),
            "/kata": ("home.html", "authenticated"),
            "/techniques": ("home.html", "authenticated"),
            "/kumite": ("home.html", "authenticated"),
            "/feedback": ("home.html", "authenticated"),
            "/training-plan": ("home.html", "authenticated"),
            "/nutrition": ("home.html", "authenticated"),
            "/student/login": ("index.html", None),
            "/student/register": ("student-register.html", None),
            "/student/profile": ("student-profile.html", "student"),
            "/instructor/login": ("instructor-login.html", None),
            "/instructor/register": ("instructor-register.html", None),
            "/student/dashboard": ("student-dashboard.html", "student"),
            "/instructor/dashboard": ("instructor-dashboard.html", "instructor"),
        }
        if path == "/service-worker.js":
            self.serve_static("service-worker.js")
            return
        if path in pages:
            filename, required_role = pages[path]
            if required_role:
                user = self.request_user()
                if user is None:
                    self.send_redirect(
                        "/instructor/login" if required_role == "instructor" else "/student/login"
                    )
                    return
                if required_role != "authenticated" and user["role"] != required_role:
                    self.send_redirect(
                        "/instructor/dashboard"
                        if user["role"] == "instructor"
                        else "/student/dashboard"
                    )
                    return
                if path == "/student/dashboard":
                    profile = get_student_profile(user["id"])
                    if profile is None:
                        self.send_redirect("/student/profile")
                        return
                    try:
                        validate_student_profile(profile)
                    except ValueError:
                        self.send_redirect("/student/profile")
                        return
            self.serve_static(filename)
            return
        if path.startswith("/static/"):
            filename = path.removeprefix("/static/")
            if filename == "home.html":
                if self.request_user() is None:
                    self.send_redirect("/student/login")
                    return
            self.serve_static(filename)
            return
        if path in ("/api/katas", "/api/techniques"):
            if self.request_user() is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                if path == "/api/katas":
                    self.send_json(200, {"katas": load_kata_library()})
                else:
                    self.send_json(200, {"categories": load_technique_library()})
            except (OSError, csv.Error, UnicodeDecodeError, KeyError) as error:
                self.log_error("Could not load karate reference data: %s", error)
                self.send_json(500, {"error": "Could not load the karate reference library."})
            return
        if path == "/api/me":
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
            else:
                self.send_json(200, {"user": user})
            return
        if path == "/api/student/profile":
            user = self.require_role("student")
            if user is None:
                return
            try:
                self.send_json(200, {"profile": get_student_profile(user["id"])})
            except sqlite3.Error:
                self.log_error("Database error while loading student profile")
                self.send_json(500, {"error": "Could not load your profile."})
            return
        if path == "/api/instructor/club":
            user = self.require_role("instructor")
            if user is None:
                return
            try:
                self.send_json(
                    200, {"club": get_instructor_club(user["id"])}
                )
            except sqlite3.Error:
                self.log_error("Database error while loading instructor club")
                self.send_json(500, {"error": "Could not load club information."})
            return
        if path == "/api/student/clubs":
            user = self.require_role("student")
            if user is None:
                return
            try:
                self.send_json(
                    200, {"clubs": list_student_clubs(user["id"])}
                )
            except sqlite3.Error:
                self.log_error("Database error while loading student clubs")
                self.send_json(500, {"error": "Could not load club information."})
            return
        self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/logout":
            cookies = SimpleCookie()
            cookies.load(self.headers.get("Cookie", ""))
            morsel = cookies.get(SESSION_COOKIE)
            token = morsel.value if morsel else ""
            delete_session(token)
            self.send_json(
                200,
                {"message": "Signed out."},
                cookie=f"{SESSION_COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0",
            )
            return
        if path == "/api/switch-role":
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                payload = self.read_json()
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
                return
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
                return
            cookies = SimpleCookie()
            cookies.load(self.headers.get("Cookie", ""))
            morsel = cookies.get(SESSION_COOKIE)
            switched_user = set_session_role(
                morsel.value if morsel else "", payload.get("role")
            )
            if switched_user is None:
                self.send_json(403, {"error": "This account cannot use that view."})
            else:
                self.send_json(200, {"user": switched_user})
            return
        if path == "/api/student/profile":
            user = self.require_role("student")
            if user is None:
                return
            try:
                payload = self.read_json()
                profile = save_student_profile(user["id"], payload)
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
                return
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
                return
            except sqlite3.Error:
                self.log_error("Database error while saving student profile")
                self.send_json(500, {"error": "Could not save your profile."})
                return
            self.send_json(200, {"profile": profile})
            return
        if path == "/api/student/notifications":
            user = self.require_role("student")
            if user is None:
                return
            try:
                payload = self.read_json()
                profile = update_notification_preference(
                    user["id"], payload.get("notifications_opt_in")
                )
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
                return
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
                return
            except sqlite3.Error:
                self.log_error("Database error while saving notification preference")
                self.send_json(500, {"error": "Could not save your notification preference."})
                return
            self.send_json(200, {"profile": profile})
            return
        if path in ("/api/instructor/club", "/api/student/clubs/join"):
            role = "instructor" if path == "/api/instructor/club" else "student"
            user = self.require_role(role)
            if user is None:
                return
            try:
                payload = self.read_json()
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
                return
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
                return
            try:
                if role == "instructor":
                    result = create_club(user["id"], payload.get("name"))
                    self.send_json(201, {"club": result})
                else:
                    result = join_club(user["id"], payload.get("invite_code"))
                    self.send_json(201, {"club": result})
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except sqlite3.IntegrityError:
                message = (
                    "This instructor already has a club."
                    if role == "instructor"
                    else "You have already joined this club."
                )
                self.send_json(409, {"error": message})
            except sqlite3.Error:
                self.log_error("Database error while updating club membership")
                self.send_json(500, {"error": "Could not update club information."})
            return
        endpoints = {
            "/api/students": ("student", True),
            "/api/instructors": ("instructor", True),
            "/api/student/login": ("student", False),
            "/api/instructor/login": ("instructor", False),
        }
        if path not in endpoints:
            self.send_json(404, {"error": "Not found"})
            return
        try:
            payload = self.read_json()
        except OverflowError as error:
            self.send_json(413, {"error": str(error)})
            return
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return

        role, registering = endpoints[path]
        username = payload.get("username")
        password = payload.get("password")
        try:
            if registering:
                user = create_user(username, password, role)
                if role == "instructor" and payload.get("also_student") is True:
                    add_user_role(user["id"], "student")
                    user["roles"] = get_user_roles(user["id"])
            else:
                user = authenticate_user(username, password, role)
                if user is None:
                    self.send_json(401, {"error": "Invalid username or password."})
                    return
            token = create_session(user["id"], role)
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return
        except sqlite3.IntegrityError:
            self.send_json(409, {"error": "That username is already in use."})
            return
        except sqlite3.Error:
            self.log_error("Database error while handling %s", path)
            self.send_json(500, {"error": "The account could not be processed."})
            return

        self.send_json(
            201 if registering else 200,
            {"user": user},
            cookie=(
                f"{SESSION_COOKIE}={token}; HttpOnly; SameSite=Strict; "
                f"Path=/; Max-Age={SESSION_LIFETIME}"
            ),
        )

    def log_message(self, format_string, *args):
        print(f"{self.address_string()} - {format_string % args}")


def create_instructor_account():
    username = input("Instructor username: ")
    password = getpass.getpass("Instructor password (8-128 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        raise ValueError("Passwords do not match.")
    user = create_user(username, password, "instructor")
    print(f"Instructor account created with ID {user['id']}.")


def get_lan_ip():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 80))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def main():
    parser = argparse.ArgumentParser(description="Karate club student and instructor login")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("create-instructor", help="Create an instructor login")
    arguments = parser.parse_args()

    init_database()
    if arguments.command == "create-instructor":
        try:
            create_instructor_account()
        except (ValueError, sqlite3.IntegrityError) as error:
            parser.error(str(error))
        return

    host = get_lan_ip()
    server = ThreadingHTTPServer((host, 8000), KarateClubHandler)
    print(f"Karate Club login is running at http://{host}:8000")
    print("Open this address on phones connected to the same Wi-Fi network.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
