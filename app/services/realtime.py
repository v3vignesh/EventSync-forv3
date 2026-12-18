"""Server-Sent Events. The stream watches a cheap database 'version' (latest audit id + check-in
count) so updates reach every connected browser - even across several server processes."""
import json
import time

from sqlalchemy import func

from app.extensions import db
from app.models import AuditEntry, Checkin
from app.utils import iso, utcnow


def current_version():
    a = db.session.query(func.coalesce(func.max(AuditEntry.id), 0)).scalar()
    c = db.session.query(func.count(Checkin.id)).scalar()
    return f"{a}.{c}"


def _msg(event, payload):
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


def event_stream(app, poll=1.0, heartbeat=10.0, max_loops=None):
    last, last_beat, loops = None, time.monotonic(), 0
    yield "retry: 3000\n\n"
    while max_loops is None or loops < max_loops:
        loops += 1
        with app.app_context():
            version = current_version()
        now = time.monotonic()
        if version != last:
            last = version
            last_beat = now
            yield _msg("update", {"version": version, "ts": iso(utcnow())})
        elif now - last_beat >= heartbeat:
            last_beat = now
            yield _msg("ping", {"version": version, "ts": iso(utcnow())})
        if max_loops is None or loops < max_loops:
            time.sleep(poll)
