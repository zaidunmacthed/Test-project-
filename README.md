# StudyLock — Study Focus Timer & Study Hours Guard

A dark botanical glassmorphism study focus web app with **Google OAuth 2.0** + **MongoDB (`FocuedStudy`)** Gmail/username authentication & authorization, customizable countdown timers, a strict **Study Hours** close guard, and a per-user **Study Notes** vault.

## Features

- **Google OAuth 2.0 & MongoDB Auth:** Sign in via **Continue with Google / Gmail** (`accounts.google.com`) or Gmail/username + password (`PBKDF2-HMAC-SHA256` salted hashing), role-checked `HttpOnly` session cookies, and MongoDB Atlas persistence (`FocuedStudy`), with local SQLite fallback when `MONGODB_URI` is unset.
- **Study Timers & Presets:** Choose from quick presets (`15m`, `25m`, `50m`, `90m`) or set any custom duration (`hours : minutes : seconds`).
- **Strict Focus Mode (3-Warning Lock):** While a study session is active with **Strict Study Hours Lock** enabled, attempting to close/exit or sign out triggers up to **3 strict warnings** displaying:
  > **You are in Study Hours!!**
- **4th-Attempt Exit:** After all 3 strict warnings have been triggered, a 4th close attempt unlocks and ends the study session.
- **Tab Close Guard:** Uses the browser's `beforeunload` protection during locked Study Hours so closing or refreshing the tab prompts for confirmation.
- **Study Notes Vault:** Upload `.txt`, `.md`, `.pdf`, or image notes (`.png`, `.jpg`, `.webp`, etc.) via drag-and-drop or file picker, create quick inline notes, edit text notes with auto-save, view PDFs/images directly in the app, and download or delete notes.

## Files

- `server.py` — Python HTTP server with Google OAuth 2.0, MongoDB-backed auth/authorization, and session cookies
- `db.py` — `MongoStore` (PyMongo) and `SQLiteStore` persistence backends
- `index.html` — Auth gate, timer hero, presets, focus settings, and Study Notes UI
- `styles.css` — Dark botanical frosted glassmorphism styling
- `app.js` — Auth flow, countdown timer, 3-warning Focus Mode lock, audio cues, and notes API client
- `requirements.txt` — Python dependencies (`pymongo`, `dnspython`)

## Running Locally

1. Install dependencies (if not already installed in `.venv`):
   ```bash
   uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and set your **MongoDB** connection string:
   ```env
   MONGODB_URI=mongodb+srv://<user>:<password>@<cluster>.mongodb.net/
   MONGODB_DB_NAME=FocuedStudy
   ```
3. To enable **Continue with Google / Gmail** (`accounts.google.com`):
   - Create a Web Application **OAuth 2.0 Client ID** in Google Cloud Console.
   - Add your callback URL to **Authorized redirect URIs** (e.g. `http://localhost:8001/api/auth/google/callback` or `http://localhost:8000/api/auth/google/callback`).
   - Fill in `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` in `.env`.
4. Start the server:
   ```bash
   PORT=8001 python3 server.py
   ```
5. Open [http://localhost:8001](http://localhost:8001) and check `/api/health` to verify `"database": "mongodb"` and `"databaseName": "FocuedStudy"`.
