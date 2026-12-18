"""Small shared helpers: time, validation and role-based access decorators."""
import re
from datetime import datetime, timezone
from functools import wraps

from flask import abort, g, jsonify, redirect, request, url_for

ROLE_HOME = {
    "organizer": "organizer.dashboard",
    "volunteer": "volunteer.dashboard",
    "participant": "participant.dashboard",
}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utcnow():
    """Naive UTC 'now' (SQLite stores naive datetimes)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt):
    return dt.replace(microsecond=0).isoformat() + "Z" if dt else None


def wants_json():
    return request.path.startswith("/api/")


def parse_local_dt(value):
    """Parse an <input type=datetime-local> value."""
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    return None


def safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


def validate_password(pw):
    if len(pw or "") < 8:
        return "Password must be at least 8 characters."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must contain at least one letter and one number."
    return None


def roles_required(*roles):
    """Server-side authentication + role authorisation. No roles = any signed-in user."""

    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if g.user is None:
                if wants_json():
                    return jsonify(ok=False, code="unauthenticated", message="Please sign in."), 401
                return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
            if roles and g.user.role not in roles:
                if wants_json():
                    return jsonify(ok=False, code="forbidden",
                                   message="You do not have permission for this action."), 403
                abort(403)
            return fn(*args, **kwargs)

        return wrapper

    return deco
