import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine

from config import SCHEMA_REFDATA


def _load_migration():
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "gs26112503_remove_unversioned_equipment_group_profiles.py"
    )
    spec = importlib.util.spec_from_file_location("unversioned_profile_cleanup", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_unversioned_profiles_and_statuses_are_removed_and_restored_on_downgrade():
    migration = _load_migration()
    schema = f'"{SCHEMA_REFDATA}"'
    engine = create_engine("sqlite://")

    with engine.begin() as connection:
        connection.exec_driver_sql(f"ATTACH DATABASE ':memory:' AS {schema}")
        connection.exec_driver_sql(
            f"CREATE TABLE {schema}.gs_sys_technology_availabilities "
            "(id INTEGER PRIMARY KEY, name TEXT, created_at TEXT, updated_at TEXT, "
            "database_version_id INTEGER, created_by TEXT, modified_by TEXT, "
            "version INTEGER, ref_uuid TEXT)"
        )
        connection.exec_driver_sql(
            f"CREATE TABLE {schema}.gs_sys_equipment_group_technologies "
            "(id INTEGER PRIMARY KEY, source_equipment_group_type_id INTEGER, "
            "equipment_group_type_id INTEGER, database_version_id INTEGER, display_order INTEGER, "
            "id_technology_availability INTEGER, tes_technology_subtype TEXT, tes_type TEXT, "
            "main_fuel_type TEXT, version INTEGER, created_by TEXT, modified_by TEXT, "
            "created_at TEXT, updated_at TEXT)"
        )
        connection.exec_driver_sql(
            f"CREATE TABLE {schema}.gs_sys_equipment_groups "
            "(id INTEGER PRIMARY KEY, name TEXT, database_version_id INTEGER)"
        )
        connection.exec_driver_sql(
            f"CREATE TABLE {schema}.fuel_id_links "
            "(equipment_group_type_id INTEGER PRIMARY KEY)"
        )
        connection.exec_driver_sql(
            f"INSERT INTO {schema}.gs_sys_technology_availabilities VALUES "
            "(11, '–', '2026-01-01', '2026-01-01', NULL, NULL, NULL, 1, 'dash-global'), "
            "(21, '–', '2026-01-01', '2026-01-01', 37, NULL, NULL, 1, 'dash-v37')"
        )
        connection.exec_driver_sql(
            f"INSERT INTO {schema}.gs_sys_equipment_groups VALUES "
            "(7, 'ГЭС до 50 МВт', NULL), (8, 'ГЭС до 50 МВт', 37)"
        )
        connection.exec_driver_sql(
            f"INSERT INTO {schema}.gs_sys_equipment_group_technologies VALUES "
            "(1, 1354, 7, NULL, 6, 11, NULL, NULL, NULL, 1, 'old', NULL, "
            "'2026-01-01', '2026-01-01'), "
            "(2, 1265, 8, 37, 6, 21, NULL, NULL, NULL, 1, 'current', NULL, "
            "'2026-01-01', '2026-01-01')"
        )
        connection.exec_driver_sql(
            f"INSERT INTO {schema}.fuel_id_links VALUES (7)"
        )

        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        profiles_after_upgrade = connection.exec_driver_sql(
            f"SELECT id FROM {schema}.gs_sys_equipment_group_technologies ORDER BY id"
        ).scalars().all()
        availability_after_upgrade = connection.exec_driver_sql(
            f"SELECT id FROM {schema}.gs_sys_technology_availabilities ORDER BY id"
        ).scalars().all()
        identities_after_upgrade = connection.exec_driver_sql(
            f"SELECT id FROM {schema}.gs_sys_equipment_groups ORDER BY id"
        ).scalars().all()
        fuel_links_after_upgrade = connection.exec_driver_sql(
            f"SELECT equipment_group_type_id FROM {schema}.fuel_id_links"
        ).scalars().all()

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()

        profiles_after_downgrade = connection.exec_driver_sql(
            f"SELECT id,source_equipment_group_type_id,equipment_group_type_id,database_version_id,"
            f"id_technology_availability,created_by FROM {schema}.gs_sys_equipment_group_technologies "
            "ORDER BY id"
        ).all()
        availability_after_downgrade = connection.exec_driver_sql(
            f"SELECT id,name,database_version_id,ref_uuid FROM "
            f"{schema}.gs_sys_technology_availabilities ORDER BY id"
        ).all()

    assert profiles_after_upgrade == [2]
    assert availability_after_upgrade == [21]
    assert identities_after_upgrade == [7, 8]
    assert fuel_links_after_upgrade == [7]
    assert profiles_after_downgrade == [
        (1, 1354, 7, None, 11, "old"),
        (2, 1265, 8, 37, 21, "current"),
    ]
    assert availability_after_downgrade == [
        (11, "–", None, "dash-global"),
        (21, "–", 37, "dash-v37"),
    ]
    engine.dispose()
