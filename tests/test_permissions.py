import pytest

ORG_PAGES = ["/organizer/", "/organizer/events", "/organizer/sessions", "/organizer/participants",
             "/organizer/analytics", "/organizer/audit", "/organizer/export/attendance.csv", "/organizer/export/audit.csv"]


@pytest.mark.parametrize("url", ORG_PAGES + ["/checkin", "/me/", "/volunteer", "/profile"])
def test_anonymous_redirected_to_login(app, url):
    r = app.test_client().get(url)
    assert r.status_code == 302 and "/login" in r.headers["Location"]


@pytest.mark.parametrize("url", ["/api/stats", "/api/analytics", "/api/me/status", "/api/stream"])
def test_anonymous_api_is_401(app, url):
    r = app.test_client().get(url)
    assert r.status_code == 401 and r.get_json()["code"] == "unauthenticated"


@pytest.mark.parametrize("url", ORG_PAGES)
def test_volunteer_and_participant_blocked_from_organizer_pages(vol_client, part_client, url):
    assert vol_client.get(url).status_code == 403
    assert part_client.get(url).status_code == 403


def test_participant_blocked_from_staff_pages_and_api(part_client):
    for url in ("/checkin", "/volunteer", "/api/stats", "/api/analytics", "/api/participants/search?q=ab"):
        assert part_client.get(url).status_code == 403
    assert part_client.post("/api/checkin", json={"token": "X", "session_id": 1}).status_code == 403


def test_volunteer_blocked_from_organizer_mutations(vol_client, world):
    assert vol_client.post("/organizer/events", data={"name": "Hack"}).status_code == 403
    assert vol_client.post(f"/organizer/sessions/{world['s1']}/delete").status_code == 403
    assert vol_client.post("/organizer/team/create", data={"name": "x"}).status_code == 403
    assert vol_client.get("/api/analytics").status_code == 403
    assert vol_client.post("/api/tokens", json={"session_id": world["s1"]}).status_code == 403


def test_organizer_blocked_from_participant_pages(org_client):
    assert org_client.get("/me/").status_code == 403
    assert org_client.get("/api/me/status").status_code == 403
    assert org_client.get("/volunteer").status_code == 403


def test_participant_cannot_revoke_someone_elses_token(app, world, part_client, org_client):
    r = org_client.post("/api/tokens", json={"session_id": world["s1"], "participant_id": world["parts"][1]})
    tid = r.get_json()["id"]
    assert part_client.post(f"/api/tokens/{tid}/revoke").status_code == 404


def test_security_headers(org_client):
    r = org_client.get("/organizer/")
    assert r.headers["X-Frame-Options"] == "DENY" and "default-src 'self'" in r.headers["Content-Security-Policy"]
