"""XLSX export for the transposed tesfuel_info preview table."""

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def build_tesfuel_info_excel(
    table_years: list[int],
    table_rows: list[dict[str, Any]],
    year_features: dict[int, str] | None = None,
) -> BytesIO:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Потребность ТЭС в топливе"
    sheet.freeze_panes = "B2"
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = "1:1"

    year_features = year_features or {}
    year_headers = [
        f"{year}\n{year_features[year]}" if year_features.get(year) else year
        for year in table_years
    ]
    sheet.append(["Показатель", *year_headers])
    for row in table_rows:
        sheet.append([row["label"], *row["values"]])

    header_fill = PatternFill("solid", fgColor="D1E7DD")
    total_fill = PatternFill("solid", fgColor="E2E6EA")
    thin_gray = Side(style="thin", color="D6D8DB")
    border = Border(bottom=thin_gray)

    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border

    for row_index, row_data in enumerate(table_rows, start=2):
        for cell in sheet[row_index]:
            cell.alignment = Alignment(
                horizontal="left" if cell.column == 1 else "center",
                vertical="center",
                wrap_text=cell.column == 1,
            )
            cell.border = border
            if row_data["is_total"]:
                cell.fill = total_fill
                cell.font = Font(bold=True)

    sheet.column_dimensions["A"].width = 62
    for column_index in range(2, len(table_years) + 2):
        sheet.column_dimensions[get_column_letter(column_index)].width = 14
    sheet.row_dimensions[1].height = 24
    sheet.auto_filter.ref = sheet.dimensions

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
