"""Сервисный модуль: Типы групп оборудования."""

import uuid
from collections import defaultdict

from app.extensions import db
from sqlalchemy import func as sa_func, or_, text
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.exc import IntegrityError
import pandas as pd
from io import BytesIO 
from config import SCHEMA_REFDATA
        
# Модели
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    EquipmentGroupType,
    TECHNOLOGY_BLOCK_TYPES,
    POWER_PLANT_TYPES,
    MAIN_FUEL_TYPES,
)
from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (
    EquipmentGroupTechnology,
)
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import TechnologyAvailability
from app.generation.models.machine.machine_model import Machine
from app.fuel.models.external_mapping.fue_em_equipment_group_model import (
    EquipmentGroupExternalMapping,
)
from app.fuel.models.fue_equipment_group_set_model import EquipmentGroupSet
from app.fuel.models.fue_equipment_group_set_station_model import EquipmentGroupSetStation

# Сервисы
from app.common.services.get_services.refdata_for_stations.technologies.technology_availability_get_services import (
    get_technology_availability_name,
)
from app.common.services.help_services import (
    _dash,
    _to_int_or_none,
)
from app.common.services.tranzaction_services import (
    _commit_with_retry,
    _locked_get,
    no_autoflush,
    quick_fix_seq,
)

# Фильтрация по версиям
from app.refdata.services.refdata_all_versions_common import (
    all_database_version_ids_for_refdata,
    _select_version_targets_for_update,
)

from app.common.services.database_version_filter import (
    apply_version_filter,
    filter_by_explicit_db_version,
    set_db_version_on_create,
)

# Логирование
from app.logs.services.logging_service import log_to_db
from app.logs.services.field_names_ru import format_field_change, get_field_name_ru


TES_STATION_TYPE_NAME = "тэс"


def _station_type_name(station_type_id):
    station_type = db.session.get(StationType, station_type_id) if station_type_id is not None else None
    return station_type.name if station_type else "не указано"



def _refdata_record_id_for_version(model, source_id, version_id, entity_name):
    if source_id is None:
        return None
    source = db.session.get(model, source_id)
    if source is None:
        raise ValueError(f"{entity_name} с id={source_id} не найден.")
    query = filter_by_explicit_db_version(model.query, model, version_id)
    if source.ref_uuid:
        target = query.filter(model.ref_uuid == source.ref_uuid).first()
    else:
        target = None
    if target is None:
        target = query.filter(model.name == source.name).first()
    if target is None:
        raise ValueError(
            f"{entity_name} «{source.name}» отсутствует в версии БД id={version_id}."
        )
    return target.id


def _normalize_technology_block_type(value):
    value = (value or "").strip() or None
    if value is not None and value not in TECHNOLOGY_BLOCK_TYPES:
        raise ValueError("Тип блочности должен быть «Блочная» или «Неблочная».")
    return value


def _normalize_equipment_group_choice(value, choices, field_name):
    value = (value or "").strip() or None
    if value is not None and value not in choices:
        raise ValueError(f"{field_name} имеет недопустимое значение: {value}.")
    return value


def _equipment_group_dup_query(
    name,
    station_type_id,
    exclude_id=None,
    main_fuel_type=None,
):
    """Find duplicates by name, station type, and main fuel type."""
    query = apply_version_filter(EquipmentGroupType.query, EquipmentGroupType).filter(
        EquipmentGroupType.name == name
    )
    if station_type_id is None:
        query = query.filter(EquipmentGroupType.id_station_type.is_(None))
    else:
        query = query.filter(EquipmentGroupType.id_station_type == station_type_id)
    if main_fuel_type is None:
        query = query.filter(
            or_(
                EquipmentGroupType.main_fuel_type.is_(None),
                EquipmentGroupType.main_fuel_type == "",
            )
        )
    else:
        query = query.filter(EquipmentGroupType.main_fuel_type == main_fuel_type)
    if exclude_id is not None:
        query = query.filter(EquipmentGroupType.id != exclude_id)
    return query


def _equipment_group_dup_query_for_version(
    name,
    station_type_id,
    version_id,
    exclude_id=None,
    main_fuel_type=None,
):
    """Check name, station type, and main fuel type within one database version."""
    query = filter_by_explicit_db_version(EquipmentGroupType.query, EquipmentGroupType, version_id)
    query = query.filter(EquipmentGroupType.name == name)
    if station_type_id is None:
        query = query.filter(EquipmentGroupType.id_station_type.is_(None))
    else:
        query = query.filter(EquipmentGroupType.id_station_type == station_type_id)
    if main_fuel_type is None:
        query = query.filter(
            or_(
                EquipmentGroupType.main_fuel_type.is_(None),
                EquipmentGroupType.main_fuel_type == "",
            )
        )
    else:
        query = query.filter(EquipmentGroupType.main_fuel_type == main_fuel_type)
    if exclude_id is not None:
        query = query.filter(EquipmentGroupType.id != exclude_id)
    return query


def _merge_equipment_group_type_into_canonical(*, from_id: int, to_id: int, user) -> None:
    """
    Переносит все ссылки с типа группы оборудования from_id на to_id и удаляет строку from_id.
    Используется при сохранении, когда редактируемая запись дублирует пару (name, id_station_type).
    """
    if from_id == to_id:
        return

    from_obj = db.session.get(EquipmentGroupType, from_id)
    to_obj = db.session.get(EquipmentGroupType, to_id)
    if not from_obj or not to_obj:
        raise ValueError(f"Слияние типов групп: запись from_id={from_id} или to_id={to_id} не найдена.")

    Machine.query.filter(Machine.id_equipment_group == from_id).update(
        {Machine.id_equipment_group: to_id},
        synchronize_session=False,
    )

    # По одной строке + flush: при нескольких записях с (station, from_id, NULL) в UNIQUE
    # подзапрос «уже есть to_id» не видит только что обновленные строки до flush.
    while True:
        old_link = (
            EquipmentGroupSetStation.query.filter_by(
                equipment_group_type_id=from_id
            ).first()
        )
        if old_link is None:
            break

        q = EquipmentGroupSetStation.query.filter(
            EquipmentGroupSetStation.station_id == old_link.station_id,
            EquipmentGroupSetStation.equipment_group_type_id == to_id,
        )
        if old_link.database_version_id is None:
            q = q.filter(EquipmentGroupSetStation.database_version_id.is_(None))
        else:
            q = q.filter(
                EquipmentGroupSetStation.database_version_id == old_link.database_version_id
            )
        new_link = q.first()

        if new_link is None:
            old_link.equipment_group_type_id = to_id
        else:
            old_link_id = old_link.id
            for egs in EquipmentGroupSet.query.filter_by(
                equipment_group_set_station_id=old_link_id
            ).all():
                conflict = EquipmentGroupSet.query.filter_by(
                    equipment_group_id=egs.equipment_group_id,
                    equipment_group_set_station_id=new_link.id,
                ).first()
                if conflict:
                    db.session.delete(egs)
                else:
                    egs.equipment_group_set_station_id = new_link.id

            db.session.flush()

            if (
                EquipmentGroupSet.query.filter_by(
                    equipment_group_set_station_id=old_link_id
                ).count()
                > 0
            ):
                raise ValueError(
                    f"Слияние типов групп: остались связи gs_fue_equipment_group_sets "
                    f"на station_link id={old_link_id} после переноса на id={new_link.id}."
                )

            # Не db.session.delete(old_link): по backref ORM может обнулить
            # equipment_group_set_station_id у gs_fue_equipment_group_sets (NOT NULL).
            db.session.expunge(old_link)
            deleted_sl = (
                db.session.query(EquipmentGroupSetStation)
                .filter(EquipmentGroupSetStation.id == old_link_id)
                .delete(synchronize_session=False)
            )
            if deleted_sl != 1:
                raise ValueError(
                    f"Слияние: ожидалось удалить одну строку gs_fue_equipment_group_type_stations "
                    f"id={old_link_id}, удалено {deleted_sl}."
                )

        db.session.flush()

    # Не db.session.delete(from_obj): по backref SQLAlchemy может обнулить FK у
    # gs_fue_equipment_group_type_stations (equipment_group_type_id NOT NULL) перед DELETE родителя.
    db.session.expunge(from_obj)
    deleted_rows = (
        db.session.query(EquipmentGroupType)
        .filter(EquipmentGroupType.id == from_id)
        .delete(synchronize_session=False)
    )
    if deleted_rows != 1:
        raise ValueError(
            f"Слияние типов групп: ожидалось удалить одну строку id={from_id}, удалено {deleted_rows}."
        )
    db.session.flush()

    log_to_db(
        user,
        "Слияние типов групп оборудования",
        f"Дубликат id={from_id} объединен с id={to_id}; ссылки переназначены, дубликат удален.",
        entity_type="equipment_group",
        entity_id=to_id,
    )


def _merge_submitted_batch_duplicates(
    data: list,
    user,
    merged_away_ids: set[int],
    updated_ids: list,
) -> None:
    """
    В одной форме несколько строк с одинаковыми (name, station_type_id, main_fuel_type).
    Оставляем запись с минимальным id, остальные сливаем в нее.
    Иначе при уже совпадающих в БД полях не срабатывала ветка «изменение → дубликат».
    """
    groups = defaultdict(list)
    for record in data:
        name = (record.get("name") or "").strip()
        if not name:
            continue
        tid = _to_int_or_none(record.get("station_type_id"), keep_zero=False)
        main_fuel_type = (record.get("main_fuel_type") or "").strip() or None
        try:
            eg_id_int = int(record.get("equipment_group_id"))
        except (TypeError, ValueError):
            continue
        groups[(name, tid, main_fuel_type)].append(eg_id_int)

    for _key, ids in groups.items():
        uniq = sorted(set(ids))
        if len(uniq) <= 1:
            continue
        canonical = uniq[0]
        for other in uniq[1:]:
            if other in merged_away_ids:
                continue
            _merge_equipment_group_type_into_canonical(
                from_id=other,
                to_id=canonical,
                user=user,
            )
            merged_away_ids.add(other)
            if canonical not in updated_ids:
                updated_ids.append(canonical)


def _find_replacement_equipment_group(obj, exclude_id):
    """
    Ищет дубликат по названию для переназначения ссылок.
    Берем любую другую запись с таким же name (во всех версиях),
    с минимальным id.
    """
    return (
        EquipmentGroupType.query
        .filter(
            EquipmentGroupType.name == obj.name,
            EquipmentGroupType.id != exclude_id,
        )
        .order_by(EquipmentGroupType.id.asc())
        .first()
    )


EQUIPMENT_GROUP_NO_MATCH_FILTER_VALUE = "__equipment_group_no_match__"


def _apply_equipment_group_column_filters(query, column_filters):
    if not column_filters:
        return query

    columns = (
        EquipmentGroupType.display_order,
        EquipmentGroupType.name,
        EquipmentGroupType.id_station_type,
        EquipmentGroupType.technology_block_type,
        EquipmentGroupType.tes_type,
        EquipmentGroupType.main_fuel_type,
        EquipmentGroupType.id_technology_availability,
    )

    for index, column in enumerate(columns):
        raw_values = column_filters.get(index, column_filters.get(str(index)))
        if raw_values is None:
            continue
        values = (raw_values,) if isinstance(raw_values, str) else tuple(raw_values)
        values = tuple(str(value) for value in values)
        if not values or EQUIPMENT_GROUP_NO_MATCH_FILTER_VALUE in values:
            return query.filter(EquipmentGroupType.id == -1)

        include_empty = "" in values
        selected_values = [value for value in values if value != ""]
        if index in (2, 6):
            selected_values = [part for value in selected_values for part in value.split(",")]
            include_empty = include_empty or "" in selected_values
            selected_values = [value for value in selected_values if value]
        criteria = []

        if index == 0:
            try:
                numbers = [int(value) for value in selected_values]
            except ValueError:
                return query.filter(EquipmentGroupType.id == -1)
            if numbers:
                criteria.append(EquipmentGroupType.display_order.in_(numbers))
        elif index == 1:
            if selected_values:
                criteria.append(EquipmentGroupType.name.in_(selected_values))
        elif index in (2, 6):
            try:
                ids = [int(value) for value in selected_values]
            except ValueError:
                return query.filter(EquipmentGroupType.id == -1)
            if ids:
                criteria.append(column.in_(ids))
        elif index == 3:
            if selected_values:
                criteria.append(EquipmentGroupType.technology_block_type.in_(selected_values))
        elif index == 4:
            if selected_values:
                criteria.append(EquipmentGroupType.tes_type.in_(selected_values))
        elif index == 5:
            if selected_values:
                criteria.append(EquipmentGroupType.main_fuel_type.in_(selected_values))

        if include_empty:
            criteria.append(column.is_(None))
            if index in (1, 3, 4, 5):
                criteria.append(column == "")
        if not criteria:
            return query.filter(EquipmentGroupType.id == -1)
        query = query.filter(or_(*criteria))

    return query


def equipment_group_query(
        equipment_group_filter=None,
        station_type_filter=None,
        technology_availability_filter=None,
        sort_by="name",
        sort_dir="asc",
        display_order_filter=None,
        technology_block_type_filter=None,
        column_filters=None):
    """ Базовый запрос для выборки типов групп оборудования с фильтрацией и сортировкой. """

    # Валидация сортировки
    allowed_sort_by = {
        "id",
        "name",
        "station_type",
        "technology_block_type",
        "tes_type",
        "main_fuel_type",
        "technology_availability",
        "display_order",
        "number",
    }
    sort_by = sort_by if sort_by in allowed_sort_by else "name"

    sort_dir = (sort_dir or "asc").lower()
    sort_dir = "desc" if sort_dir == "desc" else "asc"

    # Безопасная конвертация фильтров по связанным справочникам
    station_type_id = _to_int_or_none(station_type_filter)
    technology_availability_id = _to_int_or_none(technology_availability_filter)

    # Базовый запрос
    query = EquipmentGroupType.query.filter(EquipmentGroupType.id.isnot(None), EquipmentGroupType.id > 0)
    query = apply_version_filter(query, EquipmentGroupType)

    # Загрузка связанных данных
    query = query.filter(EquipmentGroupType.canonical_equipment_group_id.is_(None))
    query = query.options(
        joinedload(EquipmentGroupType.station_type),
        joinedload(EquipmentGroupType.technology_profile).joinedload(
            EquipmentGroupTechnology.technology_availability
        ),
    )

    # Отслеживание примененных JOIN'ов для избежания дублирования
    joined_station_type = False
    joined_tech_avail = False

    # Фильтрация
    if equipment_group_filter:
        query = query.filter(EquipmentGroupType.name.ilike(f"%{equipment_group_filter}%"))

    if display_order_filter == "__empty__":
        query = query.filter(EquipmentGroupType.display_order.is_(None))
    elif display_order_filter not in (None, ""):
        display_order = _to_int_or_none(display_order_filter)
        query = query.filter(
            EquipmentGroupType.display_order == display_order
            if display_order is not None
            else EquipmentGroupType.id == -1
        )

    # Фильтр по типу станции принимает ID из списка или текстовое имя.
    if station_type_filter == "__empty__":
        query = query.filter(EquipmentGroupType.id_station_type.is_(None))
    elif station_type_id is not None:
        query = query.filter(EquipmentGroupType.id_station_type == station_type_id)
    elif station_type_filter:
        query = query.join(
            StationType,
            EquipmentGroupType.id_station_type == StationType.id,
            isouter=True,
        )
        query = query.filter(StationType.name.ilike(f"%{station_type_filter}%"))
        joined_station_type = True

    # Фильтр по доступности технологии работает по ID или имени.
    if technology_availability_filter == "__empty__":
        query = query.filter(EquipmentGroupType.id_technology_availability.is_(None))
    elif technology_availability_id is not None:
        query = query.filter(EquipmentGroupType.id_technology_availability == technology_availability_id)
    elif technology_availability_filter:
        query = query.join(
            TechnologyAvailability,
            EquipmentGroupType.id_technology_availability == TechnologyAvailability.id,
            isouter=True,
        )
        query = query.filter(TechnologyAvailability.name.ilike(f"%{technology_availability_filter}%"))
        joined_tech_avail = True

    if technology_block_type_filter == "__empty__":
        query = query.filter(EquipmentGroupType.technology_block_type.is_(None))
    elif technology_block_type_filter:
        if technology_block_type_filter in TECHNOLOGY_BLOCK_TYPES:
            query = query.filter(
                EquipmentGroupType.technology_block_type == technology_block_type_filter
            )
        else:
            query = query.filter(EquipmentGroupType.id == -1)

    query = _apply_equipment_group_column_filters(query, column_filters)

    # Сортировка
    if sort_by == "name":
        sort_col = EquipmentGroupType.name
    elif sort_by == "station_type":
        if not joined_station_type:
            query = query.join(StationType, EquipmentGroupType.id_station_type == StationType.id, isouter=True)
        sort_col = StationType.name
    elif sort_by == "technology_block_type":
        sort_col = EquipmentGroupType.technology_block_type
    elif sort_by == "tes_type":
        sort_col = EquipmentGroupType.tes_type
    elif sort_by == "main_fuel_type":
        sort_col = EquipmentGroupType.main_fuel_type
    elif sort_by == "technology_availability":
        if not joined_tech_avail:
            query = query.join(TechnologyAvailability, EquipmentGroupType.id_technology_availability == TechnologyAvailability.id, isouter=True)
        sort_col = TechnologyAvailability.name
    elif sort_by == "display_order":
        if sort_dir == "desc":
            query = query.order_by(
                (EquipmentGroupType.display_order.is_(None)),
                EquipmentGroupType.display_order.desc()
            )
        else:
            query = query.order_by(
                (EquipmentGroupType.display_order.is_(None)),
                EquipmentGroupType.display_order.asc()
            )
    else:
        sort_col = EquipmentGroupType.id

    if sort_by != "display_order":
        query = query.order_by(sort_col.desc() if sort_dir == "desc" else sort_col.asc())

    return query


def _named_equipment_group_filter_options(rows, *, value_attribute, relationship_attribute):
    groups = {}
    for row in rows:
        related = getattr(row, relationship_attribute)
        label = " ".join(str(getattr(related, "name", "") or "").split())
        key = label.casefold()
        group = groups.setdefault(key, {"label": label, "values": set(), "display_order": None})
        if label < group["label"]:
            group["label"] = label
        value = getattr(row, value_attribute)
        group["values"].add("" if value is None else str(value))
        if row.display_order is not None and (
            group["display_order"] is None or row.display_order < group["display_order"]
        ):
            group["display_order"] = row.display_order

    options = []
    for group in sorted(
        groups.values(),
        key=lambda item: (
            item["display_order"] is None,
            item["display_order"] if item["display_order"] is not None else 0,
            item["label"].casefold(),
            item["label"],
        ),
    ):
        values = sorted(group["values"], key=lambda value: (value != "", int(value) if value else 0))
        options.append({
            "value": ",".join(values),
            "values": values,
            "label": group["label"] or "(Пустые)",
            "display_order": group["display_order"],
        })
    return options


@no_autoflush
def get_equipment_group_filter_options():
    rows = equipment_group_query(sort_by="id").all()

    values_by_column = [
        {"" if row.display_order is None else str(row.display_order): "" if row.display_order is None else str(row.display_order) for row in rows},
        {row.name or "": row.name or "" for row in rows},
        None,
        {row.technology_block_type or "": row.technology_block_type or "" for row in rows},
        {row.tes_type or "": row.tes_type or "" for row in rows},
        {row.main_fuel_type or "": row.main_fuel_type or "" for row in rows},
        None,
    ]
    display_orders_by_column = [
        {"" if row.display_order is None else str(row.display_order): row.display_order for row in rows},
        {},
        None,
        {},
        {},
        {},
        None,
    ]
    for row in rows:
        for index, value in (
            (1, row.name or ""),
            (3, row.technology_block_type or ""),
            (4, row.tes_type or ""),
            (5, row.main_fuel_type or ""),
        ):
            current_order = display_orders_by_column[index].get(value)
            if row.display_order is not None and (current_order is None or row.display_order < current_order):
                display_orders_by_column[index][value] = row.display_order

    options = []
    for index, values in enumerate(values_by_column):
        if index == 2:
            options.append(_named_equipment_group_filter_options(
                rows,
                value_attribute="id_station_type",
                relationship_attribute="station_type",
            ))
            continue
        if index == 6:
            options.append(_named_equipment_group_filter_options(
                rows,
                value_attribute="id_technology_availability",
                relationship_attribute="technology_availability",
            ))
            continue

        display_orders = display_orders_by_column[index]
        sorted_values = sorted(
            values,
            key=lambda value: (
                display_orders.get(value) is None,
                display_orders.get(value) if display_orders.get(value) is not None else 0,
                values[value].casefold(),
                values[value],
            ),
        )
        options.append([
            {
                "value": value,
                "label": values[value] or "(Пустые)",
                "display_order": display_orders.get(value),
            }
            for value in sorted_values
        ])
    return options


@no_autoflush
def get_equipment_group_list(
    page,
    per_page,
    equipment_group_filter=None,
    station_type_filter=None,
    technology_availability_filter=None,
    sort_by="display_order",
    sort_dir="asc",
    display_order_filter=None,
    technology_block_type_filter=None,
    column_filters=None):
    """ Получает список типов групп оборудования с пагинацией, фильтрацией и сортировкой. """
    
    # Базовый запрос
    query = equipment_group_query(
        equipment_group_filter=equipment_group_filter,
        station_type_filter=station_type_filter,
        technology_availability_filter=technology_availability_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
        display_order_filter=display_order_filter,
        technology_block_type_filter=technology_block_type_filter,
        column_filters=column_filters,
    )

    # Пагинация
    return query.paginate(page=page, per_page=per_page, error_out=False)


@no_autoflush
def update_equipment_group_service(data, user):
    """ Обновление данных по типам групп оборудования """

    if not isinstance(data, list):
        raise ValueError(f"Данные должны быть предоставлены в виде списка словарей.")

    updated_ids = []
    merged_away_ids: set[int] = set()

    log_to_db(
        user, 
        "Получены данные для обновления списка типов групп оборудования", 
        f"{data}", 
        entity_type="equipment_group")
    
    last_entity_id = None

    # flush() может выбросить IntegrityError до commit – ловим в том же try, что и _commit_with_retry()
    try:
        with db.session.no_autoflush:
            _merge_submitted_batch_duplicates(data, user, merged_away_ids, updated_ids)

            for record in data:
                equipment_group_id = record.get("equipment_group_id")
                last_entity_id = equipment_group_id
                display_order = record.get("display_order")
                name = (record.get("name") or "").strip()
                new_station_type_id = _to_int_or_none(record.get("station_type_id"), keep_zero=False)

                # Проверка наличия наименования
                if not name:
                    raise ValueError(f"Поле 'name' обязательно для заполнения.")

                try:
                    eg_id_int = int(equipment_group_id)
                except (TypeError, ValueError):
                    raise ValueError(f"Некорректный ID типа группы оборудования: {equipment_group_id!r}")
                if eg_id_int in merged_away_ids:
                    continue

                obj = db.session.get(EquipmentGroupType, equipment_group_id)
                if not obj:
                    log_to_db(
                        user, 
                        "Ошибка валидации", 
                        f"Запись с ID «{equipment_group_id}» не найдена.", 
                        entity_type="equipment_group", 
                        entity_id=equipment_group_id)
                    raise ValueError(f"Запись с ID «{equipment_group_id}» не найдена.")

                effective_station_type_id = (
                    new_station_type_id if "station_type_id" in record else obj.id_station_type
                )
                effective_main_fuel_type = (
                    _normalize_equipment_group_choice(
                        record.get("main_fuel_type"), MAIN_FUEL_TYPES, "Тип основного топлива"
                    )
                    if "main_fuel_type" in record
                    else obj.main_fuel_type
                )
                if (
                    name != (obj.name or "")
                    or effective_station_type_id != obj.id_station_type
                    or effective_main_fuel_type != obj.main_fuel_type
                ):
                    dup = (
                        _equipment_group_dup_query(
                            name,
                            effective_station_type_id,
                            exclude_id=equipment_group_id,
                            main_fuel_type=effective_main_fuel_type,
                        )
                        .order_by(EquipmentGroupType.id.asc())
                        .with_for_update()
                        .first()
                    )
                    if dup:
                        # Редактируемая строка (equipment_group_id) удаляется, ссылки переносятся на dup
                        _merge_equipment_group_type_into_canonical(
                            from_id=eg_id_int,
                            to_id=dup.id,
                            user=user,
                        )
                        merged_away_ids.add(eg_id_int)
                        updated_ids.append(dup.id)
                        continue

                # Проверка уникальности display_order
                if display_order != obj.display_order:
                    if display_order is not None:
                        q_display = (apply_version_filter(EquipmentGroupType.query, EquipmentGroupType)
                                    .filter(EquipmentGroupType.display_order == display_order,
                                            EquipmentGroupType.id != equipment_group_id))
                        if q_display.first():
                            raise ValueError(f"Запись с порядком отображения «{display_order}» уже существует.")

                changes = []

                if name != (obj.name or ""):
                    changes.append(format_field_change("name", obj.name or "не указано", name, "equipment_group"))
                    obj.name = name

                if display_order != obj.display_order:
                    old_val = obj.display_order if obj.display_order is not None else "не указано"
                    new_val = display_order if display_order is not None else "не указано"
                    changes.append(f"Порядок отображения: {old_val} → {new_val}")
                    obj.display_order = display_order

                # Проверка наличия типа технологии
                if "station_type_id" in record:
                    new_val = new_station_type_id
                    if new_val != obj.id_station_type:
                        new_obj = db.session.get(StationType, new_val) if new_val is not None else None
                        if new_val is not None and not new_obj:
                            raise ValueError(f"Тип станции с id={new_val} не найден.")
                        
                        prev_obj = db.session.get(StationType, obj.id_station_type) if obj.id_station_type else None
                        old_name = prev_obj.name if prev_obj else "не указано"
                        new_name = new_obj.name if new_obj else "не указано"
                        changes.append(format_field_change("id_station_type", old_name, new_name, "equipment_group"))
                        obj.id_station_type = new_val

                if "technology_block_type" in record:
                    new_block_type = _normalize_technology_block_type(
                        record.get("technology_block_type")
                    )
                    if new_block_type != obj.technology_block_type:
                        changes.append(
                            format_field_change(
                                "technology_block_type",
                                obj.technology_block_type or "не указано",
                                new_block_type or "не указано",
                                "equipment_group",
                            )
                        )
                        obj.technology_block_type = new_block_type

                for field_name, choices in (
                    ("tes_type", POWER_PLANT_TYPES),
                    ("main_fuel_type", MAIN_FUEL_TYPES),
                ):
                    if field_name in record:
                        new_value = _normalize_equipment_group_choice(
                            record.get(field_name), choices, label
                        )
                        if new_value != getattr(obj, field_name):
                            changes.append(
                                format_field_change(
                                    field_name,
                                    getattr(obj, field_name) or "не указано",
                                    new_value or "не указано",
                                    "equipment_group",
                                )
                            )
                            setattr(obj, field_name, new_value)

                # Проверка наличия типа доступности технологии
                if "technology_availability_id" in record:
                    new_val = _to_int_or_none(record.get("technology_availability_id"), keep_zero=False)
                    if new_val != obj.id_technology_availability:
                        new_obj = db.session.get(TechnologyAvailability, new_val) if new_val is not None else None
                        if new_val is not None and not new_obj:
                            raise ValueError(f"Тип доступности технологии с id={new_val} не найден.")
                        
                        prev_obj = db.session.get(TechnologyAvailability, obj.id_technology_availability) if obj.id_technology_availability else None
                        old_name = prev_obj.name if prev_obj else "не указано"
                        new_name = new_obj.name if new_obj else "не указано"
                        changes.append(format_field_change("id_technology_availability", old_name, new_name, "equipment_group"))
                        obj.id_technology_availability = new_val

                # Если есть реальные изменения – лог и добавление в список
                if changes:
                    log_to_db(
                        user, 
                        f"Обновлена группа оборудования: {name}", 
                        f"Изменения: {'; '.join(changes)}", 
                        entity_type="equipment_group", 
                        entity_id=equipment_group_id)
                    updated_ids.append(equipment_group_id)

            db.session.flush()

        _commit_with_retry()

        if updated_ids:
            log_to_db(
                user, 
                "Сохранены изменения по типам групп оборудования", 
                f"Измененных записей: {len(updated_ids)} (id: {updated_ids})", 
                entity_type="equipment_group",
                entity_id=last_entity_id)
        else:
            log_to_db(
                user, 
                "Изменений по типам групп оборудования не обнаружено", 
                "", 
                entity_type="equipment_group")
            
        return updated_ids
    
    except IntegrityError as e:
        db.session.rollback()
        detail = getattr(e, "orig", None) or e
        log_to_db(
            user, 
            "Ошибка сохранения типов групп оборудования (уникальность/целостность)", 
            str(detail), 
            entity_type="equipment_group",
            entity_id=last_entity_id)
        raise ValueError(
            f"Ошибка сохранения: ограничение базы данных ({detail}). "
            f"Часто это дублирующееся наименование или порядок отображения."
        ) from e
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Неизвестная ошибка при сохранении типов групп оборудования", 
            str(e), 
            entity_type="equipment_group",
            entity_id=last_entity_id)
        raise ValueError(f"Произошла ошибка при обновлении данных: {e}") from e


@no_autoflush
def add_equipment_group_service(data, user):
    """Создание новой записи: тип группы оборудования"""
    if not isinstance(data, list):
        raise ValueError("Данные должны быть предоставлены в виде списка словарей.")

    def _do_insert():
        with db.session.no_autoflush:
            for record in data:
                display_order = record.get("display_order")
                name = (record.get("name") or "").strip()
                station_type_id = _to_int_or_none(record.get("station_type_id"), keep_zero=False)
                technology_availability_id = _to_int_or_none(record.get("technology_availability_id"), keep_zero=False)
                technology_block_type = _normalize_technology_block_type(
                    record.get("technology_block_type")
                )
                tes_type = _normalize_equipment_group_choice(
                    record.get("tes_type"), POWER_PLANT_TYPES, "Тип АЭС/ТЭС"
                )
                main_fuel_type = _normalize_equipment_group_choice(
                    record.get("main_fuel_type"), MAIN_FUEL_TYPES, "Тип основного топлива"
                )

                if not name:
                    log_to_db(
                        user, 
                        "Ошибка валидации", 
                        f"Запись: {record}", 
                        entity_type="equipment_group")
                    raise ValueError("Каждая запись должна содержать 'name'.")

                # Проверяем существование типа технологии (если указан)
                if station_type_id is not None:
                    obj = db.session.get(StationType, station_type_id)
                    if not obj:
                        raise ValueError(f"Тип станции с id={station_type_id} не найден.")
                
                # Проверяем существование типа доступности технологии (если указан)
                if technology_availability_id is not None:
                    obj = db.session.get(TechnologyAvailability, technology_availability_id)
                    if not obj:
                        raise ValueError(f"Тип доступности технологии с id={technology_availability_id} не найден.")

                dup = (_equipment_group_dup_query(
                           name,
                           station_type_id,
                           main_fuel_type=main_fuel_type,
                       )
                       .with_for_update()
                       .first())
                if dup:
                    station_name = _station_type_name(station_type_id) or "не указано"
                    raise ValueError(
                        f"Запись с наименованием «{name}», типом станции «{station_name}» "
                        f"и типом основного топлива «{main_fuel_type or 'не указано'}» уже существует."
                    )

                # Проверяем уникальность display_order при создании
                if display_order is not None:
                    dup_display = (apply_version_filter(EquipmentGroupType.query, EquipmentGroupType)
                            .filter(EquipmentGroupType.display_order == display_order)
                            .with_for_update().first())
                    if dup_display:
                        raise ValueError(f"Запись с порядком отображения «{display_order}» уже существует.")

                obj = EquipmentGroupType(
                    display_order=display_order,
                    name=name,
                    id_station_type=station_type_id,
                    id_technology_availability=technology_availability_id,
                    technology_block_type=technology_block_type,
                    tes_type=tes_type,
                    main_fuel_type=main_fuel_type,
                )
                set_db_version_on_create(obj)
                db.session.add(obj)
                db.session.flush()

                log_to_db(
                    user, 
                    "Создан тип группы оборудования", 
                    f"Порядок отображения: {_dash(display_order)}; "
                    f"Тип станции: {_station_type_name(station_type_id)} "
                    f"Тип доступности технологии: {get_technology_availability_name(technology_availability_id)} ",
                    entity_type="equipment_group", 
                    entity_id=obj.id)

    try:
        _do_insert()
        _commit_with_retry()
        return None

    except IntegrityError:
        db.session.rollback()
        quick_fix_seq(SCHEMA_REFDATA, "equipment_groups")
        _do_insert()
        _commit_with_retry()
        return None
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Ошибка сохранения нового типа группы оборудования", 
            str(e), 
            entity_type="equipment_group")
        raise ValueError(f"Ошибка сохранения нового типа группы оборудования: {e}") from e


@no_autoflush
def add_equipment_group_all_versions_service(data, user):
    """
    Создает по одной записи типа группы в каждой зарегистрированной версии БД
    с общим ref_uuid.
    """
    if not isinstance(data, list) or not data:
        raise ValueError("Данные должны быть предоставлены в виде непустого списка словарей.")

    version_ids = all_database_version_ids_for_refdata()
    if not version_ids:
        raise ValueError(
            "В системе нет зарегистрированных версий БД – нельзя выполнить добавление «во всех версиях»."
        )
    def _do_inserts():
        with db.session.no_autoflush:
            planned_records = []
            existing_records = []

            for record in data:
                display_order = record.get("display_order")
                name = (record.get("name") or "").strip()
                station_type_id = _to_int_or_none(record.get("station_type_id"), keep_zero=False)
                technology_availability_id = _to_int_or_none(
                    record.get("technology_availability_id"), keep_zero=False
                )
                technology_block_type = _normalize_technology_block_type(
                    record.get("technology_block_type")
                )
                tes_type = _normalize_equipment_group_choice(
                    record.get("tes_type"), POWER_PLANT_TYPES, "Тип АЭС/ТЭС"
                )
                main_fuel_type = _normalize_equipment_group_choice(
                    record.get("main_fuel_type"), MAIN_FUEL_TYPES, "Тип основного топлива"
                )

                if not name:
                    raise ValueError("Каждая запись должна содержать 'name'.")

                for source_id, model, label in (
                    (station_type_id, StationType, "Тип станции"),
                    (technology_availability_id, TechnologyAvailability, "Тип доступности технологии"),
                ):
                    if source_id is not None and db.session.get(model, source_id) is None:
                        raise ValueError(f"{label} с id={source_id} не найден.")

                for version_id in version_ids:
                    target_station_type_id = _refdata_record_id_for_version(
                        StationType, station_type_id, version_id, "Тип станции"
                    )
                    target_availability_id = _refdata_record_id_for_version(
                        TechnologyAvailability,
                        technology_availability_id,
                        version_id,
                        "Тип доступности технологии",
                    )
                    duplicate = (
                        _equipment_group_dup_query_for_version(
                            name,
                            target_station_type_id,
                            version_id,
                            main_fuel_type=main_fuel_type,
                        )
                        .with_for_update()
                        .all()
                    )
                    if len(duplicate) > 1:
                        raise ValueError(
                            f"В версии БД id={version_id} найдено несколько записей "
                            f"с наименованием «{name}», выбранными типом станции и типом основного топлива."
                        )
                    if duplicate:
                        existing_records.append((version_id, duplicate[0]))
                        continue

                    if display_order is not None:
                        q_display = (
                            filter_by_explicit_db_version(
                                EquipmentGroupType.query, EquipmentGroupType, version_id
                            )
                            .filter(EquipmentGroupType.display_order == display_order)
                            .with_for_update()
                        )
                        if q_display.first():
                            raise ValueError(
                                f"Порядок отображения «{display_order}» уже занят "
                                f"в версии БД id={version_id}."
                            )

                    planned_records.append(
                        {
                            "version_id": version_id,
                            "display_order": display_order,
                            "name": name,
                            "station_type_id": target_station_type_id,
                            "technology_availability_id": target_availability_id,
                            "technology_block_type": technology_block_type,
                            "tes_type": tes_type,
                            "main_fuel_type": main_fuel_type,
                        }
                    )

            existing_refs = {
                (obj.ref_uuid or "").strip()
                for _version_id, obj in existing_records
                if (obj.ref_uuid or "").strip()
            }
            if len(existing_refs) > 1:
                raise ValueError(
                    "Найденные записи с таким наименованием уже связаны с разными "
                    "ref_uuid. Сначала проверьте их соответствие между версиями БД."
                )
            shared_ref = next(iter(existing_refs), str(uuid.uuid4()))

            def _ref_uuid_is_taken(ref_uuid):
                for item in planned_records:
                    existing_ref = (
                        filter_by_explicit_db_version(
                            EquipmentGroupType.query,
                            EquipmentGroupType,
                            item["version_id"],
                        )
                        .filter(EquipmentGroupType.ref_uuid == ref_uuid)
                        .with_for_update()
                        .first()
                    )
                    if existing_ref:
                        return True
                return False

            if _ref_uuid_is_taken(shared_ref):
                # Не переиспользуем UUID уже существующей посторонней записи.
                # Оставляем совпавшую запись без изменений, а новые копии связываем новым UUID.
                for _attempt in range(5):
                    shared_ref = str(uuid.uuid4())
                    if not _ref_uuid_is_taken(shared_ref):
                        break
                else:
                    raise ValueError(
                        "Не удалось подобрать свободный ref_uuid для новых копий "
                        "группы оборудования."
                    )

            for _version_id, obj in existing_records:
                if not (obj.ref_uuid or "").strip():
                    obj.ref_uuid = shared_ref

            for item in planned_records:
                obj = EquipmentGroupType(
                    display_order=item["display_order"],
                    name=item["name"],
                    id_station_type=item["station_type_id"],
                    id_technology_availability=item["technology_availability_id"],
                    technology_block_type=item["technology_block_type"],
                    tes_type=item["tes_type"],
                    main_fuel_type=item["main_fuel_type"],
                )
                obj.ref_uuid = shared_ref
                obj.database_version_id = item["version_id"]
                db.session.add(obj)
                db.session.flush()

                log_to_db(
                    user,
                    "Создан тип группы оборудования (во всех версиях БД)",
                    f"Наименование: {item['name']}; версия БД id={item['version_id']}; "
                    f"Порядок: {_dash(item['display_order'])}; "
                    f"Тип станции: {_station_type_name(item['station_type_id'])}; "
                    f"Тип доступности: "
                    f"{get_technology_availability_name(item['technology_availability_id'])}",
                    entity_type="equipment_group",
                    entity_id=obj.id,
                )

    try:
        _do_inserts()
        _commit_with_retry()
        return None
    except IntegrityError:
        db.session.rollback()
        quick_fix_seq(SCHEMA_REFDATA, "equipment_groups")
        _do_inserts()
        _commit_with_retry()
        return None
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user,
            "Ошибка сохранения нового типа группы (во всех версиях БД)",
            str(e),
            entity_type="equipment_group",
        )
        raise ValueError(
            f"Ошибка сохранения нового типа группы оборудования во всех версиях: {e}"
        ) from e


@no_autoflush
def update_equipment_group_all_versions_service(data, user):
    """
    Повторяет пакетное обновление для всех копий с тем же ref_uuid.

    При сохранении "во всех версиях" переносит текущее состояние строки во все копии
    с тем же ref_uuid, включая display_order. Если целевой порядок отображения уже
    занят в одной из версий, операция отклоняется целиком.
    """
    if not isinstance(data, list) or not data:
        raise ValueError("Данные должны быть непустым списком словарей.")

    all_updated: list = []
    last_entity_id = None

    try:
        with db.session.no_autoflush:
            for record in data:
                equipment_group_id = record.get("equipment_group_id")
                last_entity_id = equipment_group_id
                try:
                    eg_id_int = int(equipment_group_id)
                except (TypeError, ValueError):
                    raise ValueError(
                        f"Некорректный ID типа группы оборудования: {equipment_group_id!r}"
                    )

                anchor = db.session.get(EquipmentGroupType, eg_id_int)
                if not anchor:
                    raise ValueError(
                        f"Запись с ID «{equipment_group_id}» не найдена (обновление во всех версиях БД)."
                    )
                if not anchor.ref_uuid:
                    raise ValueError(
                        f"У записи id={eg_id_int} нет ref_uuid: синхронизация между версиями невозможна."
                    )

                target_rows = (
                    EquipmentGroupType.query
                    .filter(EquipmentGroupType.ref_uuid == anchor.ref_uuid)
                    .order_by(EquipmentGroupType.id)
                    .with_for_update()
                    .all()
                )
                target_rows = _select_version_targets_for_update(anchor, target_rows)
                if not target_rows:
                    raise ValueError(
                        f"Для записи id={eg_id_int} не найдены копии с заполненной "
                        f"версией БД по ref_uuid={anchor.ref_uuid}."
                    )

                requested_display_order = record.get("display_order")
                update_display_order = requested_display_order != anchor.display_order
                requested_name = (record.get("name") or "").strip()
                requested_station_type_id = _to_int_or_none(
                    record.get("station_type_id"), keep_zero=False
                )
                requested_technology_availability_id = _to_int_or_none(
                    record.get("technology_availability_id"), keep_zero=False
                )
                requested_technology_block_type = (
                    _normalize_technology_block_type(record.get("technology_block_type"))
                    if "technology_block_type" in record
                    else None
                )
                requested_tes_type = (
                    _normalize_equipment_group_choice(record.get("tes_type"), POWER_PLANT_TYPES, "Тип АЭС/ТЭС")
                    if "tes_type" in record
                    else None
                )
                requested_main_fuel_type = (
                    _normalize_equipment_group_choice(
                        record.get("main_fuel_type"), MAIN_FUEL_TYPES, "Тип основного топлива"
                    )
                    if "main_fuel_type" in record
                    else None
                )

                if not requested_name:
                    raise ValueError("Поле 'name' обязательно для заполнения.")

                if requested_station_type_id is not None:
                    tech_obj = db.session.get(StationType, requested_station_type_id)
                    if not tech_obj:
                        raise ValueError(
                            f"Тип станции с id={requested_station_type_id} не найден."
                        )

                if requested_technology_availability_id is not None:
                    avail_obj = db.session.get(
                        TechnologyAvailability, requested_technology_availability_id
                    )
                    if not avail_obj:
                        raise ValueError(
                            f"Тип доступности технологии с id={requested_technology_availability_id} не найден."
                        )

                for obj in target_rows:
                    target_version_id = obj.database_version_id
                    target_display_order = (
                        requested_display_order if update_display_order else obj.display_order
                    )
                    target_station_type_id = _refdata_record_id_for_version(
                        StationType, requested_station_type_id, target_version_id, "Тип станции"
                    )
                    target_main_fuel_type = (
                        requested_main_fuel_type
                        if "main_fuel_type" in record
                        else obj.main_fuel_type
                    )
                    dup = (
                        _equipment_group_dup_query_for_version(
                            requested_name,
                            target_station_type_id,
                            target_version_id,
                            exclude_id=obj.id,
                            main_fuel_type=target_main_fuel_type,
                        )
                        .order_by(EquipmentGroupType.id.asc())
                        .with_for_update()
                        .first()
                    )
                    if dup:
                        raise ValueError(
                            f"В версии БД id={target_version_id} уже есть запись с наименованием "
                            f"«{requested_name}», выбранными типом станции и типом основного топлива "
                            f"«{target_main_fuel_type or 'не указано'}»."
                        )

                    if target_display_order != obj.display_order and target_display_order is not None:
                        q_display = (
                            filter_by_explicit_db_version(
                                EquipmentGroupType.query, EquipmentGroupType, target_version_id
                            )
                            .filter(
                                EquipmentGroupType.display_order == target_display_order,
                                EquipmentGroupType.id != obj.id,
                            )
                            .with_for_update()
                        )
                        if q_display.first():
                            raise ValueError(
                                f"В версии БД id={target_version_id} порядок отображения "
                                f"«{target_display_order}» уже занят."
                            )

                    changes = []

                    if requested_name != (obj.name or ""):
                        changes.append(
                            format_field_change("name", obj.name or "не указано", requested_name, "equipment_group")
                        )
                        obj.name = requested_name

                    if target_display_order != obj.display_order:
                        old_val = obj.display_order if obj.display_order is not None else "не указано"
                        new_val = target_display_order if target_display_order is not None else "не указано"
                        changes.append(f"Порядок отображения: {old_val} → {new_val}")
                        obj.display_order = target_display_order

                    if target_station_type_id != obj.id_station_type:
                        prev_obj = (
                            db.session.get(StationType, obj.id_station_type)
                            if obj.id_station_type
                            else None
                        )
                        new_obj = (
                            db.session.get(StationType, target_station_type_id)
                            if target_station_type_id is not None
                            else None
                        )
                        old_name = prev_obj.name if prev_obj else "не указано"
                        new_name = new_obj.name if new_obj else "не указано"
                        changes.append(
                            format_field_change("id_station_type", old_name, new_name, "equipment_group")
                        )
                        obj.id_station_type = target_station_type_id

                    if (
                        "technology_block_type" in record
                        and requested_technology_block_type != obj.technology_block_type
                    ):
                        changes.append(
                            format_field_change(
                                "technology_block_type",
                                obj.technology_block_type or "не указано",
                                requested_technology_block_type or "не указано",
                                "equipment_group",
                            )
                        )
                        obj.technology_block_type = requested_technology_block_type

                    for field_name, requested_value in (
                        ("tes_type", requested_tes_type),
                        ("main_fuel_type", requested_main_fuel_type),
                    ):
                        if field_name in record and requested_value != getattr(obj, field_name):
                            changes.append(
                                format_field_change(
                                    field_name,
                                    getattr(obj, field_name) or "не указано",
                                    requested_value or "не указано",
                                    "equipment_group",
                                )
                            )
                            setattr(obj, field_name, requested_value)

                    if requested_technology_availability_id != obj.id_technology_availability:
                        prev_obj = (
                            db.session.get(TechnologyAvailability, obj.id_technology_availability)
                            if obj.id_technology_availability
                            else None
                        )
                        new_obj = (
                            db.session.get(
                                TechnologyAvailability, requested_technology_availability_id
                            )
                            if requested_technology_availability_id is not None
                            else None
                        )
                        old_name = prev_obj.name if prev_obj else "не указано"
                        new_name = new_obj.name if new_obj else "не указано"
                        changes.append(
                            format_field_change(
                                "id_technology_availability", old_name, new_name, "equipment_group"
                            )
                        )
                        obj.id_technology_availability = requested_technology_availability_id

                    if changes:
                        log_to_db(
                            user,
                            f"Обновлена группа оборудования во всех версиях: {requested_name}",
                            f"Версия БД id={target_version_id}; Изменения: {'; '.join(changes)}",
                            entity_type="equipment_group",
                            entity_id=obj.id,
                        )
                        all_updated.append(obj.id)

            db.session.flush()

        _commit_with_retry()
        return all_updated

    except IntegrityError as e:
        db.session.rollback()
        detail = getattr(e, "orig", None) or e
        log_to_db(
            user,
            "Ошибка сохранения типов групп оборудования во всех версиях БД",
            str(detail),
            entity_type="equipment_group",
            entity_id=last_entity_id,
        )
        raise ValueError(
            f"Ошибка сохранения во всех версиях: ограничение базы данных ({detail})."
        ) from e
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user,
            "Неизвестная ошибка при сохранении типов групп оборудования во всех версиях БД",
            str(e),
            entity_type="equipment_group",
            entity_id=last_entity_id,
        )
        raise ValueError(
            f"Произошла ошибка при обновлении данных во всех версиях: {e}"
        ) from e


@no_autoflush
def delete_equipment_group_service(ids, user):
    """Удаляет записи типов групп оборудования по переданным ID."""

    if not isinstance(ids, (list, tuple)) or not ids:
        raise ValueError(f"Не переданы ID для удаления.")

    log_to_db(
        user, 
        "Удаление типов групп оборудования", 
        f"Переданы ID для удаления: {ids}", 
        entity_type="equipment_group")

    successful_deletes = 0
    deleted_names = []
    deleted_ids = []
    blocked_ids = []
    blocked_names = []
    not_found = []
    invalid = []

    for ft_id in ids:
        try:
            equipment_group_id = int(ft_id)
        except (TypeError, ValueError):
            invalid.append(ft_id)
            log_to_db(
                user, 
                "Ошибка удаления типов групп оборудования", 
                f"Некорректный ID: {ft_id}", 
                entity_type="equipment_group",
                entity_id=ft_id)
            continue

        obj = _locked_get(EquipmentGroupType, equipment_group_id)
        if obj:
            has_machines = (
                db.session.query(Machine.id)
                .filter(Machine.id_equipment_group == equipment_group_id)
                .first()
                is not None
            )
            if has_machines:
                replacement = _find_replacement_equipment_group(obj, equipment_group_id)
                if replacement:
                    # Переназначаем ссылки на дубликат и удаляем
                    n_machines = (
                        db.session.query(Machine)
                        .filter(Machine.id_equipment_group == equipment_group_id)
                        .update({"id_equipment_group": replacement.id})
                    )
                    name = obj.name or f"ID={equipment_group_id}"
                    log_to_db(
                        user,
                        "Удаление с переназначением на дубликат",
                        f"{name} (id={equipment_group_id}): переназначено {n_machines} машин на id={replacement.id}",
                        entity_type="equipment_group",
                        entity_id=equipment_group_id)
                    db.session.delete(obj)
                    successful_deletes += 1
                    deleted_names.append(name)
                    deleted_ids.append(equipment_group_id)
                else:
                    name = obj.name or f"ID={equipment_group_id}"
                    blocked_ids.append(equipment_group_id)
                    blocked_names.append(name)
                    log_to_db(
                        user,
                        "Запрещено удаление типа группы оборудования",
                        f"Используется в агрегатах: {name}",
                        entity_type="equipment_group",
                        entity_id=equipment_group_id)
                continue

            name = obj.name or f"ID={equipment_group_id}"
            db.session.delete(obj)
            successful_deletes += 1
            deleted_names.append(name)
            deleted_ids.append(equipment_group_id)
            log_to_db(
                user, 
                "Удален тип группы оборудования", 
                f"{name}", 
                entity_type="equipment_group", 
                entity_id=equipment_group_id)
        else:
            not_found.append(equipment_group_id)
            log_to_db(
                user, 
                "Ошибка удаления типов групп оборудования", 
                f"Тип агрегата с ID={equipment_group_id} не найден.", 
                entity_type="equipment_group", 
                entity_id=equipment_group_id)

    try:
        # Сохранение изменений в базе данных
        # Фиксация транзакции (устойчивый коммит)
        _commit_with_retry()

        parts = [f"Удалено: {successful_deletes}"]
        if deleted_names:
            parts.append(f"Наименование: {deleted_names}")
        if blocked_names:
            parts.append(f"Не удалены (используются в группах): {blocked_names}")
        if not_found:
            parts.append(f"Не найдены ID: {not_found}")
        if invalid:
            parts.append(f"Некорректные ID: {invalid}")

        return {
            "deleted": successful_deletes,
            "deleted_names": deleted_names,
            "deleted_ids": deleted_ids,
            "blocked": blocked_ids,
            "blocked_names": blocked_names,
            "not_found": not_found,
            "invalid": invalid,
        }
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Ошибка удаления типов групп оборудования", 
            str(e), 
            entity_type="equipment_group",
            entity_id=equipment_group_id)
        raise ValueError(f"Ошибка при удалении данных.")


def export_equipment_group_service(
    user,
    equipment_group_filter=None,
    station_type_filter=None,
    technology_availability_filter=None,
    sort_by="display_order",
    sort_dir="asc",
    display_order_filter=None,
    technology_block_type_filter=None,
    column_filters=None):
    """ Экспортирует данные типов групп оборудования в Excel. """

    log_to_db(
        user, "Начата выгрузка таблицы типов групп оборудования. Параметры экспорта",
        (
            f"Фильтр по столбцу: Наименование типа группы оборудования = {equipment_group_filter}, "
            f"Порядок отображения = {display_order_filter}, "
            f"Тип станции = {station_type_filter}, "
            f"Тип блочности = {technology_block_type_filter}, "
            f"Доступность технологии = {technology_availability_filter}, "
            f"Сортировка по = {sort_by}, направление сортировки = {sort_dir}."
        )
        , entity_type="equipment_group"
    )

    # Базовый запрос
    query = equipment_group_query(
        equipment_group_filter=equipment_group_filter,
        station_type_filter=station_type_filter,
        technology_availability_filter=technology_availability_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
        display_order_filter=display_order_filter,
        technology_block_type_filter=technology_block_type_filter,
        column_filters=column_filters,
    )

    # Получение данных
    items = query.all()
    log_to_db(
        user, 
        "Получение данных завершено", 
        f"Найдено записей: {len(items)}", 
        entity_type="equipment_group")

    # Подготовка данных для Excel
    data = []
    for idx, o in enumerate(items, start=1):
        data.append({
            "№": idx,
            "ID": o.id,
            "Порядок отображения": _dash(o.display_order),
            "Наименование": _dash(o.name),
            "Тип станции": _dash(o.station_type.name if o.station_type else None),
            "Тип блочности": _dash(o.technology_block_type),
            "Тип АЭС/ТЭС": _dash(o.tes_type),
            "Тип основного топлива": _dash(o.main_fuel_type),
            "Доступность технологии": _dash(o.technology_availability.name if o.technology_availability else None),
        })

    log_to_db(
        user, 
        "Подготовка данных для экспорта таблицы типов групп оборудования в Excel",
        f"Записей для экспорта: {len(data)}", 
        entity_type="equipment_group")

    df = pd.DataFrame(data)

    # Создание Excel и авто-ширина столбцов
    output = BytesIO()
    sheet_name = "Типы групп оборудования"
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)
        ws = writer.sheets[sheet_name]

        # Автоподбор ширины с аккуратным лимитом
        for i, col in enumerate(df.columns):
            max_len = max(len(str(col)), *(len(str(v)) for v in df[col].values)) if not df.empty else len(str(col))
            ws.set_column(i, i, min(max_len + 2, 60))

    output.seek(0)
    log_to_db(
        user, 
        "Экспорт таблицы типов групп оборудования в Excel завершен", 
        f"Экспортировано записей: {len(data)}", 
        entity_type="equipment_group")
    return output


def export_equipment_group_mappings_service(
        user,
        equipment_group_filter=None,
        sort_by="id",
        sort_dir="asc"):
    """Экспортирует сопоставления типов групп оборудования с БД Топливо в Excel (по принципу gen_company)."""
    log_to_db(
        user,
        "Начата выгрузка сопоставлений типов групп оборудования (Топливо)",
        entity_type="equipment_group",
    )
    log_to_db(
        user,
        "Параметры экспорта",
        (
            f"Фильтр по типам групп оборудования = {equipment_group_filter}, "
            f"Сортировка = {sort_by}, направление = {sort_dir}."
        ),
        entity_type="equipment_group",
    )

    query = equipment_group_query(
        equipment_group_filter=equipment_group_filter,
        station_type_filter=None,
        technology_availability_filter=None,
        sort_by=sort_by if sort_by in {"id", "name", "display_order"} else "id",
        sort_dir=sort_dir,
    )
    items = query.all()

    mapping_sort_fields = {
        "code", "name_topl", "type_", "tm", "n1", "n2", "p1", "p2", "gruppa_oborud"
    }
    mappings = EquipmentGroupExternalMapping.query.order_by(
        EquipmentGroupExternalMapping.id.desc()
    ).all()
    mapping_by_uuid = {}
    unmatched_mappings = []
    for mapping in mappings:
        if mapping.equipment_group_ref_uuid:
            if mapping.equipment_group_ref_uuid not in mapping_by_uuid:
                mapping_by_uuid[mapping.equipment_group_ref_uuid] = mapping
        else:
            unmatched_mappings.append(mapping)

    rows = [
        {"eg": eg, "mapping": mapping_by_uuid.get(eg.ref_uuid)}
        for eg in items
    ]

    if sort_by in mapping_sort_fields:
        rows.extend([{"eg": None, "mapping": m} for m in unmatched_mappings])

        def _sort_key(row):
            mapping = row["mapping"]
            value = getattr(mapping, sort_by, None) if mapping else None
            if value is None or str(value).strip() == "":
                return (2, "")
            text = str(value).strip()
            if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
                return (0, int(text))
            return (1, text.lower())

        rows.sort(key=_sort_key, reverse=(sort_dir == "desc"))

    data = []
    for row in rows:
        mapping = row["mapping"]
        eg = row["eg"]
        data.append({
            "Код (code)": _dash(mapping.code if mapping else None),
            "Название (Топливо) (name_topl)": _dash(mapping.name_topl if mapping else None),
            "Тип (type_)": _dash(mapping.type_ if mapping else None),
            "Типы турбин (tm)": _dash(mapping.tm if mapping else None),
            "Мощность блока (вар. 1) (n1)": _dash(mapping.n1 if mapping else None),
            "Мощность блока (вар. 2) (n2)": _dash(mapping.n2 if mapping else None),
            "Давление пара (вар. 1) (p1)": _dash(mapping.p1 if mapping else None),
            "Давление пара (вар. 2) (p2)": _dash(mapping.p2 if mapping else None),
            "Группа оборудования (gruppa_oborud)": _dash(mapping.gruppa_oborud if mapping else None),
            "UUID (ref_uuid)": _dash(eg.ref_uuid if eg else None),
            "ID (id)": _dash(eg.id if eg else None),
            "Наименование (name)": _dash(eg.name if eg else None),
        })

    log_to_db(
        user,
        "Подготовка данных для экспорта сопоставлений типов групп оборудования",
        f"Записей для экспорта: {len(data)}",
        entity_type="equipment_group",
    )

    df = pd.DataFrame(data)
    output = BytesIO()
    sheet_name = "EquipmentGroupType"
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)

    output.seek(0)
    log_to_db(
        user,
        "Экспорт сопоставлений типов групп оборудования завершен",
        f"Экспортировано записей: {len(data)}",
        entity_type="equipment_group",
    )
    return output