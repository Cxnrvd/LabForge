"""Saved states of each topology, for the history drawer."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0004_topology_versions"
down_revision = "0003_catalog_overrides"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "topology_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(), nullable=False, index=True),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False, server_default=""),
        sa.Column("label", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("topology_versions")
