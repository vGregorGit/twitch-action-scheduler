# Twitch Action Scheduler
Local single-account Windows application. Python 3.11+.

## Start
1. Install Python from https://www.python.org/downloads/windows/ (include Python Launcher).
2. Extract this archive into a private folder, not a shared or synchronized folder.
3. Double-click `start.bat`. First start installs dependencies in `.venv` and requires Internet. Keep its console open. Dashboard: http://localhost:5000.
4. Open https://dev.twitch.tv/console/apps and register a Confidential application. Use `http://localhost:5000/oauth/callback` as OAuth Redirect URL, and an appropriate application category. Copy the client ID and generate a client secret.
5. In Settings enter these values, save and click Connect with Twitch. Authorize the two scopes. Use localhost rather than 127.0.0.1 for the OAuth flow.
6. Create an event at least a minute in the future. For the first live test use a harmless chat message in your own channel. Check the activity log.
7. Double-click `stop.bat` to stop both processes. Do not put your computer to sleep during scheduled actions.

## Design
Two Python processes with SQLite WAL and atomic job claims. One worker protected by an OS file lock. Poll interval 150 ms while idle; sequential execution, so simultaneous actions can be delayed by earlier network requests. Times are stored as Unix UTC timestamps and displayed in Europe/Berlin. DST gaps are rejected and repeated hours require an explicit choice. Default maximum lateness is 30 seconds; configurable 1–3600 seconds. Missed events are Failed, with reason. Restart does not resend completed events. Interrupted chat sends and ambiguous network failures are not retried, since Twitch has no client idempotency guarantee. Definite connection timeouts and rate limits may be retried within the lateness window; title/category updates may be retried as they set a value. A successful response is not a guarantee of exact delivery time. A PC shutdown, sleep, network failure or Twitch outage can prevent delivery. Status is based on the Twitch response, not an independent observation of the stream. Disconnect is local; revoke access in Twitch Connections if desired. An in-flight request may still complete after disconnect. Old pending events are bound to their original account.

## Security
Loopback HTTP only; Host header validation, CSRF header, one-time OAuth state, no external frontend scripts, no tokens in logs or JSON responses. Fernet encryption for OAuth credentials in SQLite; encryption key stored alongside database in `data/key`. Protect the entire directory using Windows account permissions; encryption alone does not protect against a user who can read both files. Do not share or cloud-sync data/key or database. No authentication against other processes/users on the same machine; intended for a trusted single-user PC. The built-in Python HTTP server is deliberately local-only, not suitable for public deployment.

## Files
`app.py` local HTTP server/API/OAuth routes; `core.py` storage, encryption and time handling; `twitch.py` API client; `worker.py` scheduler; `launcher.py` process supervisor; `static/` and `templates/` frontend. Uses native CSS and inline SVG instead of a Tailwind build/Lucide library, and Python's HTTP server instead of Flask (Flask unavailable in the build environment). SQLite scheduler instead of APScheduler. No external frontend dependencies. `.env.example` documents an optional environment variable, not an automatically loaded file.

## Tests
Run `.venv\Scripts\python.exe -m unittest discover -s tests -v`. Mock tests do not touch Twitch. Build environment tests are Linux-based, not a Windows or live Twitch acceptance test. Actual OAuth registration, live delivery, Windows launch/stop and browser interaction should be verified on your PC. API references: https://dev.twitch.tv/docs/api/reference/ and https://dev.twitch.tv/docs/authentication/validate-tokens/ and https://dev.twitch.tv/docs/authentication/refresh-tokens/.
