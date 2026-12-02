from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


HEADER_FILL = PatternFill(fill_type="solid", fgColor="FFE9ECEF")
SECTION_FILL = PatternFill(fill_type="solid", fgColor="FFE9ECEF")
AVAILABILITY_FILLS = {
    "open": PatternFill(fill_type="solid", fgColor="FFD9F2DF"),
    "closed": PatternFill(fill_type="solid", fgColor="FFF8DDDD"),
}
GRID_BORDER = Border(
    left=Side(style="thin", color="FFDEE2E6"),
    right=Side(style="thin", color="FFDEE2E6"),
    top=Side(style="thin", color="FFDEE2E6"),
    bottom=Side(style="thin", color="FFDEE2E6"),
)


def _excel_value(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, Decimal)):
        return value
    try:
        number = Decimal(str(value).strip().replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", "."))
    except (InvalidOperation, ValueError):
        return str(value)
    return number if number.is_finite() else str(value)


def _style_row(sheet, row_index, *, fill=None, bold=False, center=False):
    for cell in sheet[row_index]:
        cell.border = GRID_BORDER
        if fill is not None:
            cell.fill = fill
        if bold:
            cell.font = Font(bold=True)
        cell.alignment = Alignment(
            horizontal="center" if center else "left",
            vertical="center",
            wrap_text=True,
        )


def export_lcoe_calculation_parameters_to_excel(parameters):
    columns = parameters["columns"]
    headers = ["Показатель", "Ед. изм."]
    for column in columns:
        label = column["label"] if column.get("category") == "АЭС" else column.get("equipment_label", column["label"])
        details = [column.get("fuel_label"), column.get("availability_label")]
        suffix = ", ".join(value for value in details if value)
        headers.append(f"{label} ({suffix})" if suffix else label)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Параметры LCOE"
    sheet.freeze_panes = "C2"
    sheet.append(headers)
    availability_fills = [
        AVAILABILITY_FILLS.get(column.get("availability"))
        for column in columns
    ]
    _style_row(sheet, 1, fill=HEADER_FILL, bold=True, center=True)
    for column_index, fill in enumerate(availability_fills, start=3):
        if fill is not None:
            sheet.cell(row=1, column=column_index).fill = fill

    for row in parameters["rows"]:
        sheet.append([row.get("indicator", "")])
        row_index = sheet.max_row
        if row.get("type") == "section":
            sheet.merge_cells(start_row=row_index, start_column=1, end_row=row_index, end_column=len(headers))
            _style_row(sheet, row_index, fill=SECTION_FILL, bold=True)
            continue

        sheet.cell(row=row_index, column=2, value=row.get("unit", ""))
        display_values = row.get("display_values", {})
        for column_index, column in enumerate(columns, start=3):
            value = _excel_value(display_values.get(column["key"], ""))
            cell = sheet.cell(row=row_index, column=column_index, value=value)
            if availability_fills[column_index - 3] is not None:
                cell.fill = availability_fills[column_index - 3]
        _style_row(sheet, row_index)

    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{sheet.max_row}"
    sheet.column_dimensions["A"].width = 42
    sheet.column_dimensions["B"].width = 14
    for column_index, label in enumerate(headers[2:], start=3):
        sheet.column_dimensions[get_column_letter(column_index)].width = min(32, max(14, len(str(label)) + 2))
    sheet.row_dimensions[1].height = 36

    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    stream.seek(0)
    return stream
