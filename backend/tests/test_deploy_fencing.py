"""Deploy concurrency paths with a fake provider (no serving processes)."""

from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy import text

from aegis.db import get_engine
from aegis.errors import ProviderError
from aegis.providers.base import DeploymentSpec, ObservedDeployment
from aegis.services import deployments
from tests.conftest import approved_release


@dataclass
class FakeProvider:
    name: str = "fake"
    on_apply: Any = None
    deleted: list[dict] = field(default_factory=list)

    def apply(self, spec: DeploymentSpec, previous: dict | None) -> ObservedDeployment:
        if self.on_apply:
            self.on_apply(spec)
        ref = {"name": spec.name}
        return ObservedDeployment(True, "http://127.0.0.1:1", ref, "ok")

    def observe(self, ref: dict) -> ObservedDeployment:
        return ObservedDeployment(bool(ref), "http://127.0.0.1:1", ref)

    def delete(self, ref: dict) -> None:
        self.deleted.append(ref)


@pytest.fixture
def fake(monkeypatch) -> FakeProvider:
    provider = FakeProvider()
    monkeypatch.setattr(deployments, "get_provider", lambda: provider)
    return provider


def _db(sql: str, **params):
    with get_engine().begin() as conn:
        result = conn.execute(text(sql), params)
        return result.all() if result.returns_rows else None


def _deploy(org, project_id, release_id):
    return org["member"].post(
        f"/projects/{project_id}/deployments",
        json={"release_id": release_id, "environment": "staging"},
    )


def test_superseded_apply_does_not_overwrite_newer_revision(
    org_a, project_a, fake
) -> None:
    rel = approved_release(org_a, project_a)
    # While our apply runs, another request takes over the deployment (revision bump).
    fake.on_apply = lambda spec: _db(
        "UPDATE deployments SET revision = revision + 1 WHERE id = :id",
        id=spec.deployment_id,
    )
    _deploy(org_a, project_a, rel["id"])
    (observed,) = _db("SELECT observed_release_id FROM deployments")
    assert observed[0] is None, "stale apply overwrote the newer revision's state"
    assert _db("SELECT status FROM deployment_revisions") == [("superseded",)]
    assert len(fake.deleted) == 1, "superseded process must be stopped"


def test_provider_exception_marks_failed_and_audits(org_a, project_a, fake) -> None:
    rel = approved_release(org_a, project_a)

    def boom(spec):
        raise ProviderError("import failed")

    fake.on_apply = boom
    r = _deploy(org_a, project_a, rel["id"])
    assert r.status_code == 502
    assert _db("SELECT status FROM deployments") == [("failed",)]
    assert _db("SELECT status FROM deployment_revisions") == [("failed",)]
    events = org_a["admin"].get("/audit-events").json()
    assert any(
        e["action"] == "deployment.apply" and e["outcome"] == "failed" for e in events
    )
    # environment is not wedged: a retry proceeds immediately
    fake.on_apply = None
    assert _deploy(org_a, project_a, rel["id"]).json()["status"] == "ready"


def test_in_progress_deploy_conflict_is_audited(org_a, project_a, fake) -> None:
    rel = approved_release(org_a, project_a)
    assert _deploy(org_a, project_a, rel["id"]).status_code == 200
    _db("UPDATE deployments SET status = 'pending', updated_at = now()")
    r = _deploy(org_a, project_a, rel["id"])
    assert r.status_code == 409 and "in progress" in r.json()["detail"]
    events = org_a["admin"].get("/audit-events").json()
    assert any(
        e["action"] == "deployment.desired" and e["outcome"] == "denied" for e in events
    )
