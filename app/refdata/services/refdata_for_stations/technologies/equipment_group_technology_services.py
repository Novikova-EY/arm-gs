"""Сервисы для характеристик типов групп оборудования."""

from sqlalchemy.orm import joinedload

from app.extensions import db
from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (
    EquipmentGroupTechnology,
)
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    EquipmentGroupType,
    MAIN_FUEL_TYPES,
    POWER_PLANT_TYPES,
    TECHNOLOGY_BLOCK_TYPES,
)
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import (
    TechnologyAvailability,
)
from app.refdata.services.column_filters import filter_refdata_query, paginate_refdata
from app.common.services.database_version_filter import apply_version_filter
from app.common.services.help_services import _dash
from app.common.services.tranzaction_services import _commit_with_retry, no_autoflush
from app.logs.services.logging_service import log_to_db


COLUMN_FILTER_FIELDS = (
    "__row_number__",
    "display_order",
    "equipment_group_type.name",
    "equipment_group_type.station_type.name",
    "tes_type",
    "technology_block_type",
    "main_fuel_type",
    "technology_availability",
)


def equipment_group_technology_query(*, search=None, sort_by="display_order", sort_dir="asc"):
    query = apply_version_filter(
        EquipmentGroupTechnology.query, EquipmentGroupTechnology
    ).options(
        joinedload(EquipmentGroupTechnology.equipment_group_type).joinedload(
            EquipmentGroupType.station_type
        ),
        joinedload(EquipmentGroupTechnology.technology_availability),
    )
    if search or sort_by == "name":
        query = query.join(EquipmentGroupTechnology.equipment_group_type)
    if search:
        query = query.filter(EquipmentGroupType.name.ilike(f"%{search}%"))

    sort_columns = {
        "display_order": EquipmentGroupTechnology.display_order,
        "name": EquipmentGroupType.name,
        "main_fuel_type": EquipmentGroupTechnology.main_fuel_type,
        "availability": EquipmentGroupTechnology.id_technology_availability,
    }
    column = sort_columns.get(sort_by, EquipmentGroupTechnology.display_order)
    ordering = column.desc() if (sort_dir or "asc").lower() == "desc" else column.asc()
    return query.order_by(
        EquipmentGroupTechnology.display_order.is_(None),
        ordering,
        EquipmentGroupTechnology.id,
    )


@no_autoflush
def get_equipment_group_technology_list(page=1, per_page=25, search=None):
    query = equipment_group_technology_query(search=search)
    rows = query.all()
    for index, row in enumerate(rows, start=1):
        row._refdata_display_number = index
    pagination = paginate_refdata(
        query,
        COLUMN_FILTER_FIELDS,
        page=page,
        per_page=per_page,
    )
    pagination.equipment_group_names = sorted({
        row.equipment_group_type.name
        for row in rows
        if row.equipment_group_type and row.equipment_group_type.name
    })
    station_types = {
        row.equipment_group_type.station_type.id: row.equipment_group_type.station_type
        for row in rows
        if row.equipment_group_type and row.equipment_group_type.station_type
    }
    pagination.station_types = sorted(
        station_types.values(), key=lambda station_type: (station_type.display_order is None, station_type.display_order or 0, station_type.name)
    )
    return pagination


@no_autoflush
def update_equipment_group_technology_service(data, user):
    if not isinstance(data, list):
        raise ValueError("Данные должны быть предоставлены в виде списка.")

    updated_ids = []
    try:
        with db.session.no_autoflush:
            for record in data:
                try:
                    profile_id = int(record.get("profile_id"))
                except (TypeError, ValueError) as exc:
                    raise ValueError("Некорректный ID характеристики типа группы.") from exc
                profile = db.session.get(EquipmentGroupTechnology, profile_id)
                if profile is None:
                    raise ValueError(f"Характеристика с ID={profile_id} не найдена.")

                try:
                    display_order = (
                        int(record["display_order"])
                        if str(record.get("display_order", "")).strip()
                        else None
                    )
                except (TypeError, ValueError) as exc:
                    raise ValueError("Порядок отображения должен быть целым числом.") from exc
                if display_order is not None and display_order < 0:
                    raise ValueError("Порядок отображения не может быть отрицательным.")

                availability_id = record.get("technology_availability_id") or None
                if availability_id is None:
                    raise ValueError("Выберите доступность технологии.")
                if availability_id is not None:
                    try:
                        availability_id = int(availability_id)
                    except (TypeError, ValueError) as exc:
                        raise ValueError("Некорректная доступность технологии.") from exc
                    availability = db.session.get(TechnologyAvailability, availability_id)
                    if (
                        availability is None
                        or availability.database_version_id != profile.database_version_id
                        or (availability.name or "").strip().casefold()
                        not in {"открытая", "закрытая", "–"}
                    ):
                        raise ValueError("Выбранная доступность отсутствует в версии этой записи.")
                else:
                    availability = None

                block_type = (record.get("technology_block_type") or "").strip() or None
                tes_type = (record.get("tes_type") or "").strip() or None
                main_fuel_type = (record.get("main_fuel_type") or "").strip() or None
                if block_type not in (None, *TECHNOLOGY_BLOCK_TYPES):
                    raise ValueError("Тип блочности должен быть «Блочная» или «Неблочная».")
                if tes_type not in (None, *POWER_PLANT_TYPES):
                    raise ValueError("Недопустимый тип АЭС/ТЭС.")
                if main_fuel_type not in (None, *MAIN_FUEL_TYPES):
                    raise ValueError("Недопустимый тип основного топлива.")

                before = (
                    profile.display_order,
                    profile.id_technology_availability,
                    profile.technology_block_type,
                    profile.tes_type,
                    profile.main_fuel_type,
                )
                after = (
                    display_order,
                    availability_id,
                    block_type,
                    tes_type,
                    main_fuel_type,
                )
                if before == after:
                    continue

                profile.display_order = display_order
                profile.technology_availability = availability
                profile.technology_block_type = block_type
                profile.tes_type = tes_type
                profile.main_fuel_type = main_fuel_type
                updated_ids.append(profile_id)

        _commit_with_retry()
        log_to_db(
            user,
            "Обновлены характеристики типов групп оборудования",
            f"Изменено записей: {len(updated_ids)}; ID: {updated_ids}",
            entity_type="equipment_group_technology",
        )
        return updated_ids
    except Exception:
        db.session.rollback()
        raise


def export_equipment_group_technology_service(user, search=None):
    from io import BytesIO
    import pandas as pd

    query = equipment_group_technology_query(search=search)
    rows = query.all()
    for index, row in enumerate(rows, start=1):
        row._refdata_display_number = index
    query = filter_refdata_query(query, COLUMN_FILTER_FIELDS, rows=rows)
    rows = query.all()
    data = [
        {
            "Порядок отображения": _dash(row.display_order),
            "Тип группы оборудования": _dash(
                row.equipment_group_type.name if row.equipment_group_type else None
            ),
            "Тип станции": _dash(
                row.equipment_group_type.station_type.name
                if row.equipment_group_type and row.equipment_group_type.station_type
                else None
            ),
            "Доступность технологии": _dash(
                row.technology_availability.name if row.technology_availability else None
            ),
            "Тип блочности": _dash(row.technology_block_type),
            "Тип АЭС/ТЭС": _dash(row.tes_type),
            "Тип основного топлива": _dash(row.main_fuel_type),
        }
        for row in rows
    ]
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame(data).to_excel(writer, index=False, sheet_name="Доступность технологий")
    output.seek(0)
    log_to_db(
        user,
        "Экспорт характеристик типов групп оборудования",
        f"Экспортировано записей: {len(data)}",
        entity_type="equipment_group_technology",
    )
    return output
