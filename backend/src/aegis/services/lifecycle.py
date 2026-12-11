"""Train → register → evaluate. Phase 1 runs these inline; Phase 2 moves them to the worker."""

import tempfile
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from aegis import audit, ml
from aegis.auth import Principal
from aegis.config import get_settings
from aegis.errors import IntegrityFailure
from aegis.integrity import directory_digest
from aegis.models import Deployment, Evaluation, ModelVersion, Release
from aegis.services.common import deny, get_owned, get_project


def train_model(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    config: dict[str, Any],
) -> ModelVersion:
    principal.require_role("member", "approver", "admin")
    get_project(session, principal, project_id)
    result = ml.train(project_id, config)
    mv = ModelVersion(
        org_id=principal.org_id,
        project_id=project_id,
        mlflow_model_name=result.model_name,
        mlflow_version=result.version,
        mlflow_run_id=result.run_id,
        model_uri=result.model_uri,
        artifact_digest=ml.artifact_digest(result.model_uri),
        dataset_digest=result.dataset_digest,
        training_config=config,
        created_by=principal.user_id,
    )
    session.add(mv)
    session.flush()
    audit.record(
        session,
        principal,
        "model_version.register",
        "model_version",
        mv.id,
        mlflow=result.model_uri,
        artifact_digest=mv.artifact_digest,
    )
    session.commit()
    return mv


def list_model_versions(
    session: Session, principal: Principal, project_id: uuid.UUID
) -> list[ModelVersion]:
    get_project(session, principal, project_id)
    stmt = (
        select(ModelVersion)
        .where(ModelVersion.project_id == project_id)
        .order_by(ModelVersion.created_at.desc())
    )
    return list(session.scalars(stmt))


def production_baseline(
    session: Session, project_id: uuid.UUID
) -> tuple[Release, Evaluation] | None:
    """The release currently serving production, with the evaluation it was released on."""
    dep = session.scalar(
        select(Deployment).where(
            Deployment.project_id == project_id,
            Deployment.environment == "production",
            Deployment.observed_release_id.is_not(None),
        )
    )
    if dep is None:
        return None
    release = session.get(Release, dep.observed_release_id)
    return release, session.get(Evaluation, release.evaluation_id)


def run_gates(
    metrics: dict[str, float], eval_digest: str, baseline: Evaluation | None
) -> dict[str, dict[str, Any]]:
    s = get_settings()
    gates = {
        "min_accuracy": {
            "passed": metrics["accuracy"] >= s.min_accuracy,
            "detail": f"accuracy {metrics['accuracy']:.4f} >= {s.min_accuracy}",
        }
    }
    if baseline is None:
        gates["baseline_regression"] = {
            "passed": True,
            "detail": "no production baseline",
        }
        return gates
    if baseline.dataset_digest != eval_digest:
        gates["baseline_regression"] = {
            "passed": False,
            "detail": "baseline was evaluated on a different dataset; not comparable",
        }
        return gates
    floor = baseline.metrics["accuracy"] - s.max_regression
    gates["baseline_regression"] = {
        "passed": metrics["accuracy"] >= floor,
        "detail": f"accuracy {metrics['accuracy']:.4f} >= baseline "
        f"{baseline.metrics['accuracy']:.4f} - {s.max_regression}",
    }
    return gates


def evaluate_model(
    session: Session, principal: Principal, model_version_id: uuid.UUID
) -> Evaluation:
    mv = get_owned(session, principal, ModelVersion, model_version_id)
    with tempfile.TemporaryDirectory() as tmp:
        model_dir = ml.download_model(mv.model_uri, Path(tmp))
        digest = directory_digest(model_dir)
        if digest != mv.artifact_digest:
            raise deny(
                session,
                principal,
                IntegrityFailure("model artifact digest mismatch"),
                "evaluation.create",
                "model_version",
                mv.id,
                expected=mv.artifact_digest,
                actual=digest,
            )
        metrics = ml.evaluate(model_dir)
    eval_digest = ml.load_dataset().eval_digest
    base = production_baseline(session, mv.project_id)
    gates = run_gates(metrics, eval_digest, base[1] if base else None)
    ev = Evaluation(
        org_id=mv.org_id,
        project_id=mv.project_id,
        model_version_id=mv.id,
        dataset_digest=eval_digest,
        metrics=metrics,
        gates=gates,
        passed=all(g["passed"] for g in gates.values()),
        policy_version=get_settings().policy_version,
        baseline_release_id=base[0].id if base else None,
    )
    session.add(ev)
    session.flush()
    audit.record(
        session, principal, "evaluation.create", "evaluation", ev.id, passed=ev.passed
    )
    session.commit()
    return ev


def list_evaluations(
    session: Session, principal: Principal, project_id: uuid.UUID
) -> list[Evaluation]:
    get_project(session, principal, project_id)
    stmt = (
        select(Evaluation)
        .where(Evaluation.project_id == project_id)
        .order_by(Evaluation.created_at.desc())
    )
    return list(session.scalars(stmt))
