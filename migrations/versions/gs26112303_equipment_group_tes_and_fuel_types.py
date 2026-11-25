"""Add TES category and main fuel type to equipment groups."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26112303"
down_revision = "gs26112302"
branch_labels = None
depends_on = None

TABLE_NAME = "gs_sys_equipment_groups"


def upgrade():
    op.add_column(
        TABLE_NAME,
        sa.Column("tes_type", sa.String(length=20), nullable=True),
        schema=SCHEMA_REFDATA,
    )
    op.add_column(
        TABLE_NAME,
        sa.Column("main_fuel_type", sa.String(length=20), nullable=True),
        schema=SCHEMA_REFDATA,
    )


def downgrade():
    op.drop_column(TABLE_NAME, "main_fuel_type", schema=SCHEMA_REFDATA)
    op.drop_column(TABLE_NAME, "tes_type", schema=SCHEMA_REFDATA)
