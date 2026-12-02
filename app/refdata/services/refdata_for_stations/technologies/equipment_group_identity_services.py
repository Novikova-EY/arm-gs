"""Изменение идентичности типа группы без затрагивания Fuel ID и профилей."""

import uuid

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    EquipmentGroupType,
    MAIN_FUEL_TYPES,
    POWER_PLANT_TYPES,
    TECHNOLOGY_BLOCK_TYPES,
)
from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (
    EquipmentGroupTechnology,
)
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import (
    TechnologyAvailability,
)
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
from app.common.services.database_version_filter import (
    apply_version_filter,
    filter_by_explicit_db_version,
    set_db_version_on_create,
)
from app.common.services.tranzaction_services import _commit_with_retry, no_autoflush
from app.logs.services.logging_service import log_to_db
from app.refdata.services.refdata_all_versions_common import all_database_version_ids_for_refdata
from app.refdata.services.refdata_for_stations.technologies.equipment_group_services import (
    _refdata_record_id_for_version,
)


def _ensure_profile(group):
    profile = EquipmentGroupTechnology.query.filter_by(
        source_equipment_group_type_id=group.id
    ).first()
    if profile is None:
        profile = EquipmentGroupTechnology(
            source_equipment_group_type_id=group.id,
            equipment_group_type_id=group.id,
            database_version_id=group.database_version_id,
        )
        db.session.add(profile)
    return profile


def _check_identity_duplicate(name, station_type_id, version_id, exclude_id=None):
    query = filter_by_explicit_db_version(
        EquipmentGroupType.query, EquipmentGroupType, version_id
    ).filter(
        EquipmentGroupType.canonical_equipment_group_id.is_(None),
        EquipmentGroupType.name == name,
    )
    if station_type_id is None:
        query = query.filter(EquipmentGroupType.id_station_type.is_(None))
    else:
        query = query.filter(EquipmentGroupType.id_station_type == station_type_id)
    if exclude_id is not None:
        query = query.filter(EquipmentGroupType.id != exclude_id)
    return query.with_for_update().first()


def _update_identity_rows(anchor, name, station_type_id):
    rows = [anchor, *anchor.legacy_equipment_group_types]
    for row in rows:
        row.name = name
        row.id_station_type = station_type_id


def _parse_display_order(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Порядок отображения должен быть целым числом.") from exc


@no_autoflush
def update_equipment_group_identity_service(data, user):
    if not isinstance(data, list):
        raise ValueError("Данные должны быть предоставлены в виде списка.")

    updated_ids = []
    try:
        with db.session.no_autoflush:
            for record in data:
                try:
                    group_id = int(record.get("equipment_group_id"))
                except (TypeError, ValueError) as exc:
                    raise ValueError("Некорректный ID типа группы оборудования.") from exc
                anchor = db.session.get(EquipmentGroupType, group_id)
                if anchor is None:
                    raise ValueError(f"Тип группы оборудования с ID={group_id} не найден.")
                if anchor.canonical_equipment_group_id is not None:
                    raise ValueError("Изменять можно только основную запись типа группы оборудования.")

                name = (record.get("name") or "").strip()
                if not name:
                    raise ValueError("Поле «Тип группы оборудования» обязательно.")
                try:
                    station_type_id = int(record.get("station_type_id")) if record.get("station_type_id") else None
                except (TypeError, ValueError) as exc:
                    raise ValueError("Некорректный тип станции.") from exc
                if station_type_id is not None and db.session.get(StationType, station_type_id) is None:
                    raise ValueError(f"Тип станции с ID={station_type_id} не найден.")

                has_display_order = "display_order" in record
                display_order = (
                    _parse_display_order(record.get("display_order"))
                    if has_display_order
                    else anchor.display_order
                )
                if (
                    name == anchor.name
                    and station_type_id == anchor.id_station_type
                    and display_order == anchor.display_order
                ):
                    continue
                duplicate = _check_identity_duplicate(
                    name, station_type_id, anchor.database_version_id, exclude_id=anchor.id
                )
                if duplicate is not None:
                    raise ValueError(
                        f"Тип группы «{name}» для выбранного типа станции уже существует."
                    )
                _update_identity_rows(anchor, name, station_type_id)
                profile = _ensure_profile(anchor)
                if has_display_order:
                    profile.display_order = display_order
                updated_ids.append(anchor.id)

        _commit_with_retry()
        log_to_db(
            user,
            "Обновлены типы групп оборудования",
            f"Изменено записей: {len(updated_ids)}; ID: {updated_ids}",
            entity_type="equipment_group",
        )
        return updated_ids
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("Не удалось сохранить типы групп оборудования: нарушена уникальность.") from exc
    except Exception:
        db.session.rollback()
        raise


@no_autoflush
def update_equipment_group_identity_all_versions_service(data, user):
    if not isinstance(data, list):
        raise ValueError("Данные должны быть предоставлены в виде списка.")

    updated_ids = []
    try:
        with db.session.no_autoflush:
            for record in data:
                try:
                    group_id = int(record.get("equipment_group_id"))
                except (TypeError, ValueError) as exc:
                    raise ValueError("Некорректный ID типа группы оборудования.") from exc
                anchor = db.session.get(EquipmentGroupType, group_id)
                if anchor is None or anchor.canonical_equipment_group_id is not None:
                    raise ValueError(f"Основной тип группы с ID={group_id} не найден.")
                if not anchor.ref_uuid:
                    raise ValueError("У типа группы отсутствует ref_uuid.")
                name = (record.get("name") or "").strip()
                if not name:
                    raise ValueError("Поле «Тип группы оборудования» обязательно.")
                has_display_order = "display_order" in record
                display_order = (
                    _parse_display_order(record.get("display_order"))
                    if has_display_order
                    else anchor.display_order
                )
                station_type_source = db.session.get(
                    StationType, record.get("station_type_id") or None
                )
                station_type_uuid = station_type_source.ref_uuid if station_type_source else None
                targets = (
                    EquipmentGroupType.query.filter(
                        EquipmentGroupType.ref_uuid == anchor.ref_uuid,
                        EquipmentGroupType.canonical_equipment_group_id.is_(None),
                    )
                    .order_by(EquipmentGroupType.id)
                    .with_for_update()
                    .all()
                )
                targets = [
                    target for target in targets
                    if target.database_version_id is not None
                ]
                if not targets:
                    targets = [anchor]

                for target in targets:
                    target_station_id = None
                    if station_type_uuid:
                        station = filter_by_explicit_db_version(
                            StationType.query, StationType, target.database_version_id
                        ).filter(StationType.ref_uuid == station_type_uuid).first()
                        if station is None:
                            raise ValueError(
                                f"Тип станции отсутствует в версии БД id={target.database_version_id}."
                            )
                        target_station_id = station.id
                    duplicate = _check_identity_duplicate(
                        name,
                        target_station_id,
                        target.database_version_id,
                        exclude_id=target.id,
                    )
                    if duplicate is not None:
                        raise ValueError(
                            f"В версии БД id={target.database_version_id} тип группы «{name}» уже существует."
                        )
                    _update_identity_rows(target, name, target_station_id)
                    profile = _ensure_profile(target)
                    if has_display_order:
                        profile.display_order = display_order
                    updated_ids.append(target.id)

        _commit_with_retry()
        log_to_db(
            user,
            "Обновлены типы групп оборудования во всех версиях",
            f"Обновлено записей: {len(updated_ids)}; ID: {updated_ids}",
            entity_type="equipment_group",
        )
        return updated_ids
    except Exception:
        db.session.rollback()
        raise


def _new_group(
    name,
    station_type_id,
    version_id,
    ref_uuid=None,
    display_order=None,
    technology_availability_id=None,
    technology_block_type=None,
    tes_type=None,
    main_fuel_type=None,
):
    group = EquipmentGroupType(
        name=name,
        id_station_type=station_type_id,
        database_version_id=version_id,
        ref_uuid=ref_uuid or str(uuid.uuid4()),
    )
    if version_id is None:
        set_db_version_on_create(group)
    db.session.add(group)
    db.session.flush()
    availability_id = technology_availability_id
    if availability_id is None:
        dash_availability = filter_by_explicit_db_version(
            TechnologyAvailability.query, TechnologyAvailability, group.database_version_id
        ).filter(TechnologyAvailability.name == "–").first()
        availability_id = dash_availability.id if dash_availability else None
    profile = EquipmentGroupTechnology(
        source_equipment_group_type_id=group.id,
        equipment_group_type_id=group.id,
        database_version_id=group.database_version_id,
        display_order=display_order,
        id_technology_availability=availability_id,
        technology_block_type=technology_block_type,
        tes_type=tes_type,
        main_fuel_type=main_fuel_type,
    )
    group.technology_profiles.append(profile)
    db.session.add(profile)
    return group, profile


def add_equipment_group_identity_service(data, user, *, all_versions=False):
    if not isinstance(data, list):
        raise ValueError("Данные должны быть предоставлены в виде списка.")

    created_ids = []
    try:
        with db.session.no_autoflush:
            for record in data:
                name = (record.get("name") or "").strip()
                if not name:
                    raise ValueError("Поле «Тип группы оборудования» обязательно.")
                display_order = _parse_display_order(record.get("display_order"))
                technology_block_type = (record.get("technology_block_type") or "").strip() or None
                tes_type = (record.get("tes_type") or "").strip() or None
                main_fuel_type = (record.get("main_fuel_type") or "").strip() or None
                if technology_block_type not in (None, *TECHNOLOGY_BLOCK_TYPES):
                    raise ValueError("Недопустимый тип блочности.")
                if tes_type not in (None, *POWER_PLANT_TYPES):
                    raise ValueError("Недопустимый тип АЭС/ТЭС.")
                if main_fuel_type not in (None, *MAIN_FUEL_TYPES):
                    raise ValueError("Недопустимый тип основного топлива.")
                try:
                    technology_availability_id = (
                        int(record.get("technology_availability_id"))
                        if record.get("technology_availability_id")
                        else None
                    )
                except (TypeError, ValueError) as exc:
                    raise ValueError("Недопустимая доступность технологии.") from exc
                if (
                    technology_availability_id is not None
                    and db.session.get(TechnologyAvailability, technology_availability_id) is None
                ):
                    raise ValueError("Выбранная доступность технологии не найдена.")
                try:
                    source_station_id = int(record.get("station_type_id")) if record.get("station_type_id") else None
                except (TypeError, ValueError) as exc:
                    raise ValueError("Некорректный тип станции.") from exc
                source_station = db.session.get(StationType, source_station_id) if source_station_id else None
                if source_station_id is not None and source_station is None:
                    raise ValueError(f"Тип станции с ID={source_station_id} не найден.")

                version_ids = all_database_version_ids_for_refdata() if all_versions else [None]
                shared_ref_uuid = str(uuid.uuid4())
                for version_id in version_ids:
                    station_type_id = source_station_id
                    if all_versions:
                        station_type_id = _refdata_record_id_for_version(
                            StationType, source_station_id, version_id, "Тип станции"
                        ) if source_station_id is not None else None
                    if _check_identity_duplicate(name, station_type_id, version_id):
                        raise ValueError(
                            f"Тип группы «{name}» для выбранного типа станции уже существует "
                            f"в версии БД id={version_id}."
                        )
                    target_availability_id = technology_availability_id
                    if all_versions and technology_availability_id is not None:
                        target_availability_id = _refdata_record_id_for_version(
                            TechnologyAvailability,
                            technology_availability_id,
                            version_id,
                            "Тип доступности технологии",
                        )
                    group, _profile = _new_group(
                        name,
                        station_type_id,
                        version_id,
                        shared_ref_uuid,
                        display_order,
                        technology_availability_id=target_availability_id,
                        technology_block_type=technology_block_type,
                        tes_type=tes_type,
                        main_fuel_type=main_fuel_type,
                    )
                    created_ids.append(group.id)

        _commit_with_retry()
        log_to_db(
            user,
            "Созданы типы групп оборудования",
            f"Создано записей: {len(created_ids)}; ID: {created_ids}",
            entity_type="equipment_group",
        )
        return created_ids
    except Exception:
        db.session.rollback()
        raise
