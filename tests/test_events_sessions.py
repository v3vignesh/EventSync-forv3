from app.models import AuditEntry, Event, WorkshopSession

DT = {"starts_at": "2030-01-01T09:00", "ends_at": "2030-01-01T17:00"}


def test_event_create_edit_delete_with_audit(org_client):
    r = org_client.post("/organizer/events", data={"name": "Autumn Expo", "venue": "Hall", **DT})
    assert r.status_code == 302
    ev = Event.query.filter_by(name="Autumn Expo").one()
    r = org_client.post(f"/organizer/events/{ev.id}/edit", data={"name": "Autumn Expo 2", "venue": "Hall B", **DT})
    assert r.status_code == 302 and Event.query.get(ev.id).venue == "Hall B"
    assert org_client.post(f"/organizer/events/{ev.id}/delete").status_code == 302
    assert Event.query.get(ev.id) is None
    acts = [a.action for a in AuditEntry.query.all()]
    assert {"event.create", "event.update", "event.delete"} <= set(acts)
    upd = AuditEntry.query.filter_by(action="event.update").one()
    assert "Autumn Expo" in upd.previous_state and "Autumn Expo 2" in upd.new_state


def test_event_validation(org_client):
    bad = org_client.post("/organizer/events", data={"name": "ab", **DT}, follow_redirects=True)
    assert b"3-120 characters" in bad.data
    bad = org_client.post("/organizer/events", data={"name": "Good name", "starts_at": DT["ends_at"], "ends_at": DT["starts_at"]},
                          follow_redirects=True)
    assert b"end after it starts" in bad.data
    assert Event.query.filter(Event.name.in_(["ab", "Good name"])).count() == 0


def test_session_create_with_capacity_and_validation(org_client, world):
    r = org_client.post("/organizer/sessions", data={"event_id": world["ev"], "title": "Rust 101", "capacity": 25,
                                                     "is_active": "on", **DT})
    assert r.status_code == 302
    s = WorkshopSession.query.filter_by(title="Rust 101").one()
    assert s.capacity == 25 and s.is_active
    for cap in ("0", "-3", "abc", "100000"):
        org_client.post("/organizer/sessions", data={"event_id": world["ev"], "title": "Bad cap", "capacity": cap, **DT})
    assert WorkshopSession.query.filter_by(title="Bad cap").count() == 0


def test_capacity_cannot_drop_below_attendance(org_client, vol_client, part_client, world):
    from tests.conftest import issue
    t = issue(part_client, world["s1"])
    assert vol_client.post("/api/checkin", json={"token": t["token"], "session_id": world["s1"]}).status_code == 200
    r = org_client.post(f"/organizer/sessions/{world['s1']}/edit", data={
        "event_id": world["ev"], "title": "Big Room", "capacity": 0, "is_active": "on", **DT})
    assert r.status_code == 400
    r = org_client.post(f"/organizer/sessions/{world['s1']}/edit", data={
        "event_id": world["ev"], "title": "Big Room", "capacity": 40, "is_active": "on", **DT})
    assert r.status_code == 302 and WorkshopSession.query.get(world["s1"]).capacity == 40


def test_participant_registration_and_codes(part_client, org_client, world):
    from app.models import ParticipantCode
    # asha already registered in s1/s2 via fixture; register for the third session herself
    r = part_client.post(f"/me/register/{world['other']}")
    assert r.status_code == 302
    r = part_client.post(f"/me/register/{world['other']}", follow_redirects=True)
    assert b"Already registered" in r.data
    codes = ParticipantCode.query.filter_by(participant_id=world["parts"][0]).all()
    assert len(codes) == 1 and codes[0].code.startswith("ES")
    old = codes[0].code
    org_client.post(f"/organizer/participants/{world['parts'][0]}/code", data={"event_id": world["ev"], "regenerate": "1"})
    assert ParticipantCode.query.filter_by(participant_id=world["parts"][0]).one().code != old


def test_participant_search_filters(org_client, world):
    assert b"Asha Rao" in org_client.get("/organizer/participants?q=asha").data
    assert b"Bala Kumar" not in org_client.get("/organizer/participants?q=asha").data
    assert b"Chitra" in org_client.get(f"/organizer/participants?session_id={world['s1']}&status=pending").data


def test_csv_export_is_safe_and_audited(org_client, vol_client, part_client, world):
    from tests.conftest import issue
    t = issue(part_client, world["s1"])
    vol_client.post("/api/checkin", json={"token": t["token"], "session_id": world["s1"]})
    r = org_client.get("/organizer/export/attendance.csv")
    assert r.status_code == 200 and r.mimetype == "text/csv"
    assert b"Asha Rao" in r.data and b"Big Room" in r.data
    assert AuditEntry.query.filter_by(action="export.attendance").count() == 1
