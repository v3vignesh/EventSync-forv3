from flask import Blueprint, render_template, request, g

from app.models import Event
from app.services import stats
from app.utils import roles_required

bp = Blueprint("volunteer", __name__)
STAFF = roles_required("volunteer", "organizer")


@bp.route("/volunteer")
@roles_required("volunteer")
def dashboard():
    st = stats.dashboard_stats()
    mine = stats.recent_checkins(limit=8, volunteer_id=g.user.id)
    return render_template("volunteer/dashboard.html", stats=st, mine=mine)


@bp.route("/checkin")
@STAFF
def checkin():
    try:
        preselect = int(request.args.get("session"))
    except (TypeError, ValueError):
        preselect = None
    rows = [r for r in stats.session_rows() if r["is_active"]]
    return render_template("volunteer/checkin.html", sessions=rows, preselect=preselect)
