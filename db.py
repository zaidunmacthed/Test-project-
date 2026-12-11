"""Database and authorization storage layer supporting MongoDB (primary via MONGODB_URI) and SQLite fallback."""

from __future__ import annotations

import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol


class DuplicateUsernameError(Exception):
    """Raised when attempting to register a username that already exists."""


class DuplicateEmailError(Exception):
    """Raised when attempting to register a Gmail/email address that already exists."""


class StudyLockStore(Protocol):
    backend_name: str
    db_name: str

    def init(self) -> None: ...
    def create_user(
        self,
        username: str | None,
        password_hash: str,
        email: str | None = None,
        google_sub: str | None = None,
    ) -> dict: ...
    def get_user_by_identifier(self, identifier: str) -> dict | None: ...
    def get_or_link_google_user(self, google_sub: str, email: str, preferred_name: str) -> dict: ...
    def create_session(self, user_id: str, ttl_seconds: int) -> str: ...
    def get_user_by_session(self, token: str) -> dict | None: ...
    def delete_session(self, token: str) -> None: ...
    def save_oauth_state(self, state: str, ttl_seconds: int) -> None: ...
    def consume_oauth_state(self, state: str) -> bool: ...
    def increment_stats(self, user_id: str, duration_seconds: int) -> dict: ...
    def list_notes(self, user_id: str) -> list[dict]: ...
    def create_note(
        self,
        user_id: str,
        note_id: str,
        name: str,
        mime_type: str,
        kind: str,
        size: int,
        text_content: str,
        blob_data: bytes | None,
        updated_at: int,
    ) -> dict: ...
    def get_note_content(self, user_id: str, note_id: str) -> dict | None: ...
    def update_text_note(
        self, user_id: str, note_id: str, text_content: str, size: int, updated_at: int
    ) -> bool: ...
    def delete_note(self, user_id: str, note_id: str) -> bool: ...


def _sanitize_username_base(preferred: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_.-]+", "_", (preferred or "").strip()).strip("_.-")
    if len(base) < 3:
        base = "student"
    return base[:26]


class SQLiteStore:
    """Local SQLite fallback store when MONGODB_URI is unset."""

    backend_name = "sqlite"

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_name = db_path.name

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    email TEXT,
                    google_sub TEXT,
                    password_hash TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'user',
                    sessions_completed INTEGER NOT NULL DEFAULT 0,
                    total_focus_seconds INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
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
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            if "email" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
            if "google_sub" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
            if "role" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users(lower(email)) WHERE email IS NOT NULL"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL"
            )

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> dict:
        keys = row.keys()
        return {
            "id": str(row["id"]),
            "username": row["username"],
            "email": row["email"] if "email" in keys else None,
            "role": row["role"] if "role" in keys else "user",
            "password_hash": row["password_hash"],
            "sessionsCompleted": row["sessions_completed"],
            "totalFocusSeconds": row["total_focus_seconds"],
        }

    def create_user(
        self,
        username: str | None,
        password_hash: str,
        email: str | None = None,
        google_sub: str | None = None,
    ) -> dict:
        now = int(time.time())
        clean_email = email.strip() if email else None
        with self._connect() as conn:
            if clean_email:
                dup_email = conn.execute(
                    "SELECT 1 FROM users WHERE lower(email) = ?", (clean_email.lower(),)
                ).fetchone()
                if dup_email:
                    raise DuplicateEmailError("An account with this Gmail/email already exists.")

            if username:
                existing = conn.execute(
                    "SELECT 1 FROM users WHERE lower(username) = ?", (username.lower(),)
                ).fetchone()
                if existing:
                    raise DuplicateUsernameError("Username is already taken.")
                final_username = username
            else:
                base = _sanitize_username_base((clean_email or "student").split("@", 1)[0])
                candidate = base
                suffix = 2
                while conn.execute(
                    "SELECT 1 FROM users WHERE lower(username) = ?", (candidate.lower(),)
                ).fetchone():
                    candidate = f"{base}_{suffix}"
                    suffix += 1
                final_username = candidate

            cur = conn.execute(
                """
                INSERT INTO users (username, email, google_sub, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, 'user', ?)
                """,
                (final_username, clean_email, google_sub, password_hash, now),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._row_to_user(row)

    def get_user_by_identifier(self, identifier: str) -> dict | None:
        ident = identifier.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE lower(email) = ? OR lower(username) = ?",
                (ident, ident),
            ).fetchone()
            return self._row_to_user(row) if row else None

    def get_or_link_google_user(self, google_sub: str, email: str, preferred_name: str) -> dict:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE google_sub = ?", (google_sub,)
            ).fetchone()
            if not row and email:
                row = conn.execute(
                    "SELECT * FROM users WHERE lower(email) = ?", (email.lower(),)
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE users SET google_sub = ?, email = ? WHERE id = ?",
                        (google_sub, email, row["id"]),
                    )
                    row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
            if row:
                return self._row_to_user(row)

            base = _sanitize_username_base(preferred_name or email.split("@", 1)[0])
            candidate = base
            suffix = 2
            while conn.execute(
                "SELECT 1 FROM users WHERE lower(username) = ?", (candidate.lower(),)
            ).fetchone():
                candidate = f"{base}_{suffix}"
                suffix += 1

            cur = conn.execute(
                """
                INSERT INTO users (username, email, google_sub, password_hash, role, created_at)
                VALUES (?, ?, ?, '', 'user', ?)
                """,
                (candidate, email, google_sub, now),
            )
            created = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._row_to_user(created)

    def create_session(self, user_id: str, ttl_seconds: int) -> str:
        now = int(time.time())
        token = secrets.token_urlsafe(32)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (token, int(user_id), now + ttl_seconds, now),
            )
        return token

    def get_user_by_session(self, token: str) -> dict | None:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.*, s.expires_at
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
            return self._row_to_user(row)

    def delete_session(self, token: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def save_oauth_state(self, state: str, ttl_seconds: int) -> None:
        now = int(time.time())
        with self._connect() as conn:
            conn.execute("DELETE FROM oauth_states WHERE expires_at < ?", (now,))
            conn.execute(
                "INSERT INTO oauth_states (state, expires_at) VALUES (?, ?)",
                (state, now + ttl_seconds),
            )

    def consume_oauth_state(self, state: str) -> bool:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT expires_at FROM oauth_states WHERE state = ?", (state,)
            ).fetchone()
            conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
            return bool(row and row["expires_at"] >= now)

    def increment_stats(self, user_id: str, duration_seconds: int) -> dict:
        uid = int(user_id)
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET sessions_completed = sessions_completed + 1,
                    total_focus_seconds = total_focus_seconds + ?
                WHERE id = ?
                """,
                (duration_seconds, uid),
            )
            row = conn.execute(
                "SELECT sessions_completed, total_focus_seconds FROM users WHERE id = ?",
                (uid,),
            ).fetchone()
            return {
                "sessionsCompleted": row["sessions_completed"],
                "totalFocusSeconds": row["total_focus_seconds"],
            }

    def list_notes(self, user_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, mime_type, kind, size, text_content, updated_at
                FROM notes
                WHERE user_id = ?
                ORDER BY updated_at DESC
                """,
                (int(user_id),),
            ).fetchall()
            return [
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

    def create_note(
        self,
        user_id: str,
        note_id: str,
        name: str,
        mime_type: str,
        kind: str,
        size: int,
        text_content: str,
        blob_data: bytes | None,
        updated_at: int,
    ) -> dict:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO notes (id, user_id, name, mime_type, kind, size, text_content, blob_data, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (note_id, int(user_id), name, mime_type, kind, size, text_content, blob_data, updated_at),
            )
        return {
            "id": note_id,
            "name": name,
            "mimeType": mime_type,
            "kind": kind,
            "size": size,
            "textContent": text_content,
            "updatedAt": updated_at,
        }

    def get_note_content(self, user_id: str, note_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT name, mime_type, kind, text_content, blob_data FROM notes WHERE id = ? AND user_id = ?",
                (note_id, int(user_id)),
            ).fetchone()
            if not row:
                return None
            return {
                "name": row["name"],
                "mimeType": row["mime_type"],
                "kind": row["kind"],
                "textContent": row["text_content"],
                "blobData": row["blob_data"],
            }

    def update_text_note(
        self, user_id: str, note_id: str, text_content: str, size: int, updated_at: int
    ) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT kind FROM notes WHERE id = ? AND user_id = ?",
                (note_id, int(user_id)),
            ).fetchone()
            if not row or row["kind"] != "text":
                return False
            conn.execute(
                "UPDATE notes SET text_content = ?, size = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (text_content, size, updated_at, note_id, int(user_id)),
            )
            return True

    def delete_note(self, user_id: str, note_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM notes WHERE id = ? AND user_id = ?",
                (note_id, int(user_id)),
            )
            return cur.rowcount > 0


class MongoStore:
    """MongoDB authentication, authorization, and data store backed by PyMongo."""

    backend_name = "mongodb"

    def __init__(self, uri: str, db_name: str = "FocuedStudy", client=None) -> None:
        from bson import Binary
        from pymongo import DESCENDING, MongoClient, ReturnDocument
        from pymongo.errors import DuplicateKeyError

        self._Binary = Binary
        self._DESCENDING = DESCENDING
        self._ReturnDocument = ReturnDocument
        self._DuplicateKeyError = DuplicateKeyError
        self.db_name = db_name
        self.client = client if client is not None else MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[db_name]

    def init(self) -> None:
        self.client.admin.command("ping")
        users_col = self.db["users"]
        users_col.create_index("username_lower", unique=True)
        existing_indexes = users_col.index_information() if hasattr(users_col, "index_information") else {}
        if "email_lower_1" in existing_indexes and not existing_indexes["email_lower_1"].get("unique"):
            users_col.drop_index("email_lower_1")
        users_col.create_index(
            "email_lower",
            unique=True,
            partialFilterExpression={"email_lower": {"$type": "string"}},
        )
        users_col.create_index(
            "google_sub",
            unique=True,
            partialFilterExpression={"google_sub": {"$type": "string"}},
        )
        self.db["sessions"].create_index("token", unique=True)
        self.db["sessions"].create_index("expires_at_dt", expireAfterSeconds=0)
        self.db["oauth_states"].create_index("state", unique=True)
        self.db["oauth_states"].create_index("expires_at_dt", expireAfterSeconds=0)
        self.db["notes"].create_index([("user_id", 1), ("updated_at", self._DESCENDING)])
        self.db["notes"].create_index([("id", 1), ("user_id", 1)], unique=True)

    @staticmethod
    def _doc_to_user(doc: dict) -> dict:
        return {
            "id": str(doc["_id"]),
            "username": doc["username"],
            "email": doc.get("email"),
            "role": doc.get("role", "user"),
            "password_hash": doc.get("password_hash", ""),
            "sessionsCompleted": int(doc.get("sessions_completed", 0)),
            "totalFocusSeconds": int(doc.get("total_focus_seconds", 0)),
        }

    def create_user(
        self,
        username: str | None,
        password_hash: str,
        email: str | None = None,
        google_sub: str | None = None,
    ) -> dict:
        clean_email = email.strip() if email else None
        if clean_email and self.db["users"].find_one({"email_lower": clean_email.lower()}, {"_id": 1}):
            raise DuplicateEmailError("An account with this Gmail/email already exists.")

        if username:
            final_username = username
        else:
            base = _sanitize_username_base((clean_email or "student").split("@", 1)[0])
            candidate = base
            suffix = 2
            while self.db["users"].find_one({"username_lower": candidate.lower()}, {"_id": 1}):
                candidate = f"{base}_{suffix}"
                suffix += 1
            final_username = candidate

        doc = {
            "username": final_username,
            "username_lower": final_username.lower(),
            "password_hash": password_hash,
            "role": "user",
            "sessions_completed": 0,
            "total_focus_seconds": 0,
            "created_at": int(time.time()),
        }
        if clean_email:
            doc["email"] = clean_email
            doc["email_lower"] = clean_email.lower()
        if google_sub:
            doc["google_sub"] = google_sub

        try:
            result = self.db["users"].insert_one(doc)
        except self._DuplicateKeyError as exc:
            msg = str(exc).lower()
            if "email" in msg:
                raise DuplicateEmailError("An account with this Gmail/email already exists.") from exc
            raise DuplicateUsernameError("Username is already taken.") from exc
        doc["_id"] = result.inserted_id
        return self._doc_to_user(doc)

    def get_user_by_identifier(self, identifier: str) -> dict | None:
        ident = identifier.strip().lower()
        doc = self.db["users"].find_one({"email_lower": ident})
        if not doc:
            doc = self.db["users"].find_one({"username_lower": ident})
        return self._doc_to_user(doc) if doc else None

    def get_or_link_google_user(self, google_sub: str, email: str, preferred_name: str) -> dict:
        doc = self.db["users"].find_one({"google_sub": google_sub})
        if not doc and email:
            doc = self.db["users"].find_one({"email_lower": email.lower()})
            if doc:
                doc = self.db["users"].find_one_and_update(
                    {"_id": doc["_id"]},
                    {"$set": {"google_sub": google_sub, "email": email, "email_lower": email.lower()}},
                    return_document=self._ReturnDocument.AFTER,
                )
        if doc:
            return self._doc_to_user(doc)

        base = _sanitize_username_base(preferred_name or email.split("@", 1)[0])
        candidate = base
        suffix = 2
        while self.db["users"].find_one({"username_lower": candidate.lower()}, {"_id": 1}):
            candidate = f"{base}_{suffix}"
            suffix += 1

        return self.create_user(
            username=candidate,
            password_hash="",
            email=email,
            google_sub=google_sub,
        )

    def create_session(self, user_id: str, ttl_seconds: int) -> str:
        now = int(time.time())
        expires_at = now + ttl_seconds
        token = secrets.token_urlsafe(32)
        self.db["sessions"].insert_one(
            {
                "token": token,
                "user_id": user_id,
                "expires_at": expires_at,
                "expires_at_dt": datetime.fromtimestamp(expires_at, tz=timezone.utc),
                "created_at": now,
            }
        )
        return token

    def get_user_by_session(self, token: str) -> dict | None:
        from bson import ObjectId

        session = self.db["sessions"].find_one({"token": token})
        if not session:
            return None
        if int(session.get("expires_at", 0)) < int(time.time()):
            self.db["sessions"].delete_one({"token": token})
            return None

        raw_uid = session["user_id"]
        query_id = ObjectId(raw_uid) if ObjectId.is_valid(raw_uid) else raw_uid
        user_doc = self.db["users"].find_one({"_id": query_id})
        return self._doc_to_user(user_doc) if user_doc else None

    def delete_session(self, token: str) -> None:
        self.db["sessions"].delete_one({"token": token})

    def save_oauth_state(self, state: str, ttl_seconds: int) -> None:
        expires_at = int(time.time()) + ttl_seconds
        self.db["oauth_states"].insert_one(
            {
                "state": state,
                "expires_at": expires_at,
                "expires_at_dt": datetime.fromtimestamp(expires_at, tz=timezone.utc),
            }
        )

    def consume_oauth_state(self, state: str) -> bool:
        doc = self.db["oauth_states"].find_one_and_delete({"state": state})
        return bool(doc and int(doc.get("expires_at", 0)) >= int(time.time()))

    def increment_stats(self, user_id: str, duration_seconds: int) -> dict:
        from bson import ObjectId

        query_id = ObjectId(user_id) if ObjectId.is_valid(user_id) else user_id
        updated = self.db["users"].find_one_and_update(
            {"_id": query_id},
            {"$inc": {"sessions_completed": 1, "total_focus_seconds": duration_seconds}},
            return_document=self._ReturnDocument.AFTER,
        )
        return {
            "sessionsCompleted": int(updated.get("sessions_completed", 0)),
            "totalFocusSeconds": int(updated.get("total_focus_seconds", 0)),
        }

    def list_notes(self, user_id: str) -> list[dict]:
        cursor = self.db["notes"].find(
            {"user_id": user_id},
            {"blob_data": 0, "_id": 0},
        ).sort("updated_at", self._DESCENDING)
        return [
            {
                "id": doc["id"],
                "name": doc["name"],
                "mimeType": doc["mime_type"],
                "kind": doc["kind"],
                "size": int(doc["size"]),
                "textContent": doc.get("text_content", "") if doc["kind"] == "text" else "",
                "updatedAt": int(doc["updated_at"]),
            }
            for doc in cursor
        ]

    def create_note(
        self,
        user_id: str,
        note_id: str,
        name: str,
        mime_type: str,
        kind: str,
        size: int,
        text_content: str,
        blob_data: bytes | None,
        updated_at: int,
    ) -> dict:
        doc = {
            "id": note_id,
            "user_id": user_id,
            "name": name,
            "mime_type": mime_type,
            "kind": kind,
            "size": size,
            "text_content": text_content,
            "blob_data": self._Binary(blob_data) if blob_data is not None else None,
            "updated_at": updated_at,
        }
        self.db["notes"].insert_one(doc)
        return {
            "id": note_id,
            "name": name,
            "mimeType": mime_type,
            "kind": kind,
            "size": size,
            "textContent": text_content,
            "updatedAt": updated_at,
        }

    def get_note_content(self, user_id: str, note_id: str) -> dict | None:
        doc = self.db["notes"].find_one({"id": note_id, "user_id": user_id})
        if not doc:
            return None
        blob = doc.get("blob_data")
        return {
            "name": doc["name"],
            "mimeType": doc["mime_type"],
            "kind": doc["kind"],
            "textContent": doc.get("text_content", ""),
            "blobData": bytes(blob) if blob is not None else b"",
        }

    def update_text_note(
        self, user_id: str, note_id: str, text_content: str, size: int, updated_at: int
    ) -> bool:
        res = self.db["notes"].update_one(
            {"id": note_id, "user_id": user_id, "kind": "text"},
            {"$set": {"text_content": text_content, "size": size, "updated_at": updated_at}},
        )
        return res.matched_count > 0

    def delete_note(self, user_id: str, note_id: str) -> bool:
        res = self.db["notes"].delete_one({"id": note_id, "user_id": user_id})
        return res.deleted_count > 0


def create_store(sqlite_path: Path) -> StudyLockStore:
    mongo_uri = os.environ.get("MONGODB_URI", "").strip()
    mongo_db = os.environ.get("MONGODB_DB_NAME", "FocuedStudy").strip() or "FocuedStudy"
    if mongo_uri:
        store: StudyLockStore = MongoStore(mongo_uri, mongo_db)
        store.init()
        return store
    fallback = SQLiteStore(sqlite_path)
    fallback.init()
    return fallback
