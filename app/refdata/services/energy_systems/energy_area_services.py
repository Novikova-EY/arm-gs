"""Сервисный модуль: Энергозоны"""

from app.extensions import db
from app.refdata.services.column_filters import filter_refdata_query, paginate_refdata
from sqlalchemy import or_, text, func
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.exc import IntegrityError
import pandas as pd
from io import BytesIO 
from config import SCHEMA_REFDATA

# Модели
from app.refdata.models.energy_systems.regional_energy_system_model import RegionalEnergySystem
from app.refdata.models.energy_systems.union_energy_system_model import UnionEnergySystem
from app.refdata.models.energy_systems.energy_area_model import EnergyArea

from app.refdata.models.territories.regional_district_model import RegionalDistrict
from app.refdata.services.filter_values import parse_multi_filter_ids

# Сервисы
from app.common.services.get_services.territories.regional_district_get_services import (
    get_regional_district_name,
)
from app.common.services.get_services.energy_systems.regional_energy_system_get_services import (
    get_regional_energy_system_name,
)
from app.common.services.get_services.energy_systems.union_energy_system_get_services import (
    get_union_energy_system_name,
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
from app.common.services.database_version_filter import (
    apply_version_filter,
    set_db_version_on_create,
)

# Логирование
from app.logs.services.logging_service import log_to_db
from app.logs.services.field_names_ru import format_field_change, get_field_name_ru


COLUMN_FILTER_FIELDS = ("name", "regional_district", "regional_energy_system", "union_energy_system")


def energy_area_query(
    energy_area_filter=None,
    regional_district_filter=None,
    regional_energy_system_filter=None,
    union_energy_system_filter=None,
    sort_by="id",
    sort_dir="asc"):
    """ Базовый запрос для выборки ОЭС с фильтрацией и сортировкой. """

    # Валидные поля сортировки
    allowed_sort_by = {"id", "name", "regional_district", "regional_energy_system", "union_energy_system"}
    sort_by = sort_by if sort_by in allowed_sort_by else "id"

    sort_dir = "desc" if (sort_dir or "asc").lower() == "desc" else "asc"
    desc_order = (sort_dir == "desc")

    # Безопасная конвертация ID-фильтров
    regional_district_ids = parse_multi_filter_ids(regional_district_filter)
    regional_energy_system_ids = parse_multi_filter_ids(regional_energy_system_filter)
    union_energy_system_ids = parse_multi_filter_ids(union_energy_system_filter)
    regional_district_id = _to_int_or_none(regional_district_filter) if regional_district_ids is None else None
    regional_energy_system_id = _to_int_or_none(regional_energy_system_filter) if regional_energy_system_ids is None else None
    union_energy_system_id = _to_int_or_none(union_energy_system_filter) if union_energy_system_ids is None else None

    # Базовый запрос
    query = (
        EnergyArea.query
        .options(
            joinedload(EnergyArea.regional_district)
        )
        .filter(EnergyArea.id > 0)
    )
    query = apply_version_filter(query, EnergyArea)

    # Фильтрация по названию/ID энергорайона (ИЛИ)
    if energy_area_filter:
        query = query.filter(
            or_(
                EnergyArea.name.ilike(f"%{energy_area_filter}%"),
            )
        )

    # Фильтр по субъекту РФ (через прямую связь)
    if regional_district_filter:
        query = query.join(EnergyArea.regional_district)
        if regional_district_ids is not None:
            query = query.filter(RegionalDistrict.id.in_(regional_district_ids))
        elif regional_district_id is not None:
            query = query.filter(RegionalDistrict.id == regional_district_id)
        else:
            query = query.filter(RegionalDistrict.name.ilike(f"%{regional_district_filter}%"))

    # Фильтр по региональной энергосистеме (через прямую связь)
    if regional_energy_system_filter:
        query = query.join(EnergyArea.regional_district)
        if regional_energy_system_ids is not None:
            query = query.filter(
                RegionalDistrict.regional_energy_systems.any(
                    RegionalEnergySystem.id.in_(regional_energy_system_ids)
                )
            )
        elif regional_energy_system_id is not None:
            query = query.filter(
                RegionalDistrict.regional_energy_systems.any(
                    RegionalEnergySystem.id == regional_energy_system_id
                )
            )
        else:
            query = query.filter(
                RegionalDistrict.regional_energy_systems.any(
                    RegionalEnergySystem.name.ilike(f"%{regional_energy_system_filter}%")
                )
            )

    # Фильтр по ОЭС (через РЭС -> ОЭС)
    if union_energy_system_filter:
        query = query.join(EnergyArea.regional_district)
        if union_energy_system_ids is not None:
            query = query.filter(
                RegionalDistrict.regional_energy_systems.any(
                    RegionalEnergySystem.union_energy_system.has(
                        UnionEnergySystem.id.in_(union_energy_system_ids)
                    )
                )
            )
        elif union_energy_system_id is not None:
            query = query.filter(
                RegionalDistrict.regional_energy_systems.any(
                    RegionalEnergySystem.union_energy_system.has(
                        UnionEnergySystem.id == union_energy_system_id
                    )
                )
            )
        else:
            query = query.filter(
                RegionalDistrict.regional_energy_systems.any(
                    RegionalEnergySystem.union_energy_system.has(
                        UnionEnergySystem.name.ilike(f"%{union_energy_system_filter}%")
                    )
                )
            )
        
    # Сортировка
    if sort_by == "name":
        query = query.order_by(EnergyArea.name.desc() if desc_order else EnergyArea.name.asc())

    elif sort_by == "regional_district":
        query = (
            query.outerjoin(EnergyArea.regional_district)
                 .order_by(
                     RegionalDistrict.name.desc() if desc_order else RegionalDistrict.name.asc(),
                     EnergyArea.id.desc() if desc_order else EnergyArea.id.asc()
                 )
        )

    elif sort_by == "regional_energy_system":
        res_key_sq = (
            db.session.query(
                RegionalDistrict.id.label("rd_id"),
                func.min(RegionalEnergySystem.name).label("res_sort_key"),
            )
            .select_from(RegionalDistrict)
            .outerjoin(RegionalDistrict.regional_energy_systems)
            .group_by(RegionalDistrict.id)
            .subquery()
        )
            
        query = (
            query
            .outerjoin(EnergyArea.regional_district)
            .outerjoin(res_key_sq, res_key_sq.c.rd_id == RegionalDistrict.id)
            .order_by(
                res_key_sq.c.res_sort_key.desc() if desc_order else res_key_sq.c.res_sort_key.asc(),
                EnergyArea.id.desc() if desc_order else EnergyArea.id.asc(),
            )
        )

    elif sort_by == "union_energy_system":
        ues_key_sq = (
            db.session.query(
                RegionalDistrict.id.label("rd_id"),
                func.min(UnionEnergySystem.name).label("ues_sort_key"),
            )
            .select_from(RegionalDistrict)
            .outerjoin(RegionalDistrict.regional_energy_systems)
            .outerjoin(RegionalEnergySystem.union_energy_system)
            .group_by(RegionalDistrict.id)
            .subquery()
        )
        query = (
            query
            .outerjoin(EnergyArea.regional_district)
            .outerjoin(ues_key_sq, ues_key_sq.c.rd_id == RegionalDistrict.id)
            .order_by(
                ues_key_sq.c.ues_sort_key.desc() if desc_order else ues_key_sq.c.ues_sort_key.asc(),
                EnergyArea.id.desc() if desc_order else EnergyArea.id.asc(),
            )
        )
    
    else:  # "id"
        query = query.order_by(EnergyArea.id.desc() if desc_order else EnergyArea.id.asc())

    # Исключаем запись "Не указано" (id=0)
    query = query.filter(EnergyArea.id.isnot(None), EnergyArea.id > 0)

    return query


@no_autoflush
def get_energy_area_list(
        page, 
        per_page, 
        energy_area_filter=None, 
        regional_district_filter=None, 
        regional_energy_system_filter=None, 
        union_energy_system_filter=None, 
        sort_by="id", 
        sort_dir="asc"):
    """ Получает список энергорайонов с пагинацией, фильтрацией и сортировкой. """

    # Базовый запрос
    query = energy_area_query(
        energy_area_filter=energy_area_filter,
        regional_district_filter=regional_district_filter,
        regional_energy_system_filter=regional_energy_system_filter,
        union_energy_system_filter=union_energy_system_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )

    # Пагинация
    return paginate_refdata(
        query, COLUMN_FILTER_FIELDS,
        page=page, per_page=per_page,
    )


@no_autoflush
def update_energy_area_service(data, user):
    """ Обновление данных по энергорайонам. """
        
    if not isinstance(data, list):
        raise ValueError(f"Данные должны быть предоставлены в виде списка словарей.")

    updated_ids = []

    log_to_db(
        user, 
        "Получены данные для обновления списка энергорайонов", 
        f"{data}",
        entity_type="energy_area")

    with db.session.no_autoflush:
        for record in data:
            energy_area_id = record.get("energy_area_id")
            name = record.get("name")
            regional_district_id = record.get("regional_district_id")

           # Проверки на валидность данных
            if not name or not regional_district_id:
                log_to_db(
                    user, 
                    "Ошибка валидации", 
                    f"Запись: {record}", 
                    entity_type="energy_area",
                    entity_id=energy_area_id)
                raise ValueError(f"Каждая запись должна содержать 'name' и 'regional_district'. Данные: {record}")
            
            obj = db.session.get(EnergyArea, energy_area_id)
            if not obj:
                log_to_db(
                    user, 
                    "Ошибка валидации", 
                    f"Запись с ID «{energy_area_id}» не найдена.", 
                    entity_type="energy_area", 
                    entity_id=energy_area_id)
                raise ValueError(f"Запись с ID «{energy_area_id}» не найдена.")

            # Проверка уникальности name только если меняется
            if name != (obj.name or ""):
                q = (apply_version_filter(EnergyArea.query, EnergyArea)
                     .filter(EnergyArea.name == name,
                             EnergyArea.id != energy_area_id))
                if q.first():
                    log_to_db(
                        user, 
                        "Ошибка валидации", 
                        f"Запись с наименованием «{name}» уже существует.", 
                        entity_type="energy_area",
                        entity_id=energy_area_id)
                    raise ValueError(f"Запись с именем «{name}» уже существует.")
            
            changes = []

            if name != (obj.name or ""):
                changes.append(format_field_change("name", obj.name or "не указано", name, "energy_area"))
                obj.name = name
            
            # Проверка наличия субъекта РФ
            if "regional_district_id" in record:
                new_val = _to_int_or_none(record.get("regional_district_id"), keep_zero=False)
                if new_val != obj.id_regional_district:
                    new_obj = db.session.get(RegionalDistrict, new_val) if new_val is not None else None
                    if new_val is not None and not new_obj:
                        raise ValueError(f"Субъект РФ с id={new_val} не найден.")
                    
                    prev_obj = db.session.get(RegionalDistrict, obj.id_regional_district) if obj.id_regional_district else None
                    old_name = prev_obj.name if prev_obj else "не указано"
                    new_name = new_obj.name if new_obj else "не указано"
                    changes.append(format_field_change("id_regional_district", old_name, new_name, "energy_area"))
                    obj.id_regional_district = new_val
            
            # Если есть реальные изменения – лог и добавление в список
            if changes:
                log_to_db(
                    user, 
                    f"Обновлен энергорайон: {name}", 
                    f"Изменения: {'; '.join(changes)}", 
                    entity_type="energy_area", 
                    entity_id=energy_area_id)
                updated_ids.append(energy_area_id)

        db.session.flush()

    try:
        # Сохранение изменений в базе данных
        # Фиксация транзакции (устойчивый коммит)
        _commit_with_retry()

        if updated_ids:
            log_to_db(
                user, 
                "Сохранены изменения по энергорайонам", 
                f"Измененных записей: {len(updated_ids)} (id: {updated_ids})", 
                entity_type="energy_area")
        else:
            log_to_db(
                user, 
                "Изменений по энергорайонам не обнаружено", 
                "", 
                entity_type="energy_area")
            
        return updated_ids

    except IntegrityError as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Ошибка сохранения энергорайона(уникальность/целостность)", 
            str(e), 
            entity_type="energy_area")
        raise ValueError(f"Ошибка сохранения данных. Возможно, нарушены уникальные ограничения или внешние ключи.")
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Неизвестная ошибка при сохранении энергорайонов", 
            str(e), 
            entity_type="energy_area")
        raise ValueError(f"Произошла ошибка при обновлении данных: {e}")


@no_autoflush
def add_energy_area_service(data, user):
    """ Создание новой записи: энергорайон """
        
    if not isinstance(data, list):
        raise ValueError(f"Данные должны быть предоставлены в виде списка словарей.")

    def _do_insert():
        with db.session.no_autoflush:
            # Итерация по входным данным (валидация/применение)
            for record in data:
                name = record.get("name")
                regional_district_id = _to_int_or_none(record.get("regional_district_id"), keep_zero=False)

                if not name or not regional_district_id:
                    log_to_db(
                        user, 
                        "Ошибка валидации", 
                        f"Запись: {record}", 
                        entity_type="energy_area")
                    raise ValueError(f"Каждая запись должна содержать 'name' и 'regional_district_id'. Данные: {record}")

                # Проверяем существование субъекта РФ
                rd_obj = db.session.get(RegionalDistrict, regional_district_id)
                if not rd_obj:
                    raise ValueError(f"Субъект РФ с id={regional_district_id} не найден.")

                # Проверяем уникальность name
                dup = (apply_version_filter(EnergyArea.query, EnergyArea)
                        .filter(EnergyArea.name == name)
                        .with_for_update().first())
                if dup:
                    raise ValueError(f"Запись с именем «{name}» уже существует.")

                # Создаем новую запись
                obj = EnergyArea(
                    name=name,
                    id_regional_district=regional_district_id,
                )
                set_db_version_on_create(obj)
                db.session.add(obj)
                db.session.flush()  # получить id без полного коммита

                log_to_db(
                    user, 
                    "Создан энергорайон",
                    (
                        f"Наименование: {name}; "
                        f"Субъект РФ: {get_regional_district_name(regional_district_id)}"
                    ), 
                    entity_type="energy_area", 
                    entity_id=obj.id)

    try:
        _do_insert()
        _commit_with_retry()
        return None

    except IntegrityError:
        db.session.rollback()
        quick_fix_seq(SCHEMA_REFDATA, "energy_areas")
        _do_insert()
        _commit_with_retry()
        return None
    except Exception as e:
        db.session.rollback()
        log_to_db(
            user, 
            "Ошибка сохранения энергорайонв", 
            str(e), 
            entity_type="energy_area")
        raise ValueError(f"Ошибка при добавлении/обновлении записей: {e}")


@no_autoflush
def delete_energy_area_service(ids, user):
    """Удаляет записи энергорайонов по переданным ID."""

    if not isinstance(ids, (list, tuple)) or not ids:
        raise ValueError(f"Не переданы ID для удаления.")

    log_to_db(
        user, 
        "Удаление энергорайонов", 
        f"Переданы ID для удаления: {ids}",
        entity_type="energy_area")

    successful_deletes = 0
    deleted_names = []
    not_found = []
    invalid = []

    for ea_id in ids:
        try:
            energy_area_id = _to_int_or_none(ea_id, keep_zero=False)
        except (TypeError, ValueError):
            invalid.append(ea_id)
            log_to_db(
                user, 
                "Ошибка удаления энергорайона'", 
                f"Некорректный ID: {ea_id}", 
                entity_type="energy_area",
                entity_id=ea_id)
            continue

        obj = _locked_get(EnergyArea, energy_area_id)
        if obj:
            name = obj.name or f"ID={energy_area_id}"
            db.session.delete(obj)
            successful_deletes += 1
            deleted_names.append(name)
            log_to_db(
                user, 
                "Удален энергорайон", 
                f"{name}", 
                entity_type="energy_area",
                entity_id=energy_area_id)
        else:
            not_found.append(energy_area_id)
            log_to_db(
                user, 
                "Ошибка удаления энергорайона", 
                f"Энергорайон с ID={energy_area_id} не найден.", 
                entity_type="energy_area",
                entity_id=energy_area_id)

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
            "Ошибка удаления энергорайонов", 
            str(e), 
            entity_type="energy_area",
            entity_id=energy_area_id)
        raise ValueError(f"Ошибка при удалении данных.")

    
def export_energy_area_service(
        user, 
        energy_area_filter=None, 
        regional_district_filter=None, 
        regional_energy_system_filter=None, 
        union_energy_system_filter=None, 
        sort_by="id", 
        sort_dir="asc"):
    """ Экспортирует данные списка энергорайонов в Excel. """

    log_to_db(
        user, 
        "Начата выгрузка таблицы энергорайонов. Параметры экспорта",
        (
            f"Фильтр по столбцу: Наименование энергорайона = {energy_area_filter},"
            f"Фильтр по столбцу: Субъект РФ = {get_regional_district_name(regional_district_filter)},"
            f"Фильтр по столбцу: Региональная энергосистема = {get_regional_energy_system_name(regional_energy_system_filter)},"
            f"Фильтр по столбцу: ОЭС = {get_union_energy_system_name(union_energy_system_filter)},"
            f"Сортировка по = {sort_by}, направление сортировки = {sort_dir}."
        ),
        entity_type="energy_area")

    # Базовый запрос
    query = energy_area_query(
        energy_area_filter=energy_area_filter,
        regional_district_filter=regional_district_filter,
        regional_energy_system_filter=regional_energy_system_filter,
        union_energy_system_filter=union_energy_system_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )

    # Получение данных
    query = filter_refdata_query(query, COLUMN_FILTER_FIELDS)
    items = query.all()
    
    # Подготовка данных для Excel
    data = []
    for idx, o in enumerate(items, start=1):
        data.append({
            "№": idx,
            "Наименование": _dash(o.name),
            "Субъект РФ": getattr(o.regional_district.name, "name", "Не указан") or "Не указан",
            "Региональная энергосистема": getattr(o.regional_energy_system.name, "name", "Не указана") or "Не указана",
            "ОЭС": getattr(o.union_energy_system.name, "name", "Не указана") or "Не указана",
        })

    log_to_db(
        user, 
        "Подготовка данных для экспорта таблицы энергорайонов в Excel",
        f"Записей для экспорта: {len(data)}",
        entity_type="energy_area")

    # Подготовка данных к записи в Excel
    df = pd.DataFrame(data)

    # Создание Excel и авто-ширина столбцов
    output = BytesIO()
    sheet_name = "Энергорайоны"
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
        "Экспорт таблицы энергорайонов в Excel завершен", 
        f"Экспортировано записей: {len(data)}",
        entity_type="energy_area")

    return output





# === all_versions_energy_area start ===
@no_autoflush
def add_energy_area_all_versions_service(data, user):
    from app.refdata.services.refdata_all_versions_common import add_all_versions_records, update_all_versions_records, fk_id_for_version
    from app.refdata.models.territories.regional_district_model import RegionalDistrict

    def normalize_record(record):
        name = (record.get("name") or "").strip()
        regional_district_id = _to_int_or_none(record.get("regional_district_id"), keep_zero=False)
        if not name or not regional_district_id:
            raise ValueError("Каждая запись должна содержать 'name' и 'regional_district_id'.")
        return {
            "name": name,
            "regional_district_id": regional_district_id,
        }

    def resolve_for_version(clean, version_id):
        return {
            "name": clean["name"],
            "id_regional_district": fk_id_for_version(RegionalDistrict, clean["regional_district_id"], version_id),
        }

    return add_all_versions_records(
        data=data,
        user=user,
        model_cls=EnergyArea,
        entity_type="energy_area",
        normalize_record=normalize_record,
        resolve_for_version=resolve_for_version,
        unique_fields=['name']
    )


@no_autoflush
def update_energy_area_all_versions_service(data, user):
    from app.refdata.services.refdata_all_versions_common import add_all_versions_records, update_all_versions_records, fk_id_for_version
    from app.refdata.models.territories.regional_district_model import RegionalDistrict

    def normalize_record(record):
        energy_area_id = record.get("energy_area_id")
        name = (record.get("name") or "").strip()
        regional_district_id = _to_int_or_none(record.get("regional_district_id"), keep_zero=False)
        if not name or not regional_district_id:
            raise ValueError("Каждая запись должна содержать 'name' и 'regional_district_id'.")
        return {
            "energy_area_id": energy_area_id,
            "name": name,
            "regional_district_id": regional_district_id,
        }

    def resolve_for_version(clean, version_id):
        return {
            "name": clean["name"],
            "id_regional_district": fk_id_for_version(RegionalDistrict, clean["regional_district_id"], version_id),
        }

    return update_all_versions_records(
        data=data,
        user=user,
        model_cls=EnergyArea,
        entity_type="energy_area",
        pk_field="energy_area_id",
        normalize_record=normalize_record,
        resolve_for_version=resolve_for_version,
        tracked_fields=['name', 'id_regional_district'],
        unique_fields=['name'],
        temp_fields=['name'],
        clear_fields=[]
    )
# === all_versions_energy_area end ===
