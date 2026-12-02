import re
from types import SimpleNamespace

import pytest

from app.common.models.database_version_model import DatabaseVersion
from app.extensions import db
from app.generation.models.machine.machine_model import Machine
from app.generation.models.machine.machine_power_model import MachinePower
from app.generation.models.station.station_model import Station
from app.generation.prospective_places.models import (
    MachineProspectivePlaceAES,
    ProspectivePlaceTypeAES,
    ProspectivePlaceTypeGAES,
    ProspectivePlaceTypeGES,
    StationProspectivePlaceAES,
    StationProspectivePlaceGAES,
    StationProspectivePlaceGES,
)
from app.rational_structure.models import RationalStructureCalculationTechnology
from app.rational_structure.services import calculation_parameters_services
from app.rational_structure.services.thermal_equipment_groups import (
    thermal_fuel_category, thermal_machine_is_beyond_sipr_horizon,
)
from app.rational_structure.services.calculation_parameters_services import (
    build_calculation_parameters_context,
    create_calculation,
    populate_calculation_technology_field,
    save_calculation_table_cell,
)
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import EquipmentGroupType
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import TechnologyAvailability
from app.refdata.models.refdata_for_stations.technologies.technology_type_model import TechnologyType
from app.refdata.models.territories.regional_district_model import RegionalDistrict
from app.refdata.services import year_management_services
from test_calculation_pages import calculation_database, database, http_client
from equipment_group_test_data import insert_equipment_group_types as _insert_equipment_group_types


def _patch_territory_runtime_sources(monkeypatch, machine_fuel_categories):
    from app.rational_structure.services import territory_equipment_services

    fuel_codes = {"gas": "GAZ", "coal": "UGOL", "other": "MAZUT"}
    machines = db.session.query(
        Machine, Station.name, RegionalDistrict.id_energy_zone,
    ).join(Station, Station.id == Machine.id_station).join(
        RegionalDistrict, RegionalDistrict.id == Station.id_regional_district,
    ).filter(Machine.id.in_(machine_fuel_categories)).all()
    runtime_rows = [{
        "station_id": machine.id_station,
        "machine_id": machine.id,
        "pgu_machine_id": None,
        "energy_zone_id": zone_id,
        "equipment_group_type_id": machine.id_equipment_group,
        "technology_type_id": machine.id_technology_type,
        "fuel_code": fuel_codes[machine_fuel_categories[machine.id]],
        "values": {
            "G": station_name, "H": machine.machine_number,
            "L": machine.machine_name, "AS": None,
            "BC": machine.date_decompressing_expected,
        },
    } for machine, station_name, zone_id in machines]
    groups = EquipmentGroupType.query.filter_by(database_version_id=1).all()
    technologies = TechnologyType.query.filter_by(database_version_id=1).all()
    powers = [
        (machine_id, None, year, power)
        for machine_id, year, power in db.session.query(
            MachinePower.id_machine, MachinePower.year_number, MachinePower.p_ust,
        ).filter(MachinePower.database_version_id == 1).all()
    ]
    monkeypatch.setattr(
        territory_equipment_services, "load_territory_equipment_sources",
        lambda _version: (runtime_rows, groups, technologies, powers, 2024),
    )


@pytest.mark.parametrize(("fuel_type_name", "expected"), [
    ("газ", "gas"),
    ("уголь", "coal"),
    ("прочее", "other"),
    (None, "other"),
])
def test_machine_fuel_type_category(fuel_type_name, expected):
    assert calculation_parameters_services._machine_fuel_type_category(fuel_type_name) == expected


@pytest.mark.parametrize(("tes_type_name", "expected"), [
    ("ПГУ", "ПГУ – группа оборудования не определена"),
    (None, "ТЭС – группа оборудования не определена"),
])
def test_legacy_thermal_group_label_is_explicitly_unclassified(tes_type_name, expected):
    assert calculation_parameters_services._unclassified_thermal_group_label(tes_type_name) == expected


@pytest.mark.parametrize(("expected_year", "exploitation_year", "expected"), [
    (2030, None, False),
    (2031, None, True),
    (None, 2031, True),
    (2032, 2024, False),
])
def test_thermal_sipr_horizon_includes_last_sipr_year(
    expected_year, exploitation_year, expected,
):
    assert thermal_machine_is_beyond_sipr_horizon(
        expected_year, exploitation_year, 2024, 2030,
    ) is expected


def test_pmin_defaults_follow_technology_and_fuel():
    cases = [
        ("АЭС", "АЭС", None, 1),
        ("ТЭС", "Блоки 1200К (газ)", "gas", 0.4),
        ("ТЭС", "Блоки К-150 (уголь)", "coal", 0.6),
        ("ТЭС", "Блоки иной технологии", "other", 0),
        ("КЭС газ", "КЭС газ", None, 0.4),
        ("ТЭЦ уголь", "ТЭЦ уголь", None, 0.6),
        ("ГЭС", "Газовая ГЭС", "gas", 0),
    ]
    for type_name, technology_name, fuel_category, expected in cases:
        assert calculation_parameters_services._technology_minimum_power(
            SimpleNamespace(name=type_name), technology_name, fuel_category,
        ) == expected


@pytest.mark.parametrize("type_name,group_name,block_type,expected", [
    ("ВИЭ", "ВЭС", None, 0),
    ("ВИЭ", "СЭС", None, 0),
    ("ГТУ", None, None, 0),
    ("ТЭС", "ГТУ-ТЭЦ", "Блочная", 0),
    ("ТЭС", "Блоки К-90", "Неблочная", 0),
    ("КЭС газ", "КЭС", "Неблочная", 0),
    ("ТЭЦ уголь", "ТЭЦ", "Неблочная", 0),
    ("ТЭС", "Блоки К-150", "Блочная", 0.33),
    ("ТЭС", None, None, 0.33),
    ("АЭС", "БН-800", "Блочная", 0.33),
    ("ГЭС", None, None, 0.33),
    ("Накопитель (ГАЭС)", None, None, 0.33),
])
def test_transmission_cost_defaults(type_name, group_name, block_type, expected):
    group = SimpleNamespace(name=group_name, technology_block_type=block_type) if group_name else None
    assert calculation_parameters_services._technology_transmission_cost(
        SimpleNamespace(name=type_name), group,
    ) == expected


def test_thermal_technology_number_uses_group_name_and_fuel():
    technology_type = SimpleNamespace(name="ТЭС")
    technology_types = [
        SimpleNamespace(id=1, name="ТЭЦ газ", display_order=11),
        SimpleNamespace(id=2, name="КЭС газ", display_order=12),
        SimpleNamespace(id=3, name="КЭС уголь", display_order=13),
        SimpleNamespace(id=4, name="ТЭЦ уголь", display_order=14),
    ]
    cases = [
        ("ТЭЦ<90 ата (Р)", "gas", 11),
        ("ГПА-ТЭЦ", "gas", 11),
        ("ГПА-КЭС", "gas", 12),
        ("КЭС<=90 ата", "gas", 12),
        ("Блоки 200К", "gas", 12),
        ("Блок 1200К", "gas", 12),
        ("Блок 1200Л", "gas", 12),
        ("Блоки К-90 газ", "coal", 13),
        ("ТЭЦ-90 ата", "coal", 14),
    ]

    for group_name, fuel_category, expected_number in cases:
        number = calculation_parameters_services._technology_number_for_row(
            technology_type,
            SimpleNamespace(name=group_name),
            fuel_category,
            technology_types,
        )
        assert number == expected_number


def test_legacy_technology_id_resolves_through_equipment_group_station_type(
    calculation_database, monkeypatch,
):
    TechnologyType.__table__.create(db.engine)
    db.session.execute(StationType.__table__.insert(), {
        "id": 2, "name": "ВЭС", "database_version_id": 1,
    })
    db.session.execute(TechnologyType.__table__.insert(), [
        {"id": 101, "name": "ТЭС", "database_version_id": 1},
        {"id": 107, "name": "КЭС уголь", "database_version_id": 1},
    ])
    _insert_equipment_group_types([
        {
            "id": 101,
            "name": "Блоки К-90 газ",
            "id_station_type": 1,
            "database_version_id": 1,
        },
        {
            "id": 102,
            "name": "ВЭС группа",
            "id_station_type": 2,
            "database_version_id": 1,
        },
    ])
    db.session.execute(Station.__table__.insert(), {
        "id": 3,
        "name": "ВЭС Альфа",
        "external_code": "station-wind-alpha",
        "id_station_type": 2,
        "id_regional_district": 1,
        "database_version_id": 1,
    })
    db.session.query(Machine).filter_by(id=1).update({Machine.id_equipment_group: 101})
    db.session.execute(Machine.__table__.insert(), {
        "id": 3,
        "id_station": 3,
        "machine_number": "1",
        "machine_name": "Ветроагрегат Альфа",
        "external_code": "machine-wind-alpha",
        "id_equipment_group": 102,
        "database_version_id": 1,
    })
    db.session.add_all([
        MachinePower(id_machine=1, year_number=2042, p_ust=100, database_version_id=1),
        MachinePower(id_machine=3, year_number=2042, p_ust=50, database_version_id=1),
    ])
    db.session.commit()
    monkeypatch.setattr(
        year_management_services,
        "get_current_year_info",
        lambda _version_id: {"sipr_end": 2030, "current_year": 2024},
    )
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2041)
    monkeypatch.setattr(
        calculation_parameters_services,
        "_technology_fuel_categories",
        lambda _version_id: {1: "gas", 3: "other"},
    )

    legacy_rows = [
        SimpleNamespace(
            id=999,
            energy_zone_id=1,
            technology_type_id=107,
            equipment_group_type_id=101,
            planned_station_id=None,
            fuel_category="gas",
            name="Блоки К-90 газ",
            technology_number=5,
            source_row=1,
            numeric_values={},
        ),
        SimpleNamespace(
            id=1000,
            energy_zone_id=1,
            technology_type_id=107,
            equipment_group_type_id=102,
            planned_station_id=None,
            fuel_category=None,
            name="ВЭС",
            technology_number=7,
            source_row=2,
            numeric_values={},
        ),
    ]
    rows = calculation_parameters_services._technology_context_rows(
        SimpleNamespace(technologies=legacy_rows),
        1,
        calculation_parameters_services._energy_zones(1),
        2042,
    )

    assert [(row["name"], [item["machine_id"] for item in row["aggregates"]]) for row in rows] == [
        ("Блоки К-90 газ", [1]),
        ("ВЭС", [3]),
    ]


def test_technology_names_are_created_for_each_zone_and_only_current_version_groups(
    calculation_database, http_client, monkeypatch,
):
    TechnologyType.__table__.create(db.engine)
    db.session.execute(StationType.__table__.insert(), [{
        "id": 2,
        "name": "АЭС",
        "display_order": 1,
        "database_version_id": 1,
    }])
    db.session.query(StationType).filter_by(id=1).update({StationType.display_order: 2})
    db.session.execute(TechnologyType.__table__.insert(), [
        {"id": 101, "name": "ТЭС", "display_order": 1, "database_version_id": 1},
        {"id": 102, "name": "АЭС", "display_order": 2, "database_version_id": 1},
        {"id": 103, "name": "ГЭС", "display_order": 3, "database_version_id": 1},
        {"id": 104, "name": "ГАЭС", "display_order": 4, "database_version_id": 1},
        {"id": 105, "name": "КЭС газ", "display_order": 5, "database_version_id": 1},
        {"id": 106, "name": "ТЭЦ уголь", "display_order": 6, "database_version_id": 1},
        {"id": 107, "name": "КЭС уголь", "display_order": 7, "database_version_id": 1},
    ])
    db.session.execute(TechnologyAvailability.__table__.insert(), [{
        "id": 801,
        "name": "Закрытая",
        "database_version_id": 1,
    }])
    _insert_equipment_group_types([
        {
            "id": 101,
            "name": "Блоки К-90 газ",
            "display_order": 1,
            "id_station_type": 1,
            "id_technology_availability": 801,
            "database_version_id": 1,
            "tes_technology_subtype": "Блочная",
        },
        {
            "id": 102,
            "name": "Блоки К-150 газ",
            "display_order": 2,
            "id_station_type": 1,
            "id_technology_availability": 801,
            "database_version_id": 1,
            "tes_technology_subtype": "Неблочная",
        },
        {
            "id": 103,
            "name": "БН-600, 800",
            "display_order": 1,
            "id_station_type": 2,
            "id_technology_availability": 801,
            "database_version_id": 1,
            "tes_technology_subtype": "Блочная",
        },
        {
            "id": 104,
            "name": "ТЭС без агрегата",
            "display_order": 3,
            "id_station_type": 1,
            "id_technology_availability": None,
            "database_version_id": 1,
            "tes_technology_subtype": None,
        },
        {
            "id": 201,
            "name": "ГЭС другой версии",
            "display_order": 1,
            "id_station_type": 3,
            "id_technology_availability": None,
            "database_version_id": 2,
            "tes_technology_subtype": None,
        },
        {
            "id": 0,
            "name": "Не указано",
            "display_order": None,
            "id_station_type": None,
            "id_technology_availability": None,
            "database_version_id": 1,
            "tes_technology_subtype": None,
        },
    ])
    db.session.execute(ProspectivePlaceTypeGES.__table__.insert(), [
        {"id": 301, "name": "Площадки размещения новых ГЭС"},
        {"id": 302, "name": "Перечень ГЭС в соответствии с Генеральной схемой до 2042 года. Распоряжение Правительства от 30.12.2024 №4153-р"},
    ])
    db.session.execute(ProspectivePlaceTypeGAES.__table__.insert(), [
        {"id": 401, "name": "Площадки размещения новых ГАЭС"},
    ])
    db.session.execute(ProspectivePlaceTypeAES.__table__.insert(), [{"id": 701, "name": "Перспективная АЭС"}])
    db.session.execute(StationProspectivePlaceAES.__table__.insert(), [{
        "id": 702,
        "site_name": "Перспективная АЭС",
        "id_regional_district": 1,
        "database_version_id": 1,
    }])
    db.session.execute(MachineProspectivePlaceAES.__table__.insert(), [{
        "id": 703,
        "id_station_prospective_place_aes": 702,
        "id_prospective_place_type": 701,
        "unit_type": "БРЕСТ-ОД-300",
        "station_block_number": "1",
        "database_version_id": 1,
    }])
    db.session.execute(StationProspectivePlaceGES.__table__.insert(), [
        {
            "id": 501,
            "site_name": "Новая ГЭС",
            "id_regional_district": 1,
            "id_prospective_place_type_ges": 301,
            "database_version_id": 1,
        },
        {
            "id": 502,
            "site_name": "ГЭС генеральной схемы",
            "id_regional_district": 1,
            "id_prospective_place_type_ges": 302,
            "database_version_id": 1,
        },
    ])
    db.session.execute(StationProspectivePlaceGAES.__table__.insert(), [{
        "id": 601,
        "site_name": "Новая ГАЭС",
        "id_regional_district": 1,
        "id_prospective_place_type_gaes": 401,
        "database_version_id": 1,
    }])
    db.session.execute(Station.__table__.insert(), [{
        "id": 3,
        "name": "АЭС Альфа",
        "external_code": "station-aes-alpha",
        "id_station_type": 2,
        "id_regional_district": 1,
        "database_version_id": 1,
    }, {
        "id": 4,
        "name": "АЭС Бета",
        "external_code": "station-aes-beta",
        "id_station_type": 2,
        "id_regional_district": 1,
        "database_version_id": 1,
    }, {
        "id": 5,
        "name": "Кольская АЭС-2",
        "external_code": "station-aes-2",
        "id_station_type": 2,
        "id_regional_district": 1,
        "database_version_id": 1,
    }])
    db.session.execute(Machine.__table__.insert(), [
        {
            "id": 3,
            "id_station": 3,
            "machine_number": "4",
            "machine_name": "БН-800",
            "external_code": "machine-bn-800",
            "id_equipment_group": 103,
            "database_version_id": 1,
        },
        {
            "id": 4,
            "id_station": 1,
            "machine_number": "5",
            "machine_name": "Турбина Альфа 2",
            "external_code": "machine-tes-alpha-2",
            "id_equipment_group": 101,
            "database_version_id": 1,
        },
        {
            "id": 5,
            "id_station": 4,
            "machine_number": "1",
            "machine_name": "ВВЭР 600",
            "external_code": "machine-aes-beta-1",
            "id_equipment_group": 103,
            "database_version_id": 1,
        },
        {
            "id": 6,
            "id_station": 3,
            "machine_number": "6",
            "machine_name": "Выведенный агрегат",
            "external_code": "machine-aes-retired",
            "id_equipment_group": 103,
            "database_version_id": 1,
        },
        {
            "id": 7,
            "id_station": 5,
            "machine_number": "1",
            "machine_name": "ВВЭР-С/600",
            "external_code": "machine-aes-2-1",
            "id_equipment_group": 103,
            "database_version_id": 1,
        },
        {
            "id": 8,
            "id_station": 5,
            "machine_number": "2",
            "machine_name": "ВВЭР-С/600",
            "external_code": "machine-aes-2-2",
            "id_equipment_group": 103,
            "database_version_id": 1,
        },
    ])
    db.session.add_all([
        MachinePower(id_machine=3, year_number=2024, p_ust=800, database_version_id=1),
        MachinePower(id_machine=4, year_number=2024, p_ust=110, database_version_id=1),
        MachinePower(id_machine=5, year_number=2021, p_ust=600, database_version_id=1),
        MachinePower(id_machine=5, year_number=2024, p_ust=0, database_version_id=1),
    ])
    db.session.execute(
        Machine.__table__.update().where(Machine.id == 1).values(id_equipment_group=101)
    )
    db.session.execute(
        Machine.__table__.update().where(Machine.id == 2).values(id_equipment_group=102)
    )
    db.session.query(MachinePower).filter_by(id_machine=1).update({MachinePower.p_ust: 90})
    db.session.query(MachinePower).filter_by(id_machine=2).update({MachinePower.p_ust: 250})
    db.session.query(MachinePower).filter_by(id_machine=3).update({MachinePower.p_ust: 800})
    monkeypatch.setattr(
        year_management_services,
        "get_current_year_info",
        lambda _version_id: {"sipr_end": 2030, "current_year": 2024},
    )
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2041)
    monkeypatch.setattr(
        calculation_parameters_services,
        "_resolve_technology_quantity_year",
        lambda *_args: 2042,
    )
    db.session.add_all([
        MachinePower(id_machine=1, year_number=2030, p_ust=90, database_version_id=1),
        MachinePower(id_machine=2, year_number=2030, p_ust=250, database_version_id=1),
        MachinePower(id_machine=1, year_number=2042, p_ust=110, database_version_id=1),
        MachinePower(id_machine=2, year_number=2042, p_ust=300, database_version_id=1),
        MachinePower(id_machine=3, year_number=2042, p_ust=1000, database_version_id=1),
        MachinePower(id_machine=4, year_number=2042, p_ust=130, database_version_id=1),
        MachinePower(id_machine=5, year_number=2042, p_ust=600, database_version_id=1),
        MachinePower(id_machine=6, year_number=2042, p_ust=0, database_version_id=1),
        MachinePower(id_machine=7, year_number=2024, p_ust=0, database_version_id=1),
        MachinePower(id_machine=7, year_number=2042, p_ust=600, database_version_id=1),
        MachinePower(id_machine=8, year_number=2024, p_ust=0, database_version_id=1),
        MachinePower(id_machine=8, year_number=2042, p_ust=600, database_version_id=1),
        MachinePower(id_machine=3, year_number=2041, p_ust=1200, database_version_id=1),
        MachinePower(id_machine=5, year_number=2041, p_ust=700, database_version_id=1),
        MachinePower(id_machine=7, year_number=2041, p_ust=700, database_version_id=1),
        MachinePower(id_machine=8, year_number=2041, p_ust=700, database_version_id=1),
    ])
    db.session.commit()
    monkeypatch.setattr(
        calculation_parameters_services,
        "_technology_fuel_categories",
        lambda _version_id: {1: "gas", 2: "coal", 4: "other"},
    )

    context = build_calculation_parameters_context(1)
    rows = context["technology_rows"]

    assert len(rows) == 3
    assert len({(row["zone_number"], row["name"]) for row in rows}) == len(rows)
    assert [(row["zone_number"], row["name"]) for row in rows] == [
        ("1", "АЭС"),
        ("1", "АЭС Бета"),
        ("1", "Кольская АЭС-2"),
    ]
    assert [row["technology_number"] for row in rows] == [2, 2, 2]
    rows_by_name = {row["name"]: row for row in rows}
    assert "Прочие" not in rows_by_name
    assert rows_by_name["АЭС Бета"]["planned_station_id"] == 4
    assert rows_by_name["Кольская АЭС-2"]["planned_station_id"] == 5
    assert [(aggregate["number"], aggregate["name"])
            for aggregate in rows_by_name["АЭС Бета"]["aggregates"]] == [("1", "ВВЭР 600")]
    assert [(aggregate["number"], aggregate["name"])
            for aggregate in rows_by_name["Кольская АЭС-2"]["aggregates"]] == [
                ("1", "ВВЭР-С/600"), ("2", "ВВЭР-С/600")
            ]
    model_rows_by_name = {row.name: row for row in context["calculation"].technologies}
    assert model_rows_by_name["Блоки К-90 газ"].fuel_category == "gas"
    assert model_rows_by_name["Блоки К-150 газ (уголь)"].fuel_category == "coal"
    assert model_rows_by_name["Блоки К-90 газ"].technology_type_id == 101
    assert model_rows_by_name["Блоки К-90 газ"].equipment_group_type_id == 101
    assert model_rows_by_name["Блоки К-90 газ"].numeric_values["unit_power"] == 110
    assert model_rows_by_name["Блоки К-90 газ"].numeric_values["quantity_min"] == 1
    assert model_rows_by_name["Блоки К-90 газ"].numeric_values["quantity_mod"] == 1
    assert model_rows_by_name["Блоки К-90 газ"].numeric_values["quantity_max"] == 2
    assert {row.fuel_category for row in context["calculation"].technologies
            if row.technology_type_id == 101} == {"gas", "coal", "other"}
    assert "Прочие" in model_rows_by_name
    assert model_rows_by_name["АЭС Бета"].technology_type_id == 102
    assert model_rows_by_name["АЭС Бета"].planned_station_id == 4
    assert model_rows_by_name["АЭС Бета"].numeric_values["quantity_min"] == 0
    assert model_rows_by_name["АЭС Бета"].numeric_values["quantity_max"] == 1
    assert model_rows_by_name["Кольская АЭС-2"].planned_station_id == 5
    assert model_rows_by_name["Кольская АЭС-2"].numeric_values["quantity_min"] == 0
    assert model_rows_by_name["Кольская АЭС-2"].numeric_values["quantity_max"] == 2
    assert model_rows_by_name["АЭС"].technology_type_id == 102
    assert model_rows_by_name["АЭС"].numeric_values["unit_power"] == 1000
    assert [(aggregate["number"], aggregate["name"])
            for aggregate in rows_by_name["АЭС"]["aggregates"]] == [("4", "БН-800")]
    assert model_rows_by_name["Блоки К-150 газ (уголь)"].numeric_values["unit_power"] == 1
    assert model_rows_by_name["Блоки К-150 газ (уголь)"].numeric_values["quantity_min"] == 300
    assert model_rows_by_name["Блоки К-150 газ (уголь)"].numeric_values["quantity_mod"] == 250
    assert model_rows_by_name["Блоки К-150 газ (уголь)"].numeric_values["quantity_max"] == 550
    assert "ТЭС без агрегата" not in model_rows_by_name
    with pytest.raises(ValueError, match="заполняется автоматически"):
        save_calculation_table_cell(
            1, context["calculation"].id, "technology",
            model_rows_by_name["Блоки К-90 газ"].id, "unit_power", "123", "tester",
        )
    model_rows_by_name["Блоки К-90 газ"].numeric_values = {"unit_power": 123}
    for row in context["calculation"].technologies:
        if row.technology_type_id == 101:
            row.technology_number = None
    db.session.commit()
    assert "БРЕСТ" not in model_rows_by_name
    assert "Новая ГЭС" not in model_rows_by_name
    assert "Новая ГАЭС" not in model_rows_by_name
    assert "ГЭС генеральной схемы" not in model_rows_by_name
    assert "ГЭС другой версии" not in model_rows_by_name

    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    response = client.get(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}"
    )
    assert response.status_code == 200
    rendered = response.get_data(as_text=True)
    assert 'Ред., <span class="rs-technology-unit">МВт</span>' in rendered
    assert 'Pmin, <span class="rs-technology-unit">о.е.</span>' in rendered
    assert 'Кап. затраты, <span class="rs-technology-unit">млн&nbsp;руб./МВт</span>' in rendered
    assert 'Затраты на мод., <span class="rs-technology-unit">млн&nbsp;руб./МВт</span>' in rendered
    assert 'Топл. затраты, <span class="rs-technology-unit">руб./кВт.ч</span>' in rendered
    assert 'Затраты на передачу ЕНЭС, <span class="rs-technology-unit">руб./кВт.ч</span>' in rendered
    assert 'Усл. пост. затраты, <span class="rs-technology-unit">млн&nbsp;руб./МВт.год</span>' in rendered
    assert 'карточки ТЭП.' in rendered
    assert 'data-technology-filter-column="18"><span class="rs-technology-unit">кг/тут</span>' in rendered
    assert 'data-technology-filter-column="19"><span class="rs-technology-unit">г/кВт.ч</span>' in rendered
    number_inputs = re.findall(r'<input[^>]*data-field="technology_number"[^>]*>', rendered)
    assert [re.search(r'value="([^"]*)"', item).group(1) for item in number_inputs] == [
        "2", "2", "2",
    ]
    number_input = re.search(
        r'<input[^>]*data-field="technology_number"[^>]*>',
        rendered,
    )
    assert number_input is not None
    assert 'data-allow-empty="true"' in number_input.group(0)
    assert " required" not in number_input.group(0)
    assert " readonly" in number_input.group(0)
    assert "rs-technology-readonly-input" in number_input.group(0)
    for field in ("unit_power", "minimum_power", "standard_deviation", "transmission_cost", "quantity_min", "quantity_mod", "quantity_max"):
        inputs = re.findall(rf'<input[^>]*data-field="{field}"[^>]*>', rendered)
        assert len(inputs) == 3
        assert all((" readonly" in item) == (field in {"unit_power", "minimum_power", "quantity_min", "quantity_mod"})
                   for item in inputs)
        assert all(("rs-technology-readonly-input" in item) == (field in {"unit_power", "minimum_power", "quantity_min", "quantity_mod"})
                   for item in inputs)
    assert "territory-equipment-toggle" in rendered
    assert "Учтенные агрегаты" in rendered
    assert "technology-equipment-" in rendered
    expected_dropdowns = sum(bool(row.get("aggregates")) for row in context["technology_rows"])
    assert rendered.count('aria-label="Состав агрегатов:') == expected_dropdowns
    assert 'aria-label="Состав агрегатов: АЭС, энергозона 1"' in rendered
    assert 'href="/stations/4">АЭС Бета</a>' in rendered
    assert 'href="/stations/5">Кольская АЭС-2</a>' in rendered

    refreshed = build_calculation_parameters_context(1, context["calculation"].id)
    assert len(refreshed["technology_rows"]) == 3
    refreshed_by_name = {row["name"]: row for row in refreshed["technology_rows"]}
    assert "Блоки К-90 газ" not in refreshed_by_name
    assert refreshed_by_name["АЭС"]["numeric_values"]["unit_power"] == "1000"
    assert refreshed_by_name["АЭС Бета"]["numeric_values"]["unit_power"] == "600"
    assert refreshed_by_name["АЭС Бета"]["numeric_values"]["quantity_min"] == "0.0"
    assert refreshed_by_name["АЭС Бета"]["numeric_values"]["quantity_max"] == "1.0"
    assert refreshed_by_name["Кольская АЭС-2"]["numeric_values"]["quantity_min"] == "0.0"
    assert refreshed_by_name["Кольская АЭС-2"]["numeric_values"]["quantity_max"] == "2.0"

    next_calculation = create_calculation(1, "tester")
    next_context = build_calculation_parameters_context(1, next_calculation.id)
    assert len(next_context["technology_rows"]) == 3
    assert next_calculation.technologies[0].calculation_id == next_calculation.id


def test_technology_fuel_categories_match_territory_fuel_groups():
    assert thermal_fuel_category("GAZ") == "gas"
    assert thermal_fuel_category("ISK_GAZ") == "gas"
    assert thermal_fuel_category("UGOL") == "coal"
    assert thermal_fuel_category("MAZUT") is None
    assert thermal_fuel_category(None) is None


def test_thermal_rows_are_created_by_availability_and_display_order(
    calculation_database, monkeypatch,
):
    TechnologyType.__table__.create(db.engine, checkfirst=True)
    db.session.execute(TechnologyType.__table__.insert(), [{
        "id": 901, "name": "ТЭС", "display_order": 1, "database_version_id": 1,
    }])
    db.session.execute(TechnologyAvailability.__table__.insert(), [{
        "id": 901, "name": "Закрытая", "database_version_id": 1,
    }, {
        "id": 902, "name": "Открытая", "database_version_id": 1,
    }])
    _insert_equipment_group_types([
        {"id": 901, "name": "ПГУ-ТЭЦ 1", "display_order": 30, "id_station_type": 1, "id_technology_availability": 901,
         "tes_technology_subtype": "Блочная", "database_version_id": 1},
        {"id": 902, "name": "ПГУ-ТЭЦ 2", "display_order": 10, "id_station_type": 1, "id_technology_availability": 902,
         "tes_technology_subtype": "Блочная", "database_version_id": 1},
        {"id": 903, "name": "ТЭЦ группа", "display_order": 50, "id_station_type": 1, "id_technology_availability": None,
         "tes_technology_subtype": "Блочная", "database_version_id": 1},
        {"id": 904, "name": "ПГУ уголь", "display_order": 20, "id_station_type": 1, "id_technology_availability": None,
         "tes_technology_subtype": "Блочная", "database_version_id": 1},
        {"id": 905, "name": "ПГУ неблочная", "display_order": 40, "id_station_type": 1, "id_technology_availability": None,
         "tes_technology_subtype": "Неблочная", "database_version_id": 1},
        {"id": 906, "name": "ПГУ прочее", "display_order": 60, "id_station_type": 1, "id_technology_availability": None,
         "tes_technology_subtype": "Блочная", "database_version_id": 1},
        {"id": 907, "name": "ТЭЦ<90 ата", "display_order": 70, "id_station_type": 1, "id_technology_availability": None,
         "tes_technology_subtype": "Блочная", "database_version_id": 1},
        {"id": 908, "name": "ТЭЦ<90 ата (Р)", "display_order": 80, "id_station_type": 1, "id_technology_availability": None,
         "tes_technology_subtype": "Блочная", "database_version_id": 1},
        {"id": 909, "name": "ТЭЦ-90 ата (Р)", "display_order": 90, "id_station_type": 1, "id_technology_availability": None,
         "tes_technology_subtype": "Блочная", "database_version_id": 1},
    ])
    db.session.get(Machine, 1).id_equipment_group = 901
    db.session.get(Machine, 2).id_equipment_group = 902
    db.session.get(Machine, 2).id_station = 1
    machines = [
        (11, 903), (12, 904), (13, 905), (14, 906), (15, None),
        (16, 907), (17, 908), (18, 909),
    ]
    db.session.execute(Machine.__table__.insert(), [{
        "id": machine_id,
        "id_station": 1,
        "machine_number": str(machine_id),
        "machine_name": f"Агрегат {machine_id}",
        "external_code": f"thermal-{machine_id}",
        "id_equipment_group": group_id,
        "database_version_id": 1,
    } for machine_id, group_id in machines])
    machine_ids = [1, 2, *(machine_id for machine_id, _ in machines)]
    db.session.query(MachinePower).filter(MachinePower.id_machine.in_(machine_ids)).delete(
        synchronize_session=False,
    )
    powers = {1: 100, 2: 200, 11: 300, 12: 400, 13: 500, 14: 600, 15: 700,
              16: 800, 17: 900, 18: 1000}
    db.session.add_all([
        MachinePower(id_machine=machine_id, year_number=year, p_ust=power, database_version_id=1)
        for year, year_powers in ((2042, powers), (2030, {1: 100, 2: 200}))
        for machine_id, power in year_powers.items()
    ])
    monkeypatch.setattr(calculation_parameters_services, "_technology_fuel_categories", lambda _version: {
        1: "gas", 2: "gas", 11: "gas", 12: "coal", 13: "gas", 14: "other", 15: "gas",
        16: "gas", 17: "gas", 18: "coal",
    })
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()
    _patch_territory_runtime_sources(monkeypatch, {
        **{machine_id: "gas" for machine_id in (1, 2, 11, 13, 16, 17)},
        **{machine_id: "coal" for machine_id in (12, 18)},
    })

    context = build_calculation_parameters_context(1)
    rows = context["technology_rows"]
    rows_by_name = {row["name"]: row for row in rows}

    assert set(rows_by_name) == {
        "ПГУ-ТЭЦ 1 (газ)",
        "ПГУ-ТЭЦ 2 (газ)",
        "ТЭЦ группа (газ)",
        "ПГУ уголь",
        "ПГУ неблочная (газ)",
        "ТЭЦ-90 ата (газ)",
        "ТЭЦ-90 ата (уголь)",
    }
    assert len(rows) == 7
    assert [row["name"] for row in rows] == [
        "ПГУ-ТЭЦ 2 (газ)", "ПГУ-ТЭЦ 1 (газ)", "ПГУ уголь",
        "ПГУ неблочная (газ)", "ТЭЦ группа (газ)",
        "ТЭЦ-90 ата (газ)", "ТЭЦ-90 ата (уголь)",
    ]
    assert [row["equipment_group_type_id"] for row in rows] == [
        902, 901, 904, 905, 903, 907, 907,
    ]
    assert rows_by_name["ПГУ-ТЭЦ 1 (газ)"]["numeric_values"]["unit_power"] == "100"
    assert rows_by_name["ПГУ-ТЭЦ 1 (газ)"]["numeric_values"]["quantity_min"] == "1.0"
    assert rows_by_name["ПГУ-ТЭЦ 1 (газ)"]["numeric_values"]["quantity_mod"] == "1.0"
    assert rows_by_name["ПГУ уголь"]["fuel_category"] == "coal"
    assert rows_by_name["ПГУ неблочная (газ)"]["numeric_values"]["unit_power"] == "1"
    assert rows_by_name["ПГУ неблочная (газ)"]["numeric_values"]["quantity_min"] == "500.0"
    assert rows_by_name["ТЭЦ-90 ата (газ)"]["fuel_category"] == "gas"
    assert rows_by_name["ТЭЦ-90 ата (газ)"]["equipment_group_type_id"] == 907
    assert rows_by_name["ТЭЦ-90 ата (газ)"]["numeric_values"]["quantity_min"] == "2.0"
    assert rows_by_name["ТЭЦ-90 ата (уголь)"]["fuel_category"] == "coal"
    assert rows_by_name["ТЭЦ-90 ата (уголь)"]["numeric_values"]["quantity_min"] == "1.0"

    tec_90_gas_row = rows_by_name["ТЭЦ-90 ата (газ)"]
    save_calculation_table_cell(
        1, context["calculation"].id, "technology", tec_90_gas_row["id"],
        "capital_cost", "123.45", "tester",
    )
    assert next(
        row for row in context["calculation"].technologies
        if row.equipment_group_type_id == 907 and row.fuel_category == "gas"
    ).numeric_values["capital_cost_manual"] is True

    from app.rational_structure.services import territory_equipment_services
    territory_groups = [db.session.get(EquipmentGroupType, group_id) for group_id in (907, 908, 909)]
    runtime_rows = [{
        "station_id": 1,
        "machine_id": machine_id,
        "pgu_machine_id": None,
        "energy_zone_id": 1,
        "equipment_group_type_id": group_id,
        "technology_type_id": 901,
        "fuel_code": fuel_code,
        "values": {"G": "Станция", "H": str(machine_id), "L": str(machine_id),
                   "AS": None, "BC": None},
    } for machine_id, group_id, fuel_code in (
        (16, 907, "GAZ"), (17, 908, "GAZ"), (18, 909, "UGOL"),
    )]
    territory_data = territory_equipment_services.equipment_series(
        runtime_rows, territory_groups, [SimpleNamespace(id=901, name="ТЭС")],
        [(16, None, 2042, 800), (17, None, 2042, 900), (18, None, 2042, 1000)],
        [2042], 2024, 1, total_years={2042: 2042},
    )
    territory_rows = [row for row in territory_equipment_services._equipment_rows(
        territory_data, "total", "",
    ) if not row["section"]]
    assert [(row["label"], row["cells"]) for row in territory_rows] == [
        ("ТЭЦ-90 ата (газ)", ["1700"]), ("ТЭЦ-90 ата (уголь)", ["1000"]),
    ]
    assert [(row["name"], row["numeric_values"]["quantity_min"])
            for row in rows if row["name"].startswith("ТЭЦ-90 ата")] == [
        ("ТЭЦ-90 ата (газ)", "2.0"), ("ТЭЦ-90 ата (уголь)", "1.0"),
    ]
    assert [(item["machine_id"], item["power"])
            for item in rows_by_name["ТЭЦ-90 ата (газ)"]["aggregates"]] == [(16, 800), (17, 900)]
    assert [(item["machine_id"], item["power"])
            for item in rows_by_name["ТЭЦ-90 ата (уголь)"]["aggregates"]] == [(18, 1000)]

    calculation = context["calculation"]
    calculation.technologies.clear()
    db.session.flush()
    calculation.technologies.append(RationalStructureCalculationTechnology(
        calculation_id=calculation.id,
        energy_zone_id=1,
        name="ПГУ (газ, Блочная)",
        technology_type_id=901,
        fuel_category="gas",
        source_row=1,
        numeric_values={"capital_cost": 123.4},
        created_by="tester",
    ))
    calculation.technology_population_version = 18
    db.session.commit()

    rebuilt = build_calculation_parameters_context(1, calculation.id)
    rebuilt_row = next(row for row in rebuilt["calculation"].technologies
                       if row.name == "ПГУ-ТЭЦ 1 (газ)")
    assert rebuilt_row.numeric_values["capital_cost"] == 123.4



def test_thermal_rows_remain_visible_without_a_technology_reference(
    calculation_database, monkeypatch,
):
    TechnologyType.__table__.create(db.engine, checkfirst=True)
    EquipmentGroupType.__table__.create(db.engine, checkfirst=True)
    _insert_equipment_group_types([{
        "id": 901,
        "name": "ТЭЦ-90 ата",
        "id_station_type": 1,
        "database_version_id": 1,
    }])
    db.session.get(Machine, 1).id_equipment_group = 901
    db.session.query(MachinePower).filter_by(id_machine=1).delete(synchronize_session=False)
    db.session.add(MachinePower(
        id_machine=1, year_number=2042, p_ust=100, database_version_id=1,
    ))
    monkeypatch.setattr(calculation_parameters_services, "_technology_fuel_categories", lambda _version: {
        1: "gas",
    })
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()
    _patch_territory_runtime_sources(monkeypatch, {1: "gas"})

    context = build_calculation_parameters_context(1)

    assert [
        (row["name"], [item["machine_id"] for item in row["aggregates"]])
        for row in context["technology_rows"]
    ] == [("ТЭЦ-90 ата (газ)", [1])]


def test_thermal_calculation_rows_match_territory_equipment_rows(
    calculation_database, monkeypatch,
):
    from app.generation.models.machine.machine_model import Machine
    from app.generation.models.machine.machine_power_model import MachinePower
    from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (
        EquipmentGroupTechnology,
    )
    from app.rational_structure.services import territory_equipment_services
    from app.rational_structure.services.territory_equipment_services import (
        _equipment_rows, equipment_series,
    )

    TechnologyType.__table__.create(db.engine, checkfirst=True)
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 601, "name": "ТЭС", "display_order": 1, "database_version_id": 1,
    })
    group_ids = (901, 902, 903)
    _insert_equipment_group_types([
        {
            "id": group_ids[0], "name": "ТЭЦ-130 ата", "display_order": 1,
            "id_station_type": 1, "database_version_id": 1, "main_fuel_type": "Газ",
        },
        {
            "id": group_ids[1], "name": "Блоки 300К", "display_order": 2,
            "id_station_type": 1, "database_version_id": 1, "main_fuel_type": "Уголь",
        },
        {
            "id": group_ids[2], "name": "ТЭЦ-90 ата", "display_order": 3,
            "id_station_type": 1, "database_version_id": 1, "main_fuel_type": "Газ",
        },
    ])
    db.session.query(Machine).filter_by(id=1).update({Machine.id_equipment_group: group_ids[0]})
    db.session.execute(Machine.__table__.insert(), [
        {
            "id": 3, "id_station": 1, "machine_number": "3",
            "machine_name": "Блок 300К", "external_code": "thermal-3",
            "id_equipment_group": group_ids[1], "database_version_id": 1,
        },
        {
            "id": 4, "id_station": 1, "machine_number": "4",
            "machine_name": "ТЭЦ-90 ата", "external_code": "thermal-4",
            "id_equipment_group": group_ids[2], "database_version_id": 1,
        },
        {
            "id": 5, "id_station": 1, "machine_number": "5",
            "machine_name": "Неопределенная группа", "external_code": "thermal-5",
            "id_equipment_group": None, "database_version_id": 1,
        },
        {
            "id": 6, "id_station": 1, "machine_number": "6",
            "machine_name": "ТЭЦ-130 блок 2", "external_code": "thermal-6",
            "id_equipment_group": group_ids[0], "database_version_id": 1,
        },
    ])
    db.session.add_all([
        MachinePower(
            id_machine=machine_id, year_number=year, p_ust=power, database_version_id=1,
        )
        for machine_id, year, power in (
            (1, 2030, 100), (1, 2042, 100), (3, 2042, 300), (4, 2042, 90), (5, 2042, 20),
            (6, 2024, 100), (6, 2030, 100), (6, 2042, 100),
        )
    ])
    runtime_rows = [
        {
            "station_id": 1, "machine_id": 1, "pgu_machine_id": None,
            "energy_zone_id": 1, "equipment_group_type_id": group_ids[0],
            "technology_type_id": 601, "fuel_code": "UGOL",
            "values": {"G": "ТЭЦ Альфа", "H": "1", "L": "ТЭЦ-130", "AS": 2035, "BC": 2032},
        },
        {
            "station_id": 1, "machine_id": 3, "pgu_machine_id": None,
            "energy_zone_id": 1, "equipment_group_type_id": group_ids[1],
            "technology_type_id": 601, "fuel_code": "GAZ",
            "values": {"G": "ТЭЦ Альфа", "H": "3", "L": "Блок 300К", "AS": None, "BC": None},
        },
        {
            "station_id": 1, "machine_id": 5, "pgu_machine_id": None,
            "energy_zone_id": 1, "equipment_group_type_id": None,
            "technology_type_id": 601, "fuel_code": None,
            "values": {"G": "ТЭЦ Альфа", "H": "5", "L": "Неопределенная группа", "AS": None, "BC": None},
        },
        {
            "station_id": 1, "machine_id": 6, "pgu_machine_id": None,
            "energy_zone_id": 1, "equipment_group_type_id": group_ids[0],
            "technology_type_id": 601, "fuel_code": "GAZ",
            "values": {"G": "ТЭЦ Альфа", "H": "6", "L": "ТЭЦ-130 блок 2", "AS": None, "BC": None},
        },
    ]
    monkeypatch.setattr(
        calculation_parameters_services, "_technology_fuel_categories",
        lambda _version: {1: "coal", 3: "gas", 4: "gas", 5: "gas", 6: "gas"},
    )
    groups = [db.session.get(EquipmentGroupType, group_id) for group_id in group_ids]
    profiles = {
        profile.source_equipment_group_type_id: profile
        for profile in EquipmentGroupTechnology.query.filter_by(database_version_id=1).all()
    }
    for group in groups:
        group._territory_technology_profile = profiles.get(group.id)
    technology_types = [SimpleNamespace(id=601, name="ТЭС")]
    powers = [
        (machine_id, None, year, power)
        for machine_id, year, power in (
            (1, 2024, 100), (1, 2030, 100), (1, 2042, 100),
            (3, 2042, 300), (5, 2042, 20),
            (6, 2024, 100), (6, 2030, 100), (6, 2042, 100),
        )
    ]
    monkeypatch.setattr(
        territory_equipment_services, "load_territory_equipment_sources",
        lambda _version: (runtime_rows, groups, technology_types, powers, 2024),
    )
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()

    calculation = calculation_parameters_services.ensure_calculation(1)
    calculation.technology_population_version = 0
    calculation_parameters_services._ensure_technology_rows(
        calculation, 1, calculation_parameters_services._energy_zones(1), rebuild=True,
    )
    db.session.flush()
    calculation_rows = [
        row for row in calculation.technologies
        if row.energy_zone_id == 1 and row.fuel_category in {"gas", "coal", "other"}
    ]

    territory_data = equipment_series(
        runtime_rows, groups, technology_types, powers,
        [2042], 2024, 1, total_years={2042: 2042},
    )
    territory_rows = [
        row for row in _equipment_rows(territory_data, "total", "")
        if not row["section"] and row.get("generation_type") == "ТЭС"
    ]

    assert {row.name for row in calculation_rows} == {row["label"] for row in territory_rows}
    assert {(row.name, row.fuel_category) for row in calculation_rows} == {
        ("ТЭЦ-130 ата (газ)", "gas"),
        ("Блоки 300К (уголь)", "coal"),
        ("Прочие", "other"),
    }
    thermal_row = next(row for row in calculation_rows if row.name == "ТЭЦ-130 ата (газ)")
    territory_at_calculation_year = equipment_series(
        runtime_rows, groups, technology_types, powers,
        [2042], 2024, 1, total_years={2042: 2030},
    )
    counts = next(item["counts"] for item in territory_at_calculation_year if item["key"] == (601, "газ", 901))
    assert counts == {"total": [2], "first": [0], "second": [1], "remaining": [1]}
    assert thermal_row.numeric_values["quantity_mod"] == counts["remaining"][0]
    calculation_context_rows = calculation_parameters_services._technology_context_rows(
        calculation, 1, calculation_parameters_services._energy_zones(1), 2042,
    )
    zone_rows = [
        row for row in calculation_context_rows if row["energy_zone_id"] == 1
    ]
    expected_aggregates_by_name = {
        row["label"]: {
            aggregate["machine_id"]
            for component in row["cell_details"][0]
            for aggregate in component["aggregates"]
        }
        for row in territory_rows
        if row["label"] != "Прочие" and row["cell_details"][0]
    }
    assert {row["name"] for row in zone_rows} == set(expected_aggregates_by_name)
    assert {
        row["name"]: {aggregate["machine_id"] for aggregate in row["aggregates"]}
        for row in zone_rows
    } == expected_aggregates_by_name


def test_nonthermal_rows_accumulate_by_station_type_across_equipment_groups(
    calculation_database, monkeypatch,
):
    TechnologyType.__table__.create(db.engine, checkfirst=True)
    db.session.execute(StationType.__table__.insert(), [{
        "id": 2, "name": "ГЭС", "display_order": 2, "database_version_id": 1,
    }])
    db.session.execute(TechnologyType.__table__.insert(), [{
        "id": 902, "name": "ГЭС", "display_order": 1, "database_version_id": 1,
    }])
    _insert_equipment_group_types([{
        "id": 911, "name": "Гидроагрегаты малые", "id_station_type": 2, "database_version_id": 1,
    }, {
        "id": 912, "name": "Гидроагрегаты крупные", "id_station_type": 2, "database_version_id": 1,
    }])
    db.session.execute(Station.__table__.insert(), [{
        "id": 3, "name": "ГЭС Альфа", "external_code": "station-ges-alpha",
        "id_station_type": 2, "id_regional_district": 1, "database_version_id": 1,
    }])
    db.session.execute(Machine.__table__.insert(), [{
        "id": machine_id, "id_station": 3, "machine_number": str(machine_id),
        "machine_name": f"ГЭС агрегат {machine_id}", "external_code": f"ges-{machine_id}",
        "id_equipment_group": group_id, "database_version_id": 1,
    } for machine_id, group_id in ((11, 911), (12, 912), (13, None))])
    db.session.add_all([
        MachinePower(id_machine=machine_id, year_number=year, p_ust=power, database_version_id=1)
        for year in (2024, 2042)
        for machine_id, power in ((11, 100), (12, 200), (13, 50))
    ])
    monkeypatch.setattr(calculation_parameters_services, "_technology_fuel_categories", lambda _version: {})
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()

    context = build_calculation_parameters_context(1)

    ges_rows = [row for row in context["technology_rows"] if row["name"] == "ГЭС"]
    assert len(ges_rows) == 1
    row = ges_rows[0]
    assert row["name"] == "ГЭС"
    assert row["numeric_values"]["unit_power"] == "1"
    assert row["numeric_values"]["quantity_min"] == "350.0"


def test_untyped_thermal_rows_find_aggregates_by_group(calculation_database, monkeypatch):
    EquipmentGroupType.__table__.create(db.engine, checkfirst=True)
    _insert_equipment_group_types([{
        "id": 901,
        "name": "ПГУ-ТЭЦ 1",
        "id_station_type": 1,
        "database_version_id": 1,
    }])
    db.session.get(Machine, 1).id_equipment_group = 901
    db.session.query(MachinePower).filter_by(id_machine=1).delete(synchronize_session=False)
    db.session.add(MachinePower(
        id_machine=1, year_number=2042, p_ust=100, database_version_id=1,
    ))
    monkeypatch.setattr(calculation_parameters_services, "_technology_fuel_categories", lambda _version: {
        1: "gas",
    })
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    db.session.commit()

    row = SimpleNamespace(
        id=77, technology_type_id=None, energy_zone_id=1,
        equipment_group_type_id=901, fuel_category="gas", planned_station_id=None,
    )
    details = calculation_parameters_services._technology_aggregate_details(
        [row], 1, 2042, {},
    )

    assert [item["machine_id"] for item in details[77]] == [1]


def test_technology_fuel_category_reads_machine_fuel_group(calculation_database):
    from app.fuel.models.fue_equipment_group_fuel_param_model import EquipmentGroupFuelParam
    from app.fuel.models.fue_equipment_group_model import EquipmentGroup
    from app.fuel.models.fue_machine_fuel_param_model import MachineFuelParam
    from app.rational_structure.models import EquipmentTechnicalCharacteristic
    from app.rational_structure.services.equipment_runtime_services import START_YEAR
    from sqlalchemy import func, select

    report_year = db.session.scalar(select(func.max(
        EquipmentTechnicalCharacteristic.report_year,
    )).where(EquipmentTechnicalCharacteristic.database_version_id == 1)) or START_YEAR
    db.session.execute(EquipmentGroup.__table__.insert(), [
        {"id": 501, "external_code": "fuel-group-gas", "database_version_id": 1},
        {"id": 502, "external_code": "fuel-group-coal", "database_version_id": 1},
    ])
    db.session.execute(EquipmentGroupFuelParam.__table__.insert(), [
        {"equipment_group_id": 501, "year_number": report_year, "gaz": 100, "ugol": None, "database_version_id": 1},
        {"equipment_group_id": 502, "year_number": report_year, "gaz": None, "ugol": 100, "database_version_id": 1},
    ])
    db.session.execute(MachineFuelParam.__table__.insert(), [
        {"machine_id": 1, "equipment_group_id": 501, "database_version_id": 1},
        {"machine_id": 2, "equipment_group_id": 502, "database_version_id": 1},
    ])
    db.session.commit()

    categories = calculation_parameters_services._technology_fuel_categories(1)

    assert categories[1] == "gas"
    assert categories[2] == "coal"


def test_unit_power_classification_uses_group_subtype_and_equipment_name():
    thermal = SimpleNamespace(name="ТЭС")
    block = SimpleNamespace(name="Блоки К-200", technology_block_type="Блочная")
    nonblock = SimpleNamespace(name="Турбина ТЭС", technology_block_type="Неблочная")
    gas_turbine = SimpleNamespace(name="ГТУ-ТЭЦ", technology_block_type="Неблочная")
    pgu = SimpleNamespace(name="ПГУ-ТЭЦ", technology_block_type="Блочная")
    aes = SimpleNamespace(name="АЭС")
    viэ = SimpleNamespace(name="ВИЭ")

    assert calculation_parameters_services._technology_group_uses_average_power(thermal, block)
    assert not calculation_parameters_services._technology_group_uses_one_mw(thermal, block)
    assert calculation_parameters_services._technology_group_uses_one_mw(thermal, nonblock)
    assert calculation_parameters_services._technology_group_uses_one_mw(thermal, gas_turbine)
    assert calculation_parameters_services._technology_group_uses_average_power(thermal, pgu)
    assert not calculation_parameters_services._technology_group_uses_one_mw(thermal, pgu)
    assert calculation_parameters_services._technology_station_type_names(aes) == {"АЭС"}
    assert calculation_parameters_services._technology_station_type_names(
        SimpleNamespace(name="накопитель (ГАЭС)")
    ) == {"ГАЭС"}
    assert calculation_parameters_services._technology_station_type_names(viэ) == {"ВЭС", "СЭС"}


@pytest.mark.parametrize("technology_name,station_type,deviation", [
    ("ГЭС", "ГЭС", 0), ("Накопитель (ГАЭС)", "ГАЭС", 0),
    ("ВИЭ", "ВЭС", 0.2), ("ВИЭ", "СЭС", 0.2),
])
@pytest.mark.parametrize("current_power", [100, 0])
@pytest.mark.parametrize("editable_field", ["standard_deviation", "transmission_cost"])
def test_one_mw_technology_uses_surviving_general_scheme_power(
    calculation_database, monkeypatch, technology_name, station_type, deviation, current_power, editable_field,
):
    TechnologyType.__table__.create(db.engine)
    station_types = [{
        "id": 2,
        "name": station_type,
        "database_version_id": 1,
    }]
    if technology_name == "ВИЭ":
        station_types.append({
            "id": 3,
            "name": "СЭС" if station_type == "ВЭС" else "ВЭС",
            "database_version_id": 1,
        })
    db.session.execute(StationType.__table__.insert(), station_types)
    db.session.execute(TechnologyType.__table__.insert(), [{
        "id": 301,
        "name": technology_name,
        "display_order": 1,
        "database_version_id": 1,
    }])
    _insert_equipment_group_types([{
        "id": 301,
        "name": "ГЭС до 50 МВт",
        "display_order": 1,
        "id_station_type": 2,
        "database_version_id": 1,
        "tes_technology_subtype": None,
    }])
    stations = [{
        "id": 3,
        "name": "ГЭС Альфа",
        "external_code": "station-ges-alpha",
        "id_station_type": 2,
        "id_regional_district": 1,
        "database_version_id": 1,
    }]
    if technology_name == "ВИЭ":
        stations.append({
            "id": 4,
            "name": "Дополнительная ВИЭ",
            "external_code": "station-extra-renewable",
            "id_station_type": 3,
            "id_regional_district": 1,
            "database_version_id": 1,
        })
    db.session.execute(Station.__table__.insert(), stations)
    machines = [{
        "id": 3,
        "id_station": 3,
        "machine_number": "1",
        "machine_name": "Агрегат 1",
        "external_code": "machine-ges-1",
        "id_equipment_group": None,
        "database_version_id": 1,
    }, {
        "id": 4,
        "id_station": 3,
        "machine_number": "2",
        "machine_name": "Агрегат 2",
        "external_code": "machine-ges-2",
        "id_equipment_group": None,
        "database_version_id": 1,
    }]
    if technology_name == "ВИЭ":
        machines.append({
            "id": 5,
            "id_station": 4,
            "machine_number": "1",
            "machine_name": "Агрегат ВЭС или СЭС",
            "external_code": "machine-extra-renewable",
            "id_equipment_group": None,
            "database_version_id": 1,
        })
    db.session.execute(Machine.__table__.insert(), machines)
    machine_powers = [
        MachinePower(id_machine=3, year_number=2024, p_ust=current_power, database_version_id=1),
        MachinePower(id_machine=3, year_number=2042, p_ust=450, database_version_id=1),
        MachinePower(id_machine=4, year_number=2024, p_ust=0, database_version_id=1),
        MachinePower(id_machine=4, year_number=2042, p_ust=250, database_version_id=1),
    ]
    if technology_name == "ВИЭ":
        machine_powers.extend([
            MachinePower(id_machine=5, year_number=2024, p_ust=0, database_version_id=1),
            MachinePower(id_machine=5, year_number=2042, p_ust=300, database_version_id=1),
        ])
    db.session.add_all(machine_powers)
    monkeypatch.setattr(
        year_management_services,
        "get_current_year_info",
        lambda _version_id: {"sipr_end": 2030, "current_year": 2024},
    )
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    from app.rational_structure.services import territory_equipment_services
    monkeypatch.setattr(
        territory_equipment_services,
        "load_territory_equipment_sources",
        lambda _version_id: ([], [], [], [], 2024),
    )
    db.session.commit()

    context = build_calculation_parameters_context(1)

    assert len(context["technology_rows"]) == 1
    technology = context["calculation"].technologies[0]
    expected_row_name = "ГАЭС" if technology_name == "Накопитель (ГАЭС)" else technology_name
    expected_quantity_min = 450.0 if current_power > 0 else 0.0
    assert technology.name == expected_row_name
    assert technology.equipment_group_type_id is None
    expected_transmission_cost = 0 if technology_name == "ВИЭ" else 0.33
    expected_values = {
        "unit_power": 1, "quantity_min": expected_quantity_min, "quantity_mod": 0, "minimum_power": 0,
        "standard_deviation": deviation, "transmission_cost": expected_transmission_cost,
    }
    if technology_name == "ГЭС":
        expected_values.update(
            capital_cost=0.0,
            modernization_cost=0.0,
            quantity_max=700.0,
        )
    elif technology_name == "ВИЭ":
        expected_values["quantity_max"] = 1000.0
    elif technology_name in {"ГАЭС", "Накопитель (ГАЭС)"}:
        expected_values["quantity_max"] = 700.0
    assert technology.numeric_values == expected_values

    technology.numeric_values = {
        key: value for key, value in technology.numeric_values.items() if key != "transmission_cost"
    }
    db.session.flush()
    context = build_calculation_parameters_context(1)
    assert technology.numeric_values["transmission_cost"] == expected_transmission_cost

    saved_value = save_calculation_table_cell(
        1, context["calculation"].id, "technology", technology.id,
        editable_field, "0,91", "tester",
    )
    assert saved_value == "0.91"

    technology.name = f"{technology_name} (без группы оборудования)"
    db.session.flush()
    context = build_calculation_parameters_context(1)
    assert context["technology_rows"][0]["name"] == technology_name
    assert technology.name == f"{technology_name} (без группы оборудования)"
    assert technology.numeric_values[editable_field] == 0.91
    assert context["technology_rows"][0]["numeric_values"][editable_field] == "0.91"

    save_calculation_table_cell(
        1, context["calculation"].id, "technology", technology.id,
        editable_field, "", "tester",
    )
    context = build_calculation_parameters_context(1)
    assert technology.numeric_values[editable_field] is None
    assert context["technology_rows"][0]["numeric_values"][editable_field] == ""

    technology.numeric_values = {"unit_power": 20, "quantity_min": 12}
    db.session.flush()
    unit_values = populate_calculation_technology_field(1, context["calculation"].id, "unit_power", "tester")
    assert unit_values == {str(technology.id): "1"}
    assert technology.numeric_values == {"unit_power": 1, "quantity_min": 12}

    minimum_values = populate_calculation_technology_field(1, context["calculation"].id, "quantity_min", "tester")
    expected_minimum_display = "450" if current_power > 0 else "0"
    assert minimum_values == {str(technology.id): expected_minimum_display}
    assert technology.numeric_values == {
        "unit_power": 1, "quantity_min": expected_quantity_min,
    }


@pytest.mark.parametrize("field", ["technology_number", "unit_power", "minimum_power", "quantity_min", "quantity_mod"])
@pytest.mark.parametrize("value", ["", "123"])
def test_automatic_technology_cells_reject_manual_edits(
    calculation_database, http_client, monkeypatch, field, value,
):
    context = build_calculation_parameters_context(1)
    technology = RationalStructureCalculationTechnology(
        calculation_id=context["calculation"].id,
        energy_zone_id=1,
        name="К-90 газ",
        technology_number=3,
        source_row=1,
        numeric_values={"unit_power": 25, "minimum_power": 0.4, "quantity_min": 2, "quantity_mod": 1},
    )
    db.session.add(technology)
    db.session.commit()

    with pytest.raises(ValueError, match="заполняется автоматически"):
        save_calculation_table_cell(
            1, context["calculation"].id, "technology", technology.id,
            field, value, "tester",
        )

    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    url = f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}"
    page = client.get(url)
    assert page.status_code == 200
    token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.get_data(as_text=True))
    response = client.post(
        url,
        json={"database_version_id": "1", "table": "technology", "row_id": technology.id,
              "field": field, "value": value},
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert response.status_code == 400
    assert response.json["ok"] is False
    assert "заполняется автоматически" in response.json["error"]
    db.session.refresh(technology)
    assert technology.technology_number == 3
    assert technology.numeric_values == {"unit_power": 25, "minimum_power": 0.4, "quantity_min": 2, "quantity_mod": 1}


def test_modernization_cost_is_editable_and_manual_value_is_preserved(
    calculation_database, http_client, monkeypatch,
):
    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes

    monkeypatch.setattr(calculation_parameters_services, "_technology_quantity_year", lambda _version: None)
    context = build_calculation_parameters_context(1)
    technology = RationalStructureCalculationTechnology(
        calculation_id=context["calculation"].id,
        energy_zone_id=context["energy_zones"][0].id,
        name="Технология модернизации",
        technology_number=3,
        source_row=1,
        numeric_values={"capital_cost": 50},
    )
    db.session.add(technology)
    db.session.commit()

    saved_value = save_calculation_table_cell(
        1, context["calculation"].id, "technology", technology.id,
        "modernization_cost", "12.5", "tester",
    )
    assert saved_value == "12.5"
    db.session.refresh(technology)
    assert technology.numeric_values["modernization_cost"] == 12.5
    assert technology.numeric_values["modernization_cost_manual"] is True

    refreshed = build_calculation_parameters_context(1, context["calculation"].id)
    displayed_row = next(row for row in refreshed["technology_rows"] if row["id"] == technology.id)
    assert displayed_row["numeric_values"]["modernization_cost"] == "12.5"

    with pytest.raises(ValueError, match="не может быть отрицательным"):
        save_calculation_table_cell(
            1, context["calculation"].id, "technology", technology.id,
            "modernization_cost", "-1", "tester",
        )

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    url = f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}"
    page = client.get(url)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    modern_cost_input = re.search(
        rf'<input[^>]*data-row-id="{technology.id}"[^>]*data-field="modernization_cost"[^>]*>',
        html,
    )
    assert modern_cost_input is not None
    assert "readonly" not in modern_cost_input.group(0)
    assert 'min="0"' in modern_cost_input.group(0)

    token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    response = client.post(
        url,
        json={
            "database_version_id": "1",
            "table": "technology",
            "row_id": technology.id,
            "field": "modernization_cost",
            "value": "14.2",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert response.status_code == 200
    assert response.json == {"ok": True, "value": "14.2"}
    db.session.refresh(technology)
    assert technology.numeric_values["modernization_cost"] == 14.2


def test_thermal_machines_without_equipment_groups_are_other(
    calculation_database, monkeypatch,
):
    from app.refdata.models.refdata_for_stations.machine.tes_machine_type_model import TesMachineType
    from app.refdata.models.territories.regional_district_model import RegionalDistrict

    TechnologyType.__table__.create(db.engine)
    TesMachineType.__table__.create(db.engine)
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 601, "name": "ТЭС", "display_order": 1, "database_version_id": 1,
    })
    _insert_equipment_group_types([{
        "id": 601, "name": "Блоки К-90", "display_order": 1,
        "id_station_type": 1, "database_version_id": 1,
    }])
    db.session.execute(TesMachineType.__table__.insert(), {
        "id": 801, "name": "ПСУ", "database_version_id": 1,
    })
    db.session.query(Machine).update({
        Machine.id_equipment_group: None,
        Machine.id_tes_machine_type: None,
    })
    db.session.query(Machine).filter_by(id=1).update({
        Machine.id_tes_machine_type: 801,
        Machine.date_exploitation_expected: 2031,
    })
    db.session.query(Machine).filter_by(id=2).update({
        Machine.date_exploitation_expected: 2030,
    })
    db.session.query(RegionalDistrict).filter_by(id=2).update({
        RegionalDistrict.id_energy_zone: 1,
    })
    db.session.add_all([
        MachinePower(
            id_machine=machine_id, year_number=2042,
            p_ust=machine_id * 100, database_version_id=1,
        )
        for machine_id in (1, 2)
    ])
    monkeypatch.setattr(
        calculation_parameters_services,
        "_technology_fuel_categories",
        lambda _version: {1: "gas", 2: "coal"},
    )
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    calculation = calculation_parameters_services.ensure_calculation(1)
    calculation.technology_population_version = 0
    db.session.flush()

    calculation_parameters_services._ensure_technology_rows(
        calculation, 1, calculation_parameters_services._energy_zones(1), rebuild=True,
    )
    db.session.flush()
    other_rows = [
        row for row in calculation.technologies
        if row.energy_zone_id == 1 and row.name == "Прочие" and row.fuel_category == "other"
    ]

    assert len(other_rows) == 1
    assert other_rows[0].numeric_values["quantity_min"] == 1
    display_rows = calculation_parameters_services._technology_context_rows(
        calculation, 1, calculation_parameters_services._energy_zones(1), 2042,
    )
    assert all(row["name"] != "Прочие" for row in display_rows)


@pytest.mark.parametrize("name", ["ГУБТ", "ВЭР", "ДЭС"])
def test_excluded_equipment_does_not_create_technology_or_enter_fallback(
    calculation_database, monkeypatch, name,
):
    TechnologyType.__table__.create(db.engine)
    db.session.execute(TechnologyType.__table__.insert(), [{
        "id": 601, "name": "ТЭС", "display_order": 1, "database_version_id": 1,
    }])
    _insert_equipment_group_types([{
        "id": 601, "name": name, "display_order": 1,
        "id_station_type": 1, "database_version_id": 1,
    }])
    _insert_equipment_group_types([{
        "id": 602, "name": "Блоки К-90", "display_order": 2,
        "id_station_type": 1, "database_version_id": 1,
        "tes_technology_subtype": "Блочная",
    }])
    db.session.get(Machine, 1).id_equipment_group = 601
    db.session.get(Machine, 2).id_equipment_group = 602
    db.session.add_all([
        MachinePower(id_machine=1, year_number=2042, p_ust=1000, database_version_id=1),
        MachinePower(id_machine=2, year_number=2042, p_ust=50, database_version_id=1),
    ])
    monkeypatch.setattr(calculation_parameters_services, "_technology_fuel_categories", lambda _version: {1: "gas", 2: "gas"})
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {"current_year": 2024, "sipr_end": 2030})
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()
    _patch_territory_runtime_sources(monkeypatch, {1: "gas", 2: "gas"})

    context = build_calculation_parameters_context(1)
    assert len(context["technology_rows"]) == 1
    row = context["technology_rows"][0]
    assert row["energy_zone_id"] == 2
    assert row["name"] == "Блоки К-90 (газ)"
    assert row["numeric_values"]["unit_power"] == "50"
    assert row["numeric_values"]["quantity_min"] == "1.0"


def test_thermal_numbers_refresh_without_generic_thermal_technology(
    calculation_database, http_client, monkeypatch,
):
    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes

    TechnologyType.__table__.create(db.engine)
    db.session.execute(TechnologyType.__table__.insert(), [
        {"id": 401, "name": "КЭС газ", "display_order": 3, "database_version_id": 1},
        {"id": 402, "name": "ТЭЦ газ", "display_order": 5, "database_version_id": 1},
        {"id": 403, "name": "ТЭЦ уголь", "display_order": 6, "database_version_id": 1},
        {"id": 404, "name": "ТЭЦ ГАЗ", "display_order": 99, "database_version_id": 2},
    ])
    _insert_equipment_group_types([{
        "id": 501, "name": "ТЭЦ<90 ата (Р) газ", "display_order": 2,
        "id_station_type": 1, "database_version_id": 1,
        "tes_technology_subtype": "Неблочная",
    }, {
        "id": 502, "name": "ТЭЦ<90 ата (Р) уголь", "display_order": 1,
        "id_station_type": 1, "database_version_id": 1,
        "tes_technology_subtype": "Неблочная",
    }])
    for machine in Machine.query.all():
        machine.id_equipment_group = 501 if machine.id == 1 else 502
    monkeypatch.setattr(calculation_parameters_services, "_technology_fuel_categories", lambda _version: {1: "gas", 2: "coal"})
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {"current_year": 2024, "sipr_end": 2030})
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()

    context = build_calculation_parameters_context(1)
    calculation = context["calculation"]
    assert {row.fuel_category: row.technology_number for row in calculation.technologies} == {"gas": 5, "coal": 6}
    assert all(row.technology_type_id is None for row in calculation.technologies)
    row_ids = {row.id for row in calculation.technologies}
    for row in calculation.technologies:
        row.technology_number = None
        row.numeric_values = {"minimum_power": 0.25} if row.fuel_category == "gas" else {}
    db.session.commit()

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    response = client.get(f"/rational_structure/calculation_parameters?calculation_id={calculation.id}")
    assert response.status_code == 200
    db.session.expire_all()
    assert {row.id for row in calculation.technologies} == row_ids
    assert {row.fuel_category: row.technology_number for row in calculation.technologies} == {"gas": 5, "coal": 6}
    assert {row.fuel_category: row.numeric_values["minimum_power"] for row in calculation.technologies} == {
        "gas": 0.4,
        "coal": 0.6,
    }


def test_closed_group_max_uses_only_same_version_powers_for_unassigned_machines(
    calculation_database, monkeypatch,
):
    TechnologyType.__table__.create(db.engine, checkfirst=True)
    db.session.query(DatabaseVersion).filter_by(id=1).update({
        DatabaseVersion.version_number: "ГС 2023-2042 (утвержденная)",
    })
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 501, "name": "ГЭС", "display_order": 1, "database_version_id": 1,
    })
    db.session.query(StationType).filter_by(id=1).update({StationType.name: "ГЭС"})
    db.session.execute(TechnologyAvailability.__table__.insert(), {
        "id": 501, "name": "Закрытая", "database_version_id": 1,
    })
    _insert_equipment_group_types({
        "id": 501, "name": "ГЭС до 50 МВт", "display_order": 1,
        "id_station_type": 1, "id_technology_availability": 501,
        "database_version_id": 1,
    })
    for machine_id in (1, 2):
        db.session.query(MachinePower).filter_by(
            id_machine=machine_id, year_number=2024, database_version_id=1,
        ).update({MachinePower.p_ust: machine_id * 50})
    db.session.add_all([
        MachinePower(
            id_machine=machine_id,
            year_number=2042,
            p_ust=machine_id * 100,
            database_version_id=1,
        )
        for machine_id in (1, 2)
    ])
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2031,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()

    context = build_calculation_parameters_context(1)

    assert context["technology_quantity_year"] == 2042
    assert len(context["calculation"].technologies) == 2
    for row in context["calculation"].technologies:
        expected_power = row.energy_zone_id * 100
        assert row.numeric_values["quantity_min"] == expected_power
        assert row.numeric_values["quantity_mod"] == 0
        assert row.numeric_values["quantity_max"] == expected_power


def test_closed_equipment_groups_use_only_active_version_availability(calculation_database):
    from app.rational_structure.services.calculation_parameters_services import (
        _closed_equipment_group_ids,
    )

    availability_uuid = "d57b09b1-24e6-4f40-b91d-5d3cf9aa1c46"
    db.session.execute(TechnologyAvailability.__table__.insert(), [{
        "id": 801, "name": "закрытая ", "ref_uuid": availability_uuid,
        "database_version_id": 1,
    }, {
        "id": 802, "name": "Закрытая", "ref_uuid": availability_uuid,
        "database_version_id": 2,
    }])
    _insert_equipment_group_types([{
        "id": 901, "name": "Группа со ссылкой другой версии", "id_station_type": 1,
        "id_technology_availability": 801, "database_version_id": 2,
    }, {
        "id": 902, "name": "Группа со ссылкой своей версии", "id_station_type": 1,
        "id_technology_availability": 802, "database_version_id": 2,
    }])
    db.session.flush()

    groups = EquipmentGroupType.query.filter_by(database_version_id=2).all()

    assert _closed_equipment_group_ids(groups, 2) == {902}


def test_technology_population_does_not_read_machine_powers_from_another_version(
    calculation_database, http_client, monkeypatch,
):
    TechnologyType.__table__.create(db.engine, checkfirst=True)
    db.session.query(DatabaseVersion).filter_by(id=1).update({
        DatabaseVersion.version_number: "СиПР 2026-2031 (РАБОЧАЯ)",
    })
    db.session.query(DatabaseVersion).filter_by(id=2).update({
        DatabaseVersion.version_number: "ГС 2023-2042 (утвержденная)",
    })
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 501, "name": "ГЭС", "display_order": 1, "database_version_id": 1,
    })
    db.session.query(StationType).filter_by(id=1).update({StationType.name: "ГЭС"})
    db.session.execute(TechnologyAvailability.__table__.insert(), {
        "id": 501, "name": "Закрытая", "database_version_id": 1,
    })
    _insert_equipment_group_types({
        "id": 501, "name": "ГЭС до 50 МВт", "display_order": 1,
        "id_station_type": 1, "id_technology_availability": 501,
        "database_version_id": 1,
    })

    general_scheme_machines = []
    for machine in Machine.query.order_by(Machine.id).all():
        general_scheme_machine_id = machine.id + 100
        general_scheme_machines.append({
            "id": general_scheme_machine_id,
            "id_station": machine.id_station,
            "machine_number": machine.machine_number,
            "machine_name": machine.machine_name,
            "external_code": machine.external_code,
            "database_version_id": 2,
        })
        db.session.query(MachinePower).filter_by(
            id_machine=machine.id, year_number=2024, database_version_id=1,
        ).update({MachinePower.p_ust: machine.id * 50})
        db.session.add(MachinePower(
            id_machine=machine.id, year_number=2031, p_ust=machine.id * 100,
            database_version_id=1,
        ))
        db.session.add(MachinePower(
            id_machine=general_scheme_machine_id, year_number=2042, p_ust=machine.id * 900,
            database_version_id=2,
        ))
    db.session.execute(Machine.__table__.insert(), general_scheme_machines)
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2031,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()

    context = build_calculation_parameters_context(1)

    assert context["technology_quantity_year"] == 2031
    assert all("2031" in label for _, label in context["technology_columns"][-3:])
    assert len(context["calculation"].technologies) == 2
    for row in context["calculation"].technologies:
        expected_power = row.energy_zone_id * 100
        assert row.numeric_values["quantity_min"] == expected_power
        assert row.numeric_values["quantity_mod"] == 0
        assert row.numeric_values["quantity_max"] == expected_power

    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    response = client.get(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}"
    )
    assert response.status_code == 200
    rendered = response.get_data(as_text=True)
    assert "Количество единиц или МВт на 2031 год" in rendered
    max_inputs = re.findall(r'<input[^>]*data-field="quantity_max"[^>]*>', rendered)
    assert len(max_inputs) == 2
    assert all(re.search(r'value="([^"]+)"', item).group(1) for item in max_inputs)
