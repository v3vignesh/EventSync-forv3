"""Normalised data model.

User -1:1- Participant -*- Registration -*- WorkshopSession -*- Event
Participant -*- ParticipantCode -*- Event
Participant/WorkshopSession -*- CheckinToken        (short-lived, revocable)
Participant/WorkshopSession -*- Checkin             (UNIQUE per pair -> never counted twice)
AuditEntry                                           (who / what / before / after / result)

Seat capacity lives on WorkshopSession.capacity (CHECK > 0); remaining seats are always
derived from real Checkin rows, so they can never drift out of sync.
"""
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.utils import utcnow

ROLES = ("organizer", "volunteer", "participant")


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (db.CheckConstraint("role IN ('organizer','volunteer','participant')", name="ck_users_role"),)

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(190), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    participant = db.relationship("Participant", back_populates="user", uselist=False,
                                  cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Participant(db.Model):
    __tablename__ = "participants"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    organization = db.Column(db.String(160))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="participant")
    registrations = db.relationship("Registration", back_populates="participant", cascade="all, delete-orphan")
    codes = db.relationship("ParticipantCode", back_populates="participant", cascade="all, delete-orphan")
    tokens = db.relationship("CheckinToken", back_populates="participant", cascade="all, delete-orphan")
    checkins = db.relationship("Checkin", back_populates="participant", cascade="all, delete-orphan")


class Event(db.Model):
    __tablename__ = "events"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    venue = db.Column(db.String(160))
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    sessions = db.relationship("WorkshopSession", back_populates="event", cascade="all, delete-orphan",
                               order_by="WorkshopSession.starts_at")
    codes = db.relationship("ParticipantCode", back_populates="event", cascade="all, delete-orphan")


class WorkshopSession(db.Model):
    __tablename__ = "workshop_sessions"
    __table_args__ = (db.CheckConstraint("capacity > 0", name="ck_session_capacity_positive"),)

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(140), nullable=False)
    speaker = db.Column(db.String(120))
    room = db.Column(db.String(80))
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    event = db.relationship("Event", back_populates="sessions")
    registrations = db.relationship("Registration", back_populates="session", cascade="all, delete-orphan")
    tokens = db.relationship("CheckinToken", back_populates="session", cascade="all, delete-orphan")
    checkins = db.relationship("Checkin", back_populates="session", cascade="all, delete-orphan")


class Registration(db.Model):
    __tablename__ = "registrations"
    __table_args__ = (db.UniqueConstraint("participant_id", "session_id", name="uq_registration"),)

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participants.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("workshop_sessions.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    participant = db.relationship("Participant", back_populates="registrations")
    session = db.relationship("WorkshopSession", back_populates="registrations")


class ParticipantCode(db.Model):
    """Participant identification code, one per participant per event."""
    __tablename__ = "participant_codes"
    __table_args__ = (db.UniqueConstraint("participant_id", "event_id", name="uq_code_participant_event"),)

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False)
    code = db.Column(db.String(24), nullable=False, unique=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    participant = db.relationship("Participant", back_populates="codes")
    event = db.relationship("Event", back_populates="codes")


class CheckinToken(db.Model):
    """Short-lived, single-use, revocable check-in token (stored upper-case, 8 chars)."""
    __tablename__ = "checkin_tokens"

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(16), nullable=False, unique=True, index=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participants.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("workshop_sessions.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    issued_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked_at = db.Column(db.DateTime)
    used_at = db.Column(db.DateTime)

    participant = db.relationship("Participant", back_populates="tokens")
    session = db.relationship("WorkshopSession", back_populates="tokens")

    def status(self, now=None):
        now = now or utcnow()
        if self.used_at:
            return "used"
        if self.revoked_at:
            return "revoked"
        if self.expires_at <= now:
            return "expired"
        return "active"

    @property
    def display(self):
        return f"{self.token[:4]}-{self.token[4:]}"


class Checkin(db.Model):
    __tablename__ = "checkins"
    # The core guarantee: one participant can never be counted twice for the same session.
    __table_args__ = (db.UniqueConstraint("participant_id", "session_id", name="uq_checkin_participant_session"),)

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participants.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("workshop_sessions.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    token_id = db.Column(db.Integer, db.ForeignKey("checkin_tokens.id", ondelete="SET NULL"))
    checked_in_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    method = db.Column(db.String(20), nullable=False, default="token")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    participant = db.relationship("Participant", back_populates="checkins")
    session = db.relationship("WorkshopSession", back_populates="checkins")
    checked_in_by = db.relationship("User", foreign_keys=[checked_in_by_id])


class AuditEntry(db.Model):
    __tablename__ = "audit_entries"

    id = db.Column(db.Integer, primary_key=True)
    action = db.Column(db.String(60), nullable=False, index=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    actor_name = db.Column(db.String(120), nullable=False, default="anonymous")
    entity_type = db.Column(db.String(40))
    entity_id = db.Column(db.Integer)
    previous_state = db.Column(db.Text)  # JSON
    new_state = db.Column(db.Text)  # JSON
    result = db.Column(db.String(12), nullable=False, default="success")  # success | failure
    reason = db.Column(db.String(40))  # machine code for failures
    detail = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
