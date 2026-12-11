from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aegis import audit
from aegis.auth import Principal
from aegis.errors import Conflict
from aegis.models import Project


def list_projects(session: Session, principal: Principal) -> list[Project]:
    stmt = (
        select(Project).where(Project.org_id == principal.org_id).order_by(Project.slug)
    )
    return list(session.scalars(stmt))


def create_project(
    session: Session, principal: Principal, slug: str, name: str
) -> Project:
    principal.require_role("admin")
    project = Project(org_id=principal.org_id, slug=slug, name=name)
    session.add(project)
    try:
        session.flush()
    except IntegrityError as e:
        session.rollback()
        raise Conflict(f"project '{slug}' already exists") from e
    audit.record(session, principal, "project.create", "project", project.id, slug=slug)
    session.commit()
    return project
