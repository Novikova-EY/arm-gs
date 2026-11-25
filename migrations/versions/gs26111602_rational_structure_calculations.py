"""Add rational-structure calculation records and optimization parameters."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_RATIONAL_STRUCTURE

revision = "gs26111602"
down_revision = "gs26111601"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gs_rs_calculations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("calculation_date", sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("database_version_id", "number", name="uq_rs_calculation_version_number"),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculations_database_version_id",
        "gs_rs_calculations",
        ["database_version_id"],
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_table(
        "gs_rs_calculation_parameters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("calculation_id", sa.Integer(), nullable=False),
        sa.Column("parameter_key", sa.String(length=80), nullable=False),
        sa.Column("value", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["calculation_id"], [f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id"],
            name="fk_rs_calculation_parameter_calculation", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("calculation_id", "parameter_key", name="uq_rs_calculation_parameter_key"),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_parameters_calculation_id",
        "gs_rs_calculation_parameters",
        ["calculation_id"],
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )


def downgrade():
    op.drop_index(
        "ix_gs_rs_calculation_parameters_calculation_id",
        table_name="gs_rs_calculation_parameters",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.drop_table("gs_rs_calculation_parameters", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_index(
        "ix_gs_rs_calculations_database_version_id",
        table_name="gs_rs_calculations",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.drop_table("gs_rs_calculations", schema=SCHEMA_RATIONAL_STRUCTURE)
