from app.extensions import db
from app.models import AuditEntry, User
from tests.conftest import PW, login


def test_registration_creates_participant_and_logs_in(app):
    c = app.test_client()
    r = c.post("/register", data={"name": "New Person", "email": "New@Test.com", "password": "Passw0rd!x",
                                  "confirm": "Passw0rd!x", "organization": "VIT"})
    assert r.status_code == 302 and "/me" in r.headers["Location"]
    u = User.query.filter_by(email="new@test.com").one()
    assert u.role == "participant" and u.participant.organization == "VIT"
    assert u.password_hash != "Passw0rd!x" and u.check_password("Passw0rd!x")
    assert c.get("/me/").status_code == 200


def test_registration_validation(app):
    c = app.test_client()
    base = {"name": "A B", "email": "a@b.co", "password": "Passw0rd!x", "confirm": "Passw0rd!x"}
    assert c.post("/register", data={**base, "password": "short", "confirm": "short"}).status_code == 400
    assert c.post("/register", data={**base, "confirm": "different1"}).status_code == 400
    assert c.post("/register", data={**base, "email": "nope"}).status_code == 400
    assert c.post("/register", data=base).status_code == 302
    c2 = app.test_client()
    assert c2.post("/register", data=base).status_code == 400  # duplicate email


def test_cannot_self_register_as_staff(app):
    c = app.test_client()
    c.post("/register", data={"name": "Sneaky", "email": "s@s.co", "password": "Passw0rd!x",
                              "confirm": "Passw0rd!x", "role": "organizer"})
    assert User.query.filter_by(email="s@s.co").one().role == "participant"


def test_login_logout_and_audit(app, world):
    c = app.test_client()
    assert login(c, "org@t.test", "wrong").status_code == 401
    assert login(c, "org@t.test").status_code == 302
    assert c.get("/organizer/").status_code == 200
    assert c.post("/logout").status_code == 302
    assert c.get("/organizer/").status_code == 302  # back to login
    actions = [(a.action, a.result) for a in AuditEntry.query.all()]
    assert ("auth.login", "failure") in actions and ("auth.login", "success") in actions and ("auth.logout", "success") in actions


def test_login_throttle(app, world):
    c = app.test_client()
    for _ in range(5):
        login(c, "org@t.test", "bad")
    assert login(c, "org@t.test", PW).status_code == 429


def test_open_redirect_blocked(app, world):
    c = app.test_client()
    r = c.post("/login?next=//evil.com", data={"email": "org@t.test", "password": PW})
    assert "evil.com" not in r.headers["Location"]


def test_inactive_user_cannot_login(app, world):
    u = db.session.get(User, world["v2"])
    u.is_active = False
    db.session.commit()
    assert login(app.test_client(), "v2@t.test").status_code == 401


def test_csrf_enforced_when_enabled(tmp_path):
    from app import create_app
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": True,
                      "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'c.db').as_posix()}"})
    with app.app_context():
        db.create_all()
    r = app.test_client().post("/login", data={"email": "a@b.c", "password": "x"})
    assert r.status_code == 400
