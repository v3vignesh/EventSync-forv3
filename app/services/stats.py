"""All dashboard numbers are computed from real database rows."""
import json
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.orm import aliased

from app.extensions import db
from app.models import (AuditEntry, Checkin, Event, Participant, Registration, User, WorkshopSession)
from app.utils import iso, utcnow


def _sessions_query(event_id=None):
    q = WorkshopSession.query.join(Event)
    if event_id:
        q = q.filter(WorkshopSession.event_id == event_id)
    return q.order_by(WorkshopSession.starts_at, WorkshopSession.id)


def session_rows(event_id=None):
    reg = dict(db.session.query(Registration.session_id, func.count(Registration.id))
               .group_by(Registration.session_id).all())
    chk = dict(db.session.query(Checkin.session_id, func.count(Checkin.id))
               .group_by(Checkin.session_id).all())
    rows = []
    for s in _sessions_query(event_id).all():
        registered, checked = reg.get(s.id, 0), chk.get(s.id, 0)
        fill = round(checked / s.capacity * 100) if s.capacity else 0
        rows.append({
            "id": s.id, "title": s.title, "event_id": s.event_id, "event": s.event.name,
            "speaker": s.speaker, "room": s.room,
            "starts_at": s.starts_at.strftime("%d %b, %H:%M"),
            "capacity": s.capacity, "registered": registered, "checked_in": checked,
            "remaining": max(s.capacity - checked, 0),
            "attendance_pct": round(checked / registered * 100) if registered else 0,
            "fill_pct": fill, "is_active": s.is_active,
            "state": "full" if checked >= s.capacity else ("filling" if fill >= 80 else "open"),
        })
    return rows


def _checkin_base(event_id=None):
    q = db.session.query(Checkin)
    if event_id:
        q = q.join(WorkshopSession, Checkin.session_id == WorkshopSession.id).filter(
            WorkshopSession.event_id == event_id)
    return q


def recent_checkins(event_id=None, limit=10, volunteer_id=None):
    pu, vol = aliased(User), aliased(User)
    q = (db.session.query(Checkin, pu.name, WorkshopSession.title, vol.name)
         .join(Participant, Checkin.participant_id == Participant.id)
         .join(pu, Participant.user_id == pu.id)
         .join(WorkshopSession, Checkin.session_id == WorkshopSession.id)
         .outerjoin(vol, Checkin.checked_in_by_id == vol.id))
    if event_id:
        q = q.filter(WorkshopSession.event_id == event_id)
    if volunteer_id:
        q = q.filter(Checkin.checked_in_by_id == volunteer_id)
    rows = q.order_by(Checkin.created_at.desc(), Checkin.id.desc()).limit(limit).all()
    return [{"id": c.id, "participant": p, "session": s, "volunteer": v or "—", "at": iso(c.created_at)}
            for c, p, s, v in rows]


def timeline(limit=15):
    rows = AuditEntry.query.order_by(AuditEntry.id.desc()).limit(limit).all()
    return [{"id": a.id, "action": a.action, "actor": a.actor_name, "result": a.result,
             "detail": a.detail or a.reason or "", "at": iso(a.created_at)} for a in rows]


def series(event_id=None, buckets=12, minutes=5):
    now = utcnow()
    start = now - timedelta(minutes=buckets * minutes)
    times = [c.created_at for c in _checkin_base(event_id).filter(Checkin.created_at >= start).all()]
    counts = [0] * buckets
    for t in times:
        idx = min(buckets - 1, max(0, int((t - start).total_seconds() // (minutes * 60))))
        counts[idx] += 1
    return [{"t": iso(start + timedelta(minutes=minutes * (i + 1))), "v": counts[i]} for i in range(buckets)]


def dashboard_stats(event_id=None):
    rows = session_rows(event_id)
    reg_q = db.session.query(func.count(func.distinct(Registration.participant_id)))
    if event_id:
        reg_q = reg_q.join(WorkshopSession, Registration.session_id == WorkshopSession.id).filter(
            WorkshopSession.event_id == event_id)
    chk_q = db.session.query(func.count(func.distinct(Checkin.participant_id)))
    if event_id:
        chk_q = chk_q.join(WorkshopSession, Checkin.session_id == WorkshopSession.id).filter(
            WorkshopSession.event_id == event_id)
    total_regs = sum(r["registered"] for r in rows)
    total_checkins = sum(r["checked_in"] for r in rows)
    active = [r for r in rows if r["is_active"]]
    return {
        "registered_participants": reg_q.scalar() or 0,
        "checked_in_participants": chk_q.scalar() or 0,
        "total_registrations": total_regs,
        "total_checkins": total_checkins,
        "remaining_capacity": sum(r["remaining"] for r in active),
        "total_capacity": sum(r["capacity"] for r in active),
        "active_sessions": len(active),
        "attendance_pct": round(total_checkins / total_regs * 100, 1) if total_regs else 0,
        "sessions": rows,
        "recent": recent_checkins(event_id),
        "timeline": timeline(),
        "series": series(event_id),
        "server_time": iso(utcnow()),
    }


def analytics(event_id=None):
    base = dashboard_stats(event_id)
    vol = aliased(User)
    q = (db.session.query(vol.name, func.count(Checkin.id))
         .join(Checkin, Checkin.checked_in_by_id == vol.id))
    if event_id:
        q = q.join(WorkshopSession, Checkin.session_id == WorkshopSession.id).filter(
            WorkshopSession.event_id == event_id)
    by_volunteer = [{"name": n, "count": c} for n, c in q.group_by(vol.id, vol.name).order_by(func.count(Checkin.id).desc()).all()]
    fails = (db.session.query(AuditEntry.reason, func.count(AuditEntry.id))
             .filter(AuditEntry.action == "checkin.attempt", AuditEntry.result == "failure")
             .group_by(AuditEntry.reason).order_by(func.count(AuditEntry.id).desc()).all())
    return {
        "summary": {k: base[k] for k in ("registered_participants", "checked_in_participants",
                                         "total_registrations", "total_checkins", "attendance_pct",
                                         "remaining_capacity", "active_sessions")},
        "sessions": base["sessions"],
        "by_volunteer": by_volunteer,
        "failures": [{"reason": r or "unknown", "count": c} for r, c in fails],
        "hourly": series(event_id, buckets=12, minutes=60),
        "series": base["series"],
    }


def me_status(participant):
    now = utcnow()
    checks = {c.session_id: c for c in participant.checkins}
    out = []
    for reg in sorted(participant.registrations, key=lambda r: r.session.starts_at):
        s = reg.session
        tok = (CheckinTokenQ(participant.id, s.id, now))
        c = checks.get(s.id)
        out.append({
            "registration_id": reg.id, "session_id": s.id, "title": s.title, "event": s.event.name,
            "event_id": s.event_id, "room": s.room, "speaker": s.speaker,
            "starts_at": s.starts_at.strftime("%d %b %Y, %H:%M"), "is_active": s.is_active,
            "checked_in": c is not None, "checked_in_at": iso(c.created_at) if c else None,
            "token": ({"id": tok.id, "value": tok.display, "expires_at": iso(tok.expires_at)} if tok else None),
        })
    return {"sessions": out, "server_time": iso(now)}


def CheckinTokenQ(participant_id, session_id, now):
    from app.models import CheckinToken
    return (CheckinToken.query.filter_by(participant_id=participant_id, session_id=session_id,
                                         revoked_at=None, used_at=None)
            .filter(CheckinToken.expires_at > now).order_by(CheckinToken.id.desc()).first())
