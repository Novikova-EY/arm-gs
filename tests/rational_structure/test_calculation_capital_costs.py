from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace

from app.common.services.help_services import format_decimal_for_display
from app.generation.services.lcoe_calculation_parameters import _DEFAULT_PARAMETERS
from app.rational_structure.services import calculation_parameters_services
from app.rational_structure.services.calculation_parameters_services import (
    _apply_lcoe_territorial_coefficient,
    _automatic_fuel_cost_values,
    _lcoe_aes_fixed_cost,
    _lcoe_aes_fuel_cost,
    _lcoe_fixed_cost,
    _lcoe_capital_cost_column,
    _lcoe_row_by_source_row,
    _lcoe_technology_type_name,
    _lcoe_thermal_fuel_category,
    _lcoe_capital_cost_with_coefficients,
    _is_gaes_technology,
    _is_ges_over_100_mw,
    _lcoe_thermal_column,
    _lcoe_thermal_fuel_cost,
    _lcoe_renewable_capital_cost,
    _lcoe_renewable_fixed_cost,
    _thermal_capital_cost_factor,
    _technology_value_display_digits,
    _thermal_power_is_at_least,
    _thermal_row_needs_average_unit_power,
    _technology_modernization_cost,
    _technology_row_has_zero_capital_and_modernization_cost,
    _territory_fuel_price,
)


def _technology(name, fuel=None):
    return SimpleNamespace(name=name, fuel_category=fuel)


def _cost(technology, technology_type, zone="1", aes_groups=()):
    return _lcoe_capital_cost_column(
        technology,
        technology_type,
        zone,
        _DEFAULT_PARAMETERS,
        aes_groups,
    )


def test_capital_cost_lookup_uses_source_row_id_not_display_label():
    parameters = deepcopy(_DEFAULT_PARAMETERS)
    source_row = _lcoe_row_by_source_row(parameters, 1023)
    source_row["indicator"] = "Переименованный показатель"

    assert _lcoe_row_by_source_row(parameters, 1023) is source_row
    assert _lcoe_capital_cost_column(
        _technology("ВВЭР-1200 (1100)"), "АЭС", "1", parameters,
    ) == Decimal("200")


def test_source_row_lookup_supports_combined_open_and_closed_rows():
    combined_row = {
        "key": "1011",
        "indicator": "Переименованное название",
        "source_rows": {"open": "1011", "closed": "2012"},
    }

    assert _lcoe_row_by_source_row({"rows": [combined_row]}, 2012) is combined_row


def test_thermal_cost_selects_subtype_fuel_and_block_configuration():
    assert _cost(_technology("ПГУ КЭС (газ, Блочная)", "gas"), "ТЭС") == Decimal("92.3276475305561")
    assert _cost(_technology("ПГУ КЭС (газ, Неблочная)", "gas"), "ТЭС") == Decimal("104.5884740869969")
    assert _cost(_technology("ПСУ ТЭЦ (уголь, Блочная)", "coal"), "ТЭС") == Decimal("240.45635048077952")


def test_aes_fuel_cost_uses_lcoe_fuel_row_and_equipment_group():
    vver_1200 = _technology("ВВЭР-1200 (1100)")
    vver_600 = _technology("ВВЭР-600")

    assert _lcoe_aes_fuel_cost(vver_1200, "АЭС", _DEFAULT_PARAMETERS) == Decimal("0.3096499999999999")
    assert _lcoe_aes_fuel_cost(vver_600, "АЭС", _DEFAULT_PARAMETERS) == Decimal("0.3096499999999999")
    assert _lcoe_aes_fuel_cost(
        _technology("АЭС"), "АЭС", _DEFAULT_PARAMETERS, ("ВВЭР-1200 (1100)",)
    ) == Decimal("0.3096499999999999")
    assert _lcoe_aes_fuel_cost(
        _technology("АЭС"), "АЭС", _DEFAULT_PARAMETERS, ("ВВЭР-600", "ВВЭР-1200")
    ) is None


def test_aes_fixed_cost_uses_lcoe_fixed_cost_row_and_converts_units():
    vver_1200 = _technology("ВВЭР-1200 (1100)")
    vver_600 = _technology("ВВЭР-600")

    assert _lcoe_aes_fixed_cost(vver_1200, "АЭС", _DEFAULT_PARAMETERS) == Decimal("4.3")
    assert _lcoe_aes_fixed_cost(vver_600, "АЭС", _DEFAULT_PARAMETERS) == Decimal("7.315")
    assert _lcoe_aes_fixed_cost(
        _technology("АЭС"), "АЭС", _DEFAULT_PARAMETERS, ("ВВЭР-1200 (1100)",)
    ) == Decimal("4.3")
    assert _lcoe_aes_fixed_cost(
        _technology("АЭС"), "АЭС", _DEFAULT_PARAMETERS, ("ВВЭР-600", "ВВЭР-1200")
    ) is None


def test_automatic_aes_costs_fill_fuel_and_fixed_cost(monkeypatch):
    monkeypatch.setattr(
        calculation_parameters_services,
        "_aes_equipment_group_names_by_zone",
        lambda *_args: {},
    )
    monkeypatch.setattr(
        calculation_parameters_services,
        "_lcoe_parameters_for_fuel_cost",
        lambda: _DEFAULT_PARAMETERS,
    )
    row = SimpleNamespace(
        name="ВВЭР-1200 (1100)",
        energy_zone_id=1,
        technology_type_id=1,
    )

    costs = _automatic_fuel_cost_values([row], 37, {1: "АЭС"})[id(row)]

    assert costs == {
        "fuel_cost_winter": Decimal("0.3096499999999999"),
        "fuel_cost_summer": Decimal("0.3096499999999999"),
        "fixed_cost": Decimal("4.3"),
    }


def test_closed_aes_fuel_cost_selects_fuel_component_column_by_unit_power(monkeypatch):
    parameters = {
        "source_columns": [
            {"key": "1003", "label": "АЭС 1200"},
            {"key": "1004", "label": "АЭС 600"},
        ],
        "columns": [
            {
                "key": "nuclear-type:aes1200",
                "label": "АЭС-1200",
                "group_columns": [
                    {"key": "61", "group_id": 61, "source_column": {"key": "1003"}},
                    {"key": "62", "group_id": 62, "source_column": {"key": "1003"}},
                ],
            },
            {
                "key": "nuclear-type:aes600",
                "label": "АЭС-600",
                "group_columns": [
                    {"key": "63", "group_id": 63, "source_column": {"key": "1004"}},
                ],
            },
        ],
        "rows": [{
            "key": "1010",
            "source_rows": {"open": "1010"},
            "values": {"1003": "0.31", "1004": "0.32"},
            "source_values": {
                "61": "250",
                "62": "275",
                "63": "550",
                "nuclear-type:aes1200": "250",
                "nuclear-type:aes600": "550",
            },
        }],
    }
    monkeypatch.setattr(
        calculation_parameters_services,
        "_aes_equipment_group_names_by_zone",
        lambda *_args: {},
    )
    monkeypatch.setattr(
        calculation_parameters_services,
        "_lcoe_parameters_for_fuel_cost",
        lambda: parameters,
    )

    for unit_power, expected_cost in (
        (Decimal("999.9"), Decimal("550")),
        (Decimal("1000"), Decimal("250")),
        (Decimal("1200"), Decimal("250")),
    ):
        row = SimpleNamespace(
            id=1,
            name="АЭС",
            energy_zone_id=1,
            equipment_group_type_id=501,
            technology_type_id=1,
            numeric_values={"unit_power": unit_power},
        )
        costs = _automatic_fuel_cost_values(
            [row], 37, {1: "АЭС"}, closed_equipment_group_ids={501},
        )[id(row)]

        assert costs["fuel_cost_winter"] == expected_cost
        assert costs["fuel_cost_summer"] == expected_cost


def test_thermal_fuel_is_inferred_from_the_technology_name():
    coal_row = _technology("агр. ПСУ-КЭС уголь")
    gas_row = _technology("агр. ПСУ-КЭС")

    assert _lcoe_thermal_fuel_category(coal_row) == "coal"
    assert _lcoe_thermal_fuel_category(gas_row) == "gas"
    assert _cost(gas_row, "ТЭС") == Decimal("129.28228102953184")


def test_thermal_lcoe_column_uses_average_unit_power_thresholds():
    pgu = SimpleNamespace(
        name="ПГУ КЭС",
        fuel_category="gas",
        numeric_values={},
    )
    chp_coal = SimpleNamespace(
        name="ТЭЦ",
        fuel_category="coal",
        numeric_values={},
    )

    assert _lcoe_thermal_column(pgu, _DEFAULT_PARAMETERS, Decimal("149.9"))["label"] == "ПГУ-К<150"
    assert _lcoe_thermal_column(pgu, _DEFAULT_PARAMETERS, Decimal("150"))["label"] == "ПГУ-К>150"
    assert _lcoe_thermal_column(chp_coal, _DEFAULT_PARAMETERS, Decimal("169.9"))["label"] == "ТЭЦ_уг<170"
    assert _lcoe_thermal_column(chp_coal, _DEFAULT_PARAMETERS, Decimal("170"))["label"] == "ТЭЦ_уг>170"


def test_nonblock_one_mw_value_is_not_used_as_average_power(monkeypatch):
    row = SimpleNamespace(
        name="ПГУ КЭС",
        fuel_category="gas",
        equipment_group_type_id=55,
        numeric_values={"unit_power": 1},
    )
    monkeypatch.setattr(
        calculation_parameters_services.db.session,
        "get",
        lambda _model, _group_id: SimpleNamespace(technology_block_type="Неблочная"),
    )

    assert _thermal_row_needs_average_unit_power(row)
    assert _thermal_power_is_at_least(row, "150", Decimal("150")) is True


def test_reconstructed_kes_block_groups_use_gas_cost_column_by_average_power():
    block_200 = SimpleNamespace(
        name="Блоки 200К (газ)",
        fuel_category="gas",
        numeric_values={"unit_power": 200},
    )
    block_300 = SimpleNamespace(
        name="Блоки 300К (газ)",
        fuel_category="gas",
        numeric_values={"unit_power": 300},
    )

    assert _lcoe_technology_type_name(block_200, "") == "ТЭС"
    assert _cost(block_200, "ТЭС") == Decimal("81.15086495096402")
    assert _cost(block_300, "ТЭС") == Decimal("81.15086495096402")


def test_thermal_lcoe_column_maps_gpa_to_gas_turbine_column():
    row = SimpleNamespace(name="ГПА ТЭЦ", fuel_category="gas", numeric_values={})

    assert _lcoe_technology_type_name(row, "") == "ТЭС"
    assert _lcoe_thermal_column(row, _DEFAULT_PARAMETERS)["label"] == "ГТУ-Т"


def test_thermal_capital_cost_factor_uses_equipment_group_prefix_and_coal_fallback():
    factors = {
        "technologyCostFactorPgu": "1.08",
        "technologyCostFactorGtu": "1.04",
        "technologyCostFactorPsuCoal": "1.12",
    }

    assert _thermal_capital_cost_factor(_technology("ПГУ КЭС"), "gas", factors) == Decimal("1.08")
    assert _thermal_capital_cost_factor(_technology("ГПА ТЭЦ"), "gas", factors) == Decimal("1.04")
    assert _thermal_capital_cost_factor(_technology("ПСУ ТЭЦ"), "coal", factors) == Decimal("1.12")
    assert _thermal_capital_cost_factor(_technology("ПСУ ТЭЦ"), "gas", factors) == Decimal("1")


def test_capital_cost_applies_territory_then_technology_factor():
    factors = {
        "technologyCostFactorPgu": "1.08",
        "technologyCostFactorGtu": "1.04",
        "technologyCostFactorPsuCoal": "1.12",
    }
    averages = {3: {"gas": Decimal("1.25"), "coal": Decimal("1.20")}}

    assert _lcoe_capital_cost_with_coefficients(
        Decimal("100"), _technology("ПГУ КЭС"), "ТЭС", "gas", 3, averages, factors,
    ) == Decimal("135.0000")
    assert _lcoe_capital_cost_with_coefficients(
        Decimal("100"), _technology("ГТУ ТЭЦ"), "ТЭС", "gas", 3, averages, factors,
    ) == Decimal("130.0000")
    assert _lcoe_capital_cost_with_coefficients(
        Decimal("100"), _technology("ПСУ ТЭЦ уголь"), "ТЭС", "coal", 3, averages, factors,
    ) == Decimal("134.400000")
    assert _lcoe_capital_cost_with_coefficients(
        Decimal("100"), _technology("ПГУ КЭС"), "ГЭС", "gas", 3, averages, factors,
    ) == Decimal("100")


def test_capital_cost_applies_nonthermal_factors_by_technology_type():
    factors = {
        "technologyCostFactorAes": "1.37",
        "technologyCostFactorGes": "1.42",
        "technologyCostFactorViesne": "1.25",
    }
    expected_by_type = (
        ("АЭС", _technology("АЭС"), Decimal("137.00")),
        ("ГЭС", _technology("ГЭС"), Decimal("142.00")),
        ("ВИЭ", _technology("ВЭС"), Decimal("125.00")),
        ("ВИЭ", _technology("СЭС"), Decimal("125.00")),
        ("ВИЭ+СНЭ", _technology("ВИЭ+СНЭ"), Decimal("125.00")),
        ("ГАЭС", _technology("Накопитель (ГАЭС)"), Decimal("125.00")),
    )

    for technology_type, row, expected in expected_by_type:
        assert _lcoe_capital_cost_with_coefficients(
            Decimal("100"), row, technology_type, None, 3,
            {3: {"gas": Decimal("1.25")}}, factors,
        ) == expected


def test_thermal_type_without_supported_subtype_gets_no_cost_factor():
    assert _lcoe_capital_cost_with_coefficients(
        Decimal("100"), _technology("обычная ТЭС"), "ТЭС", "gas", 3,
        {3: {"gas": Decimal("1.25")}}, {"technologyCostFactorPgu": "1.08"},
    ) == Decimal("125.00")


def test_thermal_fuel_cost_uses_lcoe_cycle_and_territory_fuel_price():
    fuel_price = Decimal("2000")
    chp_row = _technology("бл. ПГУ-ТЭЦ газ")
    kes_row = _technology("бл. ПГУ-КЭС газ")

    assert _lcoe_thermal_fuel_cost(chp_row, "ТЭС", "winter", _DEFAULT_PARAMETERS, fuel_price) == Decimal("0.45544557692307688")
    assert _lcoe_thermal_fuel_cost(chp_row, "ТЭС", "summer", _DEFAULT_PARAMETERS, fuel_price) == Decimal("0.5062")
    assert _lcoe_thermal_fuel_cost(kes_row, "ТЭС", "winter", _DEFAULT_PARAMETERS, fuel_price) == Decimal("0.4514075346462135")
    assert _lcoe_thermal_fuel_cost(kes_row, "ТЭС", "summer", _DEFAULT_PARAMETERS, fuel_price) == Decimal("0.4514075346462135")
    assert _lcoe_thermal_fuel_cost(kes_row, "АЭС", "winter", _DEFAULT_PARAMETERS, fuel_price) == Decimal("0")
    assert _lcoe_thermal_fuel_cost(kes_row, "ТЭС", "winter", _DEFAULT_PARAMETERS, None) is None


def test_thermal_fuel_cost_uses_lcoe_page_equipment_overrides_for_both_cycles(monkeypatch):
    parameters = deepcopy(_DEFAULT_PARAMETERS)
    source_column = next(
        column for column in _DEFAULT_PARAMETERS["columns"]
        if column["label"] == "ПГУ-Т>150"
    )
    parameters["source_columns"] = _DEFAULT_PARAMETERS["columns"]
    parameters["columns"] = [{
        **source_column,
        "key": "9001",
        "group_id": 9001,
        "availability": "open",
    }]
    condensing_row = next(
        row for row in parameters["rows"]
        if row["indicator"] == "на отпуск электрической энергии в кондесационном цикле"
    )
    cogeneration_row = next(
        row for row in parameters["rows"]
        if row["indicator"] == "на отпуск электроэнергии в теплофикационном цикле"
    )
    condensing_row["source_values"] = {"9001": "300"}
    cogeneration_row["source_values"] = {"9001": "200"}
    technology = SimpleNamespace(
        name="Бл. ПГУ-ТЭЦ газ",
        equipment_group_type_id=9001,
        fuel_category="gas",
        numeric_values={"unit_power": 180},
    )
    monkeypatch.setattr(
        calculation_parameters_services,
        "_thermal_equipment_group_name",
        lambda _row: "ПГУ-ТЭЦ газ",
    )

    assert _lcoe_thermal_fuel_cost(
        technology, "ТЭС", "winter", parameters, Decimal("2000"),
    ) == Decimal("0.4")
    assert _lcoe_thermal_fuel_cost(
        technology, "ТЭС", "summer", parameters, Decimal("2000"),
    ) == Decimal("0.6")


def test_automatic_thermal_fuel_cost_uses_average_power_and_lcoe_cycle_rows(monkeypatch):
    technologies = [
        SimpleNamespace(
            id=51,
            name="ПГУ-КЭС газ",
            fuel_category="gas",
            energy_zone_id=1,
            technology_type_id=1,
            numeric_values={},
        ),
        SimpleNamespace(
            id=52,
            name="ПГУ-КЭС газ",
            fuel_category="gas",
            energy_zone_id=1,
            technology_type_id=1,
            numeric_values={},
        ),
        SimpleNamespace(
            id=53,
            name="ПГУ-ТЭЦ газ",
            fuel_category="gas",
            energy_zone_id=1,
            technology_type_id=1,
            numeric_values={},
        ),
    ]
    aggregate_details = {
        51: [{"power": Decimal("149.9")}],
        52: [{"power": Decimal("150")}],
        53: [{"power": Decimal("180")}],
    }
    average_power_by_row = calculation_parameters_services._average_thermal_unit_power_by_row(
        technologies, {1: "ТЭС"}, aggregate_details,
    )
    monkeypatch.setattr(
        calculation_parameters_services,
        "_automatic_fuel_cost_sources",
        lambda *_args: (_DEFAULT_PARAMETERS, {1: {"gas": Decimal("2000")}}),
    )

    costs = _automatic_fuel_cost_values(
        technologies, 37, {1: "ТЭС"}, average_power_by_row,
    )

    assert costs[id(technologies[0])] == {
        "fuel_cost_winter": Decimal("0.4808"),
        "fuel_cost_summer": Decimal("0.4808"),
        "fixed_cost": Decimal("1.8"),
    }
    assert costs[id(technologies[1])] == {
        "fuel_cost_winter": Decimal("0.4514075346462135"),
        "fuel_cost_summer": Decimal("0.4514075346462135"),
        "fixed_cost": Decimal("1.7318289424745099"),
    }
    assert costs[id(technologies[2])] == {
        "fuel_cost_winter": Decimal("0.45544557692307688"),
        "fuel_cost_summer": Decimal("0.5062"),
        "fixed_cost": Decimal("1.9"),
    }


def test_automatic_fixed_costs_use_lcoe_values_for_renewables_and_existing_hydro():
    solar = SimpleNamespace(
        name="СЭС",
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="1"),
        technology_type_id=1,
    )
    wind = SimpleNamespace(
        name="ВЭС",
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="1"),
        technology_type_id=2,
    )
    hydro = SimpleNamespace(
        name="ГЭС",
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="10"),
        technology_type_id=3,
    )
    new_hydro = SimpleNamespace(
        name="ГЭС",
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="10"),
        technology_type_id=3,
        planned_station_id=100,
    )

    costs = _automatic_fuel_cost_values(
        [solar, wind, hydro, new_hydro],
        None,
        {1: "СЭС", 2: "ВЭС", 3: "ГЭС"},
    )

    assert costs[id(solar)]["fixed_cost"] == Decimal("1.5469510651363637")
    assert costs[id(wind)]["fixed_cost"] == Decimal("3.3968379040714285")
    assert costs[id(hydro)]["fixed_cost"] == Decimal("2.0534763599999997")
    assert "fixed_cost" not in costs[id(new_hydro)]


def test_automatic_fixed_cost_for_vie_is_weighted_by_installed_wind_and_solar_power():
    renewable = SimpleNamespace(
        id=5,
        name="ВИЭ",
        energy_zone_id=1,
        technology_type_id=4,
    )
    aggregate_details = [
        {"station_type": "вэс", "power": Decimal("75")},
        {"station_type": "сэс", "power": Decimal("25")},
    ]

    costs = _automatic_fuel_cost_values(
        [renewable],
        None,
        {4: "ВИЭ"},
        aggregate_details_by_row={renewable.id: aggregate_details},
    )
    expected = (
        Decimal("3.3968379040714285") * Decimal("75")
        + Decimal("1.5469510651363637") * Decimal("25")
    ) / Decimal("100")

    assert costs[id(renewable)]["fixed_cost"] == expected
    assert _lcoe_renewable_fixed_cost(renewable, _DEFAULT_PARAMETERS, []) is None


def test_automatic_fixed_cost_uses_edited_lcoe_cell_value():
    parameters = deepcopy(_DEFAULT_PARAMETERS)
    fixed_cost_row = next(
        row for row in parameters["rows"]
        if "условно-постоянные эксплуатационные затраты" in row["indicator"]
    )
    fixed_cost_row["source_values"] = {"9001": "5000"}
    parameters["source_columns"] = _DEFAULT_PARAMETERS["columns"]
    parameters["columns"] = [{
        "group_columns": [{"group_id": 9001, "key": "9001", "source_column": {"key": "1022"}}],
    }]
    solar = SimpleNamespace(
        name="СЭС",
        energy_zone_id=1,
        energy_zone=SimpleNamespace(number="1"),
        equipment_group_type_id=9001,
        technology_type_id=1,
    )

    assert _lcoe_fixed_cost(solar, "СЭС", parameters) == Decimal("5")


def test_territory_fuel_price_uses_the_general_scheme_year():
    record = SimpleNamespace(
        years=[2041, 2042],
        rows=[
            {"label": "Средняя цена газа", "values": ["8.5", "9.25"]},
            {"label": "Средняя цена угля", "values": ["4.5", "5.75"]},
        ],
    )

    assert _territory_fuel_price(record, "gas", 2042) == Decimal("9.25")
    assert _territory_fuel_price(record, "coal", 2042) == Decimal("5.75")
    assert _territory_fuel_price(record, "gas", 2043) is None


def test_thermal_cost_is_resolved_when_technology_type_reference_is_missing():
    technology = _technology("агр. ПСУ-ТЭЦ уголь")
    technology_type = _lcoe_technology_type_name(technology, "")
    base_value = _cost(technology, technology_type)
    result = _apply_lcoe_territorial_coefficient(
        base_value,
        technology_type,
        _lcoe_thermal_fuel_category(technology),
        1,
        {1: {"coal": Decimal("1.225")}},
    )

    assert technology_type == "ТЭС"
    assert base_value == Decimal("252")
    assert result == Decimal("308.700")


def test_aggregated_psu_coal_row_uses_non_block_lcoe_value_and_zone_coefficient():
    parameters = deepcopy(_DEFAULT_PARAMETERS)
    psu_non_block = next(
        column for column in parameters["columns"]
        if column["label"] == "КЭС_уг<170"
    )
    row_one = _lcoe_row_by_source_row(parameters, 1023)
    row_one["values"][psu_non_block["key"]] = "129.282281029532"

    technology = _technology("агр. ПСУ-КЭС уголь")
    fuel_category = _lcoe_thermal_fuel_category(technology)
    base_value = _lcoe_capital_cost_column(
        technology,
        "ТЭС",
        "1",
        parameters,
    )
    result = _apply_lcoe_territorial_coefficient(
        base_value,
        "ТЭС",
        fuel_category,
        1,
        {1: {"coal": Decimal("1.225")}},
    )

    assert base_value == Decimal("129.282281029532")
    assert result == Decimal("158.370794261176700")


def test_capital_cost_uses_the_lcoe_page_value_for_equipment_group():
    parameters = deepcopy(_DEFAULT_PARAMETERS)
    row_one = _lcoe_row_by_source_row(parameters, 1023)
    row_one["source_values"] = {"77": "123.4567"}
    parameters["source_columns"] = deepcopy(parameters["columns"])
    parameters["columns"].append({
        "key": "77",
        "label": "СЭС группа",
        "group_columns": [{
            "key": "77",
            "group_id": 77,
            "availability": "open",
            "source_column": {"key": "1022"},
        }],
    })
    technology = SimpleNamespace(
        name="СЭС",
        equipment_group_type_id=77,
        energy_zone_id=1,
        fuel_category=None,
        numeric_values={},
    )

    assert _lcoe_capital_cost_column(technology, "СЭС", "1", parameters) == Decimal("123.4567")


def test_aes_cost_uses_equipment_type():
    assert _cost(_technology("ВВЭР-1200 (1100)"), "АЭС") == Decimal("200")
    assert _cost(_technology("АЭС"), "АЭС", aes_groups=("ВВЭР-600",)) == Decimal("440.16129651490417")
    assert _cost(_technology("АЭС"), "АЭС", aes_groups=("ВВЭР-600", "ВВЭР-1200")) is None


def test_hydro_and_closed_aes_have_zero_capital_and_modernization_costs():
    hydro_row = SimpleNamespace(equipment_group_type_id=77)
    closed_aes_row = SimpleNamespace(equipment_group_type_id=88)
    open_aes_row = SimpleNamespace(equipment_group_type_id=99)

    assert _technology_row_has_zero_capital_and_modernization_cost(
        hydro_row, "ГЭС", set(),
    )
    assert _technology_row_has_zero_capital_and_modernization_cost(
        closed_aes_row, "АЭС", {88},
    )
    assert not _technology_row_has_zero_capital_and_modernization_cost(
        open_aes_row, "АЭС", {88},
    )


def test_hydro_over_100_mw_uses_card_capital_investment_value():
    hydro_row = SimpleNamespace(name="ГЭС", numeric_values={"unit_power": 125})
    small_hydro_row = SimpleNamespace(name="ГЭС", numeric_values={"unit_power": 100})
    named_hydro_row = SimpleNamespace(name="ГЭС более 100 МВт", numeric_values={})

    assert _is_ges_over_100_mw(hydro_row, "ГЭС")
    assert not _is_ges_over_100_mw(small_hydro_row, "ГЭС")
    assert _is_ges_over_100_mw(small_hydro_row, "ГЭС", Decimal("104"))
    assert _is_ges_over_100_mw(named_hydro_row, "ГЭС")
    assert not _is_ges_over_100_mw(hydro_row, "ТЭС")
    card_value = _lcoe_capital_cost_column(
        hydro_row,
        "ГЭС",
        "5",
        _DEFAULT_PARAMETERS,
        ges_over_100_value=Decimal("439.07"),
    )
    assert card_value == Decimal("439.07")
    assert _lcoe_capital_cost_with_coefficients(
        card_value,
        hydro_row,
        "ГЭС",
        None,
        5,
        {},
        {"technologyCostFactorGes": "1.42"},
        apply_technology_factor=False,
    ) == Decimal("439.07")
    assert _lcoe_capital_cost_with_coefficients(
        card_value,
        hydro_row,
        "ГЭС",
        None,
        5,
        {},
        {"technologyCostFactorGes": "1.42"},
    ) == Decimal("623.4794")
    assert _lcoe_capital_cost_column(
        small_hydro_row,
        "ГЭС",
        "12",
        _DEFAULT_PARAMETERS,
    ) == Decimal("282.3606586459837")


def test_gaes_cost_uses_card_capital_investment_value():
    gaes_row = _technology("ГАЭС")

    assert _is_gaes_technology("ГАЭС")
    assert _is_gaes_technology("Накопитель (ГАЭС)")
    assert not _is_gaes_technology("ГЭС")
    card_value = _lcoe_capital_cost_column(
        gaes_row,
        "ГАЭС",
        "1",
        _DEFAULT_PARAMETERS,
        gaes_value=Decimal("172.32"),
    )
    assert card_value == Decimal("172.32")
    assert _lcoe_capital_cost_with_coefficients(
        card_value,
        gaes_row,
        "ГАЭС",
        None,
        1,
        {},
        {"technologyCostFactorViesne": "1.25"},
        apply_technology_factor=False,
    ) == Decimal("172.32")
    assert _cost(_technology("Накопитель (ГАЭС)"), "Накопитель (ГАЭС)") is None


def test_capital_costs_from_tep_keep_two_decimal_places():
    tep_values = {"capital_cost_from_tep": True}

    assert _technology_value_display_digits("capital_cost", tep_values) == 2
    assert _technology_value_display_digits("capital_cost", {}) == 1
    assert _technology_value_display_digits("modernization_cost", tep_values) == 1
    assert format_decimal_for_display(
        Decimal("439.07"), digits=_technology_value_display_digits("capital_cost", tep_values)
    ) == "439,07"


def test_hydro_cost_uses_available_zone_columns_and_renewables():
    assert _cost(_technology("ГЭС"), "ГЭС", zone="12") == Decimal("282.3606586459837")
    assert _cost(_technology("ГЭС"), "ГЭС", zone="11") == Decimal("154.32754800042247")
    assert _cost(_technology("ГЭС"), "ГЭС", zone="10") == Decimal("167.15132059096308")
    assert _cost(_technology("ГЭС"), "ГЭС", zone="5") is None
    assert _cost(_technology("СЭС"), "СЭС") == Decimal("87.67503758999999")
    assert _cost(_technology("ВЭС"), "ВЭС") == Decimal("96.8746920065218")
    assert _cost(_technology("Накопитель (ГАЭС)"), "Накопитель (ГАЭС)") is None


def test_modernization_cost_is_60_percent_for_all_technology_types():
    assert _technology_modernization_cost("ТЭС", Decimal("158.3707942611767")) == Decimal("95.02247655670602")
    assert _technology_modernization_cost("ТЭС", None) is None
    assert _technology_modernization_cost("АЭС", Decimal("225.481563700812")) == Decimal("135.2889382204872")
    assert _technology_modernization_cost("ГЭС", None) is None


def test_thermal_cost_uses_the_zone_average_for_its_main_fuel_only():
    averages = {3: {"gas": Decimal("1.125"), "coal": Decimal("0.950")}}
    base = Decimal("100")

    assert _apply_lcoe_territorial_coefficient(base, "ТЭС", "gas", 3, averages) == Decimal("112.500")
    assert _apply_lcoe_territorial_coefficient(base, "ТЭС", "coal", 3, averages) == Decimal("95.000")
    assert _apply_lcoe_territorial_coefficient(base, "ГЭС", "gas", 3, averages) == base


def test_missing_source_value_does_not_create_a_cost():
    assert _cost(_technology("ГЭС"), "ГЭС", zone="1") is None


def test_renewable_capital_cost_is_weighted_by_installed_wind_and_solar_power():
    technology = _technology("ВИЭ")
    weighted_cost = _lcoe_renewable_capital_cost(
        technology,
        "1",
        _DEFAULT_PARAMETERS,
        [
            {"station_type": "вэс", "power": Decimal("75")},
            {"station_type": "сэс", "power": Decimal("25")},
        ],
    )

    assert weighted_cost == (
        Decimal("96.8746920065218") * Decimal("75")
        + Decimal("87.67503758999999") * Decimal("25")
    ) / Decimal("100")
    assert _lcoe_capital_cost_with_coefficients(
        weighted_cost,
        technology,
        "ВИЭ",
        None,
        1,
        {},
        {"technologyCostFactorViesne": "1.25"},
    ) == weighted_cost * Decimal("1.25")


def test_renewable_capital_cost_uses_edited_wind_and_solar_lcoe_column_values():
    parameters = deepcopy(_DEFAULT_PARAMETERS)
    row_one = _lcoe_row_by_source_row(parameters, 1023)
    row_one["source_values"] = {"81": "120", "82": "80"}
    parameters["columns"] = [
        {
            "key": "81",
            "category": "ВИЭ",
            "label": "ВЭС",
            "availability": "open",
            "group_columns": [{
                "key": "81",
                "group_id": 81,
                "availability": "open",
                "source_column": {"key": "1023", "label": "ВЭС"},
            }],
        },
        {
            "key": "82",
            "category": "ВИЭ",
            "label": "СЭС",
            "availability": "open",
            "group_columns": [{
                "key": "82",
                "group_id": 82,
                "availability": "open",
                "source_column": {"key": "1022", "label": "СЭС"},
            }],
        },
    ]

    assert _lcoe_renewable_capital_cost(
        _technology("ВИЭ"),
        "1",
        parameters,
        [
            {"station_type": "вэс", "power": Decimal("75")},
            {"station_type": "сэс", "power": Decimal("25")},
        ],
    ) == Decimal("110")


def test_renewable_capital_cost_requires_installed_power_and_matching_lcoe_values():
    technology = _technology("ВИЭ")

    assert _lcoe_renewable_capital_cost(
        technology, "1", _DEFAULT_PARAMETERS, [],
    ) is None
    assert _lcoe_renewable_capital_cost(
        technology,
        "1",
        _DEFAULT_PARAMETERS,
        [{"station_type": "геоэс", "power": Decimal("50")}],
    ) is None
