"""Store editable LCOE calculation parameter cells per database version."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION, SCHEMA_REFDATA

revision = "gs26111902"
down_revision = "gs26111901"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gs_gen_lcoe_calculation_parameters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("source_column", sa.Integer(), nullable=False),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["database_version_id"],
            [f"{SCHEMA_REFDATA}.gs_sys_database_versions.id"],
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "source_row",
            "source_column",
            "database_version_id",
            name="uq_gen_lcoe_calculation_parameter_cell_version",
        ),
        schema=SCHEMA_GENERATION,
    )
    op.create_index(
        "ix_gs_gen_lcoe_calculation_parameters_database_version_id",
        "gs_gen_lcoe_calculation_parameters",
        ["database_version_id"],
        schema=SCHEMA_GENERATION,
    )


def downgrade():
    op.drop_table("gs_gen_lcoe_calculation_parameters", schema=SCHEMA_GENERATION)
