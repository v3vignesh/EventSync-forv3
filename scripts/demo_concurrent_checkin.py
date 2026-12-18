"""Demonstrates two separate volunteer browser sessions submitting the SAME token at the same instant.

    python scripts/demo_concurrent_checkin.py

Uses a throw-away database, so your real data is untouched. Expected: exactly one HTTP 200, one 409.
"""
import sys
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Checkin, Event, WorkshopSession  # noqa: E402
from app.services.registration import create_user, register_for_session  # noqa: E402
from app.utils import utcnow  # noqa: E402

PW = "Demo@12345"
tmp = tempfile.mkdtemp()
app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                  "SQLALCHEMY_DATABASE_URI": f"sqlite:///{Path(tmp, 'demo.db').as_posix()}"})
with app.app_context():
    db.create_all()
    org = create_user("Org", "org@demo.test", PW, "organizer")
    create_user("Volunteer One", "v1@demo.test", PW, "volunteer")
    create_user("Volunteer Two", "v2@demo.test", PW, "volunteer")
    p = create_user("Pat Participant", "pat@demo.test", PW, "participant").participant
    db.session.commit()
    now = utcnow()
    ev = Event(name="Demo", starts_at=now, ends_at=now + timedelta(hours=4), created_by=org.id)
    db.session.add(ev); db.session.flush()
    s = WorkshopSession(event_id=ev.id, title="Demo Workshop", capacity=10, starts_at=now, ends_at=now + timedelta(hours=1))
    db.session.add(s); db.session.flush()
    register_for_session(p, s, org)
    db.session.commit()
    sid = s.id

def browser(email):
    c = app.test_client()
    c.post("/login", data={"email": email, "password": PW})
    return c

pat, v1, v2 = browser("pat@demo.test"), browser("v1@demo.test"), browser("v2@demo.test")
token = pat.post("/api/tokens", json={"session_id": sid}).get_json()["token"]
print(f"Participant token: {token}\nTwo volunteer browser sessions submit it simultaneously...\n")

barrier, results = threading.Barrier(2), {}
def fire(name, client):
    barrier.wait()
    r = client.post("/api/checkin", json={"token": token, "session_id": sid})
    results[name] = (r.status_code, r.get_json()["code"], r.get_json()["message"])

threads = [threading.Thread(target=fire, args=("Volunteer One", v1)), threading.Thread(target=fire, args=("Volunteer Two", v2))]
[t.start() for t in threads]; [t.join() for t in threads]
for name, (status, code, msg) in sorted(results.items()):
    print(f"  {name:14s} -> HTTP {status}  [{code}]  {msg}")
with app.app_context():
    n = Checkin.query.count()
print(f"\nCheck-in rows in database: {n}")
assert sorted(r[0] for r in results.values()) == [200, 409] and n == 1
print("PASS: exactly one check-in accepted.")
