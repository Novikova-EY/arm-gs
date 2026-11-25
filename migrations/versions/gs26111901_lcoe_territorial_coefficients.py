"""Store LCOE territorial coefficients per regional district and database version."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION, SCHEMA_REFDATA

revision = "gs26111901"
down_revision = "gs26111801"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gs_gen_lcoe_territorial_coefficients",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("regional_district_id", sa.Integer(), nullable=False),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.Column("gas_coefficient", sa.Numeric(12, 3), nullable=False, server_default="1.000"),
        sa.Column("coal_coefficient", sa.Numeric(12, 3), nullable=False, server_default="1.000"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["regional_district_id"],
            [f"{SCHEMA_REFDATA}.gs_sys_regional_districts.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["database_version_id"],
            [f"{SCHEMA_REFDATA}.gs_sys_database_versions.id"],
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "regional_district_id",
            "database_version_id",
            name="uq_gen_lcoe_territorial_coefficient_district_version",
        ),
        schema=SCHEMA_GENERATION,
    )
    op.create_index(
        "ix_gs_gen_lcoe_territorial_coefficients_regional_district_id",
        "gs_gen_lcoe_territorial_coefficients",
        ["regional_district_id"],
        schema=SCHEMA_GENERATION,
    )
    op.create_index(
        "ix_gs_gen_lcoe_territorial_coefficients_database_version_id",
        "gs_gen_lcoe_territorial_coefficients",
        ["database_version_id"],
        schema=SCHEMA_GENERATION,
    )


def downgrade():
    op.drop_table("gs_gen_lcoe_territorial_coefficients", schema=SCHEMA_GENERATION)
