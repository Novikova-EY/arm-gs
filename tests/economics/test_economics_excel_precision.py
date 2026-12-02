from decimal import Decimal
from importlib import import_module
from io import BytesIO
from types import SimpleNamespace
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from openpyxl import Workbook

from app.common.services import economics_fd_data_cache


NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
NUMERIC_LITERAL = "1234567890.123456789012345678"
TEXT_VALUE = "-0,0000000000000000001234"
EXPECTED_VALUES = {2024: Decimal(NUMERIC_LITERAL), 2025: Decimal("0"), 2026: Decimal(TEXT_VALUE.replace(",", "."))}


def _source_bytes(block_layout):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Территория", 2024, 2025, 2026])
    if block_layout:
        sheet.append(["ЦФО"])
    sheet.append(["Промышленность" if block_layout else "ЦФО", 1, 0, TEXT_VALUE])
    source = BytesIO()
    workbook.save(source)

    row_index = 3 if block_layout else 2
    result = BytesIO()
    with ZipFile(source) as original, ZipFile(result, "w") as target:
        for item in original.infolist():
            data = original.read(item)
            if item.filename == "xl/worksheets/sheet1.xml":
                xml = ElementTree.fromstring(data)
                xml.find(f".//x:c[@r='B{row_index}']/x:v", NS).text = NUMERIC_LITERAL
                data = ElementTree.tostring(xml)
            target.writestr(item, data)
    return result.getvalue()


@pytest.mark.parametrize(
    "section,value_field,block_layout",
    [
        ("accum_fixed_capital", "accumulated_fixed_capital_investment_mln_rub", True),
        ("product_output", "accumulated_product_output_mln_rub", True),
        ("accum_monetary_income", "accum_monetary_income_mln_rub", False),
        ("population", "population_thousand_persons", False),
    ],
)
def test_economics_import_and_export_keep_all_xlsx_digits(monkeypatch, section, value_field, block_layout):
    importer = import_module(f"app.economics.services.{section}_import_services")
    exporter = import_module(f"app.economics.services.{section}_export_services")
    import_excel = getattr(importer, f"import_{section}_from_xlsx_bytes")
    export_excel = getattr(exporter, f"build_{section}_excel_stream")

    records = {year: SimpleNamespace(**{value_field: None}) for year in EXPECTED_VALUES}
    monkeypatch.setattr(importer, "all_database_version_ids_for_import", lambda: [1])
    monkeypatch.setattr(importer, "get_current_version", lambda: 1)
    monkeypatch.setattr(importer, "_username", lambda: "test")
    monkeypatch.setattr(importer, "_build_fd_lookup", lambda: {"цфо": 7})
    monkeypatch.setattr(importer, "_get_or_create_fd_row", lambda *args: records[args[-2]])
    monkeypatch.setattr(importer, f"log_{section}_excel_import", lambda *args, **kwargs: None)
    monkeypatch.setattr(economics_fd_data_cache.cache, "delete", lambda key: None)
    if block_layout:
        monkeypatch.setattr(importer, "_build_ved_lookup", lambda version: {"промышленность": 10})
    else:
        monkeypatch.setattr(importer, "_ensure_years_in_versions", lambda *args: 0)

    assert import_excel(_source_bytes(block_layout))["cells_written"] == len(EXPECTED_VALUES)
    values = {year: getattr(record, value_field) for year, record in records.items()}
    assert values == EXPECTED_VALUES

    context = {"display_years": list(values), "rounding_digits": 1}
    if block_layout:
        context["territory_blocks"] = [
            {"abbr": "ЦФО", "label": "Центральный", "rows": [{"ved_name": "Промышленность", "cells": values}]},
        ]
    else:
        context[f"{section}_rows"] = [{"abbr": "ЦФО", "label": "Центральный", "cells": values}]

    result = export_excel(context).getvalue()
    with ZipFile(BytesIO(result)) as archive:
        xml = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        row = 3 if block_layout else 2
        for col, expected in zip("BCD", EXPECTED_VALUES.values()):
            cell = xml.find(f".//x:c[@r='{col}{row}']", NS)
            assert cell.get("t") == "n"
            assert Decimal(cell.findtext("x:v", namespaces=NS)) == expected

    assert import_excel(result)["cells_written"] == 0
