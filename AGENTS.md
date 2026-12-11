# StudyLock — Project Memory & Guidelines

## Overview
**StudyLock** is a dark botanical glassmorphism study focus web application with Google OAuth 2.0 + MongoDB (`FocuedStudy`) Gmail/username authentication & authorization, study timers, a strict Study Hours exit guard, and a per-user Study Notes vault.

## Architecture & Key Files
- `server.py` — Python 3.14 HTTP server (`ThreadingHTTPServer` on port `8000` by default). Handles:
  - Google OAuth 2.0 Authorization Code flow (`/api/auth/providers`, `/api/auth/google/login`, `/api/auth/google/callback`) using `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` from `.env`
  - Gmail/email and username/password auth & role authorization (`PBKDF2-HMAC-SHA256`, 200k iterations) and `HttpOnly`, `SameSite=Lax` session cookies (`studylock_session`) stored in MongoDB
  - Health endpoint (`/api/health`) reporting active database backend (`mongodb` or `sqlite`) and `databaseName` (`FocuedStudy`)
  - Allowlisted static file serving (never exposes `server.py`, `db.py`, `.env`, or `studylock.db`)
- `db.py` — Storage & authorization abstraction with `MongoStore` (PyMongo via `MONGODB_URI` + `MONGODB_DB_NAME=FocuedStudy`) and `SQLiteStore` (`studylock.db` fallback) for per-user isolated stats and notes (`/api/stats`, `/api/stats/complete`, `/api/notes`, `/api/notes/<id>`, `/api/notes/<id>/content`).
- `requirements.txt` / `.venv` — `pymongo` and `dnspython` dependencies (automatically added to `sys.path` in `server.py`).
- `index.html` — Frosted dark-botanical auth gate (`#authView`) with Google OAuth button (`#googleLoginBtn`) + Gmail/username login & signup, hero timer, 4 preset tiles (`15m`, `25m`, `50m`, `90m`), custom timer, focus guard settings, stats, Study Notes workspace, and strict warning/info modals.
- `styles.css` — Dark botanical frosted glassmorphism theme using `assets/botanical-dark.jpg` as the fixed background canvas.
- `app.js` — Client state, auth gate & Google OAuth wiring, countdown timer, 3-warning Study Hours lock, Web Audio tones, and notes upload/editor/viewer.
- `test_server.py` — Automated `unittest` suite covering Google OAuth, Gmail/username auth lifecycle, cross-user isolation, MongoDB store operations, static allowlist security, and HTML/JS DOM ID parity.
- `.env.example` / `.gitignore` — `.env`, `.venv/`, and `studylock.db` are gitignored and must never be committed.

## Core Product Rules (Do Not Break)
1. **3 Strict Study Hours Warnings:** When **Strict Study Hours Lock** is enabled and a session is `running` or `paused`, attempting to close (`Close App`, `Esc`) or `Sign Out` must block exit and show **3 strict warnings** with the exact message `You are in Study Hours!!` (`1 / 3`, `2 / 3`, `3 / 3 — FINAL`), unlocking and ending the session only on the **4th attempt**.
2. **DOM ID Integrity:** Keep all element IDs referenced in `app.js` synchronized with `index.html` (`test_frontend_dom_ids_match`).
3. **Notes Access During Study:** Uploading, viewing, editing, and downloading Study Notes must remain usable while Study Hours Lock is active.

## Common Commands
- Run app locally: `python3 server.py` (or `PORT=8001 python3 server.py`)
- Run tests: `python3 -m unittest test_server.py -v`
