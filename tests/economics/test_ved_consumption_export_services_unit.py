from decimal import Decimal

from openpyxl import load_workbook

from app.economics.services.ved_consumption_export_services import (
    build_ved_consumption_excel_stream,
)
from app.economics.services.ved_consumption_services import _ved_row


def _context(rounding_digits):
    return {
        "display_years": [2025],
        "rounding_digits": rounding_digits,
        "territory_blocks": [
            {
                "abbr": "РФ",
                "label": "Российская Федерация",
                "rows": [
                    {
                        "ved_name": "Тестовая деятельность",
                        "cells": {2025: Decimal("1234.56789")},
                    }
                ],
            }
        ],
    }


def _exported_value(rounding_digits):
    stream = build_ved_consumption_excel_stream(_context(rounding_digits))
    workbook = load_workbook(stream, data_only=True)
    return workbook.active["B3"]


def test_ved_export_keeps_unrounded_numeric_value_and_uses_no_rounding_format():
    cell = _exported_value(0)

    assert cell.data_type == "n"
    assert cell.value == 1234.56789
    assert cell.number_format == "#,##0.##########"


def test_ved_export_uses_selected_digits_as_excel_number_format():
    cell = _exported_value(2)

    assert cell.data_type == "n"
    assert cell.value == 1234.56789
    assert cell.number_format == "#,##0.00"


def test_ved_export_integer_rounding_option_changes_display_not_stored_value():
    cell = _exported_value(-1)

    assert cell.data_type == "n"
    assert cell.value == 1234.56789
    assert cell.number_format == "#,##0"


def test_ved_export_rows_can_skip_page_only_display_formatting():
    class Ved:
        id = 7
        name = "Тестовая деятельность"

    row = _ved_row(
        Ved(),
        {(7, 2025): Decimal("1234.56789")},
        [2025],
        rounding_digits=0,
        include_display_fields=False,
    )

    assert row["cells"][2025] == Decimal("1234.56789")
    assert "cells_display" not in row
    assert "cell_tooltips" not in row
