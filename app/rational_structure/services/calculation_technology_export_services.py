from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


HEADER_FILL = PatternFill(fill_type="solid", fgColor="FFD1E7DD")
OPEN_ROW_FILL = PatternFill(fill_type="solid", fgColor="FFE5F3E8")
CLOSED_ROW_FILL = PatternFill(fill_type="solid", fgColor="FFF8E3E3")
GRID_SIDE = Side(style="thin", color="FFDEE2E6")
GRID_BORDER = Border(left=GRID_SIDE, right=GRID_SIDE, top=GRID_SIDE, bottom=GRID_SIDE)
ZONE_END_BORDER = Border(
    left=GRID_SIDE,
    right=GRID_SIDE,
    top=GRID_SIDE,
    bottom=Side(style="medium", color="FF495057"),
)


def _excel_value(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, Decimal)):
        return value
    try:
        number = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return str(value)
    return number if number.is_finite() else str(value)


def _style_header(sheet, row_index):
    for cell in sheet[row_index]:
        cell.fill = HEADER_FILL
        cell.font = Font(bold=True)
        cell.border = GRID_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def export_calculation_technologies_to_excel(context):
    technology_columns = context["technology_columns"]
    headers = ["Название", "№", "№ энергозоны"] + [label for _, label in technology_columns]
    field_positions = {field: index + 4 for index, (field, _) in enumerate(technology_columns)}

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Технологии"
    sheet.freeze_panes = "D3"

    for column_index, title in enumerate(headers, start=1):
        sheet.cell(row=1, column=column_index, value=title)

    grouped_headers = [
        (1, 2, "Тип", ("Название", "№")),
        (3, 3, "№ энерго-зоны", None),
        (field_positions["unit_power"], field_positions["unit_power"], "Ред., МВт", None),
        (field_positions["minimum_power"], field_positions["minimum_power"], "Pmin, о.е.", None),
        (field_positions["capacity_factor_1"], field_positions["capacity_factor_4"], "КИУМ", ("I", "II", "III", "IV")),
        (field_positions["standard_deviation"], field_positions["standard_deviation"], "СКО", None),
        (field_positions["capital_cost"], field_positions["capital_cost"], "Кап. затраты, млн руб./МВт", None),
        (field_positions["modernization_cost"], field_positions["modernization_cost"], "Затраты на мод., млн руб./МВт", None),
        (field_positions["fuel_cost_winter"], field_positions["fuel_cost_summer"], "Топл. затраты, руб./кВт.ч", ("ОЗП", "ВЛП")),
        (field_positions["fixed_cost"], field_positions["fixed_cost"], "Усл. пост. затраты, млн руб./МВт.год", None),
        (field_positions["transmission_cost"], field_positions["transmission_cost"], "Затраты на передачу ЕНЭС, руб./кВт.ч", None),
        (field_positions["outage_probability_winter"], field_positions["outage_probability_summer"], "Вер-ть простоя", ("ОЗП", "ВЛП")),
        (field_positions["co2_per_fuel"], field_positions["co2_per_energy"], "Эмиссия CO2", ("кг/тут", "г/кВт.ч")),
        (
            field_positions["quantity_min"],
            field_positions["quantity_max"],
            f"Количество единиц или МВт на {context['technology_quantity_year']} год",
            ("мин.", "мод.", "макс."),
        ),
    ]
    for start_column, end_column, title, subheaders in grouped_headers:
        sheet.cell(row=1, column=start_column, value=title)
        if end_column > start_column:
            sheet.merge_cells(
                start_row=1,
                start_column=start_column,
                end_row=1,
                end_column=end_column,
            )
        if subheaders:
            for offset, label in enumerate(subheaders):
                sheet.cell(row=2, column=start_column + offset, value=label)
        else:
            sheet.merge_cells(
                start_row=1,
                start_column=start_column,
                end_row=2,
                end_column=start_column,
            )

    for column_index, label in enumerate(("Название", "№"), start=1):
        sheet.cell(row=2, column=column_index, value=label)
    _style_header(sheet, 1)
    _style_header(sheet, 2)

    technology_rows = context["technology_rows"]
    for row_index, row in enumerate(technology_rows, start=3):
        values = row.get("numeric_values", {})
        sheet.cell(row=row_index, column=1, value=row.get("name", ""))
        sheet.cell(row=row_index, column=2, value=row.get("technology_number"))
        sheet.cell(row=row_index, column=3, value=row.get("zone_number"))
        for column_index, (field, _) in enumerate(technology_columns, start=4):
            sheet.cell(
                row=row_index,
                column=column_index,
                value=_excel_value(values.get(field, "")),
            )

        row_fill = CLOSED_ROW_FILL if row.get("is_closed") else OPEN_ROW_FILL
        zone_is_last = (
            row_index == len(technology_rows) + 2
            or technology_rows[row_index - 2].get("energy_zone_id") != row.get("energy_zone_id")
        )
        for cell in sheet[row_index]:
            cell.fill = row_fill
            cell.border = ZONE_END_BORDER if zone_is_last else GRID_BORDER
            cell.alignment = Alignment(
                horizontal="left" if cell.column == 1 else "center",
                vertical="center",
                wrap_text=True,
            )

    sheet.column_dimensions["A"].width = 36
    sheet.column_dimensions["B"].width = 9
    sheet.column_dimensions["C"].width = 14
    for column_index, label in enumerate(headers[3:], start=4):
        sheet.column_dimensions[get_column_letter(column_index)].width = min(22, max(12, len(str(label)) + 2))
    sheet.row_dimensions[1].height = 38
    sheet.row_dimensions[2].height = 26

    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    stream.seek(0)
    return stream
