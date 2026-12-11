"""Automated tests for StudyLock MongoDB/SQLite Gmail & username authorization, isolation, and DOM IDs."""

import base64
import http.client
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlparse

# Point server at an isolated temp database before importing server
TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
TMP_DB.close()
os.environ["STUDYLOCK_DB_PATH"] = TMP_DB.name
os.environ["MONGODB_URI"] = ""

import db  # noqa: E402
import server  # noqa: E402


class FakeMongoCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, field, direction):
        reverse = direction < 0
        self._docs.sort(key=lambda d: d.get(field, 0), reverse=reverse)
        return self

    def __iter__(self):
        return iter(self._docs)


class FakeMongoCollection:
    def __init__(self, name):
        self.name = name
        self.docs = []
        self.indexes = []

    def create_index(self, keys, **kwargs):
        self.indexes.append((keys, kwargs))

    def _matches(self, doc, query):
        for key, val in query.items():
            if doc.get(key) != val:
                return False
        return True

    def _project(self, doc, projection):
        if not projection:
            return dict(doc)
        out = dict(doc)
        for k, v in projection.items():
            if v == 0:
                out.pop(k, None)
        return out

    def insert_one(self, doc):
        from pymongo.errors import DuplicateKeyError

        copy = dict(doc)
        if "_id" not in copy:
            from bson import ObjectId

            copy["_id"] = ObjectId()
        if self.name == "users":
            for existing in self.docs:
                if existing.get("username_lower") == copy.get("username_lower"):
                    raise DuplicateKeyError("duplicate username_lower")
                if copy.get("email_lower") and existing.get("email_lower") == copy.get("email_lower"):
                    raise DuplicateKeyError("duplicate email_lower")
                if copy.get("google_sub") and existing.get("google_sub") == copy.get("google_sub"):
                    raise DuplicateKeyError("duplicate google_sub")
        self.docs.append(copy)
        return SimpleNamespace(inserted_id=copy["_id"])

    def find_one(self, query, projection=None):
        for doc in self.docs:
            if self._matches(doc, query):
                return self._project(doc, projection)
        return None

    def find(self, query, projection=None):
        matched = [self._project(doc, projection) for doc in self.docs if self._matches(doc, query)]
        return FakeMongoCursor(matched)

    def find_one_and_update(self, query, update, return_document=None):
        for doc in self.docs:
            if self._matches(doc, query):
                for k, v in update.get("$set", {}).items():
                    doc[k] = v
                for k, v in update.get("$inc", {}).items():
                    doc[k] = doc.get(k, 0) + v
                return dict(doc)
        return None

    def find_one_and_delete(self, query):
        for idx, doc in enumerate(self.docs):
            if self._matches(doc, query):
                return self.docs.pop(idx)
        return None

    def update_one(self, query, update):
        matched = 0
        for doc in self.docs:
            if self._matches(doc, query):
                matched += 1
                for k, v in update.get("$set", {}).items():
                    doc[k] = v
                break
        return SimpleNamespace(matched_count=matched)

    def delete_one(self, query):
        for idx, doc in enumerate(self.docs):
            if self._matches(doc, query):
                self.docs.pop(idx)
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)


class FakeMongoClient:
    def __init__(self):
        self.admin = SimpleNamespace(command=lambda cmd: {"ok": 1})
        self._dbs = {}

    def __getitem__(self, name):
        if name not in self._dbs:
            self._dbs[name] = {
                col: FakeMongoCollection(col)
                for col in ("users", "sessions", "oauth_states", "notes")
            }
        return self._dbs[name]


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

    def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        cookie: str | None = None,
        extra_headers: dict | None = None,
    ):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        if extra_headers:
            headers.update(extra_headers)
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

        for blocked in ("/server.py", "/db.py", "/studylock.db", "/assets/../server.py"):
            status, _, _ = self.request("GET", blocked)
            self.assertIn(status, (403, 404), f"Expected 403/404 for {blocked}")

        status, _, raw = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        health = json.loads(raw)
        self.assertEqual(health["database"], "sqlite")
        self.assertIn("databaseName", health)

        for head_path in ("/", "/api/health"):
            status, _, data = self.request("HEAD", head_path)
            self.assertEqual(status, 200, f"Expected 200 for HEAD {head_path}")
            self.assertEqual(data, b"")

    def test_gmail_and_username_auth_lifecycle_and_isolation(self):
        # Unauthenticated requests blocked
        status, _, _ = self.request("GET", "/api/auth/me")
        self.assertEqual(status, 401)
        status, _, _ = self.request("GET", "/api/notes")
        self.assertEqual(status, 401)

        # Register User A using Gmail without explicit username (auto-derived)
        status, headers, raw = self.request(
            "POST",
            "/api/auth/register",
            {"email": "alice@gmail.com", "password": "password123"},
        )
        self.assertEqual(status, 201)
        cookie_a = self.extract_session_cookie(headers)
        user_a = json.loads(raw)["user"]
        self.assertEqual(user_a["email"], "alice@gmail.com")
        self.assertEqual(user_a["username"], "alice")
        self.assertEqual(user_a["role"], "user")

        # Duplicate Gmail rejected
        status, _, _ = self.request(
            "POST",
            "/api/auth/register",
            {"email": "Alice@gmail.com", "password": "password123"},
        )
        self.assertEqual(status, 409)

        # Login with Gmail OR username works
        status, headers, raw = self.request(
            "POST",
            "/api/auth/login",
            {"identifier": "alice@gmail.com", "password": "password123"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["user"]["email"], "alice@gmail.com")

        status, _, _ = self.request(
            "POST",
            "/api/auth/login",
            {"identifier": "alice", "password": "wrongpassword"},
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

        status, _, content = self.request("GET", f"/api/notes/{pdf_id}/content", cookie=cookie_a)
        self.assertEqual(status, 200)
        self.assertEqual(content, pdf_bytes)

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
            {"email": "bob@gmail.com", "username": "bob_study", "password": "password456"},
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

    def test_mongodb_store_gmail_authorization_and_dispatch(self):
        fake_client = FakeMongoClient()
        mongo_store = db.MongoStore("mongodb://localhost:27017", "FocuedStudy", client=fake_client)
        mongo_store.init()
        self.assertEqual(mongo_store.backend_name, "mongodb")
        self.assertEqual(mongo_store.db_name, "FocuedStudy")
        self.assertEqual(fake_client.admin.command("ping"), {"ok": 1})

        # Create Gmail user in MongoDB & prevent duplicate Gmail/username
        user = mongo_store.create_user(
            username=None,
            password_hash=server.hash_password("secret123"),
            email="zaid@gmail.com",
        )
        self.assertEqual(user["email"], "zaid@gmail.com")
        self.assertEqual(user["username"], "zaid")
        self.assertEqual(user["role"], "user")

        with self.assertRaises(db.DuplicateEmailError):
            mongo_store.create_user(None, server.hash_password("secret123"), email="Zaid@gmail.com")

        # Lookup by Gmail or username
        self.assertIsNotNone(mongo_store.get_user_by_identifier("zaid@gmail.com"))
        self.assertIsNotNone(mongo_store.get_user_by_identifier("zaid"))

        # Session authorization round-trip
        token = mongo_store.create_session(user["id"], 3600)
        loaded = mongo_store.get_user_by_session(token)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["email"], "zaid@gmail.com")

        # Stats & Notes (including binary PDF via bson.Binary)
        stats = mongo_store.increment_stats(user["id"], 1500)
        self.assertEqual(stats, {"sessionsCompleted": 1, "totalFocusSeconds": 1500})

        mongo_store.create_note(
            user_id=user["id"],
            note_id="n1",
            name="notes.pdf",
            mime_type="application/pdf",
            kind="pdf",
            size=9,
            text_content="",
            blob_data=b"%PDF-1.7\n",
            updated_at=1000,
        )
        notes = mongo_store.list_notes(user["id"])
        self.assertEqual(len(notes), 1)
        content = mongo_store.get_note_content(user["id"], "n1")
        self.assertEqual(content["blobData"], b"%PDF-1.7\n")
        self.assertTrue(mongo_store.delete_note(user["id"], "n1"))

        mongo_store.delete_session(token)
        self.assertIsNone(mongo_store.get_user_by_session(token))

        # Google OAuth state + user linking in MongoDB
        mongo_store.save_oauth_state("state-xyz", 600)
        self.assertTrue(mongo_store.consume_oauth_state("state-xyz"))
        self.assertFalse(mongo_store.consume_oauth_state("state-xyz"))
        g_user = mongo_store.get_or_link_google_user("sub-1", "oauth@gmail.com", "OAuth User")
        self.assertEqual(g_user["email"], "oauth@gmail.com")
        self.assertEqual(g_user["role"], "user")

        # Unauthorized role rejected by require_authorized_user
        suspended_user = mongo_store.create_user(
            "suspended_user", server.hash_password("secret123"), email="suspended@gmail.com"
        )
        fake_client["FocuedStudy"]["users"].find_one_and_update(
            {"username_lower": "suspended_user"},
            {"$set": {"role": "suspended"}},
        )
        suspended_token = mongo_store.create_session(suspended_user["id"], 3600)
        prev_store = server.get_store()
        try:
            server._STORE = mongo_store
            status, _, raw = self.request(
                "GET", "/api/auth/me", cookie=f"studylock_session={suspended_token}"
            )
            self.assertEqual(status, 403)
            self.assertIn("not authorized", json.loads(raw)["error"].lower())
        finally:
            server._STORE = prev_store

        # Verify create_store dispatches to MongoStore when MONGODB_URI is set
        with (
            mock.patch.dict(
                os.environ,
                {"MONGODB_URI": "mongodb://localhost:27017", "MONGODB_DB_NAME": "FocuedStudy"},
                clear=False,
            ),
            mock.patch.object(db, "MongoStore", return_value=mongo_store) as patched_mongo,
        ):
            chosen = db.create_store(Path(TMP_DB.name))
            patched_mongo.assert_called_once_with("mongodb://localhost:27017", "FocuedStudy")
            self.assertEqual(chosen.backend_name, "mongodb")

    def test_google_oauth_flow(self):
        with mock.patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": ""}, clear=False):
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

            status, headers, _ = self.request("GET", "/api/auth/google/login")
            self.assertEqual(status, 302)
            location = headers.get("Location", "")
            self.assertTrue(location.startswith(server.GOOGLE_AUTH_URL))
            query = parse_qs(urlparse(location).query)
            state = query["state"][0]
            state_cookie = headers.get("Set-Cookie", "").split(";", 1)[0]
            self.assertIn("studylock_oauth_state=", state_cookie)

            status, headers, _ = self.request(
                "GET",
                "/api/auth/google/callback?code=abc&state=wrong_state",
                cookie=state_cookie,
            )
            self.assertEqual(status, 302)
            self.assertIn("auth_error=", headers.get("Location", ""))

            with (
                mock.patch.object(server, "exchange_google_code", return_value={"access_token": "tok123"}),
                mock.patch.object(
                    server,
                    "fetch_google_userinfo",
                    return_value={
                        "sub": "google-sub-999",
                        "email": "zaid@gmail.com",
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

        # Verify reverse-proxy Host + X-Forwarded-Proto fallback when GOOGLE_REDIRECT_URI is unset
        proxy_env = {
            "GOOGLE_CLIENT_ID": "test-client-id.apps.googleusercontent.com",
            "GOOGLE_CLIENT_SECRET": "test-client-secret",
            "GOOGLE_REDIRECT_URI": "",
        }
        with mock.patch.dict(os.environ, proxy_env, clear=False):
            status, headers, _ = self.request(
                "GET",
                "/api/auth/google/login",
                extra_headers={
                    "Host": "studylock.onrender.com",
                    "X-Forwarded-Proto": "https",
                },
            )
            self.assertEqual(status, 302)
            proxy_query = parse_qs(urlparse(headers.get("Location", "")).query)
            self.assertEqual(
                proxy_query["redirect_uri"][0],
                "https://studylock.onrender.com/api/auth/google/callback",
            )
            self.assertIn("Secure", headers.get("Set-Cookie", ""))
            session_cookie = [
                part.strip().split(";", 1)[0]
                for part in set_cookie_header.split(",")
                if "studylock_session=" in part
            ][0]

            status, _, raw = self.request("GET", "/api/auth/me", cookie=session_cookie)
            self.assertEqual(status, 200)
            me = json.loads(raw)
            self.assertEqual(me["user"]["email"], "zaid@gmail.com")
            self.assertEqual(me["user"]["role"], "user")

    def test_frontend_dom_ids_match(self):
        base = Path(server.BASE_DIR)
        html_src = (base / "index.html").read_text(encoding="utf-8")
        js_src = (base / "app.js").read_text(encoding="utf-8")
        ids_in_html = set(re.findall(r'id="([^"]+)"', html_src))
        ids_in_js = set(re.findall(r"getElementById\('([^']+)'\)", js_src))
        self.assertEqual(ids_in_js - ids_in_html, set())
        self.assertIn("googleLoginBtn", html_src)
        self.assertIn("googleLoginBtn", js_src)
        self.assertIn("You are in Study Hours!!", js_src)


if __name__ == "__main__":
    unittest.main()
