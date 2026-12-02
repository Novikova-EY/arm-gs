from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.rational_structure.services import calculation_parameters_services as calculation_service


def _parameters(label, equipment_group_id, emergency, planned):
    return {
        "columns": [{
            "key": str(equipment_group_id),
            "label": label,
            "group_columns": [{
                "key": str(equipment_group_id),
                "group_id": equipment_group_id,
                "energy_zone_id": 3,
                "power_range": "",
            }],
        }],
        "source_columns": [{"key": "1003", "label": label}],
        "rows": [
            {
                "key": "1037",
                "indicator": "Вероятность аварийного простоя",
                "source_values": {str(equipment_group_id): str(emergency)},
                "values": {"1003": "0"},
            },
            {
                "key": "1038",
                "indicator": "Относительная продолжительность планового простоя",
                "source_values": {str(equipment_group_id): str(planned)},
                "values": {"1003": "0"},
            },
        ],
    }


def test_aes_outage_probabilities_sum_emergency_and_planned_values():
    parameters = _parameters("АЭС 1200", 7, "0.1", "0.2")
    technology = SimpleNamespace(
        name="ВВЭР-1200", equipment_group_type_id=7, energy_zone_id=3,
    )

    values = calculation_service._technology_outage_probabilities(
        technology, "АЭС", parameters,
    )

    assert values == {
        "outage_probability_winter": Decimal("0.3"),
        "outage_probability_summer": Decimal("0.3"),
    }


def test_thermal_outage_probabilities_use_half_and_one_and_half_planned_values(monkeypatch):
    parameters = _parameters("ТЭЦ_газ>170", 8, "0.2", "0.4")
    technology = SimpleNamespace(
        name="ТЭЦ газ", equipment_group_type_id=8, energy_zone_id=3,
    )
    monkeypatch.setattr(
        calculation_service, "_lcoe_thermal_column",
        lambda *_args, **_kwargs: parameters["source_columns"][0],
    )

    values = calculation_service._technology_outage_probabilities(
        technology, "ТЭС", parameters,
    )

    assert values == {
        "outage_probability_winter": Decimal("0.40"),
        "outage_probability_summer": Decimal("0.80"),
    }


def test_other_technologies_have_zero_outage_probabilities():
    values = calculation_service._technology_outage_probabilities(
        SimpleNamespace(name="ГЭС"), "ГЭС", {},
    )

    assert values == {
        "outage_probability_winter": Decimal("0"),
        "outage_probability_summer": Decimal("0"),
    }


def test_non_thermal_technology_has_zero_co2_emissions():
    technology = SimpleNamespace(name="ВВЭР-1200", fuel_category=None)

    co2_per_fuel, co2_per_energy = calculation_service._lcoe_thermal_co2_values(
        technology, "АЭС", {},
    )

    assert co2_per_fuel == Decimal("0")
    assert co2_per_energy == Decimal("0")


@pytest.mark.parametrize(
    ("fuel", "column_label", "condensing", "cogeneration", "expected"),
    (
        ("gas", "КЭС_газ>170", "100", "", "159"),
        ("coal", "КЭС_уг>170", "200", "", "552"),
        ("gas", "ТЭЦ_газ>170", "100", "50", "239"),
        ("coal", "ТЭЦ_уг>170", "200", "75", "759"),
    ),
)
def test_thermal_co2_per_energy_uses_lcoe_fuel_consumption(
    monkeypatch, fuel, column_label, condensing, cogeneration, expected,
):
    column = {"key": "source-column", "label": column_label}
    parameters = {
        "rows": [
            {"key": "1011", "values": {"source-column": condensing}},
            {"key": "1012", "values": {"source-column": cogeneration}},
        ],
    }
    technology = SimpleNamespace(name=column_label, fuel_category=fuel)
    monkeypatch.setattr(
        calculation_service, "_lcoe_thermal_column",
        lambda *_args, **_kwargs: column,
    )

    co2_per_fuel, co2_per_energy = calculation_service._lcoe_thermal_co2_values(
        technology, "ТЭС", parameters,
    )

    assert co2_per_fuel == (Decimal("1590") if fuel == "gas" else Decimal("2760"))
    assert co2_per_energy == Decimal(expected)


def test_co2_per_energy_is_included_in_calculation_table(monkeypatch):
    technology = SimpleNamespace(
        id=1,
        energy_zone_id=3,
        name="ВВЭР-1200",
        technology_type_id=501,
        equipment_group_type_id=None,
        fuel_category=None,
        planned_station_id=None,
        technology_number=1,
        source_row=1,
        numeric_values={},
    )
    parameters = {
        "columns": [],
        "source_columns": [{"key": "1003", "label": "АЭС 1200"}],
        "rows": [{
            "key": "1040",
            "indicator": "Удельные выбросы ПГ на единицу энергии",
            "values": {"1003": "18.625"},
        }],
    }
    monkeypatch.setattr(calculation_service, "_technology_type_names", lambda *_args: {501: "АЭС"})
    monkeypatch.setattr(calculation_service, "_technology_aggregate_details", lambda *_args: {1: []})
    monkeypatch.setattr(calculation_service, "_average_thermal_unit_power_by_row", lambda *_args: {})
    monkeypatch.setattr(calculation_service, "_automatic_fuel_cost_values", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(calculation_service, "_prospective_aes_values_by_station", lambda *_args: {})
    monkeypatch.setattr(calculation_service, "_prospective_hydro_values_by_station", lambda *_args: {})
    monkeypatch.setattr(calculation_service, "_technology_capacity_factor", lambda *_args: None)
    monkeypatch.setattr(calculation_service, "_lcoe_parameters_for_fuel_cost", lambda: parameters)
    monkeypatch.setattr(calculation_service, "_aes_equipment_group_names_by_zone", lambda *_args: {})
    monkeypatch.setattr(calculation_service, "_technology_row_has_zero_capital_and_modernization_cost", lambda *_args: False)
    monkeypatch.setattr(calculation_service, "_technology_row_is_closed", lambda *_args: False)

    rows = calculation_service._technology_context_rows(
        SimpleNamespace(technologies=[technology]),
        None,
        [SimpleNamespace(id=3, number="3", name="Энергозона 3")],
    )

    assert rows[0]["audit_numeric_values"]["co2_per_fuel"] == "0"
    assert rows[0]["audit_numeric_values"]["co2_per_energy"] == "0"


def test_hydro_and_closed_aes_capital_and_modernization_costs_are_zero(monkeypatch):
    technologies = [
        SimpleNamespace(
            id=1,
            energy_zone_id=3,
            name="ГЭС",
            technology_type_id=501,
            equipment_group_type_id=None,
            fuel_category=None,
            planned_station_id=None,
            technology_number=1,
            source_row=1,
            numeric_values={"capital_cost": 125, "modernization_cost": 75},
        ),
        SimpleNamespace(
            id=2,
            energy_zone_id=3,
            name="АЭС закрытая",
            technology_type_id=502,
            equipment_group_type_id=None,
            fuel_category=None,
            planned_station_id=None,
            technology_number=2,
            source_row=2,
            numeric_values={"capital_cost": 200, "modernization_cost": 120},
        ),
    ]
    monkeypatch.setattr(
        calculation_service, "_technology_type_names",
        lambda *_args: {501: "ГЭС", 502: "АЭС"},
    )
    monkeypatch.setattr(
        calculation_service, "_technology_aggregate_details",
        lambda *_args: {1: [], 2: []},
    )
    monkeypatch.setattr(calculation_service, "_average_thermal_unit_power_by_row", lambda *_args: {})
    monkeypatch.setattr(calculation_service, "_automatic_fuel_cost_values", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(calculation_service, "_prospective_aes_values_by_station", lambda *_args: {})
    monkeypatch.setattr(calculation_service, "_prospective_hydro_values_by_station", lambda *_args: {})
    monkeypatch.setattr(calculation_service, "_technology_capacity_factor", lambda *_args: None)
    monkeypatch.setattr(calculation_service, "_lcoe_parameters_for_fuel_cost", lambda: {"columns": [], "rows": []})
    monkeypatch.setattr(calculation_service, "_technology_row_is_closed", lambda _row, name, *_args: name == "АЭС")

    rows = calculation_service._technology_context_rows(
        SimpleNamespace(technologies=technologies),
        None,
        [SimpleNamespace(id=3, number="3", name="Энергозона 3")],
    )
    rows_by_name = {row["name"]: row for row in rows}

    for name in ("ГЭС", "АЭС закрытая"):
        assert rows_by_name[name]["numeric_values"]["capital_cost"] == "0"
        assert rows_by_name[name]["numeric_values"]["modernization_cost"] == "0"


def test_capacity_factor_and_outage_columns_shrink_to_cell_content():
    project_root = Path(__file__).resolve().parents[2]
    stylesheet = (project_root / "app/static/css/rational_structure/calculation_parameters.css").read_text(
        encoding="utf-8",
    )
    template = (project_root / "app/templates/rational_structure/calculation_parameters.html").read_text(
        encoding="utf-8",
    )

    assert ".rs-calculation-technologies-table .rs-technology-content-width {\n    width: 1%;\n    white-space: nowrap;\n}" in stylesheet
    assert ".rs-calculation-technologies-table .rs-technology-content-width .rs-optimization-input {\n    width: 5rem;\n    max-width: 100%;\n}" in stylesheet
    for column_index in ("5", "6", "7", "8", "12", "13", "16", "17"):
        assert f'data-technology-filter-column="{column_index}" class="rs-technology-content-width"' in template
