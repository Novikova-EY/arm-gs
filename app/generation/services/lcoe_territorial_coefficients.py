import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from app.extensions import db
from app.common.services.database_version_filter import (
    apply_version_filter,
    get_current_db_version_id,
    set_db_version_on_create,
)
from app.generation.models.lcoe_territorial_coefficient_model import LcoeTerritorialCoefficient
from app.refdata.models.energy_systems.energy_zone_model import EnergyZone
from app.refdata.models.territories.regional_district_model import RegionalDistrict

DEFAULT_COEFFICIENT = Decimal("1.000")
COEFFICIENT_QUANTUM = Decimal("0.001")
_DEFAULTS_PATH = Path(__file__).resolve().parents[1] / "data" / "lcoe_territorial_coefficients_defaults.json"
with _DEFAULTS_PATH.open(encoding="utf-8") as defaults_file:
    _INITIAL_COEFFICIENTS = json.load(defaults_file)


def parse_coefficient(raw_value):
    """Проверяет и приводит значение территориального коэффициента к точности 0,001."""
    normalized = (raw_value or "").strip().replace(",", ".")
    if not normalized:
        raise ValueError("Коэффициент не может быть пустым.")

    try:
        value = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError("Введите числовое значение коэффициента.") from exc

    if not value.is_finite() or value < 0:
        raise ValueError("Коэффициент должен быть неотрицательным числом.")
    if value.as_tuple().exponent < -3:
        raise ValueError("Допускается не более трех знаков после запятой.")
    if value >= Decimal("1000000000"):
        raise ValueError("Значение коэффициента слишком велико.")
    return value.quantize(COEFFICIENT_QUANTUM)


def parse_submitted_coefficients(submitted_values, district_ids):
    parsed_values = {}
    for district_id in district_ids:
        gas_value = submitted_values.get(f"coefficients[{district_id}][gas]")
        coal_value = submitted_values.get(f"coefficients[{district_id}][coal]")
        if gas_value is None or coal_value is None:
            raise ValueError("Не удалось получить коэффициенты для всех территорий. Обновите страницу.")
        parsed_values[district_id] = {
            "gas": parse_coefficient(gas_value),
            "coal": parse_coefficient(coal_value),
        }
    return parsed_values


def _coefficient_values(district, saved_coefficients):
    if saved_coefficients is not None:
        return saved_coefficients.gas_coefficient, saved_coefficients.coal_coefficient

    values = _INITIAL_COEFFICIENTS.get(district.name_full) or _INITIAL_COEFFICIENTS.get(district.name)
    if values is None:
        return DEFAULT_COEFFICIENT, DEFAULT_COEFFICIENT
    return Decimal(values[0]), Decimal(values[1])


def _zone_averages(rows):
    totals = {}
    for row in rows:
        zone_id = row["district"].id_energy_zone
        aggregate = totals.setdefault(zone_id, {"gas": Decimal("0"), "coal": Decimal("0"), "count": 0})
        aggregate["gas"] += row["gas_coefficient"]
        aggregate["coal"] += row["coal_coefficient"]
        aggregate["count"] += 1

    averages = {}
    for zone_id, aggregate in totals.items():
        count = Decimal(aggregate["count"])
        averages[zone_id] = {
            "gas": (aggregate["gas"] / count).quantize(COEFFICIENT_QUANTUM, rounding=ROUND_HALF_UP),
            "coal": (aggregate["coal"] / count).quantize(COEFFICIENT_QUANTUM, rounding=ROUND_HALF_UP),
        }
    return averages


def _energy_zone_sort_key(district):
    zone = district.energy_zone
    number = str(zone.number).strip()
    try:
        number_key = (0, Decimal(number))
    except InvalidOperation:
        number_key = (1, number.casefold())
    return (*number_key, zone.name.casefold(), (district.name or "").casefold())


def get_lcoe_territorial_coefficient_rows():
    districts = (
        apply_version_filter(RegionalDistrict.query, RegionalDistrict)
        .join(EnergyZone, RegionalDistrict.id_energy_zone == EnergyZone.id)
        .filter(RegionalDistrict.id_energy_zone.isnot(None))
    )
    districts = apply_version_filter(districts, EnergyZone)
    districts = districts.order_by(EnergyZone.number, EnergyZone.name, RegionalDistrict.name)
    district_list = sorted(districts.all(), key=_energy_zone_sort_key)

    version_id = get_current_db_version_id()
    coefficients = LcoeTerritorialCoefficient.query.filter(
        LcoeTerritorialCoefficient.database_version_id == version_id
        if version_id is not None
        else LcoeTerritorialCoefficient.database_version_id.is_(None)
    ).all()
    coefficient_by_district = {item.regional_district_id: item for item in coefficients}
    rows = []
    for district in district_list:
        gas_coefficient, coal_coefficient = _coefficient_values(
            district, coefficient_by_district.get(district.id)
        )
        rows.append({
            "district": district,
            "gas_coefficient": gas_coefficient,
            "coal_coefficient": coal_coefficient,
        })

    averages_by_zone = _zone_averages(rows)
    groups = []
    for row in rows:
        district = row["district"]
        averages = averages_by_zone[district.id_energy_zone]
        row["gas_average"] = averages["gas"]
        row["coal_average"] = averages["coal"]
        if not groups or groups[-1]["energy_zone"].id != district.energy_zone.id:
            groups.append({
                "energy_zone": district.energy_zone,
                "gas_average": averages["gas"],
                "coal_average": averages["coal"],
                "rows": [],
            })
        groups[-1]["rows"].append(row)
    return groups


def get_lcoe_territorial_filter_options(groups):
    options = {
        key: []
        for key in (
            "zone_number",
            "zone_name",
            "district_name",
            "gas_coefficient",
            "coal_coefficient",
            "gas_average",
            "coal_average",
        )
    }
    seen_values = {key: set() for key in options}

    def add_option(key, value):
        value = str(value)
        if value in seen_values[key]:
            return
        seen_values[key].add(value)
        options[key].append({"value": value, "label": value})

    for group in groups:
        add_option("zone_number", group["energy_zone"].number)
        add_option("zone_name", group["energy_zone"].name)
        add_option("gas_average", _format_coefficient(group["gas_average"]))
        add_option("coal_average", _format_coefficient(group["coal_average"]))
        for row in group["rows"]:
            add_option("district_name", row["district"].name_full or row["district"].name)
            add_option("gas_coefficient", _format_coefficient(row["gas_coefficient"]))
            add_option("coal_coefficient", _format_coefficient(row["coal_coefficient"]))
    return options


def save_lcoe_territorial_coefficient(regional_district_id, field, raw_value):
    if field not in {"gas", "coal"}:
        raise ValueError("Неизвестный вид коэффициента.")
    try:
        district_id = int(regional_district_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("Не удалось определить субъект Российской Федерации.") from exc

    district_query = (
        apply_version_filter(RegionalDistrict.query, RegionalDistrict)
        .join(EnergyZone, RegionalDistrict.id_energy_zone == EnergyZone.id)
        .filter(RegionalDistrict.id == district_id)
    )
    district_query = apply_version_filter(district_query, EnergyZone)
    district = district_query.first()
    if district is None:
        raise ValueError("Субъект не найден в текущей версии справочника.")

    value = parse_coefficient(raw_value)
    version_id = get_current_db_version_id()
    coefficient_query = LcoeTerritorialCoefficient.query.filter_by(
        regional_district_id=district.id
    )
    coefficient_query = coefficient_query.filter(
        LcoeTerritorialCoefficient.database_version_id == version_id
        if version_id is not None
        else LcoeTerritorialCoefficient.database_version_id.is_(None)
    )
    saved_coefficients = coefficient_query.first()

    gas_coefficient, coal_coefficient = _coefficient_values(district, saved_coefficients)
    if field == "gas":
        gas_coefficient = value
    else:
        coal_coefficient = value

    if saved_coefficients is None:
        saved_coefficients = LcoeTerritorialCoefficient(
            regional_district_id=district.id,
            gas_coefficient=gas_coefficient,
            coal_coefficient=coal_coefficient,
        )
        set_db_version_on_create(saved_coefficients)
        db.session.add(saved_coefficients)
    else:
        saved_coefficients.gas_coefficient = gas_coefficient
        saved_coefficients.coal_coefficient = coal_coefficient
    db.session.commit()

    zone_group = next(
        group for group in get_lcoe_territorial_coefficient_rows()
        if group["energy_zone"].id == district.id_energy_zone
    )
    return {
        "value": _format_coefficient(value),
        "gas_average": _format_coefficient(zone_group["gas_average"]),
        "coal_average": _format_coefficient(zone_group["coal_average"]),
    }


def _format_coefficient(value):
    return f"{value:.3f}".replace(".", ",")


def save_lcoe_territorial_coefficients(submitted_values):
    districts = (
        apply_version_filter(RegionalDistrict.query, RegionalDistrict)
        .join(EnergyZone, RegionalDistrict.id_energy_zone == EnergyZone.id)
        .filter(RegionalDistrict.id_energy_zone.isnot(None))
    )
    districts = apply_version_filter(districts, EnergyZone)
    current_districts = districts.all()
    district_ids = {district.id for district in current_districts}

    parsed_values = parse_submitted_coefficients(submitted_values, district_ids)

    version_id = get_current_db_version_id()
    existing = LcoeTerritorialCoefficient.query.filter(
        LcoeTerritorialCoefficient.database_version_id == version_id
        if version_id is not None
        else LcoeTerritorialCoefficient.database_version_id.is_(None)
    ).all()
    coefficient_by_district = {item.regional_district_id: item for item in existing}

    for district_id, coefficient_values in parsed_values.items():
        item = coefficient_by_district.get(district_id)
        if item is None:
            item = LcoeTerritorialCoefficient(
                regional_district_id=district_id,
                gas_coefficient=coefficient_values["gas"],
                coal_coefficient=coefficient_values["coal"],
            )
            set_db_version_on_create(item)
            db.session.add(item)
        else:
            item.gas_coefficient = coefficient_values["gas"]
            item.coal_coefficient = coefficient_values["coal"]

    db.session.commit()
