# -*- coding: utf-8 -*-
"""Экспорт таблицы численности населения в Excel."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from .excel_decimal_cells import write_economics_excel_value


def build_population_excel_stream(context: dict[str, Any]) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Численность населения"

    years: list[int] = context.get("display_years") or []
    rd = int(context.get("rounding_digits", 1))
    yf = context.get("year_features") or {}

    def year_header_cell(y: int) -> str:
        cap = yf.get(y)
        s = str(cap).strip() if cap is not None else ""
        if s:
            return f"{y}\n{s}"
        return str(y)

    ws.cell(row=1, column=1, value="Федеральный округ, тыс. чел.").font = (
        Font(bold=True)
    )
    for col_idx, year in enumerate(years, start=2):
        cell = ws.cell(row=1, column=col_idx, value=year_header_cell(year))
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    row_idx = 2
    for pop_row in context.get("population_rows") or []:
        label = f"{pop_row.get('abbr', '')} – {pop_row.get('label', '')}"
        ws.cell(row=row_idx, column=1, value=label)
        cells = pop_row.get("cells") or {}
        for col_idx, year in enumerate(years, start=2):
            val = cells.get(year)
            if val is not None:
                write_economics_excel_value(ws.cell(row=row_idx, column=col_idx), val, rd)
        row_idx += 1

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
