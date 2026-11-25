"""Add editable functional and energy-zone calculation tables."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_RATIONAL_STRUCTURE

revision = "gs26111701"
down_revision = "gs26111602"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gs_rs_calculation_functionals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("calculation_id", sa.Integer(), nullable=False),
        sa.Column("functional_number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("unit", sa.String(length=80), nullable=False),
        sa.Column("maximum", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["calculation_id"], [f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id"],
            name="fk_rs_calculation_functional_calculation", ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "calculation_id", "functional_number", name="uq_rs_calculation_functional_number",
        ),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_functionals_calculation_id",
        "gs_rs_calculation_functionals",
        ["calculation_id"],
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_table(
        "gs_rs_calculation_zones",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("calculation_id", sa.Integer(), nullable=False),
        sa.Column("zone_number", sa.String(length=256), nullable=False),
        sa.Column("damage_price", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("slope", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("forward_limit", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("reverse_limit", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["calculation_id"], [f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id"],
            name="fk_rs_calculation_zone_calculation", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("calculation_id", "zone_number", name="uq_rs_calculation_zone_number"),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_zones_calculation_id",
        "gs_rs_calculation_zones",
        ["calculation_id"],
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )


def downgrade():
    op.drop_index(
        "ix_gs_rs_calculation_zones_calculation_id",
        table_name="gs_rs_calculation_zones",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.drop_table("gs_rs_calculation_zones", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_index(
        "ix_gs_rs_calculation_functionals_calculation_id",
        table_name="gs_rs_calculation_functionals",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.drop_table("gs_rs_calculation_functionals", schema=SCHEMA_RATIONAL_STRUCTURE)
