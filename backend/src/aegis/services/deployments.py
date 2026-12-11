"""Phase 1 synchronous deploy with desired-state recording and revision fencing.

Flow: verify (approval + integrity) → tx1 record desired state, bump revision → provider.apply
(no DB lock held) → tx2 write observed state only if our revision is still current.
Phase 2 replaces the inline apply with a durable operation executed by the worker/reconciler.
"""

import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from aegis import audit, ml
from aegis.auth import Principal
from aegis.config import get_settings
from aegis.errors import Conflict
from aegis.models import ENVIRONMENTS, Deployment, DeploymentRevision, Release
from aegis.providers.base import DeploymentProvider, DeploymentSpec
from aegis.providers.local_bento import LocalBentoProvider
from aegis.services.common import get_owned, get_project
from aegis.services.releases import verify_deployable


@lru_cache
def get_provider() -> DeploymentProvider:
    return LocalBentoProvider()


def _stale_after() -> timedelta:
    return timedelta(seconds=get_settings().serve_start_timeout_s + 60)


def _record_desired(
    session: Session,
    principal: Principal,
    release: Release,
    environment: str,
    provider: str,
) -> tuple[Deployment, int]:
    dep = session.scalar(
        select(Deployment)
        .where(
            Deployment.project_id == release.project_id,
            Deployment.environment == environment,
        )
        .with_for_update()
    )
    if dep is None:
        dep = Deployment(
            org_id=release.org_id,
            project_id=release.project_id,
            environment=environment,
            provider=provider,
            desired_release_id=release.id,
            status="pending",
            revision=0,
        )
        session.add(dep)
    elif (
        dep.status == "pending" and datetime.now(UTC) - dep.updated_at < _stale_after()
    ):
        session.rollback()
        raise Conflict(f"a deployment to {environment} is already in progress")
    dep.desired_release_id = release.id
    dep.status = "pending"
    dep.revision += 1
    dep.message = None
    session.flush()
    session.add(
        DeploymentRevision(
            deployment_id=dep.id,
            revision=dep.revision,
            release_id=release.id,
            status="pending",
            created_by=principal.user_id,
        )
    )
    audit.record(
        session,
        principal,
        "deployment.desired",
        "deployment",
        dep.id,
        release_id=str(release.id),
        environment=environment,
        revision=dep.revision,
    )
    session.commit()
    return dep, dep.revision


def deploy_release(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    release_id: uuid.UUID,
    environment: str,
) -> Deployment:
    principal.require_role("member", "approver", "admin")
    get_project(session, principal, project_id)
    if environment not in ENVIRONMENTS:
        raise Conflict(f"unknown environment '{environment}'")
    release = get_owned(session, principal, Release, release_id)
    if release.project_id != project_id:
        raise Conflict("release belongs to a different project")

    provider = get_provider()
    with tempfile.TemporaryDirectory() as tmp:
        model_dir = ml.download_model(release.manifest["model"]["uri"], Path(tmp))
        verify_deployable(session, principal, release, environment, model_dir)
        existing = session.scalar(
            select(Deployment).where(
                Deployment.project_id == project_id,
                Deployment.environment == environment,
            )
        )
        if (
            existing
            and existing.observed_release_id == release.id
            and existing.status == "ready"
        ) and provider.observe(existing.provider_ref).ready:
            return existing  # duplicate request: already converged, no new revision
        previous_ref = dict(existing.provider_ref) if existing else None
        dep, revision = _record_desired(
            session, principal, release, environment, provider.name
        )
        spec = DeploymentSpec(
            deployment_id=dep.id,
            release_id=release.id,
            manifest_digest=release.manifest_digest,
            model_dir=model_dir,
            entrypoint=release.manifest["serving"]["entrypoint"],
        )
        observed = provider.apply(spec, previous_ref)

    dep = session.scalar(
        select(Deployment).where(Deployment.id == dep.id).with_for_update()
    )
    rev = session.scalar(
        select(DeploymentRevision).where(
            DeploymentRevision.deployment_id == dep.id,
            DeploymentRevision.revision == revision,
        )
    )
    rev.status = "ready" if observed.ready else "failed"
    rev.message = observed.message
    if dep.revision != revision:
        # Fencing: a newer revision superseded us while we applied; don't overwrite its state.
        rev.status = "superseded"
        session.commit()
        return dep
    if observed.ready:
        dep.observed_release_id = release.id
        dep.endpoint_url = observed.endpoint_url
        dep.provider_ref = observed.provider_ref
        dep.status = "ready"
    else:
        dep.status = (
            "failed"  # previous revision (if any) is still serving; observed unchanged
        )
    dep.message = observed.message
    audit.record(
        session,
        principal,
        "deployment.apply",
        "deployment",
        dep.id,
        "success" if observed.ready else "failed",
        release_id=str(release.id),
        revision=revision,
        message=observed.message,
    )
    session.commit()
    return dep


def list_deployments(
    session: Session, principal: Principal, project_id: uuid.UUID
) -> list[Deployment]:
    get_project(session, principal, project_id)
    return list(
        session.scalars(
            select(Deployment)
            .where(Deployment.project_id == project_id)
            .order_by(Deployment.environment)
        )
    )


def list_revisions(
    session: Session, principal: Principal, deployment_id: uuid.UUID
) -> list[DeploymentRevision]:
    dep = get_owned(session, principal, Deployment, deployment_id)
    return list(
        session.scalars(
            select(DeploymentRevision)
            .where(DeploymentRevision.deployment_id == dep.id)
            .order_by(DeploymentRevision.revision.desc())
        )
    )
