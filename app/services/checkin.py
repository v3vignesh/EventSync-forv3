"""Check-in validation + atomic recording.

Concurrency guarantees (each layer is independent):
1. a process-wide lock serialises check-in attempts in one server process;
2. the token is consumed with a conditional UPDATE (`used_at IS NULL`) - only one caller can win;
3. the attendance row is written with a single INSERT ... SELECT guarded by `count < capacity`;
4. UNIQUE(participant_id, session_id) makes a double count impossible even across processes.
"""
import threading
from dataclasses import dataclass, field

from sqlalchemy import func, insert, literal, select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.extensions import db
from app.models import Checkin, CheckinToken, Registration, WorkshopSession
from app.services import audit
from app.services.tokens import normalize_token
from app.utils import iso, utcnow

_lock = threading.Lock()

MESSAGES = {
    "invalid_token": "Token not recognised. Ask the participant to generate a new one.",
    "invalid_session": "That workshop session does not exist.",
    "revoked": "This token has been revoked.",
    "expired": "This token has expired. Ask the participant for a fresh one.",
    "wrong_session": "This token was issued for a different session.",
    "session_inactive": "This session is not active.",
    "not_registered": "Participant is not registered for this session.",
    "duplicate": "Already checked in - duplicate attendance was not counted.",
    "token_used": "This token has already been used.",
    "capacity_full": "Session is at full capacity - check-in refused.",
    "busy": "System busy, please retry.",
}
STATUS_CODES = {"invalid_session": 404, "duplicate": 409, "token_used": 409, "capacity_full": 409, "busy": 503}


@dataclass
class CheckinResult:
    ok: bool
    code: str
    message: str
    data: dict = field(default_factory=dict)

    @property
    def http_status(self):
        return 200 if self.ok else STATUS_CODES.get(self.code, 422)


def _fail(code, actor, session_id=None, participant_id=None, extra=None):
    db.session.rollback()
    msg = MESSAGES[code]
    audit.record("checkin.attempt", actor, "session", session_id, None,
                 {"participant_id": participant_id, **(extra or {})}, result="failure", reason=code, detail=msg)
    db.session.commit()
    return CheckinResult(False, code, msg, extra or {})


def perform_checkin(raw_token, session_id, actor, method="token"):
    try:
        with _lock:
            return _attempt(raw_token, session_id, actor, method)
    except OperationalError:
        db.session.rollback()
        return CheckinResult(False, "busy", MESSAGES["busy"])


def _attempt(raw_token, session_id, actor, method):
    now = utcnow()
    try:
        sid = int(session_id)
    except (TypeError, ValueError):
        return _fail("invalid_session", actor)
    ws = db.session.get(WorkshopSession, sid)
    if ws is None:
        return _fail("invalid_session", actor, sid)

    value = normalize_token(raw_token)
    token = CheckinToken.query.filter_by(token=value).first() if value else None
    if token is None:
        return _fail("invalid_token", actor, sid)
    pid, tid = token.participant_id, token.id
    pname = token.participant.user.name
    info = {"participant": pname, "session": ws.title}

    if token.revoked_at is not None:
        return _fail("revoked", actor, sid, pid, info)
    if token.used_at is None and token.expires_at <= now:
        return _fail("expired", actor, sid, pid, info)
    if token.session_id != ws.id:
        return _fail("wrong_session", actor, sid, pid, info)
    if not ws.is_active:
        return _fail("session_inactive", actor, sid, pid, info)
    if not Registration.query.filter_by(participant_id=pid, session_id=sid).first():
        return _fail("not_registered", actor, sid, pid, info)
    if Checkin.query.filter_by(participant_id=pid, session_id=sid).first():
        return _fail("duplicate", actor, sid, pid, info)
    if token.used_at is not None:
        return _fail("token_used", actor, sid, pid, info)

    before = db.session.query(func.count(Checkin.id)).filter(Checkin.session_id == sid).scalar()

    # (2) consume the token atomically
    consumed = db.session.execute(
        update(CheckinToken)
        .where(CheckinToken.id == tid, CheckinToken.used_at.is_(None), CheckinToken.revoked_at.is_(None))
        .values(used_at=now)
    ).rowcount
    if consumed != 1:
        return _fail("token_used", actor, sid, pid, info)

    # (3) capacity-guarded insert
    count_sub = select(func.count(Checkin.id)).where(Checkin.session_id == sid).scalar_subquery()
    stmt = insert(Checkin).from_select(
        ["participant_id", "session_id", "token_id", "checked_in_by_id", "method", "created_at"],
        select(literal(pid), literal(sid), literal(tid), literal(actor.id), literal(method), literal(now))
        .where(count_sub < ws.capacity),
    )
    try:
        inserted = db.session.execute(stmt).rowcount
    except IntegrityError:  # (4) unique constraint
        return _fail("duplicate", actor, sid, pid, info)
    if inserted != 1:
        return _fail("capacity_full", actor, sid, pid, info)

    after = before + 1
    audit.record("checkin.create", actor, "session", sid,
                 {"checked_in": False, "attendance": before},
                 {"checked_in": True, "attendance": after, "participant_id": pid, "token_id": tid},
                 detail=f"{pname} checked in to {ws.title}")
    db.session.commit()
    return CheckinResult(True, "ok", f"{pname} checked in to {ws.title}.", {
        "participant": pname, "session": ws.title, "session_id": sid,
        "attendance": after, "capacity": ws.capacity, "remaining": max(ws.capacity - after, 0),
        "at": iso(now),
    })
