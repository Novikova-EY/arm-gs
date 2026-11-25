from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

import pytest

from config import SCHEMA_REFDATA

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_PATH = (
    ROOT
    / "migrations"
    / "versions"
    / "gs26111708_fix_equipment_group_station_type_matches.py"
)


@pytest.fixture
def migration():
    spec = spec_from_file_location("gs26111708", MIGRATION_PATH)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_upgrade_refines_mapping_without_readding_station_type_column(migration, monkeypatch):
    created_tables = []
    statements = []
    monkeypatch.setattr(
        migration,
        "op",
        SimpleNamespace(
            create_table=lambda *args, **kwargs: created_tables.append((args, kwargs)),
            execute=statements.append,
        ),
    )

    migration.upgrade()

    assert created_tables[0][0][0] == "gs_sys_eg_station_type_match_backup"
    assert len(statements) == 2
    sql = "\n".join(str(statement) for statement in statements)
    assert f"{SCHEMA_REFDATA}.gs_sys_equipment_groups" in sql
    assert f"{SCHEMA_REFDATA}.gs_sys_station_types" in sql
    assert "lower(trim(station_type.name)) = lower(trim(equipment_group.name))" in sql
    assert "IS NOT DISTINCT FROM equipment_group.database_version_id" in sql
    assert "id_station_type" in sql
    assert "id_technology_type" not in sql
    assert "ADD COLUMN" not in sql.upper()


def test_downgrade_restores_the_previous_mapping(migration, monkeypatch):
    statements = []
    dropped_tables = []
    monkeypatch.setattr(
        migration,
        "op",
        SimpleNamespace(
            execute=statements.append,
            drop_table=lambda *args, **kwargs: dropped_tables.append((args, kwargs)),
        ),
    )

    migration.downgrade()

    sql = str(statements[0])
    assert "SET id_station_type = backup.previous_station_type_id" in sql
    assert f"{SCHEMA_REFDATA}.gs_sys_eg_station_type_match_backup" in sql
    assert dropped_tables == [
        (("gs_sys_eg_station_type_match_backup",), {"schema": SCHEMA_REFDATA})
    ]
