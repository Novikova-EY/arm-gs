from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from app.extensions import db
from app.generation.prospective_places.models import (
    MachineProspectivePlaceAES,
    StationProspectivePlaceAES,
)
from app.rational_structure.services import calculation_parameters_services as services
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import EquipmentGroupType
from equipment_group_test_data import insert_equipment_group_types
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import TechnologyAvailability
from test_calculation_pages import calculation_database, database


def test_technology_name_column_wraps_at_word_boundaries():
    stylesheet_path = (
        Path(__file__).resolve().parents[2]
        / "app/static/css/rational_structure/calculation_parameters.css"
    )
    stylesheet = stylesheet_path.read_text(encoding="utf-8")
    name_column_rule = stylesheet.split(
        '.rs-calculation-technologies-table tbody th[scope="row"]', 1
    )[1].split("}", 1)[0]

    assert "width: max-content" not in name_column_rule
    assert "white-space: normal" in name_column_rule
    assert "overflow-wrap: normal" in name_column_rule
    assert "word-break: normal" in name_column_rule


def test_calculation_page_does_not_list_component_equipment_groups():
    template_path = (
        Path(__file__).resolve().parents[2]
        / "app/templates/rational_structure/calculation_parameters.html"
    )
    template = template_path.read_text(encoding="utf-8")

    assert "rs-technology-family-members" not in template
    assert "row.get('group_names')" not in template


def test_planned_aes_values_are_read_from_its_prospective_place_card(calculation_database):
    place = StationProspectivePlaceAES(
        external_code="station-1",
        site_name="Площадка АЭС",
        database_version_id=None,
    )
    db.session.add(place)
    db.session.flush()
    db.session.add(MachineProspectivePlaceAES(
        id_station_prospective_place_aes=place.id,
        specific_capital_investment_thous_rub_per_kw="1234,56",
        specific_fuel_cost_rub_per_kwh="В ПРОРАБОТКЕ",
        specific_fixed_operating_costs_thous_rub_per_kw="в проработке",
        ozp="0,12",
        vlp="0.08",
        database_version_id=None,
    ))
    db.session.commit()

    planned_aes = SimpleNamespace(
        planned_station_id=1,
        technology_type_id=501,
    )
    unrelated_thermal = SimpleNamespace(
        planned_station_id=2,
        technology_type_id=502,
    )

    values = services._prospective_aes_values_by_station(
        1,
        [planned_aes, unrelated_thermal],
        {501: "АЭС", 502: "ТЭС"},
    )

    assert values == {
        1: {
            "capital_cost": Decimal("1234.56"),
            "fuel_cost_winter": Decimal("0"),
            "fuel_cost_summer": Decimal("0"),
            "fixed_cost": Decimal("0"),
            "outage_probability_winter": Decimal("0.12"),
            "outage_probability_summer": Decimal("0.08"),
        },
    }


def test_closed_aes_and_ges_rows_are_red_and_show_zero_capital_cost(
    calculation_database, monkeypatch,
):
    db.session.execute(TechnologyAvailability.__table__.insert(), {
        "id": 501, "name": "Закрытая", "database_version_id": 1,
    })
    insert_equipment_group_types([
        {
            "id": 501, "name": "Закрытая группа", "id_station_type": 1,
            "id_technology_availability": 501, "database_version_id": 1,
        },
        {
            "id": 502, "name": "ВВЭР-440", "id_station_type": 1,
            "id_technology_availability": 501, "database_version_id": 1,
        },
    ])
    equipment_groups = services.filter_by_explicit_db_version(
        EquipmentGroupType.query, EquipmentGroupType, 1,
    ).filter(EquipmentGroupType.id.in_({501, 502})).all()
    assert services._closed_equipment_group_ids(equipment_groups, 1) == {501, 502}
    rows = [
        SimpleNamespace(
            id=index,
            energy_zone_id=1,
            name=technology_type,
            technology_type_id=type_id,
            equipment_group_type_id=501,
            fuel_category=None,
            planned_station_id=None,
            technology_number=index,
            source_row=index,
            numeric_values={"capital_cost": Decimal("75"), "modernization_cost": Decimal("45")},
        )
        for index, (technology_type, type_id) in enumerate(
            (("АЭС", 501), ("ГЭС", 502), ("ТЭС", 503)),
            start=1,
        )
    ]
    monkeypatch.setattr(services, "_technology_type_names", lambda *_args: {
        501: "АЭС", 502: "ГЭС", 503: "ТЭС",
    })
    aggregate_aes_row = SimpleNamespace(
        id=4,
        energy_zone_id=1,
        name="АЭС со сведениями об агрегатах",
        technology_type_id=501,
        equipment_group_type_id=None,
        fuel_category=None,
        planned_station_id=None,
        technology_number=4,
        source_row=4,
        numeric_values={"capital_cost": Decimal("75"), "modernization_cost": Decimal("45")},
    )
    rows.append(aggregate_aes_row)
    monkeypatch.setattr(services, "_technology_aggregate_details", lambda *_args: {
        row.id: [{
            "power": Decimal("120"),
            **({"equipment_group_type_id": 501} if row is aggregate_aes_row else {}),
        }]
        for row in rows
    })
    monkeypatch.setattr(services, "_average_thermal_unit_power_by_row", lambda *_args: {})
    monkeypatch.setattr(services, "_automatic_fuel_cost_values", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(services, "_prospective_aes_values_by_station", lambda *_args: {})
    monkeypatch.setattr(services, "_technology_capacity_factor", lambda *_args: None)

    context_rows = services._technology_context_rows(
        SimpleNamespace(technologies=rows),
        1,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
        2042,
    )
    values_by_type = {row["name"]: row for row in context_rows}

    for technology_type in ("АЭС", "ГЭС"):
        assert values_by_type[technology_type]["is_closed"] is True
        assert values_by_type[technology_type]["numeric_values"]["capital_cost"] == "0"
        assert values_by_type[technology_type]["numeric_values"]["modernization_cost"] == "0"
    assert values_by_type[aggregate_aes_row.name]["is_closed"] is True
    assert values_by_type[aggregate_aes_row.name]["numeric_values"]["capital_cost"] == "0"
    assert values_by_type[aggregate_aes_row.name]["numeric_values"]["modernization_cost"] == "0"
    assert values_by_type["ТЭС"]["is_closed"] is True
    assert values_by_type["ТЭС"]["numeric_values"]["capital_cost"] == "75.0"

    monkeypatch.setattr(
        services, "_closed_equipment_group_ids", lambda *_args: {501, 502},
    )
    assert services._refresh_automatic_capital_costs(
        SimpleNamespace(technologies=rows, parameters=[]), 1,
    )
    assert rows[0].numeric_values["capital_cost"] == 0.0
    assert rows[0].numeric_values["modernization_cost"] == 0.0
    assert rows[1].numeric_values["capital_cost"] == 0.0
    assert rows[1].numeric_values["modernization_cost"] == 0.0
    assert rows[2].numeric_values["capital_cost"] == Decimal("75")
    assert aggregate_aes_row.numeric_values["capital_cost"] == 0.0
    assert aggregate_aes_row.numeric_values["modernization_cost"] == 0.0
    stylesheet = (
        Path(__file__).resolve().parents[2]
        / "app/static/css/rational_structure/calculation_parameters.css"
    ).read_text(encoding="utf-8")
    assert ".rs-technology-closed" in stylesheet
    assert "#f8e3e3" in stylesheet


def test_planned_aes_table_row_prefers_card_values_and_keeps_manual_values(monkeypatch):
    row = SimpleNamespace(
        id=10,
        energy_zone_id=1,
        name="АЭС",
        technology_type_id=501,
        equipment_group_type_id=None,
        fuel_category=None,
        planned_station_id=15,
        technology_number=1,
        source_row=1,
        numeric_values={
            "fuel_cost_winter": Decimal("9.9"),
            "fuel_cost_winter_manual": True,
        },
    )
    monkeypatch.setattr(services, "_technology_type_names", lambda *_args: {501: "АЭС"})
    monkeypatch.setattr(
        services,
        "_technology_aggregate_details",
        lambda *_args: {10: [{"power": Decimal("1200")} ]},
    )
    monkeypatch.setattr(services, "_average_thermal_unit_power_by_row", lambda *_args: {})
    monkeypatch.setattr(
        services,
        "_automatic_fuel_cost_values",
        lambda *_args, **_kwargs: {id(row): {"fuel_cost_winter": Decimal("0.5"), "fixed_cost": Decimal("8")} },
    )
    monkeypatch.setattr(services, "_prospective_aes_values_by_station", lambda *_args: {
        15: {
            "fuel_cost_winter": Decimal("0"),
            "fuel_cost_summer": Decimal("0.31"),
            "fixed_cost": Decimal("4.3"),
            "outage_probability_winter": Decimal("0.12"),
            "outage_probability_summer": Decimal("0.08"),
        },
    })
    monkeypatch.setattr(services, "_technology_capacity_factor", lambda *_args: None)
    monkeypatch.setattr(services, "_lcoe_parameters_for_fuel_cost", lambda: {})
    monkeypatch.setattr(services, "_aes_equipment_group_names_by_zone", lambda *_args: {})

    rows = services._technology_context_rows(
        SimpleNamespace(technologies=[row]),
        1,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
        2042,
    )

    values = rows[0]["audit_numeric_values"]
    assert values["fuel_cost_winter"] == "9.9"
    assert values["fuel_cost_summer"] == "0.31"
    assert values["fixed_cost"] == "4.3"
    assert values["outage_probability_winter"] == "0.12"
    assert values["outage_probability_summer"] == "0.08"
