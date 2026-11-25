"""Replace equipment-group technology association with station type."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from config import SCHEMA_GENERATION, SCHEMA_REFDATA

revision = "gs26111707"
down_revision = "gs26111706"
branch_labels = None
depends_on = None


def _drop_foreign_keys_for_column(table_name, column_name):
    inspector = inspect(op.get_bind())
    for foreign_key in inspector.get_foreign_keys(table_name, schema=SCHEMA_REFDATA):
        if column_name in (foreign_key.get("constrained_columns") or ()):
            op.drop_constraint(
                foreign_key["name"], table_name, schema=SCHEMA_REFDATA, type_="foreignkey"
            )


def upgrade():
    op.add_column(
        "gs_sys_equipment_groups",
        sa.Column("id_station_type", sa.Integer(), nullable=True),
        schema=SCHEMA_REFDATA,
    )

    ref_schema = SCHEMA_REFDATA
    gen_schema = SCHEMA_GENERATION
    op.execute(sa.text(f"""
        UPDATE {ref_schema}.gs_sys_equipment_groups AS equipment_group
        SET id_station_type = COALESCE(
            (
                SELECT station_type.id
                FROM {ref_schema}.gs_sys_technology_types AS technology_type
                JOIN {ref_schema}.gs_sys_station_types AS station_type
                  ON (
                    (technology_type.ref_uuid IS NOT NULL
                     AND station_type.ref_uuid = technology_type.ref_uuid)
                    OR lower(trim(station_type.name)) = lower(trim(technology_type.name))
                    OR (lower(trim(technology_type.name)) = 'накопитель (гаэс)'
                        AND lower(trim(station_type.name)) = 'гаэс')
                    OR lower(trim(equipment_group.name)) = lower(trim(station_type.name))
                  )
                WHERE technology_type.id = equipment_group.id_technology_type
                ORDER BY
                    CASE WHEN station_type.database_version_id
                                   IS NOT DISTINCT FROM equipment_group.database_version_id
                         THEN 0 ELSE 1 END,
                    CASE
                        WHEN lower(trim(station_type.name)) = lower(trim(technology_type.name)) THEN 0
                        WHEN lower(trim(technology_type.name)) = 'накопитель (гаэс)'
                             AND lower(trim(station_type.name)) = 'гаэс' THEN 1
                        WHEN lower(trim(station_type.name)) = lower(trim(equipment_group.name)) THEN 2
                        WHEN technology_type.ref_uuid IS NOT NULL
                             AND station_type.ref_uuid = technology_type.ref_uuid THEN 3
                        ELSE 4
                    END,
                    station_type.id
                LIMIT 1
            ),
            (
                SELECT min(station.id_station_type)
                FROM {gen_schema}.gs_gen_machines AS machine
                JOIN {gen_schema}.gs_gen_stations AS station
                  ON station.id = machine.id_station
                WHERE machine.id_equipment_group = equipment_group.id
                  AND machine.database_version_id
                        IS NOT DISTINCT FROM equipment_group.database_version_id
                  AND station.database_version_id
                        IS NOT DISTINCT FROM equipment_group.database_version_id
                  AND station.id_station_type IS NOT NULL
                HAVING count(DISTINCT station.id_station_type) = 1
            )
        )
        WHERE equipment_group.id_technology_type IS NOT NULL
    """))

    unresolved = op.get_bind().execute(sa.text(f"""
        SELECT equipment_group.id, equipment_group.name, technology_type.name
        FROM {ref_schema}.gs_sys_equipment_groups AS equipment_group
        LEFT JOIN {ref_schema}.gs_sys_technology_types AS technology_type
          ON technology_type.id = equipment_group.id_technology_type
        WHERE equipment_group.id_technology_type IS NOT NULL
          AND equipment_group.id_station_type IS NULL
        ORDER BY equipment_group.id
        LIMIT 25
    """)).all()
    if unresolved:
        details = "; ".join(
            f"id={row[0]}: группа {row[1]!r}, технология {row[2]!r}" for row in unresolved
        )
        raise RuntimeError(
            "Нельзя заменить типы технологии типами станции без потери данных. "
            f"Сначала сопоставьте записи справочника: {details}"
        )

    op.create_foreign_key(
        "gs_equipment_groups_id_station_type_fkey",
        "gs_sys_equipment_groups",
        "gs_sys_station_types",
        ["id_station_type"],
        ["id"],
        source_schema=ref_schema,
        referent_schema=ref_schema,
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_gs_sys_equipment_groups_id_station_type",
        "gs_sys_equipment_groups",
        ["id_station_type"],
        schema=ref_schema,
    )
    _drop_foreign_keys_for_column("gs_sys_equipment_groups", "id_technology_type")
    op.drop_column("gs_sys_equipment_groups", "id_technology_type", schema=ref_schema)


def downgrade():
    ref_schema = SCHEMA_REFDATA
    op.add_column(
        "gs_sys_equipment_groups",
        sa.Column("id_technology_type", sa.Integer(), nullable=True),
        schema=ref_schema,
    )
    op.execute(sa.text(f"""
        UPDATE {ref_schema}.gs_sys_equipment_groups AS equipment_group
        SET id_technology_type = (
            SELECT technology_type.id
            FROM {ref_schema}.gs_sys_station_types AS station_type
            JOIN {ref_schema}.gs_sys_technology_types AS technology_type
              ON (
                lower(trim(technology_type.name)) = lower(trim(station_type.name))
                OR (lower(trim(technology_type.name)) = 'накопитель (гаэс)'
                    AND lower(trim(station_type.name)) = 'гаэс')
                OR (lower(trim(technology_type.name)) = 'виэ'
                    AND lower(trim(station_type.name)) IN ('вэс', 'сэс'))
              )
            WHERE station_type.id = equipment_group.id_station_type
            ORDER BY
                CASE WHEN technology_type.database_version_id
                               IS NOT DISTINCT FROM equipment_group.database_version_id
                     THEN 0 ELSE 1 END,
                technology_type.id
            LIMIT 1
        )
        WHERE equipment_group.id_station_type IS NOT NULL
    """))
    op.create_foreign_key(
        "gs_equipment_groups_id_technology_type_fkey",
        "gs_sys_equipment_groups",
        "gs_sys_technology_types",
        ["id_technology_type"],
        ["id"],
        source_schema=ref_schema,
        referent_schema=ref_schema,
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_gs_sys_equipment_groups_id_technology_type",
        "gs_sys_equipment_groups",
        ["id_technology_type"],
        schema=ref_schema,
    )
    _drop_foreign_keys_for_column("gs_sys_equipment_groups", "id_station_type")
    op.drop_index(
        "ix_gs_sys_equipment_groups_id_station_type",
        table_name="gs_sys_equipment_groups",
        schema=ref_schema,
    )
    op.drop_column("gs_sys_equipment_groups", "id_station_type", schema=ref_schema)
