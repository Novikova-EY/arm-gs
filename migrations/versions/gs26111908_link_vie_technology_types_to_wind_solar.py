"""Associate VIE technology types with wind and solar station types."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26111908"
down_revision = "gs26111907"
branch_labels = None
depends_on = None

ASSOCIATION_TABLE = "gs_sys_technology_type_station_types"
TECHNOLOGY_TABLE = "gs_sys_technology_types"
STATION_TABLE = "gs_sys_station_types"


def upgrade():
    op.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA_REFDATA}.{ASSOCIATION_TABLE} (technology_type_id, station_type_id)
            SELECT DISTINCT technology.id, station.id
            FROM {SCHEMA_REFDATA}.{TECHNOLOGY_TABLE} AS technology
            JOIN {SCHEMA_REFDATA}.{STATION_TABLE} AS station
              ON station.database_version_id IS NOT DISTINCT FROM technology.database_version_id
            WHERE technology.name = 'ВИЭ'
              AND station.name IN ('ВЭС', 'СЭС')
            ON CONFLICT (technology_type_id, station_type_id) DO NOTHING
            """
        )
    )


def downgrade():
    # Preserve the links so the preceding schema downgrade can retain one station type.
    pass
