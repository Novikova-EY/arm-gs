#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Назначает тип группы оборудования агрегатам ГЭС отдельно в каждой версии БД.

Обычные агрегаты получают справочную запись «ГЭС», планируемые – «ГЭС_новая».
Планируемым считается агрегат с ожидаемым годом или датой ввода и без фактического
года/даты ввода или присоединения.

По умолчанию скрипт только показывает план. Для записи запустите:
    python scripts/fill_hydro_machine_equipment_group_types.py --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func

from app import create_app
from app.common.models.database_version_model import DatabaseVersion
from app.extensions import db
from app.generation.models.machine.machine_model import Machine
from app.generation.models.station.station_model import Station
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    EquipmentGroupType,
)

HYDRO_TYPE_NAME = "ГЭС"
HYDRO_GROUP_NAME = "ГЭС"
PLANNED_HYDRO_GROUP_NAME = "ГЭС_новая"


def is_planned_hydro_machine(machine: Machine) -> bool:
    """Return whether a machine has a planned start but no recorded start fact."""
    has_expected_start = bool(
        getattr(machine, "date_exploitation_expected", None)
        or (getattr(machine, "date_exploitation_date_expected", None) or "").strip()
    )
    has_actual_start = bool(
        getattr(machine, "date_exploitation", None)
        or getattr(machine, "date_commission_year", None)
        or (getattr(machine, "date_commission_fact", None) or "").strip()
        or (getattr(machine, "date_joining_fact", None) or "").strip()
    )
    return has_expected_start and not has_actual_start


@dataclass
class Assignment:
    machine: Machine
    equipment_group_id: int
    group_name: str
    version_id: int


def _group_id_for_version(version_id: int, station_type_id: int, name: str) -> int:
    matches = (
        EquipmentGroupType.query.filter_by(
            database_version_id=version_id,
            id_station_type=station_type_id,
            name=name,
        )
        .order_by(EquipmentGroupType.id.asc())
        .all()
    )
    if len(matches) != 1:
        raise ValueError(
            f"Для версии БД id={version_id} не найдена однозначная запись "
            f"«{name}» типа электростанции id={station_type_id} "
            f"(найдено: {len(matches)})."
        )
    return matches[0].id


def build_assignments() -> tuple[list[Assignment], dict[int, dict[str, int]], int, int]:
    hydro_stations = (
        db.session.query(Station)
        .join(StationType, Station.id_station_type == StationType.id)
        .filter(func.lower(func.trim(StationType.name)) == HYDRO_TYPE_NAME.lower())
        .order_by(Station.database_version_id, Station.id)
        .all()
    )

    stations_by_version: dict[int, list[Station]] = defaultdict(list)
    unversioned_stations = 0
    for station in hydro_stations:
        if station.database_version_id is None:
            unversioned_stations += 1
            continue
        stations_by_version[station.database_version_id].append(station)

    assignments: list[Assignment] = []
    stats: dict[int, dict[str, int]] = {}
    version_rows = {
        version.id: version
        for version in DatabaseVersion.query.order_by(DatabaseVersion.id.asc()).all()
    }
    unknown_versions = sorted(set(stations_by_version) - set(version_rows))
    if unknown_versions:
        raise ValueError(f"Не найдены версии БД с id: {unknown_versions}.")

    mismatched_machines = 0
    missing_groups: list[str] = []
    for version_id, stations in stations_by_version.items():
        station_ids = [station.id for station in stations]
        station_type_ids = {station.id_station_type for station in stations}
        if None in station_type_ids or len(station_type_ids) != 1:
            raise ValueError(
                f"В версии БД id={version_id} у электростанций ГЭС "
                "неоднозначный или пустой тип электростанции."
            )
        station_type_id = next(iter(station_type_ids))
        try:
            group_ids = {
                HYDRO_GROUP_NAME: _group_id_for_version(
                    version_id, station_type_id, HYDRO_GROUP_NAME
                ),
                PLANNED_HYDRO_GROUP_NAME: _group_id_for_version(
                    version_id, station_type_id, PLANNED_HYDRO_GROUP_NAME
                ),
            }
        except ValueError as error:
            missing_groups.append(str(error))
            continue

        machines = (
            Machine.query.filter(Machine.id_station.in_(station_ids))
            .order_by(Machine.id.asc())
            .all()
        )
        version_stats = {
            "stations": len(stations),
            "machines": 0,
            "planned": 0,
            "changed": 0,
        }
        for machine in machines:
            if machine.database_version_id != version_id:
                mismatched_machines += 1
                continue
            is_planned = is_planned_hydro_machine(machine)
            group_name = (
                PLANNED_HYDRO_GROUP_NAME if is_planned else HYDRO_GROUP_NAME
            )
            target_id = group_ids[group_name]
            version_stats["machines"] += 1
            version_stats["planned"] += int(is_planned)
            if machine.id_equipment_group != target_id:
                version_stats["changed"] += 1
                assignments.append(
                    Assignment(
                        machine=machine,
                        equipment_group_id=target_id,
                        group_name=group_name,
                        version_id=version_id,
                    )
                )
        stats[version_id] = version_stats

    if missing_groups:
        raise ValueError(
            "Не все версии БД содержат однозначные записи справочника, "
            "необходимые для заполнения агрегатов ГЭС:\n- "
            + "\n- ".join(missing_groups)
        )

    return assignments, stats, unversioned_stations, mismatched_machines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Записать изменения в БД. Без этого параметра выполняется проверочный просмотр.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Не запрашивать подтверждение перед записью.",
    )
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        try:
            assignments, stats, unversioned_stations, mismatched_machines = (
                build_assignments()
            )
            print("Заполнение поля «Тип группы оборудования» для агрегатов ГЭС")
            for version_id, values in sorted(stats.items()):
                print(
                    f"Версия БД id={version_id}: электростанций={values['stations']}, "
                    f"агрегатов={values['machines']}, планируемых={values['planned']}, "
                    f"к изменению={values['changed']}"
                )
            print(f"Без версии БД пропущено электростанций: {unversioned_stations}")
            print(f"Агрегатов с несовпадающей версией пропущено: {mismatched_machines}")
            print(f"Всего агрегатов к изменению: {len(assignments)}")
            for assignment in assignments[:30]:
                machine = assignment.machine
                print(
                    f"  БД {assignment.version_id}, агрегат id={machine.id}, "
                    f"станция id={machine.id_station}: "
                    f"{machine.id_equipment_group!r} -> {assignment.group_name} "
                    f"(id={assignment.equipment_group_id})"
                )
            if len(assignments) > 30:
                print(f"  И еще {len(assignments) - 30} агрегатов")

            if not args.apply:
                db.session.rollback()
                print("Проверочный просмотр завершен, изменения не сохранены.")
                return

            if not assignments:
                db.session.rollback()
                print("Изменений нет.")
                return

            if not args.yes:
                confirmation = input(
                    f"Записать {len(assignments)} изменений? [y/N]: "
                ).strip().lower()
                if confirmation not in {"y", "yes", "д", "да"}:
                    db.session.rollback()
                    print("Изменения отменены.")
                    return

            for assignment in assignments:
                assignment.machine.id_equipment_group = assignment.equipment_group_id
            db.session.commit()
            print(f"Обновлено агрегатов: {len(assignments)}")
        except ValueError as error:
            db.session.rollback()
            raise SystemExit(str(error)) from error
        except Exception:
            db.session.rollback()
            raise


if __name__ == "__main__":
    main()
