"""
Campus Complaint & Maintenance Management System
Local HTTP Server & PostgreSQL Database Backend

Database: campus_complaints (4 relational tables)
- users
- categories
- complaints
- complaint_history
"""

from datetime import datetime
import hashlib
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
import re
import secrets
import subprocess
import sys
from urllib.parse import parse_qs, urlparse

import psycopg
from psycopg import sql
from dotenv import load_dotenv
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ON_RENDER = os.environ.get("RENDER") == "true"
ON_VERCEL = os.environ.get("VERCEL") == "1"
if not (ON_RENDER or ON_VERCEL):
    load_dotenv(os.path.join(BASE_DIR, ".env"), interpolate=False)
DATABASE_URL = (os.environ.get("NEON_DATABASE_URL") if ON_VERCEL else None) or os.environ.get("DATABASE_URL")
DB_DIR = os.path.join(BASE_DIR, "database")
DB_SCHEMA = os.path.join(DB_DIR, "campus_complaints.sql")
DB_SETTINGS = {
    "host": os.environ.get("PGHOST", "localhost"),
    "port": os.environ.get("PGPORT", "5432"),
    "dbname": os.environ.get("PGDATABASE", "campus_complaints"),
}
APPLICATION_TABLES = ("users", "categories", "complaints", "complaint_history")
TABLE_KEYS = ("user_id", "category_id", "complaint_id", "history_id")
HOST = "0.0.0.0" if ON_RENDER else "127.0.0.1"
PORT = int(os.environ.get("PORT", "10000") if ON_RENDER else os.environ.get("CCMS_PORT", "8090"))

ALLOWED_PRIORITIES = {"Low", "Medium", "High"}
ALLOWED_STATUSES = {"Pending", "In Progress", "Resolved", "Rejected"}
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

# In-memory session tokens: token -> {user_id, full_name, reg_no, department, email, role}
SESSIONS = {}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> tuple[bool, bool]:
    """Verify password and indicate whether a legacy plaintext password should be upgraded."""
    if stored.startswith("pbkdf2_sha256$"):
        parts = stored.split("$", 2)
        if len(parts) != 3:
            return False, False
        _, salt, expected_hex = parts
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
        return hmac.compare_digest(dk.hex(), expected_hex), False
    return hmac.compare_digest(password, stored), True


def get_connection() -> psycopg.Connection:
    if DATABASE_URL:
        return psycopg.connect(DATABASE_URL, connect_timeout=10, row_factory=dict_row)
    return psycopg.connect(**DB_SETTINGS, row_factory=dict_row)


def init_db() -> None:
    admin_password = "admin123"
    if ON_RENDER or ON_VERCEL:
        if not DATABASE_URL:
            raise SystemExit("A hosted PostgreSQL connection URL is required.")
        admin_password = os.environ.get("CCMS_ADMIN_PASSWORD", "")
        if len(admin_password.strip()) < 16:
            raise SystemExit("Set CCMS_ADMIN_PASSWORD to at least 16 characters on the hosted deployment.")

    with open(DB_SCHEMA, encoding="utf-8") as schema, get_connection() as conn:
        if ON_VERCEL:
            # Serialize first startup across separate serverless instances.
            conn.execute("SELECT pg_advisory_xact_lock(771148329)")
        conn.execute(schema.read())
        if ON_VERCEL:
            conn.execute(
                """
                CREATE SCHEMA IF NOT EXISTS ccms_private;
                CREATE TABLE IF NOT EXISTS ccms_private.sessions (
                    token_digest BYTEA PRIMARY KEY,
                    user_id BIGINT NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
                    expires_at TIMESTAMPTZ NOT NULL
                );
                """
            )

        # Seed default facility categories if empty
        cat_count = conn.execute("SELECT COUNT(*) AS count FROM categories").fetchone()["count"]
        if cat_count == 0:
            conn.cursor().executemany(
                "INSERT INTO categories (name, sla_hours) VALUES (%s, %s)",
                [
                    ("Classrooms", 24),
                    ("Laboratories", 12),
                    ("Furniture", 48),
                    ("Electricity", 6),
                    ("Internet Connectivity", 8),
                ],
            )

        # Ensure default administrator account exists
        admin_exists = conn.execute(
            "SELECT 1 FROM users WHERE role = 'admin' LIMIT 1"
        ).fetchone()
        if not admin_exists:
            conn.execute(
                """
                INSERT INTO users (full_name, reg_no, department, email, password, role, created_at)
                VALUES (%s, %s, %s, %s, %s, 'admin', %s)
                """,
                (
                    "Campus Administrator",
                    "ADMIN-01",
                    "Estate & Maintenance Office",
                    "admin@cui.edu.pk",
                    hash_password(admin_password),
                    now_iso(),
                ),
            )


def session_digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def export_hosted_sql() -> bytes:
    # Vercel functions do not need a system pg_dump binary. Use PostgreSQL's
    # text COPY format and the existing schema to produce a psql-readable dump.
    with open(DB_SCHEMA, "rb") as schema:
        dump = bytearray(b"BEGIN;\nSET LOCAL search_path = public;\nSET LOCAL client_encoding = 'UTF8';\n")
        dump.extend(schema.read())
        dump.extend(b"\n")
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute("SET LOCAL client_encoding = 'UTF8'")
        for table, key in zip(APPLICATION_TABLES, TABLE_KEYS, strict=True):
            qualified = sql.Identifier("public", table)
            dump.extend(sql.SQL("COPY {} FROM STDIN;\n").format(qualified).as_string(conn).encode())
            with cursor.copy(sql.SQL("COPY {} TO STDOUT").format(qualified)) as rows:
                for row in rows:
                    dump.extend(row)
            dump.extend(b"\\.\n")
            cursor.execute(
                """
                SELECT pg_get_serial_sequence(%s, %s) AS sequence,
                       COALESCE(last_value, 1) AS value, last_value IS NOT NULL AS called
                FROM pg_sequences
                WHERE quote_ident(schemaname) || '.' || quote_ident(sequencename) = pg_get_serial_sequence(%s, %s)
                """,
                (f"public.{table}", key, f"public.{table}", key),
            )
            identity = cursor.fetchone()
            dump.extend(
                sql.SQL("SELECT pg_catalog.setval({}, {}, {});\n")
                .format(*(sql.Literal(identity[field]) for field in ("sequence", "value", "called")))
                .as_string(conn)
                .encode()
            )
    dump.extend(b"COMMIT;\n")
    return bytes(dump)


class AppHandler(BaseHTTPRequestHandler):
    server_version = "CCMS/1.0"

    def log_message(self, format: str, *args) -> None:
        # Clean console log
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {self.address_string()} - {format % args}")

    def send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self) -> dict | None:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > 1_000_000:
            return None
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def get_current_user(self) -> dict | None:
        token = self.headers.get("X-Session-Token", "").strip()
        if not token:
            return None
        if ON_VERCEL:
            with get_connection() as conn:
                return conn.execute(
                    """
                    SELECT u.user_id, u.full_name, u.reg_no, u.department, u.email, u.role
                    FROM ccms_private.sessions s JOIN public.users u USING (user_id)
                    WHERE s.token_digest = %s AND s.expires_at > CURRENT_TIMESTAMP
                    """,
                    (session_digest(token),),
                ).fetchone()
        return SESSIONS.get(token)

    def require_auth(self, role: str | None = None) -> dict | None:
        user = self.get_current_user()
        if not user:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Authentication required. Please sign in."})
            return None
        if role and user["role"] != role:
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "You are not authorized for this action."})
            return None
        return user

    # -------------------- ROUTING --------------------
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            try:
                with get_connection() as conn:
                    conn.execute("SELECT 1")
            except psycopg.Error:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"status": "error", "database": "postgresql"})
                return
            self.send_json(HTTPStatus.OK, {"status": "ok", "database": "postgresql"})
            return
        if path == "/api/categories":
            self.handle_get_categories()
            return
        if path == "/api/complaints":
            self.handle_get_complaints(parse_qs(parsed.query))
            return
        if path == "/api/summary":
            self.handle_get_summary()
            return
        if path == "/api/export-sql":
            self.handle_export_sql()
            return
        if re.fullmatch(r"/api/complaints/\d+", path):
            complaint_id = int(path.rsplit("/", 1)[-1])
            self.handle_get_complaint_detail(complaint_id)
            return

        self.serve_static(path)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/register":
            self.handle_register()
            return
        if path == "/api/login":
            self.handle_login()
            return
        if path == "/api/logout":
            self.handle_logout()
            return
        if path == "/api/complaints":
            self.handle_create_complaint()
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found."})

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/complaints/(\d+)/status", path)
        if m:
            self.handle_update_status(int(m.group(1)))
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found."})

    # -------------------- STATIC FILES --------------------
    def serve_static(self, req_path: str) -> None:
        clean = "/index.html" if req_path == "/" else req_path
        rel = clean.lstrip("/")
        # Only allow top-level frontend files
        if rel not in {"index.html", "styles.css", "app.js"}:
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return

        full_path = os.path.join(BASE_DIR, rel)
        if not os.path.isfile(full_path):
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return

        mime, _ = mimetypes.guess_type(full_path)
        with open(full_path, "rb") as f:
            content = f.read()

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    # -------------------- API HANDLERS --------------------
    def handle_get_categories(self) -> None:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT category_id, name, sla_hours FROM categories ORDER BY category_id ASC"
            ).fetchall()
        self.send_json(HTTPStatus.OK, {"categories": rows})

    def handle_register(self) -> None:
        data = self.read_json_body()
        if not data:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON request body."})
            return

        full_name = str(data.get("full_name", "")).strip()
        reg_no = str(data.get("reg_no", "")).strip().upper()
        department = str(data.get("department", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))

        if not full_name or not reg_no or not department or not email or not password:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "All registration fields are required."})
            return
        if not EMAIL_RE.match(email):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Please enter a valid university email address."})
            return
        if len(password) < 6:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Password must be at least 6 characters long."})
            return

        with get_connection() as conn:
            dup = conn.execute(
                'SELECT 1 FROM users WHERE lower(email COLLATE "C") = %s OR upper(reg_no COLLATE "C") = %s LIMIT 1',
                (email, reg_no),
            ).fetchone()
            registered = None
            if not dup:
                registered = conn.execute(
                    """
                    INSERT INTO users (full_name, reg_no, department, email, password, role, created_at)
                    VALUES (%s, %s, %s, %s, %s, 'student', %s)
                    ON CONFLICT DO NOTHING
                    RETURNING user_id
                    """,
                    (full_name, reg_no, department, email, hash_password(password), now_iso()),
                ).fetchone()

        if registered is None:
            self.send_json(
                HTTPStatus.CONFLICT,
                {"error": "An account with this email or registration number already exists."},
            )
            return

        self.send_json(
            HTTPStatus.CREATED,
            {"message": "Student account created successfully.", "user_id": registered["user_id"]},
        )

    def handle_login(self) -> None:
        data = self.read_json_body()
        if not data:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON request body."})
            return

        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        expected_role = str(data.get("role", "")).strip().lower()

        if not email or not password:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Please enter both university email and password."})
            return
        if not EMAIL_RE.match(email):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Please enter a valid email address."})
            return

        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT user_id, full_name, reg_no, department, email, password, role
                FROM users
                WHERE lower(email COLLATE "C") = %s
                LIMIT 1
                """,
                (email,),
            ).fetchone()

            if not row:
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Invalid email or password."})
                return

            ok, needs_rehash = verify_password(password, row["password"])
            if not ok:
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Invalid email or password."})
                return

            if needs_rehash:
                conn.execute(
                    "UPDATE users SET password = %s WHERE user_id = %s",
                    (hash_password(password), row["user_id"]),
                )

        user = {
            "user_id": row["user_id"],
            "full_name": row["full_name"],
            "reg_no": row["reg_no"],
            "department": row["department"],
            "email": row["email"],
            "role": row["role"],
        }
        if expected_role in {"student", "admin"} and user["role"] != expected_role:
            role_label = "Administrator" if user["role"] == "admin" else "Student"
            self.send_json(
                HTTPStatus.FORBIDDEN,
                {"error": f"This account is registered as {role_label}. Please use the {role_label} Sign In."},
            )
            return

        token = secrets.token_hex(24)
        if ON_VERCEL:
            with get_connection() as conn:
                conn.execute("DELETE FROM ccms_private.sessions WHERE expires_at <= CURRENT_TIMESTAMP")
                conn.execute(
                    """
                    INSERT INTO ccms_private.sessions (token_digest, user_id, expires_at)
                    VALUES (%s, %s, CURRENT_TIMESTAMP + INTERVAL '24 hours')
                    """,
                    (session_digest(token), user["user_id"]),
                )
        else:
            SESSIONS[token] = user
        self.send_json(HTTPStatus.OK, {"token": token, "user": user})

    def handle_logout(self) -> None:
        token = self.headers.get("X-Session-Token", "").strip()
        if ON_VERCEL and token:
            with get_connection() as conn:
                conn.execute("DELETE FROM ccms_private.sessions WHERE token_digest = %s", (session_digest(token),))
        else:
            SESSIONS.pop(token, None)
        self.send_json(HTTPStatus.OK, {"message": "Signed out."})

    def handle_get_complaints(self, query: dict) -> None:
        user = self.require_auth()
        if not user:
            return

        clauses = []
        params = []

        if user["role"] == "student":
            clauses.append("c.student_id = %s")
            params.append(user["user_id"])
        else:
            cat_filter = (query.get("category_id") or [""])[0].strip()
            if cat_filter and cat_filter != "All":
                clauses.append("c.category_id = %s")
                params.append(int(cat_filter))

        status_filter = (query.get("status") or [""])[0].strip()
        if status_filter and status_filter != "All":
            clauses.append("c.status = %s")
            params.append(status_filter)

        search_q = (query.get("q") or [""])[0].strip().lower()
        if search_q:
            like = f"%{search_q}%"
            clauses.append(
                """(lower(c.tracking_code COLLATE "C") LIKE %s ESCAPE ''
                    OR lower(c.title COLLATE "C") LIKE %s ESCAPE ''
                    OR lower(c.location COLLATE "C") LIKE %s ESCAPE ''
                    OR lower(u.full_name COLLATE "C") LIKE %s ESCAPE ''
                    OR lower(u.reg_no COLLATE "C") LIKE %s ESCAPE '')"""
            )
            params.extend([like, like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT
                c.complaint_id, c.tracking_code, c.student_id, c.category_id,
                c.location, c.title, c.description, c.priority, c.status,
                c.admin_remarks, c.created_at, c.updated_at,
                u.full_name AS student_name, u.reg_no AS student_reg_no,
                cat.name AS category_name
            FROM complaints c
            JOIN users u ON u.user_id = c.student_id
            JOIN categories cat ON cat.category_id = c.category_id
            {where_sql}
            ORDER BY c.complaint_id DESC
        """

        with get_connection() as conn:
            rows = conn.execute(sql, params).fetchall()

        self.send_json(HTTPStatus.OK, {"complaints": rows})

    def handle_create_complaint(self) -> None:
        user = self.require_auth(role="student")
        if not user:
            return

        data = self.read_json_body()
        if not data:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON request body."})
            return

        try:
            category_id = int(data.get("category_id") or 0)
        except (TypeError, ValueError):
            category_id = 0

        location = str(data.get("location", "")).strip()
        priority = str(data.get("priority", "Medium")).strip()
        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()

        if not category_id or not location or not title or not description:
            self.send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Please fill in facility category, location, subject, and description."},
            )
            return
        if len(title) < 5 or len(description) < 10:
            self.send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Subject must be at least 5 characters and description at least 10 characters."},
            )
            return
        if priority not in ALLOWED_PRIORITIES:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid priority value."})
            return

        ts = now_iso()
        with get_connection() as conn:
            cat = conn.execute(
                "SELECT category_id FROM categories WHERE category_id = %s", (category_id,)
            ).fetchone()
            if not cat:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Selected facility category does not exist."})
                return

            # Keep the existing MAX(id) + 1 tracking format under concurrent submissions.
            conn.execute("LOCK TABLE complaints IN SHARE ROW EXCLUSIVE MODE")
            next_num = conn.execute(
                "SELECT COALESCE(MAX(complaint_id), 0) + 1 AS next_num FROM complaints"
            ).fetchone()["next_num"]
            tracking_code = f"CMP-2026-{next_num:03d}"

            complaint = conn.execute(
                """
                INSERT INTO complaints (
                    tracking_code, student_id, category_id, location, title,
                    description, priority, status, admin_remarks, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'Pending', '', %s, %s)
                RETURNING complaint_id
                """,
                (tracking_code, user["user_id"], category_id, location, title, description, priority, ts, ts),
            ).fetchone()
            complaint_id = complaint["complaint_id"]

            conn.execute(
                """
                INSERT INTO complaint_history (complaint_id, old_status, new_status, changed_by, remarks, changed_at)
                VALUES (%s, 'New', 'Pending', %s, 'Complaint submitted by student.', %s)
                """,
                (complaint_id, user["full_name"], ts),
            )

        self.send_json(
            HTTPStatus.CREATED,
            {
                "message": f"Complaint {tracking_code} has been submitted.",
                "complaint_id": complaint_id,
                "tracking_code": tracking_code,
            },
        )

    def handle_get_complaint_detail(self, complaint_id: int) -> None:
        user = self.require_auth()
        if not user:
            return

        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT
                    c.complaint_id, c.tracking_code, c.student_id, c.category_id,
                    c.location, c.title, c.description, c.priority, c.status,
                    c.admin_remarks, c.created_at, c.updated_at,
                    u.full_name AS student_name, u.reg_no AS student_reg_no,
                    cat.name AS category_name
                FROM complaints c
                JOIN users u ON u.user_id = c.student_id
                JOIN categories cat ON cat.category_id = c.category_id
                WHERE c.complaint_id = %s
                """,
                (complaint_id,),
            ).fetchone()

            if not row:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Complaint not found."})
                return

            if user["role"] == "student" and row["student_id"] != user["user_id"]:
                self.send_json(HTTPStatus.FORBIDDEN, {"error": "Access denied."})
                return

            history_rows = conn.execute(
                """
                SELECT history_id, complaint_id, old_status, new_status, changed_by, remarks, changed_at
                FROM complaint_history
                WHERE complaint_id = %s
                ORDER BY history_id DESC
                """,
                (complaint_id,),
            ).fetchall()

        self.send_json(
            HTTPStatus.OK,
            {"complaint": row, "history": history_rows},
        )

    def handle_update_status(self, complaint_id: int) -> None:
        user = self.require_auth(role="admin")
        if not user:
            return

        data = self.read_json_body()
        if not data:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON request body."})
            return

        new_status = str(data.get("status", "")).strip()
        remarks = str(data.get("remarks", "")).strip()

        if new_status not in ALLOWED_STATUSES:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid complaint status."})
            return
        if not remarks:
            self.send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Please enter administrator remarks explaining this update."},
            )
            return

        ts = now_iso()
        with get_connection() as conn:
            existing = conn.execute(
                "SELECT complaint_id, status FROM complaints WHERE complaint_id = %s FOR UPDATE",
                (complaint_id,),
            ).fetchone()
            if not existing:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Complaint not found."})
                return

            old_status = existing["status"]
            conn.execute(
                """
                UPDATE complaints
                SET status = %s, admin_remarks = %s, updated_at = %s
                WHERE complaint_id = %s
                """,
                (new_status, remarks, ts, complaint_id),
            )
            conn.execute(
                """
                INSERT INTO complaint_history (complaint_id, old_status, new_status, changed_by, remarks, changed_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (complaint_id, old_status, new_status, user["full_name"], remarks, ts),
            )

        self.send_json(HTTPStatus.OK, {"message": "Complaint status updated."})

    def handle_get_summary(self) -> None:
        user = self.require_auth(role="admin")
        if not user:
            return

        with get_connection() as conn:
            total = conn.execute("SELECT COUNT(*) AS count FROM complaints").fetchone()["count"]
            status_rows = conn.execute(
                "SELECT status, COUNT(*) AS count FROM complaints GROUP BY status"
            ).fetchall()
            status_counts = {r["status"]: r["count"] for r in status_rows}

            cat_rows = conn.execute(
                """
                SELECT cat.category_id, cat.name, COUNT(c.complaint_id) AS count
                FROM categories cat
                LEFT JOIN complaints c ON c.category_id = cat.category_id
                GROUP BY cat.category_id, cat.name
                ORDER BY cat.category_id ASC
                """
            ).fetchall()

            prio_rows = conn.execute(
                "SELECT priority, COUNT(*) AS count FROM complaints GROUP BY priority"
            ).fetchall()
            prio_counts = {r["priority"]: r["count"] for r in prio_rows}

        self.send_json(
            HTTPStatus.OK,
            {
                "total": total,
                "statuses": {
                    "Pending": status_counts.get("Pending", 0),
                    "In Progress": status_counts.get("In Progress", 0),
                    "Resolved": status_counts.get("Resolved", 0),
                    "Rejected": status_counts.get("Rejected", 0),
                },
                "by_category": cat_rows,
                "by_priority": {
                    "High": prio_counts.get("High", 0),
                    "Medium": prio_counts.get("Medium", 0),
                    "Low": prio_counts.get("Low", 0),
                },
            },
        )

    def handle_export_sql(self) -> None:
        user = self.require_auth(role="admin")
        if not user:
            return

        try:
            sql_dump = export_hosted_sql() if ON_VERCEL else export_with_pg_dump()
        except (OSError, psycopg.Error, subprocess.CalledProcessError):
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Database export failed."})
            return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/sql; charset=utf-8")
        self.send_header("Content-Disposition", 'attachment; filename="campus_complaints_export.sql"')
        self.send_header("Content-Length", str(len(sql_dump)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(sql_dump)


def export_with_pg_dump() -> bytes:
    command = [
        os.environ.get("PG_DUMP", "pg_dump"),
        "--no-password", "--no-owner", "--no-privileges", "--encoding=UTF8",
    ]
    command.extend(f"--table=public.{table}" for table in APPLICATION_TABLES)
    env = os.environ.copy()
    if DATABASE_URL:
        options = conninfo_to_dict(DATABASE_URL)
        if "password" in options:
            env["PGPASSWORD"] = options.pop("password")
        command.append(f"--dbname={make_conninfo(**options)}")
    else:
        env.update(PGHOST=DB_SETTINGS["host"], PGPORT=DB_SETTINGS["port"], PGDATABASE=DB_SETTINGS["dbname"])
    return subprocess.run(command, env=env, stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout


def set_admin_password(new_password: str) -> None:
    init_db()
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET password = %s WHERE role = 'admin'",
            (hash_password(new_password),),
        )
    print("Administrator password updated securely.")


def run() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--set-admin-password":
        pw = sys.argv[2].strip()
        if len(pw) < 6:
            print("Error: Password must be at least 6 characters.")
            sys.exit(1)
        set_admin_password(pw)
        return

    init_db()
    server = ThreadingHTTPServer((HOST, PORT), AppHandler)
    print("PostgreSQL database ready.")
    print(f"Server running at: http://{HOST}:{PORT}")
    print("Press Ctrl+C to stop the server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
        server.server_close()


if __name__ == "__main__":
    run()
