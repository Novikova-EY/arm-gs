from __future__ import annotations

import re
from decimal import Decimal
from math import ceil
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy.orm import joinedload, selectinload

from app.common.services.database_version_filter import filter_by_explicit_db_version, get_current_db_version_id
from app.common.services.get_services.years.years_get_services import get_year_feature_dict_for_version
from app.common.services.help_services import format_decimal_trim_for_display
from app.extensions import db
from app.generation.models.machine.machine_fuel_model import MachineFuel
from app.generation.models.machine.machine_model import Machine
from app.generation.models.machine.machine_tes_type_model import MachineTesType
from app.generation.models.pgu_machine.pgu_machine_model import PGUMachine
from app.generation.models.station.station_model import Station
from app.refdata.models.energy_systems.regional_energy_system_model import RegionalEnergySystem
from app.refdata.models.fuels.fuel_model import Fuel
from app.refdata.models.territories.regional_district_model import RegionalDistrict
from app.refdata.services.year_management_services import get_current_year_info, get_general_scheme_end_year


WORKBOOK_PATH = Path(__file__).resolve().parents[1] / "data" / "modernization_ego_source.xlsx"
ALLOWED_PAGE_SIZES = (10, 25, 50, 100, "all")
NO_MATCH_FILTER_VALUE = "__modernization_ego_no_match__"
STATIC_HEADERS = (
    "С изм/без изм",
    "ФО",
    "Субъект РФ",
    "ОЭС",
    "Региональная энергосистема",
    "Наименование электростанции",
    "Номер",
    "Наименование агрегата до модернизации",
    "Наименование агрегата после модернизации",
    "Руст, МВт",
    "ГТ, шт",
    "ГТ, МВт",
    "ПСУ, МВт",
    "Всего",
    "ΔР, МВт",
    "Ожидаемый год модернизации",
    "Тип ТЭС/ГЭС",
    "Тип агрегата ТЭС",
    "Тип топлива",
    "Топливо по СО ЕЭС",
)
PGU_CAPACITY_HEADERS = frozenset(STATIC_HEADERS[10:14])
STATIC_COLUMN_WIDTH_WEIGHTS = (
    1.2, 1.6, 2.7, 1.7, 3.0, 3.0, 1.0, 2.4, 2.4, 1.0,
    1.0, 1.0, 1.0, 1.0, 1.0, 1.5, 1.3, 1.5, 1.3, 1.5,
)


def _current_version_rows(rows: Iterable[Any], version_id: int | None) -> list[Any]:
    return [row for row in rows if getattr(row, "database_version_id", None) == version_id]


def _format_number(value: Any) -> str:
    if value is None:
        return ""
    return format_decimal_trim_for_display(value, digits=0)


def _display_name_parts(
    component: Any,
    *,
    year_features: dict[int, str],
    current_year: int | None,
    version_id: int | None,
    names_relationship: str = "machine_names",
) -> tuple[str, str]:
    names = {
        name.year_number: str(name.name).strip()
        for name in _current_version_rows(getattr(component, names_relationship, ()), version_id)
        if name.year_number is not None and name.name and str(name.name).strip()
    }

    base_name = names.get(current_year) if current_year is not None else None
    if not base_name and current_year is not None:
        previous_actual_years = [
            year
            for year in names
            if year <= current_year and "план" not in str(year_features.get(year, "")).casefold()
        ]
        if previous_actual_years:
            base_name = names[max(previous_actual_years)]
    if not base_name:
        fallback_name = str(getattr(component, "machine_name", "") or "").strip()
        base_name = fallback_name

    planned_name = ""
    if base_name:
        for year in sorted(names):
            if current_year is not None and year <= current_year:
                continue
            if "план" not in str(year_features.get(year, "")).casefold():
                continue
            candidate = names[year]
            if candidate.casefold() != base_name.casefold():
                planned_name = candidate
                break

    return base_name or "", planned_name or "–"


def _planning_layout(
    *,
    current_year: int | None,
    sipr_start: int | None,
    sipr_end: int | None,
    scheme_end: int | None,
) -> dict[str, Any]:
    if current_year is not None and current_year > 0:
        first_year = current_year
    else:
        first_year = sipr_start

    last_year = max(
        (year for year in (scheme_end, sipr_end, current_year) if year is not None and year > 0),
        default=0,
    )
    if not first_year or not last_year or first_year > last_year:
        return {"years": (), "year_labels": {}, "periods": ()}

    years = tuple(range(first_year, last_year + 1))
    year_labels: dict[int, str] = {}
    for year in years:
        if year == current_year:
            year_labels[year] = "текущий (оценка)"
        elif sipr_start is not None and sipr_end is not None and sipr_start <= year <= sipr_end:
            year_labels[year] = "СиПР"
        elif sipr_end is not None and year > sipr_end:
            year_labels[year] = "Генеральная схема"
        else:
            year_labels[year] = ""

    periods: list[dict[str, Any]] = []
    if sipr_start is not None and sipr_end is not None and sipr_start <= sipr_end:
        periods.append({
            "start": sipr_start,
            "end": sipr_end,
            "label": f"{sipr_start}–{sipr_end}",
            "group": "medium",
        })
        general_start = sipr_end + 1
    else:
        general_start = (current_year + 1) if current_year is not None else first_year

    if scheme_end is not None and general_start <= scheme_end:
        start = general_start
        while start <= scheme_end:
            end = min(start + 5, scheme_end)
            periods.append({
                "start": start,
                "end": end,
                "label": f"{start}–{end}",
                "group": "long",
            })
            start = end + 1

    if scheme_end is not None and general_start <= scheme_end:
        periods.append({
            "start": general_start,
            "end": scheme_end,
            "label": f"{general_start}–{scheme_end}",
            "group": "long",
        })

    return {"years": years, "year_labels": year_labels, "periods": tuple(periods)}


def _get_page_configuration() -> dict[str, Any]:
    version_id = get_current_db_version_id()
    info = get_current_year_info(version_id) if version_id is not None else {}
    current_year = _positive_int(info.get("current_year"))
    sipr_start = _positive_int(info.get("sipr_start"))
    sipr_end = _positive_int(info.get("sipr_end"))
    scheme_end = _positive_int(get_general_scheme_end_year(current_year))
    layout = _planning_layout(
        current_year=current_year,
        sipr_start=sipr_start,
        sipr_end=sipr_end,
        scheme_end=scheme_end,
    )
    layout.update(
        {
            "version_id": version_id,
            "current_year": current_year,
            "year_features": get_year_feature_dict_for_version(version_id),
        }
    )
    return layout


def _positive_int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _load_machines(version_id: int | None) -> list[Machine]:
    query = filter_by_explicit_db_version(Machine.query, Machine, version_id)
    query = query.filter(
        Machine.is_archived.isnot(True),
        db.or_(
            Machine.date_modernization_power_change_expected.isnot(None),
            Machine.date_modernization_no_power_change_expected.isnot(None),
        ),
    )
    pgu_components = selectinload(Machine.pgu_submachines)
    query = query.options(
        joinedload(Machine.tes_machine_type),
        selectinload(Machine.machine_powers),
        selectinload(Machine.machine_names),
        pgu_components.joinedload(PGUMachine.pgu_tes_machine_type),
        pgu_components.selectinload(PGUMachine.pgu_machine_powers),
        selectinload(Machine.machine_station).joinedload(Station.station_type),
        selectinload(Machine.machine_station).joinedload(Station.regional_district).joinedload(
            RegionalDistrict.federal_district
        ),
        selectinload(Machine.machine_station).joinedload(Station.regional_district).selectinload(
            RegionalDistrict.regional_energy_systems
        ).joinedload(RegionalEnergySystem.union_energy_system),
        selectinload(Machine.machine_station).joinedload(Station.regional_energy_system_obj).joinedload(
            RegionalEnergySystem.union_energy_system
        ),
        selectinload(Machine.machine_station).joinedload(
            Station.regional_energy_system_obj
        ).selectinload(RegionalEnergySystem.regional_districts),
        selectinload(Machine.machine_tes_types).joinedload(MachineTesType.tes_type),
        selectinload(Machine.machine_fuels).joinedload(MachineFuel.fuel).joinedload(Fuel.fuel_type),
    )
    return query.order_by(Machine.id_station, Machine.machine_number, Machine.id).all()


def _load_pgu_components(version_id: int | None) -> list[PGUMachine]:
    query = PGUMachine.query.join(Machine, PGUMachine.id_parent_machine == Machine.id)
    query = filter_by_explicit_db_version(query, PGUMachine, version_id)
    query = filter_by_explicit_db_version(query, Machine, version_id)
    query = query.filter(
        Machine.is_archived.isnot(True),
        db.or_(
            PGUMachine.date_modernization_power_change_expected.isnot(None),
            PGUMachine.date_modernization_no_power_change_expected.isnot(None),
        ),
    )

    parent = selectinload(PGUMachine.parent_machine)
    query = query.options(
        joinedload(PGUMachine.tes_machine_type),
        joinedload(PGUMachine.pgu_tes_machine_type),
        selectinload(PGUMachine.pgu_machine_powers),
        selectinload(PGUMachine.pgu_machine_names),
        parent.joinedload(Machine.machine_station).joinedload(Station.station_type),
        parent.joinedload(Machine.machine_station).joinedload(Station.regional_district).joinedload(
            RegionalDistrict.federal_district
        ),
        parent.joinedload(Machine.machine_station).joinedload(Station.regional_district).selectinload(
            RegionalDistrict.regional_energy_systems
        ).joinedload(RegionalEnergySystem.union_energy_system),
        parent.joinedload(Machine.machine_station).joinedload(Station.regional_energy_system_obj).joinedload(
            RegionalEnergySystem.union_energy_system
        ),
        parent.joinedload(Machine.machine_station).joinedload(
            Station.regional_energy_system_obj
        ).selectinload(RegionalEnergySystem.regional_districts),
        parent.selectinload(Machine.machine_tes_types).joinedload(MachineTesType.tes_type),
        parent.selectinload(Machine.machine_fuels).joinedload(MachineFuel.fuel).joinedload(Fuel.fuel_type),
    )
    return query.order_by(Machine.id_station, Machine.machine_number, PGUMachine.machine_number, PGUMachine.id).all()


def _current_power_by_year(
    record: Any,
    version_id: int | None,
    relationship_name: str = "machine_powers",
) -> dict[int, Any]:
    return {
        power.year_number: power.p_ust
        for power in _current_version_rows(getattr(record, relationship_name, ()), version_id)
        if power.year_number is not None
    }


def _station_union_display_order(station: Any) -> int | None:
    regional_system = getattr(station, "regional_energy_system_obj", None) if station else None
    union_system = getattr(regional_system, "union_energy_system", None)
    if union_system is not None:
        return getattr(union_system, "display_order", None)

    district = getattr(station, "regional_district", None) if station else None
    orders = [
        getattr(regional_system.union_energy_system, "display_order", None)
        for regional_system in getattr(district, "regional_energy_systems", ())
        if getattr(regional_system, "union_energy_system", None) is not None
    ]
    return min((order for order in orders if order is not None), default=None)


def _machine_number_sort_key(value: Any) -> tuple[tuple[int, Any], ...]:
    parts = re.split(r"(\d+)", str(value or "").casefold())
    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in parts if part)


def _modernization_row_sort_key(
    station: Any,
    cells: tuple[str, ...],
    record_priority: int,
    record_id: int,
) -> tuple[Any, ...]:
    display_order = _station_union_display_order(station)
    return (
        display_order is None,
        display_order if display_order is not None else 0,
        cells[3].casefold(),
        cells[4].casefold(),
        cells[5].casefold(),
        _machine_number_sort_key(cells[6]),
        record_priority,
        record_id,
    )


def _is_pgu_parent_machine(machine: Any, version_id: int | None) -> bool:
    """Identify PGU parent cards, which are replaced by their aggregate rows."""
    machine_type = str(
        getattr(getattr(machine, "tes_machine_type", None), "name", "") or ""
    ).strip().casefold()
    if machine_type == "пгу":
        return True
    return bool(_current_version_rows(getattr(machine, "pgu_submachines", ()), version_id))


def _pgu_capacity_values(
    machine: Any,
    *,
    current_year: int | None,
    version_id: int | None,
) -> tuple[int, Decimal, Decimal]:
    gt_count = 0
    gt_power = Decimal(0)
    pt_power = Decimal(0)
    if current_year is None:
        return gt_count, gt_power, pt_power

    for component in _current_version_rows(getattr(machine, "pgu_submachines", ()), version_id):
        pgu_type = str(getattr(getattr(component, "pgu_tes_machine_type", None), "name", "") or "")
        current_power = _to_decimal(
            _current_power_by_year(component, version_id, "pgu_machine_powers").get(current_year)
        ) or Decimal(0)
        if pgu_type == "ГТ":
            gt_count += 1
            gt_power += current_power
        elif pgu_type == "ПТ":
            pt_power += current_power

    return gt_count, gt_power, pt_power


def _is_hydropower_station(station: Any) -> bool:
    station_type = str(getattr(getattr(station, "station_type", None), "name", "") or "").strip()
    return station_type.casefold() == "гэс"


def _parent_tes_type(parent: Any, current_year: int | None, version_id: int | None) -> str:
    station = getattr(parent, "machine_station", None)
    if _is_hydropower_station(station):
        return "ГЭС"
    if current_year is None:
        return ""
    for row in _current_version_rows(getattr(parent, "machine_tes_types", ()), version_id):
        if row.year_number == current_year and row.tes_type:
            return str(row.tes_type.name or "")
    return ""


def _parent_fuel(parent: Any, current_year: int | None, version_id: int | None) -> str:
    if current_year is None:
        return ""
    for row in _current_version_rows(getattr(parent, "machine_fuels", ()), version_id):
        if row.year_number != current_year or not row.fuel or not row.fuel.fuel_type:
            continue
        return str(row.fuel.fuel_type.name or "")
    return ""


def _machine_rows(
    machines: Iterable[Any],
    *,
    version_id: int | None,
    current_year: int | None,
    year_features: dict[int, str],
    years: tuple[int, ...],
    periods: tuple[dict[str, Any], ...],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for machine in machines:
        station = getattr(machine, "machine_station", None)
        powers = _current_power_by_year(machine, version_id)
        before_name, after_name = _display_name_parts(
            machine,
            year_features=year_features,
            current_year=current_year,
            version_id=version_id,
        )
        current_power = powers.get(current_year) if current_year is not None else None
        expected_power_values = _pgu_capacity_values(
            machine,
            current_year=current_year,
            version_id=version_id,
        )
        gt_count, gt_power, pt_power = expected_power_values

        modernization_events = (
            ("С изменением мощности", _positive_int(getattr(machine, "date_modernization_power_change_expected", None))),
            ("Без изменения мощности", _positive_int(getattr(machine, "date_modernization_no_power_change_expected", None))),
        )
        for modernization_kind, expected_year in modernization_events:
            if expected_year is None:
                continue
            expected_power = _to_decimal(powers.get(expected_year))
            current_decimal = _to_decimal(current_power)
            delta = expected_power - current_decimal if expected_power is not None and current_decimal is not None else None
            is_hydropower = _is_hydropower_station(station)
            period_sums = [
                _period_modernization_power(powers, period["start"], period["end"], expected_year)
                for period in periods
            ]
            cells = [
                modernization_kind,
                _station_value(station, "federal_district"),
                _station_value(getattr(station, "regional_district", None), "name"),
                _station_value(station, "union_energy_system"),
                _station_value(station, "regional_energy_system"),
                _station_value(station, "name"),
                _station_value(machine, "machine_number"),
                before_name,
                after_name,
                _format_number(current_power),
                "–" if is_hydropower else str(gt_count),
                "–" if is_hydropower else _format_number(gt_power),
                "–" if is_hydropower else _format_number(pt_power),
                "–" if is_hydropower else _format_number(gt_power + pt_power),
                "–" if delta == 0 else _format_number(delta),
                str(expected_year),
                _parent_tes_type(machine, current_year, version_id),
                "–" if is_hydropower else str(getattr(getattr(machine, "tes_machine_type", None), "name", "") or ""),
                "–" if is_hydropower else _parent_fuel(machine, current_year, version_id),
                str(getattr(machine, "fuel_so", "") or ""),
                *(_format_number(powers.get(year)) if year == expected_year else "" for year in years),
                *(_format_number(total) for total in period_sums),
            ]
            row_cells = tuple(cells)
            rows.append({
                "machine_id": machine.id,
                "station_id": getattr(station, "id", None) or getattr(machine, "id_station", None),
                "energy_system_type": _station_value(station, "energy_system_type"),
                "regional_energy_system_id": getattr(station, "id_regional_energy_system", None),
                "regional_energy_system_subject_count": _station_regional_system_subject_count(station),
                "cells": row_cells,
                "_sort_key": _modernization_row_sort_key(station, row_cells, 0, machine.id),
            })
    return rows


def _pgu_component_rows(
    components: Iterable[Any],
    *,
    version_id: int | None,
    current_year: int | None,
    year_features: dict[int, str],
    years: tuple[int, ...],
    periods: tuple[dict[str, Any], ...],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for component in components:
        parent = getattr(component, "parent_machine", None)
        station = getattr(parent, "machine_station", None) if parent else None
        powers = _current_power_by_year(component, version_id, "pgu_machine_powers")
        before_name, after_name = _display_name_parts(
            component,
            year_features=year_features,
            current_year=current_year,
            version_id=version_id,
            names_relationship="pgu_machine_names",
        )
        pgu_type_name = str(
            getattr(getattr(component, "pgu_tes_machine_type", None), "name", "") or ""
        ).strip()
        pgu_type = pgu_type_name.casefold()
        is_gt = pgu_type == "гт"
        is_pt = pgu_type == "пт"
        current_power = powers.get(current_year) if current_year is not None else None
        current_power_decimal = _to_decimal(current_power) or Decimal(0)
        gt_power = current_power_decimal if is_gt else Decimal(0)
        pt_power = current_power_decimal if is_pt else Decimal(0)

        modernization_events = (
            ("С изменением мощности", _positive_int(component.date_modernization_power_change_expected)),
            ("Без изменения мощности", _positive_int(component.date_modernization_no_power_change_expected)),
        )
        for modernization_kind, expected_year in modernization_events:
            if expected_year is None:
                continue
            expected_power = _to_decimal(powers.get(expected_year))
            current_decimal = _to_decimal(current_power)
            delta = expected_power - current_decimal if expected_power is not None and current_decimal is not None else None
            is_hydropower = _is_hydropower_station(station)
            period_sums = [
                _period_modernization_power(powers, period["start"], period["end"], expected_year)
                for period in periods
            ]
            cells = [
                modernization_kind,
                _station_value(station, "federal_district"),
                _station_value(getattr(station, "regional_district", None), "name"),
                _station_value(station, "union_energy_system"),
                _station_value(station, "regional_energy_system"),
                _station_value(station, "name"),
                _station_value(component, "machine_number"),
                before_name,
                after_name,
                _format_number(current_power),
                "–" if is_hydropower else "1" if is_gt else "0",
                "–" if is_hydropower else _format_number(gt_power),
                "–" if is_hydropower else _format_number(pt_power),
                "–" if is_hydropower else _format_number(gt_power + pt_power),
                "–" if delta == 0 else _format_number(delta),
                str(expected_year),
                _parent_tes_type(parent, current_year, version_id) if parent else "",
                "–" if is_hydropower else (
                    f"ПГУ ({'ГТ' if is_gt else 'ПТ'})"
                    if is_gt or is_pt
                    else str(getattr(getattr(component, "tes_machine_type", None), "name", "") or "")
                ),
                "–" if is_hydropower else (_parent_fuel(parent, current_year, version_id) if parent else ""),
                str(getattr(parent, "fuel_so", "") or "") if parent else "",
                *(_format_number(powers.get(year)) if year == expected_year else "" for year in years),
                *(_format_number(total) for total in period_sums),
            ]
            row_cells = tuple(cells)
            rows.append({
                "pgu_machine_id": component.id,
                "parent_machine_id": getattr(parent, "id", None),
                "station_id": getattr(station, "id", None) or getattr(parent, "id_station", None),
                "energy_system_type": _station_value(station, "energy_system_type"),
                "regional_energy_system_id": getattr(station, "id_regional_energy_system", None),
                "regional_energy_system_subject_count": _station_regional_system_subject_count(station),
                "cells": row_cells,
                "_sort_key": _modernization_row_sort_key(station, row_cells, 1, component.id),
            })
    return rows


def _station_value(station: Any, attribute: str) -> str:
    value = getattr(station, attribute, None) if station else None
    return str(value or "")


def _station_regional_system_subject_count(station: Any) -> int | None:
    regional_system = getattr(station, "regional_energy_system_obj", None) if station else None
    if regional_system is None:
        return None
    subjects = {
        (getattr(subject, "id", None), str(getattr(subject, "name", "") or "").casefold())
        for subject in getattr(regional_system, "regional_districts", ())
    }
    subjects.discard((None, ""))
    return len(subjects) or None


def _regional_system_key(row: dict[str, Any]) -> tuple[str | None, tuple[str, Any]]:
    system_type = _energy_system_type_category(row.get("energy_system_type"))
    regional_system_id = row.get("regional_energy_system_id")
    if regional_system_id is not None:
        identity = ("id", regional_system_id)
    else:
        identity = ("name", row["cells"][4] or "Не указано")
    return system_type, identity


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return value if isinstance(value, Decimal) else Decimal(str(value))
    except (ArithmeticError, ValueError):
        return None


def _period_modernization_power(
    powers: dict[int, Any],
    start: int,
    end: int,
    expected_year: int,
) -> Decimal:
    if not start <= expected_year <= end:
        return Decimal(0)
    return _to_decimal(powers.get(expected_year)) or Decimal(0)


def _normalize_filter_option_value(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split()).casefold()


def _normalize_column_filters(
    column_filters: dict[int, Iterable[str]] | Iterable[Any],
    column_count: int,
) -> tuple[tuple[str, ...] | None, ...]:
    normalized: list[tuple[str, ...] | None] = []
    legacy_filters = None if isinstance(column_filters, dict) else tuple(column_filters)
    for index in range(column_count):
        if isinstance(column_filters, dict):
            if index not in column_filters:
                normalized.append(None)
                continue
            raw_values = column_filters[index]
            values = (raw_values,) if isinstance(raw_values, str) else tuple(raw_values)
        else:
            raw_value = legacy_filters[index] if index < len(legacy_filters) else ""
            values = (raw_value,) if isinstance(raw_value, str) else tuple(raw_value or ())
            if not values or values == ("",):
                normalized.append(None)
                continue

        selected_values = tuple(_normalize_filter_option_value(value) for value in values)
        normalized.append(selected_values or (NO_MATCH_FILTER_VALUE,))
    return tuple(normalized)


def _filter_rows(
    rows: Iterable[dict[str, Any]],
    *,
    search_query: str,
    column_filters: tuple[tuple[str, ...] | None, ...],
) -> list[dict[str, Any]]:
    query = search_query.strip().casefold()
    normalized_filters = tuple(
        None if selected is None else {_normalize_filter_option_value(value) for value in selected}
        for selected in column_filters
    )
    matching: list[dict[str, Any]] = []
    for row in rows:
        cells = row["cells"]
        if query and query not in " ".join(str(cell) for cell in cells if cell).casefold():
            continue
        if any(
            selected is not None
            and (
                index >= len(cells)
                or NO_MATCH_FILTER_VALUE in selected
                or _normalize_filter_option_value(cells[index]) not in selected
            )
            for index, selected in enumerate(normalized_filters)
        ):
            continue
        matching.append(row)
    return matching


def _decimal_from_cell(value: Any) -> Decimal:
    normalized = str(value or "").replace("\u00a0", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(normalized) if normalized else Decimal(0)
    except ArithmeticError:
        return Decimal(0)


def _energy_system_type_category(value: Any) -> str | None:
    normalized = str(value or "").upper()
    matches = [label for label in ("ЕЭС", "ТИТЭС") if label in normalized]
    return matches[0] if len(matches) == 1 else None


def _regional_summary(
    rows: Iterable[dict[str, Any]],
    *,
    headers: tuple[str, ...],
    years: tuple[int, ...],
    periods: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    source_groups: dict[tuple[str, int], dict[str, Any]] = {}
    for row in rows:
        machine_id = row.get("machine_id")
        pgu_machine_id = row.get("pgu_machine_id")
        parent_machine_id = row.get("parent_machine_id")
        if machine_id is not None:
            key = ("machine", machine_id)
            group = source_groups.setdefault(key, {"machine": {}, "components": {}})
            group["machine"].setdefault(machine_id, []).append(row)
        elif pgu_machine_id is not None:
            key = ("machine", parent_machine_id) if parent_machine_id is not None else ("component", pgu_machine_id)
            group = source_groups.setdefault(key, {"machine": {}, "components": {}})
            group["components"].setdefault(pgu_machine_id, []).append(row)

    numeric_indexes = (*range(9, 15), *range(len(STATIC_HEADERS), len(headers)))
    summary_columns = [
        {
            "label": label,
            "is_year": False,
            "year_group": "",
            "year_text": "",
            "is_total": False,
            "period_group": "",
            "period_label": "",
            "is_final_total": False,
        }
        for label in ("Руст, МВт", "ГТ, шт", "ГТ, МВт", "ПСУ, МВт", "Всего", "ΔР, МВт")
    ]
    summary_columns.extend(
        {
            "label": headers[len(STATIC_HEADERS) + position],
            "is_year": True,
            "year_group": _year_group_for_header(headers[len(STATIC_HEADERS) + position]),
            "year_text": f"{year} г.",
            "is_total": False,
            "period_group": "",
            "period_label": "",
            "is_final_total": False,
        }
        for position, year in enumerate(years)
    )
    period_header_start = len(STATIC_HEADERS) + len(years)
    summary_columns.extend(
        {
            "label": headers[index],
            "is_year": False,
            "year_group": "",
            "year_text": "",
            "is_total": True,
            "period_group": periods[position].get("group", "") if position < len(periods) else "",
            "period_label": periods[position].get("label", "") if position < len(periods) else "",
            "is_final_total": index == len(headers) - 1,
        }
        for position, index in enumerate(range(period_header_start, len(headers)))
    )

    regional_systems: dict[tuple[str | None, tuple[str, Any]], dict[str, Any]] = {}
    regional_system_regions: dict[tuple[tuple[str | None, tuple[str, Any]], str], dict[str, Any]] = {}
    regional_system_subject_names: dict[tuple[str | None, tuple[str, Any]], set[str]] = {}
    regional_system_names: dict[tuple[str | None, tuple[str, Any]], str] = {}
    regional_system_subject_counts: dict[tuple[str | None, tuple[str, Any]], int] = {}
    union_systems: dict[tuple[str | None, str], dict[str, Any]] = {}
    energy_system_types: dict[str, dict[str, Any]] = {}

    def add_equipment(
        totals_by_key: dict[Any, dict[str, Any]],
        key: Any,
        equipment_rows: list[dict[str, Any]],
    ) -> None:
        totals = totals_by_key.setdefault(key, {"count": 0, "values": [Decimal(0) for _ in numeric_indexes]})
        totals["count"] += 1
        representative = equipment_rows[0]
        for position, index in enumerate(numeric_indexes):
            event_rows = equipment_rows if index >= 14 else (representative,)
            totals["values"][position] += sum(
                (_decimal_from_cell(row["cells"][index]) for row in event_rows),
                Decimal(0),
            )

    for group in source_groups.values():
        equipment_groups = list(group["machine"].values()) or list(group["components"].values())
        for equipment_rows in equipment_groups:
            representative = equipment_rows[0]
            region = representative["cells"][2] or "Не указано"
            union_system = representative["cells"][3] or "Не указано"
            regional_system_key = _regional_system_key(representative)
            add_equipment(regional_systems, regional_system_key, equipment_rows)
            add_equipment(regional_system_regions, (regional_system_key, region), equipment_rows)
            regional_system_names.setdefault(regional_system_key, representative["cells"][4] or "Не указано")
            regional_system_subject_names.setdefault(regional_system_key, set()).add(region)
            regional_system_subject_counts[regional_system_key] = max(
                regional_system_subject_counts.get(regional_system_key, 0),
                representative.get("regional_energy_system_subject_count") or 0,
            )
            system_type = regional_system_key[0]
            add_equipment(union_systems, (system_type, union_system), equipment_rows)
            if system_type:
                add_equipment(energy_system_types, system_type, equipment_rows)

    def format_totals(totals: dict[str, Any]) -> tuple[str, ...]:
        return tuple(_format_number(value) for value in totals["values"])

    regional_system_summary_rows = [
        {
            "key": key,
            "name": regional_system_names.get(key, "Не указано"),
            "system_type": key[0],
            "count": totals["count"],
            "values": format_totals(totals),
            "subject_count": max(
                regional_system_subject_counts.get(key, 0),
                len(regional_system_subject_names.get(key, ())),
            ),
        }
        for key, totals in sorted(
            regional_systems.items(),
            key=lambda item: (item[0][0] or "", str(item[0][1][1]).casefold()),
        )
    ]
    regional_system_subject_summary_rows = [
        {
            "regional_system_key": key,
            "region": region,
            "count": totals["count"],
            "values": format_totals(totals),
        }
        for (key, region), totals in sorted(
            regional_system_regions.items(),
            key=lambda item: (str(item[0][0][1][1]).casefold(), item[0][1].casefold()),
        )
        if max(
            regional_system_subject_counts.get(key, 0),
            len(regional_system_subject_names.get(key, ())),
        ) > 1
    ]
    union_summary_rows = [
        {
            "name": name,
            "system_type": system_type,
            "count": totals["count"],
            "values": format_totals(totals),
        }
        for (system_type, name), totals in sorted(
            union_systems.items(),
            key=lambda item: (item[0][0] or "", item[0][1].casefold()),
        )
    ]
    energy_system_summary_rows = [
        {
            "name": system_type,
            "count": energy_system_types[system_type]["count"],
            "values": format_totals(energy_system_types[system_type]),
        }
        for system_type in ("ЕЭС", "ТИТЭС")
        if system_type in energy_system_types
    ]
    russian_total = {
        "count": sum(
            energy_system_types[system_type]["count"]
            for system_type in ("ЕЭС", "ТИТЭС")
            if system_type in energy_system_types
        ),
        "values": [
            sum(
                (
                    energy_system_types[system_type]["values"][position]
                    for system_type in ("ЕЭС", "ТИТЭС")
                    if system_type in energy_system_types
                ),
                Decimal(0),
            )
            for position in range(len(numeric_indexes))
        ],
    }
    return {
        "columns": summary_columns,
        "year_column_start": len(STATIC_HEADERS),
        "year_column_end": len(STATIC_HEADERS) + len(years),
        "rows": regional_system_subject_summary_rows,
        "regional_energy_system_rows": regional_system_summary_rows,
        "regional_energy_system_subject_rows": regional_system_subject_summary_rows,
        "union_rows": union_summary_rows,
        "energy_system_type_rows": energy_system_summary_rows,
        "total": {
            "count": russian_total["count"],
            "values": format_totals(russian_total),
        },
        "has_russia_total": bool(energy_system_summary_rows),
        "has_rows": bool(regional_system_summary_rows),
    }


def _year_group_for_header(header: str) -> str:
    if "(СиПР)" in header:
        return "СиПР"
    if "(Генеральная схема)" in header:
        return "Генеральная схема"
    if "текущий" in header:
        return "текущий (оценка)"
    return ""


def _paginate_rows(rows: list[dict[str, Any]], page: int | str, per_page: int | str) -> dict[str, Any]:
    page_size: int | str = per_page
    if isinstance(page_size, str):
        page_size = page_size.strip().lower()
        if page_size != "all":
            try:
                page_size = int(page_size)
            except ValueError:
                page_size = 25
    if page_size not in ALLOWED_PAGE_SIZES:
        page_size = 25

    total_count = len(rows)
    total_pages = 1 if page_size == "all" else max(1, ceil(total_count / page_size))
    try:
        current_page = max(1, min(int(page), total_pages))
    except (TypeError, ValueError):
        current_page = 1
    if page_size == "all":
        page_rows = rows
    else:
        offset = (current_page - 1) * page_size
        page_rows = rows[offset : offset + page_size]

    return {
        "rows": [dict(row) for row in page_rows],
        "page": current_page,
        "per_page": page_size,
        "total_count": total_count,
        "total_pages": total_pages,
        "first_item": 0 if total_count == 0 else ((current_page - 1) * page_size + 1 if page_size != "all" else 1),
        "last_item": total_count if page_size == "all" else min(current_page * page_size, total_count),
    }


def get_modernization_ego_page_data(
    *,
    search_query: str = "",
    column_filters: dict[int, Iterable[str]] | tuple[Any, ...] | list[Any] = (),
    page: int | str = 1,
    per_page: int | str = 25,
    period_visibility: dict[str, bool] | None = None,
) -> dict[str, Any]:
    config = _get_page_configuration()
    machines = _load_machines(config["version_id"])
    machines_without_pgu_parents = [
        machine
        for machine in machines
        if not _is_pgu_parent_machine(machine, config["version_id"])
    ]
    rows = _machine_rows(
        machines_without_pgu_parents,
        version_id=config["version_id"],
        current_year=config["current_year"],
        year_features=config["year_features"],
        years=config["years"],
        periods=config["periods"],
    )
    rows.extend(
        _pgu_component_rows(
            _load_pgu_components(config["version_id"]),
            version_id=config["version_id"],
            current_year=config["current_year"],
            year_features=config["year_features"],
            years=config["years"],
            periods=config["periods"],
        )
    )
    rows.sort(
        key=lambda row: (
            {"ЕЭС": 0, "ТИТЭС": 1}.get(
                _energy_system_type_category(row.get("energy_system_type")),
                2,
            ),
            row["_sort_key"][:4],
            (row["cells"][2] or "Не указано").casefold(),
            row["_sort_key"][4:],
        )
    )
    all_rows = [{key: value for key, value in row.items() if key != "_sort_key"} for row in rows]
    filters = _normalize_column_filters(column_filters, len(STATIC_HEADERS) + len(config["years"]) + len(config["periods"]))
    matching_rows = _filter_rows(all_rows, search_query=search_query, column_filters=filters)
    visible_period_groups = {
        group
        for group, visible in (period_visibility or {}).items()
        if visible and any(period.get("group") == group for period in config["periods"])
    }
    if visible_period_groups:
        period_years = {
            group: {
                year
                for period in config["periods"]
                if period.get("group") == group
                for year in range(period["start"], period["end"] + 1)
            }
            for group in visible_period_groups
        }
        matching_rows = [
            row
            for row in matching_rows
            if any(
                row["cells"][len(STATIC_HEADERS) + year_position] not in (None, "")
                for group_years in period_years.values()
                for year_position, year in enumerate(config["years"])
                if year in group_years
            )
        ]
    page_data = _paginate_rows(matching_rows, page, per_page)
    year_headers = tuple(
        f"{year} г. ({label})" if (label := config["year_labels"].get(year)) else f"{year} г."
        for year in config["years"]
    )
    period_headers = tuple(f"Итого {period['label']}" for period in config["periods"])
    headers = STATIC_HEADERS + year_headers + period_headers
    filter_columns = []
    year_start_index = len(STATIC_HEADERS)
    year_end_index = year_start_index + len(config["years"])
    for index, header in enumerate(headers):
        labels_by_value = {}
        for row in all_rows:
            raw_value = row["cells"][index]
            label = "" if raw_value is None else " ".join(str(raw_value).split())
            value = _normalize_filter_option_value(label)
            if value not in labels_by_value or label < labels_by_value[value]:
                labels_by_value[value] = label
        values = sorted(
            labels_by_value,
            key=lambda value: (value != "", value, labels_by_value[value]),
        )
        is_year = year_start_index <= index < year_end_index
        year_position = index - year_start_index if is_year else None
        year = config["years"][year_position] if is_year else None
        period_position = index - year_end_index
        period = config["periods"][period_position] if 0 <= period_position < len(config["periods"]) else None
        filter_columns.append({

            "index": index,
            "label": header,
            "selected": filters[index],
            "active": filters[index] is not None,
            "is_year": is_year,
            "year_group": _year_group_for_header(header) if is_year else "",
            "year_text": f"{year} г." if year is not None else "",
            "is_total": period is not None,
            "period_group": period.get("group", "") if period else "",
            "period_label": period.get("label", "") if period else "",
            "is_final_total": period is not None and period_position == len(config["periods"]) - 1,
            "header_group": "ПГУ" if header in PGU_CAPACITY_HEADERS else "",
            "width_weight": (
                STATIC_COLUMN_WIDTH_WEIGHTS[index]
                if index < len(STATIC_HEADERS)
                else 1.0 if is_year else 1.5
            ),
            "options": [
                {
                    "value": value,
                    "label": labels_by_value[value] if value else "(Пустые)",
                }
                for value in values
            ],
        })
    regional_summary = _regional_summary(
        matching_rows,
        headers=headers,
        years=config["years"],
        periods=config["periods"],
    )
    regional_system_summaries = {
        tuple(row["key"]): row
        for row in regional_summary["regional_energy_system_rows"]
    }
    regional_system_subject_summaries = {
        (tuple(row["regional_system_key"]), row["region"]): row
        for row in regional_summary["regional_energy_system_subject_rows"]
    }
    union_summaries = {
        (row["system_type"], row["name"]): row
        for row in regional_summary["union_rows"]
    }
    type_summaries = {
        row["name"]: row
        for row in regional_summary["energy_system_type_rows"]
    }
    last_row_by_regional_system = {}
    last_row_by_regional_system_region = {}
    last_row_by_union = {}
    last_row_by_type = {}
    for index, row in enumerate(matching_rows):
        region = row["cells"][2] or "Не указано"
        regional_system_key = _regional_system_key(row)
        union_key = (
            regional_system_key[0],
            row["cells"][3] or "Не указано",
        )
        system_type = union_key[0]
        last_row_by_regional_system[regional_system_key] = index
        last_row_by_regional_system_region[(regional_system_key, region)] = index
        last_row_by_union[union_key] = index
        if system_type:
            last_row_by_type[system_type] = index

    page_offset = page_data["first_item"] - 1 if page_data["first_item"] else 0
    for page_index, row in enumerate(page_data["rows"]):
        row_index = page_offset + page_index
        region = row["cells"][2] or "Не указано"
        regional_system_key = _regional_system_key(row)
        system_type = regional_system_key[0]
        union_key = (system_type, row["cells"][3] or "Не указано")
        subtotal_rows = []
        regional_system_summary = regional_system_summaries.get(regional_system_key)

        if (
            regional_system_summary
            and regional_system_summary["subject_count"] > 1
            and last_row_by_regional_system_region.get((regional_system_key, region)) == row_index
        ):
            summary = regional_system_subject_summaries[(regional_system_key, region)]
            subtotal_rows.append({
                **summary,
                "label": region,
                "level": "region",
            })
        if (
            last_row_by_regional_system.get(regional_system_key) == row_index
            and regional_system_summary is not None
        ):
            subtotal_rows.append({
                **regional_system_summary,
                "label": regional_system_summary["name"],
                "level": "regional-system",
            })
        if last_row_by_union.get(union_key) == row_index and union_key in union_summaries:
            summary = union_summaries[union_key]
            subtotal_rows.append({
                **summary,
                "label": union_key[1],
                "level": "union",
            })
        if system_type and last_row_by_type.get(system_type) == row_index and system_type in type_summaries:
            summary = type_summaries[system_type]
            subtotal_rows.append({
                **summary,
                "label": system_type,
                "level": "type",
            })
        if subtotal_rows:
            row["summary_rows_after"] = subtotal_rows
    return {
        "headers": headers,
        "rows": page_data["rows"],
        "filter_columns": filter_columns,
        "regional_summary": regional_summary,
        "year_column_start": year_start_index,
        "year_column_end": year_end_index,
        "column_filters": filters,
        "search_query": search_query.strip(),
        "page": page_data["page"],
        "per_page": page_data["per_page"],
        "total_count": page_data["total_count"],
        "total_pages": page_data["total_pages"],
        "first_item": page_data["first_item"],
        "last_item": page_data["last_item"],
        "has_active_filters": bool(search_query.strip() or any(value is not None for value in filters)),
    }
