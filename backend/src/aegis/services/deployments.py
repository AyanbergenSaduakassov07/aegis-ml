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
from aegis.errors import Conflict, ProviderError
from aegis.models import ENVIRONMENTS, Deployment, DeploymentRevision, Release
from aegis.providers.base import DeploymentProvider, DeploymentSpec, ObservedDeployment
from aegis.providers.local_bento import LocalBentoProvider
from aegis.services.common import deny, get_owned, get_project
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
        .execution_options(populate_existing=True)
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
        raise deny(
            session,
            principal,
            Conflict(f"a deployment to {environment} is already in progress"),
            "deployment.desired",
            "deployment",
            dep.id,
            environment=environment,
        )
    dep.desired_release_id = release.id
    dep.status = "pending"
    dep.revision += 1
    dep.message = None
    session.flush()
    session.add(
        DeploymentRevision(
            project_id=release.project_id,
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


def _converged(
    existing: Deployment | None, release: Release, provider: DeploymentProvider
) -> bool:
    return bool(
        existing
        and existing.observed_release_id == release.id
        and existing.status == "ready"
        and provider.observe(existing.provider_ref).ready
    )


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
        if _converged(existing, release, provider):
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
        try:
            observed = provider.apply(spec, previous_ref)
        except (
            Exception
        ) as e:  # any failure must not leave the deployment wedged in pending
            failed = ObservedDeployment(False, None, {}, f"provider error: {e}"[:2000])
            _record_observed(
                session, principal, provider, dep.id, release, revision, failed
            )
            raise e if isinstance(e, ProviderError) else ProviderError(str(e)) from e
    return _record_observed(
        session, principal, provider, dep.id, release, revision, observed
    )


def _record_observed(
    session: Session,
    principal: Principal,
    provider: DeploymentProvider,
    deployment_id: uuid.UUID,
    release: Release,
    revision: int,
    observed: ObservedDeployment,
) -> Deployment:
    """tx2: write the provider result only if our revision is still current (fencing)."""
    dep = session.scalar(
        select(Deployment)
        .where(Deployment.id == deployment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    rev = session.scalar(
        select(DeploymentRevision).where(
            DeploymentRevision.deployment_id == dep.id,
            DeploymentRevision.revision == revision,
        )
    )
    superseded = dep.revision != revision
    rev.status = (
        "superseded" if superseded else ("ready" if observed.ready else "failed")
    )
    rev.message = observed.message
    if not superseded:
        if observed.ready:
            dep.observed_release_id = release.id
            dep.endpoint_url = observed.endpoint_url
            dep.provider_ref = observed.provider_ref
        dep.status = (
            "ready" if observed.ready else "failed"
        )  # on failure the old revision keeps serving
        dep.message = observed.message
    outcome = rev.status if superseded else ("success" if observed.ready else "failed")
    audit.record(
        session,
        principal,
        "deployment.apply",
        "deployment",
        dep.id,
        outcome,
        release_id=str(release.id),
        revision=revision,
        message=observed.message,
    )
    session.commit()
    if superseded and observed.ready and observed.provider_ref != dep.provider_ref:
        provider.delete(observed.provider_ref)  # our process lost the race; stop it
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
