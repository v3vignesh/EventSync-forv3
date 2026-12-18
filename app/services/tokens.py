"""Issue and revoke short-lived check-in tokens."""
import re
import secrets
from datetime import timedelta

from flask import current_app

from app.extensions import db
from app.models import Checkin, CheckinToken, Registration
from app.services import audit
from app.services.registration import ServiceError
from app.utils import utcnow

_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def normalize_token(raw):
    return re.sub(r"[^A-Za-z0-9]", "", (raw or "")).upper()


def _new_token_value():
    for _ in range(50):
        value = "".join(secrets.choice(_ALPHABET) for _ in range(8))
        if not CheckinToken.query.filter_by(token=value).first():
            return value
    raise ServiceError("token_generation", "Could not generate a unique token.")


def issue_token(participant, session, actor):
    if not session.is_active:
        raise ServiceError("session_inactive", "This session is not active.")
    if not Registration.query.filter_by(participant_id=participant.id, session_id=session.id).first():
        raise ServiceError("not_registered", "Participant is not registered for this session.")
    if Checkin.query.filter_by(participant_id=participant.id, session_id=session.id).first():
        raise ServiceError("already_checked_in", "Participant is already checked in for this session.")
    now = utcnow()
    revoked_ids = []
    for old in CheckinToken.query.filter_by(participant_id=participant.id, session_id=session.id,
                                            revoked_at=None, used_at=None).all():
        if old.expires_at > now:
            old.revoked_at = now
            revoked_ids.append(old.id)
    ttl = current_app.config["TOKEN_TTL_SECONDS"]
    tok = CheckinToken(token=_new_token_value(), participant_id=participant.id, session_id=session.id,
                       issued_by_id=actor.id, created_at=now, expires_at=now + timedelta(seconds=ttl))
    db.session.add(tok)
    db.session.flush()
    audit.record("token.issue", actor, "checkin_token", tok.id,
                 {"superseded_token_ids": revoked_ids},
                 {"status": "active", "participant_id": participant.id, "session_id": session.id,
                  "expires_at": tok.expires_at})
    return tok


def revoke_token(tok, actor):
    previous = tok.status()
    if previous == "used":
        raise ServiceError("token_used", "This token was already used for a check-in.")
    if previous == "revoked":
        raise ServiceError("already_revoked", "This token is already revoked.")
    tok.revoked_at = utcnow()
    audit.record("token.revoke", actor, "checkin_token", tok.id, {"status": previous}, {"status": "revoked"})
    return tok
