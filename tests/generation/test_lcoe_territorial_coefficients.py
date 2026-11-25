from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.generation.routes import generation_bp
from app.generation.services.lcoe_territorial_coefficients import (
    _coefficient_values,
    _energy_zone_sort_key,
    _zone_averages,
    get_lcoe_territorial_filter_options,
    parse_coefficient,
    parse_submitted_coefficients,
)


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        ("1", Decimal("1.000")),
        ("0,125", Decimal("0.125")),
        ("12.34", Decimal("12.340")),
        ("0", Decimal("0.000")),
    ],
)
def test_parse_coefficient_accepts_nonnegative_values_with_three_decimal_places(raw_value, expected):
    assert parse_coefficient(raw_value) == expected


@pytest.mark.parametrize("raw_value", ["", "abc", "-0.001", "0.0001", "NaN", "Infinity", "1000000000"])
def test_parse_coefficient_rejects_invalid_values(raw_value):
    with pytest.raises(ValueError):
        parse_coefficient(raw_value)


def test_parse_submitted_coefficients_reads_named_form_fields():
    values = parse_submitted_coefficients(
        {
            "coefficients[17][gas]": "1,250",
            "coefficients[17][coal]": "1.300",
            "coefficients[23][gas]": "0.875",
            "coefficients[23][coal]": "0.900",
        },
        {17, 23},
    )

    assert values == {
        17: {"gas": Decimal("1.250"), "coal": Decimal("1.300")},
        23: {"gas": Decimal("0.875"), "coal": Decimal("0.900")},
    }


def test_autosave_route_returns_saved_value_and_updated_averages(app, client):
    app.register_blueprint(generation_bp, url_prefix="/generation")
    saved = {"value": "1,250", "gas_average": "1,180", "coal_average": "1,200"}

    with patch(
        "app.generation.routes.lcoe_routes.save_lcoe_territorial_coefficient",
        return_value=saved,
    ) as save:
        response = client.post(
            "/generation/lcoe/territorial-coefficients",
            json={"regional_district_id": 5, "field": "gas", "value": "1,25"},
        )

    assert response.status_code == 200
    assert response.get_json() == {"ok": True, **saved}
    save.assert_called_once_with(5, "gas", "1,25")


def test_autosave_route_returns_validation_errors_as_json(app, client):
    app.register_blueprint(generation_bp, url_prefix="/generation")

    with patch(
        "app.generation.routes.lcoe_routes.save_lcoe_territorial_coefficient",
        side_effect=ValueError("Некорректный коэффициент."),
    ):
        response = client.post(
            "/generation/lcoe/territorial-coefficients",
            json={"regional_district_id": 5, "field": "gas", "value": "invalid"},
        )

    assert response.status_code == 400
    assert response.get_json() == {"ok": False, "error": "Некорректный коэффициент."}


def test_energy_zone_sort_key_orders_numeric_zone_numbers_naturally():
    districts = [
        SimpleNamespace(energy_zone=SimpleNamespace(number="10", name="Zone 10"), name="District"),
        SimpleNamespace(energy_zone=SimpleNamespace(number="2", name="Zone 2"), name="District"),
        SimpleNamespace(energy_zone=SimpleNamespace(number="1", name="Zone 1"), name="District"),
        SimpleNamespace(energy_zone=SimpleNamespace(number="11", name="Zone 11"), name="District"),
    ]

    ordered = sorted(districts, key=_energy_zone_sort_key)

    assert [district.energy_zone.number for district in ordered] == ["1", "2", "10", "11"]


def test_lcoe_filter_options_use_distinct_values_for_all_table_columns():
    zone = SimpleNamespace(id=1, number="1", name="ОЭС Северо-Запада")
    district = SimpleNamespace(id=5, id_energy_zone=1, name_full="Республика Карелия", name="Карелия")
    groups = [{
        "energy_zone": zone,
        "gas_average": Decimal("1.225"),
        "coal_average": Decimal("1.225"),
        "rows": [{
            "district": district,
            "gas_coefficient": Decimal("1.225"),
            "coal_coefficient": Decimal("1.225"),
        }],
    }]

    options = get_lcoe_territorial_filter_options(groups)

    assert options["zone_number"] == [{"value": "1", "label": "1"}]
    assert options["district_name"] == [{"value": "Республика Карелия", "label": "Республика Карелия"}]
    assert options["gas_coefficient"] == [{"value": "1,225", "label": "1,225"}]
    assert len(options) == 7


def test_excel_values_are_used_as_initial_coefficients_and_zone_averages_are_calculated():
    district = SimpleNamespace(name_full="Республика Карелия", name="Карелия", id_energy_zone=1)
    gas, coal = _coefficient_values(district, saved_coefficients=None)
    assert (gas, coal) == (Decimal("1.225"), Decimal("1.225"))

    averages = _zone_averages([
        {"district": district, "gas_coefficient": Decimal("1.225"), "coal_coefficient": Decimal("1.225")},
        {"district": SimpleNamespace(id_energy_zone=1), "gas_coefficient": Decimal("1.150"), "coal_coefficient": Decimal("1.100")},
    ])
    assert averages[1] == {"gas": Decimal("1.188"), "coal": Decimal("1.163")}
