from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.rational_structure.services import calculation_parameters_services
from app.rational_structure.services.calculation_parameters_services import (
    CAPACITY_FACTOR_FIELDS,
    _technology_capacity_factor,
    _technology_context_rows,
)


@pytest.mark.parametrize("transmission_cost,expected_transmission_cost", [
    (0, "0"), (0.0, "0"), (0.33, "0.33"), (0.5, "0.50"), (1, "1.00"), (None, ""),
])
def test_technology_values_use_default_precision_from_input_workbook(
    transmission_cost, expected_transmission_cost,
):
    technology = SimpleNamespace(
        id=1,
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="1", name="Энергозона 1"),
        name="Тестовая технология",
        technology_number=1,
        source_row=1,
        numeric_values={
            "unit_power": 600.6,
            "capital_cost": 324.87,
            "modernization_cost": 35.98,
            "fuel_cost_winter": 0.3096499999999999,
            "fuel_cost_winter_manual": True,
            "fuel_cost_summer": 0.1234,
            "fuel_cost_summer_manual": True,
            "fixed_cost": 11,
            "transmission_cost": transmission_cost,
            "outage_probability_winter": 0.00476,
            "quantity_min": 12.45,
            "quantity_mod": -3.26,
            "quantity_max": 25,
        },
    )

    row = _technology_context_rows(
        SimpleNamespace(technologies=[technology]),
        None,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
    )[0]

    assert row["numeric_values"] == {
        "unit_power": "601",
        "capital_cost": "324.9",
        "modernization_cost": "0",
        "fuel_cost_winter": "0.31",
        "fuel_cost_summer": "0.12",
        "fixed_cost": "11.00",
        "transmission_cost": expected_transmission_cost,
        "outage_probability_winter": "0.00476",
        "quantity_min": "12.5",
        "quantity_mod": "-3.3",
        "quantity_max": "25.0",
    }
    assert row["zone_name"] == "Энергозона 1"
    assert row["audit_numeric_values"]["unit_power"] == "600.6"
    assert row["audit_numeric_values"]["fuel_cost_winter"] == "0.3096499999999999"


def test_aes_fixed_cost_uses_automatic_value_unless_manually_overridden(monkeypatch):
    automatic_row = SimpleNamespace(
        id=1,
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="1", name="Энергозона 1"),
        name="ВВЭР-1200 (1100)",
        technology_number=1,
        source_row=1,
        technology_type_id=1,
        numeric_values={"fixed_cost": 99},
    )
    manual_row = SimpleNamespace(
        id=2,
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="1", name="Энергозона 1"),
        name="ВВЭР-1200 (1100)",
        technology_number=2,
        source_row=2,
        technology_type_id=1,
        numeric_values={"fixed_cost": 8.2, "fixed_cost_manual": True},
    )
    monkeypatch.setattr(
        calculation_parameters_services,
        "_technology_type_names",
        lambda *_args: {1: "АЭС"},
    )
    monkeypatch.setattr(
        calculation_parameters_services,
        "_automatic_fuel_cost_values",
        lambda *_args, **_kwargs: {
            id(automatic_row): {"fixed_cost": Decimal("7.315")},
            id(manual_row): {"fixed_cost": Decimal("7.315")},
        },
    )

    rows = _technology_context_rows(
        SimpleNamespace(technologies=[automatic_row, manual_row]),
        None,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
    )

    assert [row["numeric_values"]["fixed_cost"] for row in rows] == ["7.32", "8.20"]


def test_thermal_equipment_rows_collapse_by_family_fuel_and_availability():
    equipment_groups = {
        1: SimpleNamespace(name="Блоки 150К"),
        2: SimpleNamespace(name="Блоки 150Т (рек)"),
    }
    rows = [
        {
            "id": 10, "energy_zone_id": 1, "technology_type_name": "ТЭС",
            "equipment_group_type_id": 1, "fuel_category": "gas", "is_closed": False,
            "name": "Блоки 150К (газ)",
            "numeric_values": {"quantity_min": "1.0"},
            "audit_numeric_values": {"quantity_min": "1"},
            "aggregates": [{"machine_id": 100, "power": Decimal("300")}],
        },
        {
            "id": 20, "energy_zone_id": 1, "technology_type_name": "ТЭС",
            "equipment_group_type_id": 2, "fuel_category": "gas", "is_closed": False,
            "name": "Блоки 150Т (рек) (газ)",
            "numeric_values": {"quantity_min": "2.0", "unit_power": "600"},
            "audit_numeric_values": {"quantity_min": "2", "unit_power": "600"},
            "aggregates": [{"machine_id": 200, "power": Decimal("600")}],
        },
        {
            "id": 30, "energy_zone_id": 1, "technology_type_name": "ТЭС",
            "equipment_group_type_id": 2, "fuel_category": "gas", "is_closed": True,
            "name": "Блоки 150Т (рек) (газ)",
            "numeric_values": {"quantity_min": "3.0"}, "audit_numeric_values": {"quantity_min": "3"},
            "aggregates": [],
        },
        {
            "id": 40, "energy_zone_id": 1, "technology_type_name": "ТЭС",
            "equipment_group_type_id": 2, "fuel_category": "coal", "is_closed": False,
            "name": "Блоки 150Т (рек) (уголь)",
            "numeric_values": {"quantity_min": "4.0"}, "audit_numeric_values": {"quantity_min": "4"},
            "aggregates": [],
        },
    ]

    collapsed = calculation_parameters_services._collapse_thermal_equipment_rows(rows, equipment_groups)

    assert [row["id"] for row in collapsed] == [10, 30, 40]
    assert collapsed[0]["name"] == "Блоки 150К (газ)"
    assert collapsed[0]["member_ids"] == [10, 20]
    assert collapsed[0]["group_names"] == ["Блоки 150К", "Блоки 150Т (рек)"]
    assert collapsed[0]["numeric_values"]["quantity_min"] == "3.0"
    assert collapsed[0]["numeric_values"]["unit_power"] == "450"
    assert collapsed[0]["audit_numeric_values"]["unit_power"] == "450"
    assert [item["machine_id"] for item in collapsed[0]["aggregates"]] == [100, 200]
    assert collapsed[1]["is_closed"] is True
    assert collapsed[2]["fuel_category"] == "coal"


def test_technology_rows_without_aggregates_are_hidden(monkeypatch):
    with_aggregates = SimpleNamespace(
        id=1, energy_zone_id=1, name="ТЭС с агрегатами", technology_number=1,
        source_row=1, numeric_values={},
    )
    without_aggregates = SimpleNamespace(
        id=2, energy_zone_id=1, name="КЭС без агрегатов", technology_number=2,
        source_row=2, numeric_values={},
    )
    monkeypatch.setattr(calculation_parameters_services, "_technology_type_names", lambda *_args: {})
    monkeypatch.setattr(calculation_parameters_services, "_automatic_fuel_cost_values", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(calculation_parameters_services, "_technology_aggregate_details", lambda *_args: {
        1: [{"machine_id": 10, "power": Decimal("100")}],
    })

    rows = _technology_context_rows(
        SimpleNamespace(technologies=[with_aggregates, without_aggregates]),
        1,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
        2042,
    )

    assert [row["name"] for row in rows] == ["ТЭС с агрегатами"]
    assert rows[0]["aggregates"] == [{"machine_id": 10, "power": Decimal("100")}]


@pytest.mark.parametrize(("powers", "expected_rows"), [
    ((Decimal("40"), Decimal("59.99")), []),
    ((Decimal("40"), Decimal("60")), ["ГЭС"]),
    ((Decimal("40"), Decimal("60.01")), ["ГЭС"]),
])
def test_hydro_rows_with_total_power_below_100_mw_are_hidden(monkeypatch, powers, expected_rows):
    technology = SimpleNamespace(
        id=1,
        energy_zone_id=1,
        name="ГЭС",
        technology_type_id=501,
        technology_number=1,
        source_row=1,
        numeric_values={},
        equipment_group_type_id=None,
        fuel_category=None,
        planned_station_id=None,
    )
    aggregates = [{"machine_id": index, "power": power} for index, power in enumerate(powers, 1)]
    monkeypatch.setattr(calculation_parameters_services, "_technology_type_names", lambda *_args: {501: "ГЭС"})
    monkeypatch.setattr(calculation_parameters_services, "_automatic_fuel_cost_values", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(calculation_parameters_services, "_technology_aggregate_details", lambda *_args: {1: aggregates})

    rows = _technology_context_rows(
        SimpleNamespace(technologies=[technology]),
        1,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
        2042,
    )

    assert [row["name"] for row in rows] == expected_rows


def test_zero_fuel_cost_values_display_without_fractional_digits():
    technology = SimpleNamespace(
        id=1,
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="1", name="Энергозона 1"),
        name="ГЭС",
        technology_number=1,
        source_row=1,
        numeric_values={
            "fuel_cost_winter": 0.0,
            "fuel_cost_summer": Decimal("0.00"),
            "fixed_cost": Decimal("0.00"),
        },
    )

    row = _technology_context_rows(
        SimpleNamespace(technologies=[technology]),
        None,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
    )[0]

    assert row["numeric_values"]["fuel_cost_winter"] == "0"
    assert row["numeric_values"]["fuel_cost_summer"] == "0"
    assert row["numeric_values"]["fixed_cost"] == "0"


def test_technology_capacity_factors_use_rules_and_two_decimal_places():
    technology_names = ("АЭС", "ТЭС", "бл. ПСУ-КЭС", "ВЭС", "СЭС", "ВИЭ")
    technologies = [
        SimpleNamespace(
            id=index,
            energy_zone_id=1,
            energy_zone=SimpleNamespace(number="1", name="Энергозона 1"),
            name=name,
            technology_number=index,
            source_row=index,
            numeric_values={},
        )
        for index, name in enumerate(technology_names, 1)
    ]

    rows = _technology_context_rows(
        SimpleNamespace(technologies=technologies),
        None,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
    )
    rows_by_name = {row["name"]: row["numeric_values"] for row in rows}

    for field in CAPACITY_FACTOR_FIELDS:
        assert rows_by_name["АЭС"][field] == "1"
        assert rows_by_name["ТЭС"][field] == "1"
        assert rows_by_name["бл. ПСУ-КЭС"][field] == "1"
        assert rows_by_name["ВЭС"][field] == "0.28"
        assert rows_by_name["СЭС"][field] == "0.17"
        assert rows_by_name["ВИЭ"][field] == "0.23"


def test_combined_renewable_capacity_factor_depends_on_station_types_in_zone():
    technology = SimpleNamespace(name="ВИЭ", energy_zone_id=1)

    assert _technology_capacity_factor(
        SimpleNamespace(name="бл. ПСУ-КЭС", energy_zone_id=1), "", {}
    ) == Decimal("1")
    assert _technology_capacity_factor(
        SimpleNamespace(name="бл. ПГУ-ТЭЦ газ", energy_zone_id=1), "", {}
    ) == Decimal("1")
    assert _technology_capacity_factor(technology, "ВИЭ", {1: {"вэс"}}) == Decimal("0.28")
    assert _technology_capacity_factor(technology, "ВИЭ", {1: {"сэс"}}) == Decimal("0.17")
    assert _technology_capacity_factor(technology, "ВИЭ", {1: {"вэс", "сэс"}}) == Decimal("0.225")
    assert _technology_capacity_factor(
        SimpleNamespace(name="ВЭС", energy_zone_id=1), "ВЭС", {1: {"вэс", "сэс"}}
    ) == Decimal("0.225")
    assert _technology_capacity_factor(
        SimpleNamespace(name="СЭС", energy_zone_id=1), "СЭС", {1: {"вэс", "сэс"}}
    ) == Decimal("0.225")


def test_combined_renewable_zone_formats_average_for_each_quarter(monkeypatch):
    monkeypatch.setattr(
        calculation_parameters_services,
        "_technology_type_names",
        lambda *_args: {77: "ВИЭ"},
    )
    monkeypatch.setattr(
        calculation_parameters_services,
        "_automatic_fuel_cost_values",
        lambda *_args, **_kwargs: {},
    )
    monkeypatch.setattr(
        calculation_parameters_services,
        "_renewable_station_types_by_zone",
        lambda _version_id: {1: {"вэс", "сэс"}},
    )
    technology = SimpleNamespace(
        id=1,
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="1", name="Энергозона 1"),
        name="ВИЭ",
        technology_number=1,
        source_row=1,
        technology_type_id=77,
        numeric_values={},
    )

    row = _technology_context_rows(
        SimpleNamespace(technologies=[technology]),
        37,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
    )[0]

    assert all(row["numeric_values"][field] == "0.23" for field in CAPACITY_FACTOR_FIELDS)


def test_technology_rows_use_only_active_version_energy_zones():
    technology = SimpleNamespace(
        id=1,
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="99", name="Зона другой версии"),
        name="Технология",
        technology_number=1,
        source_row=1,
        numeric_values={},
    )
    foreign_zone_technology = SimpleNamespace(
        id=2,
        energy_zone_id=99,
        energy_zone=SimpleNamespace(number="99", name="Зона другой версии"),
        name="Чужая технология",
        technology_number=2,
        source_row=2,
        numeric_values={},
    )

    rows = _technology_context_rows(
        SimpleNamespace(technologies=[technology, foreign_zone_technology]),
        2,
        [SimpleNamespace(id=1, number="1", name="Зона активной версии")],
    )

    assert len(rows) == 1
    assert rows[0]["name"] == "Технология"
    assert rows[0]["zone_number"] == "1"
    assert rows[0]["zone_name"] == "Зона активной версии"


@pytest.mark.parametrize("name", ["ГУБТ", "ГУБТ (газ)", "ВЭР", "ВЭР (уголь)", "ДЭС", "ДЭС (газ)", "  дэс-100  "])
def test_saved_excluded_technology_rows_are_not_displayed(name):
    excluded = SimpleNamespace(
        id=1, energy_zone_id=1, energy_zone=SimpleNamespace(number="1"),
        name=name, source_row=1,
    )
    retained = SimpleNamespace(
        id=2, energy_zone_id=1, energy_zone=SimpleNamespace(number="1"),
        name="ВЭС", source_row=2, technology_number=7, numeric_values={},
    )
    calculation = SimpleNamespace(technologies=[excluded, retained])
    energy_zones = [SimpleNamespace(id=1, number="1", name="Энергозона 1")]
    assert [row["name"] for row in _technology_context_rows(
        calculation, None, energy_zones
    )] == ["ВЭС"]
    assert calculation.technologies == [excluded, retained]


def test_technology_rows_sort_general_row_before_station_rows():
    technologies = [
        SimpleNamespace(
            id=1, energy_zone_id=1, name="Балаковская ГАЭС", technology_number=8,
            planned_station_id=11, source_row=1, numeric_values={},
        ),
        SimpleNamespace(
            id=2, energy_zone_id=1, name="ГАЭС", technology_number=8,
            planned_station_id=None, source_row=2, numeric_values={},
        ),
        SimpleNamespace(
            id=3, energy_zone_id=1, name="Лабинская ГАЭС", technology_number=8,
            planned_station_id=12, source_row=3, numeric_values={},
        ),
    ]

    rows = _technology_context_rows(
        SimpleNamespace(technologies=technologies),
        None,
        [SimpleNamespace(id=1, number="1", name="Энергозона 1")],
    )

    assert [row["name"] for row in rows] == [
        "ГАЭС", "Балаковская ГАЭС", "Лабинская ГАЭС",
    ]


def test_technology_rows_sort_by_zone_then_number_then_name():
    technologies = [
        SimpleNamespace(
            id=10,
            energy_zone_id=10,
            energy_zone=SimpleNamespace(number="10"),
            name="ТЭС",
            technology_number=2,
            source_row=1,
            numeric_values={},
        ),
        SimpleNamespace(
            id=21,
            energy_zone_id=2,
            energy_zone=SimpleNamespace(number="2"),
            name="АЭС",
            technology_number=1,
            source_row=2,
            numeric_values={},
        ),
        SimpleNamespace(
            id=1,
            energy_zone_id=1,
            energy_zone=SimpleNamespace(number="1"),
            name="БЭС",
            technology_number=1,
            source_row=1,
            numeric_values={},
        ),
        SimpleNamespace(
            id=20,
            energy_zone_id=2,
            energy_zone=SimpleNamespace(number="2"),
            name="ВЭС",
            technology_number=2,
            source_row=1,
            numeric_values={},
        ),
        SimpleNamespace(
            id=22,
            energy_zone_id=2,
            energy_zone=SimpleNamespace(number="2"),
            name="АЭС",
            technology_number=2,
            source_row=3,
            numeric_values={},
        ),
        SimpleNamespace(
            id=23,
            energy_zone_id=1,
            energy_zone=SimpleNamespace(number="1"),
            name="АЭС",
            technology_number=2,
            source_row=2,
            numeric_values={},
        ),
        SimpleNamespace(
            id=24,
            energy_zone_id=1,
            energy_zone=SimpleNamespace(number="1"),
            name="Без номера",
            technology_number=None,
            source_row=1,
            numeric_values={},
        ),
    ]

    energy_zones = [
        SimpleNamespace(id=zone_id, number=str(zone_id), name=f"Энергозона {zone_id}")
        for zone_id in (1, 2, 10)
    ]
    rows = _technology_context_rows(
        SimpleNamespace(technologies=technologies), None, energy_zones
    )

    assert [
        (row["zone_number"], row["technology_number"], row["name"])
        for row in rows
    ] == [
        ("1", 1, "БЭС"),
        ("1", 2, "АЭС"),
        ("1", None, "Без номера"),
        ("2", 1, "АЭС"),
        ("2", 2, "АЭС"),
        ("2", 2, "ВЭС"),
        ("10", 2, "ТЭС"),
    ]
