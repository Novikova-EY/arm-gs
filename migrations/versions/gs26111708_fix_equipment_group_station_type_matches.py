"""Map equipment groups to their exact station type where names identify it."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26111708"
down_revision = "gs26111707"
branch_labels = None
depends_on = None

_BACKUP_TABLE = "gs_sys_eg_station_type_match_backup"


def _named_station_type_targets():
    ref_schema = SCHEMA_REFDATA
    return f"""
        SELECT equipment_group.id AS equipment_group_id,
               min(station_type.id) AS station_type_id
        FROM {ref_schema}.gs_sys_equipment_groups AS equipment_group
        JOIN {ref_schema}.gs_sys_station_types AS station_type
          ON lower(trim(station_type.name)) = lower(trim(equipment_group.name))
         AND station_type.database_version_id
                IS NOT DISTINCT FROM equipment_group.database_version_id
        GROUP BY equipment_group.id
    """


def upgrade():
    ref_schema = SCHEMA_REFDATA
    op.create_table(
        _BACKUP_TABLE,
        sa.Column("equipment_group_id", sa.Integer(), primary_key=True),
        sa.Column("previous_station_type_id", sa.Integer(), nullable=True),
        schema=ref_schema,
    )
    targets = _named_station_type_targets()

    op.execute(sa.text(f"""
        INSERT INTO {ref_schema}.{_BACKUP_TABLE} (
            equipment_group_id,
            previous_station_type_id
        )
        SELECT equipment_group.id, equipment_group.id_station_type
        FROM {ref_schema}.gs_sys_equipment_groups AS equipment_group
        JOIN ({targets}) AS target
          ON target.equipment_group_id = equipment_group.id
        WHERE equipment_group.id_station_type IS DISTINCT FROM target.station_type_id
    """))
    op.execute(sa.text(f"""
        UPDATE {ref_schema}.gs_sys_equipment_groups AS equipment_group
        SET id_station_type = target.station_type_id
        FROM ({targets}) AS target
        WHERE target.equipment_group_id = equipment_group.id
          AND equipment_group.id_station_type IS DISTINCT FROM target.station_type_id
    """))


def downgrade():
    ref_schema = SCHEMA_REFDATA
    op.execute(sa.text(f"""
        UPDATE {ref_schema}.gs_sys_equipment_groups AS equipment_group
        SET id_station_type = backup.previous_station_type_id
        FROM {ref_schema}.{_BACKUP_TABLE} AS backup
        WHERE backup.equipment_group_id = equipment_group.id
    """))
    op.drop_table(_BACKUP_TABLE, schema=ref_schema)
