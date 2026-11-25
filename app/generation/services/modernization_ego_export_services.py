from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.generation.services.modernization_ego_services import (
    STATIC_COLUMN_WIDTH_WEIGHTS,
    STATIC_HEADERS,
)

_HEADER_FILL = PatternFill(fill_type="solid", fgColor="D1E7DD")
_SUMMARY_FILLS = {
    "region": PatternFill(fill_type="solid", fgColor="E2E3E5"),
    "regional-system": PatternFill(fill_type="solid", fgColor="CFF4FC"),
    "union": PatternFill(fill_type="solid", fgColor="CFE2FF"),
    "type": PatternFill(fill_type="solid", fgColor="F8F9FA"),
    "russia": PatternFill(fill_type="solid", fgColor="F8D7DA"),
}
_ZEBRA_FILL = PatternFill(fill_type="solid", fgColor="F2F2F2")
_WHITE_FILL = PatternFill(fill_type="solid", fgColor="FFFFFF")


def _visible_columns(
    filter_columns: list[dict[str, Any]],
    *,
    show_pgu: bool,
    show_regions: bool,
    period_visibility: dict[str, bool],
) -> list[dict[str, Any]]:
    visible = []
    for item in filter_columns:
        index = item["index"]
        if not show_regions and index in (1, 2):
            continue
        if not show_pgu and item.get("header_group") == "ПГУ":
            continue
        if item.get("is_year"):
            group = item.get("year_group")
            if group == "СиПР" and not period_visibility.get("medium", True):
                continue
            if group == "Генеральная схема" and not period_visibility.get("long", False):
                continue
        if item.get("is_total"):
            group = item.get("period_group")
            if group == "medium" and not period_visibility.get("medium", True):
                continue
            if group == "long" and (
                not period_visibility.get("long", False)
                or (item.get("is_final_total") and not period_visibility.get("medium", True))
            ):
                continue
        visible.append(item)
    return visible


def _write_headers(ws, columns: list[dict[str, Any]]) -> None:
    for column_number in range(1, len(columns) + 1):
        for row_number in (1, 2):
            cell = ws.cell(row=row_number, column=column_number)
            cell.fill = _HEADER_FILL
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    position = 0
    while position < len(columns):
        item = columns[position]
        start_column = position + 1
        header_group = item.get("header_group")
        year_group = item.get("year_group") if item.get("is_year") else ""
        is_grouped_year = year_group in ("СиПР", "Генеральная схема")

        if header_group == "ПГУ" or is_grouped_year:
            group_name = header_group or year_group
            end_position = position
            while end_position + 1 < len(columns):
                candidate = columns[end_position + 1]
                candidate_group = (
                    candidate.get("header_group")
                    if header_group == "ПГУ"
                    else candidate.get("year_group") if candidate.get("is_year") else ""
                )
                if candidate_group != group_name:
                    break
                end_position += 1
            end_column = end_position + 1
            ws.cell(row=1, column=start_column, value=group_name)
            if end_column > start_column:
                ws.merge_cells(start_row=1, start_column=start_column, end_row=1, end_column=end_column)
            for index in range(position, end_position + 1):
                column = columns[index]
                ws.cell(
                    row=2,
                    column=index + 1,
                    value=column["label"] if header_group == "ПГУ" else column["year_text"],
                )
            position = end_position + 1
            continue

        if item.get("is_total"):
            label = f"Итого\n{item.get('period_label') or item['label']}"
        else:
            label = item["label"]
        ws.cell(row=1, column=start_column, value=label)
        ws.merge_cells(start_row=1, start_column=start_column, end_row=2, end_column=start_column)
        position += 1


def _equipment_display_value(value: Any, column_index: int) -> Any:
    if column_index == 0:
        return {
            "С изменением мощности": "С изм",
            "Без изменения мощности": "Без изм",
        }.get(value, value)
    return value


def _summary_value(
    values: tuple[str, ...] | list[str],
    column_index: int,
    year_column_start: int,
    year_column_end: int,
) -> str:
    if 9 <= column_index < 15:
        value_index = column_index - 9
    elif year_column_start <= column_index < year_column_end:
        value_index = 6 + column_index - year_column_start
    elif column_index >= year_column_end:
        value_index = 6 + year_column_end - year_column_start + column_index - year_column_end
    else:
        return ""
    return values[value_index] if value_index < len(values) else ""


def _write_summary_row(
    ws,
    row_number: int,
    summary: dict[str, Any],
    columns: list[dict[str, Any]],
    *,
    year_column_start: int,
    year_column_end: int,
) -> None:
    fill = _SUMMARY_FILLS.get(summary.get("level", "region"), _SUMMARY_FILLS["region"])
    values = [""] * len(columns)
    values[0] = summary.get("label", "")
    for position, item in enumerate(columns):
        if position:
            values[position] = _summary_value(
                summary.get("values", ()),
                item["index"],
                year_column_start,
                year_column_end,
            )

    for column_number, value in enumerate(values, start=1):
        cell = ws.cell(row=row_number, column=column_number, value=value)
        cell.fill = fill
        cell.font = Font(bold=True)
        cell.alignment = Alignment(
            horizontal="left" if column_number == 1 else "center",
            vertical="center",
            wrap_text=True,
        )
    label_end = min(7, len(columns))
    if label_end > 1:
        ws.merge_cells(start_row=row_number, start_column=1, end_row=row_number, end_column=label_end)


def create_modernization_ego_workbook(
    page_data: dict[str, Any],
    *,
    show_pgu: bool,
    show_regions: bool,
    show_totals: bool,
    period_visibility: dict[str, bool],
) -> BytesIO:
    columns = _visible_columns(
        page_data["filter_columns"],
        show_pgu=show_pgu,
        show_regions=show_regions,
        period_visibility=period_visibility,
    )
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Модернизация ЕГО"
    worksheet.sheet_view.showGridLines = False
    worksheet.freeze_panes = "A3"
    worksheet.sheet_properties.pageSetUpPr.fitToPage = True
    worksheet.page_setup.fitToWidth = 1
    worksheet.page_setup.fitToHeight = 0
    worksheet.page_setup.orientation = "landscape"
    worksheet.print_title_rows = "1:2"

    _write_headers(worksheet, columns)
    worksheet.row_dimensions[1].height = 30
    worksheet.row_dimensions[2].height = 36

    row_number = 3
    equipment_row_number = 0
    for row in page_data["rows"]:
        equipment_row_number += 1
        fill = _ZEBRA_FILL if equipment_row_number % 2 == 0 else _WHITE_FILL
        for column_number, item in enumerate(columns, start=1):
            value = _equipment_display_value(row["cells"][item["index"]], item["index"])
            cell = worksheet.cell(row=row_number, column=column_number, value=value)
            cell.fill = fill
            cell.alignment = Alignment(
                horizontal="center" if item["index"] == 0 or item["index"] >= 9 else "left",
                vertical="center",
                wrap_text=True,
            )
        row_number += 1

        if show_totals:
            for summary in row.get("summary_rows_after", ()):
                _write_summary_row(
                    worksheet,
                    row_number,
                    summary,
                    columns,
                    year_column_start=page_data["year_column_start"],
                    year_column_end=page_data["year_column_end"],
                )
                row_number += 1

    summary = page_data["regional_summary"]
    if show_totals and summary.get("has_russia_total"):
        _write_summary_row(
            worksheet,
            row_number,
            {**summary["total"], "label": "Россия, всего", "level": "russia"},
            columns,
            year_column_start=page_data["year_column_start"],
            year_column_end=page_data["year_column_end"],
        )
    elif not page_data["rows"]:
        cell = worksheet.cell(row=row_number, column=1, value="По заданным условиям строки не найдены")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        if len(columns) > 1:
            worksheet.merge_cells(start_row=row_number, start_column=1, end_row=row_number, end_column=len(columns))

    for column_number, item in enumerate(columns, start=1):
        if item["index"] < len(STATIC_HEADERS):
            width = STATIC_COLUMN_WIDTH_WEIGHTS[item["index"]] * 8
        elif item.get("is_year"):
            width = 12
        else:
            width = 16
        worksheet.column_dimensions[get_column_letter(column_number)].width = max(10, min(32, width))

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
