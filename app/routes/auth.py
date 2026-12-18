import time

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for

from app.extensions import db
from app.models import User
from app.services import audit
from app.services.registration import ServiceError, create_user
from app.utils import EMAIL_RE, ROLE_HOME, roles_required, safe_next, validate_password

bp = Blueprint("auth", __name__)


def _throttled(email):
    app = current_app
    now = time.time()
    with app.login_lock:
        hits = [t for t in app.login_attempts.get(email, []) if now - t < app.config["LOGIN_WINDOW_SECONDS"]]
        app.login_attempts[email] = hits
        return len(hits) >= app.config["LOGIN_MAX_ATTEMPTS"]


def _note_failure(email):
    with current_app.login_lock:
        current_app.login_attempts.setdefault(email, []).append(time.time())


@bp.route("/")
def index():
    if g.user:
        return redirect(url_for(ROLE_HOME[g.user.role]))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for(ROLE_HOME[g.user.role]))
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        if _throttled(email):
            flash("Too many failed attempts. Please wait a few minutes and try again.", "error")
            return render_template("auth/login.html", email=email), 429
        user = User.query.filter_by(email=email).first()
        if user and user.is_active and user.check_password(password):
            session.clear()
            session["uid"] = user.id
            session.permanent = True
            audit.record("auth.login", user, "user", user.id)
            db.session.commit()
            flash(f"Welcome back, {user.name.split()[0]}!", "success")
            return redirect(safe_next(request.args.get("next")) or url_for(ROLE_HOME[user.role]))
        _note_failure(email)
        audit.record("auth.login", None, "user", user.id if user else None, result="failure",
                     reason="bad_credentials", detail=f"Failed sign-in for {email[:120]}")
        db.session.commit()
        flash("Incorrect email or password.", "error")
        return render_template("auth/login.html", email=email), 401
    return render_template("auth/login.html", email="")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for(ROLE_HOME[g.user.role]))
    form = {}
    if request.method == "POST":
        form = {k: (request.form.get(k) or "").strip() for k in ("name", "email", "organization")}
        pw, pw2 = request.form.get("password") or "", request.form.get("confirm") or ""
        error = None
        if len(form["name"]) < 2 or len(form["name"]) > 120:
            error = "Please enter your full name."
        elif not EMAIL_RE.match(form["email"]) or len(form["email"]) > 190:
            error = "Please enter a valid email address."
        elif validate_password(pw):
            error = validate_password(pw)
        elif pw != pw2:
            error = "Passwords do not match."
        if not error:
            try:
                user = create_user(form["name"], form["email"], pw, "participant", form["organization"][:160])
                db.session.commit()
                session.clear()
                session["uid"] = user.id
                session.permanent = True
                flash("Your account is ready. Register for a workshop session below.", "success")
                return redirect(url_for("participant.dashboard"))
            except ServiceError as exc:
                db.session.rollback()
                error = exc.message
        flash(error, "error")
        return render_template("auth/register.html", form=form), 400
    return render_template("auth/register.html", form=form)


@bp.route("/logout", methods=["POST"])
@roles_required()
def logout():
    audit.record("auth.logout", g.user, "user", g.user.id)
    db.session.commit()
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
@roles_required()
def profile():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "profile":
            name = (request.form.get("name") or "").strip()
            org = (request.form.get("organization") or "").strip()[:160]
            if len(name) < 2 or len(name) > 120:
                flash("Please enter a valid name.", "error")
            else:
                prev = {"name": g.user.name}
                g.user.name = name
                if g.user.participant:
                    g.user.participant.organization = org or None
                audit.record("profile.update", g.user, "user", g.user.id, prev, {"name": name})
                db.session.commit()
                flash("Profile updated.", "success")
        elif action == "password":
            cur, new, conf = (request.form.get(k) or "" for k in ("current", "new", "confirm"))
            err = None
            if not g.user.check_password(cur):
                err = "Current password is incorrect."
            elif validate_password(new):
                err = validate_password(new)
            elif new != conf:
                err = "New passwords do not match."
            if err:
                flash(err, "error")
                audit.record("auth.password_change", g.user, "user", g.user.id, result="failure", detail=err)
                db.session.commit()
            else:
                g.user.set_password(new)
                audit.record("auth.password_change", g.user, "user", g.user.id)
                db.session.commit()
                flash("Password changed.", "success")
        return redirect(url_for("auth.profile"))
    return render_template("profile.html")
