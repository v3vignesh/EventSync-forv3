"""EventSync - Live Workshop Check-In (Flask application factory)."""
import sqlite3
import time
from threading import Lock

from flask import Flask, g, jsonify, render_template, request, session
from flask_wtf.csrf import CSRFError
from markupsafe import Markup, escape
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.extensions import csrf, db, migrate
from config import Config


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record):
    if isinstance(dbapi_conn, sqlite3.Connection):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
        app.config.setdefault("SQLALCHEMY_ENGINE_OPTIONS", {"connect_args": {"timeout": 30}})

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    csrf.init_app(app)
    app.login_attempts = {}
    app.login_lock = Lock()

    from app import models  # noqa: F401  (register tables)
    from app.routes import api, auth, organizer, participant, volunteer
    for bp in (auth.bp, organizer.bp, volunteer.bp, participant.bp, api.bp):
        app.register_blueprint(bp)

    @app.before_request
    def load_user():
        from app.models import User
        g.user = None
        uid = session.get("uid")
        if uid:
            user = db.session.get(User, uid)
            if user is not None and user.is_active:
                g.user = user
            else:
                session.clear()

    @app.context_processor
    def inject():
        return {"current_user": g.get("user")}

    @app.template_global()
    def command_items(nav):
        from flask import url_for
        items = [{"label": label, "href": url_for(ep), "hint": "Go to"} for label, ep in nav]
        items.append({"label": "Profile & settings", "href": url_for("auth.profile"), "hint": "Account"})
        if g.user is not None and g.user.role == "organizer":
            items.append({"label": "Export attendance CSV", "href": url_for("organizer.export_attendance"), "hint": "Download"})
            items.append({"label": "Export audit CSV", "href": url_for("organizer.export_audit"), "hint": "Download"})
        return items

    @app.template_global()
    def ts(dt, fmt="datetime"):
        """Render a UTC timestamp; the browser converts it to local time."""
        if not dt:
            return ""
        from app.utils import iso
        return Markup('<time class="ts" data-fmt="{}" datetime="{}">{}</time>').format(
            escape(fmt), iso(dt), dt.strftime("%d %b %Y %H:%M UTC"))

    @app.template_filter("pretty")
    def pretty(dt):
        return dt.strftime("%d %b %Y, %H:%M") if dt else ""

    @app.template_filter("dtlocal")
    def dtlocal(dt):
        return dt.strftime("%Y-%m-%dT%H:%M") if dt else ""

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'self'")
        if not request.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def _error(status, title, message):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, code=str(status), message=message), status
        return render_template("error.html", status=status, title=title, message=message), status

    @app.errorhandler(403)
    def e403(_):
        return _error(403, "Access denied", "Your role does not have access to this page.")

    @app.errorhandler(404)
    def e404(_):
        return _error(404, "Not found", "We couldn't find what you were looking for.")

    @app.errorhandler(405)
    def e405(_):
        return _error(405, "Method not allowed", "That action is not supported here.")

    @app.errorhandler(500)
    def e500(_):
        db.session.rollback()
        return _error(500, "Something went wrong", "An unexpected error occurred. Please try again.")

    @app.errorhandler(CSRFError)
    def ecsrf(_):
        return _error(400, "Session expired", "Your form expired or was invalid. Refresh the page and try again.")

    from app import cli
    cli.register(app)
    return app
