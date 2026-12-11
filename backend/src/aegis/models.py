"""Authoritative Aegis state (PostgreSQL).

Tenant isolation is enforced twice: every query filters by org_id (service layer), and
composite foreign keys make it impossible for a child row to reference a parent in a
different organization or project, even through a service-layer bug.
"""

import uuid
from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("member", "approver", "admin")
ENVIRONMENTS = ("staging", "production")


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict] = {dict[str, Any]: JSONB}


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _env_check(name: str) -> CheckConstraint:
    allowed = ", ".join(f"'{e}'" for e in ENVIRONMENTS)
    return CheckConstraint(f"environment IN ({allowed})", name=name)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = _pk()
    slug: Mapped[str] = mapped_column(String(63), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("org_id", "email"),
        CheckConstraint(f"role IN {ROLES}", name="ck_users_role"),
    )
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[str] = mapped_column(String(20))
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _created()


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("org_id", "slug"),
        UniqueConstraint("id", "org_id"),
    )
    id: Mapped[uuid.UUID] = _pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    slug: Mapped[str] = mapped_column(String(63))
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class _ProjectScoped:
    """org_id + project_id, with a composite FK pinning the project to the same org."""

    org_id: Mapped[uuid.UUID] = mapped_column(index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(index=True)

    @staticmethod
    def project_fk(name: str) -> ForeignKeyConstraint:
        return ForeignKeyConstraint(
            ["project_id", "org_id"], ["projects.id", "projects.org_id"], name=name
        )


class ModelVersion(_ProjectScoped, Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        _ProjectScoped.project_fk("fk_mv_project"),
        UniqueConstraint("id", "project_id"),
        UniqueConstraint("mlflow_model_name", "mlflow_version"),
    )
    id: Mapped[uuid.UUID] = _pk()
    mlflow_model_name: Mapped[str] = mapped_column(String(255))
    mlflow_version: Mapped[str] = mapped_column(String(32))
    mlflow_run_id: Mapped[str] = mapped_column(String(64))
    model_uri: Mapped[str] = mapped_column(String(500))
    artifact_digest: Mapped[str] = mapped_column(String(71))  # "sha256:" + 64 hex
    dataset_digest: Mapped[str] = mapped_column(String(71))
    training_config: Mapped[dict[str, Any]]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()


class Evaluation(_ProjectScoped, Base):
    __tablename__ = "evaluations"
    __table_args__ = (
        _ProjectScoped.project_fk("fk_eval_project"),
        ForeignKeyConstraint(
            ["model_version_id", "project_id"],
            ["model_versions.id", "model_versions.project_id"],
        ),
        ForeignKeyConstraint(
            ["baseline_release_id", "project_id"],
            ["releases.id", "releases.project_id"],
            use_alter=True,
            name="fk_eval_baseline_release",
        ),
        UniqueConstraint("id", "project_id"),
    )
    id: Mapped[uuid.UUID] = _pk()
    model_version_id: Mapped[uuid.UUID] = mapped_column(index=True)
    dataset_digest: Mapped[str] = mapped_column(String(71))
    metrics: Mapped[dict[str, Any]]
    gates: Mapped[dict[str, Any]]  # {"gate_name": {"passed": bool, "detail": str}}
    passed: Mapped[bool]
    policy_version: Mapped[str] = mapped_column(String(64))
    baseline_release_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class Release(_ProjectScoped, Base):
    """Immutable: a DB trigger rejects any UPDATE (see migration 0001)."""

    __tablename__ = "releases"
    __table_args__ = (
        _ProjectScoped.project_fk("fk_release_project"),
        ForeignKeyConstraint(
            ["model_version_id", "project_id"],
            ["model_versions.id", "model_versions.project_id"],
        ),
        ForeignKeyConstraint(
            ["evaluation_id", "project_id"],
            ["evaluations.id", "evaluations.project_id"],
        ),
        UniqueConstraint("id", "project_id"),
    )
    id: Mapped[uuid.UUID] = _pk()
    model_version_id: Mapped[uuid.UUID]
    evaluation_id: Mapped[uuid.UUID]
    manifest: Mapped[dict[str, Any]]
    manifest_digest: Mapped[str] = mapped_column(String(71), unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()


class Approval(_ProjectScoped, Base):
    """Binds an approver to one exact manifest digest for one environment."""

    __tablename__ = "approvals"
    __table_args__ = (
        _ProjectScoped.project_fk("fk_approval_project"),
        ForeignKeyConstraint(
            ["release_id", "project_id"], ["releases.id", "releases.project_id"]
        ),
        UniqueConstraint("release_id", "environment"),
        _env_check("ck_approvals_env"),
    )
    id: Mapped[uuid.UUID] = _pk()
    release_id: Mapped[uuid.UUID]
    environment: Mapped[str] = mapped_column(String(32))
    manifest_digest: Mapped[str] = mapped_column(String(71))
    policy_version: Mapped[str] = mapped_column(String(64))
    approver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()


class Deployment(_ProjectScoped, Base):
    """Desired vs. observed state for one (project, environment)."""

    __tablename__ = "deployments"
    __table_args__ = (
        _ProjectScoped.project_fk("fk_deployment_project"),
        ForeignKeyConstraint(
            ["desired_release_id", "project_id"], ["releases.id", "releases.project_id"]
        ),
        ForeignKeyConstraint(
            ["observed_release_id", "project_id"],
            ["releases.id", "releases.project_id"],
            name="fk_deployment_observed_release",
        ),
        UniqueConstraint("project_id", "environment"),
        UniqueConstraint("id", "project_id", name="uq_deployments_id_project"),
        _env_check("ck_deployments_env"),
    )
    id: Mapped[uuid.UUID] = _pk()
    environment: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(32))
    desired_release_id: Mapped[uuid.UUID]
    observed_release_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(32))  # pending | ready | failed
    endpoint_url: Mapped[str | None] = mapped_column(String(500))
    provider_ref: Mapped[dict[str, Any]] = mapped_column(default=dict)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(String(2000))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DeploymentRevision(Base):
    __tablename__ = "deployment_revisions"
    __table_args__ = (
        UniqueConstraint("deployment_id", "revision"),
        ForeignKeyConstraint(
            ["deployment_id", "project_id"],
            ["deployments.id", "deployments.project_id"],
            name="fk_revision_deployment",
        ),
        ForeignKeyConstraint(
            ["release_id", "project_id"],
            ["releases.id", "releases.project_id"],
            name="fk_revision_release",
        ),
    )
    id: Mapped[uuid.UUID] = _pk()
    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    deployment_id: Mapped[uuid.UUID] = mapped_column(index=True)
    revision: Mapped[int]
    release_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(32))
    message: Mapped[str | None] = mapped_column(String(2000))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()


class AuditEvent(Base):
    """Append-only: a DB trigger rejects UPDATE and DELETE (see migration 0001)."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64))
    subject_type: Mapped[str] = mapped_column(String(64))
    subject_id: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))  # success | denied | failed
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()
