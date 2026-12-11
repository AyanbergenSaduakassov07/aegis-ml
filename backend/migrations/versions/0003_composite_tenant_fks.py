"""composite tenant FKs on deployments, deployment_revisions, evaluations baseline

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_deployments_id_project", "deployments", ["id", "project_id"]
    )
    op.drop_constraint(
        "deployments_observed_release_id_fkey", "deployments", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_deployment_observed_release",
        "deployments",
        "releases",
        ["observed_release_id", "project_id"],
        ["id", "project_id"],
    )
    # 0001 declared this FK with use_alter, which op.create_table silently skips: it never existed.
    op.create_foreign_key(
        "fk_eval_baseline_release",
        "evaluations",
        "releases",
        ["baseline_release_id", "project_id"],
        ["id", "project_id"],
    )
    op.add_column(
        "deployment_revisions", sa.Column("project_id", sa.Uuid(), nullable=True)
    )
    op.execute(
        "UPDATE deployment_revisions r SET project_id = d.project_id"
        " FROM deployments d WHERE d.id = r.deployment_id"
    )
    op.alter_column("deployment_revisions", "project_id", nullable=False)
    op.create_index(
        "ix_deployment_revisions_project_id", "deployment_revisions", ["project_id"]
    )
    for old in (
        "deployment_revisions_deployment_id_fkey",
        "deployment_revisions_release_id_fkey",
    ):
        op.drop_constraint(old, "deployment_revisions", type_="foreignkey")
    op.create_foreign_key(
        "fk_revision_deployment",
        "deployment_revisions",
        "deployments",
        ["deployment_id", "project_id"],
        ["id", "project_id"],
    )
    op.create_foreign_key(
        "fk_revision_release",
        "deployment_revisions",
        "releases",
        ["release_id", "project_id"],
        ["id", "project_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_revision_release", "deployment_revisions", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_revision_deployment", "deployment_revisions", type_="foreignkey"
    )
    op.create_foreign_key(
        None, "deployment_revisions", "releases", ["release_id"], ["id"]
    )
    op.create_foreign_key(
        None, "deployment_revisions", "deployments", ["deployment_id"], ["id"]
    )
    op.drop_index("ix_deployment_revisions_project_id", "deployment_revisions")
    op.drop_column("deployment_revisions", "project_id")
    op.drop_constraint("fk_eval_baseline_release", "evaluations", type_="foreignkey")
    op.drop_constraint(
        "fk_deployment_observed_release", "deployments", type_="foreignkey"
    )
    op.create_foreign_key(
        None, "deployments", "releases", ["observed_release_id"], ["id"]
    )
    op.drop_constraint("uq_deployments_id_project", "deployments", type_="unique")
