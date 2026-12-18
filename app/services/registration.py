"""Account creation, session registration and participant codes."""
import secrets

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Participant, ParticipantCode, Registration, User
from app.services import audit

_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


class ServiceError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def create_user(name, email, password, role, organization=None, actor=None):
    email = email.strip().lower()
    if User.query.filter_by(email=email).first():
        raise ServiceError("email_taken", "An account with this email already exists.")
    user = User(name=name.strip(), email=email, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    if role == "participant":
        db.session.add(Participant(user_id=user.id, organization=(organization or "").strip() or None))
    audit.record("user.create", actor or user, "user", user.id, None, {"email": email, "role": role})
    return user


def _new_code(event_id):
    for _ in range(50):
        code = f"ES{event_id:02d}-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
        if not ParticipantCode.query.filter_by(code=code).first():
            return code
    raise ServiceError("code_generation", "Could not generate a unique code.")


def ensure_code(participant, event, actor=None, regenerate=False):
    existing = ParticipantCode.query.filter_by(participant_id=participant.id, event_id=event.id).first()
    if existing and not regenerate:
        return existing
    if existing:
        old = existing.code
        existing.code = _new_code(event.id)
        audit.record("code.regenerate", actor, "participant_code", existing.id, {"code": old}, {"code": existing.code})
        return existing
    pc = ParticipantCode(participant_id=participant.id, event_id=event.id, code=_new_code(event.id))
    db.session.add(pc)
    db.session.flush()
    audit.record("code.generate", actor, "participant_code", pc.id, None, {"code": pc.code})
    return pc


def register_for_session(participant, session, actor=None):
    if not session.is_active:
        raise ServiceError("session_inactive", "This session is not open for registration.")
    if Registration.query.filter_by(participant_id=participant.id, session_id=session.id).first():
        raise ServiceError("already_registered", "Already registered for this session.")
    reg = Registration(participant_id=participant.id, session_id=session.id)
    db.session.add(reg)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        raise ServiceError("already_registered", "Already registered for this session.")
    ensure_code(participant, session.event, actor)
    audit.record("registration.create", actor, "registration", reg.id, None,
                 {"participant_id": participant.id, "session_id": session.id})
    return reg


def unregister(registration, actor=None):
    from app.models import Checkin
    if Checkin.query.filter_by(participant_id=registration.participant_id,
                               session_id=registration.session_id).first():
        raise ServiceError("already_checked_in", "Cannot cancel: participant is already checked in.")
    audit.record("registration.delete", actor, "registration", registration.id,
                 {"participant_id": registration.participant_id, "session_id": registration.session_id}, None)
    db.session.delete(registration)
