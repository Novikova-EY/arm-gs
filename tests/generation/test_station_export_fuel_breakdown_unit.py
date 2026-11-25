from types import SimpleNamespace

from openpyxl import load_workbook

from app.common.services import database_version_filter
from app.generation.services.station_services import export_station_services as export_service


def _versioned_section(values):
    return {"aggregated": {"p_ust": {1: values}}}


def test_excel_totals_keep_fuel_rows_with_zero_values(monkeypatch):
    monkeypatch.setattr(export_service, "get_current_db_version_id", lambda: 1)
    monkeypatch.setattr(database_version_filter, "get_current_db_version_id", lambda: 1)
    monkeypatch.setattr(
        export_service,
        "get_station_type_list_full",
        lambda: [SimpleNamespace(id=265, name="ТЭС")],
    )
    monkeypatch.setattr(
        export_service,
        "get_tes_type_list_full",
        lambda: [
            SimpleNamespace(id=150, name="ДЭС"),
            SimpleNamespace(id=151, name="ДГА"),
        ],
    )
    monkeypatch.setattr(export_service, "get_tes_machine_type_list_full", lambda: [])
    monkeypatch.setattr(
        export_service,
        "get_fuel_type_list_full",
        lambda: [
            SimpleNamespace(id=1, name="газ", display_order=1),
            SimpleNamespace(id=2, name="уголь", display_order=2),
        ],
    )

    for builder_name in (
        "build_energy_unit_aggregates",
        "build_regional_district_aggregates",
        "build_regional_energy_system_aggregates",
        "build_union_energy_system_aggregates",
        "build_energy_system_type_aggregates",
        "build_total_energy_system_type_aggregates",
    ):
        monkeypatch.setattr(export_service, builder_name, lambda _data: {})

    data = {
        "stations_grouped": {},
        "station_type_name": {265: "ТЭС"},
        "tes_type_name": {150: "ДЭС", 151: "ДГА"},
        "tes_machine_type_name": {},
        "fuel_type_name": {1: "газ", 2: "уголь"},
        "fuel_type_display_order": {1: 1, 2: 2},
        "aggregate_power_by_regional_districts": {"aggregated": {"p_ust": {}}},
        "aggregate_power_by_total_energy_system_types": {
            "aggregated": {"p_ust": {1: {2024: 30}}}
        },
        "aggregate_total_energy_system_types_by_station_types": _versioned_section(
            {265: {2024: 30}}
        ),
        "aggregate_total_energy_system_types_by_tes_types": _versioned_section(
            {150: {2024: 10}, 151: {2024: 20}}
        ),
        "aggregate_total_energy_system_types_by_tes_types_with_fuel": _versioned_section(
            {
                150: {
                    1: {2024: 10},
                    2: {2024: 0},
                },
                151: {
                    1: {2024: 0},
                    2: {2024: 20},
                },
            }
        ),
        "aggregate_total_energy_system_types_by_tes_machine_types": _versioned_section({}),
        "aggregate_total_energy_system_types_by_tes_machine_types_with_fuel": _versioned_section(
            {}
        ),
    }

    output = export_service.generate_excel_export_with_all_totals(
        data=data,
        rows=[],
        start_year=2024,
        end_year=2024,
        rounding_digits=1,
        show_totals=True,
    )
    worksheet = load_workbook(output, data_only=True, read_only=True).active
    rows = list(worksheet.iter_rows(values_only=True))
    labels = [str(row[3] or "") for row in rows]

    diesel_index = next(i for i, label in enumerate(labels) if label.strip() == "ДЭС")
    diesel_fuels = [label.strip() for label in labels[diesel_index + 1 : diesel_index + 3]]
    diesel_generator_index = next(i for i, label in enumerate(labels) if label.strip() == "ДГА")
    diesel_generator_fuels = [
        label.strip()
        for label in labels[diesel_generator_index + 1 : diesel_generator_index + 3]
    ]

    assert diesel_fuels == ["газ", "уголь"]
    assert diesel_generator_fuels == ["газ", "уголь"]
