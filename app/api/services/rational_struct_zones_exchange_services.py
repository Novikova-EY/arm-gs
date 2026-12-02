"""Выгрузка таблицы «Энергозоны» выбранного расчета рациональной структуры."""
from __future__ import annotations

from typing import Any

from app.api.services.exchange_common_services import (
    dataset_envelope,
    resolve_database_version,
)
from app.extensions import db
from app.rational_structure.models.calculation_model import (
    RationalStructureCalculation,
)
from app.refdata.models.energy_systems.energy_zone_model import EnergyZone

DATASET_RATIONAL_STRUCT_ZONES = "rational_struct_zones"

KEY_DAMAGE_PRICE = "Ущербы по узлам"
KEY_SLOPE = "Коэффициенты наклона графиков нагрузки"
KEY_ZONE_NAME = "Название зоны для рац.структуры"
KEY_FORWARD_LIMIT = "Вектор МДП (0)"
KEY_REVERSE_LIMIT = "Вектор МДП (1)"
KEY_ZONE_NUMBER = "Номер зоны для рац.структуры"

RATIONAL_STRUCT_ZONES_COMMENT = (
    "Выгружаются значения из таблицы «Энергозоны» выбранного расчета. "
    "external_code передает ref_uuid энергозоны из справочника «Энергозоны». "
    "Поле version содержит номер и дату расчета."
)

RATIONAL_STRUCT_ZONES_MISSING_CALCULATION_COMMENT = (
    "Расчет для выбранной версии базы данных не найден. "
    "external_code передает ref_uuid энергозоны из справочника «Энергозоны». "
    "Поле version предназначено для номера и даты расчета."
)


def load_rational_struct_zones_dataset(
    *,
    version_id: int | None = None,
    year: int | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> dict[str, Any]:
    """Формирует набор по данным таблицы энергозон последнего расчета версии БД."""
    del year, start_year, end_year
    resolved_id, version_number = resolve_database_version(version_id)
    calculation = None
    if resolved_id is not None:
        calculation = (
            db.session.query(RationalStructureCalculation)
            .filter_by(database_version_id=resolved_id)
            .order_by(RationalStructureCalculation.id.desc())
            .first()
        )

    rows = []
    if calculation is not None:
        energy_zones = (
            db.session.query(EnergyZone)
            .filter(EnergyZone.database_version_id == resolved_id)
            .all()
        )
        energy_zones_by_number = {
            str(zone.number).strip(): zone for zone in energy_zones
        }
        for zone in calculation.zones:
            number = str(zone.zone_number).strip()
            energy_zone = energy_zones_by_number.get(number)
            rows.append({
                KEY_DAMAGE_PRICE: float(zone.damage_price),
                KEY_SLOPE: float(zone.slope),
                KEY_ZONE_NAME: f"z{number}",
                KEY_FORWARD_LIMIT: float(zone.forward_limit),
                KEY_REVERSE_LIMIT: float(zone.reverse_limit),
                KEY_ZONE_NUMBER: int(number) if number.isdigit() else number,
                "external_code": (
                    getattr(energy_zone, "ref_uuid", None)
                    if energy_zone is not None else None
                ),
            })

    payload = dataset_envelope(
        DATASET_RATIONAL_STRUCT_ZONES,
        database_version=resolved_id,
        version_number=version_number,
        rows=rows,
        comment=(
            RATIONAL_STRUCT_ZONES_COMMENT
            if calculation is not None
            else RATIONAL_STRUCT_ZONES_MISSING_CALCULATION_COMMENT
        ),
    )
    if calculation is not None:
        payload["version"] = (
            f"№{calculation.number} от {calculation.calculation_date:%d.%m.%Y}"
        )
    else:
        payload["version"] = ""
    return payload
