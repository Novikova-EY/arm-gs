"""Allow a technology type to reference multiple station types."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26111907"
down_revision = "gs26111906"
branch_labels = None
depends_on = None

ASSOCIATION_TABLE = "gs_sys_technology_type_station_types"
TECHNOLOGY_TABLE = "gs_sys_technology_types"
LEGACY_INDEX = "ix_gs_sys_technology_types_station_type_id"
LEGACY_FK = "fk_gs_sys_technology_types_station_type"


def upgrade():
    op.create_table(
        ASSOCIATION_TABLE,
        sa.Column("technology_type_id", sa.Integer(), nullable=False),
        sa.Column("station_type_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["technology_type_id"],
            [f"{SCHEMA_REFDATA}.{TECHNOLOGY_TABLE}.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["station_type_id"],
            [f"{SCHEMA_REFDATA}.gs_sys_station_types.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("technology_type_id", "station_type_id"),
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        "ix_gs_sys_technology_type_station_types_station_type_id",
        ASSOCIATION_TABLE,
        ["station_type_id"],
        schema=SCHEMA_REFDATA,
    )
    op.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA_REFDATA}.{ASSOCIATION_TABLE} (technology_type_id, station_type_id)
            SELECT id, station_type_id
            FROM {SCHEMA_REFDATA}.{TECHNOLOGY_TABLE}
            WHERE station_type_id IS NOT NULL
            """
        )
    )
    op.drop_index(LEGACY_INDEX, table_name=TECHNOLOGY_TABLE, schema=SCHEMA_REFDATA)
    op.drop_constraint(LEGACY_FK, TECHNOLOGY_TABLE, schema=SCHEMA_REFDATA, type_="foreignkey")
    op.drop_column(TECHNOLOGY_TABLE, "station_type_id", schema=SCHEMA_REFDATA)


def downgrade():
    op.add_column(
        TECHNOLOGY_TABLE,
        sa.Column("station_type_id", sa.Integer(), nullable=True),
        schema=SCHEMA_REFDATA,
    )
    op.create_foreign_key(
        LEGACY_FK,
        TECHNOLOGY_TABLE,
        "gs_sys_station_types",
        ["station_type_id"],
        ["id"],
        source_schema=SCHEMA_REFDATA,
        referent_schema=SCHEMA_REFDATA,
        ondelete="SET NULL",
    )
    op.create_index(
        LEGACY_INDEX,
        TECHNOLOGY_TABLE,
        ["station_type_id"],
        schema=SCHEMA_REFDATA,
    )
    op.execute(
        sa.text(
            f"""
            UPDATE {SCHEMA_REFDATA}.{TECHNOLOGY_TABLE} AS technology
            SET station_type_id = (
                SELECT MIN(link.station_type_id)
                FROM {SCHEMA_REFDATA}.{ASSOCIATION_TABLE} AS link
                WHERE link.technology_type_id = technology.id
            )
            """
        )
    )
    op.drop_table(ASSOCIATION_TABLE, schema=SCHEMA_REFDATA)
