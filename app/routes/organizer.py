import csv
import io
import json

from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func

from app.extensions import db
from app.models import (AuditEntry, Checkin, CheckinToken, Event, Participant, ParticipantCode, Registration,
                        User, WorkshopSession)
from app.services import audit, stats, tokens
from app.services.registration import ServiceError, create_user, ensure_code, register_for_session, unregister
from app.utils import EMAIL_RE, parse_local_dt, roles_required, utcnow, validate_password

bp = Blueprint("organizer", __name__, url_prefix="/organizer")
ORG = roles_required("organizer")


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _page(query, per_page):
    page = max(_int(request.args.get("page"), 1), 1)
    total = query.count()
    items = query.limit(per_page).offset((page - 1) * per_page).all()
    return items, {"page": page, "pages": max((total + per_page - 1) // per_page, 1), "total": total}


def _events():
    return Event.query.order_by(Event.starts_at.desc()).all()


def _csv_safe(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _csv_response(name, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([_csv_safe(c) for c in r])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.route("/")
@ORG
def dashboard():
    return render_template("organizer/dashboard.html", events=_events(), stats=stats.dashboard_stats())


# ---------------------------------------------------------------- events
def _read_event_form():
    f = request.form
    name = (f.get("name") or "").strip()
    starts, ends = parse_local_dt(f.get("starts_at")), parse_local_dt(f.get("ends_at"))
    err = None
    if len(name) < 3 or len(name) > 120:
        err = "Event name must be 3-120 characters."
    elif not starts or not ends:
        err = "Please provide valid start and end date/times."
    elif ends <= starts:
        err = "The event must end after it starts."
    data = {"name": name, "description": (f.get("description") or "").strip()[:2000],
            "venue": (f.get("venue") or "").strip()[:160], "starts_at": starts, "ends_at": ends}
    return data, err


@bp.route("/events", methods=["GET", "POST"])
@ORG
def events():
    if request.method == "POST":
        data, err = _read_event_form()
        if err:
            flash(err, "error")
        else:
            ev = Event(**data, created_by=g.user.id)
            db.session.add(ev)
            db.session.flush()
            audit.record("event.create", g.user, "event", ev.id, None, {"name": ev.name})
            db.session.commit()
            flash(f"Event “{ev.name}” created.", "success")
        return redirect(url_for("organizer.events"))
    counts = dict(db.session.query(WorkshopSession.event_id, func.count(WorkshopSession.id))
                  .group_by(WorkshopSession.event_id).all())
    return render_template("organizer/events.html", events=_events(), counts=counts)


@bp.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
@ORG
def event_edit(event_id):
    ev = db.get_or_404(Event, event_id)
    if request.method == "POST":
        data, err = _read_event_form()
        if err:
            flash(err, "error")
            return render_template("organizer/event_edit.html", ev=ev), 400
        prev = {"name": ev.name, "venue": ev.venue, "starts_at": ev.starts_at, "ends_at": ev.ends_at}
        for k, v in data.items():
            setattr(ev, k, v)
        audit.record("event.update", g.user, "event", ev.id, prev,
                     {"name": ev.name, "venue": ev.venue, "starts_at": ev.starts_at, "ends_at": ev.ends_at})
        db.session.commit()
        flash("Event updated.", "success")
        return redirect(url_for("organizer.events"))
    return render_template("organizer/event_edit.html", ev=ev)


@bp.route("/events/<int:event_id>/delete", methods=["POST"])
@ORG
def event_delete(event_id):
    ev = db.get_or_404(Event, event_id)
    audit.record("event.delete", g.user, "event", ev.id, {"name": ev.name, "sessions": len(ev.sessions)}, None)
    db.session.delete(ev)
    db.session.commit()
    flash("Event deleted.", "success")
    return redirect(url_for("organizer.events"))


# -------------------------------------------------------------- sessions
def _read_session_form(existing=None):
    f = request.form
    title = (f.get("title") or "").strip()
    event = db.session.get(Event, _int(f.get("event_id"), 0))
    starts, ends = parse_local_dt(f.get("starts_at")), parse_local_dt(f.get("ends_at"))
    cap = _int(f.get("capacity"))
    err = None
    if event is None:
        err = "Choose an event for this session."
    elif len(title) < 3 or len(title) > 140:
        err = "Session title must be 3-140 characters."
    elif not starts or not ends or ends <= starts:
        err = "Provide a valid start and a later end time."
    elif cap is None or cap < 1 or cap > 10000:
        err = "Capacity must be a number between 1 and 10,000."
    elif existing is not None:
        attended = Checkin.query.filter_by(session_id=existing.id).count()
        if cap < attended:
            err = f"Capacity cannot be lower than the {attended} participants already checked in."
    data = {"event_id": event.id if event else None, "title": title,
            "speaker": (f.get("speaker") or "").strip()[:120], "room": (f.get("room") or "").strip()[:80],
            "starts_at": starts, "ends_at": ends, "capacity": cap, "is_active": f.get("is_active") == "on"}
    return data, err


@bp.route("/sessions", methods=["GET", "POST"])
@ORG
def sessions():
    if request.method == "POST":
        data, err = _read_session_form()
        if err:
            flash(err, "error")
        else:
            s = WorkshopSession(**data)
            db.session.add(s)
            db.session.flush()
            audit.record("session.create", g.user, "session", s.id, None,
                         {"title": s.title, "capacity": s.capacity})
            db.session.commit()
            flash(f"Session “{s.title}” created.", "success")
        return redirect(url_for("organizer.sessions"))
    event_id = _int(request.args.get("event_id"))
    return render_template("organizer/sessions.html", events=_events(), rows=stats.session_rows(event_id),
                           event_id=event_id)


@bp.route("/sessions/<int:session_id>/edit", methods=["GET", "POST"])
@ORG
def session_edit(session_id):
    s = db.get_or_404(WorkshopSession, session_id)
    if request.method == "POST":
        data, err = _read_session_form(s)
        if err:
            flash(err, "error")
            return render_template("organizer/session_edit.html", s=s, events=_events()), 400
        prev = {"title": s.title, "capacity": s.capacity, "is_active": s.is_active}
        for k, v in data.items():
            setattr(s, k, v)
        audit.record("session.update", g.user, "session", s.id, prev,
                     {"title": s.title, "capacity": s.capacity, "is_active": s.is_active})
        db.session.commit()
        flash("Session updated.", "success")
        return redirect(url_for("organizer.sessions"))
    return render_template("organizer/session_edit.html", s=s, events=_events())


@bp.route("/sessions/<int:session_id>/delete", methods=["POST"])
@ORG
def session_delete(session_id):
    s = db.get_or_404(WorkshopSession, session_id)
    audit.record("session.delete", g.user, "session", s.id, {"title": s.title, "capacity": s.capacity}, None)
    db.session.delete(s)
    db.session.commit()
    flash("Session deleted.", "success")
    return redirect(url_for("organizer.sessions"))


# ----------------------------------------------------------- participants
@bp.route("/participants")
@ORG
def participants():
    q = (request.args.get("q") or "").strip()
    event_id, session_id = _int(request.args.get("event_id")), _int(request.args.get("session_id"))
    status = request.args.get("status") or ""
    query = db.session.query(Participant).join(User, Participant.user_id == User.id)
    if q:
        like = f"%{q}%"
        code_ids = db.session.query(ParticipantCode.participant_id).filter(ParticipantCode.code.ilike(like))
        query = query.filter(db.or_(User.name.ilike(like), User.email.ilike(like),
                                    Participant.organization.ilike(like), Participant.id.in_(code_ids)))
    if event_id:
        ids = (db.session.query(Registration.participant_id).join(WorkshopSession)
               .filter(WorkshopSession.event_id == event_id))
        query = query.filter(Participant.id.in_(ids))
    if session_id:
        reg_ids = db.session.query(Registration.participant_id).filter(Registration.session_id == session_id)
        chk_ids = db.session.query(Checkin.participant_id).filter(Checkin.session_id == session_id)
        query = query.filter(Participant.id.in_(reg_ids))
        if status == "checked_in":
            query = query.filter(Participant.id.in_(chk_ids))
        elif status == "pending":
            query = query.filter(~Participant.id.in_(chk_ids))
    elif status == "checked_in":
        query = query.filter(Participant.id.in_(db.session.query(Checkin.participant_id)))
    elif status == "pending":
        query = query.filter(Participant.id.in_(db.session.query(Registration.participant_id)),
                             ~Participant.id.in_(db.session.query(Checkin.participant_id)))
    items, pager = _page(query.order_by(User.name), 15)
    token_rows = (CheckinToken.query.order_by(CheckinToken.id.desc()).limit(15).all())
    team = User.query.filter(User.role != "participant").order_by(User.role, User.name).all()
    return render_template("organizer/participants.html", items=items, pager=pager, events=_events(),
                           all_sessions=WorkshopSession.query.order_by(WorkshopSession.title).all(),
                           q=q, event_id=event_id, session_id=session_id, status=status,
                           token_rows=token_rows, team=team, now=utcnow())


@bp.route("/participants/<int:pid>/register", methods=["POST"])
@ORG
def participant_register(pid):
    p = db.get_or_404(Participant, pid)
    s = db.session.get(WorkshopSession, _int(request.form.get("session_id"), 0))
    if s is None:
        flash("Choose a session.", "error")
    else:
        try:
            register_for_session(p, s, g.user)
            db.session.commit()
            flash(f"{p.user.name} registered for {s.title}.", "success")
        except ServiceError as exc:
            db.session.rollback()
            flash(exc.message, "error")
    return redirect(request.referrer or url_for("organizer.participants"))


@bp.route("/registrations/<int:rid>/delete", methods=["POST"])
@ORG
def registration_delete(rid):
    reg = db.get_or_404(Registration, rid)
    try:
        unregister(reg, g.user)
        db.session.commit()
        flash("Registration cancelled.", "success")
    except ServiceError as exc:
        db.session.rollback()
        flash(exc.message, "error")
    return redirect(request.referrer or url_for("organizer.participants"))


@bp.route("/participants/<int:pid>/code", methods=["POST"])
@ORG
def participant_code(pid):
    p = db.get_or_404(Participant, pid)
    ev = db.session.get(Event, _int(request.form.get("event_id"), 0))
    if ev is None:
        flash("Choose an event.", "error")
    else:
        regen = request.form.get("regenerate") == "1"
        pc = ensure_code(p, ev, g.user, regenerate=regen)
        db.session.commit()
        flash(f"Participant code for {p.user.name}: {pc.code}", "success")
    return redirect(request.referrer or url_for("organizer.participants"))


@bp.route("/participants/<int:pid>/token", methods=["POST"])
@ORG
def participant_token(pid):
    p = db.get_or_404(Participant, pid)
    s = db.session.get(WorkshopSession, _int(request.form.get("session_id"), 0))
    if s is None:
        flash("Choose a session.", "error")
    else:
        try:
            tok = tokens.issue_token(p, s, g.user)
            db.session.commit()
            flash(f"Token for {p.user.name}: {tok.display} (valid {int((tok.expires_at - tok.created_at).total_seconds() // 60)} min)", "success")
        except ServiceError as exc:
            db.session.rollback()
            flash(exc.message, "error")
    return redirect(request.referrer or url_for("organizer.participants"))


@bp.route("/tokens/<int:tid>/revoke", methods=["POST"])
@ORG
def token_revoke(tid):
    tok = db.get_or_404(CheckinToken, tid)
    try:
        tokens.revoke_token(tok, g.user)
        db.session.commit()
        flash("Token revoked.", "success")
    except ServiceError as exc:
        db.session.rollback()
        flash(exc.message, "error")
    return redirect(request.referrer or url_for("organizer.participants"))


@bp.route("/team/create", methods=["POST"])
@ORG
def team_create():
    f = request.form
    name, email, pw = (f.get("name") or "").strip(), (f.get("email") or "").strip(), f.get("password") or ""
    role = f.get("role")
    err = None
    if role not in ("volunteer", "organizer"):
        err = "Choose a valid role."
    elif len(name) < 2:
        err = "Enter the team member's name."
    elif not EMAIL_RE.match(email):
        err = "Enter a valid email."
    elif validate_password(pw):
        err = validate_password(pw)
    if not err:
        try:
            create_user(name, email, pw, role, actor=g.user)
            db.session.commit()
            flash(f"{role.title()} account created for {name}.", "success")
        except ServiceError as exc:
            db.session.rollback()
            err = exc.message
    if err:
        flash(err, "error")
    return redirect(url_for("organizer.participants") + "#team")


@bp.route("/users/<int:uid>/toggle", methods=["POST"])
@ORG
def user_toggle(uid):
    u = db.get_or_404(User, uid)
    if u.id == g.user.id:
        flash("You cannot deactivate your own account.", "error")
    else:
        prev = u.is_active
        u.is_active = not u.is_active
        audit.record("user.toggle_active", g.user, "user", u.id, {"is_active": prev}, {"is_active": u.is_active})
        db.session.commit()
        flash(f"{u.name} is now {'active' if u.is_active else 'deactivated'}.", "success")
    return redirect(url_for("organizer.participants") + "#team")


# --------------------------------------------------------------- analytics / audit / export
@bp.route("/analytics")
@ORG
def analytics():
    return render_template("organizer/analytics.html", events=_events(), event_id=_int(request.args.get("event_id")))


def _audit_query():
    q = AuditEntry.query
    action = (request.args.get("action") or "").strip()
    result = request.args.get("result") or ""
    text = (request.args.get("q") or "").strip()
    if action:
        q = q.filter(AuditEntry.action == action)
    if result in ("success", "failure"):
        q = q.filter(AuditEntry.result == result)
    if text:
        like = f"%{text}%"
        q = q.filter(db.or_(AuditEntry.actor_name.ilike(like), AuditEntry.detail.ilike(like),
                            AuditEntry.reason.ilike(like)))
    return q.order_by(AuditEntry.id.desc()), action, result, text


@bp.route("/audit")
@ORG
def audit_log():
    q, action, result, text = _audit_query()
    items, pager = _page(q, 25)
    actions = [a for (a,) in db.session.query(AuditEntry.action).distinct().order_by(AuditEntry.action).all()]
    return render_template("organizer/audit.html", items=items, pager=pager, actions=actions,
                           action=action, result=result, q=text, json=json)


@bp.route("/export/attendance.csv")
@ORG
def export_attendance():
    event_id, session_id = _int(request.args.get("event_id")), _int(request.args.get("session_id"))
    q = (db.session.query(Checkin, User, WorkshopSession, Event)
         .join(Participant, Checkin.participant_id == Participant.id)
         .join(User, Participant.user_id == User.id)
         .join(WorkshopSession, Checkin.session_id == WorkshopSession.id)
         .join(Event, WorkshopSession.event_id == Event.id))
    if event_id:
        q = q.filter(Event.id == event_id)
    if session_id:
        q = q.filter(WorkshopSession.id == session_id)
    rows = []
    for c, u, s, e in q.order_by(Checkin.created_at).all():
        by = db.session.get(User, c.checked_in_by_id).name if c.checked_in_by_id else ""
        rows.append([e.name, s.title, u.name, u.email, c.participant.organization or "",
                     c.created_at.strftime("%Y-%m-%d %H:%M:%S") + " UTC", by, c.method])
    audit.record("export.attendance", g.user, "export", None, None, {"rows": len(rows)})
    db.session.commit()
    return _csv_response("attendance.csv", ["Event", "Session", "Participant", "Email", "Organisation",
                                            "Checked in at", "Checked in by", "Method"], rows)


@bp.route("/export/audit.csv")
@ORG
def export_audit():
    q, *_ = _audit_query()
    rows = [[a.id, a.created_at.strftime("%Y-%m-%d %H:%M:%S") + " UTC", a.actor_name, a.action, a.entity_type,
             a.entity_id, a.previous_state, a.new_state, a.result, a.reason, a.detail] for a in q.limit(5000)]
    return _csv_response("audit.csv", ["ID", "Time", "Actor", "Action", "Entity", "Entity ID", "Previous state",
                                       "New state", "Result", "Reason", "Detail"], rows)
