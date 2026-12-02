from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook

from app.rational_structure.services.technical_characteristic_columns import COLUMNS
from app.rational_structure.services.technical_characteristic_excel_services import read_technical_characteristics


def _workbook_bytes(*, add_formula_cache: bool) -> bytes:
    book = Workbook()
    book.remove(book.active)
    power_label = next(label for attr, label, _ in COLUMNS if attr == "installed_electric_power")
    for sheet_name, code, power in (
        ("Паровые турбины", "steam-1", 60),
        ("Газовые турбины", "gas-1", "=30+12"),
    ):
        sheet = book.create_sheet(sheet_name)
        sheet.append(["Код оборудования", "Год предоставления отчетности", power_label])
        sheet.append([code, 2020, power])

    stream = BytesIO()
    book.save(stream)
    book.close()
    raw = stream.getvalue()
    if not add_formula_cache:
        return raw

    cached_stream = BytesIO()
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    with ZipFile(BytesIO(raw)) as source, ZipFile(cached_stream, "w", ZIP_DEFLATED) as target:
        for item in source.infolist():
            contents = source.read(item.filename)
            if item.filename == "xl/worksheets/sheet2.xml":
                root = ElementTree.fromstring(contents)
                value = root.find(f".//{{{namespace}}}c[@r='C2']/{{{namespace}}}v")
                assert value is not None
                value.text = "42"
                contents = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
            target.writestr(item, contents)
    return cached_stream.getvalue()


def test_reader_accepts_source_turbine_sheet_names_and_cached_formula_values():
    records = read_technical_characteristics(_workbook_bytes(add_formula_cache=True))

    assert [(row["turbine_type"], row["equipment_code"], row["report_year"])
            for row in records] == [("steam", "steam-1", 2020), ("gas", "gas-1", 2020)]
    assert records[1]["installed_electric_power"] == 42


def test_reader_rejects_formula_without_cached_result():
    with pytest.raises(ValueError, match="нет сохраненного результата"):
        read_technical_characteristics(_workbook_bytes(add_formula_cache=False))
