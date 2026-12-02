import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import func

from app.common.services.database_version_filter import (
    apply_version_filter,
    get_current_db_version_id,
    set_db_version_on_create,
)
from app.common.services.equipment_group_families import (
    LCOE_EQUIPMENT_GROUP_DISPLAY_LABELS as _LCOE_EQUIPMENT_GROUP_DISPLAY_LABELS,
    equipment_group_family as _equipment_group_family,
    lcoe_equipment_group_family,
)
from app.extensions import db
from app.generation.models.lcoe_calculation_parameter_model import LcoeCalculationParameter
from app.generation.models.machine.machine_model import Machine
from app.generation.models.machine.machine_power_model import MachinePower
from app.generation.models.station.station_model import Station
from app.refdata.models.energy_systems.energy_zone_model import EnergyZone
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (
    EquipmentGroupTechnology,
)
from app.refdata.models.territories.regional_district_model import RegionalDistrict
from app.refdata.services.refdata_for_stations.technologies.equipment_group_technology_services import (
    equipment_group_technology_query,
)

_DEFAULTS_DIRECTORY = Path(__file__).resolve().parents[1] / "data"
with (_DEFAULTS_DIRECTORY / "lcoe_calculation_parameters.json").open(encoding="utf-8") as defaults_file:
    _DEFAULT_PARAMETERS = json.load(defaults_file)
with (_DEFAULTS_DIRECTORY / "lcoe_modernization_calculation_parameters.json").open(encoding="utf-8") as defaults_file:
    _MODERNIZATION_DEFAULT_PARAMETERS = json.load(defaults_file)

_SCENARIOS = (
    ("open", "Новое строительство", _DEFAULT_PARAMETERS),
    ("closed", "Модернизация", _MODERNIZATION_DEFAULT_PARAMETERS),
)
_CATEGORY_ORDER = ("АЭС", "ГЭС", "СНЭЭ", "ТЭС", "ВИЭ")
_SHARED_FUEL_COMPONENT_ROW = 1010
_FUEL_USE_ROWS = frozenset({1011, 1012, 1013})
_DISPLAYED_PARAMETER_ROW_ORDER = (
    "1002",
    "1003",
    "1004",
    "1005",
    "1006",
    "1007",
    "fuel-use-section",
    "1011",
    "1012",
    "1013",
    "1008",
    "1009",
    "1023",
    "1021",
    "1010",
    "1039",
    "1022",
    "1040",
    "1037",
    "1038",
)
_MODERNIZATION_FUEL_SECTION = 2011
_CAPITAL_OPEN_KEYS = frozenset(range(1023, 1037))
_CAPITAL_CLOSED_KEYS = frozenset(range(2048, 2053))
_NEW_HYDRO_MINIMUM_POWER_MW = Decimal("100")
_PGU_POWER_RANGES = (("lt150", "<150"), ("gt150", ">150"))


def _format_parameter_display_value(value, number_format):
    if value is None or value == "":
        return ""

    text = str(value)
    try:
        number = Decimal(text.strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return text

    if number_format == "General":
        if number == 0:
            return "0"
        return format(number.normalize(), "f").replace(".", ",")

    match = re.fullmatch(r"0(?:\.(0+))?(%)?", number_format or "")
    if match is None:
        return text.replace(".", ",")

    decimal_places = len(match.group(1) or "")
    is_percentage = bool(match.group(2))
    if is_percentage:
        number *= 100
    quantizer = Decimal("1").scaleb(-decimal_places)
    rounded = number.quantize(quantizer, rounding=ROUND_HALF_UP)
    formatted = f"{rounded:.{decimal_places}f}".replace(".", ",")
    return f"{formatted}%" if is_percentage else formatted


def _normalized_text(value):
    return re.sub(r"[^0-9a-zа-я]+", "", (value or "").casefold().replace("\u0451", "е"))


def _technology_category(group):
    station_type = group.station_type.name if group.station_type else ""
    normalized = _normalized_text(station_type)
    if normalized in {"аэс", "атомнаяэлектростанция"}:
        return "АЭС"
    if normalized in {"гэ", "гэс", "гидроэлектростанция"}:
        return "ГЭС"
    if normalized in {"гаэс", "снээ", "накопитель"}:
        return "СНЭЭ"
    if normalized in {"тэс", "тепловаяэлектростанция"}:
        return "ТЭС"
    if normalized in {"сэс", "вэс", "геоэс", "виэ"}:
        return "ВИЭ"
    if normalized in {"неуказано", "неуказан"}:
        return "Не указано"

    name = _normalized_text(group.name)
    if "гаэс" in name or "снээ" in name:
        return "СНЭЭ"
    if any(token in name for token in ("сэс", "вэс", "геоэс")):
        return "ВИЭ"
    return station_type or "Не указано"


def _is_open_technology(group):
    availability = _normalized_text(
        group.technology_availability.name if group.technology_availability else ""
    )
    return availability.startswith("открыт") or availability.startswith("open")


def _normalized_fuel(value):
    fuel = _normalized_text(value)
    if fuel.startswith("уг"):
        return "уг"
    if fuel.startswith("газ"):
        return "газ"
    return fuel


def _lcoe_equipment_group_family(label):
    return lcoe_equipment_group_family(label)


def _pgu_range_source_column(dataset, group, power_range):
    range_label = dict(_PGU_POWER_RANGES).get(power_range)
    if range_label is None:
        return None

    type_name = _normalized_text(group.tes_type or group.name)
    if "тэц" in type_name:
        technology_code = "Т"
    elif "кэс" in type_name:
        technology_code = "К"
    else:
        return None

    expected_label = f"ПГУ-{technology_code}{range_label}".casefold()
    matches = [
        column for column in dataset["columns"]
        if re.sub(r"\s+", "", column["label"]).casefold() == expected_label
    ]
    return matches[0] if len(matches) == 1 else None


def _source_column_for_group(dataset, group, power_range=None):
    """Match the legacy workbook column to a reference equipment group when possible."""
    if power_range:
        return _pgu_range_source_column(dataset, group, power_range)
    if _normalized_text(group.name).startswith("пгу"):
        return _pgu_range_source_column(dataset, group, "gt150")

    labels = dataset["columns"]
    group_name = _normalized_text(group.name)
    fuel = _normalized_fuel(group.main_fuel_type)

    if group_name in {"сэс", "вэс"}:
        exact = [column for column in labels if _normalized_text(column["label"]) == group_name]
        if len(exact) == 1:
            return exact[0]

    candidates = []
    ranged_candidates = []
    for column in labels:
        original_label = _normalized_text(column["label"])
        range_match = re.search(r"(>|<)(150|170)$", column["label"])
        label = re.sub(r"(?:150|170)$", "", original_label) if range_match else original_label
        label_without_fuel = re.sub(r"(газ|уголь|уг)$", "", label)
        group_without_fuel = re.sub(r"(газ|уголь|уг)$", "", group_name)
        direct_match = (
            label == group_name
            or label_without_fuel == group_without_fuel
            or (len(group_without_fuel) >= 5 and group_without_fuel in label_without_fuel)
            or (len(label_without_fuel) >= 5 and label_without_fuel in group_without_fuel)
        )
        if direct_match and (not fuel or fuel in label or not re.search(r"(газ|уголь|уг)$", label)):
            candidates.append(column)
            if range_match and range_match.group(1) == ">":
                ranged_candidates.append(column)

    if len(candidates) == 1:
        return candidates[0]
    if ranged_candidates:
        return ranged_candidates[0]

    group_family = _equipment_group_family(group.name)
    if group_family and fuel:
        family_matches = []
        for column in labels:
            normalized_label = _normalized_text(column["label"])
            column_fuel = next(
                (
                    suffix for suffix in ("уголь", "уг", "газ")
                    if normalized_label.endswith(suffix)
                ),
                None,
            )
            if column_fuel is None or _normalized_fuel(column_fuel) != fuel:
                continue
            label_without_fuel = normalized_label[:-len(column_fuel)]
            if _equipment_group_family(label_without_fuel) == group_family:
                family_matches.append(column)
        if len(family_matches) == 1:
            return family_matches[0]

    # Workbook technology names predate the equipment-group reference labels.
    name = _normalized_text(group.name)
    nuclear_aliases = {
        "бн1200": "аэс1200",
        "ввэр12001100": "аэс1200",
        "ввэр1000": "аэс1200",
        "рбмк1000": "аэс1200",
        "брест": "аэс1200",
        "ввэрс600": "аэс600",
        "ввэр440": "аэс600",
    }
    hydro_aliases = {
        "гэсдо50мвт": "гэс10",
        "гэсболее50мвт": "гэс12",
    }
    alias = nuclear_aliases.get(name) or hydro_aliases.get(name)
    if alias:
        matches = [column for column in labels if _normalized_text(column["label"]) == alias]
        if len(matches) == 1:
            return matches[0]

    tes_aliases = {
        "гтукес": "гтук",
        "гтутэц": "гтут",
    }
    alias = tes_aliases.get(name)
    if alias:
        matches = [column for column in labels if _normalized_text(column["label"]).startswith(alias)]
        if len(matches) == 1:
            return matches[0]

    # Do not copy a default from a merely similar technology when the workbook has
    # multiple alternatives, for example separate fuel or power ranges.
    return None


def _equipment_group_profile_context(profile):
    equipment_group = profile.equipment_group_type
    if equipment_group is None:
        return None
    return SimpleNamespace(
        id=profile.source_equipment_group_type_id,
        name=equipment_group.name,
        station_type=equipment_group.station_type,
        technology_availability=profile.technology_availability,
        main_fuel_type=profile.main_fuel_type,
        tes_type=profile.tes_type,
        display_order=profile.display_order,
    )


def _equipment_group_columns():
    # Use the same version-scoped profile query as the Technology Availability page.
    profiles = equipment_group_technology_query().all()
    columns = []
    profiles_by_source_id = {}
    for profile in profiles:
        group = _equipment_group_profile_context(profile)
        if group is None:
            continue
        profiles_by_source_id[group.id] = profile
        station_type_name = group.station_type.name.strip() if group.station_type and group.station_type.name else ""
        availability_name = (
            group.technology_availability.name.strip()
            if group.technology_availability and group.technology_availability.name
            else ""
        )
        if (
            not station_type_name
            or _normalized_text(station_type_name) in {"неуказано", "неуказан"}
            or not _normalized_text(availability_name)
            or _normalized_text(availability_name) == "прочерк"
        ):
            continue
        category = _technology_category(group)
        availability = "open" if _is_open_technology(group) else "closed"
        equipment_label = group.name.strip()
        is_new_hydro = _normalized_text(equipment_label) == "гэсновая"
        if (
            category == "СНЭЭ"
            or (category == "АЭС" and availability == "closed")
            or (category == "ГЭС" and not is_new_hydro)
        ):
            continue
        dataset = _DEFAULT_PARAMETERS if availability == "open" else _MODERNIZATION_DEFAULT_PARAMETERS
        source_column = _source_column_for_group(dataset, group)
        type_label = (group.tes_type or (group.station_type.name if group.station_type else "Не указано")).strip()
        if _normalized_text(type_label) in {"неуказано", "неуказан"}:
            type_label = "Не указано"
        fuel_label = (group.main_fuel_type or "").strip()
        column = {
            "key": str(group.id),
            "label": " ".join(part for part in (equipment_label, fuel_label) if part),
            "equipment_label": equipment_label,
            "fuel_label": fuel_label,
            "category": category,
            "type_label": type_label,
            "availability": availability,
            "availability_label": "Открытая технология" if availability == "open" else "Закрытая технология",
            "group_id": group.id,
            "source_column": source_column,
        }
        columns.append(column)

    category_order = {name: index for index, name in enumerate(_CATEGORY_ORDER)}

    def sort_key(column):
        profile = profiles_by_source_id[column["group_id"]]
        display_order = (
            profile.display_order is None,
            profile.display_order or 0,
            column["label"].casefold(),
        )
        return (
            category_order.get(column["category"], len(category_order)),
            column["category"],
            *display_order,
            column["type_label"].casefold(),
        )

    columns.sort(key=sort_key)
    return columns


def _new_hydro_zone_ids_at_or_above_power(equipment_group_id, minimum_power_mw):
    query = db.session.query(RegionalDistrict.id_energy_zone)
    query = query.join(Station, Station.id_regional_district == RegionalDistrict.id)
    query = query.join(StationType, StationType.id == Station.id_station_type)
    query = query.join(Machine, Machine.id_station == Station.id)
    query = query.join(MachinePower, MachinePower.id_machine == Machine.id)
    for model in (RegionalDistrict, Station, StationType, Machine, MachinePower):
        query = apply_version_filter(query, model)
    query = query.filter(
        StationType.name == "ГЭС",
        Machine.id_equipment_group == equipment_group_id,
    )
    query = query.group_by(
        Station.id,
        RegionalDistrict.id_energy_zone,
        MachinePower.year_number,
    )
    return query.having(func.sum(MachinePower.p_ust) >= minimum_power_mw)


def _hydro_energy_zones():
    query = apply_version_filter(EnergyZone.query, EnergyZone)
    query = query.join(RegionalDistrict, RegionalDistrict.id_energy_zone == EnergyZone.id)
    query = query.join(Station, Station.id_regional_district == RegionalDistrict.id)
    query = query.join(StationType, StationType.id == Station.id_station_type)
    query = query.filter(StationType.name == "ГЭС")
    for model in (RegionalDistrict, Station, StationType):
        query = apply_version_filter(query, model)

    zones = [zone for zone in query.distinct().all() if (zone.number or "").strip().isdigit()]
    return sorted(zones, key=lambda zone: int(zone.number))


def _hydro_source_column(dataset, zone_number):
    target = _normalized_text(f"ГЭС {zone_number}")
    matches = [column for column in dataset["columns"] if _normalized_text(column["label"]) == target]
    return matches[0] if len(matches) == 1 else None


def _expand_hydro_columns(columns, zones, minimum_power_zone_ids=None):
    expanded = []
    for column in columns:
        if column["category"] != "ГЭС":
            expanded.append(column)
            continue
        is_new_hydro = _normalized_text(column["equipment_label"]) == "гэсновая"
        dataset = _DEFAULT_PARAMETERS if column["availability"] == "open" else _MODERNIZATION_DEFAULT_PARAMETERS
        for zone in zones:
            if (
                is_new_hydro
                and minimum_power_zone_ids is not None
                and zone.id not in minimum_power_zone_ids.get(column["group_id"], set())
            ):
                continue
            zone_number = str(zone.number).strip()
            equipment_label = f"{column['equipment_label']}_{zone_number}"
            source_column = _hydro_source_column(dataset, zone_number)
            expanded.append({
                **column,
                "key": f"{column['group_id']}@{zone.id}",
                "label": " ".join(part for part in (equipment_label, column["fuel_label"]) if part),
                "equipment_label": equipment_label,
                "source_column": source_column,
                "energy_zone_id": zone.id,
                "energy_zone_number": zone_number,
            })
    return expanded


def _collapse_fuel_equipment_columns(columns):
    result = []
    aggregates = {}
    for column in columns:
        family = _lcoe_equipment_group_family(column.get("equipment_label"))
        fuel = _normalized_fuel(column.get("fuel_label"))
        if column["category"] != "ТЭС" or not family or not fuel:
            result.append(column)
            continue

        aggregate_key = (family, fuel, column["availability"])
        aggregate = aggregates.get(aggregate_key)
        if aggregate is None:
            aggregate = {
                **column,
                "key": f"fuel-family:{family}:{fuel}:{column['availability']}",
                "group_columns": [],
            }
            aggregates[aggregate_key] = aggregate
            result.append(aggregate)
        aggregate["group_columns"].append(column)

    for aggregate in aggregates.values():
        group_columns = aggregate["group_columns"]
        family = _lcoe_equipment_group_family(group_columns[0].get("equipment_label"))
        display_label = _LCOE_EQUIPMENT_GROUP_DISPLAY_LABELS.get(family)
        aggregate["equipment_label"] = (
            display_label if len(group_columns) > 1 and display_label else group_columns[0]["equipment_label"]
        )
        type_labels = list(dict.fromkeys(column["type_label"] for column in group_columns))
        aggregate["label"] = " ".join((aggregate["equipment_label"], aggregate["fuel_label"]))
        if len(type_labels) > 1:
            aggregate["type_label"] = " / ".join(type_labels)
    return result


def _collapse_nuclear_columns(columns):
    result = []
    nuclear_columns = {}
    for column in columns:
        if column["category"] != "АЭС":
            result.append(column)
            continue

        type_label = column["type_label"]
        aggregate = nuclear_columns.get(type_label)
        if aggregate is None:
            aggregate = {
                **column,
                "key": f"nuclear-type:{_normalized_text(type_label)}",
                "label": type_label,
                "group_columns": [],
            }
            nuclear_columns[type_label] = aggregate
            result.append(aggregate)
        aggregate["group_columns"].append(column)
    return result


def _header_spans(columns, fields):
    headers = []
    for column in columns:
        label = tuple(column[field] for field in fields)
        if headers and headers[-1]["key"] == label:
            headers[-1]["colspan"] += 1
        else:
            header = {"key": label, "label": label[-1], "colspan": 1}
            headers.append(header)
    return headers


def _row_number_format(row, source_column):
    return row.get("formats", {}).get(str(source_column), "General") if source_column else "General"


def _is_average_price_row(row):
    return _normalized_text(row.get("indicator")).startswith("средняяцена")


def _parameter_match_key(row):
    indicator = _normalized_text(row.get("indicator"))
    if not indicator or indicator.isdigit() or _is_average_price_row(row):
        return None

    if indicator in {"продолжительностьстроительства", "продолжительностьреконструкции"}:
        indicator = "продолжительностьстроительстваиреконструкции"
    elif indicator.startswith("удельныеусловнопостоянныеэксплуатационныезатраты"):
        indicator = "удельныеусловнопостоянныеэксплуатационныезатраты"
    return indicator, _normalized_text(row.get("unit"))


def _parameter_rows_by_key(dataset):
    return {
        int(row["key"]): row
        for row in dataset["rows"]
        if row["type"] != "section"
    }


def _paired_parameter_rows():
    datasets = {"open": _DEFAULT_PARAMETERS, "closed": _MODERNIZATION_DEFAULT_PARAMETERS}
    rows_by_scenario = {scenario: _parameter_rows_by_key(dataset) for scenario, dataset in datasets.items()}
    rows_by_match_key = {scenario: {} for scenario in datasets}
    for scenario, rows in rows_by_scenario.items():
        for row in rows.values():
            match_key = _parameter_match_key(row)
            if match_key is not None:
                rows_by_match_key[scenario].setdefault(match_key, []).append(row)

    pairs = {}
    for match_key, open_rows in rows_by_match_key["open"].items():
        closed_rows = rows_by_match_key["closed"].get(match_key, [])
        if len(open_rows) == 1 and len(closed_rows) == 1:
            pairs[int(open_rows[0]["key"])] = closed_rows[0]
    return pairs


def _display_values_for_parameter_row(
    source_row, scenario, columns, overrides, *, include_source_values=False,
):
    display_values = {}
    source_values = {}
    source_row_id = int(source_row["key"])
    for column in columns:
        group_columns = column.get("group_columns", [column])
        for equipment_column in group_columns:
            if equipment_column["availability"] != scenario:
                continue
            group_id = int(equipment_column["group_id"])
            energy_zone_id = equipment_column.get("energy_zone_id")
            power_range = equipment_column.get("power_range", "") or ""
            legacy_column = equipment_column["source_column"]
            raw_value = source_row["values"].get(str(legacy_column["key"]), "") if legacy_column else ""
            legacy_power_ranges = ("gt150", "lt150") if not power_range and _normalized_text(
                equipment_column.get("equipment_label", "")
            ).startswith("пгу") else ()
            override_keys = [
                (source_row_id, group_id, energy_zone_id, power_range),
                (source_row_id, group_id, energy_zone_id, ""),
                *((source_row_id, group_id, energy_zone_id, legacy_range) for legacy_range in legacy_power_ranges),
                (source_row_id, group_id, None, power_range),
                (source_row_id, group_id, None, ""),
                *((source_row_id, group_id, None, legacy_range) for legacy_range in legacy_power_ranges),
            ]
            if legacy_column:
                legacy_column_id = int(legacy_column["key"])
                override_keys.extend((
                    (source_row_id, legacy_column_id, energy_zone_id, power_range),
                    (source_row_id, legacy_column_id, energy_zone_id, ""),
                    *((source_row_id, legacy_column_id, energy_zone_id, legacy_range) for legacy_range in legacy_power_ranges),
                    (source_row_id, legacy_column_id, None, power_range),
                    (source_row_id, legacy_column_id, None, ""),
                    *((source_row_id, legacy_column_id, None, legacy_range) for legacy_range in legacy_power_ranges),
                ))
            for override_key in override_keys:
                if override_key in overrides:
                    raw_value = overrides[override_key]
                    break
            source_values[equipment_column["key"]] = raw_value
            display_values[equipment_column["key"]] = _format_parameter_display_value(
                raw_value, _row_number_format(source_row, legacy_column["key"] if legacy_column else None)
            )
        if group_columns and group_columns[0]["availability"] == scenario:
            display_values[column["key"]] = display_values[group_columns[0]["key"]]
            source_values[column["key"]] = source_values[group_columns[0]["key"]]
    if include_source_values:
        return display_values, source_values
    return display_values


def _build_parameter_row(source_rows, scenario, columns, overrides, row=None):
    source_row = next(iter(source_rows.values()))
    result = dict(row or source_row)
    result["scenario"] = scenario
    result["source_rows"] = {name: str(source["key"]) for name, source in source_rows.items()}
    result["display_values"] = {}
    result["source_values"] = {}
    for row_scenario, scenario_row in source_rows.items():
        display_values, source_values = _display_values_for_parameter_row(
            scenario_row, row_scenario, columns, overrides, include_source_values=True,
        )
        result["display_values"].update(display_values)
        result["source_values"].update(source_values)
    result["key"] = str(source_row["key"])
    return result


def _capital_investment_rows(columns, overrides):
    open_rows = _parameter_rows_by_key(_DEFAULT_PARAMETERS)
    closed_rows = _parameter_rows_by_key(_MODERNIZATION_DEFAULT_PARAMETERS)
    rows = []

    open_capital_row = open_rows.get(1023)
    closed_capital_row = closed_rows.get(2049)
    capital_source_rows = {}
    if open_capital_row:
        capital_source_rows["open"] = open_capital_row
    if closed_capital_row:
        capital_source_rows["closed"] = closed_capital_row
    if capital_source_rows:
        rows.append(_build_parameter_row(
            capital_source_rows,
            "both",
            columns,
            overrides,
            row=open_capital_row or closed_capital_row,
        ))

    for key in (2048, 2050):
        source_row = closed_rows.get(key)
        if source_row:
            rows.append(_build_parameter_row({"closed": source_row}, "both", columns, overrides))

    rows.append({
        "key": "capital-distribution-section",
        "type": "section",
        "indicator": "в том числе их распределение по годам строительства/реконструкции:",
        "scenario": "both",
        "collapsible": True,
        "group_id": "capital-distribution",
    })
    closed_first_year = closed_rows.get(2052)
    for open_key in range(1025, 1037):
        open_row = open_rows.get(open_key)
        if not open_row:
            continue
        source_rows = {"open": open_row}
        if open_key == 1025 and closed_first_year:
            source_rows["closed"] = closed_first_year
        parameter_row = _build_parameter_row(source_rows, "both", columns, overrides, row=open_row)
        parameter_row["collapse_group"] = "capital-distribution"
        rows.append(parameter_row)

    return rows


def _populate_modernization_cost_row(rows, columns):
    modernization_row = next((row for row in rows if row["key"] == "1039"), None)
    if modernization_row is None:
        return

    investment_row = next((row for row in rows if row["key"] == "1023"), None)
    investment_rows = {"open": investment_row, "closed": investment_row}
    for scenario, source_row_key in (("open", "1039"), ("closed", "2055")):
        investment_row = investment_rows[scenario]
        if investment_row is None or source_row_key not in modernization_row["source_rows"].values():
            continue
        scenario_column_keys = {
            equipment_column["key"]
            for column in columns
            for equipment_column in column.get("group_columns", [column])
            if equipment_column["availability"] == scenario
        }
        scenario_column_keys.update(
            column["key"] for column in columns if column["availability"] == scenario
        )
        for column_key, raw_value in investment_row.get("source_values", {}).items():
            if column_key not in scenario_column_keys:
                continue
            if raw_value in (None, ""):
                modernization_row["source_values"][column_key] = ""
                modernization_row["display_values"][column_key] = ""
                continue
            try:
                value = Decimal(str(raw_value).strip().replace(",", ".")) * Decimal("0.6")
            except (InvalidOperation, ValueError):
                continue
            if not value.is_finite():
                continue
            raw_modernization_value = format(value.normalize(), "f")
            modernization_row["source_values"][column_key] = raw_modernization_value
            modernization_row["display_values"][column_key] = _format_parameter_display_value(
                raw_modernization_value, "0",
            )


def get_lcoe_calculation_parameters():
    """Return a grouped table with matching construction and modernization indicators combined."""
    equipment_columns = _equipment_group_columns()
    hydro_zones = _hydro_energy_zones()
    new_hydro_group_ids = {
        column["group_id"]
        for column in equipment_columns
        if column["category"] == "ГЭС"
        and _normalized_text(column["equipment_label"]) == "гэсновая"
    }
    minimum_power_zone_ids = None
    if new_hydro_group_ids:
        minimum_power_zone_ids = {
            group_id: {
                zone_id
                for (zone_id,) in _new_hydro_zone_ids_at_or_above_power(
                    group_id, _NEW_HYDRO_MINIMUM_POWER_MW
                ).all()
                if zone_id is not None
            }
            for group_id in new_hydro_group_ids
        }
    columns = _collapse_nuclear_columns(
        _collapse_fuel_equipment_columns(
            _expand_hydro_columns(equipment_columns, hydro_zones, minimum_power_zone_ids)
        )
    )
    version_id = get_current_db_version_id()
    query = LcoeCalculationParameter.query.filter(
        LcoeCalculationParameter.database_version_id == version_id
        if version_id is not None
        else LcoeCalculationParameter.database_version_id.is_(None)
    )
    overrides = {
        (
            item.source_row,
            item.source_column,
            getattr(item, "energy_zone_id", None),
            getattr(item, "power_range", "") or "",
        ): item.value
        for item in query.all()
    }

    paired_rows = _paired_parameter_rows()
    paired_open_keys = set(paired_rows)
    paired_closed_keys = {int(row["key"]) for row in paired_rows.values()}
    rows = []
    if paired_rows:
        rows.append({
            "key": "shared-parameters-section",
            "type": "section",
            "indicator": "Общие показатели – новое строительство и модернизация",
            "scenario": "both",
        })
        open_rows = _parameter_rows_by_key(_DEFAULT_PARAMETERS)
        for open_key, closed_row in paired_rows.items():
            if open_key == min(_FUEL_USE_ROWS):
                rows.append({
                    "key": "fuel-use-section",
                    "type": "section",
                    "indicator": "Удельный расход условного топлива",
                    "scenario": "both",
                })
            open_row = open_rows[open_key]
            row = _build_parameter_row(
                {"open": open_row, "closed": closed_row}, "both", columns, overrides, row=open_row
            )
            if _parameter_match_key(open_row) == ("продолжительностьстроительстваиреконструкции", "лет"):
                row["indicator"] = "Продолжительность строительства/реконструкции"
            rows.append(row)
        fuel_component_row = open_rows.get(_SHARED_FUEL_COMPONENT_ROW)
        if fuel_component_row:
            rows.append(_build_parameter_row(
                {"open": fuel_component_row}, "both", columns, overrides, row=fuel_component_row
            ))

    rows.extend(_capital_investment_rows(columns, overrides))

    for scenario, _scenario_label, dataset in _SCENARIOS:
        price_section_added = False
        price_group_id = f"{scenario}-average-prices"
        for source_row in dataset["rows"]:
            source_key = int(source_row["key"])
            capital_keys = _CAPITAL_OPEN_KEYS if scenario == "open" else _CAPITAL_CLOSED_KEYS
            if source_key in capital_keys:
                continue
            if source_row["type"] == "section":
                if scenario == "closed" and source_key == _MODERNIZATION_FUEL_SECTION:
                    continue
                rows.append({**source_row, "scenario": scenario})
                continue
            if (scenario == "open" and (source_key in paired_open_keys or source_key == _SHARED_FUEL_COMPONENT_ROW)) or (
                scenario == "closed" and source_key in paired_closed_keys
            ):
                continue
            is_average_price = _is_average_price_row(source_row)
            if is_average_price and not price_section_added:
                price_group = "новое строительство" if scenario == "open" else "модернизация"
                rows.append({
                    "key": f"{scenario}-average-prices-section",
                    "type": "section",
                    "indicator": f"Средние цены – {price_group}",
                    "scenario": scenario,
                    "collapsible": True,
                    "group_id": price_group_id,
                })
                price_section_added = True
            parameter_row = _build_parameter_row({scenario: source_row}, scenario, columns, overrides)
            if is_average_price:
                parameter_row["collapse_group"] = price_group_id
            rows.append(parameter_row)

    rows_by_key = {row["key"]: row for row in rows}
    rows = [rows_by_key[key] for key in _DISPLAYED_PARAMETER_ROW_ORDER]
    _populate_modernization_cost_row(rows, columns)

    return {
        "columns": columns,
        "source_columns": _DEFAULT_PARAMETERS["columns"],
        "category_headers": _header_spans(columns, ("category",)),
        "rows": rows,
        "footnotes": [
            parameters["footnote"] for _scenario, _label, parameters in _SCENARIOS
            if parameters.get("footnote")
        ],
    }


def _parameter_row(row_key):
    for scenario, _label, dataset in _SCENARIOS:
        for row in dataset["rows"]:
            if row["type"] != "section" and int(row["key"]) == int(row_key):
                return {**row, "scenario": scenario}
    return None


def _parameter_group(group_id):
    try:
        numeric_id = int(group_id)
    except (TypeError, ValueError):
        return None
    profile = equipment_group_technology_query().filter(
        EquipmentGroupTechnology.source_equipment_group_type_id == numeric_id
    ).first()
    return _equipment_group_profile_context(profile) if profile is not None else None


def _groups_can_share_value(groups):
    if len(groups) <= 1:
        return True

    categories = {_technology_category(group) for group in groups}
    availabilities = {_is_open_technology(group) for group in groups}
    if len(categories) != 1 or len(availabilities) != 1:
        return False

    category = next(iter(categories))
    if category == "АЭС":
        type_labels = {
            _normalized_text(group.tes_type or (group.station_type.name if group.station_type else ""))
            for group in groups
        }
        return len(type_labels) == 1

    if category == "ТЭС":
        families = {_lcoe_equipment_group_family(group.name) for group in groups}
        fuels = {_normalized_fuel(group.main_fuel_type) for group in groups}
        return len(families) == 1 and None not in families and len(fuels) == 1 and "" not in fuels

    return False


def save_lcoe_calculation_parameter(
    source_row, source_column, value, energy_zone_id=None, source_columns=None, power_range=None
):
    try:
        row_key = int(source_row)
        group_id = int(source_column)
        zone_id = int(energy_zone_id) if energy_zone_id not in (None, "") else None
        power_range = str(power_range or "").strip().casefold()
        if isinstance(source_columns, str):
            source_columns = [item for item in source_columns.split(",") if item]
        group_ids = list(dict.fromkeys(int(item) for item in (source_columns or [group_id])))
    except (TypeError, ValueError) as exc:
        raise ValueError("Не удалось определить редактируемую ячейку.") from exc
    if group_id not in group_ids or power_range not in {"", "lt150", "gt150"}:
        raise ValueError("Эта ячейка недоступна для редактирования.")

    row = _parameter_row(row_key)
    if row is None:
        raise ValueError("Эта ячейка недоступна для редактирования.")

    cell_value = "" if value is None else str(value)
    if len(cell_value) > 2000:
        raise ValueError("Значение ячейки не должно превышать 2000 символов.")

    groups = [_parameter_group(target_group_id) for target_group_id in group_ids]
    if not groups or any(group is None for group in groups) or not _groups_can_share_value(groups):
        raise ValueError("Эта ячейка недоступна для редактирования.")
    pgu_groups = [group for group in groups if _normalized_text(group.name).startswith("пгу")]
    if power_range and (len(groups) != 1 or len(pgu_groups) != 1):
        raise ValueError("Эта ячейка недоступна для редактирования.")
    if zone_id is not None and (
        any(_technology_category(group) != "ГЭС" for group in groups)
        or not any(zone.id == zone_id for zone in _hydro_energy_zones())
    ):
        raise ValueError("Эта ячейка недоступна для редактирования.")

    scenario = "open" if _is_open_technology(groups[0]) else "closed"
    if row.get("scenario") != scenario or any(
        ("open" if _is_open_technology(group) else "closed") != scenario for group in groups
    ):
        raise ValueError("Эта ячейка недоступна для редактирования.")

    version_id = get_current_db_version_id()
    for target_group_id in group_ids:
        query = LcoeCalculationParameter.query.filter_by(
            source_row=row_key,
            source_column=target_group_id,
            energy_zone_id=zone_id,
            power_range=power_range,
        )
        query = query.filter(
            LcoeCalculationParameter.database_version_id == version_id
            if version_id is not None
            else LcoeCalculationParameter.database_version_id.is_(None)
        )
        parameter = query.first()
        if parameter is None:
            parameter = LcoeCalculationParameter(
                source_row=row_key,
                source_column=target_group_id,
                energy_zone_id=zone_id,
                power_range=power_range,
                value=cell_value,
            )
            set_db_version_on_create(parameter)
            db.session.add(parameter)
        else:
            parameter.value = cell_value

    db.session.commit()

    dataset = _DEFAULT_PARAMETERS if scenario == "open" else _MODERNIZATION_DEFAULT_PARAMETERS
    legacy_column = _source_column_for_group(dataset, groups[0], power_range=power_range or None)
    return {
        "value": cell_value,
        "display_value": _format_parameter_display_value(
            cell_value, _row_number_format(row, legacy_column["key"] if legacy_column else None)
        ),
    }
