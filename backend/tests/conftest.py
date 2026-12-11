import os
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass

_DATA = tempfile.mkdtemp(prefix="aegis-test-")
os.environ["AEGIS_DATABASE_URL"] = os.environ.get(
    "AEGIS_TEST_DATABASE_URL",
    "postgresql+psycopg://aegis:aegis-dev-only@127.0.0.1:55432/aegis_test",
)
os.environ["AEGIS_DATA_DIR"] = _DATA
os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from aegis.api.app import app
from aegis.cli import bootstrap
from aegis.db import get_engine
from aegis.models import Base

GOOD = {"C": 1.0, "max_iter": 500}
DEGRADED = {"C": 1e-6, "max_iter": 500}  # over-regularised: predicts the majority class


@dataclass
class Actor:
    client: TestClient
    key: str

    def __getattr__(self, method: str):
        def call(path: str, **kw):
            headers = {"Authorization": f"Bearer {self.key}"}
            return getattr(self.client, method)(f"/api/v1{path}", headers=headers, **kw)

        return call


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with (
        get_engine().begin() as conn
    ):  # TRUNCATE bypasses the row-level immutability triggers
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def org_a(client: TestClient) -> dict[str, Actor]:
    return {
        role: Actor(client, bootstrap("org-a", f"{role}@a.test", role))
        for role in ("admin", "member", "approver")
    }


@pytest.fixture
def org_b(client: TestClient) -> Actor:
    return Actor(client, bootstrap("org-b", "admin@b.test", "admin"))


@pytest.fixture
def project_a(org_a) -> str:
    r = org_a["admin"].post("/projects", json={"slug": "churn", "name": "Churn"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def train_and_evaluate(
    actor: Actor, project_id: str, config: dict
) -> tuple[dict, dict]:
    mv = actor.post(f"/projects/{project_id}/training-runs", json=config)
    assert mv.status_code == 201, mv.text
    ev = actor.post(f"/model-versions/{mv.json()['id']}/evaluations")
    assert ev.status_code == 201, ev.text
    return mv.json(), ev.json()


def approved_release(
    org: dict[str, Actor], project_id: str, env: str = "staging"
) -> dict:
    _, ev = train_and_evaluate(org["member"], project_id, GOOD)
    rel = org["member"].post(
        f"/projects/{project_id}/releases", json={"evaluation_id": ev["id"]}
    )
    assert rel.status_code == 201, rel.text
    ap = org["approver"].post(
        f"/releases/{rel.json()['id']}/approvals", json={"environment": env}
    )
    assert ap.status_code == 201, ap.text
    return rel.json()
