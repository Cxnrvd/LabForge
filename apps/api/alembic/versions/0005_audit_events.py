"""Audit log: who did what, and when."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0005_audit_events"
down_revision = "0004_topology_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False, index=True),
        sa.Column("action", sa.String(), nullable=False, index=True),
        sa.Column("target", sa.String(), nullable=False, server_default=""),
        sa.Column("details", sa.String(), nullable=False, server_default=""),
        sa.Column("lab_id", sa.Integer(), nullable=True, index=True),
        sa.Column("source_ip", sa.String(), nullable=False, server_default=""),
        sa.Column("extra_json", sa.Text(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_table("audit_events")
