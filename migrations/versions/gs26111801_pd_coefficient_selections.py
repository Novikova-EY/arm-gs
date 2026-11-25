"""Record sources of period coefficient snapshots."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_POWER_DEMAND

revision = "gs26111801"
down_revision = "gs26111710"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gs_pd_coefficient_selections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("demand_model_name", sa.String(80), nullable=False),
        sa.Column("demand_row_id", sa.Integer(), nullable=False),
        sa.Column("parameter_key", sa.String(80), nullable=False),
        sa.Column("source", sa.String(24), nullable=False),
        sa.Column("period", sa.String(8), nullable=False),
        sa.Column("base_year", sa.Integer(), nullable=False),
        sa.Column("coefficient", sa.Numeric(25, 6), nullable=True),
        sa.Column("applied_by", sa.String(255)),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("demand_model_name", "demand_row_id", "parameter_key",
                            name="uq_pd_coefficient_selection_cell"),
        schema=SCHEMA_POWER_DEMAND,
    )


def downgrade():
    op.drop_table("gs_pd_coefficient_selections", schema=SCHEMA_POWER_DEMAND)
