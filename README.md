# EventSync – Live Workshop Check-In

A real-time Flask web application for running workshop check-ins, with an **Ice Silver × Deep Aubergine × Marigold**
iOS 26 "Liquid Glass" interface, spring-physics motion, live dashboards (Server-Sent Events), short-lived check-in
tokens, role-based access and a full audit trail.

## Quick start (Windows PowerShell, VS Code)

Open the project folder in VS Code → **Terminal ▸ New Terminal** (PowerShell), then:

```powershell
# one-time (creates .venv, installs packages, creates .env, builds DB, loads demo data)
Set-ExecutionPolicy -Scope Process Bypass
.\setup.ps1

# start the app
.\run.ps1          # → http://127.0.0.1:5000

# run the 64 automated tests
.\test.ps1
```

<details><summary>Same thing, step by step (no scripts)</summary>

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env          # then put a long random SECRET_KEY in .env
$env:FLASK_APP = "run.py"
flask db upgrade                     # create the database from migrations
flask seed                           # demo data (add --reset to wipe & reload)
python run.py                        # start the server
python -m pytest -v                  # tests
python scripts\demo_concurrent_checkin.py   # two browser sessions, one accepted
```
</details>

### Demo accounts (password for all: `EventSync@123`)
| Role | Email |
|---|---|
| Organizer | organizer@eventsync.test |
| Volunteer | volunteer@eventsync.test · volunteer2@eventsync.test |
| Participant | asha@eventsync.test (and 23 others, e.g. bala@, charan@ …) |

### Try the live flow (≈1 minute)
1. Sign in as **participant** (`bala@eventsync.test`) in one browser window → *Get check-in token* on a session.
2. Sign in as **volunteer** in a second window (or private window) → *Check-in* → pick the session → enter the token.
3. Sign in as **organizer** in a third window: dashboard counters, graph, feed and timeline update instantly;
   the participant's page flips to **✓ Checked in** without a reload.
4. Submit the same token again → refused as a duplicate (never counted twice).

## What's inside
| Area | Details |
|---|---|
| Participant | register, participant codes (`ES01-XXXX`), sign up for sessions, issue/revoke own short-lived token (default 5 min), live check-in status |
| Volunteer | dashboard, live check-in console (token + session validation), participant lookup, clear success/error results |
| Organizer | events, sessions & seat capacity, participants (search/filter/register/cancel), participant codes, issue/revoke tokens, team accounts, live dashboard, analytics, audit history, CSV export |
| Real time | Server-Sent Events (`/api/stream`) driven by a DB version number → works across multiple browsers *and* server processes; "Live / Connecting / Stale / Offline" indicator, last-updated stamp, automatic reconnect |
| Audit | action, actor, timestamp, previous state, new state, result (+ failure reason) for every change and every refused check-in |
| Security | password hashing (Werkzeug), CSRF on all forms/AJAX, server-side role checks on every route and API, session cookie flags, login throttling, safe redirects, CSP + security headers, parameterised SQL (SQLAlchemy), CSV-injection guard |

Check-in rules (all enforced server-side): token exists → not revoked → not expired → matches the chosen session →
session active → participant registered → not already checked in → token unused → seat available.

## Why a participant can never be counted twice
1. `UNIQUE(participant_id, session_id)` on `checkins` (database-level guarantee, works across processes).
2. The token is consumed with a conditional `UPDATE … WHERE used_at IS NULL` – only one request can win.
3. Attendance is written with one atomic `INSERT … SELECT … WHERE count < capacity` – capacity can't be exceeded.
4. A process-wide lock serialises attempts inside one server process.

`python scripts\demo_concurrent_checkin.py` shows two separate volunteer sessions firing the same token at once:
one gets HTTP 200, the other 409.

## Project layout
```
app/
  __init__.py        application factory, error handlers, security headers
  models/            SQLAlchemy models (User, Participant, Event, WorkshopSession, Registration,
                     ParticipantCode, CheckinToken, Checkin, AuditEntry)
  routes/            auth, organizer, volunteer, participant, api (JSON + SSE)
  services/          checkin (atomic engine), tokens, registration, stats, realtime, audit
  templates/         Jinja pages + partials   |   static/css, static/js (ES modules), static/images
migrations/          Alembic migration (flask db upgrade)
tests/               64 pytest tests
scripts/             concurrency demo
config.py · run.py · requirements.txt · .env.example · setup.ps1 · run.ps1 · test.ps1
```
Seat capacity lives on `WorkshopSession.capacity` (CHECK > 0); remaining seats are always derived from real
check-in rows, so numbers cannot drift.

## Tests (`.\test.ps1`)
Registration · login/logout · role permissions · unauthenticated & cross-role URL/API access · event & session CRUD ·
valid check-in · expired / revoked / invalid token · invalid & wrong session · duplicate check-in · maximum capacity ·
concurrent requests from separate sessions (exactly one accepted) · audit history · real-time stream & live stats ·
CSRF · CSV export.

## Notes & honest limits
* **Frame rate:** animations use only `transform`/`opacity`, keep `backdrop-filter` to a few surfaces, and respect
  *prefers-reduced-motion*, to suit 120 Hz displays – but actual FPS depends on your browser, display and hardware.
* **SQLite** is used for local development. Set `DATABASE_URL` to PostgreSQL/MySQL for production (migration-ready);
  the single-statement capacity guard and unique constraint are portable.
* For production use a real WSGI server (`waitress` is in requirements: `waitress-serve --threads=16 run:app`),
  HTTPS, `SESSION_COOKIE_SECURE=1` and a strong `SECRET_KEY`.
* Event/session times are stored as entered (wall-clock); system timestamps are UTC and shown in each viewer's local time.
* Demo passwords are for local testing only – change them before any real use.
