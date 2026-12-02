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
        / "gs26112502_rebind_equipment_group_profile_availability.py"
    )
    spec = importlib.util.spec_from_file_location("profile_availability_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_profile_availability_is_rebound_to_matching_version_and_restored_on_downgrade():
    migration = _load_migration()
    schema = f'"{SCHEMA_REFDATA}"'
    engine = create_engine("sqlite://")

    with engine.begin() as connection:
        connection.exec_driver_sql(f"ATTACH DATABASE ':memory:' AS {schema}")
        connection.exec_driver_sql(
            f"CREATE TABLE {schema}.gs_sys_technology_availabilities "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, database_version_id INTEGER, "
            "ref_uuid TEXT NOT NULL)"
        )
        connection.exec_driver_sql(
            f"CREATE TABLE {schema}.gs_sys_equipment_group_technologies "
            "(id INTEGER PRIMARY KEY, database_version_id INTEGER, "
            "id_technology_availability INTEGER)"
        )
        connection.exec_driver_sql(
            f"INSERT INTO {schema}.gs_sys_technology_availabilities VALUES "
            "(11, 'Закрытая', 20, 'closed-v20'), "
            "(12, 'Открытая', 20, 'open-v20'), "
            "(13, '–', 20, 'dash-v20'), "
            "(21, 'Закрытая', 37, 'closed-v37'), "
            "(22, 'Открытая', 37, 'open-v37'), "
            "(23, '–', 37, 'dash-v37')"
        )
        connection.exec_driver_sql(
            f"INSERT INTO {schema}.gs_sys_equipment_group_technologies VALUES "
            "(1, 20, 21), (2, 20, NULL), (3, NULL, 12), (4, NULL, NULL)"
        )

        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        profiles = connection.exec_driver_sql(
            f"SELECT profile.id, profile.id_technology_availability, availability.name "
            f"FROM {schema}.gs_sys_equipment_group_technologies AS profile "
            f"LEFT JOIN {schema}.gs_sys_technology_availabilities AS availability "
            "ON availability.id = profile.id_technology_availability ORDER BY profile.id"
        ).all()
        unversioned_availability = connection.exec_driver_sql(
            f"SELECT name FROM {schema}.gs_sys_technology_availabilities "
            "WHERE database_version_id IS NULL ORDER BY name"
        ).scalars().all()
        assert profiles[0] == (1, 11, "Закрытая")
        assert profiles[1] == (2, 13, "–")
        assert profiles[2][0] == 3
        assert profiles[2][2] == "открытая"
        assert profiles[3][0] == 4
        assert profiles[3][2] == "–"
        assert set(unversioned_availability) == {"открытая", "закрытая", "–"}

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()

        restored_profiles = connection.exec_driver_sql(
            f"SELECT id, id_technology_availability FROM "
            f"{schema}.gs_sys_equipment_group_technologies ORDER BY id"
        ).all()
        availability_count = connection.exec_driver_sql(
            f"SELECT count(*) FROM {schema}.gs_sys_technology_availabilities"
        ).scalar_one()

    assert restored_profiles == [(1, 21), (2, None), (3, 12), (4, None)]
    assert availability_count == 6
    engine.dispose()
