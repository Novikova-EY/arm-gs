from pathlib import Path

from sqlalchemy import UniqueConstraint

from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    EquipmentGroupType,
)
from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (
    EquipmentGroupTechnology,
)
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import (
    TechnologyAvailability,
)
from app.rational_structure.services.calculation_parameters_services import (
    _technology_availability_sort_key,
)


def test_equipment_group_contains_only_identity_fields():
    columns = set(EquipmentGroupType.__table__.columns.keys())
    assert {"name", "id_station_type", "canonical_equipment_group_id"}.issubset(columns)
    assert not {
        "display_order",
        "id_technology_availability",
        "tes_technology_subtype",
        "tes_type",
        "main_fuel_type",
    }.intersection(columns)


def test_group_characteristics_are_stored_in_profile_table():
    columns = set(EquipmentGroupTechnology.__table__.columns.keys())
    assert {
        "source_equipment_group_type_id",
        "equipment_group_type_id",
        "database_version_id",
        "display_order",
        "id_technology_availability",
        "tes_technology_subtype",
        "tes_type",
        "main_fuel_type",
    }.issubset(columns)
    assert any(
        isinstance(constraint, UniqueConstraint)
        and [column.name for column in constraint.columns] == ["source_equipment_group_type_id"]
        for constraint in EquipmentGroupTechnology.__table__.constraints
    )
    assert not EquipmentGroupTechnology.__table__.c.source_equipment_group_type_id.foreign_keys


def test_availability_is_a_versioned_value_not_a_unique_global_name():
    assert not TechnologyAvailability.__table__.c.name.unique


def test_calculation_availability_sort_is_open_closed_dash():
    import types

    assert _technology_availability_sort_key(
        types.SimpleNamespace(technology_availability=types.SimpleNamespace(name="открытая"))
    ) == 0
    assert _technology_availability_sort_key(
        types.SimpleNamespace(technology_availability=types.SimpleNamespace(name="закрытая"))
    ) == 1
    assert _technology_availability_sort_key(
        types.SimpleNamespace(technology_availability=types.SimpleNamespace(name="–"))
    ) == 2
    assert _technology_availability_sort_key(types.SimpleNamespace()) == 2


def test_new_equipment_group_profile_stores_selected_technology_fields(monkeypatch):
    from app.refdata.services.refdata_for_stations.technologies import (
        equipment_group_identity_services as services,
    )

    class Group:
        def __init__(self, **values):
            self.__dict__.update(values)
            self.id = 11
            self.technology_profiles = []

    class Profile:
        def __init__(self, **values):
            self.__dict__.update(values)

    class Session:
        def __init__(self):
            self.added = []

        def add(self, item):
            self.added.append(item)

        def flush(self):
            return None

    session = Session()
    monkeypatch.setattr(services, "EquipmentGroupType", Group)
    monkeypatch.setattr(services, "EquipmentGroupTechnology", Profile)
    monkeypatch.setattr(services.db, "session", session)

    group, profile = services._new_group(
        "Группа А",
        7,
        3,
        technology_availability_id=19,
        technology_block_type="Блочная",
        tes_type="ТЭЦ",
        main_fuel_type="Газ",
    )

    assert group.name == "Группа А"
    assert group.id_station_type == 7
    assert profile.id_technology_availability == 19
    assert profile.technology_block_type == "Блочная"
    assert profile.tes_type == "ТЭЦ"
    assert profile.main_fuel_type == "Газ"
    assert profile.display_order is None


def test_migration_preserves_referenced_ids_and_archives_removed_rows():
    source = Path(
        "migrations/versions/gs26112501_equipment_group_technology_profiles.py"
    ).read_text(encoding="utf-8")
    assert "_fill_referenced_ids(temp_refs)" in source
    assert "NOT EXISTS (" in source
    assert "equipment_group_type_id" in source
    assert "source_equipment_group_type_id" in source
    assert "to_jsonb(duplicate)" in source
    assert "jsonb_populate_record" in source
