"""Сборка JSON-выгрузки tesfuel_info для зоны ЕЭС России."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable

DATASET = "tesfuel_info"
DATASET_COMMENT = (
    "Java: обрабатываю только зона=ЕЭС России. 'прочее топливо' - всегда с учетом ТОРФА., "
    "'прочее: торф' - только торф"
)
ZONE_NAME = "ЕЭС России"
ZONE_EXTERNAL_CODE = "–"

# Поля выгрузки в исходном порядке. Источник - атрибут FuelParam или ExtraFuelParam.
_FIELD_SOURCES: tuple[tuple[str, str | tuple[str, ...] | None, str], ...] = (
    ("Производство эл. энергии на ТЭС, млн кВт∙ч (всего)", "e", "fuel"),
    ("Производство эл. энергии на ТЭС, млн кВт∙ч (уголь)", "generation_ugol", "generation_by_fuel"),
    ("Производство эл. энергии на ТЭС, млн кВт∙ч (газ)", "generation_gaz", "generation_by_fuel"),
    ("Отпуск тепловой энергии от ТЭС и котельных, тыс. Гкал (всего)", "q", "fuel"),
    ("Отпуск тепловой энергии от ТЭС и котельных, тыс. Гкал (ТЭС)", "q_tes", "fuel"),
    ("Потребность ТЭС и кот. в топл., тыс. т у.т. (всего)", "b", "fuel"),
    ("Потребность ТЭС и кот. в топл., тыс. т у.т. (газ)", "gaz", "fuel"),
    ("Потребность ТЭС и кот. в топл., тыс. т у.т. (нефтетопливо)", "mazut", "fuel"),
    ("Потребность ТЭС и кот. в топл., тыс. т у.т. (уголь)", "ugol", "fuel"),
    ("Потребность ТЭС и кот. в топл., тыс. т у.т. (прочее топливо)", ("proch", "torf"), "fuel_sum"),
    ("Потребность ТЭС и кот. в топл., тыс. т у.т. (прочее: торф)", "torf", "fuel"),
    ("Потребность ТЭС и кот. в топл., тыс. % (всего)", "b", "fuel_percent"),
    ("Потребность ТЭС и кот. в топл., тыс. % (газ)", "gaz", "fuel_percent"),
    ("Потребность ТЭС и кот. в топл., тыс. % (нефтетопливо)", "mazut", "fuel_percent"),
    ("Потребность ТЭС и кот. в топл., тыс. % (уголь)", "ugol", "fuel_percent"),
    ("Потребность ТЭС и кот. в топл., тыс. % (прочее топливо)", ("proch", "torf"), "fuel_percent_sum"),
    ("Потребность ТЭС в орг.топл., тыс. т у.т. (всего)", ("eust", "tust"), "fuel_sum"),
    ("Потребность ТЭС в орг.топл., тыс. т у.т. (на электроэнергию)", "eust", "fuel"),
    ("Потребность ТЭС в орг.топл., тыс. т у.т. (на теплоэнергию)", "tust", "fuel"),
    ("Потребность ТЭС в орг.топл., % (всего)", ("eust", "tust"), "org_percent_total"),
    ("Потребность ТЭС в орг.топл., % (на электроэнергию)", "eust", "org_percent"),
    ("Потребность ТЭС в орг.топл., % (на теплоэнергию)", "tust", "org_percent"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (всего)", ("eust", "tust"), "fuel_sum"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (газ ест.)", "gaz_prir", "extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (газ попутн.)", "gazpp", "extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (нефтетопливо)", ("disel", "maztop", "gtt", "nft_proch"), "extra_sum"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (торф)", "torf", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (прочее топливо)", ("inoe", "tvproch"), "extra_sum"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (газ искусств.)", ("isk_gaz", "prochgaz", "szh_gaz"), "extra_sum"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (уголь)", "ugol", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Донецкий", "don", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Подмосковный", "podm", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Печорский", "pech", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Кузнецкий", ("kuzn", "kuzngd", "kuznt", "kuznss", "kuznun"), "basin_sum"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Челябинский", "chel", "extra_or_fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Южно-Уральский", "ural", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Канско-Ачинский", "kan", "fuel_or_extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Тунгусский", ("tung", "tugn"), "basin_sum"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Минусинский", "hak", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Тувинской", "tuv", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Иркутский", "irkut", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Забайкалье", "chit", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Южно-Якутский", "yakut", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Зырянский", "zyryan", "extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Амуро-Зейская", "amur", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Гербикано-Огоджинская", "ogodj", "extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Бикино-Уссурийский", "bikin", "extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Ханкайский", "hankai", "extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Буреинский", "bur", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Иньяли-Дебинская", "neru", "extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Анадырская", "anad", "extra"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Сахалинский", "sah", "fuel"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. угли Казахстан", "kazah", "fuel"),
)

FIELD_NAMES = tuple(name for name, _source, _kind in _FIELD_SOURCES)


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _sum_values(values: Iterable[Any]) -> Decimal | None:
    total = Decimal(0)
    has_value = False
    for value in values:
        number = _decimal(value)
        if number is not None:
            total += number
            has_value = True
    return total if has_value else None


def _ratio(numerator: Decimal | None, denominator: Decimal | None) -> Decimal | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator * Decimal(100) / denominator


def _field_value(
    name: str,
    source: str | tuple[str, ...] | None,
    kind: str,
    fuel_values: dict[str, Decimal],
    extra_values: dict[str, Decimal],
) -> Decimal | None:
    if kind == "generation_by_fuel":
        return fuel_values.get(source)  # type: ignore[arg-type]
    if kind == "fuel_percent":
        return _ratio(fuel_values.get(source), fuel_values.get("b"))  # type: ignore[arg-type]
    if kind == "fuel_percent_sum":
        return _ratio(_sum_values(fuel_values.get(attr) for attr in source), fuel_values.get("b"))  # type: ignore[arg-type]
    if kind == "org_percent_total":
        total = _sum_values(fuel_values.get(attr) for attr in source)  # type: ignore[arg-type]
        return _ratio(total, total)
    if kind == "org_percent":
        total = _sum_values((fuel_values.get("eust"), fuel_values.get("tust")))
        return _ratio(fuel_values.get(source), total)  # type: ignore[arg-type]
    if kind == "fuel_sum":
        return _sum_values(fuel_values.get(attr) for attr in source)  # type: ignore[arg-type]
    if kind == "extra_sum":
        return _sum_values(extra_values.get(attr) for attr in source)  # type: ignore[arg-type]
    if kind == "basin_sum":
        regular = [fuel_values.get(attr) for attr in source if attr in fuel_values]  # type: ignore[union-attr]
        extras = [extra_values.get(attr) for attr in source if attr in extra_values]  # type: ignore[union-attr]
        return _sum_values(regular or extras)
    if kind == "extra_or_fuel":
        value = extra_values.get(source)  # type: ignore[arg-type]
        return value if value is not None else fuel_values.get(source)  # type: ignore[arg-type]
    if kind == "fuel_or_extra":
        value = fuel_values.get(source)  # type: ignore[arg-type]
        return value if value is not None else extra_values.get(source)  # type: ignore[arg-type]
    if kind == "extra":
        return extra_values.get(source)  # type: ignore[arg-type]
    if kind == "fuel":
        return fuel_values.get(source)  # type: ignore[arg-type]
    return None


def _is_boiler_group(equipment_group: Any) -> bool:
    """FuelParam rows for standalone boiler houses are identified by their group names."""
    return any(
        "котельн" in str(getattr(equipment_group, attr, None) or "").casefold()
        for attr in ("name", "name_ext")
    )


def _json_number(value: Decimal | None, rounding_digits: int) -> int | float | None:
    if value is None:
        return None
    if rounding_digits == -1:
        value = value.quantize(Decimal(1), rounding=ROUND_HALF_UP)
    elif rounding_digits > 0:
        quantum = Decimal(1).scaleb(-rounding_digits)
        value = value.quantize(quantum, rounding=ROUND_HALF_UP)
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def build_tesfuel_info_document(
    *,
    start_year: int,
    end_year: int,
    fuel_rows: Iterable[tuple[Any, Any]],
    extra_rows: Iterable[Any] = (),
    ees_type_ids: set[int] | None = None,
    database_version_id: int | None = None,
    rounding_digits: int = 1,
) -> dict[str, Any]:
    """Формирует документ для интервала и заранее отфильтрованных данных ЕЭС России."""
    from app.fuel.services.equipment_groups.composite_station_semantics import (
        fuel_param_row_participates,
    )
    from app.fuel.services.main_fuel_services import main_fuel
    from app.fuel.services.equipment_groups.composite_hierarchy_enrich_services import (
        resolve_composite_parents_by_numb,
        territorial_ids_for_equipment_group,
    )

    fuel_by_year: dict[int, dict[str, Decimal]] = defaultdict(dict)
    groups_by_year: dict[int, set[int]] = defaultdict(set)
    fuel_rows = list(fuel_rows)
    parent_by_numb = resolve_composite_parents_by_numb(
        fuel_rows, database_version_id=database_version_id
    )

    def add(target: dict[str, Decimal], attr: str, value: Any) -> None:
        number = _decimal(value)
        if number is not None:
            target[attr] = target.get(attr, Decimal(0)) + number

    for equipment_group, param in fuel_rows:
        try:
            year = int(getattr(param, "year_number", 0))
        except (TypeError, ValueError):
            continue
        if not start_year <= year <= end_year or not fuel_param_row_participates(param):
            continue
        est_id, _ues_id, _res_id = territorial_ids_for_equipment_group(
            equipment_group, parent_by_numb
        )
        if ees_type_ids is not None and est_id not in ees_type_ids:
            continue
        values = fuel_by_year[year]
        for attr in ("e", "q", "b", "gaz", "mazut", "ugol", "proch", "torf", "eust", "tust", "don", "podm", "pech", "kuzn", "ural", "kan", "tung", "hak", "tuv", "irkut", "chit", "yakut", "amur", "bur", "sah", "kazah"):
            add(values, attr, getattr(param, attr, None))

        if not _is_boiler_group(equipment_group):
            add(values, "q_tes", getattr(param, "q", None))

        if not _is_boiler_group(equipment_group):
            electricity = _decimal(getattr(param, "e", None))
            fuel_type = main_fuel(param)
            if electricity is not None and electricity != 0 and fuel_type is not None:
                values.setdefault("generation_ugol", Decimal(0))
                values.setdefault("generation_gaz", Decimal(0))
                if fuel_type == "UGOL":
                    add(values, "generation_ugol", electricity)
                elif fuel_type == "GAZ":
                    add(values, "generation_gaz", electricity)
        if getattr(equipment_group, "id", None) is not None:
            groups_by_year[year].add(int(equipment_group.id))

    extra_by_year: dict[int, dict[str, Decimal]] = defaultdict(dict)
    for extra in extra_rows:
        try:
            year = int(getattr(extra, "year_number", 0))
        except (TypeError, ValueError):
            continue
        if year not in groups_by_year or getattr(extra, "equipment_group_id", None) not in groups_by_year[year]:
            continue
        for attr in ("gaz_prir", "gazpp", "disel", "maztop", "gtt", "nft_proch", "inoe", "tvproch", "isk_gaz", "prochgaz", "szh_gaz", "kuzngd", "kuznt", "kuznss", "kuznun", "tugn", "zyryan", "chel", "ogodj", "bikin", "hankai", "neru", "anad", "kansk"):
            add(extra_by_year[year], attr, getattr(extra, attr, None))

    rows: list[dict[str, Any]] = []
    for year in range(int(start_year), int(end_year) + 1):
        fuel_values = fuel_by_year.get(year, {})
        extra_values = extra_by_year.get(year, {})
        output: dict[str, Any] = {
            "Год": year,
            "Название зоны для инф.топлива": ZONE_NAME,
        }
        for name, source, kind in _FIELD_SOURCES:
            value = _field_value(name, source, kind, fuel_values, extra_values)
            output[name] = _json_number(value, rounding_digits)
        output["external_code"] = ZONE_EXTERNAL_CODE
        rows.append(output)

    from app.api.services.exchange_common_services import dataset_envelope

    return dataset_envelope(
        DATASET,
        database_version=database_version_id,
        version_number=None,
        comment=DATASET_COMMENT,
        rows=rows,
    )
