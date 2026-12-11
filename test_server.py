"""Automated tests for StudyLock server authentication, isolation, and frontend DOM IDs."""

import base64
import http.client
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

# Point server at an isolated temp database before importing server
TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
TMP_DB.close()
os.environ["STUDYLOCK_DB_PATH"] = TMP_DB.name

import server  # noqa: E402


class StudyLockServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        server.init_db()
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.StudyLockHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        if os.path.exists(TMP_DB.name):
            os.unlink(TMP_DB.name)

    def request(self, method: str, path: str, body: dict | None = None, cookie: str | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        raw_body = None
        if body is not None:
            raw_body = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        conn.request(method, path, body=raw_body, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, data

    def extract_session_cookie(self, headers: dict) -> str:
        set_cookie = headers.get("Set-Cookie", "")
        self.assertIn("studylock_session=", set_cookie)
        self.assertIn("HttpOnly", set_cookie)
        return set_cookie.split(";", 1)[0]

    def test_static_allowlist_and_sensitive_files_blocked(self):
        for path in ("/", "/styles.css", "/app.js", "/assets/botanical-dark.jpg"):
            status, _, _ = self.request("GET", path)
            self.assertEqual(status, 200, f"Expected 200 for {path}")

        for blocked in ("/server.py", "/studylock.db", "/assets/../server.py"):
            status, _, _ = self.request("GET", blocked)
            self.assertIn(status, (403, 404), f"Expected 403/404 for {blocked}")

    def test_auth_lifecycle_and_user_isolation(self):
        # Unauthenticated requests blocked
        status, _, _ = self.request("GET", "/api/auth/me")
        self.assertEqual(status, 401)
        status, _, _ = self.request("GET", "/api/notes")
        self.assertEqual(status, 401)

        # Register User A
        status, headers, raw = self.request(
            "POST",
            "/api/auth/register",
            {"username": "alice_study", "password": "password123"},
        )
        self.assertEqual(status, 201)
        cookie_a = self.extract_session_cookie(headers)
        self.assertEqual(json.loads(raw)["user"]["username"], "alice_study")

        # Duplicate username rejected
        status, _, _ = self.request(
            "POST",
            "/api/auth/register",
            {"username": "Alice_Study", "password": "password123"},
        )
        self.assertEqual(status, 409)

        # Wrong password rejected
        status, _, _ = self.request(
            "POST",
            "/api/auth/login",
            {"username": "alice_study", "password": "wrongpassword"},
        )
        self.assertEqual(status, 401)

        # User A creates a text note and a binary PDF note
        status, _, raw = self.request(
            "POST",
            "/api/notes",
            {"name": "biology.md", "mimeType": "text/markdown", "kind": "text", "textContent": "# Cells"},
            cookie=cookie_a,
        )
        self.assertEqual(status, 201)
        note_id = json.loads(raw)["note"]["id"]

        pdf_bytes = b"%PDF-1.4\n%test\n"
        status, _, raw = self.request(
            "POST",
            "/api/notes",
            {
                "name": "slides.pdf",
                "mimeType": "application/pdf",
                "kind": "pdf",
                "contentBase64": base64.b64encode(pdf_bytes).decode("ascii"),
            },
            cookie=cookie_a,
        )
        self.assertEqual(status, 201)
        pdf_id = json.loads(raw)["note"]["id"]

        # Verify PDF content endpoint
        status, _, content = self.request("GET", f"/api/notes/{pdf_id}/content", cookie=cookie_a)
        self.assertEqual(status, 200)
        self.assertEqual(content, pdf_bytes)

        # Update text note and complete study session
        status, _, _ = self.request(
            "PUT",
            f"/api/notes/{note_id}",
            {"textContent": "# Cells\nMitochondria"},
            cookie=cookie_a,
        )
        self.assertEqual(status, 200)

        status, _, raw = self.request(
            "POST",
            "/api/stats/complete",
            {"durationSeconds": 1500},
            cookie=cookie_a,
        )
        self.assertEqual(status, 200)
        stats = json.loads(raw)
        self.assertEqual(stats["sessionsCompleted"], 1)
        self.assertEqual(stats["totalFocusSeconds"], 1500)

        # Register User B and verify isolation
        status, headers_b, _ = self.request(
            "POST",
            "/api/auth/register",
            {"username": "bob_study", "password": "password456"},
        )
        self.assertEqual(status, 201)
        cookie_b = self.extract_session_cookie(headers_b)

        status, _, raw = self.request("GET", "/api/notes", cookie=cookie_b)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["notes"], [])

        status, _, _ = self.request("GET", f"/api/notes/{note_id}/content", cookie=cookie_b)
        self.assertEqual(status, 404)

        status, _, _ = self.request("DELETE", f"/api/notes/{note_id}", cookie=cookie_b)
        self.assertEqual(status, 404)

        # Logout User A and verify session invalidation
        status, _, _ = self.request("POST", "/api/auth/logout", cookie=cookie_a)
        self.assertEqual(status, 200)
        status, _, _ = self.request("GET", "/api/auth/me", cookie=cookie_a)
        self.assertEqual(status, 401)

    def test_google_oauth_flow(self):
        # Unconfigured by default
        status, _, raw = self.request("GET", "/api/auth/providers")
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(raw)["googleEnabled"])

        env_patch = {
            "GOOGLE_CLIENT_ID": "test-client-id.apps.googleusercontent.com",
            "GOOGLE_CLIENT_SECRET": "test-client-secret",
            "GOOGLE_REDIRECT_URI": f"http://127.0.0.1:{self.port}/api/auth/google/callback",
        }
        with mock.patch.dict(os.environ, env_patch, clear=False):
            status, _, raw = self.request("GET", "/api/auth/providers")
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(raw)["googleEnabled"])

            # Start Google login -> redirects to Google OAuth + sets oauth state cookie
            status, headers, _ = self.request("GET", "/api/auth/google/login")
            self.assertEqual(status, 302)
            location = headers.get("Location", "")
            self.assertTrue(location.startswith(server.GOOGLE_AUTH_URL))
            query = parse_qs(urlparse(location).query)
            state = query["state"][0]
            state_cookie = headers.get("Set-Cookie", "").split(";", 1)[0]
            self.assertIn("studylock_oauth_state=", state_cookie)

            # Reject mismatched CSRF state
            status, headers, _ = self.request(
                "GET",
                f"/api/auth/google/callback?code=abc&state=wrong_state",
                cookie=state_cookie,
            )
            self.assertEqual(status, 302)
            self.assertIn("auth_error=", headers.get("Location", ""))

            # Valid callback exchanges code and issues session cookie
            with (
                mock.patch.object(server, "exchange_google_code", return_value={"access_token": "tok123"}),
                mock.patch.object(
                    server,
                    "fetch_google_userinfo",
                    return_value={
                        "sub": "google-sub-999",
                        "email": "zaid@example.com",
                        "email_verified": True,
                        "name": "Zaid Study",
                    },
                ),
            ):
                status, headers, _ = self.request(
                    "GET",
                    f"/api/auth/google/callback?code=valid-code&state={state}",
                    cookie=state_cookie,
                )
            self.assertEqual(status, 302)
            self.assertEqual(headers.get("Location"), "/")
            set_cookie_header = headers.get("Set-Cookie", "")
            self.assertIn("studylock_session=", set_cookie_header)
            session_cookie = [
                part.strip().split(";", 1)[0]
                for part in set_cookie_header.split(",")
                if "studylock_session=" in part
            ][0]

            # Verify authenticated session via /api/auth/me
            status, _, raw = self.request("GET", "/api/auth/me", cookie=session_cookie)
            self.assertEqual(status, 200)
            me = json.loads(raw)
            self.assertEqual(me["user"]["email"], "zaid@example.com")
            self.assertEqual(me["user"]["username"], "Zaid_Study")

    def test_frontend_dom_ids_match(self):
        base = Path(server.BASE_DIR)
        html_src = (base / "index.html").read_text(encoding="utf-8")
        js_src = (base / "app.js").read_text(encoding="utf-8")
        ids_in_html = set(re.findall(r'id="([^"]+)"', html_src))
        ids_in_js = set(re.findall(r"getElementById\('([^']+)'\)", js_src))
        self.assertEqual(ids_in_js - ids_in_html, set())
        self.assertIn("You are in Study Hours!!", js_src)


if __name__ == "__main__":
    unittest.main()
