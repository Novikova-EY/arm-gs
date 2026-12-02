# -*- coding: utf-8 -*-
"""Выгрузка функционалов выбранного расчета рациональной структуры."""
from __future__ import annotations

from typing import Any

from app.extensions import db
from app.rational_structure.models.calculation_model import (
    RationalStructureCalculation,
)

DATASET_RATIONAL_STRUCT_FUNCTIONALS = "rational_struct_functionals"
FUNCTIONAL_NAME_COLUMN = "Имя функционала"
FUNCTIONAL_UNIT_COLUMN = "Единица измерения функционала"
FUNCTIONAL_MAXIMUM_COLUMN = "Максимальное значение функционала"


def load_rational_struct_functionals_dataset(
    *,
    version_id: int,
    year: int | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> dict[str, Any]:
    """Формирует набор по последнему расчету для выбранной версии базы данных."""
    calculation = (
        db.session.query(RationalStructureCalculation)
        .filter_by(database_version_id=int(version_id))
        .order_by(RationalStructureCalculation.id.desc())
        .first()
    )

    if calculation is None:
        return {
            "dataset": DATASET_RATIONAL_STRUCT_FUNCTIONALS,
            "version": "",
            "comment": (
                "Расчет для выбранной версии базы данных не найден. "
                "Выгрузка external_code использует заглушки; поле version "
                "предназначено для номера и даты расчета."
            ),
            "rows": [],
        }

    calculation_date = calculation.calculation_date.strftime("%d.%m.%Y")
    version = f"№{calculation.number} от {calculation_date}"
    rows = [
        {
            FUNCTIONAL_NAME_COLUMN: functional.name,
            FUNCTIONAL_UNIT_COLUMN: functional.unit,
            FUNCTIONAL_MAXIMUM_COLUMN: float(functional.maximum),
            "external_code": f"00000000-0000-0000-0008-{index:012d}",
        }
        for index, functional in enumerate(calculation.functionals, start=1)
    ]

    return {
        "dataset": DATASET_RATIONAL_STRUCT_FUNCTIONALS,
        "version": version,
        "comment": (
            "external_code передан как заглушка, так как в таблице «Функционалы» "
            "нет внешнего кода. Поле version содержит номер и дату расчета."
        ),
        "rows": rows,
    }
