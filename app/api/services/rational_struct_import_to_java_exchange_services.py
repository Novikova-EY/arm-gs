"""Исходные параметры из таблицы технологий последнего расчета."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.api.services.exchange_common_services import (
    clip_years,
    dataset_envelope,
    resolve_database_version,
)
from app.common.services.help_services import format_decimal_for_display
from app.extensions import db
from app.rational_structure.models.calculation_model import (
    RationalStructureCalculation,
    RationalStructureCalculationTechnology,
)
from app.rational_structure.services.calculation_parameters_services import (
    _technology_value_display_digits,
)
from app.rational_structure.services.calculation_technology_columns import FUEL_CATEGORIES
from app.refdata.services.year_management_services import (
    get_current_year_info,
    get_general_scheme_end_year,
)

DATASET_RATIONAL_STRUCT_IMPORT_TO_JAVA = "rational_struct_import_to_java"

RATIONAL_STRUCT_IMPORT_COMMENT = (
    "Год - значение, для которого производится расчет рац. структуры, например, 2026. "
    "По умолчанию используется последний год периода Генеральной схемы выбранной версии БД "
    "(например, 2042). Исходное приближенное значение отсутствует в АРМ ГС и передается как null. "
    "external_code указан для энергозоны в справочнике /refdata/energy_zone. "
    "Поле version содержит номер и дату расчета рац. структуры."
)

# Названия и порядок полей соответствуют контракту интеграций.
TECHNOLOGY_EXCHANGE_FIELDS = (
    ("КИУМ по квартально (1)", "capacity_factor_1"),
    ("КИУМ по квартально (2)", "capacity_factor_2"),
    ("КИУМ по квартально (3)", "capacity_factor_3"),
    ("КИУМ по квартально (4)", "capacity_factor_4"),
    ("СКО, о.е.", "standard_deviation"),
    ("Капитальные затраты, млн. руб./МВт", "capital_cost"),
    ("Затраты на модернизацию, млн руб./МВт", "modernization_cost"),
    ("Топл.затраты (ОЗП), руб./кВт.ч", "fuel_cost_winter"),
    ("Топл.затраты (ВЛП), руб./кВт.ч", "fuel_cost_summer"),
    ("Усл.пост.затраты, млн руб./МВт.год", "fixed_cost"),
    ("Затраты на передачу ЕНЭС, руб./кВт.ч", "transmission_cost"),
    ("Вер-ть простоя (ОЗП)", "outage_probability_winter"),
    ("Вер-ть простоя (ВЛП)", "outage_probability_summer"),
    ("Эмиссия СО2", "co2_per_energy"),
    ("Количество единиц или МВт на год конца ПДП. Мин.", "quantity_min"),
    ("Количество единиц или МВт на год конца ПДП. Мод.", "quantity_mod"),
    ("Количество единиц или МВт на год конца ПДП. Макс.", "quantity_max"),
)


def _technology_display_number(field: str, value: Any, numeric_values: dict[str, Any]):
    if value is None:
        return None

    try:
        decimal_value = Decimal(str(value).replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        return value
    digits = _technology_value_display_digits(field, numeric_values)
    if (
        decimal_value == 0
        and field in {
            "transmission_cost",
            "modernization_cost",
            "fuel_cost_winter",
            "fuel_cost_summer",
            "fixed_cost",
        }
    ) or (decimal_value == 1 and field.startswith("capacity_factor_")):
        digits = 0

    formatted = format_decimal_for_display(value, digits=digits)
    normalized = (
        formatted.replace(" ", "")
        .replace("\u00a0", "")
        .replace("\u202f", "")
        .replace(",", ".")
    )
    try:
        display_value = Decimal(normalized)
    except InvalidOperation:
        return value
    if display_value == display_value.to_integral_value():
        return int(display_value)
    return float(display_value)


def build_rational_struct_import_row(
    technology: RationalStructureCalculationTechnology, year: int,
) -> dict[str, Any]:
    fuel = FUEL_CATEGORIES.get(technology.fuel_category, "").lower()
    technology_name = technology.name
    technology_type_name = (
        (technology.technology_type.name or "").strip().casefold()
        if technology.technology_type is not None else ""
    )
    if technology_type_name == "аэс":
        fuel = "атомная"
    elif technology_type_name == "тэс":
        for suffix in (" (газ)", " (уголь)"):
            if technology_name.casefold().endswith(suffix):
                technology_name = technology_name[:-len(suffix)]
                break
    values = technology.numeric_values or {}
    raw_unit_power = values.get("unit_power")
    minimum_power_value = values.get("minimum_power")
    minimum_power = None
    if minimum_power_value is not None and raw_unit_power is not None:
        minimum_power = _technology_display_number(
            "minimum_power", minimum_power_value * raw_unit_power, values,
        )
    unit_power = _technology_display_number("unit_power", raw_unit_power, values)
    zone = technology.energy_zone
    row = {
        "Тип технологии": technology_name,
        "Тип топлива для технологии": fuel,
        "Год": year,
        "Код энергозоны (код, используемый при задании исходных данных)": (
            int(zone.number) if zone.number.isdigit() else zone.number
        ),
        "Ред., МВт": unit_power,
        "Рmin, МВт": minimum_power,
    }
    row.update({
        key: _technology_display_number(field, values.get(field), values)
        for key, field in TECHNOLOGY_EXCHANGE_FIELDS
    })
    row["Исходное приближенное значение"] = None
    row["external_code"] = zone.ref_uuid
    return row


def load_rational_struct_import_to_java_dataset(
    *,
    version_id: int | None = None,
    year: int | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> dict[str, Any]:
    resolved_id, version_number = resolve_database_version(version_id)
    rows = []
    calculation = None
    if resolved_id is not None:
        if year is None:
            info = get_current_year_info(resolved_id)
            year = get_general_scheme_end_year(info["current_year"])
        years = clip_years(
            [year] if year is not None else [],
            start_year=start_year,
            end_year=end_year,
        )
        calculation = db.session.scalar(
            select(RationalStructureCalculation)
            .where(RationalStructureCalculation.database_version_id == resolved_id)
            .order_by(RationalStructureCalculation.number.desc())
            .limit(1)
        )
        if years and calculation is not None:
            statement = select(RationalStructureCalculationTechnology).options(
                joinedload(RationalStructureCalculationTechnology.energy_zone),
                joinedload(RationalStructureCalculationTechnology.technology_type),
            ).where(
                RationalStructureCalculationTechnology.calculation_id == calculation.id,
            ).order_by(RationalStructureCalculationTechnology.source_row,
                       RationalStructureCalculationTechnology.id)
            technologies = db.session.scalars(statement).all()
            rows = [
                build_rational_struct_import_row(technology, calculation_year)
                for technology in technologies
                for calculation_year in years
            ]
    payload = dataset_envelope(
        DATASET_RATIONAL_STRUCT_IMPORT_TO_JAVA,
        database_version=resolved_id,
        version_number=version_number,
        rows=rows,
        comment=RATIONAL_STRUCT_IMPORT_COMMENT,
    )
    if calculation is not None:
        payload["version"] = (
            f"№{calculation.number} от {calculation.calculation_date:%d.%m.%Y}"
        )
    else:
        payload["version"] = ""
        payload["comment"] += " Расчет для выбранной версии БД не найден."
    return payload
