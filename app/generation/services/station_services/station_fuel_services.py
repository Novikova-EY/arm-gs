"""Определение основного вида топлива электростанции по группам оборудования."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation

from app.common.services.database_version_filter import filter_by_explicit_db_version
from app.extensions import db
from app.fuel.models.fue_equipment_group_fuel_param_model import EquipmentGroupFuelParam
from app.fuel.models.fue_equipment_group_extra_fuel_param_model import (
    EquipmentGroupExtraFuelParam,
)
from app.fuel.services.equipment_groups.equipment_group_extra_fuel_params_services import (
    EQUIPMENT_GROUP_DETAILS_EXTRA_ATTRS,
    EXTRA_FUEL_PARAM_LABELS,
)
from app.fuel.services.equipment_groups.equipment_group_fuel_params_services import (
    FUEL_PARAM_LABELS,
)
from app.refdata.models.fuels.fuel_model import Fuel


TES_TYPE_BY_VED = {1: "КЭС", 2: "ТЭЦ", 3: "ТЭЦ", 4: "КЭС"}


FUEL_TYPE_ATTRS = (
    "gaz",
    "isk_gaz",
    "mazut",
    "torf",
    "slan",
    "proch",
    "ugol",
    "don",
    "podm",
    "pech",
    "arkt",
    "kuzn",
    "ural",
    "bashk",
    "kazah",
    "kan",
    "tung",
    "irkut",
    "hak",
    "tuv",
    "bur",
    "chit",
    "yakut",
    "amur",
    "urg",
    "ushum",
    "prim",
    "mag",
    "chukot",
    "kamch",
    "sah",
)


def _fuel_totals_by_year(fuel_param_rows, start_year, end_year, fuel_attrs):
    totals_by_year = defaultdict(lambda: defaultdict(Decimal))
    for row in fuel_param_rows:
        year = getattr(row, "year_number", None)
        if year is None or year < start_year or year > end_year:
            continue
        for attr in fuel_attrs:
            raw_value = getattr(row, attr, None)
            if raw_value is None:
                continue
            try:
                value = Decimal(str(raw_value))
            except (InvalidOperation, TypeError, ValueError):
                continue
            if value.is_finite():
                totals_by_year[year][attr] += value
    return totals_by_year


def _select_fuel_attr(fuel_totals, fuel_attrs):
    if not fuel_attrs:
        return None
    selected_attr = max(
        fuel_attrs,
        key=lambda attr: fuel_totals.get(attr, Decimal(0)),
    )
    return (
        selected_attr
        if fuel_totals.get(selected_attr, Decimal(0)) > 0
        else None
    )


def select_fuel_attr_by_year(
    fuel_param_rows,
    start_year: int,
    end_year: int,
    fuel_type_attrs=FUEL_TYPE_ATTRS,
) -> dict[int, str | None]:
    """Выбирает атрибут топлива с наибольшей суммой для каждого года."""
    totals_by_year = _fuel_totals_by_year(
        fuel_param_rows, start_year, end_year, fuel_type_attrs
    )
    return {
        year: _select_fuel_attr(totals_by_year.get(year, {}), fuel_type_attrs)
        for year in range(start_year, end_year + 1)
    }


def select_main_fuel_by_year(
    fuel_param_rows,
    start_year: int,
    end_year: int,
    fuel_type_attrs=FUEL_TYPE_ATTRS,
    fuel_labels=FUEL_PARAM_LABELS,
) -> dict[int, str | None]:
    """Выбирает подпись топлива с наибольшей суммой для каждого года."""
    selected_attrs = select_fuel_attr_by_year(
        fuel_param_rows, start_year, end_year, fuel_type_attrs
    )
    return {
        year: fuel_labels[attr] if attr is not None else None
        for year, attr in selected_attrs.items()
    }


def select_tes_type_by_year(fuel_param_rows, start_year: int, end_year: int):
    """Преобразует VED карточки группы в тип ТЭС отдельно для каждого года."""
    types_by_year = defaultdict(set)
    for row in fuel_param_rows:
        year = getattr(row, "year_number", None)
        if year is None or year < start_year or year > end_year:
            continue
        try:
            ved = int(getattr(row, "ved", None))
        except (TypeError, ValueError):
            continue
        tes_type = TES_TYPE_BY_VED.get(ved)
        if tes_type:
            types_by_year[year].add(tes_type)

    return {
        year: next(iter(types_by_year[year])) if len(types_by_year[year]) == 1 else None
        for year in range(start_year, end_year + 1)
    }


def _group_fuel_param_rows(model, equipment_group_ids, start_year, end_year, version_id):
    group_ids = sorted({group_id for group_id in equipment_group_ids if group_id is not None})
    if not group_ids:
        return []
    query = model.query.filter(
        model.equipment_group_id.in_(group_ids),
        model.year_number.between(start_year, end_year),
    )
    return filter_by_explicit_db_version(query, model, version_id).all()


def get_equipment_group_tes_type_by_year(
    equipment_group_ids, start_year: int, end_year: int, version_id: int | None
) -> dict[int, str | None]:
    """Загружает годовой тип ТЭС из VED основных параметров группы."""
    rows = _group_fuel_param_rows(
        EquipmentGroupFuelParam, equipment_group_ids, start_year, end_year, version_id
    )
    return select_tes_type_by_year(rows, start_year, end_year)


_EXTRA_FUEL_PARAM_SKIP_COLS = frozenset(
    {
        "id",
        "equipment_group_id",
        "year_number",
        "name",
        "numb1",
        "numb1120",
        "database_version_id",
        "created_at",
        "updated_at",
    }
)


def _fuel_records_for_version(version_id: int | None) -> list[Fuel]:
    fuel_query = filter_by_explicit_db_version(Fuel.query, Fuel, version_id)
    return fuel_query.all()


def select_equipment_group_fuels_by_year(
    fuel_param_rows,
    extra_fuel_param_rows,
    start_year: int,
    end_year: int,
    fuel_records: list[Fuel],
) -> tuple[dict[int, str | None], dict[int, str | None]]:
    """Выбирает основной вид первого уровня и подвид непосредственно под ним."""
    fuel_records_by_nazvl = {
        str(fuel.nazvl).strip().casefold(): fuel
        for fuel in fuel_records
        if fuel.nazvl
    }
    main_attrs = {attr.casefold() for attr in FUEL_TYPE_ATTRS}
    extra_attrs = tuple(
        sorted(
            column.name
            for column in EquipmentGroupExtraFuelParam.__table__.columns
            if column.name not in _EXTRA_FUEL_PARAM_SKIP_COLS
            and column.name.casefold() in fuel_records_by_nazvl
            and column.name.casefold() not in main_attrs
        )
    )
    fuel_attrs = (*FUEL_TYPE_ATTRS, *extra_attrs)
    attr_by_nazvl = {attr.casefold(): attr for attr in fuel_attrs}
    children_by_parent_id = defaultdict(list)
    for fuel in fuel_records:
        if fuel.parent_id is not None:
            children_by_parent_id[int(fuel.parent_id)].append(fuel)

    total_root = next(
        (
            fuel
            for fuel in fuel_records
            if fuel.parent_id is None
            and (fuel.name or "").strip().casefold() == "всего"
        ),
        None,
    )
    first_level_fuels = (
        children_by_parent_id.get(int(total_root.id), [])
        if total_root is not None and total_root.id is not None
        else []
    )
    first_level_attrs = [
        attr_by_nazvl[fuel.nazvl.strip().casefold()]
        for fuel in first_level_fuels
        if fuel.nazvl and fuel.nazvl.strip().casefold() in attr_by_nazvl
    ]
    fuel_attrs_order = {attr.casefold(): index for index, attr in enumerate(fuel_attrs)}
    first_level_attrs.sort(key=lambda attr: fuel_attrs_order[attr.casefold()])

    subtype_attrs_by_main = {}
    for main_fuel in first_level_fuels:
        if not main_fuel.nazvl:
            continue
        main_attr = attr_by_nazvl.get(main_fuel.nazvl.strip().casefold())
        if main_attr is None:
            continue
        subtype_attrs = [
            attr_by_nazvl[subtype.nazvl.strip().casefold()]
            for subtype in children_by_parent_id.get(int(main_fuel.id), [])
            if subtype.nazvl
            and subtype.nazvl.strip().casefold() in attr_by_nazvl
        ]
        subtype_attrs.sort(key=lambda attr: fuel_attrs_order[attr.casefold()])
        subtype_attrs_by_main[main_attr.casefold()] = subtype_attrs

    totals_by_year = _fuel_totals_by_year(
        [*fuel_param_rows, *extra_fuel_param_rows],
        start_year,
        end_year,
        fuel_attrs,
    )
    selected_main_attrs = {
        year: _select_fuel_attr(
            totals_by_year.get(year, {}), first_level_attrs
        )
        for year in range(start_year, end_year + 1)
    }

    main_by_year = {}
    subtype_by_year = {}
    for year, main_attr in selected_main_attrs.items():
        if main_attr is None:
            main_by_year[year] = None
            subtype_by_year[year] = None
            continue

        main_fuel = fuel_records_by_nazvl.get(main_attr.casefold())
        main_name = (main_fuel.name or "").strip() if main_fuel else ""
        main_by_year[year] = main_name or FUEL_PARAM_LABELS.get(main_attr, main_attr)

        subtype_attrs = subtype_attrs_by_main.get(main_attr.casefold(), [])
        subtype_attr = _select_fuel_attr(
            totals_by_year.get(year, {}), subtype_attrs
        )
        subtype_fuel = (
            fuel_records_by_nazvl.get(subtype_attr.casefold())
            if subtype_attr is not None
            else None
        )
        subtype_name = (subtype_fuel.name or "").strip() if subtype_fuel else ""
        subtype_by_year[year] = (
            subtype_name
            or (
                FUEL_PARAM_LABELS.get(
                    subtype_attr,
                    EXTRA_FUEL_PARAM_LABELS.get(subtype_attr, subtype_attr),
                )
                if subtype_attr is not None
                else None
            )
        )

    return main_by_year, subtype_by_year


def get_equipment_group_fuels_by_year(
    equipment_group_ids, start_year: int, end_year: int, version_id: int | None
) -> tuple[dict[int, str | None], dict[int, str | None]]:
    """Загружает основные и дополнительные параметры связанных групп и выбирает пару видов топлива."""
    fuel_rows = _group_fuel_param_rows(
        EquipmentGroupFuelParam, equipment_group_ids, start_year, end_year, version_id
    )
    extra_rows = _group_fuel_param_rows(
        EquipmentGroupExtraFuelParam,
        equipment_group_ids,
        start_year,
        end_year,
        version_id,
    )
    return select_equipment_group_fuels_by_year(
        fuel_rows,
        extra_rows,
        start_year,
        end_year,
        _fuel_records_for_version(version_id),
    )


def get_station_main_fuel_by_year(
    equipment_group_ids, start_year: int, end_year: int, version_id: int | None
) -> dict[int, str | None]:
    """Совместимая обертка, возвращает основной вид первого уровня."""
    return get_equipment_group_fuels_by_year(
        equipment_group_ids, start_year, end_year, version_id
    )[0]


def get_station_extra_fuel_by_year(
    equipment_group_ids, start_year: int, end_year: int, version_id: int | None
) -> dict[int, str | None]:
    """Совместимая обертка, возвращает подвид на уровень ниже основного."""
    return get_equipment_group_fuels_by_year(
        equipment_group_ids, start_year, end_year, version_id
    )[1]
