"""Provider contracts.

DeploymentProvider (control plane → infrastructure) is deliberately separate from
InferenceClient (gateway → running model): a Kubernetes provider and an Azure Container
Apps provider deploy differently but can share one inference client, and an LLM
provider (LiteLLM) has inference but no Aegis-managed deployment at all.

Contract rules for every DeploymentProvider implementation:
- apply() is idempotent for the same spec.name + spec.manifest_digest: repeating it must
  converge to the same observed state without duplicating infrastructure.
- Names are deterministic (derived from deployment id + manifest digest), never random,
  so a retry after an ambiguous failure finds what the first attempt created.
- apply() must not tear down the previous revision until the new one is ready.
"""

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class DeploymentSpec:
    deployment_id: uuid.UUID
    release_id: uuid.UUID
    manifest_digest: str
    model_dir: Path  # verified local copy of the model artifact
    entrypoint: str

    @property
    def name(self) -> str:
        return f"aegis-{self.deployment_id.hex[:12]}-{self.manifest_digest[7:19]}"


@dataclass(frozen=True)
class ObservedDeployment:
    ready: bool
    endpoint_url: str | None
    provider_ref: dict[str, Any] = field(default_factory=dict)
    message: str | None = None


class DeploymentProvider(Protocol):
    name: str

    def apply(
        self, spec: DeploymentSpec, previous: dict[str, Any] | None
    ) -> ObservedDeployment: ...

    def observe(self, provider_ref: dict[str, Any]) -> ObservedDeployment: ...

    def delete(self, provider_ref: dict[str, Any]) -> None: ...


class InferenceClient(Protocol):
    def predict(
        self, endpoint_url: str, payload: dict[str, Any], timeout_s: float
    ) -> dict[str, Any]: ...
