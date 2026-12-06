"""catalog_overrides, per vendor hide and pinned image

Revision ID: 0003_catalog_overrides
Revises: 0002_app_settings
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0003_catalog_overrides"
down_revision = "0002_app_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "catalog_overrides",
        sa.Column("vendor_id", sa.String(length=64), primary_key=True),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pinned_image", sa.String(length=256), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("catalog_overrides")
