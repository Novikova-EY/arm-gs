# -*- coding: utf-8 -*-
"""Юнит-тесты Excel-выгрузки выходных документов."""

from decimal import Decimal

from openpyxl import load_workbook

from app.api.services.output_documents_excel_export_services import (
    GENERATION_STATIONS_GENERATION_COLUMN,
    build_dataset_excel_bytes,
    load_output_document_payload_for_excel,
)


def test_mock_dataset_excel_uses_live_profile_payload(monkeypatch):
    from app.rational_structure.services import daily_graph_services

    payload = {
        "dataset": "rational_struct_load_graf_import_to_java",
        "rows": [
            {
                "Код энергозоны": 1,
                "Год": "2017–2020",
                "Период": 1,
                "Значение нагрузки, МВт": 0.937,
                "external_code": "zone-ref-uuid",
            }
        ],
    }
    calls = []

    def load_live_dataset(*, database_version=None):
        calls.append(database_version)
        return payload

    monkeypatch.setattr(
        daily_graph_services, "daily_graph_export_dataset", load_live_dataset
    )
    loaded = load_output_document_payload_for_excel(
        "rational_struct_load_graf_import_to_java"
    )
    worksheet = load_workbook(build_dataset_excel_bytes(loaded)).active

    assert calls == [None]
    assert worksheet.title == "rational_struct_load_graf_import_to_java"[:31]
    assert worksheet.cell(row=1, column=1).value == "Код энергозоны"
    assert worksheet.cell(row=2, column=1).value == 1
    assert worksheet.cell(row=2, column=4).value == 0.937
    assert worksheet.cell(row=2, column=5).value == "zone-ref-uuid"


def test_generation_stations_capacity_is_displayed_with_six_decimal_places():
    stream = build_dataset_excel_bytes(
        {
            "dataset": "generation_stations",
            "rows": [{"Установленная мощность, МВт": 16}],
        }
    )

    worksheet = load_workbook(stream).active
    capacity = worksheet.cell(row=2, column=1)

    assert capacity.value == 16
    assert capacity.number_format == "#,##0.000000"


def test_generation_stations_export_preserves_generation_precision():
    stream = build_dataset_excel_bytes(
        {
            "dataset": "generation_stations",
            "rows": [{GENERATION_STATIONS_GENERATION_COLUMN: Decimal("123.456789")}],
        }
    )

    worksheet = load_workbook(stream).active
    generation = worksheet.cell(row=2, column=1)

    assert generation.value == 123.456789
    assert generation.number_format == "General"


    stream = build_dataset_excel_bytes(
        {
            "dataset": "another_dataset",
            "rows": [{"Установленная мощность, МВт": 16}],
        }
    )

    worksheet = load_workbook(stream).active
    capacity = worksheet.cell(row=2, column=1)

    assert capacity.value == 16
    assert capacity.number_format == "General"
