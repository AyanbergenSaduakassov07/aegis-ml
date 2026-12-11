import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Environment = Literal["staging", "production"]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class MeOut(Out):
    user_id: uuid.UUID
    org_id: uuid.UUID
    role: str


class ProjectIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")
    name: str = Field(min_length=1, max_length=200)


class ProjectOut(Out):
    id: uuid.UUID
    slug: str
    name: str
    created_at: datetime


class TrainIn(BaseModel):
    """Logistic-regression hyperparameters for the reference workload."""

    C: float = Field(1.0, gt=0, le=1e4)
    max_iter: int = Field(500, ge=10, le=10_000)


class ModelVersionOut(Out):
    id: uuid.UUID
    project_id: uuid.UUID
    mlflow_model_name: str
    mlflow_version: str
    mlflow_run_id: str
    model_uri: str
    artifact_digest: str
    dataset_digest: str
    training_config: dict[str, Any]
    created_at: datetime


class EvaluationOut(Out):
    id: uuid.UUID
    model_version_id: uuid.UUID
    dataset_digest: str
    metrics: dict[str, Any]
    gates: dict[str, Any]
    passed: bool
    policy_version: str
    baseline_release_id: uuid.UUID | None
    created_at: datetime


class ReleaseIn(BaseModel):
    evaluation_id: uuid.UUID


class ApprovalOut(Out):
    id: uuid.UUID
    release_id: uuid.UUID
    environment: str
    manifest_digest: str
    policy_version: str
    approver_id: uuid.UUID
    created_at: datetime


class ReleaseOut(Out):
    id: uuid.UUID
    model_version_id: uuid.UUID
    evaluation_id: uuid.UUID
    manifest: dict[str, Any]
    manifest_digest: str
    created_by: uuid.UUID
    created_at: datetime
    approvals: list[ApprovalOut] = []


class ApproveIn(BaseModel):
    environment: Environment


class DeployIn(BaseModel):
    release_id: uuid.UUID
    environment: Environment


class DeploymentOut(Out):
    id: uuid.UUID
    environment: str
    provider: str
    desired_release_id: uuid.UUID
    observed_release_id: uuid.UUID | None
    status: str
    endpoint_url: str | None
    revision: int
    message: str | None
    updated_at: datetime


class RevisionOut(Out):
    revision: int
    release_id: uuid.UUID
    status: str
    message: str | None
    created_at: datetime


class PredictIn(BaseModel):
    instances: list[list[float]] = Field(min_length=1, max_length=1000)


class PredictOut(BaseModel):
    predictions: list[Any]
    release_id: uuid.UUID
    latency_ms: float


class AuditEventOut(Out):
    id: int
    actor_id: uuid.UUID | None
    action: str
    subject_type: str
    subject_id: str
    outcome: str
    data: dict[str, Any]
    created_at: datetime
