from app.extensions import db
from decimal import Decimal
from sqlalchemy import func, or_, and_
from collections import defaultdict
from sqlalchemy.orm import joinedload, selectinload
import re
from app.generation.models.station.station_model import Station
from app.generation.models.machine.machine_model import Machine
from app.generation.models.machine.machine_power_model import MachinePower
from app.generation.models.machine.machine_fuel_model import MachineFuel
from app.refdata.models.fuels.fuel_model import Fuel
from app.generation.models.machine.machine_tes_type_model import MachineTesType
from app.generation.models.pgu_machine.pgu_machine_model import PGUMachine
from app.generation.models.pgu_machine.pgu_machine_power_model import PGUMachinePower
from app.refdata.models.energy_systems.regional_energy_system_model import RegionalEnergySystem
from app.refdata.models.energy_systems.union_energy_system_model import UnionEnergySystem
from app.refdata.models.energy_systems.energy_system_type_model import EnergySystemType
from app.refdata.models.territories.regional_district_model import RegionalDistrict
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import EquipmentGroupType
from app.refdata.models.years.year_model import Year
from app.common.services.database_version_filter import filter_by_db_version, get_current_db_version_id
from app.fuel.models.fue_machine_fuel_param_model import MachineFuelParam
from app.generation.services.station_services.filters_services import (
    build_machine_note_search_condition,
    build_machines_without_equipment_group_filter,
)
from app.generation.services.station_services.station_access_services import (
    DECENTRALIZED_ZONE_SYNTHETIC_RES_ID,
    DECENTRALIZED_ZONE_SYNTHETIC_UES_ID,
    get_decentralized_zone_energy_system_type_id,
    get_decentralized_zone_energy_system_type_name,
    is_decentralized_zone_station,
)


_YEAR_IN_TEXT_RE = re.compile(r"(?:19|20)\d{2}")


def _normalized_ved_type(name):
    value = (name or "").strip().upper()
    return value if value in {"ТЭЦ", "КЭС"} else None


def _attach_machine_ved_types(machines):
    from app.common.services.get_services.years.years_get_services import get_current_year

    target_year = get_current_year() - 1
    version_id = get_current_db_version_id()
    for machine in machines:
        fuel_params = getattr(machine, "machine_fuel_param", None)
        has_equipment_group = (
            fuel_params is not None
            and getattr(fuel_params, "equipment_group_id", None) is not None
            and (getattr(fuel_params, "database_version_id", None) or None) == version_id
        )
        ved_type = None
        tes_types = set()
        for yearly_type in getattr(machine, "machine_tes_types", ()) or ():
            if (getattr(yearly_type, "database_version_id", None) or None) != version_id:
                continue
            tes_type = _normalized_ved_type(
                getattr(getattr(yearly_type, "tes_type", None), "name", None)
            )
            if tes_type:
                tes_types.add(tes_type)
            if yearly_type.year_number == target_year:
                ved_type = tes_type

        machine.station_ved_type = ved_type if has_equipment_group else None
        machine.station_ved_tes_mismatch = bool(
            machine.station_ved_type
            and any(tes_type != machine.station_ved_type for tes_type in tes_types)
        )



def parse_machine_commission_year(value) -> int | None:
    """Достает календарный год из int/str/«01.01.2031»."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 1900 <= value <= 2100 else None
    try:
        as_int = int(value)
        if 1900 <= as_int <= 2100:
            return as_int
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    match = _YEAR_IN_TEXT_RE.search(text)
    if match:
        return int(match.group(0))
    return None


def machine_commission_year_sort_value(machine) -> int:
    """Год ввода для сортировки строк (меньше – раньше). Нет года – в конец."""
    for attr in ("date_commission_year", "date_exploitation_expected", "commission_display"):
        year = parse_machine_commission_year(getattr(machine, attr, None))
        if year is not None:
            return year
    rows = getattr(machine, "powers_by_year", None)
    if isinstance(rows, list):
        years = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if row.get("event") not in (None, "commission"):
                continue
            year = parse_machine_commission_year(row.get("year"))
            if year is not None:
                years.append(year)
        if years:
            return min(years)
    elif isinstance(rows, dict) and rows:
        years = []
        for raw_year in rows.keys():
            year = parse_machine_commission_year(raw_year)
            if year is not None:
                years.append(year)
        if years:
            return min(years)
    return 10**9


def machine_has_station_number(machine) -> bool:
    raw = getattr(machine, "machine_number", None)
    if raw is None:
        return False
    text = str(raw).strip()
    if not text or text in {"–", "–", "-"}:
        return False
    return bool(re.search(r"\d+", text))


def machine_number_sort_key(value):
    s = str(value).strip() if value is not None else ""
    match = re.match(r"(\d+)", s)
    if match:
        num = int(match.group(1))
        suffix = s[match.end():].lower()
        return (0, num, suffix)
    return (1, float("inf"), s.lower())


def pgu_component_number_sort_key(component):
    """Sort PGU components by number first, then name and ID for stable ties."""
    name = (getattr(component, "machine_name", None) or "").strip().casefold()
    component_id = getattr(component, "id", 0) or 0
    return (
        machine_number_sort_key(getattr(component, "machine_number", None)),
        name,
        component_id,
    )


def sort_pgu_components_by_number(components):
    """Sort PGU component rows by station number with deterministic tie-breakers."""
    return sorted(components or (), key=pgu_component_number_sort_key)


def machine_year_then_number_sort_key(machine, number_key=None):
    """
    Нумерные агрегаты (ТЭС) – по станционному номеру, затем году.
    ВЭС/СЭС без номера – по году ввода ASC, иначе получается «чет/нечет» по id.
    """
    if number_key is None:
        number_key = machine_number_sort_key
    year = machine_commission_year_sort_value(machine)
    number = number_key(getattr(machine, "machine_number", None))
    name = (getattr(machine, "machine_name", None) or "").strip().lower()
    mid = getattr(machine, "id", 0) or 0
    if machine_has_station_number(machine):
        return (0, number, year, name, mid)
    return (1, year, number, name, mid)


def _machines_block_year_key(machines) -> int:
    return min(machine_commission_year_sort_value(m) for m in machines)


def _machines_block_has_station_number(machines) -> bool:
    return any(machine_has_station_number(m) for m in machines)


def _machine_group_sort_key(value):
    raw = str(value).strip() if value is not None else ""
    if not raw or raw.lower() == "не указано":
        return (1, float("inf"), "")
    match = re.match(r"(\d+)", raw)
    if match:
        num = int(match.group(1))
        suffix = raw[match.end():].lower()
        return (0, num, suffix)
    return (0, float("inf"), raw.lower())


def _fuel_sort_key(machine):
    raw = (getattr(machine, "fuel_so", None) or "").strip()
    if not raw or raw.lower() == "не указано":
        return (1, raw.lower())
    return (0, raw.lower())


def _group_min_number_key(machines):
    return min(machine_number_sort_key(getattr(m, "machine_number", None)) for m in machines)


def _fuel_groups_sort_key(group):
    # Пустое топливо дает отдельный блок на каждый id – без года снова «чет/нечет».
    return (
        _group_min_number_key(group) if _machines_block_has_station_number(group) else (1, float("inf"), ""),
        _machines_block_year_key(group),
        _group_min_number_key(group),
    )


def order_station_machines_for_display(machine_list: list) -> tuple[list, list]:
    """
    Порядок агрегатов внутри электростанции: блоки группы оборудования вместе.
    ВЭС/СЭС без станционного номера – по году ввода ASC (не по id).
    ТЭС с номером – по номеру, затем году.
    Возвращает (блоки групп оборудования, блоки топлива) для rowspan.
    """
    equipment_group_blocks_dict = defaultdict(list)
    for m in machine_list:
        is_arch = 1 if bool(getattr(m, "is_archived", False)) else 0
        group_value = (getattr(m, "machine_group", None) or "").strip()
        if not group_value or group_value.lower() == "не указано":
            block_key = (is_arch, "__machine__", m.id)
        else:
            block_key = (is_arch, "group", group_value)
        equipment_group_blocks_dict[block_key].append(m)

    ordered_group_blocks = []
    ordered_fuel_blocks = []
    for _, equipment_group_block in sorted(
        equipment_group_blocks_dict.items(),
        key=lambda item: (
            item[0][0],
            0 if _machines_block_has_station_number(item[1]) else 1,
            _group_min_number_key(item[1]) if _machines_block_has_station_number(item[1]) else (0, 0, ""),
            _machines_block_year_key(item[1]),
            _group_min_number_key(item[1]),
            _machine_group_sort_key(item[1][0].machine_group),
        ),
    ):
        fuel_groups_dict = defaultdict(list)
        for m in equipment_group_block:
            fkey = _fuel_sort_key(m)
            if fkey[0] == 1:
                fkey = (1, m.id)
            fuel_groups_dict[fkey].append(m)

        for group in fuel_groups_dict.values():
            group.sort(key=machine_year_then_number_sort_key)

        sorted_fuel_groups = sorted(fuel_groups_dict.values(), key=_fuel_groups_sort_key)
        ordered_group_blocks.append([m for group in sorted_fuel_groups for m in group])
        ordered_fuel_blocks.extend(sorted_fuel_groups)

    machine_list[:] = [m for group in ordered_group_blocks for m in group]
    return ordered_group_blocks, ordered_fuel_blocks


def is_current_version(entity) -> bool:
    """Checks if entity matches current DB version or is common (NULL)."""
    from flask import g, has_app_context

    if has_app_context() and getattr(g, "include_all_db_versions", False):
        return True

    current_version_id = get_current_db_version_id()
    if entity is None:
        return False
    if not hasattr(entity, 'database_version_id'):
        return True
    return (entity.database_version_id is None) or (entity.database_version_id == current_version_id)


def get_station_hierarchy_aggregates(start_year, end_year):
    return (
        db.session.query(
            Station.id_energy_unit.label("energy_unit_id"),
            RegionalDistrict.id.label("regional_district_id"),
            RegionalEnergySystem.id.label("regional_energy_system_id"),
            UnionEnergySystem.id.label("union_energy_system_id"),
            EnergySystemType.id.label("energy_system_type_id"),
            MachinePower.year_number.label("year"),
            func.sum(MachinePower.p_ust).label("p_ust"),
            func.sum(MachinePower.p_ogr).label("p_ogr"),
            func.sum(MachinePower.p_rasp).label("p_rasp"),
        )
        .join(Station.regional_district)
        .join(RegionalDistrict.regional_energy_systems)
        .join(RegionalEnergySystem.union_energy_system)
        .join(UnionEnergySystem.energy_system_type)
        .join(Machine, Machine.id_station == Station.id)
        .join(MachinePower, MachinePower.id_machine == Machine.id)
        .filter(Machine.is_archived.isnot(True))
        .filter(MachinePower.year_number >= start_year, MachinePower.year_number <= end_year)
        .group_by(
            Station.id_energy_unit,
            RegionalDistrict.id,
            RegionalEnergySystem.id,
            UnionEnergySystem.id,
            EnergySystemType.id,
            MachinePower.year_number
        )
        .all()
    )


def build_hierarchy_structure(stations: list[Station], include_names=False):
    
    # Проверка на дубликаты станций
    station_ids_seen = {}
    duplicates = []
    for station in stations:
        if station.id in station_ids_seen:
            duplicates.append(f"Station ID {station.id} ({station.name}) - duplicate")
        station_ids_seen[station.id] = station
    
    if duplicates:
        print(f"[WARNING] Обнаружены дубликаты станций в списке:")
        for dup in duplicates:
            print(f"  - {dup}")
    
    # Многоуровневая вложенность
    grouped_data = defaultdict(
        lambda: defaultdict(
            lambda: defaultdict(
                lambda: defaultdict(
                    lambda: defaultdict(list)
                )
            )
        )
    )

    # Для имен
    est_names = {}
    ues_names = {}
    res_names = {}
    rd_names = {}
    eu_names = {}
    
    # Используем set для отслеживания уже добавленных станций
    added_stations = set()
    processed_count = 0
    skipped_count = 0
    skipped_no_rd_or_res = 0
    skipped_no_ues = 0
    skipped_duplicates = 0

    for station in stations:
        processed_count += 1
        
        # Проверка наличия регионального округа
        if not station.regional_district:
            print(f"[DEBUG] Станция {station.id} ({station.name}): нет regional_district")
            skipped_count += 1
            skipped_no_rd_or_res += 1
            continue

        # ----- Децентрализованная зона: отдельная ветка иерархии -----
        if is_decentralized_zone_station(station):
            dz_est_id = get_decentralized_zone_energy_system_type_id()
            if dz_est_id is None:
                print(
                    f"[DEBUG] Станция {station.id} ({station.name}): "
                    "децентрализованная зона, но тип Часть ЭС не найден в справочнике"
                )
                skipped_count += 1
                skipped_no_ues += 1
                continue

            est_id = dz_est_id
            ues_id = DECENTRALIZED_ZONE_SYNTHETIC_UES_ID
            res_id = DECENTRALIZED_ZONE_SYNTHETIC_RES_ID
            rd_id = station.id_regional_district

            if station.id_energy_unit is not None:
                eu_id = station.id_energy_unit
                eu_name = station.energy_unit.name if station.energy_unit else 0
            else:
                eu_id = 0
                eu_name = "без энергоузла"

            station_key = (station.id, est_id, ues_id, res_id, rd_id, eu_id)
            if station_key in added_stations:
                skipped_count += 1
                skipped_duplicates += 1
                continue

            added_stations.add(station_key)
            grouped_data[est_id][ues_id][res_id][rd_id][eu_id].append(station)

            if include_names:
                est_names[est_id] = get_decentralized_zone_energy_system_type_name(
                    getattr(station, "database_version_id", None)
                )
                ues_names[ues_id] = ""
                res_names[res_id] = ""
                rd_names[rd_id] = station.regional_district.name
                eu_names[eu_id] = eu_name
            continue

        # ----- Определяем РЭС и ОЭС -----
        res = None

        # 1) Приоритет: прямая связь электростанции с РЭС (Station.id_regional_energy_system)
        if getattr(station, "id_regional_energy_system", None):
            direct_res = getattr(station, "regional_energy_system_obj", None)
            if direct_res and is_current_version(direct_res):
                res = direct_res

        # 2) Fallback: через субъект РФ (старое поведение)
        if res is None:
            rd_res_list = [
                r for r in (station.regional_district.regional_energy_systems or [])
                if is_current_version(r)
            ]
            if not rd_res_list:
                print(
                    f"[DEBUG] Станция {station.id} ({station.name}): "
                    f"нет regional_energy_systems в regional_district {station.regional_district.id}"
                )
                skipped_count += 1
                skipped_no_rd_or_res += 1
                continue

            # Берем первую РЭС текущей версии, у которой есть ОЭС текущей версии; иначе первую подходящую
            for r in rd_res_list:
                u = getattr(r, "union_energy_system", None)
                if u and is_current_version(u):
                    res = r
                    break
            if res is None:
                # нет РЭС с валидной ОЭС – берем первую по версии, даже если у нее нет ОЭС (будет пропуск)
                res = rd_res_list[0]

        ues = getattr(res, 'union_energy_system', None)
        if not ues:
            print(f"[DEBUG] Станция {station.id} ({station.name}): нет union_energy_system в РЭС {res.id}")
            skipped_count += 1
            skipped_no_ues += 1
            continue
        
        if not is_current_version(ues):
            print(f"[DEBUG] Станция {station.id} ({station.name}): union_energy_system {ues.id} не текущей версии (версия БД: {ues.database_version_id})")
            skipped_count += 1
            skipped_no_ues += 1
            continue

        est_id = ues.id_energy_system_type
        ues_id = ues.id
        res_id = res.id
        rd_id = station.id_regional_district

        # Важно: проверяем наличие энергоузла
        if station.id_energy_unit is not None:
            eu_id = station.id_energy_unit
            eu_name = station.energy_unit.name if station.energy_unit else 0
        else:
            eu_id = 0
            eu_name = "без энергоузла"

        # Создаем уникальный ключ для отслеживания добавленных станций
        station_key = (station.id, est_id, ues_id, res_id, rd_id, eu_id)
        
        # Проверяем, не была ли эта станция уже добавлена в эту группу
        if station_key in added_stations:
            print(f"[WARNING] Станция {station.id} ({station.name}) уже добавлена в группу {station_key}, пропускаем")
            skipped_count += 1
            skipped_duplicates += 1
            continue
        
        added_stations.add(station_key)

        # Добавляем станцию в иерархию
        grouped_data[est_id][ues_id][res_id][rd_id][eu_id].append(station)

        if include_names:
            est_names[est_id] = ues.energy_system_type.name if ues.energy_system_type else f"id={est_id}"
            ues_names[ues_id] = ues.name
            res_names[res_id] = res.name
            rd_names[rd_id] = station.regional_district.name
            eu_names[eu_id] = eu_name

    # Подсчитываем общее количество станций в группировке
    total_stations_in_groups = 0
    for est_id, est_group in grouped_data.items():
        for ues_id, ues_group in est_group.items():
            for res_id, res_group in ues_group.items():
                for rd_id, rd_group in res_group.items():
                    for eu_id, eu_group in rd_group.items():
                        total_stations_in_groups += len(eu_group)

    result = {
        "grouped_stations": grouped_data,
        "stations": stations,
    }

    if include_names:
        result.update({
            "energy_system_type_name": est_names,
            "union_energy_system_name": ues_names,
            "regional_energy_system_name": res_names,
            "regional_district_name": rd_names,
            "energy_unit_name": eu_names,
        })

    # Итоговая сводка для отладки
    try:
        print(
            f"[DEBUG][build_hierarchy_structure] processed={processed_count}, "
            f"skipped={skipped_count}, grouped_count={total_stations_in_groups}"
        )
        print(
            f"[DEBUG][build_hierarchy_structure] skipped_no_rd_or_res={skipped_no_rd_or_res}, "
            f"skipped_no_ues={skipped_no_ues}, skipped_duplicates={skipped_duplicates}"
        )
    except Exception:
        pass

    return result


def fetch_machines_with_rowspans(
    station_ids: list[int],
    show_p_ogr: bool = False,
    show_p_rasp: bool = False,
    filters: dict | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
):
    # Локальный помощник для фильтрации по текущей версии (чтобы избежать проблем области видимости)
    def _is_current_version(entity) -> bool:
        current_version_id = get_current_db_version_id()
        if entity is None:
            return False
        if not hasattr(entity, 'database_version_id'):
            return True
        return (entity.database_version_id is None) or (entity.database_version_id == current_version_id)
    # Базовые агрегаты с фильтром по версии
    machine_query = Machine.query
    all_db_versions = bool((filters or {}).get("all_db_versions"))
    representative_station_ids_by_code: dict[str, int] = {}
    station_ids_for_query = station_ids

    if all_db_versions:
        representative_station_ids_by_code = {}
        rep_rows = (
            db.session.query(Station.external_code, Station.id)
            .filter(Station.id.in_(station_ids))
            .all()
        )
        for external_code, station_id in rep_rows:
            code = (external_code or "").strip()
            if code:
                representative_station_ids_by_code[code] = station_id

        if representative_station_ids_by_code:
            station_ids_for_query = [
                row[0]
                for row in db.session.query(Station.id)
                .filter(Station.external_code.in_(representative_station_ids_by_code.keys()))
                .all()
            ]
        machine_query = machine_query.options(
            joinedload(Machine.tes_machine_type),
            joinedload(Machine.machine_station).joinedload(Station.station_type),
            joinedload(Machine.machine_tes_types).joinedload(MachineTesType.tes_type),
            selectinload(Machine.machine_powers),
            selectinload(Machine.machine_fuels)
                .selectinload(MachineFuel.fuel)
                .selectinload(Fuel.fuel_type),
            joinedload(Machine.machine_fuel_param).joinedload(MachineFuelParam.equipment_group),
            joinedload(Machine.equipment_group).joinedload(EquipmentGroupType.station_type),
        ).filter(Machine.id_station.in_(station_ids_for_query or station_ids))
    else:
        machine_query = filter_by_db_version(machine_query, Machine)
        machine_query = machine_query.options(
            joinedload(Machine.tes_machine_type),
            joinedload(Machine.machine_station).joinedload(Station.station_type),
            joinedload(Machine.machine_tes_types).joinedload(MachineTesType.tes_type),
            selectinload(Machine.machine_powers),
            selectinload(Machine.machine_fuels)
                .selectinload(MachineFuel.fuel)
                .selectinload(Fuel.fuel_type),
            joinedload(Machine.machine_fuel_param).joinedload(MachineFuelParam.equipment_group),
            joinedload(Machine.equipment_group).joinedload(EquipmentGroupType.station_type),
        ).filter(Machine.id_station.in_(station_ids))

    from app.generation.services.station_services.pgu_filter_services import (
        build_machine_type_filter,
        filter_pgu_components,
        normalize_type_filter_ids,
    )

    tes_machine_type_filter = normalize_type_filter_ids(
        (filters or {}).get("tes_machine_type_filter")
    )
    pgu_type_filter = normalize_type_filter_ids(
        (filters or {}).get("pgu_tes_machine_type_filter")
    )
    machine_type_filter = build_machine_type_filter(
        Machine, PGUMachine, tes_machine_type_filter, pgu_type_filter
    )
    if machine_type_filter is not None:
        machine_query = machine_query.filter(machine_type_filter)

    from app.generation.services.station_services.filters_services import (
        build_machine_ved_type_filter,
    )
    ved_cond = build_machine_ved_type_filter(
        Machine,
        selected_types=(filters or {}).get("ved_type_filter"),
        mismatch_only=(filters or {}).get("ved_tes_mismatch"),
    )
    if ved_cond is not None:
        machine_query = machine_query.filter(ved_cond)

    # При фильтрах по датам: показывать Machine, если он сам или его PGUMachine-потомки совпадают
    date_filters_present = (
        (filters or {}).get("date_commission_filter")
        or (filters or {}).get("date_exploitation_filter")
        or (filters or {}).get("date_decompressing_expected_filter")
        or (filters or {}).get("date_modernization_expected_filter")
        or (filters or {}).get("date_modernization_no_power_expected_filter")
    )
    if date_filters_present:
        from app.generation.services.station_services.filters_services import (
            build_date_commission_filter,
            build_date_exploitation_filter,
            build_date_decompressing_filter,
            build_date_modernization_filter,
            build_date_modernization_no_power_filter,
            get_pgu_date_cond_for_filter,
        )
        filter_pairs = [
            (build_date_commission_filter, "date_commission_filter"),
            (build_date_exploitation_filter, "date_exploitation_filter"),
            (build_date_decompressing_filter, "date_decompressing_expected_filter"),
            (build_date_modernization_filter, "date_modernization_expected_filter"),
            (build_date_modernization_no_power_filter, "date_modernization_no_power_expected_filter"),
        ]
        and_parts = []
        for build_fn, key in filter_pairs:
            if not (filters or {}).get(key):
                continue
            machine_cond = build_fn(Machine, filters or {})
            pgu_cond = get_pgu_date_cond_for_filter(PGUMachine, filters or {}, key)
            if machine_cond is not None and pgu_cond is not None:
                and_parts.append(or_(machine_cond, Machine.pgu_submachines.any(pgu_cond)))
            elif machine_cond is not None:
                and_parts.append(machine_cond)
            elif pgu_cond is not None:
                and_parts.append(Machine.pgu_submachines.any(pgu_cond))
        if and_parts:
            machine_query = machine_query.filter(and_(*and_parts))

    from app.generation.services.station_services.filters_services import build_relabing_outcome_filter

    rel_cond = build_relabing_outcome_filter(Machine, filters or {})
    if rel_cond is not None:
        machine_query = machine_query.filter(rel_cond)

    # Фильтр: только агрегаты без итоговой группы оборудования (текущая версия БД)
    if (filters or {}).get("machines_without_equipment_group"):
        machine_query = machine_query.filter(
            build_machines_without_equipment_group_filter(Machine)
        )

    note_machine_cond = build_machine_note_search_condition(
        Machine, PGUMachine, (filters or {}).get("note_filter")
    )
    if note_machine_cond is not None:
        machine_query = machine_query.filter(note_machine_cond)

    machines = machine_query.all()
    _attach_machine_ved_types(machines)

    if all_db_versions:
        from app.generation.services.station_services.external_code_check_services import (
            dedupe_machines_by_external_code,
        )

        machines = dedupe_machines_by_external_code(machines, get_current_db_version_id())

    # Сначала фильтруем внутренние коллекции по версии БД (важно для primary_fuel_type)
    for m in machines:
        if all_db_versions:
            continue
        if hasattr(m, 'machine_powers') and m.machine_powers:
            m.machine_powers = [mp for mp in m.machine_powers if _is_current_version(mp)]
        if hasattr(m, 'machine_fuels') and m.machine_fuels:
            m.machine_fuels = [mf for mf in m.machine_fuels if _is_current_version(mf)]

    # Проверка топлива: оставляем только "проблемные" агрегаты:
    # - fuel_so (по СО ЕЭС) пустое, но есть топливо по годам, ИЛИ
    # - fuel_so заполнено, но не совпадает с топливами по годам в диапазоне лет.
    if (filters or {}).get("fuel_check"):
        from app.common.services.get_services.years.years_get_services import (
            get_filter_start_year,
            get_filter_end_year,
        )
        from config import Config

        def _fuel_so_missing(value) -> bool:
            if value is None:
                return True
            text = str(value).strip()
            return (text == "") or (text.lower() == "не указано")

        def _normalize_fuel_token(text: str) -> str:
            # Нормализация для сравнения (без попыток "умного" маппинга синонимов)
            return " ".join(str(text).strip().lower().split())

        def _split_fuel_so(text: str) -> set[str]:
            # fuel_so часто вводится как "уголь, газ" / "уголь;газ" / "уголь/газ" / "уголь и газ"
            s = _normalize_fuel_token(text)
            for sep in [";", "/", "+", "|"]:
                s = s.replace(sep, ",")
            s = s.replace(" и ", ",")
            parts = [p.strip() for p in s.split(",") if p.strip()]
            return set(parts)

        sy = int(start_year if start_year is not None else get_filter_start_year())
        ey = int(end_year if end_year is not None else get_filter_end_year())

        def _is_problem_machine(m: Machine) -> bool:
            fuels_by_year = m.fuel_type_by_year or {}
            year_fuels = {
                _normalize_fuel_token(name)
                for y, name in fuels_by_year.items()
                if y is not None and sy <= int(y) <= ey and name and _normalize_fuel_token(name) != "не указано"
            }
            if not year_fuels:
                return False

            if _fuel_so_missing(m.fuel_so):
                return True

            so_tokens = _split_fuel_so(m.fuel_so)
            if not so_tokens:
                return True

            # Совпадение, если хотя бы один токен из fuel_so встречается в топливах по годам
            return year_fuels.isdisjoint(so_tokens)

        machines = [m for m in machines if _is_problem_machine(m)]

    # Загружаем годы и устанавливаем их вручную
    year_numbers = set()
    for machine in machines:
        for mp in machine.machine_powers:
            if mp.year_number:
                year_numbers.add(mp.year_number)
        for mf in machine.machine_fuels:
            if mf.year_number:
                year_numbers.add(mf.year_number)
        for mt in machine.machine_tes_types:
            if mt.year_number:
                year_numbers.add(mt.year_number)
    
    if year_numbers:
        years = Year.query.filter(Year.number.in_(year_numbers)).all()
        year_dict = {y.number: y for y in years}
        
        # Устанавливаем year вручную
        for machine in machines:
            for mp in machine.machine_powers:
                if mp.year_number and mp.year_number in year_dict:
                    mp.year = year_dict[mp.year_number]
            for mf in machine.machine_fuels:
                if mf.year_number and mf.year_number in year_dict:
                    mf.year = year_dict[mf.year_number]
            for mt in machine.machine_tes_types:
                if mt.year_number and mt.year_number in year_dict:
                    mt.year = year_dict[mt.year_number]

    machine_ids = [m.id for m in machines]
    pgu_query = PGUMachine.query
    pgu_query = filter_by_db_version(pgu_query, PGUMachine)
    pgu_machines = pgu_query.filter(PGUMachine.id_parent_machine.in_(machine_ids)).all()

    pgu_machine_ids = [p.id for p in pgu_machines]
    pgu_power_query = PGUMachinePower.query
    pgu_power_query = filter_by_db_version(pgu_power_query, PGUMachinePower)
    pgu_powers = pgu_power_query.filter(PGUMachinePower.id_pgu_machine.in_(pgu_machine_ids)).all()

    pgu_powers_map = defaultdict(dict)
    for power in pgu_powers:
        pgu_powers_map[power.id_pgu_machine][power.year_number] = power.p_ust or 0

    pgu_map = defaultdict(list)
    # Фильтрация по версии после загрузки на всякий случай
    for pgu in pgu_machines:
        pgu.powers_by_year = pgu_powers_map.get(pgu.id, {})
        pgu_map[pgu.id_parent_machine].append(pgu)

    station_machine_map = defaultdict(list)
    station_totals = {}

    note_filter_sub = ((filters or {}).get("note_filter") or "").strip()
    station_external_code_by_id: dict[int, str] = {}

    if all_db_versions and machines:
        station_ids_for_codes = {m.id_station for m in machines if m.id_station}
        if station_ids_for_codes:
            station_external_code_by_id = {
                row[0]: (row[1] or "").strip()
                for row in db.session.query(Station.id, Station.external_code)
                .filter(Station.id.in_(station_ids_for_codes))
                .all()
            }

    from app.generation.services.station_services.pgu_filter_services import (
        should_display_pgu_parent,
    )

    for m in machines:
        current_pgu_machines = [
            p for p in pgu_map.get(m.id, [])
            if all_db_versions or _is_current_version(p)
        ]
        m.pgu_machines = filter_pgu_components(
            current_pgu_machines, pgu_type_filter
        )
        m.pgu_components_only = bool(pgu_type_filter) and not should_display_pgu_parent(
            m.id_tes_machine_type,
            tes_machine_type_filter,
            pgu_type_filter,
        )
        if note_filter_sub:
            mach_note = (getattr(m, "note", None) or "")
            if note_filter_sub.casefold() not in mach_note.casefold():
                nf = note_filter_sub.casefold()
                m.pgu_machines = [
                    p
                    for p in m.pgu_machines
                    if (getattr(p, "note", None) or "")
                    and nf in (p.note or "").casefold()
                ]
        target_station_id = m.id_station
        if all_db_versions:
            station_code = station_external_code_by_id.get(m.id_station, "")
            target_station_id = representative_station_ids_by_code.get(station_code, m.id_station)
        station_machine_map[target_station_id].append(m)

    for station_id, machine_list in station_machine_map.items():
        ordered_group_blocks, ordered_fuel_blocks = order_station_machines_for_display(machine_list)

        # Сначала задаем total_rows каждой машине (нужно для fuel_rowspan)
        for m in machine_list:
            num_pgu = len(m.pgu_machines)
            base_rows = num_pgu if m.pgu_components_only else 1 + num_pgu
            total_rows = base_rows
            if not m.pgu_components_only and show_p_ogr:
                total_rows += 1
            if not m.pgu_components_only and show_p_rasp:
                total_rows += 1
            m.total_rows = total_rows
            m.base_rows = base_rows

        # Группа "гр." – одна ячейка на весь блок группы оборудования внутри электростанции.
        for group in ordered_group_blocks:
            group_rowspan = sum(m.total_rows for m in group)
            group_base_rows = sum(m.base_rows for m in group)
            group[0].group_rowspan = group_rowspan
            group[0].group_base_rows = group_base_rows
            group[0].group_machine_count = sum(
                not m.pgu_components_only for m in group
            )
            group[0].group_extra_row_machine_count = group[0].group_machine_count
            for m in group[1:]:
                m.group_rowspan = 0
                m.group_base_rows = 0
                m.group_machine_count = 0

        # Топливо (по СО ЕЭС) объединяем только внутри блока группы оборудования.
        for group in ordered_fuel_blocks:
            fuel_rowspan = sum(m.total_rows for m in group)
            fuel_base_rows = sum(m.base_rows for m in group)
            group[0].fuel_rowspan = fuel_rowspan
            group[0].fuel_base_rows = fuel_base_rows
            group[0].fuel_machine_count = sum(
                not m.pgu_components_only for m in group
            )
            group[0].fuel_extra_row_machine_count = group[0].fuel_machine_count
            for m in group[1:]:
                m.fuel_rowspan = 0
                m.fuel_base_rows = 0
                m.fuel_machine_count = 0

        # station total rows = sum total_rows of all machines + header row (1)
        station_total_rows = sum(m.total_rows for m in machine_list) + 1
        station_machine_count = len(machine_list)
        station_total_pgu_count = sum(len(m.pgu_machines) for m in machine_list)

        # Calculate summary row height: 1 (Руст) + optional p_ogr + optional p_rasp
        station_summary_rows = 1
        if show_p_ogr:
            station_summary_rows += 1
        if show_p_rasp:
            station_summary_rows += 1

        station_totals[station_id] = {
            'total_rows': station_total_rows,
            'machine_count': station_machine_count,
            'total_pgu_count': station_total_pgu_count,
            'summary_rows': station_summary_rows
        }

    all_machines = []
    for lst in station_machine_map.values():
        all_machines.extend(lst)

    for m in all_machines:
        if not hasattr(m, 'group_rowspan') or m.group_rowspan is None:
            m.group_rowspan = 1
        if not hasattr(m, 'fuel_rowspan') or m.fuel_rowspan is None:
            m.fuel_rowspan = 1

    return all_machines, station_totals
