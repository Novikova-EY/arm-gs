"""Выгрузка ненулевых ячеек матрицы МСК последнего расчета."""
from __future__ import annotations

import re
from typing import Any

from app.extensions import db
from app.rational_structure.models.calculation_model import RationalStructureCalculation

DATASET_RATIONAL_STRUCT_K0 = "rational_struct_k0"

RATIONAL_STRUCT_K0_COMMENT = (
    "Выгружаются ячейки со значением 1 из таблицы «Матрица МСК» последнего расчета. "
    "external_code передан как заглушка, так как внешнего кода для строк матрицы нет. "
    "Поле version содержит номер и дату расчета."
)

RATIONAL_STRUCT_K0_MISSING_CALCULATION_COMMENT = (
    "Расчет для выбранной версии базы данных не найден. "
    "external_code предназначен для заглушки, так как внешнего кода для строк матрицы нет. "
    "Поле version предназначено для номера и даты расчета."
)


def _zone_name(value: Any) -> str:
    """Приводит номер зоны к форме zN, используемой контрактом k0."""
    number = str(value or "").strip()
    if number.casefold().startswith("z"):
        return "z" + number[1:].strip()
    return f"z{number}"


def _section_start_zone(section_name: Any) -> str:
    """Берет зону начала из названия строки матрицы."""
    name = str(section_name or "").strip().replace("--", "→")
    start = name.split("→", 1)[0].strip()
    if re.fullmatch(r"\d+", start):
        return _zone_name(start)
    match = re.search(r"(?i)z\s*\d+", start)
    if match:
        return re.sub(r"\s+", "", match.group(0)).lower()
    return start


def load_rational_struct_k0_dataset(
    *,
    version_id: int,
    year: int | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> dict[str, Any]:
    """Формирует набор коэффициентов k0 по единичным ячейкам матрицы МСК."""
    del year, start_year, end_year
    calculation = (
        db.session.query(RationalStructureCalculation)
        .filter_by(database_version_id=int(version_id))
        .order_by(RationalStructureCalculation.id.desc())
        .first()
    )
    if calculation is None:
        return {
            "dataset": DATASET_RATIONAL_STRUCT_K0,
            "version": "",
            "comment": RATIONAL_STRUCT_K0_MISSING_CALCULATION_COMMENT,
            "rows": [],
        }

    rows = []
    for section in calculation.transfer_sections:
        start_zone = _section_start_zone(section.name)
        for cell in section.cells:
            if int(cell.membership) != 1 or cell.energy_zone is None:
                continue
            index = len(rows) + 1
            rows.append({
                "gs_k0_koef": 1.0,
                "Имя зоны начала (k0)": start_zone,
                "Имя зоны конца (k0)": _zone_name(cell.energy_zone.number),
                "external_code": f"00000000-0000-0000-0010-{index:012d}",
            })

    return {
        "dataset": DATASET_RATIONAL_STRUCT_K0,
        "version": f"№{calculation.number} от {calculation.calculation_date:%d.%m.%Y}",
        "comment": RATIONAL_STRUCT_K0_COMMENT,
        "rows": rows,
    }
