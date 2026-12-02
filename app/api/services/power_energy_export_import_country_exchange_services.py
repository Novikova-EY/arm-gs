# -*- coding: utf-8 -*-
"""JSON-набор годового импорта/экспорта электроэнергии по странам."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from app.api.services.exchange_common_services import (
    dataset_envelope,
    load_exchange_years,
    version_filter,
)
from app.energy_balance.services.ee_import_export_page_services import (
    get_ee_import_export_page_data,
)
from app.refdata.models.territories.foreign_border_country_model import ForeignBorderCountry

DATASET_POWER_ENERGY_EXPORT_IMPORT_COUNTRY = "power_energy_export_import_country"

KEY_COUNTRY = "Страна/ЕЭС"
KEY_YEAR = "Год"
KEY_ENERGY_EXPORT = "Энергия (экспорт), млн кВт•ч"
KEY_POWER_EXPORT = "Мощность (экспорт), МВт"
KEY_ENERGY_IMPORT = "Энергия (импорт), млн кВт•ч"
KEY_POWER_IMPORT = "Мощность (импорт), МВт"
KEY_INFO_TYPE = "Тип инф.ИЭ"
KEY_POWER_BALANCE = "Сальдо переток мощности, МВт"
KEY_ENERGY_BALANCE = "Сальдо переток энергии, млн кВт•ч"
KEY_COUNTRY_CODE = "external_code"


def _requested_years(
    version_id: int | None,
    *,
    year: int | None,
    start_year: int | None,
    end_year: int | None,
) -> list[int]:
    available = set(load_exchange_years(version_id))
    if year is not None:
        return [int(year)] if int(year) in available else []
    return sorted(
        item
        for item in available
        if (start_year is None or item >= int(start_year))
        and (end_year is None or item <= int(end_year))
    )


def _number(value: Decimal | None) -> int | float | None:
    if value is None:
        return None
    return int(value) if value == value.to_integral_value() else float(value)


def _information_type(label: Any) -> str | None:
    normalized = str(label or "").casefold()
    if "прогноз" in normalized or "план" in normalized:
        return "прогнозный"
    if "факт" in normalized:
        return "фактический"
    return None


def load_power_energy_export_import_country_dataset(
    *,
    version_id: int | None = None,
    year: int | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> dict[str, Any]:
    """Сформировать набор по тем же годовым значениям, что отображаются на странице."""
    if version_id is None:
        from app.common.services.database_version_filter import get_current_db_version_id

        version_id = get_current_db_version_id()

    years = _requested_years(
        version_id,
        year=year,
        start_year=start_year,
        end_year=end_year,
    )
    page_data = (
        get_ee_import_export_page_data(
            start_year=min(years),
            end_year=max(years),
            rounding_digits=0,
            version_id=version_id,
        )
        if years
        else {"hierarchy": []}
    )

    countries = {
        item.id: item
        for item in ForeignBorderCountry.query.filter(
            version_filter(ForeignBorderCountry, version_id)
        ).all()
    }
    totals: dict[tuple[int, int], dict[str, Decimal]] = defaultdict(
        lambda: {"import": Decimal(0), "export": Decimal(0)}
    )
    for oes in page_data.get("hierarchy") or []:
        for transfer_row in oes.get("rows") or []:
            country_id = transfer_row.get("country_id")
            if country_id not in countries:
                continue
            direction = transfer_row.get("direction")
            if direction not in {"import", "export"}:
                continue
            for item_year, raw_value in (transfer_row.get("periods") or {}).items():
                item_year = int(item_year)
                if item_year not in years or raw_value is None:
                    continue
                value = Decimal(str(raw_value))
                totals[(country_id, item_year)][direction] += abs(value)

    rows = []
    for (country_id, item_year), directions in sorted(
        totals.items(), key=lambda item: (item[0][1], item[0][0])
    ):
        country = countries[country_id]
        imported = directions["import"]
        exported = directions["export"]
        rows.append(
            {
                KEY_COUNTRY: country.name,
                KEY_YEAR: item_year,
                KEY_ENERGY_EXPORT: _number(exported),
                KEY_POWER_EXPORT: None,
                KEY_ENERGY_IMPORT: _number(imported),
                KEY_POWER_IMPORT: None,
                KEY_INFO_TYPE: _information_type(
                    (page_data.get("year_features") or {}).get(item_year)
                ),
                KEY_POWER_BALANCE: None,
                KEY_ENERGY_BALANCE: _number(imported - exported),
                KEY_COUNTRY_CODE: country.ref_uuid,
            }
        )

    return dataset_envelope(
        DATASET_POWER_ENERGY_EXPORT_IMPORT_COUNTRY,
        database_version=version_id,
        rows=rows,
        comment="",
    )
