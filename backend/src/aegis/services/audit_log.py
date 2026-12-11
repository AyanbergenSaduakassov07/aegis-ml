from sqlalchemy import select
from sqlalchemy.orm import Session

from aegis.auth import Principal
from aegis.models import AuditEvent

MAX_LIMIT = 500


def list_events(
    session: Session, principal: Principal, limit: int = 100
) -> list[AuditEvent]:
    stmt = (
        select(AuditEvent)
        .where(AuditEvent.org_id == principal.org_id)
        .order_by(AuditEvent.id.desc())
        .limit(min(limit, MAX_LIMIT))
    )
    return list(session.scalars(stmt))
