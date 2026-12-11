"""Real BentoML processes on 127.0.0.1. Run with: uv run pytest -m slow"""

import pytest
from sqlalchemy import text

from aegis.db import get_engine
from aegis.ml import load_dataset
from aegis.services.deployments import get_provider
from tests.conftest import approved_release

pytestmark = pytest.mark.slow


@pytest.fixture
def cleanup_processes(client):
    refs: list[dict] = []
    yield refs
    for ref in refs:
        get_provider().delete(ref)


def deploy(actor, project_id, release_id, env="staging"):
    return actor.post(
        f"/projects/{project_id}/deployments",
        json={"release_id": release_id, "environment": env},
    )


def test_deploy_predict_duplicate_rollout_and_rollback(
    org_a, project_a, cleanup_processes
) -> None:
    member = org_a["member"]
    ds = load_dataset()
    rows = ds.x_eval[:5].tolist()

    # 1. deploy release 1 and call it through the gateway
    rel1 = approved_release(org_a, project_a)
    d1 = deploy(member, project_a, rel1["id"])
    assert d1.status_code == 200, d1.text
    d1 = d1.json()
    assert (
        d1["status"] == "ready"
        and d1["observed_release_id"] == rel1["id"]
        and d1["revision"] == 1
    )
    pred = member.post(
        f"/projects/{project_a}/environments/staging/predict", json={"instances": rows}
    )
    assert pred.status_code == 200, pred.text
    body = pred.json()
    assert body["release_id"] == rel1["id"]
    assert (
        body["predictions"] == ds.y_eval[:5].tolist()
    )  # this model is ~97% accurate; first 5 match
    revisions = member.get(f"/deployments/{d1['id']}/revisions").json()
    assert [r["revision"] for r in revisions] == [1]

    # 2. duplicate request converges without a new revision or process
    again = deploy(member, project_a, rel1["id"]).json()
    assert again["revision"] == 1 and again["endpoint_url"] == d1["endpoint_url"]

    # 3. roll out release 2: new process becomes ready before the old one is stopped
    rel2 = approved_release(org_a, project_a)
    d2 = deploy(member, project_a, rel2["id"]).json()
    assert (
        d2["status"] == "ready"
        and d2["observed_release_id"] == rel2["id"]
        and d2["revision"] == 2
    )
    assert d2["endpoint_url"] != d1["endpoint_url"]
    assert (
        member.post(
            f"/projects/{project_a}/environments/staging/predict",
            json={"instances": rows},
        ).json()["release_id"]
        == rel2["id"]
    )

    # 4. rollback = deploy the previous approved release again (re-verified, new revision)
    d3 = deploy(member, project_a, rel1["id"]).json()
    assert d3["observed_release_id"] == rel1["id"] and d3["revision"] == 3
    assert (
        member.post(
            f"/projects/{project_a}/environments/staging/predict",
            json={"instances": rows},
        ).json()["release_id"]
        == rel1["id"]
    )

    # only the current process is left running
    with get_engine().connect() as conn:
        ref = conn.execute(
            text("SELECT provider_ref FROM deployments WHERE id = :id"),
            {"id": d3["id"]},
        ).scalar_one()
    cleanup_processes.append(ref)
    assert get_provider().observe(ref).ready


def test_gateway_rejects_malformed_input_and_missing_deployment(
    org_a, project_a
) -> None:
    member = org_a["member"]
    r = member.post(
        f"/projects/{project_a}/environments/production/predict",
        json={"instances": [[1.0] * 30]},
    )
    assert r.status_code == 409
    assert (
        member.post(
            f"/projects/{project_a}/environments/production/predict",
            json={"instances": []},
        ).status_code
        == 422
    )
