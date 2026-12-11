from typing import Any

from sqlalchemy.orm import Session

from aegis.auth import Principal
from aegis.models import AuditEvent


def record(
    session: Session,
    principal: Principal,
    action: str,
    subject_type: str,
    subject_id: object,
    outcome: str = "success",
    **data: Any,
) -> None:
    """Add an audit event to the caller's transaction (committed with the state change)."""
    session.add(
        AuditEvent(
            org_id=principal.org_id,
            actor_id=principal.user_id,
            action=action,
            subject_type=subject_type,
            subject_id=str(subject_id),
            outcome=outcome,
            data=data,
        )
    )
