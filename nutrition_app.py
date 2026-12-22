import argparse
import csv
from contextlib import contextmanager
from datetime import date, datetime
from email import policy
from email.parser import BytesParser
import getpass
import hashlib
import hmac
import io
import json
import re
import secrets
import sqlite3
import socket
import time
import uuid
import zipfile
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse


ROOT = Path(__file__).parent
LOGIN_DB_PATH = ROOT / "login.db"
CLUBS_DB_PATH = ROOT / "clubs.db"
MEMBERS_DB_PATH = ROOT / "members.db"
LESSON_PLANS_DB_PATH = ROOT / "lesson_plans.db"
LESSON_PLAN_DIR = ROOT / "lesson-plan-files"
STATIC_DIR = ROOT / "static"
KARATE_GRADES = (
    "10th Kyu",
    "9th Kyu",
    "8th Kyu",
    "7th Kyu",
    "6th Kyu",
    "5th Kyu",
    "4th Kyu",
    "3rd Kyu",
    "2nd Kyu",
    "1st Kyu",
    "1st Dan",
    "2nd Dan",
    "3rd Dan",
    "4th Dan",
    "5th Dan",
    "6th Dan",
    "7th Dan",
    "8th Dan",
    "9th Dan",
    "10th Dan",
)
KATA_DATA_PATH = STATIC_DIR / "data" / "jka_shotokan_katas_complete.csv"
TECHNIQUE_DATA_PATH = STATIC_DIR / "data" / "jka_all_techniques.csv"
SESSION_COOKIE = "karate_session"
SESSION_LIFETIME = 7 * 24 * 60 * 60
MAX_REQUEST_BYTES = 16_384
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9._ -]{3,32}\Z")
EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}\Z"
)
MOBILE_NUMBER_PATTERN = re.compile(r"[0-9]{4,15}\Z")
STUDENT_TRACKER_CATEGORIES = {
    "training": {
        "tags": {"karate", "strength", "conditioning", "mobility", "other"},
        "value_label": "duration",
        "minimum": 1,
        "maximum": 720,
    },
    "kumite": {
        "tags": {"distance", "timing", "defense", "combinations", "other"},
        "value_label": "rounds",
        "minimum": 1,
        "maximum": 100,
    },
    "training-plan": {
        "tags": {"technique", "conditioning", "kata", "kumite", "flexibility", "other"},
        "value_label": "",
        "minimum": 0,
        "maximum": 0,
    },
}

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
        connection.execute("""
            CREATE TABLE IF NOT EXISTS student_tracker_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                category TEXT NOT NULL CHECK (
                    category IN ('training', 'kumite', 'training-plan')
                ),
                entry_date TEXT NOT NULL,
                title TEXT NOT NULL,
                tag TEXT NOT NULL DEFAULT '',
                value INTEGER NOT NULL DEFAULT 0,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS student_tracker_schedule "
            "ON student_tracker_entries(user_id, category, entry_date)"
        )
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
            CREATE TABLE IF NOT EXISTS club_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                club_id INTEGER NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                location TEXT NOT NULL DEFAULT '',
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS personal_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                location TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS club_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                club_id INTEGER NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL,
                instructor_id INTEGER NOT NULL,
                feedback TEXT NOT NULL,
                work_on TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                acknowledged_at TEXT
            )
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS club_events_schedule "
            "ON club_events(club_id, starts_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS personal_events_schedule "
            "ON personal_events(owner_id, starts_at)"
        )
    with get_connection(MEMBERS_DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS memberships (
                student_id INTEGER NOT NULL,
                club_id INTEGER NOT NULL,
                joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                club_role TEXT NOT NULL DEFAULT 'student'
                    CHECK (club_role IN ('student', 'coach', 'instructor')),
                grade TEXT NOT NULL DEFAULT '10th Kyu',
                can_view_plans INTEGER NOT NULL DEFAULT 0
                    CHECK (can_view_plans IN (0, 1)),
                PRIMARY KEY (student_id, club_id)
            )
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS memberships_club "
            "ON memberships(club_id, joined_at, student_id)"
        )
    with get_connection(LESSON_PLANS_DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS lesson_plans (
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
            "CREATE INDEX IF NOT EXISTS lesson_plans_club "
            "ON lesson_plans(club_id, created_at)"
        )
    migrate_legacy_club_data()
    with get_connection(MEMBERS_DB_PATH) as connection:
        connection.execute("""
            UPDATE memberships
            SET can_view_plans = CASE
                WHEN club_role IN ('coach', 'instructor') THEN 1
                ELSE 0
            END
        """)
    with get_connection(LOGIN_DB_PATH) as connection:
        connection.execute("""
            INSERT OR IGNORE INTO user_roles (user_id, role)
            SELECT id, role FROM users
        """)
        connection.execute("""
            INSERT OR IGNORE INTO user_roles (user_id, role)
            SELECT id, 'student' FROM users WHERE role = 'instructor'
        """)


def migrate_legacy_club_data():
    with get_connection(CLUBS_DB_PATH) as connection:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        memberships = []
        if "memberships" in tables:
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(memberships)")
            }
            optional_columns = {
                "joined_at": "CURRENT_TIMESTAMP",
                "club_role": "'student'",
                "grade": "''",
                "can_view_plans": "0",
            }
            selected_columns = [
                column if column in columns else default
                for column, default in optional_columns.items()
            ]
            memberships = connection.execute(
                "SELECT student_id, club_id, "
                + ", ".join(selected_columns)
                + " FROM memberships"
            ).fetchall()

        lesson_plans = []
        if "lesson_plans" in tables:
            lesson_plans = connection.execute(
                """
                SELECT id, club_id, title, description, original_filename,
                       storage_key, media_type, created_by, created_at
                FROM lesson_plans
                """
            ).fetchall()

    with get_connection(MEMBERS_DB_PATH) as connection:
        connection.executemany(
            """
            INSERT OR IGNORE INTO memberships (
                student_id, club_id, joined_at, club_role, grade, can_view_plans
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [tuple(membership) for membership in memberships],
        )
        for membership in memberships:
            copied = connection.execute(
                """
                SELECT student_id, club_id, joined_at, club_role, grade, can_view_plans
                FROM memberships WHERE student_id = ? AND club_id = ?
                """,
                (membership["student_id"], membership["club_id"]),
            ).fetchone()
            if copied is None or tuple(copied) != tuple(membership):
                raise sqlite3.IntegrityError(
                    "Could not verify a migrated club membership."
                )
        connection.execute("DROP TABLE IF EXISTS club_grades")

    with get_connection(LESSON_PLANS_DB_PATH) as connection:
        connection.executemany(
            """
            INSERT OR IGNORE INTO lesson_plans (
                id, club_id, title, description, original_filename, storage_key,
                media_type, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [tuple(plan) for plan in lesson_plans],
        )
        for plan in lesson_plans:
            copied = connection.execute(
                """
                SELECT id, club_id, title, description, original_filename, storage_key,
                       media_type, created_by, created_at
                FROM lesson_plans WHERE id = ?
                """,
                (plan["id"],),
            ).fetchone()
            if copied is None or tuple(copied) != tuple(plan):
                raise sqlite3.IntegrityError(
                    "Could not verify a migrated lesson plan."
                )

    with get_connection(CLUBS_DB_PATH) as connection:
        for table in ("memberships", "club_grades", "lesson_plans"):
            if table in tables:
                connection.execute(f"DROP TABLE {table}")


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
        roles = [role]
        if role == "instructor":
            roles.append("student")
        connection.executemany(
            "INSERT INTO user_roles (user_id, role) VALUES (?, ?)",
            [(cursor.lastrowid, assigned_role) for assigned_role in roles],
        )
        return {
            "id": cursor.lastrowid,
            "username": username,
            "role": role,
            "roles": sorted(roles),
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


def validate_student_tracker_entry(category, payload):
    category_rules = STUDENT_TRACKER_CATEGORIES.get(category)
    if category_rules is None:
        raise ValueError("Choose a valid personal tracking page.")
    if not isinstance(payload, dict):
        raise ValueError("Entry details must be an object.")

    entry_date = payload.get("entry_date")
    if not isinstance(entry_date, str):
        raise ValueError("Enter a valid date.")
    try:
        date.fromisoformat(entry_date)
    except ValueError as error:
        raise ValueError("Enter a valid date.") from error

    title = payload.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
        raise ValueError("Enter a title up to 120 characters.")
    tag = payload.get("tag")
    if not isinstance(tag, str) or tag not in category_rules["tags"]:
        raise ValueError("Choose a valid category.")
    value = payload.get("value", 0)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("Enter a valid number.")
    if not category_rules["minimum"] <= value <= category_rules["maximum"]:
        raise ValueError("The number is outside the allowed range.")
    details = payload.get("details", "")
    if not isinstance(details, str) or len(details) > 2000:
        raise ValueError("Notes must be 2000 characters or fewer.")
    return {
        "entry_date": entry_date,
        "title": title.strip(),
        "tag": tag,
        "value": value,
        "details": details.strip(),
    }


def list_student_tracker_entries(user_id, category):
    if category not in STUDENT_TRACKER_CATEGORIES:
        raise ValueError("Choose a valid personal tracking page.")
    with get_connection(LOGIN_DB_PATH) as connection:
        return [
            dict(row)
            for row in connection.execute(
                """
                SELECT id, category, entry_date, title, tag, value, details,
                       created_at, updated_at
                FROM student_tracker_entries
                WHERE user_id = ? AND category = ?
                ORDER BY entry_date DESC, id DESC
                """,
                (user_id, category),
            )
        ]


def save_student_tracker_entry(user_id, category, payload, entry_id=None):
    entry = validate_student_tracker_entry(category, payload)
    with get_connection(LOGIN_DB_PATH) as connection:
        if entry_id is None:
            cursor = connection.execute(
                """
                INSERT INTO student_tracker_entries (
                    user_id, category, entry_date, title, tag, value, details
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id, category, entry["entry_date"], entry["title"],
                    entry["tag"], entry["value"], entry["details"],
                ),
            )
            saved_id = cursor.lastrowid
        else:
            cursor = connection.execute(
                """
                UPDATE student_tracker_entries
                SET entry_date = ?, title = ?, tag = ?, value = ?, details = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ? AND category = ?
                """,
                (
                    entry["entry_date"], entry["title"], entry["tag"],
                    entry["value"], entry["details"], entry_id, user_id, category,
                ),
            )
            if cursor.rowcount == 0:
                raise LookupError("That tracking entry was not found.")
            saved_id = entry_id
        row = connection.execute(
            """
            SELECT id, category, entry_date, title, tag, value, details,
                   created_at, updated_at
            FROM student_tracker_entries WHERE id = ? AND user_id = ?
            """,
            (saved_id, user_id),
        ).fetchone()
    return dict(row)


def delete_student_tracker_entry(user_id, category, entry_id):
    if category not in STUDENT_TRACKER_CATEGORIES:
        raise ValueError("Choose a valid personal tracking page.")
    with get_connection(LOGIN_DB_PATH) as connection:
        cursor = connection.execute(
            "DELETE FROM student_tracker_entries "
            "WHERE id = ? AND user_id = ? AND category = ?",
            (entry_id, user_id, category),
        )
    if cursor.rowcount == 0:
        raise LookupError("That tracking entry was not found.")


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
    with get_connection(MEMBERS_DB_PATH) as connection:
        members = connection.execute(
            "SELECT student_id, joined_at, club_role, grade "
            "FROM memberships "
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
                "club_role": member["club_role"],
                "grade": member["grade"],
                "can_view_plans": member["club_role"] in ("coach", "instructor"),
            }
            for member in members
        ],
    }


def list_student_clubs(student_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        all_clubs = connection.execute(
            "SELECT id, name, instructor_id, invite_code, created_at FROM clubs"
        ).fetchall()
    with get_connection(MEMBERS_DB_PATH) as connection:
        memberships = {
            row["club_id"]: row
            for row in connection.execute(
                "SELECT club_id, joined_at, club_role, grade "
                "FROM memberships WHERE student_id = ?",
                (student_id,),
            )
        }
    clubs = []
    for club in all_clubs:
        membership = memberships.get(club["id"])
        is_instructor = club["instructor_id"] == student_id
        if membership is None and not is_instructor:
            continue
        clubs.append({
            "id": club["id"],
            "name": club["name"],
            "instructor_id": club["instructor_id"],
            "invite_code": club["invite_code"],
            "joined_at": (
                club["created_at"] if is_instructor else membership["joined_at"]
            ),
            "club_role": "instructor" if is_instructor else membership["club_role"],
            "can_view_plans": (
                is_instructor
                or membership["club_role"] in ("coach", "instructor")
            ),
        })
    clubs.sort(key=lambda club: (club["joined_at"], club["name"].casefold()))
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
            "is_owner": club["instructor_id"] == student_id,
            "instructor_username": instructors.get(
                club["instructor_id"], "Unknown instructor"
            ),
            "joined_at": club["joined_at"],
            "club_role": club["club_role"],
            "grade": (
                ""
                if club["instructor_id"] == student_id
                else membership["grade"]
            ),
            "can_view_plans": bool(club["can_view_plans"]),
            "invite_code": club["invite_code"] if club["instructor_id"] == student_id else None,
        }
        for club in clubs
    ]


def list_mode_clubs(user):
    clubs = list_student_clubs(user["id"])
    if user["role"] == "instructor":
        return [
            club for club in clubs
            if club["instructor_id"] == user["id"]
        ]
    return [
        club for club in clubs
        if club["instructor_id"] != user["id"]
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
            "SELECT id, name, instructor_id FROM clubs WHERE invite_code = ?",
            (invite_code,),
        ).fetchone()
        if club is None:
            raise ValueError("That invite code was not found.")
        if club["instructor_id"] == student_id:
            raise ValueError("You already manage this club.")
    with get_connection(MEMBERS_DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO memberships (
                student_id, club_id, club_role, grade, can_view_plans
            ) VALUES (?, ?, 'student', '10th Kyu', 0)
            """,
            (student_id, club["id"]),
        )
    return {"id": club["id"], "name": club["name"]}


def transfer_club_ownership(owner_id, club_id, new_owner_id, password):
    if isinstance(new_owner_id, bool) or not isinstance(new_owner_id, int):
        raise ValueError("Choose a club member to receive ownership.")
    owner = get_account(owner_id)
    if (
        owner is None
        or "instructor" not in owner["roles"]
        or authenticate_user(owner["username"], password, "instructor") is None
    ):
        raise PermissionError("Re-enter your correct password to transfer ownership.")
    if owner_id == new_owner_id:
        raise ValueError("Choose another club member to receive ownership.")

    with get_connection(CLUBS_DB_PATH) as connection:
        connection.execute(
            "ATTACH DATABASE ? AS member_data", (str(MEMBERS_DB_PATH),)
        )
        connection.execute(
            "ATTACH DATABASE ? AS account_data", (str(LOGIN_DB_PATH),)
        )
        connection.execute("BEGIN IMMEDIATE")
        club = connection.execute(
            "SELECT instructor_id FROM clubs WHERE id = ?", (club_id,)
        ).fetchone()
        if club is None:
            raise LookupError("That club was not found.")
        if club["instructor_id"] != owner_id:
            raise PermissionError("Only the club admin can transfer ownership.")
        member = connection.execute(
            "SELECT 1 FROM member_data.memberships "
            "WHERE student_id = ? AND club_id = ?",
            (new_owner_id, club_id),
        ).fetchone()
        if member is None:
            raise LookupError("The new owner must already be a member of this club.")
        target = connection.execute(
            "SELECT username FROM account_data.users WHERE id = ?",
            (new_owner_id,),
        ).fetchone()
        if target is None:
            raise LookupError("That member account was not found.")
        other_club = connection.execute(
            "SELECT 1 FROM clubs WHERE instructor_id = ? AND id != ?",
            (new_owner_id, club_id),
        ).fetchone()
        if other_club is not None:
            raise ValueError("That member already owns another club.")
        result = connection.execute(
            "UPDATE clubs SET instructor_id = ? WHERE id = ? AND instructor_id = ?",
            (new_owner_id, club_id, owner_id),
        )
        if result.rowcount == 0:
            raise PermissionError("Only the club admin can transfer ownership.")
        connection.execute(
            "DELETE FROM member_data.memberships "
            "WHERE student_id = ? AND club_id = ?",
            (new_owner_id, club_id),
        )
        connection.execute(
            "INSERT OR IGNORE INTO account_data.user_roles (user_id, role) "
            "VALUES (?, 'instructor')",
            (new_owner_id,),
        )
    return {
        "club_id": club_id,
        "owner_id": new_owner_id,
        "owner_username": target["username"],
    }


def get_club_access(user_id, club_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        club = connection.execute(
            "SELECT instructor_id FROM clubs WHERE id = ?", (club_id,)
        ).fetchone()
    if club is None:
        return None
    if club["instructor_id"] == user_id:
        return {
            "is_member": True,
            "club_role": "instructor",
            "can_view_plans": True,
            "can_manage": True,
        }
    with get_connection(MEMBERS_DB_PATH) as connection:
        membership = connection.execute(
            """
            SELECT club_role FROM memberships
            WHERE student_id = ? AND club_id = ?
            """,
            (user_id, club_id),
        ).fetchone()
    if membership is None:
        return {
            "is_member": False,
            "club_role": None,
            "can_view_plans": False,
            "can_manage": False,
        }
    return {
        "is_member": True,
        "club_role": membership["club_role"],
        "can_view_plans": membership["club_role"] in ("coach", "instructor"),
        "can_manage": membership["club_role"] == "instructor",
    }


def require_club_member(user_id, club_id):
    access = get_club_access(user_id, club_id)
    if access is None:
        raise LookupError("That club was not found.")
    if not access["is_member"]:
        raise PermissionError("You are not a member of this club.")
    return access


def require_club_manager(user_id, club_id):
    access = require_club_member(user_id, club_id)
    if not access["can_manage"]:
        raise PermissionError("Only this club's instructors can manage it.")
    return access


def require_mode_club_access(user, club_id):
    access = require_club_member(user["id"], club_id)
    if user["role"] == "instructor":
        with get_connection(CLUBS_DB_PATH) as connection:
            club = connection.execute(
                "SELECT instructor_id FROM clubs WHERE id = ?", (club_id,)
            ).fetchone()
        if club is None:
            raise LookupError("That club was not found.")
        if club["instructor_id"] != user["id"]:
            raise PermissionError("Instructor view can only access your own club.")
        return access

    with get_connection(MEMBERS_DB_PATH) as connection:
        membership = connection.execute(
            "SELECT 1 FROM memberships WHERE student_id = ? AND club_id = ?",
            (user["id"], club_id),
        ).fetchone()
    if membership is None:
        raise PermissionError("Student view can only access clubs you have joined.")
    return access


def require_mode_club_manager(user, club_id):
    if user["role"] != "instructor":
        raise PermissionError("Switch to Instructor view to manage club information.")
    require_mode_club_access(user, club_id)
    return require_club_manager(user["id"], club_id)


def get_club_members(club_id):
    with get_connection(MEMBERS_DB_PATH) as connection:
        members = connection.execute(
            """
            SELECT student_id, joined_at, club_role, grade
            FROM memberships WHERE club_id = ?
            ORDER BY joined_at, student_id
            """,
            (club_id,),
        ).fetchall()
    member_ids = [member["student_id"] for member in members]
    accounts = {}
    if member_ids:
        placeholders = ", ".join("?" for _ in member_ids)
        with get_connection(LOGIN_DB_PATH) as connection:
            accounts = {
                row["id"]: row["username"]
                for row in connection.execute(
                    f"SELECT id, username FROM users WHERE id IN ({placeholders})",
                    member_ids,
                )
            }
    return [
        {
            "id": member["student_id"],
            "username": accounts.get(member["student_id"], "Unknown student"),
            "joined_at": member["joined_at"],
            "club_role": member["club_role"],
            "grade": member["grade"],
            "can_view_plans": member["club_role"] in ("coach", "instructor"),
        }
        for member in members
    ]


def list_club_feedback(club_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        feedback = connection.execute(
            """
            SELECT id, student_id, instructor_id, feedback, work_on, created_at,
                   acknowledged_at
            FROM club_feedback
            WHERE club_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (club_id,),
        ).fetchall()
    account_ids = {
        row["student_id"] for row in feedback
    } | {row["instructor_id"] for row in feedback}
    usernames = {}
    if account_ids:
        placeholders = ", ".join("?" for _ in account_ids)
        with get_connection(LOGIN_DB_PATH) as connection:
            usernames = {
                row["id"]: row["username"]
                for row in connection.execute(
                    f"SELECT id, username FROM users WHERE id IN ({placeholders})",
                    tuple(account_ids),
                )
            }
    return [
        {
            **dict(row),
            "student_username": usernames.get(row["student_id"], "Unknown student"),
            "instructor_username": usernames.get(
                row["instructor_id"], "Unknown instructor"
            ),
        }
        for row in feedback
    ]


def list_student_feedback(student_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        feedback = connection.execute(
            """
            SELECT club_feedback.id, club_feedback.club_id, clubs.name AS club_name,
                   club_feedback.instructor_id, club_feedback.feedback,
                   club_feedback.work_on, club_feedback.created_at,
                   club_feedback.acknowledged_at
            FROM club_feedback
            JOIN clubs ON clubs.id = club_feedback.club_id
            WHERE club_feedback.student_id = ?
            ORDER BY club_feedback.created_at DESC, club_feedback.id DESC
            """,
            (student_id,),
        ).fetchall()
    club_ids = {row["club_id"] for row in feedback}
    if not club_ids:
        return []
    placeholders = ", ".join("?" for _ in club_ids)
    with get_connection(MEMBERS_DB_PATH) as connection:
        student_club_ids = {
            row["club_id"]
            for row in connection.execute(
                "SELECT club_id FROM memberships "
                "WHERE student_id = ? AND club_role = 'student' "
                f"AND club_id IN ({placeholders})",
                (student_id, *club_ids),
            )
        }
    feedback = [row for row in feedback if row["club_id"] in student_club_ids]
    instructor_ids = {row["instructor_id"] for row in feedback}
    instructors = {}
    if instructor_ids:
        placeholders = ", ".join("?" for _ in instructor_ids)
        with get_connection(LOGIN_DB_PATH) as connection:
            instructors = {
                row["id"]: row["username"]
                for row in connection.execute(
                    f"SELECT id, username FROM users WHERE id IN ({placeholders})",
                    tuple(instructor_ids),
                )
            }
    return [
        {
            **dict(row),
            "instructor_username": instructors.get(
                row["instructor_id"], "Unknown instructor"
            ),
        }
        for row in feedback
    ]


def create_club_feedback(instructor_id, club_id, student_id, feedback, work_on):
    require_club_manager(instructor_id, club_id)
    if isinstance(student_id, bool) or not isinstance(student_id, int):
        raise ValueError("Choose a club student.")
    with get_connection(MEMBERS_DB_PATH) as connection:
        member = connection.execute(
            """
            SELECT club_role FROM memberships
            WHERE student_id = ? AND club_id = ?
            """,
            (student_id, club_id),
        ).fetchone()
    if member is None or member["club_role"] != "student":
        raise ValueError("Feedback can only be assigned to a student in this club.")
    if not isinstance(feedback, str) or not feedback.strip() or len(feedback.strip()) > 3000:
        raise ValueError("Feedback is required and must be 3000 characters or fewer.")
    if not isinstance(work_on, str) or len(work_on.strip()) > 2000:
        raise ValueError("Work-on notes must be 2000 characters or fewer.")
    with get_connection(CLUBS_DB_PATH) as connection:
        cursor = connection.execute(
            """
            INSERT INTO club_feedback (
                club_id, student_id, instructor_id, feedback, work_on
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                club_id, student_id, instructor_id, feedback.strip(),
                work_on.strip(),
            ),
        )
        feedback_id = cursor.lastrowid
    return next(
        item for item in list_club_feedback(club_id)
        if item["id"] == feedback_id
    )


def acknowledge_club_feedback(student_id, feedback_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        feedback = connection.execute(
            "SELECT club_id FROM club_feedback WHERE id = ? AND student_id = ?",
            (feedback_id, student_id),
        ).fetchone()
    if feedback is None:
        raise LookupError("That feedback was not found.")
    with get_connection(MEMBERS_DB_PATH) as connection:
        membership = connection.execute(
            """
            SELECT 1 FROM memberships
            WHERE student_id = ? AND club_role = 'student' AND club_id = ?
            """,
            (student_id, feedback["club_id"]),
        ).fetchone()
    if membership is None:
        raise LookupError("That feedback was not found.")
    with get_connection(CLUBS_DB_PATH) as connection:
        cursor = connection.execute(
            """
            UPDATE club_feedback
            SET acknowledged_at = COALESCE(acknowledged_at, CURRENT_TIMESTAMP)
            WHERE id = ? AND student_id = ?
            """,
            (feedback_id, student_id),
        )
        if cursor.rowcount == 0:
            raise LookupError("That feedback was not found.")
        row = connection.execute(
            "SELECT id, acknowledged_at FROM club_feedback WHERE id = ?",
            (feedback_id,),
        ).fetchone()
    return dict(row)


def get_karate_grades():
    return list(KARATE_GRADES)


def update_club_member_permissions(
    instructor_id, club_id, student_id, club_role, grade=None
):
    require_club_manager(instructor_id, club_id)
    if club_role not in ("student", "coach", "instructor"):
        raise ValueError("Choose student, coach, or instructor permissions.")
    if grade is not None:
        if not isinstance(grade, str):
            raise ValueError("Choose a valid karate rank.")
        if grade not in KARATE_GRADES and grade != "":
            with get_connection(MEMBERS_DB_PATH) as connection:
                existing = connection.execute(
                    "SELECT grade FROM memberships "
                    "WHERE student_id = ? AND club_id = ?",
                    (student_id, club_id),
                ).fetchone()
            if existing is None or existing["grade"] != grade:
                raise ValueError("Choose a karate rank from the available options.")
    with get_connection(MEMBERS_DB_PATH) as connection:
        if grade is None:
            result = connection.execute(
                """
                UPDATE memberships
                SET club_role = ?, can_view_plans = ?
                WHERE student_id = ? AND club_id = ?
                """,
                (
                    club_role,
                    int(club_role in ("coach", "instructor")),
                    student_id,
                    club_id,
                ),
            )
        else:
            result = connection.execute(
                """
                UPDATE memberships
                SET club_role = ?, can_view_plans = ?, grade = ?
                WHERE student_id = ? AND club_id = ?
                """,
                (
                    club_role,
                    int(club_role in ("coach", "instructor")),
                    grade,
                    student_id,
                    club_id,
                ),
            )
        if result.rowcount == 0:
            raise LookupError("That member was not found in this club.")
    return next(
        member for member in get_club_members(club_id) if member["id"] == student_id
    )


def remove_club_member(club_id, member_id):
    removed_files = []
    try:
        with get_connection(CLUBS_DB_PATH) as connection:
            connection.execute(
                "ATTACH DATABASE ? AS member_data", (str(MEMBERS_DB_PATH),)
            )
            connection.execute(
                "ATTACH DATABASE ? AS plan_data", (str(LESSON_PLANS_DB_PATH),)
            )
            connection.execute("BEGIN IMMEDIATE")
            club = connection.execute(
                "SELECT instructor_id FROM clubs WHERE id = ?", (club_id,)
            ).fetchone()
            if club is None:
                raise LookupError("That club was not found.")
            if club["instructor_id"] == member_id:
                raise PermissionError(
                    "The club admin cannot be removed. Transfer ownership first."
                )
            membership = connection.execute(
                "SELECT 1 FROM member_data.memberships "
                "WHERE student_id = ? AND club_id = ?",
                (member_id, club_id),
            ).fetchone()
            if membership is None:
                raise LookupError("That member was not found in this club.")

            plan_rows = connection.execute(
                "SELECT storage_key FROM plan_data.lesson_plans "
                "WHERE club_id = ? AND created_by = ?",
                (club_id, member_id),
            ).fetchall()
            plan_files = []
            for plan in plan_rows:
                file_path = lesson_plan_storage_path(plan["storage_key"])
                try:
                    plan_files.append((file_path, file_path.read_bytes()))
                except FileNotFoundError:
                    continue
            for file_path, contents in plan_files:
                file_path.unlink()
                removed_files.append((file_path, contents))

            connection.execute(
                "DELETE FROM club_events WHERE club_id = ? AND created_by = ?",
                (club_id, member_id),
            )
            connection.execute(
                "DELETE FROM club_feedback WHERE club_id = ? "
                "AND (student_id = ? OR instructor_id = ?)",
                (club_id, member_id, member_id),
            )
            connection.execute(
                "DELETE FROM plan_data.lesson_plans "
                "WHERE club_id = ? AND created_by = ?",
                (club_id, member_id),
            )
            connection.execute(
                "DELETE FROM member_data.memberships "
                "WHERE student_id = ? AND club_id = ?",
                (member_id, club_id),
            )
    except (sqlite3.Error, OSError):
        for file_path, contents in removed_files:
            try:
                file_path.write_bytes(contents)
            except OSError as restore_error:
                raise OSError(
                    "Member removal failed and a lesson plan could not be restored."
                ) from restore_error
        raise


def validate_club_event(payload):
    title = payload.get("title")
    if not isinstance(title, str):
        raise ValueError("Enter an event title between 2 and 120 characters.")
    title = " ".join(title.split())
    if not 2 <= len(title) <= 120:
        raise ValueError("Enter an event title between 2 and 120 characters.")

    description = payload.get("description", "")
    location = payload.get("location", "")
    if not isinstance(description, str) or len(description) > 2000:
        raise ValueError("Event details must be 2,000 characters or fewer.")
    if not isinstance(location, str) or len(location) > 160:
        raise ValueError("Event location must be 160 characters or fewer.")

    starts_at = payload.get("starts_at")
    ends_at = payload.get("ends_at")
    try:
        starts = datetime.fromisoformat(starts_at)
        ends = datetime.fromisoformat(ends_at)
    except (TypeError, ValueError) as error:
        raise ValueError("Enter valid event start and end dates and times.") from error
    if starts.tzinfo != ends.tzinfo or ends <= starts:
        raise ValueError("The event end must be after its start.")
    return {
        "title": title,
        "description": description.strip(),
        "starts_at": starts.isoformat(),
        "ends_at": ends.isoformat(),
        "location": location.strip(),
    }


def list_club_events(user_id, club_id):
    require_club_member(user_id, club_id)
    with get_connection(CLUBS_DB_PATH) as connection:
        events = connection.execute(
            """
            SELECT id, title, description, starts_at, ends_at, location, created_at
            FROM club_events WHERE club_id = ?
            ORDER BY starts_at, id
            """,
            (club_id,),
        ).fetchall()
    return [dict(event) for event in events]


def create_club_event(user_id, club_id, payload):
    require_club_manager(user_id, club_id)
    event = validate_club_event(payload)
    with get_connection(CLUBS_DB_PATH) as connection:
        cursor = connection.execute(
            """
            INSERT INTO club_events (
                club_id, title, description, starts_at, ends_at, location, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                club_id,
                event["title"],
                event["description"],
                event["starts_at"],
                event["ends_at"],
                event["location"],
                user_id,
            ),
        )
        event["id"] = cursor.lastrowid
    return event


def update_club_event(user_id, club_id, event_id, payload):
    require_club_manager(user_id, club_id)
    event = validate_club_event(payload)
    with get_connection(CLUBS_DB_PATH) as connection:
        result = connection.execute(
            """
            UPDATE club_events
            SET title = ?, description = ?, starts_at = ?, ends_at = ?, location = ?
            WHERE id = ? AND club_id = ?
            """,
            (
                event["title"],
                event["description"],
                event["starts_at"],
                event["ends_at"],
                event["location"],
                event_id,
                club_id,
            ),
        )
        if result.rowcount == 0:
            raise LookupError("That club event was not found.")
    event["id"] = event_id
    return event


def delete_club_event(user_id, club_id, event_id):
    require_club_manager(user_id, club_id)
    with get_connection(CLUBS_DB_PATH) as connection:
        result = connection.execute(
            "DELETE FROM club_events WHERE id = ? AND club_id = ?",
            (event_id, club_id),
        )
        if result.rowcount == 0:
            raise LookupError("That club event was not found.")


def list_personal_events(user_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        events = connection.execute(
            """
            SELECT id, title, description, starts_at, ends_at, location, created_at
            FROM personal_events WHERE owner_id = ?
            ORDER BY starts_at, id
            """,
            (user_id,),
        ).fetchall()
    return [dict(event) for event in events]


def create_personal_event(user_id, payload):
    event = validate_club_event(payload)
    with get_connection(CLUBS_DB_PATH) as connection:
        cursor = connection.execute(
            """
            INSERT INTO personal_events (
                owner_id, title, description, starts_at, ends_at, location
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                event["title"],
                event["description"],
                event["starts_at"],
                event["ends_at"],
                event["location"],
            ),
        )
        event["id"] = cursor.lastrowid
    return event


def update_personal_event(user_id, event_id, payload):
    event = validate_club_event(payload)
    with get_connection(CLUBS_DB_PATH) as connection:
        result = connection.execute(
            """
            UPDATE personal_events
            SET title = ?, description = ?, starts_at = ?, ends_at = ?, location = ?
            WHERE id = ? AND owner_id = ?
            """,
            (
                event["title"],
                event["description"],
                event["starts_at"],
                event["ends_at"],
                event["location"],
                event_id,
                user_id,
            ),
        )
        if result.rowcount == 0:
            raise LookupError("That personal event was not found.")
    event["id"] = event_id
    return event


def delete_personal_event(user_id, event_id):
    with get_connection(CLUBS_DB_PATH) as connection:
        result = connection.execute(
            "DELETE FROM personal_events WHERE id = ? AND owner_id = ?",
            (event_id, user_id),
        )
        if result.rowcount == 0:
            raise LookupError("That personal event was not found.")


def validate_lesson_plan_file(filename, contents):
    if not isinstance(filename, str) or not isinstance(contents, bytes):
        raise ValueError("Choose a PDF, Word, or PowerPoint lesson plan.")
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    extension = Path(filename).suffix.lower()
    if not filename or len(filename) > 255 or extension not in (".pdf", ".docx", ".pptx"):
        raise ValueError("Lesson plans must be PDF, DOCX, or PPTX files.")
    if not contents or len(contents) > MAX_UPLOAD_BYTES:
        raise ValueError("Lesson plans must be between 1 byte and 10 MB.")

    media_types = {
        ".pdf": ("application/pdf", b"%PDF-"),
        ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", None),
        ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", None),
    }
    media_type, signature = media_types[extension]
    if signature and not contents.startswith(signature):
        raise ValueError("The uploaded file does not match its file type.")
    if extension in (".docx", ".pptx"):
        expected_entry = (
            "word/document.xml" if extension == ".docx" else "ppt/presentation.xml"
        )
        try:
            with zipfile.ZipFile(io.BytesIO(contents)) as archive:
                valid_document = expected_entry in archive.namelist()
        except zipfile.BadZipFile as error:
            raise ValueError("The uploaded office document is not valid.") from error
        if not valid_document:
            raise ValueError("The uploaded file does not match its file type.")
    return filename, media_type


def create_lesson_plan(user_id, club_id, title, description, filename, contents):
    require_club_manager(user_id, club_id)
    if not isinstance(title, str):
        raise ValueError("Enter a lesson plan title between 2 and 120 characters.")
    title = " ".join(title.split())
    if not 2 <= len(title) <= 120:
        raise ValueError("Enter a lesson plan title between 2 and 120 characters.")
    if not isinstance(description, str) or len(description) > 2000:
        raise ValueError("Lesson plan details must be 2,000 characters or fewer.")
    filename, media_type = validate_lesson_plan_file(filename, contents)
    storage_key = f"{uuid.uuid4().hex}{Path(filename).suffix.lower()}"
    LESSON_PLAN_DIR.mkdir(parents=True, exist_ok=True)
    file_path = LESSON_PLAN_DIR / storage_key
    file_path.write_bytes(contents)
    try:
        with get_connection(LESSON_PLANS_DB_PATH) as connection:
            cursor = connection.execute(
                """
                INSERT INTO lesson_plans (
                    club_id, title, description, original_filename, storage_key,
                    media_type, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    club_id,
                    title,
                    description.strip(),
                    filename,
                    storage_key,
                    media_type,
                    user_id,
                ),
            )
            plan_id = cursor.lastrowid
            created_at = connection.execute(
                "SELECT created_at FROM lesson_plans WHERE id = ?", (plan_id,)
            ).fetchone()["created_at"]
    except sqlite3.Error:
        file_path.unlink(missing_ok=True)
        raise
    return {
        "id": plan_id,
        "title": title,
        "description": description.strip(),
        "original_filename": filename,
        "created_at": created_at,
    }


def list_lesson_plans(user_id, club_id):
    access = require_club_member(user_id, club_id)
    if not access["can_manage"] and not access["can_view_plans"]:
        raise PermissionError("Your club instructor has not shared any plans with you.")
    with get_connection(LESSON_PLANS_DB_PATH) as connection:
        plans = connection.execute(
            """
            SELECT id, title, description, original_filename, media_type, created_at
            FROM lesson_plans WHERE club_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (club_id,),
        ).fetchall()
    return [dict(plan) for plan in plans]


def get_lesson_plan_download(user_id, plan_id):
    with get_connection(LESSON_PLANS_DB_PATH) as connection:
        plan = connection.execute(
            "SELECT * FROM lesson_plans WHERE id = ?", (plan_id,)
        ).fetchone()
    if plan is None:
        raise LookupError("That lesson plan was not found.")
    access = require_club_member(user_id, plan["club_id"])
    if not access["can_manage"] and not access["can_view_plans"]:
        raise PermissionError("Your club instructor has not shared this lesson plan.")
    file_path = lesson_plan_storage_path(plan["storage_key"])
    return dict(plan), file_path.read_bytes()


def lesson_plan_storage_path(storage_key):
    if not re.fullmatch(r"[a-f0-9]{32}\.(pdf|docx|pptx)", storage_key):
        raise OSError("The stored lesson plan has an invalid file name.")
    file_path = (LESSON_PLAN_DIR / storage_key).resolve()
    if file_path.parent != LESSON_PLAN_DIR.resolve():
        raise OSError("The stored lesson plan path is invalid.")
    return file_path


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

    def read_multipart(self):
        content_type = self.headers.get("Content-Type", "")
        content_type_message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\n\r\n".encode("ascii", errors="strict")
        )
        if content_type_message.get_content_type() != "multipart/form-data":
            raise ValueError("Content-Type must be multipart/form-data.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid request length.") from error
        if length <= 0:
            raise ValueError("A lesson plan upload is required.")
        if length > MAX_UPLOAD_BYTES + 65_536:
            raise OverflowError("Lesson plans must be 10 MB or smaller.")
        body = self.rfile.read(length)
        message = BytesParser(policy=policy.default).parsebytes(
            f"MIME-Version: 1.0\r\nContent-Type: {content_type}\r\n\r\n".encode(
                "ascii", errors="strict"
            )
            + body
        )
        if not message.is_multipart():
            raise ValueError("The upload form is invalid.")
        fields = {}
        uploaded_file = None
        for part in message.iter_parts():
            if part.get_content_disposition() != "form-data":
                continue
            name = part.get_param("name", header="content-disposition")
            if name not in ("title", "description", "file"):
                raise ValueError("The upload form contains an unexpected field.")
            contents = part.get_payload(decode=True) or b""
            filename = part.get_filename()
            if filename is not None:
                if name != "file" or uploaded_file is not None:
                    raise ValueError("Upload one lesson plan file at a time.")
                uploaded_file = (filename, contents)
            else:
                if name in fields:
                    raise ValueError("The upload form contains duplicate fields.")
                try:
                    fields[name] = contents.decode(part.get_content_charset() or "utf-8")
                except UnicodeDecodeError as error:
                    raise ValueError("The upload form must use UTF-8 text.") from error
        if uploaded_file is None:
            raise ValueError("Choose a PDF, Word, or PowerPoint lesson plan.")
        return fields, uploaded_file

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

    def send_lesson_plan(self, plan, contents):
        fallback_name = re.sub(
            r"[^A-Za-z0-9._-]", "_", plan["original_filename"]
        ) or "lesson-plan"
        disposition = (
            f'attachment; filename="{fallback_name}"; '
            f"filename*=UTF-8''{quote(plan['original_filename'])}"
        )
        self.send_response(200)
        self.send_header("Content-Type", plan["media_type"])
        self.send_header("Content-Length", str(len(contents)))
        self.send_header("Content-Disposition", disposition)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(contents)

    def send_club_feature_error(self, error, operation):
        if isinstance(error, LookupError):
            self.send_json(404, {"error": str(error)})
        elif isinstance(error, PermissionError):
            self.send_json(403, {"error": str(error)})
        elif isinstance(error, ValueError):
            self.send_json(400, {"error": str(error)})
        elif isinstance(error, sqlite3.Error):
            self.log_error("Database error while %s", operation)
            self.send_json(500, {"error": "Could not complete the club request."})
        elif isinstance(error, OSError):
            self.log_error("File error while %s: %s", operation, error)
            message = (
                "Could not remove all of this member's club data."
                if operation == "removing a club member"
                else "Could not read or save the lesson plan."
            )
            self.send_json(500, {"error": message})

    def do_GET(self):
        path = urlparse(self.path).path
        pages = {
            "/": ("home.html", "authenticated"),
            "/club": ("club.html", "authenticated"),
            "/members": ("members.html", "instructor"),
            "/calendar": ("calendar.html", "authenticated"),
            "/lesson-plans": ("lesson-plans.html", "authenticated"),
            "/training": ("training.html", "student"),
            "/kata": ("kata.html", "authenticated"),
            "/techniques": ("techniques.html", "authenticated"),
            "/kumite": ("kumite.html", "student"),
            "/feedback": ("feedback.html", "authenticated"),
            "/training-plan": ("training-plan.html", "student"),
            "/nutrition": ("nutrition.html", "student"),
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
        if re.fullmatch(r"/clubs/\d+(?:/calendar)?", path):
            if self.request_user() is None:
                self.send_redirect("/student/login")
                return
            filename = "calendar.html" if path.endswith("/calendar") else "club-detail.html"
            self.serve_static(filename)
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
                    200, {"clubs": list_mode_clubs(user)}
                )
            except sqlite3.Error:
                self.log_error("Database error while loading student clubs")
                self.send_json(500, {"error": "Could not load club information."})
            return
        if path == "/api/my-clubs":
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                self.send_json(200, {"clubs": list_mode_clubs(user)})
            except sqlite3.Error:
                self.log_error("Database error while loading club memberships")
                self.send_json(500, {"error": "Could not load club information."})
            return
        if path == "/api/feedback":
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                if user["role"] == "instructor":
                    club = get_instructor_club(user["id"])
                    if club is None:
                        self.send_json(
                            200, {"club": None, "students": [], "feedback": []}
                        )
                        return
                    students = [
                        member for member in club["members"]
                        if member["club_role"] == "student"
                    ]
                    self.send_json(
                        200,
                        {
                            "club": {
                                "id": club["id"],
                                "name": club["name"],
                            },
                            "students": students,
                            "feedback": list_club_feedback(club["id"]),
                        },
                    )
                else:
                    self.send_json(
                        200, {"feedback": list_student_feedback(user["id"])}
                    )
            except sqlite3.Error:
                self.log_error("Database error while loading personal feedback")
                self.send_json(500, {"error": "Could not load personal feedback."})
            return
        tracker_parts = path.strip("/").split("/")
        if (
            len(tracker_parts) == 4
            and tracker_parts[:3] == ["api", "student", "trackers"]
        ):
            user = self.require_role("student")
            if user is None:
                return
            try:
                self.send_json(
                    200,
                    {
                        "entries": list_student_tracker_entries(
                            user["id"], tracker_parts[3]
                        )
                    },
                )
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except sqlite3.Error:
                self.log_error("Database error while loading personal tracker entries")
                self.send_json(500, {"error": "Could not load your tracking entries."})
            return
        if path == "/api/personal-events":
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                self.send_json(200, {"events": list_personal_events(user["id"])})
            except sqlite3.Error:
                self.log_error("Database error while loading personal calendar events")
                self.send_json(500, {"error": "Could not load your personal events."})
            return
        parts = path.strip("/").split("/")
        if len(parts) == 4 and parts[:2] == ["api", "clubs"]:
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                club_id = int(parts[2])
            except ValueError:
                self.send_json(404, {"error": "Not found"})
                return
            try:
                if parts[3] == "events":
                    require_mode_club_access(user, club_id)
                    self.send_json(
                        200, {"events": list_club_events(user["id"], club_id)}
                    )
                elif parts[3] == "lesson-plans":
                    require_mode_club_access(user, club_id)
                    self.send_json(
                        200, {"plans": list_lesson_plans(user["id"], club_id)}
                    )
                elif parts[3] == "members":
                    require_mode_club_manager(user, club_id)
                    self.send_json(
                        200,
                        {
                            "members": get_club_members(club_id),
                            "grades": get_karate_grades(),
                            "owner": {
                                "id": user["id"],
                                "username": user["username"],
                            },
                        },
                    )
                else:
                    self.send_json(404, {"error": "Not found"})
            except (LookupError, PermissionError, sqlite3.Error, OSError) as error:
                self.send_club_feature_error(error, "loading club information")
            return
        if (
            len(parts) == 4
            and parts[:2] == ["api", "lesson-plans"]
            and parts[3] == "download"
        ):
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                plan_id = int(parts[2])
                plan, contents = get_lesson_plan_download(user["id"], plan_id)
                require_mode_club_access(user, plan["club_id"])
                self.send_lesson_plan(plan, contents)
            except ValueError as error:
                self.send_club_feature_error(error, "loading a lesson plan")
            except (LookupError, PermissionError, sqlite3.Error, OSError) as error:
                self.send_club_feature_error(error, "loading a lesson plan")
            return
        self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        parts = path.strip("/").split("/")
        if (
            len(parts) == 4
            and parts[:2] == ["api", "clubs"]
            and parts[3] == "transfer"
        ):
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                club_id = int(parts[2])
                payload = self.read_json()
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
                return
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
                return
            try:
                require_mode_club_manager(user, club_id)
                transfer = transfer_club_ownership(
                    user["id"],
                    club_id,
                    payload.get("new_owner_id"),
                    payload.get("password"),
                )
                self.send_json(200, {"transfer": transfer})
            except (LookupError, PermissionError, ValueError, sqlite3.Error) as error:
                self.send_club_feature_error(error, "transferring club ownership")
            return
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
        if path == "/api/personal-events":
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                payload = self.read_json()
                event = create_personal_event(user["id"], payload)
                self.send_json(201, {"event": event})
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except sqlite3.Error:
                self.log_error("Database error while creating personal calendar event")
                self.send_json(500, {"error": "Could not save your personal event."})
            return
        parts = path.strip("/").split("/")
        if (
            len(parts) == 4
            and parts[:2] == ["api", "feedback"]
            and parts[3] == "acknowledge"
        ):
            user = self.require_role("student")
            if user is None:
                return
            try:
                feedback_id = int(parts[2])
                result = acknowledge_club_feedback(user["id"], feedback_id)
                self.send_json(200, {"feedback": result})
            except ValueError:
                self.send_json(404, {"error": "Not found"})
            except LookupError as error:
                self.send_json(404, {"error": str(error)})
            except sqlite3.Error:
                self.log_error("Database error while acknowledging personal feedback")
                self.send_json(500, {"error": "Could not acknowledge the feedback."})
            return
        if (
            len(parts) == 4
            and parts[:3] == ["api", "student", "trackers"]
        ):
            user = self.require_role("student")
            if user is None:
                return
            try:
                payload = self.read_json()
                entry = save_student_tracker_entry(
                    user["id"], parts[3], payload
                )
                self.send_json(201, {"entry": entry})
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except sqlite3.Error:
                self.log_error("Database error while saving a personal tracker entry")
                self.send_json(500, {"error": "Could not save your tracking entry."})
            return
        if (
            len(parts) == 4
            and parts[:2] == ["api", "clubs"]
            and parts[3] == "feedback"
        ):
            user = self.require_role("instructor")
            if user is None:
                return
            try:
                club_id = int(parts[2])
            except ValueError:
                self.send_json(404, {"error": "Not found"})
                return
            try:
                require_mode_club_manager(user, club_id)
                payload = self.read_json()
                feedback = create_club_feedback(
                    user["id"],
                    club_id,
                    payload.get("student_id"),
                    payload.get("feedback"),
                    payload.get("work_on", ""),
                )
                self.send_json(201, {"feedback": feedback})
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except (LookupError, PermissionError) as error:
                self.send_club_feature_error(error, "saving club feedback")
            except sqlite3.Error:
                self.log_error("Database error while saving club feedback")
                self.send_json(500, {"error": "Could not save the feedback."})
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
        if (
            len(parts) == 4
            and parts[:2] == ["api", "clubs"]
            and parts[3] in ("events", "lesson-plans")
        ) or (
            len(parts) == 5
            and parts[:2] == ["api", "clubs"]
            and parts[3] == "members"
        ):
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                club_id = int(parts[2])
                target_id = int(parts[4]) if len(parts) == 5 else None
            except ValueError:
                self.send_json(404, {"error": "Not found"})
                return
            try:
                require_mode_club_manager(user, club_id)
                if parts[3] == "lesson-plans":
                    fields, (filename, contents) = self.read_multipart()
                    result = create_lesson_plan(
                        user["id"],
                        club_id,
                        fields.get("title", ""),
                        fields.get("description", ""),
                        filename,
                        contents,
                    )
                    self.send_json(201, {"plan": result})
                    return
                payload = self.read_json()
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
                return
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
                return
            except (LookupError, PermissionError, sqlite3.Error, OSError) as error:
                self.send_club_feature_error(error, "saving a lesson plan")
                return
            try:
                if parts[3] == "events":
                    result = create_club_event(user["id"], club_id, payload)
                    self.send_json(201, {"event": result})
                else:
                    result = update_club_member_permissions(
                        user["id"],
                        club_id,
                        target_id,
                        payload.get("club_role"),
                        payload.get("grade"),
                    )
                    self.send_json(200, {"member": result})
            except (LookupError, PermissionError, ValueError, sqlite3.Error, OSError) as error:
                self.send_club_feature_error(error, "updating club content")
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

    def do_PUT(self):
        parts = urlparse(self.path).path.strip("/").split("/")
        if (
            len(parts) == 5
            and parts[:3] == ["api", "student", "trackers"]
        ):
            user = self.require_role("student")
            if user is None:
                return
            try:
                entry_id = int(parts[4])
                payload = self.read_json()
                entry = save_student_tracker_entry(
                    user["id"], parts[3], payload, entry_id
                )
                self.send_json(200, {"entry": entry})
            except OverflowError as error:
                self.send_json(413, {"error": str(error)})
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except LookupError as error:
                self.send_json(404, {"error": str(error)})
            except sqlite3.Error:
                self.log_error("Database error while updating a personal tracker entry")
                self.send_json(500, {"error": "Could not update your tracking entry."})
            return
        if len(parts) == 3 and parts[:2] == ["api", "personal-events"]:
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                event_id = int(parts[2])
            except ValueError:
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
            try:
                event = update_personal_event(user["id"], event_id, payload)
                self.send_json(200, {"event": event})
            except (LookupError, ValueError, sqlite3.Error) as error:
                self.send_club_feature_error(error, "updating a personal event")
            return
        if (
            len(parts) != 5
            or parts[:2] != ["api", "clubs"]
            or parts[3] != "events"
        ):
            self.send_json(404, {"error": "Not found"})
            return
        user = self.request_user()
        if user is None:
            self.send_json(401, {"error": "Please sign in."})
            return
        try:
            club_id = int(parts[2])
            event_id = int(parts[4])
        except ValueError:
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
        try:
            require_mode_club_manager(user, club_id)
            event = update_club_event(user["id"], club_id, event_id, payload)
            self.send_json(200, {"event": event})
        except (LookupError, PermissionError, ValueError, sqlite3.Error) as error:
            self.send_club_feature_error(error, "updating a club event")

    def do_DELETE(self):
        parts = urlparse(self.path).path.strip("/").split("/")
        if (
            len(parts) == 4
            and parts[:3] == ["api", "student", "clubs"]
        ):
            user = self.require_role("student")
            if user is None:
                return
            try:
                club_id = int(parts[3])
            except ValueError:
                self.send_json(404, {"error": "Not found"})
                return
            try:
                require_mode_club_access(user, club_id)
                remove_club_member(club_id, user["id"])
                self.send_json(200, {"message": "You left the club."})
            except (LookupError, PermissionError, sqlite3.Error, OSError) as error:
                self.send_club_feature_error(error, "removing a club member")
            return
        if (
            len(parts) == 5
            and parts[:2] == ["api", "clubs"]
            and parts[3] == "members"
        ):
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                club_id = int(parts[2])
                member_id = int(parts[4])
            except ValueError:
                self.send_json(404, {"error": "Not found"})
                return
            try:
                require_mode_club_manager(user, club_id)
                remove_club_member(club_id, member_id)
                self.send_json(200, {"message": "Member removed from the club."})
            except (LookupError, PermissionError, sqlite3.Error, OSError) as error:
                self.send_club_feature_error(error, "removing a club member")
            return
        if (
            len(parts) == 5
            and parts[:3] == ["api", "student", "trackers"]
        ):
            user = self.require_role("student")
            if user is None:
                return
            try:
                entry_id = int(parts[4])
                delete_student_tracker_entry(user["id"], parts[3], entry_id)
                self.send_json(200, {"message": "Tracking entry deleted."})
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except LookupError as error:
                self.send_json(404, {"error": str(error)})
            except sqlite3.Error:
                self.log_error("Database error while deleting a personal tracker entry")
                self.send_json(500, {"error": "Could not delete your tracking entry."})
            return
        if len(parts) == 3 and parts[:2] == ["api", "personal-events"]:
            user = self.request_user()
            if user is None:
                self.send_json(401, {"error": "Please sign in."})
                return
            try:
                event_id = int(parts[2])
            except ValueError:
                self.send_json(404, {"error": "Not found"})
                return
            try:
                delete_personal_event(user["id"], event_id)
                self.send_json(200, {"message": "Personal event deleted."})
            except (LookupError, sqlite3.Error) as error:
                self.send_club_feature_error(error, "deleting a personal event")
            return
        if (
            len(parts) != 5
            or parts[:2] != ["api", "clubs"]
            or parts[3] != "events"
        ):
            self.send_json(404, {"error": "Not found"})
            return
        user = self.request_user()
        if user is None:
            self.send_json(401, {"error": "Please sign in."})
            return
        try:
            club_id = int(parts[2])
            event_id = int(parts[4])
        except ValueError:
            self.send_json(404, {"error": "Not found"})
            return
        try:
            require_mode_club_manager(user, club_id)
            delete_club_event(user["id"], club_id, event_id)
            self.send_json(200, {"message": "Event deleted."})
        except (LookupError, PermissionError, sqlite3.Error) as error:
            self.send_club_feature_error(error, "deleting a club event")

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
