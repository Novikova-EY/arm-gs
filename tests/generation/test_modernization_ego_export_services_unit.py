from io import BytesIO

from openpyxl import load_workbook

from app.generation.services.modernization_ego_export_services import (
    create_modernization_ego_workbook,
)
from app.generation.services.modernization_ego_services import STATIC_HEADERS


def _page_data():
    columns = []
    for index, label in enumerate(STATIC_HEADERS):
        columns.append({
            "index": index,
            "label": label,
            "is_year": False,
            "year_group": "",
            "year_text": "",
            "is_total": False,
            "period_group": "",
            "period_label": "",
            "is_final_total": False,
            "header_group": "ПГУ" if index in (10, 11, 12, 13) else "",
        })
    for index, year, group in (
        (20, 2025, "текущий (оценка)"),
        (21, 2026, "СиПР"),
        (22, 2027, "Генеральная схема"),
    ):
        columns.append({
            "index": index,
            "label": f"{year} г. ({group})",
            "is_year": True,
            "year_group": group,
            "year_text": f"{year} г.",
            "is_total": False,
            "period_group": "",
            "period_label": "",
            "is_final_total": False,
            "header_group": "",
        })
    for index, label, group, is_final in (
        (23, "Итого 2026–2030", "medium", False),
        (24, "Итого 2031–2036", "long", False),
        (25, "Итого 2031–2042", "long", True),
    ):
        columns.append({
            "index": index,
            "label": label,
            "is_year": False,
            "year_group": "",
            "year_text": "",
            "is_total": True,
            "period_group": group,
            "period_label": label.removeprefix("Итого "),
            "is_final_total": is_final,
            "header_group": "",
        })

    summary_values = tuple(f"sum-{index}" for index in range(12))
    cells = [f"row-{index}" for index in range(len(columns))]
    cells[0] = "С изменением мощности"
    return {
        "filter_columns": columns,
        "year_column_start": 20,
        "year_column_end": 23,
        "rows": [{
            "cells": tuple(cells),
            "summary_rows_after": [{
                "label": "РЭС пример",
                "level": "regional-system",
                "values": summary_values,
            }],
        }],
        "regional_summary": {
            "has_russia_total": True,
            "total": {"values": summary_values},
        },
    }


def test_export_matches_visible_columns_hierarchy_values_and_colors():
    output = create_modernization_ego_workbook(
        _page_data(),
        show_pgu=False,
        show_regions=False,
        show_totals=True,
        period_visibility={"medium": True, "long": False},
    )
    workbook = load_workbook(output, data_only=True)
    worksheet = workbook.active

    assert worksheet.title == "Модернизация ЕГО"
    assert worksheet.max_row == 5
    assert worksheet["A1"].value == "С изм/без изм"
    assert worksheet["A1"].fill.fgColor.rgb.endswith("D1E7DD")
    assert worksheet["B1"].value == "ОЭС"
    assert "ПГУ" not in [cell.value for row in worksheet.iter_rows(min_row=1, max_row=2) for cell in row]
    assert worksheet["A3"].value == "С изм"
    assert worksheet["H3"].value == "row-9"
    assert worksheet["H4"].value == "sum-0"
    assert worksheet["I4"].value == "sum-5"
    assert worksheet["O4"].value == "sum-6"
    assert worksheet["P4"].value == "sum-7"
    assert worksheet["Q4"].value == "sum-9"
    assert worksheet["A4"].value == "РЭС пример"
    assert "A4:G4" in {str(merged) for merged in worksheet.merged_cells.ranges}
    assert worksheet["A4"].fill.fgColor.rgb.endswith("CFF4FC")
    assert worksheet["A5"].value == "Россия, всего"
    assert worksheet["A5"].fill.fgColor.rgb.endswith("F8D7DA")
    assert worksheet.freeze_panes == "A3"


def test_export_can_include_region_pgu_and_long_period_columns():
    output = create_modernization_ego_workbook(
        _page_data(),
        show_pgu=True,
        show_regions=True,
        show_totals=False,
        period_visibility={"medium": True, "long": True},
    )
    worksheet = load_workbook(output, data_only=True).active

    assert worksheet.max_column == len(STATIC_HEADERS) + 3 + 3
    assert worksheet["B1"].value == "ФО"
    assert worksheet["C1"].value == "Субъект РФ"
    assert worksheet["K1"].value == "ПГУ"
    assert worksheet["K2"].value == STATIC_HEADERS[10]
    assert worksheet["V1"].value == "СиПР"
    assert worksheet["V2"].value == "2026 г."
    assert worksheet["W1"].value == "Генеральная схема"
    assert worksheet["W2"].value == "2027 г."
    assert worksheet.max_row == 3


def test_export_returns_a_readable_xlsx_stream():
    output = create_modernization_ego_workbook(
        {**_page_data(), "rows": []},
        show_pgu=False,
        show_regions=False,
        show_totals=False,
        period_visibility={"medium": False, "long": False},
    )

    assert isinstance(output, BytesIO)
    output.seek(0)
    assert output.read(2) == b"PK"
