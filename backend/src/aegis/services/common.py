import uuid

from sqlalchemy.orm import Session

from aegis import audit
from aegis.auth import Principal
from aegis.errors import AegisError, NotFound
from aegis.models import Base, Project


def get_owned[T: Base](
    session: Session, principal: Principal, model: type[T], obj_id: uuid.UUID
) -> T:
    """Fetch a tenant-owned row; another org's row is indistinguishable from a missing one."""
    obj = session.get(model, obj_id)
    if obj is None or getattr(obj, "org_id", None) != principal.org_id:
        raise NotFound(f"{model.__tablename__} {obj_id} not found")
    return obj


def get_project(
    session: Session, principal: Principal, project_id: uuid.UUID
) -> Project:
    return get_owned(session, principal, Project, project_id)


def deny(
    session: Session,
    principal: Principal,
    exc: AegisError,
    action: str,
    subject_type: str,
    subject_id: object,
    **data: object,
) -> AegisError:
    """Persist a denied/failed audit event in its own commit, then return exc to raise."""
    session.rollback()
    outcome = "denied" if exc.status_code in (403, 409) else "failed"
    audit.record(
        session,
        principal,
        action,
        subject_type,
        subject_id,
        outcome,
        reason=str(exc),
        **data,
    )
    session.commit()
    return exc
