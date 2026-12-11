"""Aegis Gateway (Phase 1): authenticated, tenant-scoped inference routing with timeouts."""

import time
import uuid
from functools import lru_cache
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from aegis.auth import Principal
from aegis.config import get_settings
from aegis.errors import Conflict
from aegis.models import Deployment
from aegis.providers.base import InferenceClient
from aegis.providers.local_bento import HttpInferenceClient
from aegis.services.common import get_project


@lru_cache
def get_inference_client() -> InferenceClient:
    return HttpInferenceClient()


def predict(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    environment: str,
    instances: list[list[float]],
) -> dict[str, Any]:
    get_project(session, principal, project_id)
    dep = session.scalar(
        select(Deployment).where(
            Deployment.project_id == project_id, Deployment.environment == environment
        )
    )
    if dep is None or dep.observed_release_id is None or dep.endpoint_url is None:
        raise Conflict(f"no serving deployment in {environment}")
    started = time.perf_counter()
    result = get_inference_client().predict(
        dep.endpoint_url, {"instances": instances}, get_settings().gateway_timeout_s
    )
    return {
        "predictions": result["predictions"],
        "release_id": str(dep.observed_release_id),
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
    }
