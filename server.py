#!/usr/bin/env python3
"""StudyLock server with Google OAuth 2.0 + Gmail/username auth, authorization, and MongoDB storage."""

import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlparse

BASE_DIR = Path(__file__).resolve().parent

# Allow running directly with `python3 server.py` while picking up `.venv` packages (pymongo, dnspython)
_venv_site = next((BASE_DIR / ".venv" / "lib").glob("python*/site-packages"), None)
if _venv_site and str(_venv_site) not in sys.path:
    sys.path.insert(0, str(_venv_site))

from db import DuplicateEmailError, DuplicateUsernameError, StudyLockStore, create_store  # noqa: E402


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
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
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

_STORE: StudyLockStore | None = None


def init_db(custom_store: StudyLockStore | None = None) -> StudyLockStore:
    global _STORE
    if custom_store is not None:
        custom_store.init()
        _STORE = custom_store
        return _STORE
    sqlite_path = Path(os.environ.get("STUDYLOCK_DB_PATH", str(DB_PATH)))
    _STORE = create_store(sqlite_path)
    return _STORE


def get_store() -> StudyLockStore:
    global _STORE
    if _STORE is None:
        return init_db()
    return _STORE


def get_google_config(redirect_uri_fallback: str | None = None) -> tuple[str, str, str]:
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip().strip('"').strip("'")
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip().strip('"').strip("'")
    fallback = redirect_uri_fallback or f"http://localhost:{PORT}/api/auth/google/callback"
    redirect_uri = os.environ.get("GOOGLE_REDIRECT_URI", "").strip().strip('"').strip("'") or fallback
    return client_id, client_secret, redirect_uri


def is_google_configured() -> bool:
    client_id, client_secret, _ = get_google_config()
    return bool(
        client_id
        and client_secret
        and "your-google-client-id" not in client_id
        and "your-google-client-secret" not in client_secret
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


def sanitize_note_filename(name: str) -> str:
    cleaned = Path(name or "Untitled Note").name.strip()
    return cleaned[:120] if cleaned else "Untitled Note"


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
    server_version = "StudyLockHTTP/2.3"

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
        if self.command != "HEAD":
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

    def get_authenticated_user(self) -> dict | None:
        token = self.get_cookie_value(SESSION_COOKIE_NAME)
        if not token:
            return None
        return get_store().get_user_by_session(token)

    def require_authorized_user(self) -> dict | None:
        user = self.get_authenticated_user()
        if not user:
            self.send_error_json(401, "Authentication required")
            return None
        if user.get("role") not in ("user", "admin"):
            self.send_error_json(403, "Account is not authorized")
            return None
        return user

    def get_public_base_url(self) -> str:
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        if proto not in ("http", "https"):
            proto = "http"
        host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").split(",")[0].strip()
        if not host:
            host = f"localhost:{PORT}"
        return f"{proto}://{host}"

    def build_cookie(self, name: str, value: str, max_age: int) -> str:
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        secure_attr = "; Secure" if proto == "https" else ""
        return f"{name}={value}; HttpOnly; SameSite=Lax; Path=/; Max-Age={max_age}{secure_attr}"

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
            if self.command != "HEAD":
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
            if self.command != "HEAD":
                self.wfile.write(data)
            return

        self.send_error_json(404, "Not found")

    def handle_google_login(self) -> None:
        if not is_google_configured():
            self.redirect_with_auth_error(
                "Google OAuth is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env and restart server.py."
            )
            return

        client_id, _, redirect_uri = get_google_config(
            f"{self.get_public_base_url()}/api/auth/google/callback"
        )
        state = secrets.token_urlsafe(24)
        get_store().save_oauth_state(state, OAUTH_STATE_TTL_SECONDS)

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
                "Google OAuth is not configured on the server.",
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

        store = get_store()
        if not store.consume_oauth_state(state):
            self.redirect_with_auth_error(
                "Google sign-in session expired. Please try again.",
                extra_headers=[clear_state_cookie],
            )
            return

        _, _, redirect_uri = get_google_config(
            f"{self.get_public_base_url()}/api/auth/google/callback"
        )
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

        user = store.get_or_link_google_user(google_sub, email, name)
        if user.get("role") not in ("user", "admin"):
            self.redirect_with_auth_error(
                "Account is not authorized.",
                extra_headers=[clear_state_cookie],
            )
            return

        session_token = store.create_session(user["id"], SESSION_TTL_SECONDS)
        self.send_redirect(
            "/",
            extra_headers=[
                clear_state_cookie,
                ("Set-Cookie", self.build_session_cookie(session_token)),
            ],
        )

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            store = get_store()
            self.send_json(
                200,
                {
                    "status": "ok",
                    "database": store.backend_name,
                    "databaseName": store.db_name,
                },
            )
            return

        if path == "/api/auth/providers":
            store = get_store()
            self.send_json(
                200,
                {
                    "googleEnabled": is_google_configured(),
                    "database": store.backend_name,
                    "databaseName": store.db_name,
                },
            )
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

        user = self.require_authorized_user()
        if not user:
            return

        store = get_store()

        if path == "/api/auth/me":
            self.send_json(
                200,
                {
                    "user": {
                        "id": user["id"],
                        "username": user["username"],
                        "email": user.get("email"),
                        "role": user.get("role", "user"),
                    },
                    "stats": {
                        "sessionsCompleted": user["sessionsCompleted"],
                        "totalFocusSeconds": user["totalFocusSeconds"],
                    },
                    "database": store.backend_name,
                    "databaseName": store.db_name,
                },
            )
            return

        if path == "/api/stats":
            self.send_json(
                200,
                {
                    "sessionsCompleted": user["sessionsCompleted"],
                    "totalFocusSeconds": user["totalFocusSeconds"],
                },
            )
            return

        if path == "/api/notes":
            self.send_json(200, {"notes": store.list_notes(user["id"])})
            return

        if path.startswith("/api/notes/") and path.endswith("/content"):
            note_id = unquote(path[len("/api/notes/"):-len("/content")])
            note = store.get_note_content(user["id"], note_id)
            if not note:
                self.send_error_json(404, "Note not found")
                return
            if note["kind"] == "text":
                content = (note["textContent"] or "").encode("utf-8")
            else:
                content = note["blobData"] or b""
            mime = note["mimeType"] or mimetypes.guess_type(note["name"])[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(content)
            return

        self.send_error_json(404, "Endpoint not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        store = get_store()

        if path == "/api/auth/register":
            data = self.read_json_body()
            if data is None:
                return
            email = str(data.get("email", "")).strip()
            username = str(data.get("username", "")).strip()
            password = str(data.get("password", ""))

            if not email and not username:
                self.send_error_json(400, "Please enter your Gmail/email address.")
                return
            if email and not EMAIL_RE.match(email):
                self.send_error_json(400, "Please enter a valid Gmail or email address.")
                return
            if username and not USERNAME_RE.match(username):
                self.send_error_json(
                    400,
                    "Username must be 3–32 characters (letters, numbers, _, ., -).",
                )
                return
            if len(password) < 6:
                self.send_error_json(400, "Password must be at least 6 characters.")
                return

            pw_hash = hash_password(password)
            try:
                user = store.create_user(
                    username=username or None,
                    password_hash=pw_hash,
                    email=email or None,
                )
            except DuplicateEmailError:
                self.send_error_json(409, "An account with this Gmail/email already exists.")
                return
            except DuplicateUsernameError:
                self.send_error_json(409, "Username is already taken.")
                return

            token = store.create_session(user["id"], SESSION_TTL_SECONDS)
            self.send_json(
                201,
                {
                    "user": {
                        "id": user["id"],
                        "username": user["username"],
                        "email": user.get("email"),
                        "role": user.get("role", "user"),
                    },
                    "stats": {"sessionsCompleted": 0, "totalFocusSeconds": 0},
                },
                extra_headers=[("Set-Cookie", self.build_session_cookie(token))],
            )
            return

        if path == "/api/auth/login":
            data = self.read_json_body()
            if data is None:
                return
            identifier = str(
                data.get("identifier") or data.get("email") or data.get("username") or ""
            ).strip()
            password = str(data.get("password", ""))
            if not identifier or not password:
                self.send_error_json(400, "Gmail/username and password are required.")
                return

            user = store.get_user_by_identifier(identifier)
            if not user or not verify_password(password, user["password_hash"]):
                self.send_error_json(401, "Invalid Gmail/username or password.")
                return
            if user.get("role") not in ("user", "admin"):
                self.send_error_json(403, "Account is not authorized.")
                return
            token = store.create_session(user["id"], SESSION_TTL_SECONDS)

            self.send_json(
                200,
                {
                    "user": {
                        "id": user["id"],
                        "username": user["username"],
                        "email": user.get("email"),
                        "role": user.get("role", "user"),
                    },
                    "stats": {
                        "sessionsCompleted": user["sessionsCompleted"],
                        "totalFocusSeconds": user["totalFocusSeconds"],
                    },
                },
                extra_headers=[("Set-Cookie", self.build_session_cookie(token))],
            )
            return

        if path == "/api/auth/logout":
            token = self.get_cookie_value(SESSION_COOKIE_NAME)
            if token:
                store.delete_session(token)
            self.send_json(
                200,
                {"ok": True},
                extra_headers=[("Set-Cookie", self.build_session_cookie("", max_age=0))],
            )
            return

        user = self.require_authorized_user()
        if not user:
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

            updated_stats = store.increment_stats(user["id"], duration)
            self.send_json(200, updated_stats)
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

            note = store.create_note(
                user_id=user["id"],
                note_id=note_id,
                name=name,
                mime_type=mime_type,
                kind=kind,
                size=size,
                text_content=text_content,
                blob_data=blob_data,
                updated_at=now_ms,
            )
            self.send_json(201, {"note": note})
            return

        self.send_error_json(404, "Endpoint not found")

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not path.startswith("/api/notes/"):
            self.send_error_json(404, "Endpoint not found")
            return

        note_id = unquote(path[len("/api/notes/"):])
        user = self.require_authorized_user()
        if not user:
            return
        data = self.read_json_body()
        if data is None:
            return

        store = get_store()
        existing = store.get_note_content(user["id"], note_id)
        if not existing:
            self.send_error_json(404, "Note not found")
            return
        if existing["kind"] != "text":
            self.send_error_json(400, "Only text notes can be edited inline")
            return

        text_content = str(data.get("textContent", ""))
        size = len(text_content.encode("utf-8"))
        now_ms = int(time.time() * 1000)
        store.update_text_note(user["id"], note_id, text_content, size, now_ms)
        self.send_json(200, {"ok": True, "size": size, "updatedAt": now_ms})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not path.startswith("/api/notes/"):
            self.send_error_json(404, "Endpoint not found")
            return

        note_id = unquote(path[len("/api/notes/"):])
        user = self.require_authorized_user()
        if not user:
            return
        if not get_store().delete_note(user["id"], note_id):
            self.send_error_json(404, "Note not found")
            return
        self.send_json(200, {"ok": True})


def run_server() -> None:
    store = init_db()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), StudyLockHandler)
    print(
        f"StudyLock server running on http://0.0.0.0:{PORT}/ (db={store.backend_name}:{store.db_name})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
