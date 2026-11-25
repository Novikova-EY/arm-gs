from decimal import Decimal

import pytest

from app.extensions import db
from app.generation.models.machine.machine_model import Machine
from app.generation.models.machine.machine_power_model import MachinePower
from app.generation.models.station.station_model import Station
from app.rational_structure.services import calculation_parameters_services as services
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import EquipmentGroupType
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import TechnologyAvailability
from app.refdata.models.refdata_for_stations.technologies.technology_type_model import TechnologyType
from app.refdata.services import year_management_services
from test_calculation_pages import calculation_database, database, http_client


@pytest.mark.parametrize("previous_population_version", range(8, 24))
@pytest.mark.parametrize("station_name, technology_name, group_name, split, planned_year_field", [
    ("ГЭС", "ГЭС", "Гидроагрегаты", True, "date_exploitation_expected"),
    ("ГАЭС", "Накопитель (ГАЭС)", "Гидроагрегаты", True, "date_exploitation_expected"),
    ("ГАЭС", "Накопитель (ГАЭС)", "Гидроагрегаты", True, "date_exploitation"),
    ("ГЭС", "ГЭС", None, True, "date_exploitation_expected"),
    ("ГАЭС", "ГАЭС", None, True, "date_exploitation_expected"),
    ("ГЭС", "ГЭС", "Гидроагрегаты", False, "date_exploitation_expected"),
    ("АЭС", "АЭС", "БН-600", False, "date_exploitation_expected"),
    ("АЭС", "АЭС", "БН-800", True, "date_exploitation_expected"),
    ("АЭС", "АЭС", "БН-600, 800", False, "date_exploitation_expected"),
    ("АЭС", "АЭС", "ВВЭР-1200", False, "date_exploitation_expected"),
    ("ТЭС", "ТЭС", "БН-800", False, "date_exploitation_expected"),
])
def test_planned_equipment_has_separate_rows_and_automatic_values(
    calculation_database, http_client, monkeypatch,
    station_name, technology_name, group_name, split, planned_year_field, previous_population_version,
):
    TechnologyType.__table__.create(db.engine)
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 501, "name": technology_name, "display_order": 3, "database_version_id": 1,
    })
    if station_name != "ТЭС":
        db.session.execute(StationType.__table__.insert(), {
            "id": 2, "name": station_name, "database_version_id": 1,
        })
    station_type_id = 1 if station_name == "ТЭС" else 2
    # Наличие справочника групп требуется и для строк без сопоставленной группы.
    db.session.execute(EquipmentGroupType.__table__.insert(), {
        "id": 501, "name": group_name or "Другая группа",
        "id_station_type": station_type_id, "database_version_id": 1,
    })
    for station in Station.query.all():
        station.id_station_type = station_type_id
    for machine in Machine.query.all():
        machine.id_equipment_group = 501 if group_name else None
        base_year = 2035 if split else None
        machine.date_exploitation_expected = (
            base_year if planned_year_field == "date_exploitation_expected" else None
        )
        machine.date_exploitation = (
            base_year if planned_year_field == "date_exploitation" else None
        )
        db.session.add(MachinePower(
            id_machine=machine.id, year_number=2042, p_ust=machine.id * 100,
            database_version_id=1,
        ))
        db.session.query(MachinePower).filter_by(
            id_machine=machine.id, year_number=2024,
        ).update({MachinePower.p_ust: machine.id * 100})

    for machine_id, station_id, power in ((11, 1, 300), (12, 2, 300), (13, 1, 700)):
        db.session.execute(Machine.__table__.insert(), {
            "id": machine_id, "id_station": station_id, "machine_number": str(machine_id),
            "machine_name": "Планируемый агрегат", "external_code": f"planned-{machine_id}",
            "id_equipment_group": 501 if group_name else None,
            "date_exploitation_expected": (
                2035 if planned_year_field == "date_exploitation_expected" else None
            ),
            "date_exploitation": (
                2035 if planned_year_field == "date_exploitation" else None
            ),
            "database_version_id": 1,
        })
        db.session.add(MachinePower(
            id_machine=machine_id, year_number=2042, p_ust=power, database_version_id=1,
        ))
    monkeypatch.setattr(services, "_technology_fuel_categories", lambda _version: {
        machine_id: "gas" for machine_id in (1, 2, 11, 12, 13)
    })
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()

    context = services.build_calculation_parameters_context(1)
    calculation = context["calculation"]
    has_planned_rows = split or station_name in {"ГЭС", "АЭС"}
    assert len(context["technology_rows"]) == (
        4 if station_name == "АЭС" or (has_planned_rows and not split) else 2
    )
    rows = {(row.energy_zone_id, row.planned_station_id is not None): row
            for row in calculation.technologies}
    assert len(rows) == len(context["technology_rows"])
    if split:
        for zone_id in (1, 2):
            planned = rows[zone_id, True]
            station = db.session.get(Station, zone_id)
            assert planned.planned_station_id == station.id
            assert planned.name == station.name
            assert planned.technology_number == 3
            if station_name == "АЭС":
                assert planned.numeric_values["quantity_min"] == 0
                assert planned.numeric_values["quantity_max"] == (2 if zone_id == 1 else 1)
                assert planned.numeric_values["unit_power"] == pytest.approx(
                    500 if zone_id == 1 else 300
                )
                assert rows[zone_id, False].name == "АЭС"
                assert rows[zone_id, False].numeric_values["quantity_min"] == 1
            else:
                assert planned.numeric_values["quantity_min"] == 0
                if technology_name != "ГАЭС":
                    assert planned.numeric_values["unit_power"] == 1
    elif station_name == "АЭС":
        for zone_id in (1, 2):
            planned = rows[zone_id, True]
            station = db.session.get(Station, zone_id)
            assert planned.name == station.name
            assert planned.numeric_values["quantity_min"] == 0
            assert planned.numeric_values["quantity_max"] == (2 if zone_id == 1 else 1)
            assert planned.numeric_values["unit_power"] == pytest.approx(
                500 if zone_id == 1 else 300
            )
            assert rows[zone_id, False].name == "АЭС"
            assert rows[zone_id, False].numeric_values["quantity_min"] == 1
    elif station_name == "ГЭС":
        assert rows[1, True].name == "ТЭЦ Альфа"
        assert rows[2, True].name == "ТЭЦ Бета"
        assert rows[1, True].numeric_values["quantity_min"] == 0
        assert rows[2, True].numeric_values["quantity_min"] == 0
        assert rows[1, False].numeric_values["quantity_min"] == 100
        assert rows[2, False].numeric_values["quantity_min"] == 200
    else:
        assert all(not is_planned for _, is_planned in rows)
        assert all(row.planned_station_id is None for row in calculation.technologies)

    expected_values = {row.id: dict(row.numeric_values) for row in calculation.technologies}
    refreshed = services.build_calculation_parameters_context(1, calculation.id)
    assert {row.id: row.numeric_values for row in refreshed["calculation"].technologies} == expected_values
    for field in ("unit_power", "quantity_min"):
        services.populate_calculation_technology_field(1, calculation.id, field, "tester")
        assert {row.id: row.numeric_values for row in calculation.technologies} == expected_values

    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    response = client.get(f"/rational_structure/calculation_parameters?calculation_id={calculation.id}")
    assert response.status_code == 200
    rendered = response.get_data(as_text=True)
    for row in calculation.technologies:
        assert row.name in rendered
        assert f'<td title="{row.energy_zone.name}">{row.energy_zone.number}</td>' in rendered
        if row.planned_station_id is not None:
            assert f'href="/stations/{row.planned_station_id}"' in rendered

    saved_row = next(row for row in calculation.technologies if row.energy_zone_id == 1)
    saved_name = saved_row.name
    saved_row.numeric_values = dict(saved_row.numeric_values, capital_cost=123.4, unit_power=999)
    if has_planned_rows:
        for row in calculation.technologies:
            if row.planned_station_id is not None:
                row.planned_station_id = None
                row.name = f"{technology_name} (планируемые)"
    calculation.technology_population_version = previous_population_version
    db.session.commit()
    upgraded = services.build_calculation_parameters_context(1, calculation.id)
    assert len(upgraded["technology_rows"]) == (
        4 if station_name == "АЭС" or (has_planned_rows and not split) else 2
    )
    expected_name = db.session.get(Station, 1).name if has_planned_rows else saved_name
    upgraded_row = next(row for row in calculation.technologies
                        if row.energy_zone_id == 1 and row.name == expected_name)
    assert upgraded_row.numeric_values["capital_cost"] == 123.4
    assert upgraded_row.numeric_values.get("unit_power") != 999


def test_planned_stations_require_more_than_100_mw_and_use_station_name(
    calculation_database, http_client, monkeypatch,
):
    TechnologyType.__table__.create(db.engine)
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 501, "name": "ГЭС", "display_order": 3, "database_version_id": 1,
    })
    db.session.execute(StationType.__table__.insert(), {
        "id": 2, "name": "ГЭС", "database_version_id": 1,
    })
    db.session.execute(EquipmentGroupType.__table__.insert(), {
        "id": 501, "name": "Гидроагрегаты", "id_station_type": 2, "database_version_id": 1,
    })
    for station in Station.query.all():
        station.id_station_type = 2
    for machine in Machine.query.all():
        machine.id_equipment_group = 501
        machine.date_exploitation_expected = 2035
    db.session.add_all([
        MachinePower(id_machine=1, year_number=2042, p_ust=100, database_version_id=1),
        MachinePower(id_machine=2, year_number=2042, p_ust=101, database_version_id=1),
    ])
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()

    context = services.build_calculation_parameters_context(1)
    planned_rows = [row for row in context["calculation"].technologies if row.planned_station_id is not None]

    assert [(row.planned_station_id, row.name, row.numeric_values["quantity_min"])
            for row in planned_rows] == [(2, "ТЭЦ Бета", 0)]
    planned_rows[0].numeric_values = {**planned_rows[0].numeric_values, "capital_cost": 123.4}
    context["calculation"].technology_population_version = 15
    db.session.commit()

    rebuilt = services.build_calculation_parameters_context(1, context["calculation"].id)
    rebuilt_planned_row = next(
        row for row in rebuilt["calculation"].technologies if row.planned_station_id is not None
    )
    assert rebuilt_planned_row.name == "ТЭЦ Бета"
    assert rebuilt_planned_row.numeric_values["capital_cost"] == 123.4


@pytest.mark.parametrize(("station_name", "technology_name", "planned_machine_name", "split_planned_row"), [
    ("ГЭС", "ГЭС", "Гидроагрегат", True),
    ("ГАЭС", "Накопитель (ГАЭС)", "Насос-турбина", True),
    ("АЭС", "АЭС", "БН-800", True),
    ("АЭС", "АЭС", "БН-600", False),
    ("АЭС", "АЭС", "РБН-1200М", False),
])
@pytest.mark.parametrize("planned_power", [100, 1255])
def test_planned_capacity_rows_include_new_units_at_existing_stations(
        calculation_database, http_client, monkeypatch, station_name, technology_name, planned_machine_name,
        split_planned_row, planned_power,
):
    TechnologyType.__table__.create(db.engine)
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 501, "name": technology_name, "display_order": 3, "database_version_id": 1,
    })
    db.session.execute(StationType.__table__.insert(), {
        "id": 2, "name": station_name, "database_version_id": 1,
    })
    db.session.execute(TechnologyAvailability.__table__.insert(), {
        "id": 501, "name": "закрытая", "database_version_id": 1,
    })
    db.session.execute(EquipmentGroupType.__table__.insert(), {
        "id": 501, "name": "Группа оборудования", "id_station_type": 2,
        "id_technology_availability": 501, "database_version_id": 1,
    })
    for station in Station.query.all():
        station.id_station_type = 2
    current = Machine.query.filter_by(id=1).one()
    current.machine_name = "БН-600" if station_name == "АЭС" else "Действующий агрегат"
    current.date_exploitation_expected = None
    current.date_exploitation = 2020
    other = Machine.query.filter_by(id=2).one()
    other.date_exploitation_expected = None
    other.date_exploitation = 2020
    db.session.query(MachinePower).filter_by(id_machine=1, year_number=2024).update({
        MachinePower.p_ust: 600,
    })
    db.session.add_all([
        MachinePower(id_machine=1, year_number=2042, p_ust=600, database_version_id=1),
        MachinePower(id_machine=2, year_number=2042, p_ust=1000, database_version_id=1),
    ])
    db.session.execute(Machine.__table__.insert(), {
        "id": 11, "id_station": 1, "machine_number": "3", "machine_name": planned_machine_name,
        "external_code": "planned-11", "id_equipment_group": None,
        "date_exploitation_expected": 2035, "date_exploitation": 2035,
        "database_version_id": 1,
    })
    db.session.add_all([
        MachinePower(id_machine=11, year_number=2024, p_ust=0, database_version_id=1),
        MachinePower(id_machine=11, year_number=2042, p_ust=planned_power, database_version_id=1),
    ])
    monkeypatch.setattr(services, "_technology_fuel_categories", lambda _version: {})
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    calculation = services.ensure_calculation(1)
    calculation.technology_population_version = 17
    db.session.commit()

    context = services.build_calculation_parameters_context(1, calculation.id)

    rows = context["technology_rows"]
    planned = [row for row in rows if row["planned_station_id"] == 1]
    expected_planned_count = int(
        (station_name == "АЭС" and planned_power > 0)
        or (station_name != "АЭС" and split_planned_row and planned_power > 100)
    )
    assert len(planned) == expected_planned_count
    ordinary = next(row for row in rows if row["energy_zone_id"] == 1 and row["planned_station_id"] is None)
    if planned:
        assert planned[0]["name"] == "ТЭЦ Альфа"
        assert Decimal(planned[0]["numeric_values"]["quantity_min"]) == Decimal(0)
        if station_name == "АЭС":
            assert Decimal(planned[0]["numeric_values"]["unit_power"]) == Decimal(planned_power)
            assert Decimal(planned[0]["numeric_values"]["quantity_max"]) == 1
        assert ordinary["numeric_values"]["quantity_min"] != planned[0]["numeric_values"]["quantity_min"]
        from flask.templating import render_template
        from app.rational_structure.routes import calculation_parameters_routes

        monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
        client, _ = http_client
        response = client.get(f"/rational_structure/calculation_parameters?calculation_id={calculation.id}")
        assert response.status_code == 200
        rendered = response.get_data(as_text=True)
        assert planned[0]["name"] in rendered
        assert f'href="/stations/{planned[0]["planned_station_id"]}"' in rendered


def test_operating_aes_blocks_stay_in_common_row_when_group_is_open(
    calculation_database, monkeypatch,
):
    TechnologyType.__table__.create(db.engine)
    db.session.execute(StationType.__table__.insert(), {
        "id": 2, "name": "АЭС", "database_version_id": 1,
    })
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 501, "name": "АЭС", "display_order": 1, "database_version_id": 1,
    })
    db.session.execute(TechnologyAvailability.__table__.insert(), {
        "id": 501, "name": "Открытая", "database_version_id": 1,
    })
    db.session.execute(EquipmentGroupType.__table__.insert(), {
        "id": 501, "name": "БН-800", "id_station_type": 2,
        "id_technology_availability": 501, "database_version_id": 1,
    })

    for station in Station.query.all():
        station.id_station_type = 2
    for machine in Machine.query.all():
        machine.id_equipment_group = 501
        machine.date_exploitation = 1980
        machine.date_exploitation_expected = None
        db.session.query(MachinePower).filter(
            MachinePower.id_machine == machine.id,
            MachinePower.year_number.in_((2024, 2042)),
        ).delete(synchronize_session=False)
        db.session.add_all([
            MachinePower(
                id_machine=machine.id, year_number=2024, p_ust=0,
                database_version_id=1,
            ),
            MachinePower(
                id_machine=machine.id, year_number=2042, p_ust=machine.id * 100,
                database_version_id=1,
            ),
        ])
    station = db.session.get(Station, 1)
    db.session.execute(Machine.__table__.insert(), {
        "id": 11, "id_station": station.id, "machine_number": "11",
        "machine_name": "Планируемый блок", "external_code": "planned-11",
        "id_equipment_group": 501, "date_exploitation_expected": 2035,
        "database_version_id": 1,
    })
    db.session.add_all([
        MachinePower(
            id_machine=11, year_number=2024, p_ust=0, database_version_id=1,
        ),
        MachinePower(
            id_machine=11, year_number=2042, p_ust=300, database_version_id=1,
        ),
    ])
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {
        "current_year": 2024, "sipr_end": 2030,
    })
    monkeypatch.setattr(year_management_services, "get_general_scheme_end_year", lambda _year: 2042)
    db.session.commit()

    calculation = services.ensure_calculation(1)
    calculation.technology_population_version = 24
    db.session.flush()
    services._ensure_technology_rows(
        calculation, 1, services._energy_zones(1), rebuild=True,
    )
    db.session.commit()
    assert calculation.technology_population_version == 25
    zone_one_rows = [
        row for row in calculation.technologies if row.energy_zone_id == 1
    ]
    assert len(zone_one_rows) == 2
    active_row = next(row for row in zone_one_rows if row.planned_station_id is None)
    planned_row = next(row for row in zone_one_rows if row.planned_station_id is not None)

    assert active_row.name == "АЭС"
    assert planned_row.planned_station_id == station.id
    assert planned_row.name == station.name
    assert planned_row.numeric_values["quantity_min"] == 0

