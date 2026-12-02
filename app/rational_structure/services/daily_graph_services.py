# -*- coding: utf-8 -*-
"""Хранение и подготовка данных суточных графиков."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select

from app.common.services.database_version_filter import get_current_db_version_id
from app.rational_structure.models.daily_graph_value_model import DailyGraphValue
from app.rational_structure.models.daily_graph_zone_model import DailyGraphZone
from app.extensions import db
from app.refdata.models.energy_systems.energy_zone_model import EnergyZone

MONTHS = (
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
)
_FIXTURE_PATH = Path(__file__).resolve().parents[1] / "data" / "daily_graphs.json"
DAILY_GRAPH_EXPORT_YEAR_RANGE = "2017–2020"
DAILY_GRAPH_EXPORT_DATASET = "rational_struct_load_graf_import_to_java"
DAILY_GRAPH_EXPORT_COMMENT = (
    "Выгружаются значения из таблицы «Суточные графики» выбранного расчета. "
    "external_code передает ref_uuid энергозоны из справочника «Энергозоны». "
    "Поле version содержит номер и дату расчета."
)


def _reference_zone_names() -> dict[int, str]:
    """Возвращает подписи энергозон из текущей версии справочника."""
    version_id = get_current_db_version_id()
    query = select(EnergyZone).where(
        EnergyZone.number.in_([str(number) for number in range(1, 14)])
    )
    if version_id is None:
        query = query.where(EnergyZone.database_version_id.is_(None))
    else:
        query = query.where(EnergyZone.database_version_id == version_id)

    names = {}
    for zone in db.session.scalars(query).all():
        raw_number = str(zone.number or "").strip()
        if raw_number.isdecimal():
            names[int(raw_number)] = zone.name

    missing = sorted(set(range(1, 14)) - names.keys())
    if missing:
        raise ValueError(
            "В текущей версии справочника не найдены энергозоны с номерами: "
            + ", ".join(map(str, missing))
        )
    return names


def ensure_daily_graph_data() -> int:
    """Заполняет отсутствующие значения и синхронизирует названия со справочником."""
    fixture = json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))
    zone_names = _reference_zone_names()
    existing_zones = {
        zone.zone_number: zone
        for zone in db.session.scalars(select(DailyGraphZone)).all()
    }
    for number, name in zone_names.items():
        zone = existing_zones.get(number)
        if zone is None:
            db.session.add(DailyGraphZone(zone_number=number, name=name))
        elif zone.name != name:
            zone.name = name
    db.session.flush()

    existing_keys = set(
        db.session.execute(
            select(
                DailyGraphValue.zone_number,
                DailyGraphValue.month_number,
                DailyGraphValue.hour_number,
            )
        ).all()
    )
    missing = []
    for month_number, month_rows in enumerate(fixture["values"], start=1):
        for zone_number, hour_values in enumerate(month_rows, start=1):
            for hour_number, raw_value in enumerate(hour_values, start=1):
                key = (zone_number, month_number, hour_number)
                if key not in existing_keys:
                    missing.append({
                        "zone_number": zone_number,
                        "month_number": month_number,
                        "hour_number": hour_number,
                        "value": Decimal(str(raw_value)),
                    })
    if missing:
        db.session.bulk_insert_mappings(DailyGraphValue, missing)
    return len(missing)


def daily_graphs_page_data() -> list[dict]:
    zone_names = _reference_zone_names()
    zones = db.session.scalars(
        select(DailyGraphZone).order_by(DailyGraphZone.zone_number)
    ).all()
    values = db.session.scalars(
        select(DailyGraphValue).order_by(
            DailyGraphValue.month_number,
            DailyGraphValue.zone_number,
            DailyGraphValue.hour_number,
        )
    ).all()
    zone_numbers = [zone.zone_number for zone in zones]
    zones_by_month = {
        month_number: {zone_number: [""] * 24 for zone_number in zone_numbers}
        for month_number in range(1, len(MONTHS) + 1)
    }
    for item in values:
        zones_by_month[item.month_number][item.zone_number][item.hour_number - 1] = (
            format(item.value, "f").rstrip("0").rstrip(".")
        )

    return [
        {
            "number": month_number,
            "name": month,
            "zones": [
                {
                    "number": zone.zone_number,
                    "name": zone_names[zone.zone_number],
                    "values": zones_by_month[month_number][zone.zone_number],
                }
                for zone in zones
            ],
        }
        for month_number, month in enumerate(MONTHS, start=1)
    ]


def daily_graph_export_dataset(database_version: int | None = None) -> dict:
    """Формирует выгрузку усредненных профилей с диапазоном лет-заглушек."""
    from app.api.services.rational_struct_zones_exchange_services import (
        load_rational_struct_zones_dataset,
    )

    version_id = database_version or get_current_db_version_id()
    zones_payload = load_rational_struct_zones_dataset(version_id=version_id)
    external_codes = {
        int(row["Номер зоны для рац.структуры"]): row["external_code"]
        for row in zones_payload["rows"]
        if str(row.get("Номер зоны для рац.структуры", "")).isdigit()
    }
    values = db.session.scalars(
        select(DailyGraphValue).order_by(
            DailyGraphValue.zone_number,
            DailyGraphValue.month_number,
            DailyGraphValue.hour_number,
        )
    ).all()
    rows = []
    for item in values:
        period = (item.month_number - 1) * 24 + item.hour_number
        value = Decimal(str(item.value))
        json_value = (
            int(value)
            if value == value.to_integral_value()
            else float(value)
        )
        rows.append(
            {
                "Код энергозоны": item.zone_number,
                "Год": DAILY_GRAPH_EXPORT_YEAR_RANGE,
                "Период": period,
                "Значение нагрузки, МВт": json_value,
                "external_code": external_codes.get(item.zone_number),
            }
        )
    return {
        "dataset": DAILY_GRAPH_EXPORT_DATASET,
        "version": zones_payload["version"],
        "comment": DAILY_GRAPH_EXPORT_COMMENT,
        "rows": rows,
    }


def save_daily_graph_value(
    zone_number: int, month_number: int, hour_number: int, raw_value: object
) -> Decimal:
    """Проверяет и сохраняет одну ячейку таблицы."""
    if not 1 <= zone_number <= 13:
        raise ValueError("Номер энергозоны должен быть от 1 до 13.")
    if not 1 <= month_number <= 12:
        raise ValueError("Номер месяца должен быть от 1 до 12.")
    if not 1 <= hour_number <= 24:
        raise ValueError("Час должен быть от 1 до 24.")
    try:
        value = Decimal(str(raw_value).strip().replace(",", "."))
    except (InvalidOperation, ValueError, AttributeError):
        raise ValueError("Введите числовое значение.") from None
    if not value.is_finite() or value < 0:
        raise ValueError("Значение должно быть неотрицательным конечным числом.")

    item = db.session.scalar(
        select(DailyGraphValue).where(
            DailyGraphValue.zone_number == zone_number,
            DailyGraphValue.month_number == month_number,
            DailyGraphValue.hour_number == hour_number,
        )
    )
    if item is None:
        raise ValueError("Для выбранных энергозоны, месяца и часа запись не найдена.")
    item.value = value
    db.session.commit()
    return value
