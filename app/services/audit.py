import json

from app.extensions import db
from app.models import AuditEntry


def record(action, actor=None, entity_type=None, entity_id=None, previous=None, new=None,
           result="success", reason=None, detail=None):
    """Add an audit row to the current transaction (caller commits)."""
    entry = AuditEntry(
        action=action,
        actor_id=actor.id if actor is not None else None,
        actor_name=actor.name if actor is not None else "anonymous",
        entity_type=entity_type,
        entity_id=entity_id,
        previous_state=json.dumps(previous, default=str) if previous is not None else None,
        new_state=json.dumps(new, default=str) if new is not None else None,
        result=result,
        reason=reason,
        detail=detail,
    )
    db.session.add(entry)
    return entry
