from types import SimpleNamespace

from app.generation.services.station_services import station_fuel_services
from app.generation.services.station_services.station_fuel_services import (
    get_equipment_group_fuels_by_year,
    select_equipment_group_fuels_by_year,
    select_main_fuel_by_year,
    select_tes_type_by_year,
)


def _fuel_row(year, **values):
    return SimpleNamespace(year_number=year, **values)


def test_select_main_fuel_sums_group_values_per_year():
    rows = [
        _fuel_row(2024, gaz=10, mazut=6),
        _fuel_row(2024, gaz=2, mazut=9),
        _fuel_row(2025, gaz=1, ugol=12),
        _fuel_row(2026, gaz=0, ugol=None),
    ]

    assert select_main_fuel_by_year(rows, 2024, 2026) == {
        2024: "Мазут",
        2025: "Уголь",
        2026: None,
    }


def test_select_main_fuel_breaks_ties_by_fuel_column_order():
    rows = [_fuel_row(2024, gaz=5, mazut=5)]

    assert select_main_fuel_by_year(rows, 2024, 2024) == {2024: "Газ"}


def test_select_main_fuel_ignores_rows_outside_selected_years():
    rows = [
        _fuel_row(2023, gaz=100),
        _fuel_row(2024, mazut=3),
        _fuel_row(2025, gaz=100),
    ]

    assert select_main_fuel_by_year(rows, 2024, 2024) == {2024: "Мазут"}


def test_select_tes_type_by_year_maps_ved_and_ignores_non_type_codes():
    rows = [
        _fuel_row(2024, ved=1),
        _fuel_row(2025, ved=2),
        _fuel_row(2026, ved=3),
        _fuel_row(2027, ved=4),
        _fuel_row(2028, ved=0),
        _fuel_row(2029, ved=99),
    ]

    assert select_tes_type_by_year(rows, 2024, 2029) == {
        2024: "КЭС",
        2025: "ТЭЦ",
        2026: "ТЭЦ",
        2027: "КЭС",
        2028: None,
        2029: None,
    }


def test_select_tes_type_by_year_returns_no_value_when_group_types_conflict():
    rows = [_fuel_row(2024, ved=1), _fuel_row(2024, ved=2)]

    assert select_tes_type_by_year(rows, 2024, 2024) == {2024: None}


def test_select_main_fuel_supports_additional_fuel_columns():
    rows = [
        _fuel_row(2024, gaz_prir=4, maztop=8),
        _fuel_row(2024, gaz_prir=6, maztop=1),
        _fuel_row(2025, gaz_prir=3, maztop=9),
    ]

    assert select_main_fuel_by_year(
        rows,
        2024,
        2025,
        fuel_type_attrs=("gaz_prir", "maztop"),
        fuel_labels={"gaz_prir": "газ природный", "maztop": "мазут топочный"},
    ) == {
        2024: "газ природный",
        2025: "мазут топочный",
    }


def test_hierarchy_selects_first_level_main_and_direct_child_subtype():
    main_rows = [_fuel_row(2024, ugol=900, kuzn=800, podm=200)]
    extra_rows = [_fuel_row(2024, kuzngd=600, kuznss=200)]
    fuel_records = [
        SimpleNamespace(id=1, nazvl="b", name="Всего", parent_id=None),
        SimpleNamespace(
            id=2, nazvl="ugol", name="Уголь, в т.ч.", parent_id=1
        ),
        SimpleNamespace(
            id=3, nazvl="kuzn", name="Уголь кузнецкий", parent_id=2
        ),
        SimpleNamespace(
            id=4,
            nazvl="kuzngd",
            name="Уголь кузнецкий марки Г, Д",
            parent_id=3,
        ),
        SimpleNamespace(
            id=5,
            nazvl="kuznss",
            name="Уголь кузнецкий марки СС",
            parent_id=3,
        ),
        SimpleNamespace(
            id=6, nazvl="podm", name="Уголь подмосковный", parent_id=2
        ),
    ]

    assert select_equipment_group_fuels_by_year(
        main_rows, extra_rows, 2024, 2024, fuel_records
    ) == (
        {2024: "Уголь, в т.ч."},
        {2024: "Уголь кузнецкий"},
    )


def test_get_equipment_group_fuels_sums_both_tables_and_uses_parent_fuel(
    monkeypatch,
):
    main_rows = [
        _fuel_row(2024, gaz=8),
        _fuel_row(2024, gaz=7),
    ]
    extra_rows = [
        _fuel_row(2024, gaz_prir=10, gazpp=100),
        _fuel_row(2024, gaz_prir=8, gazpp=100),
    ]
    fuel_records = [
        SimpleNamespace(id=1, nazvl="b", name="Всего", parent_id=None),
        SimpleNamespace(id=2, nazvl="gaz", name="Газ", parent_id=1),
        SimpleNamespace(
            id=3, nazvl="gaz_prir", name="Природный газ", parent_id=2
        ),
    ]

    def group_rows(model, *_args):
        if model is station_fuel_services.EquipmentGroupFuelParam:
            return main_rows
        return extra_rows

    monkeypatch.setattr(
        station_fuel_services, "_group_fuel_param_rows", group_rows
    )
    monkeypatch.setattr(
        station_fuel_services,
        "_fuel_records_for_version",
        lambda version_id: fuel_records,
    )

    assert get_equipment_group_fuels_by_year({1}, 2024, 2024, 7) == (
        {2024: "Газ"},
        {2024: "Природный газ"},
    )
