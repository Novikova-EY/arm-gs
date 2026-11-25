"""Allow LCOE parameter cells to be stored per energy zone."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION, SCHEMA_REFDATA

revision = "gs26112304"
down_revision = "gs26112303"
branch_labels = None
depends_on = None

TABLE_NAME = "gs_gen_lcoe_calculation_parameters"
NO_ZONE_INDEX = "uq_gen_lcoe_calculation_parameter_cell_version_no_zone"
ZONE_INDEX = "uq_gen_lcoe_calculation_parameter_cell_version_zone"


def upgrade():
    op.drop_constraint(
        "uq_gen_lcoe_calculation_parameter_cell_version",
        TABLE_NAME,
        schema=SCHEMA_GENERATION,
        type_="unique",
    )
    op.add_column(
        TABLE_NAME,
        sa.Column("energy_zone_id", sa.Integer(), nullable=True),
        schema=SCHEMA_GENERATION,
    )
    op.create_foreign_key(
        "fk_gen_lcoe_calculation_parameter_energy_zone",
        TABLE_NAME,
        "gs_sys_energy_zones",
        ["energy_zone_id"],
        ["id"],
        source_schema=SCHEMA_GENERATION,
        referent_schema=SCHEMA_REFDATA,
        ondelete="RESTRICT",
    )
    op.create_index(
        NO_ZONE_INDEX,
        TABLE_NAME,
        ["source_row", "source_column", "database_version_id"],
        unique=True,
        schema=SCHEMA_GENERATION,
        postgresql_where=sa.text("energy_zone_id IS NULL"),
    )
    op.create_index(
        "ix_gs_gen_lcoe_calculation_parameters_energy_zone_id",
        TABLE_NAME,
        ["energy_zone_id"],
        schema=SCHEMA_GENERATION,
    )
    op.create_index(
        ZONE_INDEX,
        TABLE_NAME,
        ["source_row", "source_column", "energy_zone_id", "database_version_id"],
        unique=True,
        schema=SCHEMA_GENERATION,
        postgresql_where=sa.text("energy_zone_id IS NOT NULL"),
    )


def downgrade():
    table = sa.table(
        TABLE_NAME,
        sa.column("energy_zone_id", sa.Integer()),
        schema=SCHEMA_GENERATION,
    )
    has_zone_values = op.get_bind().execute(
        sa.select(sa.literal(1)).select_from(table).where(table.c.energy_zone_id.is_not(None)).limit(1)
    ).first()
    if has_zone_values:
        raise RuntimeError("Cannot downgrade while energy-zone parameter values exist.")

    op.drop_index(ZONE_INDEX, table_name=TABLE_NAME, schema=SCHEMA_GENERATION)
    op.drop_index(NO_ZONE_INDEX, table_name=TABLE_NAME, schema=SCHEMA_GENERATION)
    op.drop_index(
        "ix_gs_gen_lcoe_calculation_parameters_energy_zone_id",
        table_name=TABLE_NAME,
        schema=SCHEMA_GENERATION,
    )
    op.drop_constraint(
        "fk_gen_lcoe_calculation_parameter_energy_zone",
        TABLE_NAME,
        schema=SCHEMA_GENERATION,
        type_="foreignkey",
    )
    op.drop_column(TABLE_NAME, "energy_zone_id", schema=SCHEMA_GENERATION)
    op.create_unique_constraint(
        "uq_gen_lcoe_calculation_parameter_cell_version",
        TABLE_NAME,
        ["source_row", "source_column", "database_version_id"],
        schema=SCHEMA_GENERATION,
    )
