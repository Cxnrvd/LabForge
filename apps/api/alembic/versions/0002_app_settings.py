"""app_settings, one row of workspace settings

Revision ID: 0002_app_settings
Revises: 0001_initial
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0002_app_settings"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_name", sa.String(), nullable=False, server_default=""),
        sa.Column("profile_initials", sa.String(), nullable=True),
        sa.Column("workspace_name", sa.String(), nullable=False, server_default="My workspace"),
        sa.Column("network_defaults", sa.JSON(), nullable=False),
        sa.Column("credential_defaults", sa.JSON(), nullable=False),
        sa.Column("nvd_api_key", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("app_settings")
