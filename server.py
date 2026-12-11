#!/usr/bin/env python3
"""StudyLock local server with username/password + Google OAuth 2.0 authentication and SQLite persistence."""

import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlparse

BASE_DIR = Path(__file__).resolve().parent


def load_dotenv_if_present() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


load_dotenv_if_present()

DB_PATH = Path(os.environ.get("STUDYLOCK_DB_PATH", str(BASE_DIR / "studylock.db")))
PORT = int(os.environ.get("PORT", "8000"))

SESSION_COOKIE_NAME = "studylock_session"
OAUTH_STATE_COOKIE_NAME = "studylock_oauth_state"
SESSION_TTL_SECONDS = 7 * 24 * 3600
OAUTH_STATE_TTL_SECONDS = 600
PBKDF2_ITERATIONS = 200_000
MAX_REQUEST_BYTES = 20 * 1024 * 1024  # 20 MB max JSON payload

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}
ALLOWED_ASSET_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}


def get_google_config() -> tuple[str, str, str]:
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    redirect_uri = os.environ.get(
        "GOOGLE_REDIRECT_URI", f"http://localhost:{PORT}/api/auth/google/callback"
    ).strip()
    return client_id, client_secret, redirect_uri


def is_google_configured() -> bool:
    client_id, client_secret, _ = get_google_config()
    return bool(
        client_id
        and client_secret
        and "your-google-client-id" not in client_id
        and "your-google-client-secret" not in client_secret
    )


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT,
                google_sub TEXT,
                password_hash TEXT NOT NULL DEFAULT '',
                sessions_completed INTEGER NOT NULL DEFAULT 0,
                total_focus_seconds INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                created_at INTEGER NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS oauth_states (
                state TEXT PRIMARY KEY,
                expires_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                kind TEXT NOT NULL,
                size INTEGER NOT NULL,
                text_content TEXT NOT NULL DEFAULT '',
                blob_data BLOB,
                updated_at INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )

        # Migrate existing users table if created before Google auth columns were added
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        if "email" not in existing_cols:
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        if "google_sub" not in existing_cols:
            conn.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")

        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL"
        )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or ":" not in stored_hash:
        return False
    try:
        salt_hex, digest_hex = stored_hash.split(":", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return hmac.compare_digest(candidate, expected)


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, now + SESSION_TTL_SECONDS, now),
    )
    return token


def sanitize_note_filename(name: str) -> str:
    cleaned = Path(name or "Untitled Note").name.strip()
    return cleaned[:120] if cleaned else "Untitled Note"


def build_unique_username(conn: sqlite3.Connection, preferred: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_.-]+", "_", (preferred or "").strip()).strip("_.-")
    if len(base) < 3:
        base = "student"
    base = base[:26]
    candidate = base
    suffix = 2
    while conn.execute(
        "SELECT 1 FROM users WHERE lower(username) = ?", (candidate.lower(),)
    ).fetchone():
        candidate = f"{base}_{suffix}"
        suffix += 1
    return candidate


def exchange_google_code(code: str, redirect_uri: str) -> dict:
    client_id, client_secret, _ = get_google_config()
    body = urlencode(
        {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        GOOGLE_TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_google_userinfo(access_token: str) -> dict:
    req = urllib.request.Request(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


class StudyLockHandler(BaseHTTPRequestHandler):
    server_version = "StudyLockHTTP/1.1"

    def send_json(self, status: int, payload: dict, extra_headers: list[tuple[str, str]] | None = None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, val in extra_headers:
                self.send_header(key, val)
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status: int, message: str) -> None:
        self.send_json(status, {"error": message})

    def send_redirect(self, location: str, extra_headers: list[tuple[str, str]] | None = None) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, val in extra_headers:
                self.send_header(key, val)
        self.end_headers()

    def redirect_with_auth_error(self, message: str, extra_headers: list[tuple[str, str]] | None = None) -> None:
        query = urlencode({"auth_error": message})
        self.send_redirect(f"/?{query}", extra_headers=extra_headers)

    def read_json_body(self) -> dict | None:
        raw_len = self.headers.get("Content-Length")
        if not raw_len:
            return {}
        try:
            length = int(raw_len)
        except ValueError:
            self.send_error_json(400, "Invalid Content-Length")
            return None
        if length < 0 or length > MAX_REQUEST_BYTES:
            self.send_error_json(413, "Payload too large (max 15 MB file)")
            return None
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_error_json(400, "Invalid JSON request body")
            return None
        if not isinstance(data, dict):
            self.send_error_json(400, "Expected JSON object")
            return None
        return data

    def get_cookie_value(self, name: str) -> str | None:
        raw_cookie = self.headers.get("Cookie")
        if not raw_cookie:
            return None
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw_cookie)
        except cookies.CookieError:
            return None
        morsel = jar.get(name)
        return morsel.value if morsel else None

    def get_authenticated_user(self, conn: sqlite3.Connection) -> sqlite3.Row | None:
        token = self.get_cookie_value(SESSION_COOKIE_NAME)
        if not token:
            return None
        now = int(time.time())
        row = conn.execute(
            """
            SELECT u.id, u.username, u.email, u.sessions_completed, u.total_focus_seconds, s.expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            return None
        if row["expires_at"] < now:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            return None
        return row

    def build_cookie(self, name: str, value: str, max_age: int) -> str:
        return f"{name}={value}; HttpOnly; SameSite=Lax; Path=/; Max-Age={max_age}"

    def build_session_cookie(self, token: str, max_age: int = SESSION_TTL_SECONDS) -> str:
        return self.build_cookie(SESSION_COOKIE_NAME, token, max_age)

    def serve_static(self, path: str) -> None:
        if path in STATIC_FILES:
            rel_path, content_type = STATIC_FILES[path]
            file_path = BASE_DIR / rel_path
            if not file_path.is_file():
                self.send_error_json(404, "File not found")
                return
            data = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path.startswith("/assets/"):
            asset_name = unquote(path[len("/assets/"):])
            if "/" in asset_name or "\\" in asset_name or asset_name in ("", ".", ".."):
                self.send_error_json(403, "Forbidden")
                return
            asset_path = (BASE_DIR / "assets" / asset_name).resolve()
            assets_root = (BASE_DIR / "assets").resolve()
            if asset_path.parent != assets_root or not asset_path.is_file():
                self.send_error_json(404, "Asset not found")
                return
            ext = asset_path.suffix.lower()
            content_type = ALLOWED_ASSET_MIME.get(ext, "application/octet-stream")
            data = asset_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        self.send_error_json(404, "Not found")

    def handle_google_login(self) -> None:
        if not is_google_configured():
            self.redirect_with_auth_error(
                "Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env."
            )
            return

        client_id, _, redirect_uri = get_google_config()
        state = secrets.token_urlsafe(24)
        now = int(time.time())

        with get_db() as conn:
            conn.execute("DELETE FROM oauth_states WHERE expires_at < ?", (now,))
            conn.execute(
                "INSERT INTO oauth_states (state, expires_at) VALUES (?, ?)",
                (state, now + OAUTH_STATE_TTL_SECONDS),
            )

        auth_params = urlencode(
            {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": "openid email profile",
                "state": state,
                "prompt": "select_account",
            }
        )
        self.send_redirect(
            f"{GOOGLE_AUTH_URL}?{auth_params}",
            extra_headers=[
                ("Set-Cookie", self.build_cookie(OAUTH_STATE_COOKIE_NAME, state, OAUTH_STATE_TTL_SECONDS))
            ],
        )

    def handle_google_callback(self, query_string: str) -> None:
        clear_state_cookie = (
            "Set-Cookie",
            self.build_cookie(OAUTH_STATE_COOKIE_NAME, "", 0),
        )
        if not is_google_configured():
            self.redirect_with_auth_error(
                "Google Sign-In is not configured on the server.",
                extra_headers=[clear_state_cookie],
            )
            return

        params = parse_qs(query_string)
        if "error" in params:
            self.redirect_with_auth_error(
                "Google sign-in was cancelled or denied.",
                extra_headers=[clear_state_cookie],
            )
            return

        code = (params.get("code") or [""])[0]
        state = (params.get("state") or [""])[0]
        cookie_state = self.get_cookie_value(OAUTH_STATE_COOKIE_NAME) or ""

        if not code or not state or not cookie_state or not hmac.compare_digest(state, cookie_state):
            self.redirect_with_auth_error(
                "Google sign-in state verification failed. Please try again.",
                extra_headers=[clear_state_cookie],
            )
            return

        now = int(time.time())
        with get_db() as conn:
            row = conn.execute(
                "SELECT expires_at FROM oauth_states WHERE state = ?", (state,)
            ).fetchone()
            conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
            if not row or row["expires_at"] < now:
                self.redirect_with_auth_error(
                    "Google sign-in session expired. Please try again.",
                    extra_headers=[clear_state_cookie],
                )
                return

        _, _, redirect_uri = get_google_config()
        try:
            token_data = exchange_google_code(code, redirect_uri)
            access_token = token_data.get("access_token")
            if not access_token:
                raise ValueError("Missing access_token in Google response")
            profile = fetch_google_userinfo(access_token)
        except (urllib.error.URLError, ValueError, json.JSONDecodeError):
            self.redirect_with_auth_error(
                "Could not verify Google account. Check your Google OAuth credentials and redirect URI.",
                extra_headers=[clear_state_cookie],
            )
            return

        google_sub = str(profile.get("sub") or "").strip()
        email = str(profile.get("email") or "").strip()
        email_verified = profile.get("email_verified", True)
        name = str(profile.get("name") or "").strip()

        if not google_sub or not email or not email_verified:
            self.redirect_with_auth_error(
                "Google account must have a verified email address.",
                extra_headers=[clear_state_cookie],
            )
            return

        with get_db() as conn:
            user_row = conn.execute(
                "SELECT id FROM users WHERE google_sub = ?", (google_sub,)
            ).fetchone()

            if not user_row:
                user_row = conn.execute(
                    "SELECT id FROM users WHERE lower(email) = ?", (email.lower(),)
                ).fetchone()
                if user_row:
                    conn.execute(
                        "UPDATE users SET google_sub = ?, email = ? WHERE id = ?",
                        (google_sub, email, user_row["id"]),
                    )

            if user_row:
                user_id = user_row["id"]
            else:
                preferred = name or email.split("@", 1)[0]
                username = build_unique_username(conn, preferred)
                cur = conn.execute(
                    """
                    INSERT INTO users (username, email, google_sub, password_hash, created_at)
                    VALUES (?, ?, ?, '', ?)
                    """,
                    (username, email, google_sub, now),
                )
                user_id = cur.lastrowid

            session_token = create_session(conn, user_id)

        self.send_redirect(
            "/",
            extra_headers=[
                clear_state_cookie,
                ("Set-Cookie", self.build_session_cookie(session_token)),
            ],
        )

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/auth/providers":
            self.send_json(200, {"googleEnabled": is_google_configured()})
            return

        if path == "/api/auth/google/login":
            self.handle_google_login()
            return

        if path == "/api/auth/google/callback":
            self.handle_google_callback(parsed.query)
            return

        if not path.startswith("/api/"):
            self.serve_static(path)
            return

        with get_db() as conn:
            user = self.get_authenticated_user(conn)

            if path == "/api/auth/me":
                if not user:
                    self.send_error_json(401, "Authentication required")
                    return
                self.send_json(
                    200,
                    {
                        "user": {
                            "id": user["id"],
                            "username": user["username"],
                            "email": user["email"],
                        },
                        "stats": {
                            "sessionsCompleted": user["sessions_completed"],
                            "totalFocusSeconds": user["total_focus_seconds"],
                        },
                    },
                )
                return

            if not user:
                self.send_error_json(401, "Authentication required")
                return

            if path == "/api/stats":
                self.send_json(
                    200,
                    {
                        "sessionsCompleted": user["sessions_completed"],
                        "totalFocusSeconds": user["total_focus_seconds"],
                    },
                )
                return

            if path == "/api/notes":
                rows = conn.execute(
                    """
                    SELECT id, name, mime_type, kind, size, text_content, updated_at
                    FROM notes
                    WHERE user_id = ?
                    ORDER BY updated_at DESC
                    """,
                    (user["id"],),
                ).fetchall()
                notes_list = [
                    {
                        "id": r["id"],
                        "name": r["name"],
                        "mimeType": r["mime_type"],
                        "kind": r["kind"],
                        "size": r["size"],
                        "textContent": r["text_content"] if r["kind"] == "text" else "",
                        "updatedAt": r["updated_at"],
                    }
                    for r in rows
                ]
                self.send_json(200, {"notes": notes_list})
                return

            if path.startswith("/api/notes/") and path.endswith("/content"):
                note_id = unquote(path[len("/api/notes/"):-len("/content")])
                row = conn.execute(
                    "SELECT name, mime_type, kind, text_content, blob_data FROM notes WHERE id = ? AND user_id = ?",
                    (note_id, user["id"]),
                ).fetchone()
                if not row:
                    self.send_error_json(404, "Note not found")
                    return
                if row["kind"] == "text":
                    content = (row["text_content"] or "").encode("utf-8")
                else:
                    content = row["blob_data"] or b""
                mime = row["mime_type"] or mimetypes.guess_type(row["name"])[0] or "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(content)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)
                return

        self.send_error_json(404, "Endpoint not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/auth/register":
            data = self.read_json_body()
            if data is None:
                return
            username = str(data.get("username", "")).strip()
            password = str(data.get("password", ""))
            if not USERNAME_RE.match(username):
                self.send_error_json(
                    400,
                    "Username must be 3–32 characters (letters, numbers, _, ., -).",
                )
                return
            if len(password) < 6:
                self.send_error_json(400, "Password must be at least 6 characters.")
                return

            normalized = username.lower()
            now = int(time.time())
            pw_hash = hash_password(password)
            with get_db() as conn:
                existing = conn.execute(
                    "SELECT id FROM users WHERE lower(username) = ?", (normalized,)
                ).fetchone()
                if existing:
                    self.send_error_json(409, "Username is already taken.")
                    return
                cur = conn.execute(
                    "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                    (username, pw_hash, now),
                )
                user_id = cur.lastrowid
                token = create_session(conn, user_id)

            self.send_json(
                201,
                {
                    "user": {"id": user_id, "username": username},
                    "stats": {"sessionsCompleted": 0, "totalFocusSeconds": 0},
                },
                extra_headers=[("Set-Cookie", self.build_session_cookie(token))],
            )
            return

        if path == "/api/auth/login":
            data = self.read_json_body()
            if data is None:
                return
            username = str(data.get("username", "")).strip()
            password = str(data.get("password", ""))
            if not username or not password:
                self.send_error_json(400, "Username and password are required.")
                return

            with get_db() as conn:
                row = conn.execute(
                    """
                    SELECT id, username, email, password_hash, sessions_completed, total_focus_seconds
                    FROM users
                    WHERE lower(username) = ?
                    """,
                    (username.lower(),),
                ).fetchone()
                if not row or not verify_password(password, row["password_hash"]):
                    self.send_error_json(401, "Invalid username or password.")
                    return
                token = create_session(conn, row["id"])

            self.send_json(
                200,
                {
                    "user": {"id": row["id"], "username": row["username"], "email": row["email"]},
                    "stats": {
                        "sessionsCompleted": row["sessions_completed"],
                        "totalFocusSeconds": row["total_focus_seconds"],
                    },
                },
                extra_headers=[("Set-Cookie", self.build_session_cookie(token))],
            )
            return

        if path == "/api/auth/logout":
            token = self.get_cookie_value(SESSION_COOKIE_NAME)
            if token:
                with get_db() as conn:
                    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            self.send_json(
                200,
                {"ok": True},
                extra_headers=[("Set-Cookie", self.build_session_cookie("", max_age=0))],
            )
            return

        with get_db() as conn:
            user = self.get_authenticated_user(conn)
            if not user:
                self.send_error_json(401, "Authentication required")
                return

            if path == "/api/stats/complete":
                data = self.read_json_body()
                if data is None:
                    return
                try:
                    duration = int(data.get("durationSeconds", 0))
                except (TypeError, ValueError):
                    self.send_error_json(400, "Invalid durationSeconds")
                    return
                if duration < 1 or duration > 12 * 3600:
                    self.send_error_json(400, "durationSeconds out of range")
                    return

                conn.execute(
                    """
                    UPDATE users
                    SET sessions_completed = sessions_completed + 1,
                        total_focus_seconds = total_focus_seconds + ?
                    WHERE id = ?
                    """,
                    (duration, user["id"]),
                )
                updated = conn.execute(
                    "SELECT sessions_completed, total_focus_seconds FROM users WHERE id = ?",
                    (user["id"],),
                ).fetchone()
                self.send_json(
                    200,
                    {
                        "sessionsCompleted": updated["sessions_completed"],
                        "totalFocusSeconds": updated["total_focus_seconds"],
                    },
                )
                return

            if path == "/api/notes":
                data = self.read_json_body()
                if data is None:
                    return
                note_id = secrets.token_urlsafe(12)
                name = sanitize_note_filename(str(data.get("name", "Untitled Note")))
                mime_type = str(data.get("mimeType", "text/plain"))[:120]
                kind = str(data.get("kind", "text"))
                if kind not in ("text", "pdf", "image", "other"):
                    kind = "other"

                now_ms = int(time.time() * 1000)
                text_content = ""
                blob_data = None
                if kind == "text":
                    text_content = str(data.get("textContent", ""))
                    size = len(text_content.encode("utf-8"))
                else:
                    b64 = str(data.get("contentBase64", ""))
                    try:
                        blob_data = base64.b64decode(b64, validate=True) if b64 else b""
                    except ValueError:
                        self.send_error_json(400, "Invalid base64 file content")
                        return
                    size = len(blob_data)

                conn.execute(
                    """
                    INSERT INTO notes (id, user_id, name, mime_type, kind, size, text_content, blob_data, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (note_id, user["id"], name, mime_type, kind, size, text_content, blob_data, now_ms),
                )
                self.send_json(
                    201,
                    {
                        "note": {
                            "id": note_id,
                            "name": name,
                            "mimeType": mime_type,
                            "kind": kind,
                            "size": size,
                            "textContent": text_content,
                            "updatedAt": now_ms,
                        }
                    },
                )
                return

        self.send_error_json(404, "Endpoint not found")

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not path.startswith("/api/notes/"):
            self.send_error_json(404, "Endpoint not found")
            return

        note_id = unquote(path[len("/api/notes/"):])
        with get_db() as conn:
            user = self.get_authenticated_user(conn)
            if not user:
                self.send_error_json(401, "Authentication required")
                return
            data = self.read_json_body()
            if data is None:
                return
            row = conn.execute(
                "SELECT id, kind FROM notes WHERE id = ? AND user_id = ?",
                (note_id, user["id"]),
            ).fetchone()
            if not row:
                self.send_error_json(404, "Note not found")
                return
            if row["kind"] != "text":
                self.send_error_json(400, "Only text notes can be edited inline")
                return

            text_content = str(data.get("textContent", ""))
            size = len(text_content.encode("utf-8"))
            now_ms = int(time.time() * 1000)
            conn.execute(
                "UPDATE notes SET text_content = ?, size = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (text_content, size, now_ms, note_id, user["id"]),
            )
            self.send_json(200, {"ok": True, "size": size, "updatedAt": now_ms})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not path.startswith("/api/notes/"):
            self.send_error_json(404, "Endpoint not found")
            return

        note_id = unquote(path[len("/api/notes/"):])
        with get_db() as conn:
            user = self.get_authenticated_user(conn)
            if not user:
                self.send_error_json(401, "Authentication required")
                return
            cur = conn.execute(
                "DELETE FROM notes WHERE id = ? AND user_id = ?",
                (note_id, user["id"]),
            )
            if cur.rowcount == 0:
                self.send_error_json(404, "Note not found")
                return
            self.send_json(200, {"ok": True})


def run_server() -> None:
    init_db()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), StudyLockHandler)
    print(f"StudyLock server running on http://0.0.0.0:{PORT}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
