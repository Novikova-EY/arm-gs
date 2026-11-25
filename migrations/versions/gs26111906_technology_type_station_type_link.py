"""Link technology types to station types."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26111906"
down_revision = "gs26111905"
branch_labels = None
depends_on = None

TABLE = "gs_sys_technology_types"


def upgrade():
    op.add_column(
        TABLE,
        sa.Column("station_type_id", sa.Integer(), nullable=True),
        schema=SCHEMA_REFDATA,
    )
    op.create_foreign_key(
        "fk_gs_sys_technology_types_station_type",
        TABLE,
        "gs_sys_station_types",
        ["station_type_id"],
        ["id"],
        source_schema=SCHEMA_REFDATA,
        referent_schema=SCHEMA_REFDATA,
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_gs_sys_technology_types_station_type_id",
        TABLE,
        ["station_type_id"],
        schema=SCHEMA_REFDATA,
    )


def downgrade():
    op.drop_index(
        "ix_gs_sys_technology_types_station_type_id",
        table_name=TABLE,
        schema=SCHEMA_REFDATA,
    )
    op.drop_constraint(
        "fk_gs_sys_technology_types_station_type",
        TABLE,
        schema=SCHEMA_REFDATA,
        type_="foreignkey",
    )
    op.drop_column(TABLE, "station_type_id", schema=SCHEMA_REFDATA)
