"""Add daily energy-zone profiles to rational structure."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_RATIONAL_STRUCTURE

revision = "gs26113003"
down_revision = "gs26113002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gs_rs_daily_graph_zones",
        sa.Column("zone_number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.CheckConstraint("zone_number BETWEEN 1 AND 13", name="ck_rs_daily_graph_zone_number"),
        sa.PrimaryKeyConstraint("zone_number", name="pk_gs_rs_daily_graph_zones"),
        sa.UniqueConstraint("name", name="uq_gs_rs_daily_graph_zones_name"),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_table(
        "gs_rs_daily_graph_values",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("zone_number", sa.Integer(), nullable=False),
        sa.Column("month_number", sa.SmallInteger(), nullable=False),
        sa.Column("hour_number", sa.SmallInteger(), nullable=False),
        sa.Column("value", sa.Numeric(16, 10), nullable=False),
        sa.CheckConstraint("month_number BETWEEN 1 AND 12", name="ck_rs_daily_graph_month"),
        sa.CheckConstraint("hour_number BETWEEN 1 AND 24", name="ck_rs_daily_graph_hour"),
        sa.CheckConstraint("value >= 0", name="ck_rs_daily_graph_nonnegative"),
        sa.ForeignKeyConstraint(
            ["zone_number"],
            [f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_daily_graph_zones.zone_number"],
            name="fk_rs_daily_graph_value_zone",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_gs_rs_daily_graph_values"),
        sa.UniqueConstraint(
            "zone_number", "month_number", "hour_number",
            name="uq_rs_daily_graph_zone_month_hour",
        ),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_daily_graph_values_zone_number",
        "gs_rs_daily_graph_values",
        ["zone_number"],
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )


def downgrade():
    op.drop_index(
        "ix_gs_rs_daily_graph_values_zone_number",
        table_name="gs_rs_daily_graph_values",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.drop_table("gs_rs_daily_graph_values", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_table("gs_rs_daily_graph_zones", schema=SCHEMA_RATIONAL_STRUCTURE)
