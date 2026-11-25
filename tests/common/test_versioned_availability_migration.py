import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine

from config import SCHEMA_REFDATA


def test_availability_references_are_rebound_only_to_matching_local_rows():
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "gs26112001_rebind_equipment_group_availability_within_version.py"
    )
    spec = importlib.util.spec_from_file_location("availability_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    schema = f'"{SCHEMA_REFDATA}"'
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(f"ATTACH DATABASE ':memory:' AS {schema}")
        connection.exec_driver_sql(
            f"CREATE TABLE {schema}.gs_sys_technology_availabilities "
            "(id INTEGER PRIMARY KEY, database_version_id INTEGER, ref_uuid TEXT)"
        )
        connection.exec_driver_sql(
            f"CREATE TABLE {schema}.gs_sys_equipment_groups "
            "(id INTEGER PRIMARY KEY, database_version_id INTEGER, id_technology_availability INTEGER)"
        )
        connection.exec_driver_sql(
            f"INSERT INTO {schema}.gs_sys_technology_availabilities VALUES "
            "(99,37,'closed'), (126,46,'closed'), (201,37,'missing'), "
            "(202,37,'ambiguous'), (203,46,'ambiguous'), (204,46,'ambiguous')"
        )
        connection.exec_driver_sql(
            f"INSERT INTO {schema}.gs_sys_equipment_groups VALUES "
            "(1,46,99), (2,46,126), (3,37,99), (4,46,201), (5,46,202)"
        )

        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        rows = connection.exec_driver_sql(
            f"SELECT id, id_technology_availability FROM {schema}.gs_sys_equipment_groups ORDER BY id"
        ).all()

    assert rows == [(1, 126), (2, 126), (3, 99), (4, 201), (5, 202)]
