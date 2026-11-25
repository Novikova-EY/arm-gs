"""Prefer a consistent station type found on machines using an equipment group."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION, SCHEMA_REFDATA

revision = "gs26111709"
down_revision = "gs26111708"
branch_labels = None
depends_on = None

_BACKUP_TABLE = "gs_sys_eg_station_type_backup"


def upgrade():
    ref_schema = SCHEMA_REFDATA
    generation_schema = SCHEMA_GENERATION

    op.create_table(
        _BACKUP_TABLE,
        sa.Column("equipment_group_id", sa.Integer(), primary_key=True),
        sa.Column("previous_station_type_id", sa.Integer(), nullable=True),
        schema=ref_schema,
    )

    op.execute(sa.text(f"""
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
        )
        INSERT INTO {ref_schema}.{_BACKUP_TABLE} (
            equipment_group_id,
            previous_station_type_id
        )
        SELECT equipment_group.id, equipment_group.id_station_type
        FROM {ref_schema}.gs_sys_equipment_groups AS equipment_group
        JOIN machine_station_type
          ON machine_station_type.equipment_group_id = equipment_group.id
         AND machine_station_type.version_id
                IS NOT DISTINCT FROM equipment_group.database_version_id
        WHERE equipment_group.id_station_type
                  IS DISTINCT FROM machine_station_type.station_type_id
    """))

    op.execute(sa.text(f"""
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
        )
        UPDATE {ref_schema}.gs_sys_equipment_groups AS equipment_group
        SET id_station_type = machine_station_type.station_type_id
        FROM machine_station_type
        WHERE machine_station_type.equipment_group_id = equipment_group.id
          AND machine_station_type.version_id
                IS NOT DISTINCT FROM equipment_group.database_version_id
          AND equipment_group.id_station_type
                IS DISTINCT FROM machine_station_type.station_type_id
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
