from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import Column, ForeignKey, Integer, String, create_engine
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

from app.fuel.services.fuel_imports import import_fuel_db_equipment_groups_services as service


Base = declarative_base()


class ImportStation(Base):
    __tablename__ = "import_stations"
    id = Column(Integer, primary_key=True)
    database_version_id = Column(Integer)
    external_code = Column(String)


class ImportMachine(Base):
    __tablename__ = "import_machines"
    id = Column(Integer, primary_key=True)
    database_version_id = Column(Integer)
    external_code = Column(String)
    id_station = Column(Integer)
    machine_number = Column(String)
    machine_name = Column(String)


class ImportEquipmentGroup(Base):
    __tablename__ = "import_equipment_groups"
    id = Column(Integer, primary_key=True)
    database_version_id = Column(Integer)
    external_code = Column(String)
    name = Column(String)
    name_ext = Column(String)
    regional_district_id = Column(Integer)
    regional_energy_system_id = Column(Integer)
    numb = Column(Integer)
    niv = Column(Integer)
    comp = Column(Integer)
    main = Column(Integer)
    equipment_group_links_v2 = relationship(
        "ImportEquipmentGroupSet", back_populates="equipment_group"
    )


class ImportEquipmentGroupSetStation(Base):
    __tablename__ = "import_equipment_group_set_stations"
    id = Column(Integer, primary_key=True)
    station_id = Column(Integer)
    equipment_group_type_id = Column(Integer)
    database_version_id = Column(Integer)


class ImportMachineFuelParam(Base):
    __tablename__ = "import_machine_fuel_params"
    id = Column(Integer, primary_key=True)
    machine_id = Column(Integer)
    equipment_group_id = Column(Integer, ForeignKey("import_equipment_groups.id"))
    database_version_id = Column(Integer)


class ImportEquipmentGroupType(Base):
    __tablename__ = "import_equipment_group_types"
    id = Column(Integer, primary_key=True)
    database_version_id = Column(Integer)
    name = Column(String)
    ref_uuid = Column(String)
    canonical_equipment_group_id = Column(Integer)


class ImportEquipmentGroupSet(Base):
    __tablename__ = "import_equipment_group_sets"
    id = Column(Integer, primary_key=True)
    equipment_group_id = Column(Integer, ForeignKey("import_equipment_groups.id"))
    equipment_group_set_station_id = Column(Integer)
    equipment_group = relationship(
        "ImportEquipmentGroup", back_populates="equipment_group_links_v2"
    )


class ImportEquipmentGroupFuelParam(Base):
    __tablename__ = "import_equipment_group_fuel_params"
    id = Column(Integer, primary_key=True)
    equipment_group_id = Column(Integer, ForeignKey("import_equipment_groups.id"))


@pytest.fixture
def source_db(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        monkeypatch.setattr(service.db, "session", session)
        monkeypatch.setattr(service, "Station", ImportStation)
        monkeypatch.setattr(service, "Machine", ImportMachine)
        monkeypatch.setattr(service, "EquipmentGroup", ImportEquipmentGroup)
        monkeypatch.setattr(service, "EquipmentGroupSet", ImportEquipmentGroupSet)
        monkeypatch.setattr(service, "EquipmentGroupSetStation", ImportEquipmentGroupSetStation)
        monkeypatch.setattr(service, "MachineFuelParam", ImportMachineFuelParam)
        monkeypatch.setattr(service, "EquipmentGroupType", ImportEquipmentGroupType)
        monkeypatch.setattr(
            ImportEquipmentGroupType, "query", session.query(ImportEquipmentGroupType), raising=False
        )
        # SQLite lower() handles only ASCII by default, unlike the application database.
        session.connection().connection.driver_connection.create_function("lower", 1, str.lower)
        monkeypatch.setattr(ImportStation, "query", session.query(ImportStation), raising=False)
        monkeypatch.setattr(ImportMachine, "query", session.query(ImportMachine), raising=False)
        monkeypatch.setattr(
            ImportEquipmentGroup, "query", session.query(ImportEquipmentGroup), raising=False
        )
        monkeypatch.setattr(
            ImportEquipmentGroupSet, "query", session.query(ImportEquipmentGroupSet), raising=False
        )
        monkeypatch.setattr(
            ImportMachineFuelParam, "query", session.query(ImportMachineFuelParam), raising=False
        )
        session.add_all([
            ImportStation(id=1, database_version_id=20, external_code="station"),
            ImportStation(id=2, database_version_id=37, external_code="station"),
            ImportStation(id=3, database_version_id=46, external_code="station"),
            ImportStation(id=4, database_version_id=37, external_code="other-station"),
            ImportMachine(id=11, database_version_id=20, external_code="machine", id_station=1,
                          machine_number="1", machine_name="Old name"),
            ImportMachine(id=12, database_version_id=37, external_code="machine", id_station=2,
                          machine_number="2", machine_name="Renamed"),
            ImportMachine(id=13, database_version_id=46, external_code="machine", id_station=3,
                          machine_number="3", machine_name="Another name"),
            ImportMachine(id=14, database_version_id=37, external_code="different", id_station=2,
                          machine_number="1", machine_name="Old name"),
            ImportMachine(id=15, database_version_id=37, external_code="machine", id_station=4,
                          machine_number="1", machine_name="Old name"),
            ImportEquipmentGroup(id=101, database_version_id=20, external_code="equipment-group"),
            ImportEquipmentGroup(id=202, database_version_id=37, external_code="equipment-group"),
        ])
        session.commit()
        yield session
    engine.dispose()


def _versions():
    return [
        SimpleNamespace(id=20, version_number="СиПР 2026-2031 (ТОПЛИВО)"),
        SimpleNamespace(id=37, version_number="Рабочая"),
        SimpleNamespace(id=46, version_number="Утвержденная"),
    ]


@pytest.mark.parametrize("station_id,machine_id", [(1, 11), (2, 12), (3, 13)])
def test_source_ids_resolve_to_fuel_independently_of_selected_version(source_db, station_id, machine_id):
    frame = pd.DataFrame({
        "id_station": [station_id, station_id],
        "id_machine": [machine_id, None],
        "equipment_group": ["ТЭЦ", "ТЭЦ"],
    }, index=[5, 9])
    original = frame.copy()

    result = service._resolve_fuel_source_ids_for_import(frame, _versions())

    assert result["id_station"].tolist() == [1, 1]
    assert result.loc[5, "id_machine"] == 11
    assert pd.isna(result.loc[9, "id_machine"])
    assert result["equipment_group"].tolist() == ["ТЭЦ", "ТЭЦ"]
    assert result.index.tolist() == [5, 9]
    pd.testing.assert_frame_equal(frame, original)


def test_fuel_version_is_selected_by_name_not_fixed_id(source_db):
    versions = [
        SimpleNamespace(id=20, version_number="Архив"),
        SimpleNamespace(id=46, version_number="Другая версия (топливо)"),
    ]
    frame = pd.DataFrame({"id_station": [1], "id_machine": [11]})
    result = service._resolve_fuel_source_ids_for_import(frame, versions)
    assert result.iloc[0].to_dict() == {"id_station": 3, "id_machine": 13}


def test_blank_and_invalid_ids_are_not_filled_from_adjacent_rows(source_db):
    frame = pd.DataFrame({"id_station": [1, "–", "invalid", None], "id_machine": [11, "", None, None]})
    result = service._resolve_fuel_source_ids_for_import(frame, _versions())
    pd.testing.assert_frame_equal(result, frame)


def test_native_export_and_unknown_ids_keep_existing_handling(source_db):
    frame = pd.DataFrame({"id_station": [4, 999, None], "id_machine": [None, 999, None]})
    result = service._resolve_fuel_source_ids_for_import(frame, _versions())
    pd.testing.assert_frame_equal(result, frame)


def test_equipment_group_id_resolves_from_source_version_before_mapping_to_target(source_db):
    frame = pd.DataFrame({"equipment_group_id": [202]})

    result = service._resolve_fuel_source_ids_for_import(frame, _versions())

    assert result["equipment_group_id"].tolist() == [101]
    assert frame["equipment_group_id"].tolist() == [202]


def test_source_equipment_group_id_maps_to_selected_version_by_external_code(source_db):
    target_id = service._resolve_import_equipment_group_id_for_version(101, 37, 20)

    assert target_id == 202


@pytest.mark.parametrize("target_names,expected_id", [
    ([], None),
    ([" ТЭЦ-130\xa0ата "], 4),
    (["ТЭЦ-130 ата", "ТЭЦ-130 ата"], None),
])
def test_equipment_group_type_matches_visible_name_in_target_version(source_db, target_names, expected_id):
    source_db.add_all([
        ImportEquipmentGroupType(id=1, database_version_id=20, name="ТЭЦ-130 ата", ref_uuid="source-type"),
        ImportEquipmentGroupType(id=2, database_version_id=37, name="Блоки 200К", ref_uuid="source-type"),
        ImportEquipmentGroupType(id=3, database_version_id=37, name="ТЭЦ-130 ата", canonical_equipment_group_id=2),
        *[
            ImportEquipmentGroupType(id=record_id, database_version_id=37, name=name)
            for record_id, name in enumerate(target_names, 4)
        ],
    ])
    source_db.commit()
    row = pd.Series({"equipment_group": "ТЭЦ-130 ата", "OBOR Станции": 94})
    name = service._get_equipment_group_from_row(row, row.index)

    result = service._find_equipment_group_type_by_name(name, 37)

    assert (result.id if result is not None else None) == expected_id


def test_generated_group_code_does_not_reuse_group_linked_to_another_type(source_db):
    source_db.add(ImportEquipmentGroupSet(equipment_group_id=202, equipment_group_set_station_id=61))
    source_db.commit()

    assert service._find_equipment_group_by_external_code("equipment-group", 37, 62) is None

    source_db.add_all([
        ImportEquipmentGroup(id=203, database_version_id=37, external_code="equipment-group"),
        ImportEquipmentGroupSet(equipment_group_id=203, equipment_group_set_station_id=62),
    ])
    source_db.commit()

    assert service._find_equipment_group_by_external_code("equipment-group", 37, 62).id == 203


def test_import_reconciliation_removes_unused_wrong_type_link_for_same_station_and_numb(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="old", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="correct", numb=1),
        ImportEquipmentGroupSetStation(
            id=71, station_id=2, equipment_group_type_id=8, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=71),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
    ])
    source_db.commit()

    removed, retained, candidate_group_ids = (
        service._remove_unused_mismatched_equipment_group_links(
            station_id=2,
            equipment_group_type_id=9,
            version_id=37,
            numb=1,
            target_equipment_group_ids={205},
        )
    )
    deleted_groups, retained_groups = service._delete_unreferenced_equipment_groups(
        candidate_group_ids
    )

    assert (removed, retained, deleted_groups, retained_groups) == (1, 0, 1, 0)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 0
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=204).count() == 0
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=205).count() == 1


def test_import_reconciliation_removes_same_identity_wrong_type_link_from_other_station(source_db):
    group_name = "ТЭС-2 ЭнТЭС ПЛ «Энергетика» (ТЭЦ<90 ата (Р))"
    name_ext = "ТЭЦ-2 и 3 Котласского ЦБК"
    source_db.add_all([
        ImportEquipmentGroup(
            id=204, database_version_id=37, external_code="old", name=group_name,
            name_ext=name_ext, regional_energy_system_id=2759, numb=11,
        ),
        ImportEquipmentGroup(
            id=205, database_version_id=37, external_code="correct", name=group_name,
            name_ext=name_ext, regional_energy_system_id=2759, numb=11,
        ),
        ImportEquipmentGroup(
            id=206, database_version_id=37, external_code="unrelated", name=group_name,
            name_ext=name_ext, regional_energy_system_id=99, numb=11,
        ),
        ImportEquipmentGroupSetStation(
            id=71, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=4, equipment_group_type_id=8, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=71),
        ImportEquipmentGroupSet(equipment_group_id=206, equipment_group_set_station_id=72),
        ImportEquipmentGroupFuelParam(equipment_group_id=204),
    ])
    source_db.commit()

    removed, retained, candidate_group_ids = (
        service._remove_unused_mismatched_equipment_group_links(
            station_id=2,
            equipment_group_type_id=9,
            version_id=37,
            numb=11,
            target_equipment_group_ids={205},
            matching_target_group_ids={205},
        )
    )
    deleted_groups, retained_groups = service._delete_unreferenced_equipment_groups(
        candidate_group_ids
    )

    assert (removed, retained, deleted_groups, retained_groups) == (1, 0, 1, 0)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 0
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=206).count() == 1


def test_composite_parent_keeps_only_the_type_specified_by_file(source_db):
    source_db.add_all([
        ImportEquipmentGroup(
            id=801, database_version_id=46, name="Первомайская ТЭЦ", name_ext="ТЭЦ-14 Первомайская",
            numb=66,
        ),
        ImportEquipmentGroupSetStation(
            id=71, station_id=3, equipment_group_type_id=None, database_version_id=46
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=3, equipment_group_type_id=8, database_version_id=46
        ),
        ImportEquipmentGroupSetStation(
            id=73, station_id=4, equipment_group_type_id=8, database_version_id=46
        ),
        ImportEquipmentGroupSetStation(
            id=74, station_id=3, equipment_group_type_id=8, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=71),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=73),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=74),
        ImportEquipmentGroupFuelParam(equipment_group_id=801),
    ])
    source_db.commit()

    removed = service._remove_extra_composite_parent_group_sets(
        equipment_group_id=801,
        station_id=3,
        version_id=46,
        target_type_id=None,
    )

    assert removed == 1
    remaining_links = {
        link.equipment_group_set_station_id
        for link in source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=801)
    }
    assert remaining_links == {71, 73, 74}
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=801).count() == 1


def test_composite_child_import_keeps_file_name_and_removes_old_duplicate(source_db):
    file_name = "ТЭЦ-14 Первомайская (130 ата)"
    shared = {
        "database_version_id": 46,
        "name_ext": file_name,
        "regional_district_id": 3131,
        "regional_energy_system_id": 2768,
        "numb": 68,
        "niv": 1,
        "main": 66,
    }
    source_db.add_all([
        ImportEquipmentGroup(
            id=204, external_code="old", name="Первомайская ТЭЦ (ТЭЦ-14)", **shared
        ),
        ImportEquipmentGroup(id=205, external_code="file", name=file_name, **shared),
        ImportEquipmentGroup(
            id=206, database_version_id=46, external_code="unrelated", name="Другой объект",
            name_ext=file_name, regional_district_id=99, regional_energy_system_id=2768,
            numb=68, niv=1, main=66,
        ),
        ImportEquipmentGroupSetStation(
            id=71, station_id=3, equipment_group_type_id=None, database_version_id=46
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=4, equipment_group_type_id=None, database_version_id=46
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=71),
        ImportEquipmentGroupSet(equipment_group_id=206, equipment_group_set_station_id=72),
        ImportEquipmentGroupFuelParam(equipment_group_id=204),
    ])
    source_db.commit()

    removed, candidates, retained = service._remove_duplicate_composite_groups(
        target_equipment_group_id=205,
        station_id=3,
        version_id=46,
    )
    deleted, retained_groups = service._delete_unreferenced_equipment_groups(candidates)

    assert (removed, candidates, retained, deleted, retained_groups) == (1, {204}, 0, 1, 0)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=206).count() == 1


def test_composite_parent_cleanup_transfers_fuel_data_from_untyped_duplicate(source_db):
    source_db.add_all([
        ImportEquipmentGroup(
            id=901, database_version_id=46, name="ТЭЦ ПГУ ГСР Энерго (ПГУ-ТЭЦ)",
            name_ext="ТЭЦ ПГУ ГСР Энерго (Ижора)", numb=81, comp=1,
        ),
        ImportEquipmentGroup(
            id=902, database_version_id=46, name="ТЭЦ ПГУ ГСР Энерго (ПГУ-ТЭЦ)",
            name_ext="ТЭЦ ПГУ ГСР Энерго (Ижора)", numb=81, comp=1,
        ),
        ImportEquipmentGroupSetStation(
            id=81, station_id=3, equipment_group_type_id=8, database_version_id=46,
        ),
        ImportEquipmentGroupSetStation(
            id=82, station_id=3, equipment_group_type_id=None, database_version_id=46,
        ),
        ImportEquipmentGroupSet(equipment_group_id=901, equipment_group_set_station_id=81),
        ImportEquipmentGroupSet(equipment_group_id=902, equipment_group_set_station_id=82),
        ImportEquipmentGroupFuelParam(equipment_group_id=902),
    ])
    source_db.commit()

    removed, candidates, retained = service._remove_duplicate_composite_groups(
        target_equipment_group_id=901,
        station_id=3,
        version_id=46,
    )
    deleted, retained_groups = service._delete_unreferenced_equipment_groups(candidates)

    assert (removed, candidates, retained, deleted, retained_groups) == (1, {902}, 0, 1, 0)
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=901).count() == 1
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=901).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=902).count() == 0


def test_composite_group_clears_stale_type_without_machines_and_keeps_group(source_db):
    source_db.add_all([
        ImportEquipmentGroup(
            id=903, database_version_id=46, name="ТЭЦ ПГУ ГСР Энерго (ПГУ-ТЭЦ)",
            name_ext="ТЭЦ Ижорского з-да(ПГУ)", numb=1503, niv=1, main=81,
        ),
        ImportEquipmentGroupSetStation(
            id=83, station_id=3, equipment_group_type_id=1535, database_version_id=46,
        ),
        ImportEquipmentGroupSet(equipment_group_id=903, equipment_group_set_station_id=83),
    ])
    source_db.commit()

    removed = service._clear_composite_group_type_sets_without_machines(
        equipment_group_id=903,
        station_id=3,
        version_id=46,
    )

    assert removed == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=903).count() == 1
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=903).count() == 0


def test_import_reconciliation_reassigns_machine_and_fuel_data_from_empty_wrong_type_duplicate(source_db):
    group_name = "ТЭС Петербургтеплоэнерго (ГПА-ТЭЦ)"
    name_ext = "ТЭС Петербургтеплоэнерго (ГПА)"
    source_db.add_all([
        ImportEquipmentGroup(
            id=204, database_version_id=37, external_code="old", name=group_name,
            name_ext=name_ext, regional_district_id=3, regional_energy_system_id=4,
            numb=3606, niv=1, main=1478,
        ),
        ImportEquipmentGroup(
            id=205, database_version_id=37, external_code="target", name=group_name,
            name_ext=name_ext, regional_district_id=3, regional_energy_system_id=4,
            numb=3606, niv=1, main=1478,
        ),
        ImportEquipmentGroupSetStation(
            id=71, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=8, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=71),
        ImportMachine(id=501, database_version_id=37, id_station=2),
        ImportMachineFuelParam(
            machine_id=501, equipment_group_id=204, database_version_id=37
        ),
        ImportEquipmentGroupFuelParam(equipment_group_id=204),
    ])
    source_db.commit()

    removed, retained, candidate_group_ids = (
        service._remove_unused_mismatched_equipment_group_links(
            station_id=2,
            equipment_group_type_id=9,
            version_id=37,
            numb=3606,
            target_equipment_group_ids={205},
            matching_target_group_ids={205},
        )
    )
    deleted_groups, retained_groups = service._delete_unreferenced_equipment_groups(
        candidate_group_ids
    )

    assert (removed, retained, deleted_groups, retained_groups) == (1, 0, 1, 0)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 0
    assert source_db.query(ImportMachineFuelParam).filter_by(equipment_group_id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=205).count() == 1


def test_import_reconciliation_keeps_wrong_type_machine_from_another_station(source_db):
    group_name = "ТЭС Петербургтеплоэнерго (ГПА-ТЭЦ)"
    name_ext = "ТЭС Петербургтеплоэнерго (ГПА)"
    source_db.add_all([
        ImportEquipmentGroup(
            id=204, database_version_id=37, external_code="old", name=group_name,
            name_ext=name_ext, regional_district_id=3, regional_energy_system_id=4,
            numb=3606, niv=1, main=1478,
        ),
        ImportEquipmentGroup(
            id=205, database_version_id=37, external_code="target", name=group_name,
            name_ext=name_ext, regional_district_id=3, regional_energy_system_id=4,
            numb=3606, niv=1, main=1478,
        ),
        ImportEquipmentGroupSetStation(
            id=71, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=4, equipment_group_type_id=8, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=71),
        ImportMachine(id=501, database_version_id=37, id_station=4),
        ImportMachineFuelParam(
            machine_id=501, equipment_group_id=204, database_version_id=37
        ),
    ])
    source_db.commit()

    removed, retained, candidate_group_ids = (
        service._remove_unused_mismatched_equipment_group_links(
            station_id=2,
            equipment_group_type_id=9,
            version_id=37,
            numb=3606,
            target_equipment_group_ids={205},
            matching_target_group_ids={205},
        )
    )
    deleted_groups, retained_groups = service._delete_unreferenced_equipment_groups(
        candidate_group_ids
    )

    assert (removed, retained, deleted_groups, retained_groups) == (0, 1, 0, 1)
    assert source_db.query(ImportMachineFuelParam).filter_by(equipment_group_id=204).count() == 1
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=204).count() == 1


def test_import_reconciliation_keeps_wrong_type_link_when_fuel_data_still_uses_group(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="old", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="correct", numb=1),
        ImportEquipmentGroupSetStation(
            id=71, station_id=2, equipment_group_type_id=8, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=71),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportMachineFuelParam(machine_id=501, equipment_group_id=204),
    ])
    source_db.commit()

    removed, retained, candidate_group_ids = (
        service._remove_unused_mismatched_equipment_group_links(
            station_id=2,
            equipment_group_type_id=9,
            version_id=37,
            numb=1,
            target_equipment_group_ids={205},
        )
    )
    deleted_groups, retained_groups = service._delete_unreferenced_equipment_groups(
        candidate_group_ids
    )

    assert (removed, retained, deleted_groups, retained_groups) == (0, 1, 0, 1)
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=204).count() == 1


def test_import_reconciliation_keeps_group_referenced_by_other_fuel_data(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="old", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="correct", numb=1),
        ImportEquipmentGroupSetStation(
            id=71, station_id=2, equipment_group_type_id=8, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=71),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportEquipmentGroupFuelParam(equipment_group_id=204),
    ])
    source_db.commit()

    removed, retained, candidate_group_ids = (
        service._remove_unused_mismatched_equipment_group_links(
            station_id=2,
            equipment_group_type_id=9,
            version_id=37,
            numb=1,
            target_equipment_group_ids={205},
        )
    )
    deleted_groups, retained_groups = service._delete_unreferenced_equipment_groups(
        candidate_group_ids
    )

    assert (removed, retained, deleted_groups, retained_groups) == (1, 0, 0, 1)
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=204).count() == 0
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 1


def test_import_reconciliation_deletes_previously_orphaned_group_from_file_row(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="old", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="correct", numb=1),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
    ])
    source_db.commit()

    removed, retained, candidate_group_ids = (
        service._remove_unused_mismatched_equipment_group_links(
            station_id=2,
            equipment_group_type_id=9,
            version_id=37,
            numb=None,
            target_equipment_group_ids={205},
            previous_equipment_group_ids={204},
        )
    )
    deleted_groups, retained_groups = service._delete_unreferenced_equipment_groups(
        candidate_group_ids
    )

    assert (removed, retained, deleted_groups, retained_groups) == (0, 0, 1, 0)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 0


def test_import_reconciliation_removes_previous_group_after_machine_is_reassigned(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="old", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="correct", numb=1),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportMachineFuelParam(machine_id=501, equipment_group_id=205),
    ])
    source_db.commit()

    removed, retained, candidate_group_ids = (
        service._remove_unused_mismatched_equipment_group_links(
            station_id=2,
            equipment_group_type_id=9,
            version_id=37,
            numb=None,
            target_equipment_group_ids={205},
            previous_equipment_group_ids={204},
        )
    )
    deleted_groups, retained_groups = service._delete_unreferenced_equipment_groups(
        candidate_group_ids
    )

    assert (removed, retained, deleted_groups, retained_groups) == (1, 0, 1, 0)
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=204).count() == 0
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 0


def test_standalone_kotelnye_import_removes_only_other_types_for_current_group_and_version(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=801, database_version_id=46, name="Архангельские котельные", numb=3611),
        ImportEquipmentGroup(id=802, database_version_id=46, name="Другие котельные", numb=3612),
        ImportEquipmentGroupSetStation(
            id=101, station_id=None, equipment_group_type_id=1552, database_version_id=46
        ),
        ImportEquipmentGroupSetStation(
            id=102, station_id=None, equipment_group_type_id=1610, database_version_id=46
        ),
        ImportEquipmentGroupSetStation(
            id=103, station_id=2, equipment_group_type_id=1552, database_version_id=46
        ),
        ImportEquipmentGroupSetStation(
            id=104, station_id=None, equipment_group_type_id=1552, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=105, station_id=None, equipment_group_type_id=None, database_version_id=46
        ),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=101),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=102),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=103),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=104),
        ImportEquipmentGroupSet(equipment_group_id=801, equipment_group_set_station_id=105),
        ImportEquipmentGroupSet(equipment_group_id=802, equipment_group_set_station_id=101),
        ImportEquipmentGroupFuelParam(equipment_group_id=801),
    ])
    source_db.commit()

    removed = service._remove_non_target_standalone_equipment_group_type_sets(
        equipment_group_id=801,
        version_id=46,
        target_type_id=1610,
    )

    assert removed == 2
    remaining_links = {
        link.equipment_group_set_station_id
        for link in source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=801)
    }
    assert remaining_links == {102, 103, 104}
    assert source_db.query(ImportEquipmentGroupSet).filter_by(
        equipment_group_id=802, equipment_group_set_station_id=101
    ).count() == 1
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=801).count() == 1


def test_standalone_kotelnye_cleanup_expires_deleted_sets_from_loaded_group(source_db):
    group = ImportEquipmentGroup(
        id=899, database_version_id=46, name="Нижегородские котельные", numb=3800
    )
    source_db.add_all([
        group,
        ImportEquipmentGroupSetStation(
            id=899, station_id=None, equipment_group_type_id=1552, database_version_id=46
        ),
        ImportEquipmentGroupSetStation(
            id=900, station_id=None, equipment_group_type_id=1610, database_version_id=46
        ),
        ImportEquipmentGroupSet(equipment_group=group, equipment_group_set_station_id=899),
        ImportEquipmentGroupSet(equipment_group=group, equipment_group_set_station_id=900),
    ])
    source_db.commit()
    group = source_db.get(ImportEquipmentGroup, 899)
    assert len(group.equipment_group_links_v2) == 2

    removed = service._remove_non_target_standalone_equipment_group_type_sets(
        equipment_group_id=899, version_id=46, target_type_id=1610
    )

    assert removed == 1
    source_db.add(group)
    assert [link.equipment_group_set_station_id for link in group.equipment_group_links_v2] == [900]


def test_standalone_kotelnye_import_removes_unique_matching_station_group(source_db):
    name_ext = "ТЭЦ-15 Автовская(ВК)"
    source_db.add_all([
        ImportEquipmentGroup(
            id=901,
            database_version_id=37,
            name=name_ext,
            name_ext=name_ext,
            numb=1894,
            main=69,
        ),
        ImportEquipmentGroup(
            id=902,
            database_version_id=37,
            name="Автовская ТЭЦ (ТЭЦ-15) (котельная)",
            name_ext=name_ext,
            numb=1894,
            main=69,
        ),
        ImportEquipmentGroupSetStation(
            id=901, station_id=2, equipment_group_type_id=1282, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=902, equipment_group_set_station_id=901),
    ])
    source_db.commit()

    result = service._remove_station_bound_kotelnye_duplicates(
        source_db.get(ImportEquipmentGroup, 901),
        37,
        numb=1894,
        name_ext=name_ext,
        main=69,
    )

    assert result == (1, 1, 0)
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=902).count() == 0
    assert source_db.query(ImportEquipmentGroup).filter_by(id=902).count() == 0


def test_standalone_kotelnye_import_keeps_ambiguous_station_groups(source_db):
    name_ext = "ТЭЦ-15 Автовская(ВК)"
    source_db.add_all([
        ImportEquipmentGroup(
            id=911,
            database_version_id=37,
            name="Автовская ТЭЦ (ТЭЦ-15) (котельная)",
            name_ext=name_ext,
            numb=1894,
            main=69,
        ),
        ImportEquipmentGroup(
            id=912,
            database_version_id=37,
            name="Вторая котельная",
            name_ext=name_ext,
            numb=1894,
            main=69,
        ),
    ])
    source_db.commit()

    result = service._remove_station_bound_kotelnye_duplicates(
        ImportEquipmentGroup(id=910),
        37,
        numb=1894,
        name_ext=name_ext,
        main=69,
    )

    assert result == (0, 0, 0)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=911).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=912).count() == 1


def test_import_removes_duplicate_numb_group_without_machine_bindings(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="duplicate", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="target", numb=1),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
    ])
    source_db.commit()

    removed_links, deleted_groups, retained_groups = (
        service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})
    )

    assert (removed_links, deleted_groups, retained_groups) == (2, 2, 0)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 0
    assert source_db.query(ImportEquipmentGroup).filter_by(id=205).count() == 0


def test_import_duplicate_numb_cleanup_deletes_unlinked_empty_same_name_group(source_db):
    group_name = "Архангельская ТЭЦ (ТЭЦ-130 ата)"
    source_db.add_all([
        ImportEquipmentGroup(
            id=204, database_version_id=37, external_code="orphan", name=group_name, numb=1
        ),
        ImportEquipmentGroup(
            id=205, database_version_id=37, external_code="target", name=group_name, numb=1
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportMachineFuelParam(machine_id=501, equipment_group_id=205),
        ImportEquipmentGroupFuelParam(equipment_group_id=204),
    ])
    source_db.commit()

    result = service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})

    assert result == (0, 1, 1)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 0
    assert source_db.query(ImportEquipmentGroup).filter_by(id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=204).count() == 0


def test_import_duplicate_numb_cleanup_keeps_unlinked_group_outside_file_name_scope(source_db):
    source_db.add_all([
        ImportEquipmentGroup(
            id=204, database_version_id=37, external_code="orphan", name="Другая группа", numb=1
        ),
        ImportEquipmentGroup(
            id=205, database_version_id=37, external_code="target", name="Группа из файла", numb=1
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportMachineFuelParam(machine_id=501, equipment_group_id=205),
    ])
    source_db.commit()

    result = service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})

    assert result == (0, 0, 1)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=205).count() == 1


def test_import_duplicate_numb_cleanup_keeps_unlinked_group_with_machine_reference(source_db):
    group_name = "Архангельская ТЭЦ (ТЭЦ-130 ата)"
    source_db.add_all([
        ImportEquipmentGroup(
            id=204, database_version_id=37, external_code="orphan", name=group_name, numb=1
        ),
        ImportEquipmentGroup(
            id=205, database_version_id=37, external_code="target", name=group_name, numb=1
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportMachineFuelParam(machine_id=501, equipment_group_id=204),
        ImportMachineFuelParam(machine_id=502, equipment_group_id=205),
    ])
    source_db.commit()

    result = service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})

    assert result == (0, 0, 2)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 1
    assert source_db.query(ImportMachineFuelParam).filter_by(equipment_group_id=204).count() == 1


def test_import_duplicate_numb_cleanup_keeps_unlinked_group_when_transfer_would_conflict(source_db):
    group_name = "Архангельская ТЭЦ (ТЭЦ-130 ата)"
    source_db.add_all([
        ImportEquipmentGroup(
            id=204, database_version_id=37, external_code="orphan", name=group_name, numb=1
        ),
        ImportEquipmentGroup(
            id=205, database_version_id=37, external_code="target", name=group_name, numb=1
        ),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportMachineFuelParam(machine_id=501, equipment_group_id=205),
        ImportEquipmentGroupFuelParam(equipment_group_id=204),
        ImportEquipmentGroupFuelParam(equipment_group_id=205),
    ])
    source_db.commit()

    result = service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})

    assert result == (0, 0, 2)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=205).count() == 1
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(equipment_group_id=204).count() == 1


def test_import_keeps_duplicate_numb_group_when_machine_still_uses_it(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="duplicate", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="target", numb=1),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportMachineFuelParam(machine_id=501, equipment_group_id=204),
    ])
    source_db.commit()

    removed_links, deleted_groups, retained_groups = (
        service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})
    )

    assert (removed_links, deleted_groups, retained_groups) == (1, 1, 1)
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=204).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=205).count() == 0


def test_import_duplicate_numb_cleanup_keeps_group_with_other_fuel_references(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="duplicate", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="target", numb=1),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
        ImportEquipmentGroupFuelParam(equipment_group_id=204),
    ])
    source_db.commit()

    removed_links, deleted_groups, retained_groups = (
        service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})
    )

    assert (removed_links, deleted_groups, retained_groups) == (1, 1, 1)
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=204).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=205).count() == 0


def test_import_duplicate_numb_cleanup_preserves_group_links_outside_file_scope(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="duplicate", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=37, external_code="target", numb=1),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=73, station_id=4, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=73),
        ImportEquipmentGroupSet(equipment_group_id=205, equipment_group_set_station_id=72),
    ])
    source_db.commit()

    removed_links, deleted_groups, retained_groups = (
        service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})
    )

    assert (removed_links, deleted_groups, retained_groups) == (2, 1, 1)
    assert source_db.query(ImportEquipmentGroupSet).filter_by(
        equipment_group_id=204, equipment_group_set_station_id=72
    ).count() == 0
    assert source_db.query(ImportEquipmentGroupSet).filter_by(
        equipment_group_id=204, equipment_group_set_station_id=73
    ).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 1


def test_import_duplicate_numb_cleanup_is_scoped_to_database_version(source_db):
    source_db.add_all([
        ImportEquipmentGroup(id=204, database_version_id=37, external_code="target", numb=1),
        ImportEquipmentGroup(id=205, database_version_id=20, external_code="other-version", numb=1),
        ImportEquipmentGroupSetStation(
            id=72, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=204, equipment_group_set_station_id=72),
    ])
    source_db.commit()

    result = service._remove_unreferenced_duplicate_numb_groups({(2, 9, 37): 1})

    assert result == (0, 0, 0)
    assert source_db.query(ImportEquipmentGroup).filter_by(id=204).count() == 1
    assert source_db.query(ImportEquipmentGroupSet).filter_by(equipment_group_id=204).count() == 1


def test_import_without_fuel_version_keeps_native_ids(source_db):
    frame = pd.DataFrame({"id_station": [2], "id_machine": [12]})
    result = service._resolve_fuel_source_ids_for_import(frame, _versions()[1:])
    pd.testing.assert_frame_equal(result, frame)


def test_ambiguous_fuel_version_fails_before_processing(source_db):
    versions = _versions() + [SimpleNamespace(id=99, version_number="Другая (топливо)")]
    with pytest.raises(ValueError, match="несколько версий БД ТОПЛИВО"):
        service._resolve_fuel_source_ids_for_import(pd.DataFrame({"id_station": [1]}), versions)


def test_standalone_rows_do_not_require_fuel_version():
    frame = pd.DataFrame({"id_station": [None], "equipment_group": ["Котельные"]})
    pd.testing.assert_frame_equal(service._resolve_fuel_source_ids_for_import(frame, []), frame)


def test_machine_external_code_wins_over_signature_in_every_version(source_db, monkeypatch):
    monkeypatch.setattr(service, "_get_station_family_for_import", lambda station: (
        source_db.query(ImportStation).filter_by(external_code=station.external_code).all()
    ))
    monkeypatch.setattr(service, "_get_machine_company_identity_keys_for_import", lambda *a, **kw: set())
    monkeypatch.setattr(service, "_get_station_machine_company_ids_for_import", lambda *a: set())

    machines = service._get_machine_family_for_import(source_db.get(ImportMachine, 11), anchor_station_id=1)

    assert [machine.id for machine in machines] == [11, 12, 13]
    assert [machine.database_version_id for machine in machines] == [20, 37, 46]


def test_legacy_signature_matching_remains_when_external_code_has_no_analog(source_db, monkeypatch):
    source_db.get(ImportMachine, 12).external_code = "changed-legacy-code"
    source_db.get(ImportMachine, 13).external_code = "changed-legacy-code-2"
    source_db.flush()
    monkeypatch.setattr(service, "_get_station_family_for_import", lambda station: (
        source_db.query(ImportStation).filter_by(external_code=station.external_code).all()
    ))
    monkeypatch.setattr(service, "_get_machine_company_identity_keys_for_import", lambda *a, **kw: set())
    monkeypatch.setattr(service, "_get_station_machine_company_ids_for_import", lambda *a: set())

    machines = service._get_machine_family_for_import(source_db.get(ImportMachine, 11), anchor_station_id=1)

    assert [machine.id for machine in machines] == [11, 14, 13]


def test_shared_numb_uses_unique_unlinked_group_matching_source_name_ext(source_db):
    source_db.add_all([
        ImportEquipmentGroup(
            id=301,
            database_version_id=37,
            external_code="shared",
            name="ТЭЦ-3 и ТЭЦ-4",
            name_ext="Общий внешний ключ",
            numb=84,
        ),
        ImportEquipmentGroup(
            id=302,
            database_version_id=37,
            external_code="station-3",
            name="ТЭЦ-3",
            name_ext="Общий внешний ключ",
            numb=84,
        ),
        ImportEquipmentGroup(
            id=303,
            database_version_id=37,
            external_code="station-4",
            name="ТЭЦ-4",
            name_ext="Имя станции 4",
            numb=84,
        ),
        ImportEquipmentGroupSetStation(
            id=301, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSetStation(
            id=302, station_id=4, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=302, equipment_group_set_station_id=301),
        ImportEquipmentGroupSet(equipment_group_id=303, equipment_group_set_station_id=302),
    ])
    source_db.commit()

    pair_to_numb = {(2, 9, 37): 84, (4, 9, 37): 84}
    pair_to_name_exts = {
        (2, 9, 37): {"Общий внешний ключ"},
        (4, 9, 37): {"Имя станции 4"},
    }

    assert service._find_shared_unlinked_group_targets(
        pair_to_numb, pair_to_name_exts
    ) == {(2, 9, 37): 301, (4, 9, 37): 301}
    assert service._find_shared_unlinked_group_targets(
        pair_to_numb,
        {(2, 9, 37): {"Общий внешний ключ"}, (4, 9, 37): set()},
    ) == {}

    source_db.add(
        ImportEquipmentGroup(
            id=304,
            database_version_id=37,
            external_code="ambiguous-shared",
            name="Еще одна без связи",
            name_ext="Общий внешний ключ",
            numb=84,
        )
    )
    source_db.commit()
    assert service._find_shared_unlinked_group_targets(
        pair_to_numb, pair_to_name_exts
    ) == {}


def test_shared_group_cleanup_transfers_machine_and_safe_references(source_db):
    source_db.add_all([
        ImportEquipmentGroup(
            id=401,
            database_version_id=37,
            external_code="shared-target",
            name="ТЭЦ-3 и ТЭЦ-4",
            name_ext="Общий внешний ключ",
            numb=84,
        ),
        ImportEquipmentGroup(
            id=402,
            database_version_id=37,
            external_code="station-group",
            name="ТЭЦ-3",
            name_ext="Общий внешний ключ",
            numb=84,
        ),
        ImportEquipmentGroupSetStation(
            id=401, station_id=2, equipment_group_type_id=9, database_version_id=37
        ),
        ImportEquipmentGroupSet(equipment_group_id=402, equipment_group_set_station_id=401),
        ImportMachine(
            id=501,
            database_version_id=37,
            external_code="machine-501",
            id_station=2,
            machine_number="1",
            machine_name="Агрегат",
        ),
        ImportMachineFuelParam(
            machine_id=501, equipment_group_id=402, database_version_id=37
        ),
        ImportEquipmentGroupFuelParam(equipment_group_id=402),
    ])
    source_db.commit()

    removed, retained, candidates = service._remove_unused_mismatched_equipment_group_links(
        station_id=2,
        equipment_group_type_id=9,
        version_id=37,
        numb=84,
        target_equipment_group_ids={401},
        previous_equipment_group_ids={402},
        matching_target_group_ids={401},
    )
    deleted, retained_groups = service._delete_unreferenced_equipment_groups(candidates)

    assert (removed, retained, deleted, retained_groups) == (1, 0, 1, 0)
    assert source_db.query(ImportMachineFuelParam).filter_by(
        equipment_group_id=401
    ).count() == 1
    assert source_db.query(ImportEquipmentGroupFuelParam).filter_by(
        equipment_group_id=401
    ).count() == 1
    assert source_db.query(ImportEquipmentGroup).filter_by(id=402).count() == 0
