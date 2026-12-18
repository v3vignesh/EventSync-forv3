import pytest

from app import create_app
from app.extensions import db
from app.models import Event, Participant, WorkshopSession
from app.services.registration import create_user, register_for_session
from app.utils import utcnow
from datetime import timedelta

PW = "EventSync@123"


@pytest.fixture()
def app(tmp_path):
    app = create_app({
        "TESTING": True, "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        "LOGIN_MAX_ATTEMPTS": 5, "STREAM_POLL_SECONDS": 0.05,
    })
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.engine.dispose()


@pytest.fixture()
def world(app):
    """Organizer, two volunteers, three participants, one event, two sessions (capacity 2 and 1)."""
    org = create_user("Olivia Org", "org@t.test", PW, "organizer")
    v1 = create_user("Vik Vol", "v1@t.test", PW, "volunteer")
    v2 = create_user("Vani Vol", "v2@t.test", PW, "volunteer")
    users = [create_user(n, f"{n.split()[0].lower()}@t.test", PW, "participant") for n in ("Asha Rao", "Bala Kumar", "Chitra Devi")]
    db.session.commit()
    now = utcnow()
    ev = Event(name="Test Summit", starts_at=now, ends_at=now + timedelta(hours=8), created_by=org.id)
    db.session.add(ev)
    db.session.flush()
    s1 = WorkshopSession(event_id=ev.id, title="Big Room", capacity=2, starts_at=now, ends_at=now + timedelta(hours=1))
    s2 = WorkshopSession(event_id=ev.id, title="Tiny Room", capacity=1, starts_at=now, ends_at=now + timedelta(hours=1))
    other = WorkshopSession(event_id=ev.id, title="Other Room", capacity=5, starts_at=now, ends_at=now + timedelta(hours=1))
    db.session.add_all([s1, s2, other])
    db.session.flush()
    parts = [u.participant for u in users]
    for p in parts:
        register_for_session(p, s1, org)
        register_for_session(p, s2, org)
    db.session.commit()
    return dict(org=org.id, v1=v1.id, v2=v2.id, parts=[p.id for p in parts], ev=ev.id,
                s1=s1.id, s2=s2.id, other=other.id)


def login(client, email, password=PW):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=False)


@pytest.fixture()
def org_client(app, world):
    c = app.test_client()
    assert login(c, "org@t.test").status_code == 302
    return c


@pytest.fixture()
def vol_client(app, world):
    c = app.test_client()
    assert login(c, "v1@t.test").status_code == 302
    return c


@pytest.fixture()
def part_client(app, world):
    c = app.test_client()
    assert login(c, "asha@t.test").status_code == 302
    return c


def issue(client, session_id):
    r = client.post("/api/tokens", json={"session_id": session_id})
    assert r.status_code == 200, r.get_json()
    return r.get_json()
