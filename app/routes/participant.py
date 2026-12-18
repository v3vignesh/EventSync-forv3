from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.extensions import db
from app.models import Checkin, Registration, WorkshopSession
from app.services import stats
from app.services.registration import ServiceError, register_for_session, unregister
from app.utils import roles_required

bp = Blueprint("participant", __name__, url_prefix="/me")
PART = roles_required("participant")


@bp.route("/")
@PART
def dashboard():
    p = g.user.participant
    registered = {r.session_id for r in p.registrations}
    available = [r for r in stats.session_rows() if r["is_active"] and r["id"] not in registered]
    return render_template("participant/dashboard.html", me=stats.me_status(p), codes=p.codes,
                           available=available)


@bp.route("/register/<int:session_id>", methods=["POST"])
@PART
def register(session_id):
    s = db.get_or_404(WorkshopSession, session_id)
    try:
        register_for_session(g.user.participant, s, g.user)
        db.session.commit()
        flash(f"You're registered for {s.title}.", "success")
    except ServiceError as exc:
        db.session.rollback()
        flash(exc.message, "error")
    return redirect(url_for("participant.dashboard"))


@bp.route("/cancel/<int:registration_id>", methods=["POST"])
@PART
def cancel(registration_id):
    reg = db.session.get(Registration, registration_id)
    if reg is None or reg.participant_id != g.user.participant.id:
        flash("Registration not found.", "error")
    else:
        try:
            unregister(reg, g.user)
            db.session.commit()
            flash("Registration cancelled.", "success")
        except ServiceError as exc:
            db.session.rollback()
            flash(exc.message, "error")
    return redirect(url_for("participant.dashboard"))
