"""Rebind equipment-group availability references to their database version."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26112001"
down_revision = "gs26111910"
branch_labels = None
depends_on = None


def upgrade():
    equipment_groups = f'"{SCHEMA_REFDATA}"."gs_sys_equipment_groups"'
    availabilities = f'"{SCHEMA_REFDATA}"."gs_sys_technology_availabilities"'
    op.execute(sa.text(f"""
        WITH local_matches AS (
            SELECT
                referenced.id AS referenced_id,
                target_availability.database_version_id AS target_version_id,
                min(target_availability.id) AS local_id,
                count(target_availability.id) AS match_count
            FROM {availabilities} AS referenced
            JOIN {availabilities} AS target_availability
              ON target_availability.ref_uuid = referenced.ref_uuid
            WHERE referenced.database_version_id IS DISTINCT FROM target_availability.database_version_id
              AND referenced.ref_uuid IS NOT NULL
            GROUP BY referenced.id, target_availability.database_version_id
        )
        UPDATE {equipment_groups} AS equipment_group
        SET id_technology_availability = local_matches.local_id
        FROM local_matches
        WHERE local_matches.match_count = 1
          AND equipment_group.id_technology_availability = local_matches.referenced_id
          AND equipment_group.database_version_id IS NOT DISTINCT FROM local_matches.target_version_id
    """))


def downgrade():
    pass
