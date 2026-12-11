import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from aegis.api import schemas as s
from aegis.auth import CurrentPrincipal
from aegis.config import get_settings
from aegis.db import get_session
from aegis.errors import AegisError
from aegis.services import (
    audit_log,
    deployments,
    gateway,
    lifecycle,
    projects,
    releases,
)

log = logging.getLogger("aegis.api")
DB = Annotated[Session, Depends(get_session)]
api = APIRouter(prefix="/api/v1")


@api.get("/me", response_model=s.MeOut)
def me(p: CurrentPrincipal) -> s.MeOut:
    return s.MeOut(user_id=p.user_id, org_id=p.org_id, role=p.role)


@api.get("/projects", response_model=list[s.ProjectOut])
def list_projects(db: DB, p: CurrentPrincipal):
    return projects.list_projects(db, p)


@api.post("/projects", response_model=s.ProjectOut, status_code=201)
def create_project(body: s.ProjectIn, db: DB, p: CurrentPrincipal):
    return projects.create_project(db, p, body.slug, body.name)


@api.get(
    "/projects/{project_id}/model-versions", response_model=list[s.ModelVersionOut]
)
def list_model_versions(project_id: uuid.UUID, db: DB, p: CurrentPrincipal):
    return lifecycle.list_model_versions(db, p, project_id)


@api.post(
    "/projects/{project_id}/training-runs",
    response_model=s.ModelVersionOut,
    status_code=201,
)
def train(project_id: uuid.UUID, body: s.TrainIn, db: DB, p: CurrentPrincipal):
    return lifecycle.train_model(db, p, project_id, body.model_dump())


@api.post(
    "/model-versions/{model_version_id}/evaluations",
    response_model=s.EvaluationOut,
    status_code=201,
)
def evaluate(model_version_id: uuid.UUID, db: DB, p: CurrentPrincipal):
    return lifecycle.evaluate_model(db, p, model_version_id)


@api.get("/projects/{project_id}/evaluations", response_model=list[s.EvaluationOut])
def list_evaluations(project_id: uuid.UUID, db: DB, p: CurrentPrincipal):
    return lifecycle.list_evaluations(db, p, project_id)


@api.get("/projects/{project_id}/releases", response_model=list[s.ReleaseOut])
def list_releases(project_id: uuid.UUID, db: DB, p: CurrentPrincipal):
    rels = releases.list_releases(db, p, project_id)
    by_release: dict[uuid.UUID, list] = {}
    for a in releases.list_approvals(db, [r.id for r in rels]):
        by_release.setdefault(a.release_id, []).append(s.ApprovalOut.model_validate(a))
    return [
        s.ReleaseOut.model_validate(r).model_copy(
            update={"approvals": by_release.get(r.id, [])}
        )
        for r in rels
    ]


@api.post(
    "/projects/{project_id}/releases", response_model=s.ReleaseOut, status_code=201
)
def create_release(
    project_id: uuid.UUID, body: s.ReleaseIn, db: DB, p: CurrentPrincipal
):
    return releases.create_release(db, p, project_id, body.evaluation_id)


@api.post(
    "/releases/{release_id}/approvals", response_model=s.ApprovalOut, status_code=201
)
def approve(release_id: uuid.UUID, body: s.ApproveIn, db: DB, p: CurrentPrincipal):
    return releases.approve_release(db, p, release_id, body.environment)


@api.get("/projects/{project_id}/deployments", response_model=list[s.DeploymentOut])
def list_deployments(project_id: uuid.UUID, db: DB, p: CurrentPrincipal):
    return deployments.list_deployments(db, p, project_id)


@api.post("/projects/{project_id}/deployments", response_model=s.DeploymentOut)
def deploy(project_id: uuid.UUID, body: s.DeployIn, db: DB, p: CurrentPrincipal):
    return deployments.deploy_release(
        db, p, project_id, body.release_id, body.environment
    )


@api.get("/deployments/{deployment_id}/revisions", response_model=list[s.RevisionOut])
def list_revisions(deployment_id: uuid.UUID, db: DB, p: CurrentPrincipal):
    return deployments.list_revisions(db, p, deployment_id)


@api.post(
    "/projects/{project_id}/environments/{environment}/predict",
    response_model=s.PredictOut,
)
def predict(
    project_id: uuid.UUID,
    environment: s.Environment,
    body: s.PredictIn,
    db: DB,
    p: CurrentPrincipal,
):
    return gateway.predict(db, p, project_id, environment, body.instances)


@api.get("/audit-events", response_model=list[s.AuditEventOut])
def list_audit(
    db: DB, p: CurrentPrincipal, limit: Annotated[int, Query(ge=1, le=500)] = 100
):
    return audit_log.list_events(db, p, limit)


def create_app() -> FastAPI:
    app = FastAPI(title="AEGIS ML", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(AegisError)
    def aegis_error(_: Request, exc: AegisError) -> JSONResponse:
        if exc.status_code >= 500:
            log.warning("upstream failure: %s", exc)
        return JSONResponse(
            {"detail": str(exc), "type": type(exc).__name__},
            status_code=exc.status_code,
        )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(api)
    return app


app = create_app()
