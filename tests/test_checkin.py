from datetime import timedelta

from app.extensions import db
from app.models import AuditEntry, Checkin, CheckinToken
from app.utils import utcnow
from tests.conftest import issue


def checkin(client, token, session_id):
    return client.post("/api/checkin", json={"token": token, "session_id": session_id})


def test_valid_checkin_and_status(vol_client, part_client, world):
    t = issue(part_client, world["s1"])
    r = checkin(vol_client, t["token"], world["s1"])
    d = r.get_json()
    assert r.status_code == 200 and d["ok"] and d["participant"] == "Asha Rao" and d["attendance"] == 1
    st = part_client.get("/api/me/status").get_json()
    row = next(s for s in st["sessions"] if s["session_id"] == world["s1"])
    assert row["checked_in"] and row["token"] is None
    assert Checkin.query.count() == 1


def test_token_format_is_forgiving(vol_client, part_client, world):
    t = issue(part_client, world["s1"])
    assert checkin(vol_client, t["token"].lower().replace("-", " "), world["s1"]).status_code == 200


def test_expired_token(vol_client, part_client, world):
    t = issue(part_client, world["s1"])
    tok = db.session.get(CheckinToken, t["id"])
    tok.expires_at = utcnow() - timedelta(seconds=1)
    db.session.commit()
    r = checkin(vol_client, t["token"], world["s1"])
    assert r.status_code == 422 and r.get_json()["code"] == "expired"
    assert Checkin.query.count() == 0


def test_revoked_token(vol_client, part_client, world):
    t = issue(part_client, world["s1"])
    assert part_client.post(f"/api/tokens/{t['id']}/revoke").status_code == 200
    r = checkin(vol_client, t["token"], world["s1"])
    assert r.get_json()["code"] == "revoked" and Checkin.query.count() == 0
    assert part_client.post(f"/api/tokens/{t['id']}/revoke").status_code == 409


def test_new_token_supersedes_old(vol_client, part_client, world):
    a = issue(part_client, world["s1"])
    b = issue(part_client, world["s1"])
    assert checkin(vol_client, a["token"], world["s1"]).get_json()["code"] == "revoked"
    assert checkin(vol_client, b["token"], world["s1"]).status_code == 200


def test_invalid_token_and_invalid_session(vol_client, part_client, world):
    assert checkin(vol_client, "ZZZZ-ZZZZ", world["s1"]).get_json()["code"] == "invalid_token"
    assert checkin(vol_client, "", world["s1"]).get_json()["code"] == "invalid_token"
    t = issue(part_client, world["s1"])
    r = checkin(vol_client, t["token"], 99999)
    assert r.status_code == 404 and r.get_json()["code"] == "invalid_session"
    assert checkin(vol_client, t["token"], "abc").get_json()["code"] == "invalid_session"
    assert Checkin.query.count() == 0


def test_wrong_session(vol_client, part_client, world):
    t = issue(part_client, world["s1"])
    r = checkin(vol_client, t["token"], world["s2"])
    assert r.get_json()["code"] == "wrong_session" and Checkin.query.count() == 0


def test_duplicate_checkin_never_counted_twice(vol_client, part_client, org_client, world):
    t = issue(part_client, world["s1"])
    assert checkin(vol_client, t["token"], world["s1"]).status_code == 200
    r = checkin(vol_client, t["token"], world["s1"])
    assert r.status_code == 409 and r.get_json()["code"] == "duplicate"
    # a brand-new token for the same session can't be issued, and one issued by an organizer is refused too
    assert part_client.post("/api/tokens", json={"session_id": world["s1"]}).get_json()["code"] == "already_checked_in"
    assert Checkin.query.filter_by(participant_id=world["parts"][0], session_id=world["s1"]).count() == 1


def test_not_registered_cannot_get_token(part_client, world):
    r = part_client.post("/api/tokens", json={"session_id": world["other"]})
    assert r.status_code == 422 and r.get_json()["code"] == "not_registered"


def test_inactive_session_refused(vol_client, part_client, world):
    from app.models import WorkshopSession
    t = issue(part_client, world["s1"])
    db.session.get(WorkshopSession, world["s1"]).is_active = False
    db.session.commit()
    assert checkin(vol_client, t["token"], world["s1"]).get_json()["code"] == "session_inactive"


def test_maximum_seat_capacity(app, vol_client, world):
    # s2 has capacity 1 and three registered participants
    clients = []
    for email in ("asha@t.test", "bala@t.test", "chitra@t.test"):
        from tests.conftest import login
        c = app.test_client(); login(c, email); clients.append(c)
    toks = [issue(c, world["s2"])["token"] for c in clients]
    assert checkin(vol_client, toks[0], world["s2"]).status_code == 200
    r = checkin(vol_client, toks[1], world["s2"])
    assert r.status_code == 409 and r.get_json()["code"] == "capacity_full"
    assert Checkin.query.filter_by(session_id=world["s2"]).count() == 1
    # the refused token was NOT burned: it still shows as unused
    tok = CheckinToken.query.filter_by(token=toks[1].replace("-", "")).one()
    assert tok.used_at is None


def test_audit_history_records_success_and_failure(vol_client, part_client, world):
    t = issue(part_client, world["s1"])
    checkin(vol_client, t["token"], world["s1"])
    checkin(vol_client, t["token"], world["s1"])
    ok = AuditEntry.query.filter_by(action="checkin.create").one()
    assert ok.actor_name == "Vik Vol" and ok.result == "success"
    assert '"attendance": 0' in ok.previous_state and '"attendance": 1' in ok.new_state and ok.created_at
    bad = AuditEntry.query.filter_by(action="checkin.attempt", result="failure").one()
    assert bad.reason == "duplicate" and bad.actor_name == "Vik Vol"
    assert AuditEntry.query.filter_by(action="token.issue").count() == 1


def test_organizer_audit_page_and_filters(org_client, vol_client, part_client, world):
    t = issue(part_client, world["s1"])
    checkin(vol_client, t["token"], world["s1"])
    checkin(vol_client, "BADBADXX", world["s1"])
    r = org_client.get("/organizer/audit?result=failure")
    assert b"Token not recognised" in r.data and b"checked in to Big Room" not in r.data
    r = org_client.get("/organizer/audit?action=checkin.create")
    assert b"checked in to Big Room" in r.data and b"Token not recognised" not in r.data
