"""Add available power to hydro forecast rows."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION

revision = "gs26112302"
down_revision = "gs26112301"
branch_labels = None
depends_on = None

TABLE_NAME = "gs_gen_prospective_place_hydro_energy_forecasts"


def upgrade():
    op.add_column(
        TABLE_NAME,
        sa.Column("available_power", sa.Numeric(25, 16), nullable=True),
        schema=SCHEMA_GENERATION,
    )


def downgrade():
    op.drop_column(TABLE_NAME, "available_power", schema=SCHEMA_GENERATION)
