# -*- coding: utf-8 -*-
"""Экспорт таблицы потребления по ВЭД в Excel."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from app.common.services.excel_numeric_cell import (
    excel_number_format,
    excel_numeric_cell_value,
)


def build_ved_consumption_excel_stream(context: dict[str, Any]) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Потребление по ВЭД"

    years: list[int] = context.get("display_years") or []
    rd = int(context.get("rounding_digits", 1))
    yf = context.get("year_features") or {}

    def year_header_cell(y: int) -> str:
        cap = yf.get(y)
        s = str(cap).strip() if cap is not None else ""
        if s:
            return f"{y}\n{s}"
        return str(y)

    ws.cell(row=1, column=1, value="Территория / ВЭД, млн кВтч").font = Font(bold=True)
    for col_idx, year in enumerate(years, start=2):
        cell = ws.cell(row=1, column=col_idx, value=year_header_cell(year))
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    row_idx = 2
    for block in context.get("territory_blocks") or []:
        title = f"{block.get('abbr', '')} – {block.get('label', '')}"
        ws.cell(row=row_idx, column=1, value=title).font = Font(bold=True)
        row_idx += 1
        for ved_row in block.get("rows") or []:
            ws.cell(row=row_idx, column=1, value=ved_row.get("ved_name") or "")
            cells = ved_row.get("cells") or {}
            for col_idx, year in enumerate(years, start=2):
                val = cells.get(year)
                if val is not None:
                    cell_value, is_numeric = excel_numeric_cell_value(val)
                    cell = ws.cell(row=row_idx, column=col_idx, value=cell_value)
                    if is_numeric:
                        cell.number_format = excel_number_format(rd)
            row_idx += 1

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
