import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
# OneDrive paths can cause SQLite I/O lock issues on some setups.
# Use a local temp DB by default, with optional override via ERS_DB_PATH.
DB_PATH = Path(os.getenv("ERS_DB_PATH", str(Path(os.getenv("TEMP", ".")) / "exam_reg_prototype.db")))
HOST = "127.0.0.1"
PORT = 8000

TOKENS: dict[str, dict] = {}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student','officer','admin'))
        );

        CREATE TABLE IF NOT EXISTS exams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL,
            exam_date TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            seats_available INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            exam_id INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('CONFIRMED','CANCELLED')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(student_id, exam_id),
            FOREIGN KEY(student_id) REFERENCES users(id),
            FOREIGN KEY(exam_id) REFERENCES exams(id)
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_username TEXT NOT NULL,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            result TEXT NOT NULL,
            timestamp TEXT NOT NULL
        );
        """
    )

    users_count = cur.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    if users_count == 0:
        cur.executemany(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            [
                ("student1", "pass123", "student"),
                ("student2", "pass123", "student"),
                ("officer1", "pass123", "officer"),
                ("admin1", "pass123", "admin"),
            ],
        )

    exams_count = cur.execute("SELECT COUNT(*) AS c FROM exams").fetchone()["c"]
    if exams_count == 0:
        cur.executemany(
            """
            INSERT INTO exams (code, title, exam_date, capacity, seats_available)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("EXAM-CS301-MID-2026", "CS301 Midterm", "2026-05-20 09:00", 2, 2),
                ("EXAM-CS402-FINAL-2026", "CS402 Final", "2026-06-03 14:00", 3, 3),
                ("EXAM-MA210-MID-2026", "MA210 Midterm", "2026-05-24 11:00", 2, 2),
            ],
        )

    conn.commit()
    conn.close()


def audit(actor_username: str, action: str, target_type: str, target_id: str, result: str) -> None:
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO audit_logs (actor_username, action, target_type, target_id, result, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (actor_username, action, target_type, str(target_id), result, utc_now_iso()),
    )
    conn.commit()
    conn.close()


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, payload: dict | list, status: int = 200) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict:
        content_len = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(content_len) if content_len else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def _auth_user(self) -> dict | None:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        token = auth.replace("Bearer ", "", 1).strip()
        return TOKENS.get(token)

    def _require_role(self, roles: list[str]) -> dict | None:
        user = self._auth_user()
        if not user or user["role"] not in roles:
            self._send_json({"error": "Unauthorized"}, status=401)
            return None
        return user

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,DELETE,PATCH,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            return self._send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
        if path == "/styles.css":
            return self._send_file(STATIC_DIR / "styles.css", "text/css; charset=utf-8")
        if path == "/app.js":
            return self._send_file(STATIC_DIR / "app.js", "application/javascript; charset=utf-8")

        if path == "/api/health":
            return self._send_json({"status": "ok", "time": utc_now_iso()})

        if path == "/api/exams":
            user = self._require_role(["student", "officer", "admin"])
            if not user:
                return
            conn = get_conn()
            exams = conn.execute(
                """
                SELECT id, code, title, exam_date, capacity, seats_available
                FROM exams ORDER BY exam_date
                """
            ).fetchall()
            conn.close()
            return self._send_json([dict(row) for row in exams])

        if path == "/api/registrations/my":
            user = self._require_role(["student"])
            if not user:
                return
            conn = get_conn()
            rows = conn.execute(
                """
                SELECT r.id, r.status, r.created_at, e.code, e.title, e.exam_date
                FROM registrations r
                JOIN exams e ON e.id = r.exam_id
                WHERE r.student_id = ?
                ORDER BY r.created_at DESC
                """,
                (user["id"],),
            ).fetchall()
            conn.close()
            return self._send_json([dict(row) for row in rows])

        if path == "/api/audit":
            user = self._require_role(["officer", "admin"])
            if not user:
                return
            query = parse_qs(parsed.query)
            limit = min(int(query.get("limit", ["20"])[0]), 100)
            conn = get_conn()
            rows = conn.execute(
                """
                SELECT id, actor_username, action, target_type, target_id, result, timestamp
                FROM audit_logs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            conn.close()
            return self._send_json([dict(row) for row in rows])

        self._send_json({"error": "Not Found"}, status=404)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path

        if path == "/api/auth/login":
            body = self._read_json()
            username = body.get("username", "").strip()
            password = body.get("password", "").strip()
            conn = get_conn()
            user = conn.execute(
                "SELECT id, username, role FROM users WHERE username = ? AND password = ?",
                (username, password),
            ).fetchone()
            conn.close()
            if not user:
                return self._send_json({"error": "Invalid credentials"}, status=401)

            token = secrets.token_urlsafe(24)
            TOKENS[token] = {"id": user["id"], "username": user["username"], "role": user["role"]}
            audit(user["username"], "LOGIN", "user", user["id"], "SUCCESS")
            return self._send_json(
                {
                    "token": token,
                    "user": {
                        "id": user["id"],
                        "username": user["username"],
                        "role": user["role"],
                    },
                }
            )

        if path == "/api/registrations":
            user = self._require_role(["student"])
            if not user:
                return
            body = self._read_json()
            exam_id = body.get("examId")
            if not exam_id:
                return self._send_json({"error": "examId is required"}, status=400)

            conn = get_conn()
            try:
                conn.execute("BEGIN IMMEDIATE")

                exam = conn.execute(
                    "SELECT id, seats_available FROM exams WHERE id = ?",
                    (exam_id,),
                ).fetchone()
                if not exam:
                    conn.execute("ROLLBACK")
                    audit(user["username"], "REGISTER", "exam", str(exam_id), "FAILED_NOT_FOUND")
                    return self._send_json({"error": "Exam not found"}, status=404)

                existing = conn.execute(
                    "SELECT id, status FROM registrations WHERE student_id = ? AND exam_id = ?",
                    (user["id"], exam_id),
                ).fetchone()
                if existing and existing["status"] == "CONFIRMED":
                    conn.execute("ROLLBACK")
                    audit(user["username"], "REGISTER", "exam", str(exam_id), "FAILED_DUPLICATE")
                    return self._send_json({"error": "Already registered"}, status=409)

                if exam["seats_available"] <= 0:
                    conn.execute("ROLLBACK")
                    audit(user["username"], "REGISTER", "exam", str(exam_id), "FAILED_FULL")
                    return self._send_json({"error": "No seats available"}, status=409)

                now = utc_now_iso()
                if existing and existing["status"] == "CANCELLED":
                    conn.execute(
                        """
                        UPDATE registrations
                        SET status='CONFIRMED', updated_at=?
                        WHERE id=?
                        """,
                        (now, existing["id"]),
                    )
                    reg_id = existing["id"]
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO registrations (student_id, exam_id, status, created_at, updated_at)
                        VALUES (?, ?, 'CONFIRMED', ?, ?)
                        """,
                        (user["id"], exam_id, now, now),
                    )
                    reg_id = cur.lastrowid

                conn.execute(
                    "UPDATE exams SET seats_available = seats_available - 1 WHERE id = ?",
                    (exam_id,),
                )
                conn.commit()
                audit(user["username"], "REGISTER", "exam", str(exam_id), "SUCCESS")
                return self._send_json(
                    {
                        "registrationId": reg_id,
                        "status": "CONFIRMED",
                        "message": "Registration successful",
                    },
                    status=201,
                )
            except sqlite3.Error:
                conn.execute("ROLLBACK")
                audit(user["username"], "REGISTER", "exam", str(exam_id), "FAILED_DB")
                return self._send_json({"error": "Database error"}, status=500)
            finally:
                conn.close()

        self._send_json({"error": "Not Found"}, status=404)

    def do_DELETE(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if not path.startswith("/api/registrations/"):
            return self._send_json({"error": "Not Found"}, status=404)

        user = self._require_role(["student"])
        if not user:
            return

        reg_id = path.replace("/api/registrations/", "", 1).strip()
        conn = get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT id, exam_id, status FROM registrations
                WHERE id = ? AND student_id = ?
                """,
                (reg_id, user["id"]),
            ).fetchone()
            if not row:
                conn.execute("ROLLBACK")
                audit(user["username"], "CANCEL", "registration", reg_id, "FAILED_NOT_FOUND")
                return self._send_json({"error": "Registration not found"}, status=404)

            if row["status"] == "CANCELLED":
                conn.execute("ROLLBACK")
                audit(user["username"], "CANCEL", "registration", reg_id, "FAILED_ALREADY_CANCELLED")
                return self._send_json({"error": "Already cancelled"}, status=409)

            conn.execute(
                """
                UPDATE registrations
                SET status='CANCELLED', updated_at=?
                WHERE id = ?
                """,
                (utc_now_iso(), reg_id),
            )
            conn.execute(
                "UPDATE exams SET seats_available = seats_available + 1 WHERE id = ?",
                (row["exam_id"],),
            )
            conn.commit()
            audit(user["username"], "CANCEL", "registration", reg_id, "SUCCESS")
            return self._send_json({"message": "Registration cancelled"})
        except sqlite3.Error:
            conn.execute("ROLLBACK")
            audit(user["username"], "CANCEL", "registration", reg_id, "FAILED_DB")
            return self._send_json({"error": "Database error"}, status=500)
        finally:
            conn.close()

    def do_PATCH(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if not path.startswith("/api/exams/") or not path.endswith("/capacity"):
            return self._send_json({"error": "Not Found"}, status=404)

        user = self._require_role(["officer", "admin"])
        if not user:
            return

        exam_id = path.replace("/api/exams/", "", 1).replace("/capacity", "").strip()
        body = self._read_json()
        new_capacity = body.get("capacity")
        if not isinstance(new_capacity, int) or new_capacity < 1:
            return self._send_json({"error": "capacity must be a positive integer"}, status=400)

        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT id, capacity, seats_available FROM exams WHERE id = ?",
                (exam_id,),
            ).fetchone()
            if not row:
                audit(user["username"], "UPDATE_CAPACITY", "exam", exam_id, "FAILED_NOT_FOUND")
                return self._send_json({"error": "Exam not found"}, status=404)

            diff = new_capacity - row["capacity"]
            new_seats = row["seats_available"] + diff
            if new_seats < 0:
                audit(user["username"], "UPDATE_CAPACITY", "exam", exam_id, "FAILED_INVALID_CAPACITY")
                return self._send_json(
                    {"error": "capacity lower than current confirmed registrations"},
                    status=400,
                )

            conn.execute(
                """
                UPDATE exams
                SET capacity = ?, seats_available = ?
                WHERE id = ?
                """,
                (new_capacity, new_seats, exam_id),
            )
            conn.commit()
            audit(user["username"], "UPDATE_CAPACITY", "exam", exam_id, "SUCCESS")
            return self._send_json({"message": "Capacity updated", "capacity": new_capacity})
        finally:
            conn.close()


def run() -> None:
    init_db()
    server = HTTPServer((HOST, PORT), Handler)
    print(f"Server running on http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    os.chdir(BASE_DIR)
    run()
