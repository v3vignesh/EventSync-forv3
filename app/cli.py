"""Flask CLI: `flask seed`, `flask init-db`."""
import random
from datetime import timedelta

import click

from app.extensions import db


def register(app):
    @app.cli.command("init-db")
    def init_db():
        """Create all tables (use `flask db upgrade` for migrations)."""
        db.create_all()
        click.echo("Database tables created.")

    @app.cli.command("seed")
    @click.option("--reset", is_flag=True, help="Drop all data first.")
    def seed(reset):
        """Load demo data."""
        from app.models import User
        if reset:
            db.drop_all()
        db.create_all()
        if User.query.first():
            click.echo("Database already has data. Use `flask seed --reset` to start over.")
            return
        run_seed()
        click.echo("Demo data loaded.\n"
                   "  Organizer : organizer@eventsync.test / EventSync@123\n"
                   "  Volunteer : volunteer@eventsync.test / EventSync@123\n"
                   "  Participant: asha@eventsync.test / EventSync@123")


def run_seed():
    from app.models import Event, Participant, WorkshopSession
    from app.services import tokens as tk
    from app.services.checkin import perform_checkin
    from app.services.registration import create_user, ensure_code, register_for_session
    from app.utils import utcnow

    rnd = random.Random(7)
    pw = "EventSync@123"
    org = create_user("Olivia Organizer", "organizer@eventsync.test", pw, "organizer")
    vol1 = create_user("Vikram Volunteer", "volunteer@eventsync.test", pw, "volunteer")
    vol2 = create_user("Vani Volunteer", "volunteer2@eventsync.test", pw, "volunteer")
    db.session.commit()
    now = utcnow().replace(second=0, microsecond=0)
    ev1 = Event(name="Future Skills Summit 2026", venue="Innovation Hall, Chennai",
                description="A full-day series of hands-on technology workshops.",
                starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=7), created_by=org.id)
    ev2 = Event(name="Design Systems Bootcamp", venue="Studio 4, Anna Salai",
                description="Interface design and prototyping intensives.",
                starts_at=now + timedelta(days=2), ends_at=now + timedelta(days=2, hours=6), created_by=org.id)
    db.session.add_all([ev1, ev2])
    db.session.flush()
    defs = [
        (ev1, "Intro to Machine Learning", "Dr. Meera Iyer", "Lab A", 0, 12),
        (ev1, "Cloud Native Workshop", "Arjun Rao", "Lab B", 1, 8),
        (ev1, "Cybersecurity Essentials", "Nisha Kapoor", "Hall 2", 2, 5),
        (ev2, "Prototyping in Figma", "Leena Thomas", "Studio 4", 0, 10),
        (ev2, "Accessible Interfaces", "Rohan Das", "Studio 4", 1, 6),
    ]
    sessions = []
    for ev, title, spk, room, off, cap in defs:
        s = WorkshopSession(event_id=ev.id, title=title, speaker=spk, room=room, capacity=cap,
                            starts_at=ev.starts_at + timedelta(hours=off * 2),
                            ends_at=ev.starts_at + timedelta(hours=off * 2 + 2), is_active=True)
        db.session.add(s)
        sessions.append(s)
    db.session.flush()

    names = ["Asha Raman", "Bala Krishnan", "Charan Teja", "Divya Menon", "Elan Selvam", "Farah Khan",
             "Gokul Nathan", "Harini Subbu", "Imran Sheikh", "Janani Priya", "Karthik Raja", "Lavanya Devi",
             "Mohan Kumar", "Nandhini S", "Omkar Patil", "Pooja Sharma", "Qadir Ali", "Revathi N",
             "Suresh Babu", "Tamilselvi M", "Uma Maheswari", "Vijay Anand", "Yamini R", "Zoya Fernandes"]
    parts = []
    for n in names:
        email = n.split()[0].lower() + "@eventsync.test"
        u = create_user(n, email, pw, "participant", organization=rnd.choice(
            ["Anna University", "SRM Institute", "VIT Chennai", "IIT Madras", "Loyola College"]))
        parts.append(u.participant)
    db.session.commit()
    for p in parts:
        for s in rnd.sample(sessions[:3], k=rnd.choice([1, 2, 2, 3])):
            register_for_session(p, s, org)
        if rnd.random() < 0.5:
            register_for_session(p, rnd.choice(sessions[3:]), org)
    db.session.commit()

    # a few real check-ins through the same code path the volunteers use
    done = 0
    for p in parts:
        for reg in list(p.registrations)[:1]:
            if reg.session.event_id != ev1.id or done >= 11:
                continue
            tok = tk.issue_token(p, reg.session, org)
            db.session.commit()
            res = perform_checkin(tok.token, reg.session_id, rnd.choice([vol1, vol2]))
            done += 1 if res.ok else 0
    # spread the attendance over the last hour so the live graph has a shape
    from app.models import Checkin
    for i, c in enumerate(Checkin.query.order_by(Checkin.id).all()):
        c.created_at = now - timedelta(minutes=55 - i * 4)
    # one revoked and one pending token for the demo
    p = parts[0]
    for reg in p.registrations:
        if not any(c.session_id == reg.session_id for c in p.checkins):
            t = tk.issue_token(p, reg.session, org)
            tk.revoke_token(t, org)
            break
    db.session.commit()
