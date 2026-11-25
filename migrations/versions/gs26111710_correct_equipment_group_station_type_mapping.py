"""Use exact group names and consistent machine links to refine station types."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION, SCHEMA_REFDATA

revision = "gs26111710"
down_revision = "gs26111709"
branch_labels = None
depends_on = None

_BACKUP_TABLE = "gs_sys_eg_station_type_correction_backup"


def _station_type_targets():
    ref_schema = SCHEMA_REFDATA
    generation_schema = SCHEMA_GENERATION
    return f"""
        WITH machine_station_type AS (
            SELECT
                machine.id_equipment_group AS equipment_group_id,
                machine.database_version_id AS version_id,
                min(station.id_station_type) AS station_type_id
            FROM {generation_schema}.gs_gen_machines AS machine
            JOIN {generation_schema}.gs_gen_stations AS station
              ON station.id = machine.id_station
             AND station.database_version_id
                    IS NOT DISTINCT FROM machine.database_version_id
            WHERE machine.id_equipment_group IS NOT NULL
              AND station.id_station_type IS NOT NULL
            GROUP BY machine.id_equipment_group, machine.database_version_id
            HAVING count(DISTINCT station.id_station_type) = 1
        ), named_station_type AS (
            SELECT equipment_group.id AS equipment_group_id,
                   min(station_type.id) AS station_type_id
            FROM {ref_schema}.gs_sys_equipment_groups AS equipment_group
            JOIN {ref_schema}.gs_sys_station_types AS station_type
              ON lower(trim(station_type.name)) = lower(trim(equipment_group.name))
             AND station_type.database_version_id
                    IS NOT DISTINCT FROM equipment_group.database_version_id
            GROUP BY equipment_group.id
        )
        SELECT equipment_group.id AS equipment_group_id,
               coalesce(named_station_type.station_type_id,
                        machine_station_type.station_type_id) AS station_type_id
        FROM {ref_schema}.gs_sys_equipment_groups AS equipment_group
        LEFT JOIN named_station_type
          ON named_station_type.equipment_group_id = equipment_group.id
        LEFT JOIN machine_station_type
          ON machine_station_type.equipment_group_id = equipment_group.id
         AND machine_station_type.version_id
                IS NOT DISTINCT FROM equipment_group.database_version_id
    """


def upgrade():
    ref_schema = SCHEMA_REFDATA
    op.create_table(
        _BACKUP_TABLE,
        sa.Column("equipment_group_id", sa.Integer(), primary_key=True),
        sa.Column("previous_station_type_id", sa.Integer(), nullable=True),
        schema=ref_schema,
    )
    targets = _station_type_targets()
    op.execute(sa.text(f"""
        INSERT INTO {ref_schema}.{_BACKUP_TABLE} (
            equipment_group_id,
            previous_station_type_id
        )
        SELECT equipment_group.id, equipment_group.id_station_type
        FROM {ref_schema}.gs_sys_equipment_groups AS equipment_group
        JOIN ({targets}) AS target
          ON target.equipment_group_id = equipment_group.id
        WHERE target.station_type_id IS NOT NULL
          AND equipment_group.id_station_type IS DISTINCT FROM target.station_type_id
    """))
    op.execute(sa.text(f"""
        UPDATE {ref_schema}.gs_sys_equipment_groups AS equipment_group
        SET id_station_type = target.station_type_id
        FROM ({targets}) AS target
        WHERE target.equipment_group_id = equipment_group.id
          AND target.station_type_id IS NOT NULL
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
