# StudyLock — Study Focus Timer & Study Hours Guard

A dark botanical glassmorphism study focus web app with user authentication, customizable countdown timers, a strict **Study Hours** close guard, and a per-user **Study Notes** vault.

## Features

- **User Authentication & Isolation:** Sign in with **Google OAuth 2.0** or username/password (`PBKDF2-HMAC-SHA256` salted hashing, `HttpOnly` session cookies, and SQLite persistence in `studylock.db`). Each user has private study stats and notes.
- **Study Timers & Presets:** Choose from quick presets (`15m`, `25m`, `50m`, `90m`) or set any custom duration (`hours : minutes : seconds`).
- **Strict Focus Mode (3-Warning Lock):** While a study session is active with **Strict Study Hours Lock** enabled, attempting to close/exit or sign out triggers up to **3 strict warnings** displaying:
  > **You are in Study Hours!!**
- **4th-Attempt Exit:** After all 3 strict warnings have been triggered, a 4th close attempt unlocks and ends the study session.
- **Tab Close Guard:** Uses the browser's `beforeunload` protection during locked Study Hours so closing or refreshing the tab prompts for confirmation.
- **Study Notes Vault:** Upload `.txt`, `.md`, `.pdf`, or image notes (`.png`, `.jpg`, `.webp`, etc.) via drag-and-drop or file picker, create quick inline notes, edit text notes with auto-save, view PDFs/images directly in the app, and download or delete notes.

## Files

- `server.py` — Zero-dependency Python HTTP server with auth, session cookies, and SQLite storage
- `index.html` — Auth gate, timer hero, presets, focus settings, and Study Notes UI
- `styles.css` — Dark botanical frosted glassmorphism styling
- `app.js` — Auth flow, countdown timer, 3-warning Focus Mode lock, audio cues, and notes API client

## Running Locally

Start the StudyLock server in the project directory:

```bash
python3 server.py
```

Then open [http://localhost:8000](http://localhost:8000) in your browser.

### Optional: Enable Google Sign-In

1. Create an OAuth 2.0 Client ID (Web application) in Google Cloud Console.
2. Add `http://localhost:8000/api/auth/google/callback` to **Authorized redirect URIs**.
3. Copy `.env.example` to `.env` and fill in `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
4. Restart `python3 server.py`.
