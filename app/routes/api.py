"""JSON + streaming endpoints used by the live UI."""
from flask import Blueprint, Response, current_app, g, jsonify, request

from app.extensions import db
from app.models import CheckinToken, Participant, ParticipantCode, Registration, User, WorkshopSession
from app.services import realtime, stats, tokens
from app.services.checkin import perform_checkin
from app.services.registration import ServiceError
from app.utils import iso, roles_required, utcnow

bp = Blueprint("api", __name__, url_prefix="/api")
STAFF = ("organizer", "volunteer")


def _event_id():
    try:
        return int(request.args.get("event_id")) or None
    except (TypeError, ValueError):
        return None


@bp.route("/stats")
@roles_required(*STAFF)
def get_stats():
    return jsonify(ok=True, **stats.dashboard_stats(_event_id()))


@bp.route("/analytics")
@roles_required("organizer")
def get_analytics():
    return jsonify(ok=True, **stats.analytics(_event_id()))


@bp.route("/stream")
@roles_required()
def stream():
    app = current_app._get_current_object()
    gen = realtime.event_stream(app, app.config["STREAM_POLL_SECONDS"], app.config["STREAM_HEARTBEAT_SECONDS"])
    return Response(gen, mimetype="text/event-stream",
                    headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@bp.route("/checkin", methods=["POST"])
@roles_required(*STAFF)
def checkin():
    data = request.get_json(silent=True) or request.form
    result = perform_checkin(data.get("token"), data.get("session_id"), g.user)
    body = {"ok": result.ok, "code": result.code, "message": result.message, **result.data}
    return jsonify(body), result.http_status


@bp.route("/participants/search")
@roles_required(*STAFF)
def search_participants():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify(ok=True, results=[])
    like = f"%{q}%"
    rows = (db.session.query(Participant, User)
            .join(User, Participant.user_id == User.id)
            .outerjoin(ParticipantCode, ParticipantCode.participant_id == Participant.id)
            .filter(db.or_(User.name.ilike(like), User.email.ilike(like), ParticipantCode.code.ilike(like)))
            .distinct().limit(8).all())
    out = []
    for p, u in rows:
        out.append({"id": p.id, "name": u.name, "email": u.email,
                    "codes": [c.code for c in p.codes],
                    "sessions": [{"id": r.session_id, "title": r.session.title,
                                  "checked_in": any(c.session_id == r.session_id for c in p.checkins)}
                                 for r in p.registrations]})
    return jsonify(ok=True, results=out)


@bp.route("/tokens", methods=["POST"])
@roles_required("participant", "organizer")
def issue():
    data = request.get_json(silent=True) or request.form
    try:
        sid = int(data.get("session_id"))
    except (TypeError, ValueError):
        return jsonify(ok=False, code="invalid_session", message="Choose a valid session."), 422
    session_obj = db.session.get(WorkshopSession, sid)
    if session_obj is None:
        return jsonify(ok=False, code="invalid_session", message="That session does not exist."), 404
    if g.user.role == "participant":
        participant = g.user.participant
    else:
        participant = db.session.get(Participant, int(data.get("participant_id") or 0))
        if participant is None:
            return jsonify(ok=False, code="invalid_participant", message="Participant not found."), 404
    try:
        tok = tokens.issue_token(participant, session_obj, g.user)
        db.session.commit()
    except ServiceError as exc:
        db.session.rollback()
        return jsonify(ok=False, code=exc.code, message=exc.message), 422
    return jsonify(ok=True, id=tok.id, token=tok.display, expires_at=iso(tok.expires_at),
                   ttl=current_app.config["TOKEN_TTL_SECONDS"], session_id=sid,
                   message="Check-in token issued.")


@bp.route("/tokens/<int:token_id>/revoke", methods=["POST"])
@roles_required("participant", "organizer")
def revoke(token_id):
    tok = db.session.get(CheckinToken, token_id)
    if tok is None or (g.user.role == "participant" and tok.participant_id != g.user.participant.id):
        return jsonify(ok=False, code="not_found", message="Token not found."), 404
    try:
        tokens.revoke_token(tok, g.user)
        db.session.commit()
    except ServiceError as exc:
        db.session.rollback()
        return jsonify(ok=False, code=exc.code, message=exc.message), 409
    return jsonify(ok=True, message="Token revoked.")


@bp.route("/me/status")
@roles_required("participant")
def me_status():
    return jsonify(ok=True, **stats.me_status(g.user.participant))
