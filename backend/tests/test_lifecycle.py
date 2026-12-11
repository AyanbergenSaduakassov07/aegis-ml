"""Release governance against real Postgres + real MLflow (no serving processes)."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from aegis.config import get_settings
from aegis.db import get_engine
from tests.conftest import DEGRADED, GOOD, approved_release, train_and_evaluate


def audit_actions(actor, outcome: str | None = None) -> list[str]:
    events = actor.get("/audit-events").json()
    return [e["action"] for e in events if outcome is None or e["outcome"] == outcome]


def test_good_model_passes_gates_and_release_binds_digests(org_a, project_a) -> None:
    mv, ev = train_and_evaluate(org_a["member"], project_a, GOOD)
    assert ev["passed"] and ev["metrics"]["accuracy"] >= get_settings().min_accuracy
    rel = (
        org_a["member"]
        .post(f"/projects/{project_a}/releases", json={"evaluation_id": ev["id"]})
        .json()
    )
    m = rel["manifest"]
    assert m["model"]["artifact_digest"] == mv["artifact_digest"]
    assert m["data"]["evaluation_dataset_digest"] == ev["dataset_digest"]
    assert m["policy"]["version"] == get_settings().policy_version
    assert rel["manifest_digest"].startswith("sha256:")


def test_degraded_model_is_rejected_and_denial_audited(org_a, project_a) -> None:
    _, ev = train_and_evaluate(org_a["member"], project_a, DEGRADED)
    assert not ev["passed"] and not ev["gates"]["min_accuracy"]["passed"]
    r = org_a["member"].post(
        f"/projects/{project_a}/releases", json={"evaluation_id": ev["id"]}
    )
    assert r.status_code == 409 and "min_accuracy" in r.json()["detail"]
    assert "release.create" in audit_actions(org_a["admin"], "denied")


def test_approval_requires_role_and_separation_of_duties(org_a, project_a) -> None:
    _, ev = train_and_evaluate(org_a["approver"], project_a, GOOD)
    rel = (
        org_a["approver"]
        .post(f"/projects/{project_a}/releases", json={"evaluation_id": ev["id"]})
        .json()
    )
    body = {"environment": "production"}
    assert (
        org_a["member"].post(f"/releases/{rel['id']}/approvals", json=body).status_code
        == 403
    )
    assert (
        org_a["approver"]
        .post(f"/releases/{rel['id']}/approvals", json=body)
        .status_code
        == 403
    )
    assert (
        org_a["admin"].post(f"/releases/{rel['id']}/approvals", json=body).status_code
        == 201
    )
    assert (
        org_a["admin"].post(f"/releases/{rel['id']}/approvals", json=body).status_code
        == 409
    )


def test_deploy_without_approval_for_that_environment_is_denied(
    org_a, project_a
) -> None:
    rel = approved_release(org_a, project_a, env="staging")
    r = org_a["member"].post(
        f"/projects/{project_a}/deployments",
        json={"release_id": rel["id"], "environment": "production"},
    )
    assert r.status_code == 409 and "not approved for production" in r.json()["detail"]


def test_policy_change_invalidates_existing_approval(
    org_a, project_a, monkeypatch
) -> None:
    rel = approved_release(org_a, project_a)
    monkeypatch.setattr(get_settings(), "policy_version", "2099-01-01.1")
    r = org_a["member"].post(
        f"/projects/{project_a}/deployments",
        json={"release_id": rel["id"], "environment": "staging"},
    )
    assert r.status_code == 409 and "approval invalidated" in r.json()["detail"]
    assert "deployment.verify" in audit_actions(org_a["admin"], "denied")


def test_tampered_artifact_blocks_deployment(org_a, project_a) -> None:
    rel = approved_release(org_a, project_a)
    run_id = rel["manifest"]["model"]["run_id"]
    store = Path(get_settings().data_dir, "mlartifacts")
    targets = [
        mlmodel.parent / "model.skops"
        for mlmodel in store.rglob("MLmodel")
        if f"run_id: {run_id}" in mlmodel.read_text()
    ]
    assert len(targets) == 1, targets
    targets[0].write_bytes(targets[0].read_bytes() + b"\x00")  # one appended byte
    r = org_a["member"].post(
        f"/projects/{project_a}/deployments",
        json={"release_id": rel["id"], "environment": "staging"},
    )
    assert r.status_code == 409 and r.json()["type"] == "IntegrityFailure"


def test_cross_tenant_access_is_indistinguishable_from_missing(
    org_a, org_b, project_a
) -> None:
    mv, ev = train_and_evaluate(org_a["member"], project_a, GOOD)
    assert org_b.get(f"/projects/{project_a}/model-versions").status_code == 404
    assert org_b.post(f"/model-versions/{mv['id']}/evaluations").status_code == 404
    assert (
        org_b.post(
            f"/projects/{project_a}/releases", json={"evaluation_id": ev["id"]}
        ).status_code
        == 404
    )
    own = org_b.post("/projects", json={"slug": "mine", "name": "Mine"}).json()
    # B cannot release A's evaluation into B's own project
    assert (
        org_b.post(
            f"/projects/{own['id']}/releases", json={"evaluation_id": ev["id"]}
        ).status_code
        == 404
    )
    assert org_b.get(f"/projects/{uuid.uuid4()}/model-versions").status_code == 404
    assert all(p["id"] != project_a for p in org_b.get("/projects").json())


def test_database_rejects_cross_org_child_rows(org_a, org_b, project_a) -> None:
    """Composite FK: even a buggy service cannot attach org B's row to org A's project."""
    org_b_id = org_b.get("/me").json()["org_id"]
    user_id = org_b.get("/me").json()["user_id"]
    with pytest.raises(DBAPIError, match="fk_mv_project"), get_engine().begin() as conn:
        conn.execute(
            text(
                "INSERT INTO model_versions (id, org_id, project_id, mlflow_model_name, mlflow_version,"
                " mlflow_run_id, model_uri, artifact_digest, dataset_digest, training_config, created_by)"
                " VALUES (:id, :org, :proj, 'x', '1', 'r', 'u', 'd', 'd', '{}', :user)"
            ),
            {"id": uuid.uuid4(), "org": org_b_id, "proj": project_a, "user": user_id},
        )


def test_release_and_audit_rows_are_immutable_in_database(org_a, project_a) -> None:
    rel = approved_release(org_a, project_a)
    statements = [
        (
            "UPDATE releases SET manifest = '{}'::jsonb WHERE id = :id",
            {"id": rel["id"]},
        ),
        ("DELETE FROM releases WHERE id = :id", {"id": rel["id"]}),
        (
            "UPDATE approvals SET manifest_digest = 'x' WHERE release_id = :id",
            {"id": rel["id"]},
        ),
        ("DELETE FROM audit_events", {}),
    ]
    for sql, params in statements:
        with (
            pytest.raises(DBAPIError, match="immutable table"),
            get_engine().begin() as conn,
        ):
            conn.execute(text(sql), params)


def test_unauthenticated_requests_are_rejected(client) -> None:
    assert client.get("/api/v1/projects").status_code == 401
    assert (
        client.get(
            "/api/v1/projects", headers={"Authorization": "Bearer aegis_wrong"}
        ).status_code
        == 401
    )


def test_release_from_old_policy_cannot_be_approved_or_deployed(
    org_a, project_a, monkeypatch
) -> None:
    _, ev = train_and_evaluate(org_a["member"], project_a, GOOD)
    rel = (
        org_a["member"]
        .post(f"/projects/{project_a}/releases", json={"evaluation_id": ev["id"]})
        .json()
    )
    monkeypatch.setattr(get_settings(), "policy_version", "2099-01-01.1")
    r = org_a["approver"].post(
        f"/releases/{rel['id']}/approvals", json={"environment": "staging"}
    )
    assert r.status_code == 409 and "policy" in r.json()["detail"]
