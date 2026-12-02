from decimal import Decimal
from types import SimpleNamespace

from app.extensions import db
from app.generation.models.station.station_model import Station
from app.generation.prospective_places.models import (
    ProspectivePlaceGaesTepSource,
    ProspectivePlaceGesTepSource,
    StationProspectivePlaceGAES,
    StationProspectivePlaceGES,
)
from app.rational_structure.services import calculation_parameters_services as services
from test_calculation_pages import calculation_database, database


def test_planned_hydro_values_are_loaded_from_the_linked_prospective_place_cards(
    calculation_database, monkeypatch,
):
    ProspectivePlaceGesTepSource.__table__.create(db.engine, checkfirst=True)
    ProspectivePlaceGaesTepSource.__table__.create(db.engine, checkfirst=True)
    ges_place = StationProspectivePlaceGES(
        external_code="station-1", database_version_id=1,
    )
    gaes_place = StationProspectivePlaceGAES(
        external_code="station-2", database_version_id=1,
    )
    db.session.add_all([ges_place, gaes_place])
    db.session.flush()
    db.session.add_all([
        ProspectivePlaceGesTepSource(
            id_station_prospective_place_ges=ges_place.id,
            specific_semifixed_operating_costs_thous_rub_per_kw="3,5",
        ),
        ProspectivePlaceGaesTepSource(
            id_station_prospective_place_gaes=gaes_place.id,
            specific_semifixed_operating_costs_thous_rub_per_kw="6.25",
        ),
    ])
    db.session.commit()

    monkeypatch.setattr(
        services,
        "_prospective_place_specific_capital_investment",
        lambda model, _table, _place_id, *_args: {
            ProspectivePlaceGesTepSource: Decimal("22.4"),
            ProspectivePlaceGaesTepSource: Decimal("44.8"),
        }[model],
    )
    monkeypatch.setattr(
        "app.common.services.get_services.years.years_get_services.get_ges_tep_current_price_year_number",
        lambda: None,
    )
    monkeypatch.setattr(
        "app.generation.prospective_places.services.tep_capital_cost_current_year_services.get_tep_price_coefficient_by_year_map",
        lambda: {},
    )

    rows = [
        SimpleNamespace(planned_station_id=1, technology_type_id=51),
        SimpleNamespace(planned_station_id=2, technology_type_id=52),
    ]
    values = services._prospective_hydro_values_by_station(
        1,
        rows,
        {51: "ГЭС", 52: "ГАЭС"},
    )

    assert values == {
        1: {"capital_cost": Decimal("22.4"), "fixed_cost": Decimal("3.5")},
        2: {"capital_cost": Decimal("44.8"), "fixed_cost": Decimal("6.25")},
    }


def test_blank_planned_hydro_card_costs_default_to_zero(calculation_database, monkeypatch):
    ProspectivePlaceGesTepSource.__table__.create(db.engine, checkfirst=True)
    ProspectivePlaceGaesTepSource.__table__.create(db.engine, checkfirst=True)
    ges_station = db.session.get(Station, 1)
    gaes_station = db.session.get(Station, 2)
    assert ges_station is not None
    assert gaes_station is not None
    ges_place = StationProspectivePlaceGES(
        external_code="station-1", database_version_id=1,
    )
    gaes_place = StationProspectivePlaceGAES(
        external_code="station-2", database_version_id=1,
    )
    db.session.add_all([ges_place, gaes_place])
    db.session.flush()
    db.session.add_all([
        ProspectivePlaceGesTepSource(id_station_prospective_place_ges=ges_place.id),
        ProspectivePlaceGaesTepSource(id_station_prospective_place_gaes=gaes_place.id),
    ])
    db.session.commit()

    monkeypatch.setattr(services, "_prospective_place_specific_capital_investment", lambda *_args: None)
    monkeypatch.setattr(
        "app.common.services.get_services.years.years_get_services.get_ges_tep_current_price_year_number",
        lambda: None,
    )
    monkeypatch.setattr(
        "app.generation.prospective_places.services.tep_capital_cost_current_year_services.get_tep_price_coefficient_by_year_map",
        lambda: {},
    )
    values = services._prospective_hydro_values_by_station(
        1,
        [
            SimpleNamespace(planned_station_id=ges_station.id, technology_type_id=51),
            SimpleNamespace(planned_station_id=gaes_station.id, technology_type_id=52),
        ],
        {51: "ГЭС", 52: "ГАЭС"},
    )

    assert values == {
        ges_station.id: {"capital_cost": Decimal("0"), "fixed_cost": Decimal("0")},
        gaes_station.id: {"capital_cost": Decimal("0"), "fixed_cost": Decimal("0")},
    }


def test_planned_hydro_card_costs_are_shown_in_the_calculation_table(monkeypatch):
    rows = [
        SimpleNamespace(
            id=1,
            energy_zone_id=1,
            name="ГЭС",
            technology_type_id=51,
            equipment_group_type_id=None,
            fuel_category=None,
            planned_station_id=1,
            technology_number=1,
            source_row=1,
            numeric_values={},
        ),
        SimpleNamespace(
            id=2,
            energy_zone_id=1,
            name="ГАЭС",
            technology_type_id=52,
            equipment_group_type_id=None,
            fuel_category=None,
            planned_station_id=2,
            technology_number=2,
            source_row=2,
            numeric_values={},
        ),
    ]
    monkeypatch.setattr(services, "_technology_type_names", lambda *_args: {
        51: "ГЭС", 52: "ГАЭС",
    })
    monkeypatch.setattr(services, "_technology_aggregate_details", lambda *_args: {
        row.id: [{"power": Decimal("120")}] for row in rows
    })
    monkeypatch.setattr(services, "_average_thermal_unit_power_by_row", lambda *_args: {})
    monkeypatch.setattr(services, "_automatic_fuel_cost_values", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(services, "_prospective_aes_values_by_station", lambda *_args: {})
    monkeypatch.setattr(services, "_prospective_hydro_values_by_station", lambda *_args: {
        1: {"capital_cost": Decimal("22.4"), "fixed_cost": Decimal("3.5")},
        2: {"capital_cost": Decimal("44.8"), "fixed_cost": Decimal("6.25")},
    })
    monkeypatch.setattr(services, "_lcoe_parameters_for_fuel_cost", lambda: {"columns": [], "rows": []})
    monkeypatch.setattr(services, "_technology_capacity_factor", lambda *_args: None)

    context_rows = services._technology_context_rows(
        SimpleNamespace(technologies=rows),
        1,
        [SimpleNamespace(id=1, number="1", name="Р­РЅРµСЂРіРѕРЅР° 1")],
        2042,
    )

    values_by_name = {row["name"]: row["numeric_values"] for row in context_rows}
    assert values_by_name["ГЭС"]["capital_cost"] == "0"
    assert values_by_name["ГЭС"]["modernization_cost"] == "0"
    assert values_by_name["ГЭС"]["fixed_cost"] == "3.50"
    assert values_by_name["ГАЭС"]["capital_cost"] == "44.8"
    assert values_by_name["ГАЭС"]["fixed_cost"] == "6.25"


def test_planned_fixed_costs_default_to_zero_when_tep_has_no_value(monkeypatch):
    rows = [
        SimpleNamespace(
            id=index,
            energy_zone_id=1,
            name=technology_type,
            technology_type_id=index,
            equipment_group_type_id=None,
            fuel_category=None,
            planned_station_id=100 + index,
            technology_number=index,
            source_row=index,
            numeric_values={},
        )
        for index, technology_type in enumerate(("АЭС", "ГЭС", "ГАЭС"), start=1)
    ]
    monkeypatch.setattr(services, "_technology_type_names", lambda *_args: {
        1: "АЭС", 2: "ГЭС", 3: "ГАЭС",
    })
    monkeypatch.setattr(services, "_technology_aggregate_details", lambda *_args: {
        row.id: [{"power": Decimal("120")}] for row in rows
    })
    monkeypatch.setattr(services, "_average_thermal_unit_power_by_row", lambda *_args: {})
    monkeypatch.setattr(services, "_automatic_fuel_cost_values", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(services, "_prospective_aes_values_by_station", lambda *_args: {
        101: {"capital_cost": Decimal("10")},
    })
    monkeypatch.setattr(services, "_prospective_hydro_values_by_station", lambda *_args: {
        102: {"capital_cost": Decimal("20")},
    })
    monkeypatch.setattr(services, "_technology_capacity_factor", lambda *_args: None)
    monkeypatch.setattr(services, "_lcoe_parameters_for_fuel_cost", lambda: {"columns": [], "rows": []})
    monkeypatch.setattr(services, "_aes_equipment_group_names_by_zone", lambda *_args: {})

    context_rows = services._technology_context_rows(
        SimpleNamespace(technologies=rows),
        1,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
        2042,
    )

    assert {row["name"]: row["numeric_values"]["fixed_cost"] for row in context_rows} == {
        "АЭС": "0", "ГЭС": "0", "ГАЭС": "0",
    }


def test_refresh_keeps_planned_hydro_capital_and_modernization_costs_at_zero(calculation_database, monkeypatch):
    row = SimpleNamespace(
        id=1,
        energy_zone_id=1,
        name="ГЭС",
        technology_type_id=51,
        equipment_group_type_id=None,
        planned_station_id=1,
        numeric_values={},
    )
    calculation = SimpleNamespace(technologies=[row], parameters=[])
    monkeypatch.setattr(services, "_technology_type_names", lambda *_args: {51: "ГЭС"})
    monkeypatch.setattr(services, "_prospective_aes_values_by_station", lambda *_args: {})
    monkeypatch.setattr(services, "_closed_equipment_group_ids", lambda *_args: set())
    monkeypatch.setattr(services, "_technology_quantity_year", lambda *_args: None)
    monkeypatch.setattr(services, "_prospective_hydro_values_by_station", lambda *_args: {
        1: {"capital_cost": Decimal("22.4"), "fixed_cost": Decimal("3.5")},
    })

    assert services._refresh_automatic_capital_costs(calculation, 1)
    assert row.numeric_values["capital_cost"] == 0.0
    assert row.numeric_values["modernization_cost"] == 0.0
    assert "capital_cost_from_tep" not in row.numeric_values
