"""Store separate LCOE parameter values for PГУ power ranges."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION

revision = "gs26112305"
down_revision = "gs26112304"
branch_labels = None
depends_on = None

TABLE_NAME = "gs_gen_lcoe_calculation_parameters"
NO_ZONE_INDEX = "uq_gen_lcoe_calculation_parameter_cell_version_no_zone"
ZONE_INDEX = "uq_gen_lcoe_calculation_parameter_cell_version_zone"


def _create_indexes():
    op.create_index(
        NO_ZONE_INDEX,
        TABLE_NAME,
        ["source_row", "source_column", "power_range", "database_version_id"],
        unique=True,
        schema=SCHEMA_GENERATION,
        postgresql_where=sa.text("energy_zone_id IS NULL"),
    )
    op.create_index(
        ZONE_INDEX,
        TABLE_NAME,
        ["source_row", "source_column", "energy_zone_id", "power_range", "database_version_id"],
        unique=True,
        schema=SCHEMA_GENERATION,
        postgresql_where=sa.text("energy_zone_id IS NOT NULL"),
    )


def upgrade():
    op.drop_index(ZONE_INDEX, table_name=TABLE_NAME, schema=SCHEMA_GENERATION)
    op.drop_index(NO_ZONE_INDEX, table_name=TABLE_NAME, schema=SCHEMA_GENERATION)
    op.add_column(
        TABLE_NAME,
        sa.Column("power_range", sa.String(length=8), nullable=False, server_default=""),
        schema=SCHEMA_GENERATION,
    )
    _create_indexes()


def downgrade():
    table = sa.table(
        TABLE_NAME,
        sa.column("power_range", sa.String(length=8)),
        schema=SCHEMA_GENERATION,
    )
    has_power_range_values = op.get_bind().execute(
        sa.select(sa.literal(1))
        .select_from(table)
        .where(table.c.power_range != "")
        .limit(1)
    ).first()
    if has_power_range_values:
        raise RuntimeError("Cannot downgrade while PГУ power-range parameter values exist.")

    op.drop_index(ZONE_INDEX, table_name=TABLE_NAME, schema=SCHEMA_GENERATION)
    op.drop_index(NO_ZONE_INDEX, table_name=TABLE_NAME, schema=SCHEMA_GENERATION)
    op.drop_column(TABLE_NAME, "power_range", schema=SCHEMA_GENERATION)
    op.create_index(
        NO_ZONE_INDEX,
        TABLE_NAME,
        ["source_row", "source_column", "database_version_id"],
        unique=True,
        schema=SCHEMA_GENERATION,
        postgresql_where=sa.text("energy_zone_id IS NULL"),
    )
    op.create_index(
        ZONE_INDEX,
        TABLE_NAME,
        ["source_row", "source_column", "energy_zone_id", "database_version_id"],
        unique=True,
        schema=SCHEMA_GENERATION,
        postgresql_where=sa.text("energy_zone_id IS NOT NULL"),
    )
