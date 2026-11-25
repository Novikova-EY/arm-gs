"""Сервисный модуль: Типы технологий."""

from app.extensions import db
from app.refdata.services.column_filters import filter_refdata_query, paginate_refdata
from sqlalchemy import func as sa_func, text
from sqlalchemy.orm import selectinload
from sqlalchemy.exc import IntegrityError
import pandas as pd
from io import BytesIO 
from config import SCHEMA_REFDATA
        
# Модели
from app.refdata.models.refdata_for_stations.technologies.technology_type_model import TechnologyType
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType

# Сервисы
from app.common.services.help_services import (
    _dash,
    _clean_name,
)
from app.common.services.tranzaction_services import (
    _commit_with_retry,
    _locked_get,
    no_autoflush,
    quick_fix_seq,
)

# Фильтрация по версиям
from app.common.services.database_version_filter import (
    apply_version_filter,
    filter_by_explicit_db_version,
    get_current_db_version_id,
    set_db_version_on_create,
)

# Логирование
from app.logs.services.logging_service import log_to_db
from app.logs.services.field_names_ru import format_field_change, get_field_name_ru


COLUMN_FILTER_FIELDS = ("display_order", "name", "station_types")


def _coerce_station_type_ids(station_type_ids):
    if station_type_ids in (None, ""):
        return []
    if isinstance(station_type_ids, (str, int)):
        station_type_ids = [station_type_ids]
    try:
        ids = [int(value) for value in station_type_ids]
    except (TypeError, ValueError) as exc:
        raise ValueError("Выбран некорректный тип станции.") from exc
    return list(dict.fromkeys(ids))


def _resolve_station_types(station_type_ids, version_id):
    ids = _coerce_station_type_ids(station_type_ids)
    if not ids:
        return []

    station_types = filter_by_explicit_db_version(
        StationType.query,
        StationType,
        version_id,
    ).filter(StationType.id.in_(ids)).all()
    by_id = {station_type.id: station_type for station_type in station_types}
    if len(by_id) != len(ids):
        raise ValueError("Выбранный тип станции не найден в текущей версии БД.")
    return [by_id[station_type_id] for station_type_id in ids]


def _find_technology_type_name_duplicate(name, version_id, exclude_id=None):
    query = filter_by_explicit_db_version(
        TechnologyType.query,
        TechnologyType,
        version_id,
    ).filter(TechnologyType.name == name)
    if exclude_id is not None:
        query = query.filter(TechnologyType.id != exclude_id)
    return query.first()


def technology_type_query(
        technology_type_filter=None,
        sort_by="display_order",
        sort_dir="asc"):
    """ Базовый запрос для выборки типов технологий с фильтрацией и сортировкой. """

    # Валидация сортировки
    allowed_sort_by = {"id", "name", "display_order", "number"}
    sort_by = sort_by if sort_by in allowed_sort_by else "display_order"

    sort_dir = (sort_dir or "asc").lower()
    sort_dir = "desc" if sort_dir == "desc" else "asc"

    # Базовый запрос
    query = TechnologyType.query.filter(TechnologyType.id.isnot(None), TechnologyType.id > 0)
    query = apply_version_filter(query, TechnologyType).options(selectinload(TechnologyType.station_types))

    # Фильтрация
    if technology_type_filter:
        query = query.filter(TechnologyType.name.ilike(f"%{technology_type_filter}%"))

    # Сортировка
    if sort_by == "display_order":
        if sort_dir == "desc":
            query = query.order_by(
                (TechnologyType.display_order.is_(None)),
                TechnologyType.display_order.desc()
            )
        else:
            query = query.order_by(
                (TechnologyType.display_order.is_(None)),
                TechnologyType.display_order.asc()
            )
    elif sort_by == "name":
        sort_col = TechnologyType.name
        query = query.order_by(sort_col.desc() if sort_dir == "desc" else sort_col.asc())
    else:
        sort_col = TechnologyType.id
        query = query.order_by(sort_col.desc() if sort_dir == "desc" else sort_col.asc())

    return query


@no_autoflush
def get_technology_type_list(
    page,
    per_page,
    technology_type_filter=None,
    sort_by="display_order",
    sort_dir="asc"):
    """ Получает список типов технологий с пагинацией, фильтрацией и сортировкой. """
    
    # Базовый запрос
    query = technology_type_query(
        technology_type_filter=technology_type_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )

    # Пагинация
    return paginate_refdata(
        query, COLUMN_FILTER_FIELDS,
        page=page, per_page=per_page,
    )


@no_autoflush
def update_technology_type_service(data, user, _retried=False):
    """ Обновление данных по типам технологий """

    if not isinstance(data, list):
        raise ValueError(f"Данные должны быть предоставлены в виде списка словарей.")

    updated_ids = []
    
    log_to_db(
        user, 
        "Получены данные для обновления списка типов технологий", 
        f"{data}", 
        entity_type="technology_type")
    
    # Проверки на валидность данных
    with db.session.no_autoflush:
        batch = []
        for record in data:
            technology_type_id = record.get("technology_type_id")
            name = (record.get("name") or "").strip()
            display_order = record.get("display_order")
            station_type_ids = record.get("station_type_ids")

            if not name:
                log_to_db(
                    user, 
                    "Ошибка валидации", 
                    f"Запись: {record}", 
                    entity_type="technology_type",
                    entity_id=technology_type_id)
                raise ValueError(f"Поле 'name' обязательно для заполнения.")

            obj = db.session.get(TechnologyType, technology_type_id)
            if not obj:
                log_to_db(
                    user, 
                    "Ошибка валидации", 
                    f"Запись с ID «{technology_type_id}» не найдена.", 
                    entity_type="technology_type", 
                    entity_id=technology_type_id)
                raise ValueError(f"Запись с ID «{technology_type_id}» не найдена.")

            # Наименование уникально в пределах версии БД.
            if name != (obj.name or ""):
                if _find_technology_type_name_duplicate(
                    name,
                    obj.database_version_id,
                    exclude_id=technology_type_id,
                ):
                    raise ValueError(f"Запись с именем «{name}» уже существует.")

            station_types = _resolve_station_types(station_type_ids, obj.database_version_id)
            previous_station_types = list(obj.station_types)

            # Нормализация display_order (из формы может прийти строка или пустое значение)
            if display_order is not None and str(display_order).strip() != "":
                try:
                    display_order = int(display_order)
                except (TypeError, ValueError):
                    display_order = None
            else:
                display_order = None

            batch.append({
                "technology_type_id": technology_type_id,
                "name": name,
                "display_order": display_order,
                "station_types": station_types,
                "obj": obj,
                "prev_display_order": obj.display_order,
                "prev_station_type_names": sorted(
                    station_type.name for station_type in previous_station_types
                ),
            })

        # Сначала сбрасываем порядок у строк, для которых он меняется, чтобы не ловить
        # ложный дубликат при обмене номерами между строками одной формы.
        for item in batch:
            obj = item["obj"]
            if item["display_order"] != obj.display_order:
                obj.display_order = None

        db.session.flush()

        for item in batch:
            technology_type_id = item["technology_type_id"]
            name = item["name"]
            display_order = item["display_order"]
            obj = item["obj"]
            prev_do = item["prev_display_order"]
            station_types = item["station_types"]

            # Проверка уникальности display_order в рамках текущей версии БД (как в списке на экране)
            if display_order is not None:
                dup = apply_version_filter(
                    TechnologyType.query.filter(
                        TechnologyType.display_order == display_order,
                        TechnologyType.id != technology_type_id,
                    ),
                    TechnologyType,
                ).first()
                if dup:
                    other = dup.name or "–"
                    raise ValueError(
                        f"Порядок «{display_order}» уже задан у записи «{other}» (id={dup.id}). "
                        f"Укажите другой номер или измените порядок у той строки. "
                        f"Колонка «№» – это не порядок отображения."
                    )

            changes = []

            if name != (obj.name or ""):
                changes.append(format_field_change("name", obj.name or "не указано", name, "technology_type"))
                obj.name = name

            if display_order != prev_do:
                old_val = prev_do if prev_do is not None else "не указано"
                new_val = display_order if display_order is not None else "не указано"
                changes.append(f"Порядок отображения: {old_val} → {new_val}")
                obj.display_order = display_order

            station_type_ids = {station_type.id for station_type in station_types}
            previous_station_type_ids = {station_type.id for station_type in obj.station_types}
            if station_type_ids != previous_station_type_ids:
                previous_names = ", ".join(item["prev_station_type_names"]) or "не указано"
                new_names = ", ".join(sorted(station_type.name for station_type in station_types)) or "не указано"
                changes.append(f"Типы станций: {previous_names} → {new_names}")
                obj.station_types = station_types

            # Если есть реальные изменения – лог и добавление в список
            if changes:
                log_to_db(
                    user, 
                    f"Обновлен тип технологии: {name}", 
                    f"Изменения: {'; '.join(changes)}", 
                    entity_type="technology_type", 
                    entity_id=technology_type_id)
                updated_ids.append(technology_type_id)

        db.session.flush()

    try:
        # Сохранение изменений в базе данных
        # Фиксация транзакции (устойчивый коммит)
        _commit_with_retry()

        if updated_ids:
            log_to_db(
                user, 
                "Сохранены изменения по типам технологий", 
                f"Измененных записей: {len(updated_ids)} (id: {updated_ids})", 
                entity_type="technology_type",
                entity_id=technology_type_id)
        else:
            log_to_db(user, "Изменений по типам технологий не обнаружено", "", entity_type="technology_type")
            
        return updated_ids
    
    except IntegrityError as e:
        db.session.rollback()
        err_str = str(e).lower()
        # При UniqueViolation на gs_sys_refdata_entity_years (рассинхронизация sequence) – выравниваем и повторяем 1 раз
        if not _retried and ("gs_sys_refdata_entity_years" in err_str or "refdata_entity_years_pkey" in err_str):
            try:
                quick_fix_seq(SCHEMA_REFDATA, "gs_sys_refdata_entity_years")
                quick_fix_seq(SCHEMA_REFDATA, "gs_sys_refdata_entities")
                return update_technology_type_service(data, user, _retried=True)
            except ValueError:
                raise
            except Exception:
                pass
        log_to_db(
            user, 
            "Ошибка сохранения типов технологий (уникальность/целостность)", 
            str(e), 
            entity_type="technology_type",
            entity_id=technology_type_id)
        raise ValueError(f"Ошибка сохранения данных. Возможно, нарушены уникальные ограничения или внешние ключи.")
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Неизвестная ошибка при сохранении типов технологий", 
            str(e), 
            entity_type="technology_type",
            entity_id=technology_type_id)
        raise ValueError(f"Произошла ошибка при обновлении данных: {e}")


@no_autoflush
def add_technology_type_service(data, user):
    """Создание новой записи: тип технологии"""
    if not isinstance(data, list):
        raise ValueError("Данные должны быть предоставлены в виде списка словарей.")

    def _do_insert():
        with db.session.no_autoflush:
            for record in data:
                name = (record.get("name") or "").strip()
                display_order = record.get("display_order")
                station_type_ids = record.get("station_type_ids")
                if not name:
                    log_to_db(
                        user, 
                        "Ошибка валидации", 
                        f"Запись: {record}", 
                        entity_type="technology_type")
                    raise ValueError("Каждая запись должна содержать 'name'.")

                obj = TechnologyType(name=name, display_order=display_order)
                set_db_version_on_create(obj)
                obj.station_types = _resolve_station_types(
                    station_type_ids,
                    obj.database_version_id,
                )
                dup = _find_technology_type_name_duplicate(
                    name,
                    obj.database_version_id,
                )
                if dup:
                    raise ValueError(f"Запись с наименованием «{name}» уже существует.")

                if display_order is not None:
                    try:
                        display_order = int(display_order)
                    except (TypeError, ValueError):
                        display_order = None
                if display_order is not None:
                    dup_order = apply_version_filter(
                        TechnologyType.query.filter(
                            TechnologyType.display_order == display_order,
                        ),
                        TechnologyType,
                    ).first()
                    if dup_order:
                        other = dup_order.name or "–"
                        raise ValueError(
                            f"Порядок «{display_order}» уже задан у записи «{other}» (id={dup_order.id})."
                        )

                db.session.add(obj)
                db.session.flush()

                log_to_db(
                    user, 
                    "Создан тип технологии", 
                    f"Наименование: {name}",
                    entity_type="technology_type", 
                    entity_id=obj.id)

    try:
        _do_insert()
        _commit_with_retry()
        return None

    except IntegrityError:
        db.session.rollback()
        quick_fix_seq(SCHEMA_REFDATA, "technology_types")
        _do_insert()
        _commit_with_retry()
        return None
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Ошибка сохранения нового типа технологии", 
            str(e), 
            entity_type="technology_type")
        raise ValueError(f"Ошибка сохранения нового типа технологии: {e}") from e


@no_autoflush
def delete_technology_type_service(ids, user):
    """Удаляет записи типов технологий по переданным ID."""

    if not isinstance(ids, (list, tuple)) or not ids:
        raise ValueError(f"Не переданы ID для удаления.")

    log_to_db(
        user, 
        "Удаление типов технологий", 
        f"Переданы ID для удаления: {ids}", 
        entity_type="technology_type")

    successful_deletes = 0
    deleted_names = []
    not_found = []
    invalid = []

    for ft_id in ids:
        try:
            technology_type_id = int(ft_id)
        except (TypeError, ValueError):
            invalid.append(ft_id)
            log_to_db(
                user, 
                "Ошибка удаления типов технологий", 
                f"Некорректный ID: {ft_id}", 
                entity_type="technology_type",
                entity_id=ft_id)
            continue

        obj = _locked_get(TechnologyType, technology_type_id)
        if obj:
            name = obj.name or f"ID={technology_type_id}"
            db.session.delete(obj)
            successful_deletes += 1
            deleted_names.append(name)
            log_to_db(
                user, 
                "Удален тип технологии", 
                f"{name}", 
                entity_type="technology_type", 
                entity_id=technology_type_id)
        else:
            not_found.append(technology_type_id)
            log_to_db(
                user, 
                "Ошибка удаления типов технологий", 
                f"Тип технологии с ID={technology_type_id} не найден.", 
                entity_type="technology_type", 
                entity_id=technology_type_id)

    try:
        # Сохранение изменений в базе данных
        # Фиксация транзакции (устойчивый коммит)
        _commit_with_retry()

        parts = [f"Удалено: {successful_deletes}"]
        if deleted_names:
            parts.append(f"Наименование: {deleted_names}")
        if not_found:
            parts.append(f"Не найдены ID: {not_found}")
        if invalid:
            parts.append(f"Некорректные ID: {invalid}")

        return {
            "deleted": successful_deletes,
            "deleted_names": deleted_names,
            "not_found": not_found,
            "invalid": invalid,
        }
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Ошибка удаления типов технологий", 
            str(e), 
            entity_type="technology_type",
            entity_id=technology_type_id)
        raise ValueError(f"Ошибка при удалении данных.")


def export_technology_type_service(
    user,
    technology_type_filter=None,
    sort_by="display_order",
    sort_dir="asc",):
    """ Экспортирует данные типов технологий в Excel. """

    log_to_db(
        user, "Начата выгрузка таблицы типов технологий. Параметры экспорта",
        (
            f"Фильтр по столбцу: Наименование типа технологии = {technology_type_filter},"
            f"Сортировка по = {sort_by}, направление сортировки = {sort_dir}."
        )
        , entity_type="technology_type"
    )

    # Базовый запрос
    query = technology_type_query(
        technology_type_filter=technology_type_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )

    # Получение данных
    query = filter_refdata_query(query, COLUMN_FILTER_FIELDS)
    items = query.all()
    log_to_db(
        user, 
        "Получение данных завершено", 
        f"Найдено записей: {len(items)}", 
        entity_type="technology_type")

    # Подготовка данных для Excel
    data = []
    for idx, o in enumerate(items, start=1):
        data.append({
            "№": idx,
            "Порядок отображения": o.display_order if o.display_order is not None else "",
            "Наименование": _dash(o.name),
            "Типы станций": ", ".join(
                _dash(station_type.name) for station_type in o.station_types
            ),
        })

    log_to_db(
        user, 
        "Подготовка данных для экспорта таблицы типов технологий в Excel",
        f"Записей для экспорта: {len(data)}", 
        entity_type="technology_type")

    df = pd.DataFrame(data)

    # Создание Excel и авто-ширина столбцов
    output = BytesIO()
    sheet_name = "Типы технологий"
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
        "Экспорт таблицы типов технологий в Excel завершен", 
        f"Экспортировано записей: {len(data)}", 
        entity_type="technology_type")
    return output

# === all_versions_technology_type start ===
@no_autoflush
def add_technology_type_all_versions_service(data, user):
    from app.refdata.services.refdata_all_versions_common import add_all_versions_records, update_all_versions_records, fk_id_for_version

    def normalize_record(record):
        display_order = record.get("display_order")
        name = (record.get("name") or "").strip()
        if not name:
            raise ValueError("Каждая запись должна содержать 'name'.")
        station_type_ids = _coerce_station_type_ids(record.get("station_type_ids"))
        _resolve_station_types(station_type_ids, get_current_db_version_id())
        return {
            "name": name,
            "display_order": display_order,
            "station_type_ids": station_type_ids,
        }

    def resolve_for_version(clean, version_id):
        station_types = []
        for station_type_id in clean["station_type_ids"]:
            target_id = fk_id_for_version(StationType, station_type_id, version_id)
            station_types.append(db.session.get(StationType, target_id))
        return {
            "name": clean["name"],
            "display_order": clean["display_order"],
            "station_types": station_types,
        }

    return add_all_versions_records(
        data=data,
        user=user,
        model_cls=TechnologyType,
        entity_type="technology_type",
        normalize_record=normalize_record,
        resolve_for_version=resolve_for_version,
        unique_fields=['name', 'display_order']
    )


@no_autoflush
def update_technology_type_all_versions_service(data, user):
    from app.refdata.services.refdata_all_versions_common import add_all_versions_records, update_all_versions_records, fk_id_for_version

    def normalize_record(record):
        technology_type_id = record.get("technology_type_id")
        display_order = record.get("display_order")
        name = (record.get("name") or "").strip()
        if not name:
            raise ValueError("Поле 'name' обязательно для заполнения.")
        anchor = db.session.get(TechnologyType, technology_type_id)
        if anchor is None:
            raise ValueError(f"Запись с ID «{technology_type_id}» не найдена.")
        station_type_ids = _coerce_station_type_ids(record.get("station_type_ids"))
        _resolve_station_types(station_type_ids, anchor.database_version_id)
        return {
            "technology_type_id": technology_type_id,
            "name": name,
            "display_order": display_order,
            "station_type_ids": station_type_ids,
        }

    def resolve_for_version(clean, version_id):
        station_types = []
        for station_type_id in clean["station_type_ids"]:
            target_id = fk_id_for_version(StationType, station_type_id, version_id)
            station_types.append(db.session.get(StationType, target_id))
        return {
            "name": clean["name"],
            "display_order": clean["display_order"],
            "station_types": station_types,
        }

    return update_all_versions_records(
        data=data,
        user=user,
        model_cls=TechnologyType,
        entity_type="technology_type",
        pk_field="technology_type_id",
        normalize_record=normalize_record,
        resolve_for_version=resolve_for_version,
        tracked_fields=['name', 'display_order', 'station_types'],
        unique_fields=['name', 'display_order'],
        temp_fields=['name'],
        clear_fields=['display_order']
    )
# === all_versions_technology_type end ===
