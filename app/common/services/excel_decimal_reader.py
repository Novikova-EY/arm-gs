"""Read the original decimal values stored in an Excel workbook."""

from decimal import Decimal
from io import BytesIO
from posixpath import dirname, join, normpath
from xml.etree import ElementTree
from zipfile import ZipFile

from openpyxl import load_workbook


def load_excel_decimal_workbook(raw: bytes):
    workbook = load_workbook(BytesIO(raw), data_only=True)
    restore_excel_decimal_cells(workbook, raw)
    return workbook


def restore_excel_decimal_cells(wb, raw: bytes) -> None:
    """openpyxl читает дроби через float; восстанавливаем точные числа из XML книги."""
    main_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    with ZipFile(BytesIO(raw)) as archive:
        workbook_path = "xl/workbook.xml"
        workbook = ElementTree.fromstring(archive.read(workbook_path))
        relationships = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in relationships.findall(f"{{{package_ns}}}Relationship")
        }
        worksheets = {ws.title: ws for ws in wb.worksheets}
        for sheet in workbook.findall(f"{{{main_ns}}}sheets/{{{main_ns}}}sheet"):
            ws = worksheets.get(sheet.attrib["name"])
            if ws is None:
                continue
            target = targets[sheet.attrib[f"{{{rel_ns}}}id"]]
            path = target.lstrip("/") if target.startswith("/") else normpath(
                join(dirname(workbook_path), target)
            )
            with archive.open(path) as source:
                for _event, cell_xml in ElementTree.iterparse(source, events=("end",)):
                    if cell_xml.tag != f"{{{main_ns}}}c":
                        continue
                    value = cell_xml.findtext(f"{{{main_ns}}}v")
                    if cell_xml.get("t", "n") == "n" and value:
                        cell = ws[cell_xml.attrib["r"]]
                        # Даты и время openpyxl уже преобразовал по формату ячейки.
                        if cell.data_type == "n":
                            cell.value = Decimal(value)
                    cell_xml.clear()
