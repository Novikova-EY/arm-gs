# -*- coding: utf-8 -*-
"""JSON dataset for planned generation machine capacity changes."""
from __future__ import annotations

from typing import Any, Iterable

from flask import g

from app.api.services.exchange_common_services import (
    dataset_envelope,
    exchange_years_bounds,
    resolve_database_version,
)
from app.common.services.get_services.years.years_get_services import (
    get_year_feature_dict,
)

DATASET_GENERATION_MACHINES_CHANGES = "generation_machines_changes"

EVENT_POWER_FIELDS = {
    "commission": "Ввод мощности, МВт",
    "decommission": "Вывод из эксплуатации, МВт",
    "before_modernization": "До модернизации, МВт",
    "after_modernization": "После модернизации, МВт",
    "change_power": "Изменение мощности, МВт",
}

POWER_FIELDS = tuple(EVENT_POWER_FIELDS.values())


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _last_fact_year(year_features: dict[Any, Any]) -> int | None:
    fact_years = []
    for year, feature in (year_features or {}).items():
        if not str(feature or "").strip().lower().startswith("факт"):
            continue
        try:
            fact_years.append(int(year))
        except (TypeError, ValueError):
            continue
    return max(fact_years) if fact_years else None


def _machine_group_name(machine: Any, station: Any) -> str:
    machine_group = _text(getattr(machine, "machine_group", None))
    if machine_group:
        return machine_group
    station_group = getattr(station, "group", None)
    return _text(getattr(station_group, "name", None))


def _machine_type_name(machine: Any) -> str:
    for relationship in ("tes_machine_type", "machine_type"):
        machine_type = getattr(machine, relationship, None)
        name = _text(getattr(machine_type, "name", None))
        if name:
            return name
    return ""


def build_generation_machines_changes_rows(
    stations: Iterable[Any],
    *,
    last_fact_year: int | None,
) -> list[dict[str, Any]]:
    """Flatten planned change events from the station changes page data."""
    rows: list[dict[str, Any]] = []
    for station in stations or []:
        for machine in getattr(station, "machines", None) or []:
            machine_name = (
                _text(getattr(machine, "display_name", None))
                or _text(getattr(machine, "machine_name", None))
            )
            machine_number = _text(getattr(machine, "machine_number", None))
            for event_row in getattr(machine, "powers_by_year", None) or []:
                if not isinstance(event_row, dict):
                    continue
                field = EVENT_POWER_FIELDS.get(event_row.get("event"))
                if field is None:
                    continue
                try:
                    year = int(event_row.get("year"))
                    value = float(event_row.get("p_ust") or 0)
                except (TypeError, ValueError):
                    continue

                row: dict[str, Any] = {
                    "Наименование электростанции (изм.)": _text(
                        getattr(station, "name", None)
                    ),
                    "Станционный номер (изм.)": machine_number,
                    "external_code": _text(
                        getattr(machine, "external_code", None)
                    ),
                    "station_external_code": _text(
                        getattr(station, "external_code", None)
                    ),
                    "Наименование группы генерирующих объектов": (
                        _machine_group_name(machine, station)
                    ),
                    "Генерирующий объект оптового/розничного рынка": (
                        _text(event_row.get("display_machine_name"))
                        or machine_name
                    ),
                    "Тип генерирующего объекта": _machine_type_name(machine),
                    "Последний отчетный год (факт)": last_fact_year,
                    "Год": year,
                }
                row.update({power_field: 0.0 for power_field in POWER_FIELDS})
                row[field] = value
                rows.append(row)
    return rows


def _load_station_changes_data(**kwargs):
    from app.generation.services.station_changes_services.station_changes_services import (
        get_station_changes_list_data,
    )

    return get_station_changes_list_data(**kwargs)


def load_generation_machines_changes_dataset(
    *,
    version_id: int | None = None,
    year: int | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> dict[str, Any]:
    """Load plan-mode machine changes from the same data pipeline as the UI page."""
    resolved_id, version_number = resolve_database_version(version_id)
    if resolved_id is None:
        return dataset_envelope(
            DATASET_GENERATION_MACHINES_CHANGES,
            database_version=None,
            version_number="",
            comment="",
            rows=[],
        )

    default_bounds = exchange_years_bounds(resolved_id)
    if default_bounds is None:
        start_default = end_default = None
    else:
        start_default, end_default = default_bounds

    if year is not None:
        selected_start = selected_end = int(year)
    else:
        selected_start = (
            int(start_year) if start_year is not None else start_default
        )
        selected_end = int(end_year) if end_year is not None else end_default

    missing = object()
    previous_version = getattr(g, "current_db_version", missing)
    g.current_db_version = resolved_id
    try:
        year_features = get_year_feature_dict() or {}
        source_data = _load_station_changes_data(
            filters={"changes_mode": "plan"},
            per_page="all",
            page=1,
            rounding_digits=1,
            start_year=selected_start,
            end_year=selected_end,
            show_all=True,
        )
        station_rows = (source_data.get("stations") or {}).get("stations") or []
        rows = build_generation_machines_changes_rows(
            station_rows,
            last_fact_year=_last_fact_year(year_features),
        )
    finally:
        if previous_version is missing:
            try:
                del g.current_db_version
            except AttributeError:
                pass
        else:
            g.current_db_version = previous_version

    return dataset_envelope(
        DATASET_GENERATION_MACHINES_CHANGES,
        database_version=resolved_id,
        version_number=version_number,
        comment="",
        rows=rows,
    )
