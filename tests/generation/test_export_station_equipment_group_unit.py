# -*- coding: utf-8 -*-
"""Проверки групп агрегатов в полном Excel-экспорте."""

from types import SimpleNamespace

from app.generation.services.station_services.export_station_services import (
    equipment_group_type_display_name,
    resolve_machine_equipment_group_label,
)


def test_type_display_name():
    assert equipment_group_type_display_name(SimpleNamespace(name="ТЭЦ-130 МВт")) == "ТЭЦ-130 МВт"
    assert equipment_group_type_display_name(SimpleNamespace(name="  ТЭЦ-КЭС  ")) == "ТЭЦ-КЭС"


def test_type_display_name_skips_unset():
    assert equipment_group_type_display_name(None) == "–"
    assert equipment_group_type_display_name(SimpleNamespace(name="")) == "–"
    assert equipment_group_type_display_name(SimpleNamespace(name="не указано")) == "–"


def test_resolve_uses_equipment_group_type_not_fuel_name():
    machine = SimpleNamespace(
        id=10,
        machine_group="",
        id_equipment_group=1055,
        equipment_group=SimpleNamespace(name="ТЭЦ-130 МВт"),
        machine_fuel_param=SimpleNamespace(
            equipment_group=SimpleNamespace(name="Кировская ТЭЦ-2", name_ext=None)
        ),
    )
    assert resolve_machine_equipment_group_label(machine) == "ТЭЦ-130 МВт"


def test_resolve_prefers_type_name_map():
    machine = SimpleNamespace(
        id=10,
        id_equipment_group=1289,
        equipment_group=None,
        machine_fuel_param=None,
    )
    assert resolve_machine_equipment_group_label(
        machine,
        type_names_by_id={1289: "ТЭЦ-КЭС"},
    ) == "ТЭЦ-КЭС"


def test_resolve_empty_without_type():
    machine = SimpleNamespace(
        id=10,
        machine_group="не тип",
        id_equipment_group=None,
        equipment_group=None,
        machine_fuel_param=SimpleNamespace(
            equipment_group=SimpleNamespace(name="Название группы")
        ),
    )
    assert resolve_machine_equipment_group_label(machine) == "–"


def test_full_excel_export_has_group_columns_in_requested_order(monkeypatch):
    from openpyxl import load_workbook

    from app.common.services import database_version_filter
    from app.generation.services.station_services import export_station_services as export_service

    machine = SimpleNamespace(
        id=10,
        machine_number="1",
        machine_name="Турбина",
        machine_group="Группа 1",
        id_equipment_group=1055,
        external_code="machine-external-code",
        equipment_group=SimpleNamespace(name="ТЭЦ-130 МВт"),
        machine_station=SimpleNamespace(
            id=20,
            external_code="station-external-code",
            station_type=SimpleNamespace(name="ТЭС"),
        ),
        gen_company=SimpleNamespace(name="Компания"),
        date_exploitation="2020",
        tes_types="ТЭС",
        tes_machine_type=SimpleNamespace(name="Турбоагрегат"),
        note="",
        powers_by_year={2024: {"p_ust": 100}},
        fuel_type_by_year={},
    )
    station = SimpleNamespace(
        id=20,
        name="Электростанция",
        note="",
        machines=[machine],
        powers_by_year={2024: {}},
    )

    monkeypatch.setattr(export_service, "get_current_db_version_id", lambda: 1)
    monkeypatch.setattr(database_version_filter, "get_current_db_version_id", lambda: 1)
    monkeypatch.setattr(export_service, "get_station_type_list_full", lambda: [])
    monkeypatch.setattr(export_service, "get_tes_type_list_full", lambda: [])
    monkeypatch.setattr(
        export_service,
        "get_tes_machine_type_list_full",
        lambda: [SimpleNamespace(id=1, name="Турбоагрегат")],
    )
    monkeypatch.setattr(export_service, "get_fuel_type_list_full", lambda: [])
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
        "stations_grouped": {1: {2: {3: {4: {5: [station]}}}}},
        "station_type_name": {},
        "tes_type_name": {},
        "tes_machine_type_name": {},
        "fuel_type_name": {},
        "fuel_type_display_order": {},
        "energy_unit_name": {},
        "regional_district_name": {},
        "regional_energy_system_name": {},
        "union_energy_system_name": {},
        "energy_system_type_name": {},
        "aggregate_power_by_regional_districts": {"aggregated": {"p_ust": {}}},
    }
    output = export_service.generate_excel_export_with_all_totals(
        data=data,
        rows=[],
        start_year=2024,
        end_year=2024,
        rounding_digits=1,
        show_totals=False,
    )
    worksheet = load_workbook(output, data_only=True, read_only=True).active
    rows = list(worksheet.iter_rows(values_only=True))
    headers = rows[0]
    machine_row = next(row for row in rows[1:] if row[1] == machine.id)

    assert "Группа оборудования" not in headers
    assert headers[headers.index("Тип агрегата ТЭС") + 1] == "Тип группы оборудования"
    assert machine_row[headers.index("Группа агрегата")] == "Группа 1"
    assert machine_row[headers.index("Тип группы оборудования")] == "ТЭЦ-130 МВт"
    assert machine_row[headers.index("station_external_code")] == "station-external-code"
    assert machine_row[headers.index("machine_external_code")] == "machine-external-code"
