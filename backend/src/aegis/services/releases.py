"""Release Engine: immutable manifests, digest-bound approvals, deploy-time verification."""

import uuid
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aegis import audit, ml
from aegis.auth import Principal
from aegis.config import get_settings
from aegis.errors import Conflict, Forbidden, IntegrityFailure
from aegis.integrity import directory_digest, manifest_digest
from aegis.models import (
    ENVIRONMENTS,
    Approval,
    Evaluation,
    ModelVersion,
    Project,
    Release,
)
from aegis.services.common import deny, get_owned, get_project

MANIFEST_SCHEMA = "aegis.release/v1"
SERVING_ENTRYPOINT = "aegis.serving.service:Classifier"


def build_manifest(
    project: Project, mv: ModelVersion, ev: Evaluation, principal: Principal
) -> dict[str, Any]:
    return {
        "schema": MANIFEST_SCHEMA,
        "org_id": str(project.org_id),
        "project": {"id": str(project.id), "slug": project.slug},
        "model": {
            "registry": "mlflow",
            "name": mv.mlflow_model_name,
            "version": mv.mlflow_version,
            "run_id": mv.mlflow_run_id,
            "uri": mv.model_uri,
            "artifact_digest": mv.artifact_digest,
            "serialization": "skops",
        },
        "data": {
            "training_dataset": ml.DATASET_NAME,
            "training_dataset_digest": mv.dataset_digest,
            "evaluation_dataset_digest": ev.dataset_digest,
        },
        "evaluation": {
            "id": str(ev.id),
            "metrics": ev.metrics,
            "gates": ev.gates,
            "baseline_release_id": str(ev.baseline_release_id)
            if ev.baseline_release_id
            else None,
        },
        "serving": {
            "runtime": "bentoml",
            "runtime_version": version("bentoml"),
            "entrypoint": SERVING_ENTRYPOINT,
            "image": None,  # local provider runs from the host venv; images arrive in Phase 3
        },
        "policy": {"version": ev.policy_version},
        "created_by": str(principal.user_id),
        "created_at": datetime.now(UTC).isoformat(),
    }


def create_release(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    evaluation_id: uuid.UUID,
) -> Release:
    project = get_project(session, principal, project_id)
    ev = get_owned(session, principal, Evaluation, evaluation_id)
    if ev.project_id != project.id:
        raise Conflict("evaluation belongs to a different project")
    if not ev.passed:
        failed = [k for k, g in ev.gates.items() if not g["passed"]]
        raise deny(
            session,
            principal,
            Conflict(f"quality gates failed: {', '.join(failed)}"),
            "release.create",
            "evaluation",
            ev.id,
            gates=ev.gates,
        )
    if ev.policy_version != get_settings().policy_version:
        raise deny(
            session,
            principal,
            Conflict("evaluation predates the current policy; re-evaluate"),
            "release.create",
            "evaluation",
            ev.id,
        )
    mv = session.get(ModelVersion, ev.model_version_id)
    manifest = build_manifest(project, mv, ev, principal)
    release = Release(
        org_id=project.org_id,
        project_id=project.id,
        model_version_id=mv.id,
        evaluation_id=ev.id,
        manifest=manifest,
        manifest_digest=manifest_digest(manifest),
        created_by=principal.user_id,
    )
    session.add(release)
    session.flush()
    audit.record(
        session,
        principal,
        "release.create",
        "release",
        release.id,
        manifest_digest=release.manifest_digest,
    )
    session.commit()
    return release


def list_releases(
    session: Session, principal: Principal, project_id: uuid.UUID
) -> list[Release]:
    get_project(session, principal, project_id)
    stmt = (
        select(Release)
        .where(Release.project_id == project_id)
        .order_by(Release.created_at.desc())
    )
    return list(session.scalars(stmt))


def list_approvals(session: Session, release_ids: list[uuid.UUID]) -> list[Approval]:
    if not release_ids:
        return []
    return list(
        session.scalars(select(Approval).where(Approval.release_id.in_(release_ids)))
    )


def approve_release(
    session: Session, principal: Principal, release_id: uuid.UUID, environment: str
) -> Approval:
    release = get_owned(session, principal, Release, release_id)
    if environment not in ENVIRONMENTS:
        raise Conflict(f"unknown environment '{environment}'")
    if principal.role not in ("approver", "admin"):
        raise deny(
            session,
            principal,
            Forbidden("approver role required"),
            "release.approve",
            "release",
            release.id,
            environment=environment,
        )
    if release.manifest["policy"]["version"] != get_settings().policy_version:
        raise deny(
            session,
            principal,
            Conflict("release predates the current policy; re-evaluate and re-release"),
            "release.approve",
            "release",
            release.id,
            environment=environment,
        )
    if release.created_by == principal.user_id:
        raise deny(
            session,
            principal,
            Forbidden("separation of duties: creator cannot approve own release"),
            "release.approve",
            "release",
            release.id,
            environment=environment,
        )
    approval = Approval(
        org_id=release.org_id,
        project_id=release.project_id,
        release_id=release.id,
        environment=environment,
        manifest_digest=release.manifest_digest,
        policy_version=get_settings().policy_version,
        approver_id=principal.user_id,
    )
    session.add(approval)
    try:
        session.flush()
    except IntegrityError as e:
        session.rollback()
        raise Conflict(f"release already approved for {environment}") from e
    audit.record(
        session,
        principal,
        "release.approve",
        "release",
        release.id,
        environment=environment,
        manifest_digest=release.manifest_digest,
    )
    session.commit()
    return approval


def verify_deployable(
    session: Session,
    principal: Principal,
    release: Release,
    environment: str,
    model_dir: Path,
) -> None:
    """Every check that must hold at deploy time, against the bytes about to be served.

    Raises (after persisting a denial audit event) if any check fails.
    """
    approval = session.scalar(
        select(Approval).where(
            Approval.release_id == release.id, Approval.environment == environment
        )
    )

    def fail(exc: Exception, **data: object) -> Exception:
        return deny(
            session,
            principal,
            exc,
            "deployment.verify",
            "release",
            release.id,
            environment=environment,
            **data,
        )

    if approval is None:
        raise fail(Conflict(f"release is not approved for {environment}"))
    recomputed = manifest_digest(release.manifest)
    if recomputed != release.manifest_digest:
        raise fail(
            IntegrityFailure("stored manifest does not match its digest"),
            actual=recomputed,
        )
    if approval.manifest_digest != release.manifest_digest:
        raise fail(Conflict("approval was granted for a different manifest"))
    current_policy = get_settings().policy_version
    if approval.policy_version != current_policy:
        raise fail(
            Conflict("approval invalidated: policy changed since approval"),
            approved_under=approval.policy_version,
            current=current_policy,
        )
    if release.manifest["policy"]["version"] != current_policy:
        raise fail(
            Conflict("release predates the current policy; re-evaluate and re-release")
        )
    actual = directory_digest(model_dir)
    expected = release.manifest["model"]["artifact_digest"]
    if actual != expected:
        raise fail(
            IntegrityFailure("model artifact digest mismatch"),
            expected=expected,
            actual=actual,
        )
