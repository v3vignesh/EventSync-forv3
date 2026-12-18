import threading

from app.extensions import db
from app.models import AuditEntry, Checkin
from app.services import realtime
from app.services.checkin import perform_checkin
from tests.conftest import issue, login


def _race(fns):
    barrier = threading.Barrier(len(fns))
    out = [None] * len(fns)

    def run(i):
        barrier.wait()
        out[i] = fns[i]()

    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(fns))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return out


def test_two_browser_sessions_same_token_exactly_one_accepted(app, world, part_client):
    """Two separate volunteer browser sessions submit the same token at the same instant."""
    token = issue(part_client, world["s1"])["token"]
    c1, c2 = app.test_client(), app.test_client()
    login(c1, "v1@t.test"); login(c2, "v2@t.test")
    post = lambda c: (lambda: c.post("/api/checkin", json={"token": token, "session_id": world["s1"]}))
    r1, r2 = _race([post(c1), post(c2)])
    codes = sorted([r1.status_code, r2.status_code])
    assert codes == [200, 409], (r1.get_json(), r2.get_json())
    assert Checkin.query.filter_by(participant_id=world["parts"][0], session_id=world["s1"]).count() == 1
    assert AuditEntry.query.filter_by(action="checkin.create").count() == 1


def test_many_concurrent_requests_one_accepted(app, world, part_client):
    token = issue(part_client, world["s1"])["token"]
    clients = []
    for i in range(8):
        c = app.test_client(); login(c, "v1@t.test" if i % 2 else "v2@t.test"); clients.append(c)
    res = _race([(lambda c=c: c.post("/api/checkin", json={"token": token, "session_id": world["s1"]})) for c in clients])
    assert sum(r.status_code == 200 for r in res) == 1
    assert all(r.status_code in (200, 409) for r in res)
    assert Checkin.query.count() == 1


def test_concurrent_capacity_never_exceeded(app, world):
    """Three different participants race for the single seat in 'Tiny Room'."""
    toks = []
    for email in ("asha@t.test", "bala@t.test", "chitra@t.test"):
        c = app.test_client(); login(c, email); toks.append(issue(c, world["s2"])["token"])
    vols = []
    for e in ("v1@t.test", "v2@t.test", "v1@t.test"):
        c = app.test_client(); login(c, e); vols.append(c)
    res = _race([(lambda c=c, t=t: c.post("/api/checkin", json={"token": t, "session_id": world["s2"]})) for c, t in zip(vols, toks)])
    assert sum(r.status_code == 200 for r in res) == 1
    assert sorted(r.get_json().get("code") for r in res if r.status_code != 200) == ["capacity_full"] * 2
    assert Checkin.query.filter_by(session_id=world["s2"]).count() == 1


def test_service_level_race_on_unique_constraint(app, world, part_client):
    """Even bypassing HTTP, simultaneous service calls from separate DB sessions are safe."""
    token = issue(part_client, world["s1"])["token"]
    from app.models import User

    def attempt(uid):
        with app.app_context():
            actor = db.session.get(User, uid)
            r = perform_checkin(token, world["s1"], actor)
            db.session.remove()
            return r.ok

    results = _race([lambda: attempt(world["v1"]), lambda: attempt(world["v2"]), lambda: attempt(world["v1"])])
    assert results.count(True) == 1
    assert Checkin.query.count() == 1


def test_realtime_stream_announces_changes_and_stats_follow(app, world, vol_client, part_client):
    c = app.test_client(); login(c, "org@t.test")
    before = c.get("/api/stats").get_json()
    assert before["total_checkins"] == 0 and before["checked_in_participants"] == 0

    with app.app_context():
        first = list(realtime.event_stream(app, poll=0.01, heartbeat=0.02, max_loops=3))
    assert first[0].startswith("retry:") and any("event: update" in m for m in first)
    v_before = [m for m in first if "event: update" in m][0]

    tok = issue(part_client, world["s1"])["token"]
    assert vol_client.post("/api/checkin", json={"token": tok, "session_id": world["s1"]}).status_code == 200

    after = c.get("/api/stats").get_json()
    assert after["total_checkins"] == 1 and after["checked_in_participants"] == 1
    assert after["recent"][0]["participant"] == "Asha Rao"
    sess = next(s for s in after["sessions"] if s["id"] == world["s1"])
    assert sess["checked_in"] == 1 and sess["remaining"] == 1 and sess["registered"] == 3
    assert after["attendance_pct"] == round(1 / after["total_registrations"] * 100, 1)
    assert after["timeline"][0]["action"] == "checkin.create"

    with app.app_context():
        later = list(realtime.event_stream(app, poll=0.01, heartbeat=0.02, max_loops=2))
    assert [m for m in later if "event: update" in m][0] != v_before   # version moved on


def test_stream_endpoint_serves_event_stream(app, world, org_client):
    r = org_client.get("/api/stream", buffered=False)
    assert r.status_code == 200 and r.mimetype == "text/event-stream"
    it = iter(r.response)
    assert next(it).startswith(b"retry:")
    first = next(it)
    assert b"event: update" in first
    r.close()


def test_stats_scoped_by_event_and_dashboard_matches_db(org_client, world):
    d = org_client.get(f"/api/stats?event_id={world['ev']}").get_json()
    assert d["registered_participants"] == 3 and d["total_registrations"] == 6
    assert d["active_sessions"] == 3 and d["remaining_capacity"] == 2 + 1 + 5
    assert org_client.get("/api/stats?event_id=99999").get_json()["total_registrations"] == 0
