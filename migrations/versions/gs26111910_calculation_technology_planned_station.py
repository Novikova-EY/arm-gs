"""Associate station-specific planned technology rows with their station."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION, SCHEMA_RATIONAL_STRUCTURE

revision = "gs26111910"
down_revision = "gs26111909"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "gs_rs_calculation_technologies",
        sa.Column("planned_station_id", sa.Integer(), nullable=True),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_technologies_planned_station_id",
        "gs_rs_calculation_technologies",
        ["planned_station_id"],
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_foreign_key(
        "fk_rs_calculation_technology_planned_station",
        "gs_rs_calculation_technologies",
        "gs_gen_stations",
        ["planned_station_id"],
        ["id"],
        source_schema=SCHEMA_RATIONAL_STRUCTURE,
        referent_schema=SCHEMA_GENERATION,
        ondelete="SET NULL",
    )


def downgrade():
    op.drop_constraint(
        "fk_rs_calculation_technology_planned_station",
        "gs_rs_calculation_technologies",
        schema=SCHEMA_RATIONAL_STRUCTURE,
        type_="foreignkey",
    )
    op.drop_index(
        "ix_gs_rs_calculation_technologies_planned_station_id",
        table_name="gs_rs_calculation_technologies",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.drop_column(
        "gs_rs_calculation_technologies",
        "planned_station_id",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
