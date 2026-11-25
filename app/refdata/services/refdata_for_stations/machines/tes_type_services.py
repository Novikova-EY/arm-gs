"""Сервисный модуль: Типы ТЭС."""

from app.extensions import db
from app.refdata.services.column_filters import filter_refdata_query, paginate_refdata
from sqlalchemy import func as sa_func, text
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.exc import IntegrityError
import pandas as pd
from io import BytesIO 
from config import SCHEMA_REFDATA
        
# Модели
from app.refdata.models.refdata_for_stations.machine.tes_type_model import TesType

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
    set_db_version_on_create,
)

# Логирование
from app.logs.services.logging_service import log_to_db
from app.logs.services.field_names_ru import format_field_change, get_field_name_ru


COLUMN_FILTER_FIELDS = ("display_order", "name")


def tes_type_query(
        tes_type_filter=None, 
        sort_by="display_order", 
        sort_dir="asc"):
    """ Базовый запрос для выборки типов агрегатов с фильтрацией и сортировкой. """

    # Валидация сортировки
    allowed_sort_by = {"id", "name", "display_order", "number"}
    sort_by = sort_by if sort_by in allowed_sort_by else "display_order"

    sort_dir = (sort_dir or "asc").lower()
    sort_dir = "desc" if sort_dir == "desc" else "asc"

    # Базовый запрос
    query = TesType.query.filter(TesType.id.isnot(None), TesType.id > 0)
    query = apply_version_filter(query, TesType)

    # Фильтрация
    if tes_type_filter:
        query = query.filter(TesType.name.ilike(f"%{tes_type_filter}%"))

    # Сортировка
    if sort_by == "name":
        sort_col = TesType.name
        query = query.order_by(sort_col.desc() if sort_dir == "desc" else sort_col.asc())
    elif sort_by == "display_order":
        # Сортировка по порядку отображения, значения NULL в конце
        if sort_dir == "desc":
            query = query.order_by(
                (TesType.display_order.is_(None)),
                TesType.display_order.desc(),
            )
        else:
            query = query.order_by(
                (TesType.display_order.is_(None)),
                TesType.display_order.asc(),
            )
    else:
        # sort_by == "id" или "number"
        sort_col = TesType.id
        query = query.order_by(sort_col.desc() if sort_dir == "desc" else sort_col.asc())

    return query


@no_autoflush
def get_tes_type_list(
    page, 
    per_page, 
    tes_type_filter=None, 
    sort_by="display_order", 
    sort_dir="asc"):
    """ Получает список типов ТЭС с пагинацией, фильтрацией и сортировкой. """
    
    # Базовый запрос
    query = tes_type_query(
        tes_type_filter=tes_type_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )

    # Пагинация
    return paginate_refdata(
        query, COLUMN_FILTER_FIELDS,
        page=page, per_page=per_page,
    )


@no_autoflush
def update_tes_type_service(data, user):
    """ Обновление данных по типам ТЭС """

    if not isinstance(data, list):
        raise ValueError(f"Данные должны быть предоставлены в виде списка словарей.")

    updated_ids = []
    
    log_to_db(
        user, 
        "Получены данные для обновления списка типов ТЭС", 
        f"{data}", 
        entity_type="tes_type")
    
    # Проверки на валидность данных
    with db.session.no_autoflush:
        for record in data:
            tes_type_id = record.get("tes_type_id")
            name = (record.get("name") or "").strip()
            display_order = record.get("display_order")

            if not name:
                log_to_db(
                    user, 
                    "Ошибка валидации", 
                    f"Запись: {record}", 
                    entity_type="tes_type",
                    entity_id=tes_type_id)
                raise ValueError(f"Поле 'name' обязательно для заполнения.")

            obj = db.session.get(TesType, tes_type_id)
            if not obj:
                log_to_db(
                    user, 
                    "Ошибка валидации", 
                    f"Запись с ID «{tes_type_id}» не найдена.", 
                    entity_type="tes_type", 
                    entity_id=tes_type_id)
                raise ValueError(f"Запись с ID «{tes_type_id}» не найдена.")

            # Проверка уникальности name
            if name != (obj.name or ""):
                q = (apply_version_filter(TesType.query, TesType)
                     .filter(TesType.name == name,
                             TesType.id != tes_type_id))
                if q.first():
                    raise ValueError(f"Запись с именем «{name}» уже существует.")

            # Проверка уникальности display_order
            if display_order is not None and display_order != obj.display_order:
                q_display = (
                    apply_version_filter(TesType.query, TesType)
                    .filter(
                        TesType.display_order == display_order,
                        TesType.id != tes_type_id,
                    )
                )
                if q_display.first():
                    raise ValueError(
                        f"Запись с порядком отображения «{display_order}» уже существует."
                    )

            changes = []

            if name != (obj.name or ""):
                changes.append(format_field_change("name", obj.name or "не указано", name, "tes_type"))
                obj.name = name

            if display_order != obj.display_order:
                old_val = obj.display_order if obj.display_order is not None else "не указано"
                new_val = display_order if display_order is not None else "не указано"
                changes.append(f"Порядок отображения: {old_val} → {new_val}")
                obj.display_order = display_order

            # Если есть реальные изменения – лог и добавление в список
            if changes:
                log_to_db(
                    user, 
                    f"Обновлен тип ТЭС: {name}", 
                    f"Изменения: {'; '.join(changes)}", 
                    entity_type="tes_type", 
                    entity_id=tes_type_id)
                updated_ids.append(tes_type_id)

        db.session.flush()

    try:
        # Сохранение изменений в базе данных
        # Фиксация транзакции (устойчивый коммит)
        _commit_with_retry()

        if updated_ids:
            log_to_db(
                user, 
                "Сохранены изменения по типам ТЭС", 
                f"Измененных записей: {len(updated_ids)} (id: {updated_ids})", 
                entity_type="tes_type",
                entity_id=tes_type_id)
        else:
            log_to_db(user, "Изменений по типам ТЭС не обнаружено", "", entity_type="tes_type")
            
        return updated_ids
    
    except IntegrityError as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Ошибка сохранения типов ТЭС (уникальность/целостность)", 
            str(e), 
            entity_type="tes_type",
            entity_id=tes_type_id)
        raise ValueError(f"Ошибка сохранения данных. Возможно, нарушены уникальные ограничения или внешние ключи.")
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Неизвестная ошибка при сохранении типов ТЭС", 
            str(e), 
            entity_type="tes_type",
            entity_id=tes_type_id)
        raise ValueError(f"Произошла ошибка при обновлении данных: {e}")


@no_autoflush
def add_tes_type_service(data, user):
    """Создание новой записи: тип ТЭС"""
    if not isinstance(data, list):
        raise ValueError("Данные должны быть предоставлены в виде списка словарей.")

    def _do_insert():
        with db.session.no_autoflush:
            for record in data:
                name = (record.get("name") or "").strip()
                display_order = record.get("display_order")
                if not name:
                    log_to_db(
                        user, 
                        "Ошибка валидации", 
                        f"Запись: {record}", 
                        entity_type="tes_type")
                    raise ValueError("Каждая запись должна содержать 'name'.")

                dup = (apply_version_filter(TesType.query, TesType)
                       .filter(TesType.name == name)
                       .with_for_update().first())
                if dup:
                    raise ValueError(f"Запись с наименованием «{name}» уже существует.")

                # Проверка уникальности display_order при создании
                if display_order is not None:
                    dup_display = (
                        apply_version_filter(TesType.query, TesType)
                        .filter(TesType.display_order == display_order)
                        .with_for_update()
                        .first()
                    )
                    if dup_display:
                        raise ValueError(
                            f"Запись с порядком отображения «{display_order}» уже существует."
                        )

                obj = TesType(name=name, display_order=display_order)
                set_db_version_on_create(obj)
                db.session.add(obj)
                db.session.flush()

                log_to_db(
                    user, 
                    "Создан тип ТЭС", 
                    f"Наименование: {name}",
                    entity_type="tes_type", 
                    entity_id=obj.id)

    try:
        _do_insert()
        _commit_with_retry()
        return None

    except IntegrityError:
        db.session.rollback()
        quick_fix_seq(SCHEMA_REFDATA, "tes_types")
        _do_insert()
        _commit_with_retry()
        return None
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Ошибка сохранения нового типа ТЭС", 
            str(e), 
            entity_type="tes_type")
        raise ValueError(f"Ошибка сохранения нового типа ТЭС: {e}") from e


@no_autoflush
def delete_tes_type_service(ids, user):
    """Удаляет записи типов ТЭС по переданным ID."""

    if not isinstance(ids, (list, tuple)) or not ids:
        raise ValueError(f"Не переданы ID для удаления.")

    log_to_db(
        user, 
        "Удаление типов ТЭС", 
        f"Переданы ID для удаления: {ids}", 
        entity_type="tes_type")

    successful_deletes = 0
    deleted_names = []
    not_found = []
    invalid = []

    for ft_id in ids:
        try:
            tes_type_id = int(ft_id)
        except (TypeError, ValueError):
            invalid.append(ft_id)
            log_to_db(
                user, 
                "Ошибка удаления типов ТЭС", 
                f"Некорректный ID: {ft_id}", 
                entity_type="tes_type",
                entity_id=ft_id)
            continue

        obj = _locked_get(TesType, tes_type_id)
        if obj:
            name = obj.name or f"ID={tes_type_id}"
            db.session.delete(obj)
            successful_deletes += 1
            deleted_names.append(name)
            log_to_db(
                user, 
                "Удален тип ТЭС", 
                f"{name}", 
                entity_type="tes_type", 
                entity_id=tes_type_id)
        else:
            not_found.append(tes_type_id)
            log_to_db(
                user, 
                "Ошибка удаления типов ТЭС", 
                f"Тип агрегата с ID={tes_type_id} не найден.", 
                entity_type="tes_type", 
                entity_id=tes_type_id)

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
            "Ошибка удаления типов ТЭС", 
            str(e), 
            entity_type="tes_type",
            entity_id=tes_type_id)
        raise ValueError(f"Ошибка при удалении данных.")


def export_tes_type_service(
    user,
    tes_type_filter=None,
    sort_by="display_order",
    sort_dir="asc",):
    """ Экспортирует данные типов ТЭС в Excel. """

    log_to_db(
        user, "Начата выгрузка таблицы типов ТЭС. Параметры экспорта",
        (
            f"Фильтр по столбцу: Наименование типа ТЭС = {tes_type_filter},"
            f"Сортировка по = {sort_by}, направление сортировки = {sort_dir}."
        )
        , entity_type="tes_type"
    )

    # Базовый запрос
    query = tes_type_query(
        tes_type_filter=tes_type_filter,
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
        entity_type="tes_type")

    # Подготовка данных для Excel
    data = []
    for idx, o in enumerate(items, start=1):
        data.append({
            "№": idx,
            "Наименование": _dash(o.name),
        })

    log_to_db(
        user, 
        "Подготовка данных для экспорта таблицы типов ТЭС в Excel",
        f"Записей для экспорта: {len(data)}", 
        entity_type="tes_type")

    df = pd.DataFrame(data)

    # Создание Excel и авто-ширина столбцов
    output = BytesIO()
    sheet_name = "Типы ТЭС"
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
        "Экспорт таблицы типов ТЭС в Excel завершен", 
        f"Экспортировано записей: {len(data)}", 
        entity_type="tes_type")
    return output

# === all_versions_tes_type start ===
@no_autoflush
def add_tes_type_all_versions_service(data, user):
    from app.refdata.services.refdata_all_versions_common import add_all_versions_records, update_all_versions_records, fk_id_for_version

    def normalize_record(record):
        display_order = record.get("display_order")
        name = (record.get("name") or "").strip()
        if not name:
            raise ValueError("Каждая запись должна содержать 'name'.")
        return {
            "name": name,
            "display_order": display_order,
        }

    def resolve_for_version(clean, version_id):
        return {
            "name": clean["name"],
            "display_order": clean["display_order"],
        }

    return add_all_versions_records(
        data=data,
        user=user,
        model_cls=TesType,
        entity_type="tes_type",
        normalize_record=normalize_record,
        resolve_for_version=resolve_for_version,
        unique_fields=['name', 'display_order']
    )


@no_autoflush
def update_tes_type_all_versions_service(data, user):
    from app.refdata.services.refdata_all_versions_common import add_all_versions_records, update_all_versions_records, fk_id_for_version

    def normalize_record(record):
        tes_type_id = record.get("tes_type_id")
        display_order = record.get("display_order")
        name = (record.get("name") or "").strip()
        if not name:
            raise ValueError("Поле 'name' обязательно для заполнения.")
        return {
            "tes_type_id": tes_type_id,
            "name": name,
            "display_order": display_order,
        }

    def resolve_for_version(clean, version_id):
        return {
            "name": clean["name"],
            "display_order": clean["display_order"],
        }

    return update_all_versions_records(
        data=data,
        user=user,
        model_cls=TesType,
        entity_type="tes_type",
        pk_field="tes_type_id",
        normalize_record=normalize_record,
        resolve_for_version=resolve_for_version,
        tracked_fields=['name', 'display_order'],
        unique_fields=['name', 'display_order'],
        temp_fields=['name'],
        clear_fields=['display_order']
    )
# === all_versions_tes_type end ===
