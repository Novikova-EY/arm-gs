from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from types import SimpleNamespace
import re

from sqlalchemy import and_, func, inspect, select

from app.common.models.database_version_model import DatabaseVersion
from app.common.services.database_version_filter import filter_by_explicit_db_version
from app.common.services.equipment_group_families import EQUIPMENT_GROUP_DISPLAY_LABELS
from app.common.services.get_services.years.years_get_services import _planning_scheme_from_version_number
from app.extensions import db
from app.logs.services.audit_helpers import snapshot_columns
from app.common.services.help_services import format_decimal_for_display
from app.refdata.models.energy_systems.energy_zone_model import EnergyZone
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import EquipmentGroupType
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import TechnologyAvailability
from app.refdata.models.refdata_for_stations.technologies.technology_type_model import TechnologyType
from app.rational_structure.models.calculation_model import (
    RationalStructureCalculation,
    RationalStructureCalculationParameter,
    RationalStructureCalculationFunctional,
    RationalStructureCalculationZone,
    RationalStructureCalculationTransferSection,
    RationalStructureCalculationTransferCell,
    RationalStructureCalculationTechnology,
)
from app.rational_structure.services.calculation_technology_columns import (
    FUEL_CATEGORIES,
    TECHNOLOGY_COLUMNS,
    TECHNOLOGY_DISPLAY_DIGITS,
)
from app.rational_structure.services.rational_structure_logging_services import queue_rational_change
from app.rational_structure.services.thermal_equipment_groups import (
    thermal_equipment_group_label, thermal_equipment_row_label, thermal_fuel_category,
    thermal_machine_is_beyond_sipr_horizon,
)


FUNCTIONAL_ROWS = (
    {"number": "1", "name": "Отн. недоотпуск", "unit": "о.е.", "maximum": "-2", "status": "0"},
    {"number": "2", "name": "Вер-ть дефицита", "unit": "%", "maximum": "-2.4", "status": "1"},
    {"number": "3", "name": "Уд. стоимость", "unit": "руб./кВт", "maximum": "3.5", "status": "1"},
    {"number": "4", "name": "Ср. зам. цена", "unit": "руб.", "maximum": "4", "status": "0"},
    {"number": "5", "name": "Уд. эмиссия CO2", "unit": "кг", "maximum": "500", "status": "1"},
    {"number": "6", "name": "Доля тепл. Элст. на угле", "unit": "%", "maximum": "1", "status": "0"},
    {"number": "7", "name": "Доля ген. мощн. одного вида", "unit": "%", "maximum": "1", "status": "0"},
    {"number": "8", "name": "Мин. уровень резервирования", "unit": "о.е.", "maximum": "-0.5", "status": "0"},
)

CAPACITY_FACTOR_FIELDS = tuple(f"capacity_factor_{index}" for index in range(1, 5))


ZONE_ROWS = (
    {"source_id": "1", "damage_price": "200", "slope": "0.154", "forward_limit": "780", "reverse_limit": "765"},
    {"source_id": "2", "damage_price": "200", "slope": "0.108", "forward_limit": "185", "reverse_limit": "185"},
    {"source_id": "3", "damage_price": "200", "slope": "0.614", "forward_limit": "3550", "reverse_limit": "3600"},
    {"source_id": "4", "damage_price": "200", "slope": "2.506", "forward_limit": "1", "reverse_limit": "1"},
    {"source_id": "5", "damage_price": "200", "slope": "0.958", "forward_limit": "2300", "reverse_limit": "1850"},
    {"source_id": "6", "damage_price": "200", "slope": "0.179", "forward_limit": "1600", "reverse_limit": "1900"},
    {"source_id": "7", "damage_price": "200", "slope": "0.952", "forward_limit": "5000", "reverse_limit": "5000"},
    {"source_id": "8", "damage_price": "200", "slope": "1.172", "forward_limit": "3600", "reverse_limit": "3800"},
    {"source_id": "9", "damage_price": "200", "slope": "0.347", "forward_limit": "2100", "reverse_limit": "2100"},
    {"source_id": "10", "damage_price": "200", "slope": "1.019", "forward_limit": "1450", "reverse_limit": "1850"},
    {"source_id": "11", "damage_price": "200", "slope": "0.811", "forward_limit": "1550", "reverse_limit": "1550"},
    {"source_id": "12", "damage_price": "200", "slope": "0.436", "forward_limit": "960", "reverse_limit": "520"},
    {"source_id": "13", "damage_price": "200", "slope": "0.337", "forward_limit": "1250", "reverse_limit": "1250"},
)

TECHNOLOGY_COST_FACTORS = (
    {"key": "technologyCostFactorAes", "label": "АЭС", "default": "1.37"},
    {"key": "technologyCostFactorGes", "label": "ГЭС", "default": "1.42"},
    {"key": "technologyCostFactorPgu", "label": "ПГУ", "default": "1.08"},
    {"key": "technologyCostFactorGtu", "label": "ГТУ", "default": "1.04"},
    {"key": "technologyCostFactorPsuCoal", "label": "ПСУ (уголь)", "default": "1.08"},
    {"key": "technologyCostFactorViesne", "label": "ВИЭ+СНЭ", "default": "1.00"},
)


PARAMETERS = (
    {"key": "gsOptimisationMainParametersKd", "label": "Кол-во циклов расчета", "default": "100", "integer": True},
    {"key": "gsOptimisationMainParametersDelta", "label": "Пред.дистанция в кластере", "default": "1.2"},
    {"key": "gsOptimisationMainParametersKve", "label": "Расчетный период (лет)", "default": "40"},
    {"key": "gsOptimisationMainParametersDiscont", "label": "Ставка дисконтирования", "default": "0.08"},
    {"key": "gsOptimisationMainParametersOmega", "label": "Коэф-т инерции (PSO)", "default": "0.8"},
    {"key": "gsOptimisationMainParametersFig", "label": "Коэф-т поиска (PSO)", "default": "2"},
    {"key": "gsOptimisationMainParametersFip", "label": "Коэф-т стабилизации (PSO)", "default": "1"},
    {"key": "gsOptimisationMainParametersLop", "label": "Область локального поиска (PSO)", "default": "0"},
    {"key": "gsOptimisationMainParametersKiter", "label": "Число итераций (PSO)", "default": "15", "integer": True},
    {"key": "gsOptimisationMainParametersKp", "label": "Число частиц (PSO)", "default": "1000", "integer": True},
    {"key": "gsOptimisationMainParametersNormrndtoplvalue", "label": "СКО цен на топливо", "default": "0"},
    {"key": "gsOptimisationMainParametersNormrndpowermu", "label": "СКО потребления мощности", "default": "0.03"},
    {"key": "gsOptimisationMainParametersKfit", "label": "Кол-во функционалов", "default": "8", "integer": True},
    {"key": "gsOptimisationMainParametersPed", "label": "Усл.ед.мощность ГО ТЭС (если не задана технологией)", "default": "25"},
    {"key": "gsOptimisationMainParametersPnnkmaxdevider", "label": "КПД СНЭЭ", "default": "0.7"},
    {"key": "gsOptimisationMainParametersPnnkmaxmultiply", "label": "Кнакл. для СНЭЭ", "default": "2.86"},
)


def _version_filter(version_id):
    if version_id is None:
        return RationalStructureCalculation.database_version_id.is_(None)
    return RationalStructureCalculation.database_version_id == version_id


def _calculation_query(version_id):
    return RationalStructureCalculation.query.filter(_version_filter(version_id))


def _resolve_technology_quantity_year(version_id, sipr_end, general_scheme_end, available_years):
    version = db.session.get(DatabaseVersion, version_id) if version_id is not None else None
    planning_scheme = _planning_scheme_from_version_number(
        version.version_number if version is not None else None
    )
    if planning_scheme == "sipr":
        preferred_year = sipr_end
    elif planning_scheme == "gs":
        preferred_year = general_scheme_end
    elif general_scheme_end in available_years:
        preferred_year = general_scheme_end
    elif sipr_end in available_years:
        preferred_year = sipr_end
    else:
        preferred_year = general_scheme_end or sipr_end

    if preferred_year in available_years:
        return preferred_year
    if preferred_year is not None:
        earlier_years = [year for year in available_years if year <= preferred_year]
        if earlier_years:
            return max(earlier_years)
        return preferred_year
    return max(available_years) if available_years else None


def _technology_quantity_year(version_id):
    from app.generation.models.machine.machine_power_model import MachinePower
    from app.refdata.services.year_management_services import (
        get_current_year_info,
        get_general_scheme_end_year,
    )

    year_info = get_current_year_info(version_id) if version_id is not None else {}
    sipr_end = year_info.get("sipr_end") or None
    general_scheme_end = get_general_scheme_end_year(year_info.get("current_year"))
    power_years = filter_by_explicit_db_version(
        MachinePower.query, MachinePower, version_id
    ).with_entities(MachinePower.year_number).filter(
        MachinePower.year_number.isnot(None),
        MachinePower.p_ust.isnot(None),
    ).distinct().all()
    return _resolve_technology_quantity_year(
        version_id,
        sipr_end,
        general_scheme_end,
        {year for (year,) in power_years},
    )


def _technology_columns_for_year(year):
    year_label = str(year) if year is not None else "не определен"
    return tuple(
        (field, label.format(year=year_label))
        for field, label in TECHNOLOGY_COLUMNS
    )


def _technology_availability_sort_key(group):
    availability = getattr(group, "technology_availability", None)
    name = _normalized_technology_name(getattr(availability, "name", None))
    return {"открытая": 0, "закрытая": 1, "–": 2}.get(name, 2)


def _thermal_group_availability_key(group):
    availability = getattr(group, "technology_availability", None)
    name = _normalized_technology_name(getattr(availability, "name", None))
    normalized = re.sub(r"[^0-9a-zа-я]+", "", name)
    if not normalized or normalized == "прочерк":
        return None
    return "open" if normalized.startswith(("открыт", "open")) else "closed"


def _closed_equipment_group_ids(groups, version_id):
    availability_ids = {
        group.id_technology_availability
        for group in groups
        if getattr(group, "id_technology_availability", None) is not None
    }
    if not availability_ids:
        return set()
    availability_query = db.session.query(TechnologyAvailability).filter(
        TechnologyAvailability.id.in_(availability_ids)
    )
    if version_id is None:
        availability_query = availability_query.filter(
            TechnologyAvailability.database_version_id.is_(None)
        )
    else:
        availability_query = availability_query.filter(
            TechnologyAvailability.database_version_id == version_id
        )
    closed_availability_ids = {
        availability.id
        for availability in availability_query.all()
        if (availability.name or "").strip().casefold() == "закрытая"
    }
    return {
        group.id for group in groups
        if group.id_technology_availability in closed_availability_ids
    }


def _technology_row_equipment_group_ids(row, machine_details=()):
    equipment_group_id = getattr(row, "equipment_group_type_id", None)
    if equipment_group_id is not None:
        return {equipment_group_id}
    return {
        detail.get("equipment_group_type_id")
        for detail in machine_details
        if detail.get("equipment_group_type_id") is not None
    }


def _technology_row_is_closed(row, technology_type_name, closed_group_ids, machine_details=()):
    technology_type = _normalized_technology_name(technology_type_name)
    equipment_group_ids = _technology_row_equipment_group_ids(row, machine_details)
    if getattr(row, "equipment_group_type_id", None) is not None:
        return bool(equipment_group_ids & closed_group_ids)
    return (
        technology_type in {"аэс", "гэс"}
        and bool(equipment_group_ids)
        and equipment_group_ids.issubset(closed_group_ids)
    )


def _technology_row_has_zero_capital_and_modernization_cost(
    row, technology_type_name, closed_group_ids, machine_details=(),
):
    technology_type = _normalized_technology_name(technology_type_name)
    return (
        technology_type == "гэс" and getattr(row, "planned_station_id", None) is None
    ) or (
        technology_type == "аэс"
        and _technology_row_is_closed(
            row, technology_type_name, closed_group_ids, machine_details,
        )
    )


def _parameter_values(calculation):
    values = {parameter.parameter_key: format(parameter.value.normalize(), "f") for parameter in calculation.parameters}
    return {definition["key"]: values.get(definition["key"], definition["default"])
            for definition in PARAMETERS}


def _technology_cost_factor_values(calculation):
    values = {parameter.parameter_key: format(parameter.value.normalize(), "f") for parameter in calculation.parameters}
    return {
        definition["key"]: values.get(definition["key"], definition["default"])
        for definition in TECHNOLOGY_COST_FACTORS
    }


def _store_values(calculation, values, username):
    existing = {parameter.parameter_key: parameter for parameter in calculation.parameters}
    for key, value in values.items():
        parameter = existing.get(key)
        if parameter is None:
            parameter = RationalStructureCalculationParameter(
                parameter_key=key,
                value=value,
                created_by=username,
            )
            calculation.parameters.append(parameter)
        else:
            parameter.value = value
            parameter.modified_by = username


def _store_functionals(calculation, rows, username):
    for row in rows:
        calculation.functionals.append(RationalStructureCalculationFunctional(
            functional_number=int(row["number"]),
            name=row["name"],
            unit=row["unit"],
            maximum=Decimal(str(row["maximum"])),
            status=int(row["status"]),
            created_by=username,
        ))


def _energy_zone_sort_key(number):
    number = str(number or "").strip()
    return not number.isdigit(), int(number) if number.isdigit() else number


def _energy_zones(version_id):
    zones = filter_by_explicit_db_version(EnergyZone.query, EnergyZone, version_id).all()
    return sorted(
        (zone for zone in zones if zone.id > 0 and zone.number.strip().lower() != "не указано"),
        key=lambda zone: _energy_zone_sort_key(zone.number),
    )


def _default_zone_rows(version_id):
    zones = _energy_zones(version_id)
    numbers_by_number = {str(zone.number).strip(): zone.number for zone in zones}
    return [
        {
            "zone_number": numbers_by_number.get(row["source_id"], row["source_id"]),
            "damage_price": row["damage_price"],
            "slope": row["slope"],
            "forward_limit": row["forward_limit"],
            "reverse_limit": row["reverse_limit"],
        }
        for row in ZONE_ROWS
    ]


def _store_zones(calculation, rows, username):
    for row in rows:
        calculation.zones.append(RationalStructureCalculationZone(
            zone_number=str(row["zone_number"]),
            damage_price=Decimal(str(row["damage_price"])),
            slope=Decimal(str(row["slope"])),
            forward_limit=Decimal(str(row["forward_limit"])),
            reverse_limit=Decimal(str(row["reverse_limit"])),
            created_by=username,
        ))


def _store_transfer_sections(calculation, rows, username):
    for row in rows:
        section = RationalStructureCalculationTransferSection(
            name=row["name"],
            source_row=row["source_row"],
            created_by=username,
        )
        calculation.transfer_sections.append(section)
        db.session.flush()
        for cell in row["cells"]:
            section.cells.append(RationalStructureCalculationTransferCell(
                energy_zone_id=cell["energy_zone_id"],
                membership=int(cell["membership"]),
                created_by=username,
            ))


def _store_technologies(calculation, rows, username):
    for row in rows:
        calculation.technologies.append(RationalStructureCalculationTechnology(
            energy_zone_id=row["energy_zone_id"],
            name=row["name"],
            technology_number=(
                int(row["technology_number"])
                if row.get("technology_number") not in (None, "") else None
            ),
            technology_type_id=row.get("technology_type_id"),
            equipment_group_type_id=row.get("equipment_group_type_id"),
            fuel_category=row.get("fuel_category"),
            source_row=row["source_row"],
            numeric_values=dict(row["numeric_values"]),
            created_by=username,
        ))


TECHNOLOGY_POPULATION_VERSION = 30


def _machine_fuel_type_category(fuel_type_name):
    normalized_fuel_type = _normalized_technology_name(fuel_type_name)
    if normalized_fuel_type == "газ":
        return "gas"
    if normalized_fuel_type == "уголь":
        return "coal"
    return "other"


def _thermal_runtime_source_by_machine(runtime_rows, groups):
    groups_by_id = {group.id: group for group in groups}
    group_labels = {
        group.id: thermal_equipment_group_label(group.name) for group in groups
    }
    canonical_groups = {group.name.strip(): group for group in groups}
    for group in sorted(groups, key=lambda item: (
        getattr(item, "display_order", None) is None,
        getattr(item, "display_order", None) or 0,
        item.id,
    )):
        canonical_groups.setdefault(group_labels[group.id], group)

    sources_by_machine = {}
    for runtime_row in runtime_rows:
        if runtime_row["fuel_code"] == "NUCLEAR":
            continue
        group = groups_by_id.get(runtime_row["equipment_group_type_id"])
        if group is not None and (
            group.id <= 0 or (group.name or "").strip().casefold() in {
                "", "не указано", "без группы оборудования",
            }
        ):
            group = None
        if group is not None:
            group = canonical_groups.get(group_labels[group.id], group)

        fuel_category = thermal_fuel_category(runtime_row["fuel_code"]) or "other"
        profile = getattr(group, "_territory_technology_profile", None) if group else None
        is_thermal_group = _normalized_technology_name(
            getattr(getattr(group, "station_type", None), "name", None)
        ) == "тэс"
        if is_thermal_group and profile is not None and profile.main_fuel_type:
            fuel_category = _machine_fuel_type_category(profile.main_fuel_type)
        elif is_thermal_group and fuel_category == "other":
            group = None

        sources_by_machine.setdefault(runtime_row["machine_id"], {
            "fuel_category": fuel_category,
            "equipment_group_type_id": group.id if group is not None else None,
        })
    return sources_by_machine


def _unclassified_thermal_group_label(tes_type_name):
    return f"{tes_type_name or 'ТЭС'} – группа оборудования не определена"


def _technology_fuel_categories(version_id):
    """Возвращает категорию топлива ТЭС по текущей классификации оборудования."""
    from app.fuel.models.fue_equipment_group_fuel_param_model import EquipmentGroupFuelParam
    from app.fuel.models.fue_machine_fuel_param_model import MachineFuelParam
    from app.generation.models.machine.machine_fuel_model import MachineFuel
    from app.generation.models.machine.machine_model import Machine
    from app.refdata.models.fuels.fuel_model import Fuel
    from app.refdata.models.fuels.fuel_type_model import FuelType
    from app.rational_structure.models import EquipmentTechnicalCharacteristic
    from app.rational_structure.services.equipment_runtime_machine_services import _group_data, main_fuel
    from app.rational_structure.services.equipment_runtime_services import START_YEAR

    if version_id is None:
        return {}

    report_year = db.session.scalar(select(func.max(EquipmentTechnicalCharacteristic.report_year)).where(
        EquipmentTechnicalCharacteristic.database_version_id == version_id,
    )) or START_YEAR
    groups, groups_by_station_type, _ = _group_data(version_id)
    fuel_codes = {
        group_id: main_fuel(parameters)
        for group_id, parameters in db.session.query(
            EquipmentGroupFuelParam.equipment_group_id, EquipmentGroupFuelParam,
        ).filter(
            EquipmentGroupFuelParam.database_version_id == version_id,
            EquipmentGroupFuelParam.year_number == report_year,
        ).all()
    }
    machine_fuel_group_ids = dict(db.session.query(
        MachineFuelParam.machine_id, MachineFuelParam.equipment_group_id,
    ).filter(MachineFuelParam.database_version_id == version_id).all())

    categories = {}
    machines = db.session.query(
        Machine.id, Machine.id_station, Machine.id_equipment_group,
    ).filter(Machine.database_version_id == version_id).all()
    for machine_id, station_id, equipment_type_id in machines:
        group_id = machine_fuel_group_ids.get(machine_id)
        if group_id:
            group_id = group_id if group_id in groups else None
        else:
            candidates = groups_by_station_type.get((station_id, equipment_type_id), set())
            group_id = next(iter(candidates)) if len(candidates) == 1 else None
        categories[machine_id] = thermal_fuel_category(fuel_codes.get(group_id)) or "other"

    from sqlalchemy import inspect

    if not hasattr(FuelType, "__table__"):
        return categories
    fuel_schema = None if db.engine.dialect.name == "sqlite" else Fuel.__table__.schema
    fuel_type_schema = None if db.engine.dialect.name == "sqlite" else FuelType.__table__.schema
    machine_fuel_schema = None if db.engine.dialect.name == "sqlite" else MachineFuel.__table__.schema
    has_machine_fuel_tables = (
        inspect(db.engine).has_table(MachineFuel.__tablename__, schema=machine_fuel_schema)
        and inspect(db.engine).has_table(Fuel.__tablename__, schema=fuel_schema)
        and inspect(db.engine).has_table(FuelType.__tablename__, schema=fuel_type_schema)
    )
    if has_machine_fuel_tables:
        machine_fuels = db.session.query(
            MachineFuel.id_machine, MachineFuel.year_number, FuelType.name,
        ).join(Fuel, Fuel.id == MachineFuel.id_fuel).join(
            FuelType, FuelType.id == Fuel.id_fuel_type,
        ).filter(MachineFuel.database_version_id == version_id)
        for model in (Fuel, FuelType):
            machine_fuels = filter_by_explicit_db_version(machine_fuels, model, version_id)
        fuel_categories_by_machine = {}
        for machine_id, year_number, fuel_type_name in machine_fuels.all():
            fuel_category = _machine_fuel_type_category(fuel_type_name)
            fuel_categories_by_machine.setdefault(machine_id, []).append((year_number, fuel_category))
        for machine_id, fuel_rows in fuel_categories_by_machine.items():
            if categories.get(machine_id) in {"gas", "coal"}:
                continue
            relevant_rows = [
                row for row in fuel_rows
                if row[0] is not None and row[0] <= report_year
            ]
            selected_row = max(relevant_rows, key=lambda row: row[0]) if relevant_rows else min(
                fuel_rows, key=lambda row: row[0] if row[0] is not None else float("inf"),
            )
            categories[machine_id] = selected_row[1]
    return categories


def _renewable_station_types_by_zone(version_id):
    if version_id is None:
        return {}

    from app.generation.models.machine.machine_model import Machine
    from app.generation.models.station.station_model import Station
    from app.generation.services.station_services.station_power_aggregation import machine_not_archived_clause
    from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
    from app.refdata.models.territories.regional_district_model import RegionalDistrict

    query = db.session.query(RegionalDistrict.id_energy_zone, StationType.name).join(
        Station, Station.id_regional_district == RegionalDistrict.id,
    ).join(
        Machine, Machine.id_station == Station.id,
    ).join(
        StationType, Station.id_station_type == StationType.id,
    )
    for model in (RegionalDistrict, Station, Machine, StationType):
        query = filter_by_explicit_db_version(query, model, version_id)
    rows = query.filter(
        StationType.name.in_(("ВЭС", "СЭС")),
        machine_not_archived_clause(),
    ).all()
    station_types_by_zone = {}
    for energy_zone_id, station_type_name in rows:
        station_types_by_zone.setdefault(energy_zone_id, set()).add(
            _normalized_technology_name(station_type_name)
        )
    return station_types_by_zone


def _technology_station_type_names(technology_type):
    technology_name = (technology_type.name or "").strip().casefold()
    if technology_name == "накопитель (гаэс)":
        return {"ГАЭС"}
    if technology_name == "виэ":
        return {"ВЭС", "СЭС"}
    return {(technology_type.name or "").strip()} if technology_name else set()


def _technology_group_uses_one_mw(technology_type, group):
    technology_name = (technology_type.name or "").strip().casefold()
    block_type = (getattr(group, "technology_block_type", None) or "").strip().casefold()
    if block_type == "неблочная":
        return True
    if block_type == "блочная":
        return False
    return technology_name in {"гэс", "накопитель (гаэс)", "виэ"}


def _technology_transmission_cost(technology_type, group):
    type_name = _normalized_technology_name(technology_type.name)
    group_name = _normalized_technology_name(group.name if group is not None else None)
    is_thermal = type_name == "тэс" or type_name.startswith(("кэс", "тэц"))
    if (
        type_name == "виэ"
        or re.search(r"\bгту\b", f"{type_name} {group_name}")
        or (is_thermal and _technology_group_uses_one_mw(technology_type, group))
    ):
        return 0
    return 0.33


def _technology_group_uses_average_power(technology_type, group):
    technology_name = (technology_type.name or "").strip().casefold()
    block_type = (getattr(group, "technology_block_type", None) or "").strip().casefold()
    return block_type == "блочная" or (
        technology_name in {"тэс", "аэс"} and group is None
    )


def _fallback_technology_group_name(technology_type):
    name = (technology_type.name or "").strip()
    if name.casefold() == "накопитель (гаэс)":
        name = "ГАЭС"
    return name


def _normalized_technology_name(value):
    return " ".join((value or "").casefold().split())


def _is_bn_800_unit(group_name, machine_name):
    return any(
        re.match(r"^(?:рбн|бн)\s*[-–]?\s*800(?!\d)", _normalized_technology_name(name))
        for name in (group_name, machine_name)
        if name
    )


def _is_excluded_technology(name):
    return re.match(r"^(?:губт|вэр|дэс)\b", _normalized_technology_name(name)) is not None


def _technology_display_order(search_texts, technology_types):
    search_texts = [
        _normalized_technology_name(value)
        for value in search_texts
        if _normalized_technology_name(value)
    ]
    if not search_texts:
        return None

    matches = []
    for technology_type in technology_types:
        name = _normalized_technology_name(technology_type.name)
        if not name:
            continue
        for priority, search_text in enumerate(search_texts):
            if name == search_text:
                matches.append((priority, 0, -len(name), technology_type))
                break
            if name in search_text or search_text in name:
                matches.append((priority, 1, -len(name), technology_type))
                break
    if not matches:
        return None

    matches.sort(key=lambda item: (
        item[0], item[1], item[2],
        item[3].display_order is None,
        item[3].display_order if item[3].display_order is not None else item[3].id,
        item[3].id,
    ))
    return matches[0][3].display_order


def _thermal_plant_kind(group_name):
    name = _normalized_technology_name(group_name)
    if re.match(r"^блок(?:и)?(?:\b|[-–])", name):
        return "КЭС"
    if "тэц" in name:
        return "ТЭЦ"
    if "кэс" in name:
        return "КЭС"
    return None


def _technology_minimum_power(technology_type, technology_name, fuel_category):
    type_name = _normalized_technology_name(technology_type.name)
    display_name = _normalized_technology_name(technology_name)
    if type_name == "аэс":
        return 1

    is_thermal = type_name == "тэс" or type_name.startswith(("кэс", "тэц"))
    if not is_thermal:
        return 0
    if fuel_category == "gas":
        return 0.4
    if fuel_category == "coal":
        return 0.6
    if "газ" in display_name or "газ" in type_name:
        return 0.4
    if "уголь" in display_name or "уголь" in type_name:
        return 0.6
    return 0


def _technology_number_for_row(technology_type, group, fuel_category, technology_types):
    group_name = getattr(group, "name", None)
    if _normalized_technology_name(technology_type.name) != "тэс":
        return _technology_display_order(
            (technology_type.name, group_name),
            technology_types,
        )

    fuel_label = {"gas": "газ", "coal": "уголь"}.get(fuel_category)
    thermal_plant_kind = _thermal_plant_kind(group_name)
    if not fuel_label or not thermal_plant_kind:
        return None
    return _technology_display_order(
        (f"{thermal_plant_kind} {fuel_label}",),
        technology_types,
    )


def _ensure_technology_rows(calculation, version_id, zones, username=None, *, rebuild=False):
    if not rebuild or calculation.technology_population_version >= TECHNOLOGY_POPULATION_VERSION:
        return False
    from app.generation.models.machine.machine_model import Machine
    from app.refdata.models.refdata_for_stations.machine.tes_machine_type_model import TesMachineType
    from app.generation.models.machine.machine_power_model import MachinePower
    from app.generation.models.station.station_model import Station
    from app.generation.services.station_services.station_power_aggregation import machine_not_archived_clause
    from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
    from app.refdata.models.territories.regional_district_model import RegionalDistrict
    from app.refdata.services.year_management_services import (
        get_current_year_info,
        get_general_scheme_end_year,
    )

    preserved_values = {
        (row.energy_zone_id, row.name): {
            field: value for field, value in (row.numeric_values or {}).items()
            if field not in {"unit_power", "quantity_min", "quantity_mod", "quantity_max"}
        }
        for row in calculation.technologies
    }
    preserved_values_by_group = {}
    preserved_values_by_group_identity = {}
    preserved_planned_values_by_type = {}
    preserved_planned_values_by_station = {}
    for row in calculation.technologies:
        planned = (
            row.planned_station_id is not None
            or (row.name or "").endswith(" (планируемые)")
        )
        if planned and row.equipment_group_type_id is None:
            preserved_values = {
                field: value for field, value in (row.numeric_values or {}).items()
                if field not in {"unit_power", "quantity_min", "quantity_mod", "quantity_max"}
            }
            if row.planned_station_id is not None:
                preserved_planned_values_by_station.setdefault((
                    row.energy_zone_id, row.technology_type_id, row.planned_station_id, row.fuel_category,
                ), []).append(preserved_values)
            else:
                preserved_planned_values_by_type.setdefault((
                    row.energy_zone_id, row.technology_type_id, row.fuel_category,
                ), []).append(preserved_values)
        if row.equipment_group_type_id is None:
            continue
        preserved_group_values = {
            field: value for field, value in (row.numeric_values or {}).items()
            if field not in {"unit_power", "quantity_min", "quantity_mod", "quantity_max"}
        }
        group_key = (
            row.energy_zone_id,
            row.technology_type_id,
            row.equipment_group_type_id,
            row.fuel_category,
            planned,
        )
        preserved_values_by_group[group_key] = preserved_group_values
        preserved_values_by_group_identity.setdefault(group_key[:3] + (planned,), []).append(
            preserved_group_values
        )
    calculation_id = getattr(calculation, "id", None)
    existing_technologies = list(calculation.technologies)
    new_technologies = []
    if not zones:
        if calculation_id is None:
            calculation.technologies = []
        else:
            for row in existing_technologies:
                calculation.technologies.remove(row)
                db.session.delete(row)
        calculation.technology_population_version = TECHNOLOGY_POPULATION_VERSION
        return True

    groups = filter_by_explicit_db_version(
        EquipmentGroupType.query, EquipmentGroupType, version_id
    ).filter(EquipmentGroupType.id > 0).order_by(
        EquipmentGroupType.display_order.asc().nullslast(), EquipmentGroupType.id
    ).all()
    groups = [
        group for group in groups
        if (group.name or "").strip().casefold() not in ("", "не указано", "без группы оборудования")
    ]
    if not groups:
        calculation.technology_population_version = TECHNOLOGY_POPULATION_VERSION
        return True
    groups_by_id = {group.id: group for group in groups}
    thermal_group_labels = {
        group.id: thermal_equipment_group_label(group.name)
        for group in groups
    }
    thermal_groups_by_label = {}
    for group in groups:
        label = thermal_group_labels[group.id]
        if group.name.strip() == label:
            thermal_groups_by_label[label] = group
        else:
            thermal_groups_by_label.setdefault(label, group)

    technology_types = filter_by_explicit_db_version(
        TechnologyType.query, TechnologyType, version_id
    ).filter(TechnologyType.id > 0).order_by(
        TechnologyType.display_order.asc().nullslast(), TechnologyType.id
    ).all()
    population_types = list(technology_types)
    if not any(_normalized_technology_name(item.name) == "тэс" for item in population_types):
        population_types.append(SimpleNamespace(id=None, name="ТЭС"))
    station_names_by_type = {
        technology_type.id: _technology_station_type_names(technology_type)
        for technology_type in population_types
    }
    station_name_to_type = {
        station_name.casefold(): technology_type_id
        for technology_type_id, station_names in station_names_by_type.items()
        for station_name in station_names
    }
    station_names = {
        station_name
        for station_names in station_names_by_type.values()
        for station_name in station_names
    }
    type_names_by_id = {
        technology_type.id: (technology_type.name or "").strip().casefold()
        for technology_type in population_types
    }
    group_station_type_ids = {
        group.id_station_type for group in groups if group.id_station_type is not None
    }
    group_station_types = filter_by_explicit_db_version(
        StationType.query, StationType, version_id
    ).filter(
        StationType.id.in_(group_station_type_ids)
    ).all() if group_station_type_ids else []
    group_station_names_by_id = {
        station_type.id: (station_type.name or "").strip().casefold()
        for station_type in group_station_types
    }
    group_station_orders_by_id = {
        station_type.id: station_type.display_order
        for station_type in group_station_types
    }
    if not station_names:
        calculation.technology_population_version = TECHNOLOGY_POPULATION_VERSION
        return True

    zone_ids = {zone.id for zone in zones}
    machine_query = db.session.query(
        Machine.id,
        Machine.machine_name,
        Machine.id_equipment_group,
        Station.id,
        Station.name,
        RegionalDistrict.id_energy_zone,
        StationType.name,
        StationType.display_order,
        Machine.date_exploitation_expected,
        Machine.date_exploitation,
    ).join(
        Station, Machine.id_station == Station.id,
    ).join(
        StationType, Station.id_station_type == StationType.id,
    ).join(
        RegionalDistrict, Station.id_regional_district == RegionalDistrict.id,
    )
    for model in (Machine, Station, StationType, RegionalDistrict):
        machine_query = filter_by_explicit_db_version(machine_query, model, version_id)
    machine_query = machine_query.filter(
        RegionalDistrict.id_energy_zone.in_(zone_ids),
        StationType.name.in_(station_names),
        machine_not_archived_clause(),
    )

    machine_records = machine_query.all()
    machine_tes_type_ids = dict(db.session.query(
        Machine.id, Machine.id_tes_machine_type,
    ).filter(
        Machine.database_version_id == version_id,
        Machine.id_tes_machine_type.isnot(None),
    ).all())
    tes_type_ids = set(machine_tes_type_ids.values())
    tes_type_names = {
        item.id: item.name
        for item in filter_by_explicit_db_version(
            TesMachineType.query, TesMachineType, version_id,
        ).filter(TesMachineType.id.in_(tes_type_ids)).all()
    } if tes_type_ids else {}
    year_info = get_current_year_info(version_id)
    current_year = year_info.get("current_year") or None
    sipr_end = year_info.get("sipr_end") or None
    general_scheme_end = get_general_scheme_end_year(current_year)
    from app.rational_structure.services.territory_equipment_services import (
        equipment_series, load_territory_equipment_sources,
    )

    runtime_rows, runtime_groups, runtime_technologies, runtime_powers, runtime_base_year = (
        load_territory_equipment_sources(version_id)
    )
    runtime_rows_by_zone_and_machine = {
        (row["energy_zone_id"], row["machine_id"]): row for row in runtime_rows
    }
    profiles_by_group_id = {
        group.id: getattr(group, "_territory_technology_profile", None)
        for group in runtime_groups
    }
    machine_station_names = {}
    station_names_by_id = {}
    station_row_candidates_by_station = {}
    planned_candidate_machine_ids = set()
    station_row_candidate_machine_ids = set()
    already_operating_machine_ids = set()
    for (
        machine_id, machine_name, equipment_group_id, station_id, station_display_name, _,
        station_type_name, _, expected_year, exploitation_year,
    ) in machine_records:
        station_names_by_id[station_id] = station_display_name
        station_name = (station_type_name or "").strip().casefold()
        machine_station_names[machine_id] = station_name
        if (
            current_year is not None
            and exploitation_year is not None
            and exploitation_year <= current_year
        ):
            already_operating_machine_ids.add(machine_id)
        group = groups_by_id.get(equipment_group_id)
        # В импортированных данных плановый год иногда записан в date_exploitation.
        is_planned_by_year = expected_year is not None or (
            current_year is not None
            and exploitation_year is not None
            and exploitation_year > current_year
        )
        if station_name == "аэс" or (
            is_planned_by_year and station_name in {"гэс", "гаэс"}
        ):
            planned_candidate_machine_ids.add(machine_id)
            station_row_candidates_by_station.setdefault(station_id, set()).add(machine_id)
            station_row_candidate_machine_ids.add(machine_id)
    machine_ids_by_zone_row = {}
    unclassified_thermal_group_labels = set()
    machine_group_by_id = {}
    machine_type_by_id = {}
    station_type_orders_by_name = {}
    fuel_categories_by_machine = _technology_fuel_categories(version_id)
    for (
        machine_id, _, equipment_group_id, station_id, _, zone_id,
        station_type_name, station_type_order, expected_year, exploitation_year,
    ) in machine_records:
        station_name = (station_type_name or "").strip().casefold()
        if station_type_order is not None:
            station_type_orders_by_name[station_name] = station_type_order
        if station_name not in station_name_to_type:
            continue
        technology_type_id = station_name_to_type[station_name]
        group = groups_by_id.get(equipment_group_id)
        if _is_excluded_technology(station_type_name) or (group and _is_excluded_technology(group.name)):
            continue

        technology_name = type_names_by_id[technology_type_id]
        if technology_name == "тэс" and thermal_machine_is_beyond_sipr_horizon(
            expected_year, exploitation_year, current_year, sipr_end,
        ):
            continue
        fuel_category = None
        subtype_id = None
        block_type_key = None
        if technology_name == "тэс":
            runtime_row = runtime_rows_by_zone_and_machine.get((zone_id, machine_id))
            if runtime_row is None:
                continue
            equipment_group_id = runtime_row["equipment_group_type_id"]
            group = groups_by_id.get(equipment_group_id)
            group_station_name = group_station_names_by_id.get(group.id_station_type) if group else None
            valid_station_names = {
                name.casefold() for name in station_names_by_type[technology_type_id]
            }
            if group is not None and group_station_name not in valid_station_names:
                continue
            profile_group = (
                thermal_groups_by_label.get(thermal_group_labels[group.id], group)
                if group is not None else None
            )
            profile = profiles_by_group_id.get(profile_group.id) if profile_group is not None else None
            if profile is not None and profile.main_fuel_type:
                fuel_category = _machine_fuel_type_category(profile.main_fuel_type)
            elif runtime_row["fuel_code"] is not None:
                fuel_category = thermal_fuel_category(runtime_row["fuel_code"]) or "other"
            elif group is not None:
                fuel_category = fuel_categories_by_machine.get(machine_id) or "other"
            else:
                fuel_category = "other"
            if fuel_category == "other":
                if profile is None or not profile.main_fuel_type:
                    equipment_group_id = None
                    group = None
            elif fuel_category not in {"gas", "coal"}:
                continue
            if group is None:
                if fuel_category == "other":
                    thermal_group_label = "Прочие"
                    unclassified_thermal_group_labels.add(thermal_group_label)
                else:
                    tes_type_name = tes_type_names.get(machine_tes_type_ids.get(machine_id))
                    thermal_group_label = _unclassified_thermal_group_label(tes_type_name)
                    unclassified_thermal_group_labels.add(thermal_group_label)
            else:
                thermal_group_label = thermal_group_labels[group.id]

        planned_station_id = station_id if machine_id in station_row_candidate_machine_ids else None
        row_key = (
            zone_id,
            technology_type_id,
            subtype_id if technology_name != "тэс" else None,
            fuel_category,
            block_type_key if technology_name != "тэс" else None,
            planned_station_id,
        )
        if technology_name == "тэс":
            row_key = (*row_key, thermal_group_label)
        machine_ids_by_zone_row.setdefault(row_key, set()).add(machine_id)
        machine_group_by_id[machine_id] = group.id if group is not None else None
        machine_type_by_id[machine_id] = technology_type_id


    machine_ids = set(machine_type_by_id)
    if not machine_ids:
        calculation.technology_population_version = TECHNOLOGY_POPULATION_VERSION
        return True

    station_type_orders_by_technology = {
        technology_type.id: min(
            (
                station_type_orders_by_name[name.casefold()]
                for name in station_names_by_type[technology_type.id]
                if name.casefold() in station_type_orders_by_name
            ),
            default=None,
        )
        for technology_type in population_types
    }
    population_types.sort(key=lambda technology_type: (
        station_type_orders_by_technology[technology_type.id] is None,
        station_type_orders_by_technology[technology_type.id] or 0,
        getattr(technology_type, "display_order", None) is None,
        getattr(technology_type, "display_order", None) or 0,
        technology_type.id or 0,
    ))

    version_power_years = filter_by_explicit_db_version(
        MachinePower.query, MachinePower, version_id
    ).with_entities(MachinePower.year_number).filter(
        MachinePower.year_number.isnot(None),
        MachinePower.p_ust.isnot(None),
    ).distinct().all()
    technology_quantity_year = _resolve_technology_quantity_year(
        version_id,
        sipr_end,
        general_scheme_end,
        {year for (year,) in version_power_years},
    )
    closed_equipment_group_ids = _closed_equipment_group_ids(groups, version_id)
    powers_by_machine = {}
    power_query = filter_by_explicit_db_version(
        MachinePower.query, MachinePower, version_id
    ).filter(
        MachinePower.id_machine.in_(machine_ids),
        MachinePower.p_ust.isnot(None),
    ).with_entities(MachinePower.id_machine, MachinePower.year_number, MachinePower.p_ust)
    for machine_id, year, power in power_query.all():
        if year is not None and power is not None:
            powers_by_machine.setdefault(machine_id, {})[year] = Decimal(str(power))

    resource_power_by_machine = {}
    if sipr_end is not None and technology_quantity_year is not None and runtime_rows:
        territory_rows = equipment_series(
            runtime_rows, runtime_groups, runtime_technologies, runtime_powers,
            [technology_quantity_year], runtime_base_year, None,
        )
        # Одна строка «Без группы оборудования» на листе может соответствовать нескольким подтипам ТЭС.
        for item in territory_rows:
            for block in ("first", "second"):
                for aggregate in item["contributors"]["series"][block][0]:
                    machine_id = aggregate["machine_id"]
                    resource_power_by_machine[machine_id] = (
                        resource_power_by_machine.get(machine_id, Decimal(0)) + aggregate["power"]
                    )

    planned_station_ids = set()
    aes_new_machine_ids_by_station = {}
    for station_id, candidate_machine_ids in station_row_candidates_by_station.items():
        station_name = machine_station_names[next(iter(candidate_machine_ids))]
        if station_name == "аэс":
            aes_new_machine_ids = {
                machine_id for machine_id in candidate_machine_ids
                if machine_id not in already_operating_machine_ids
                and current_year is not None
                and general_scheme_end is not None
                and powers_by_machine.get(machine_id, {}).get(current_year, Decimal(0)) <= 0
                and powers_by_machine.get(machine_id, {}).get(general_scheme_end, Decimal(0)) > 0
            }
            station_row_candidates_by_station[station_id] = aes_new_machine_ids
            aes_new_machine_ids_by_station[station_id] = aes_new_machine_ids
            planned_candidate_machine_ids.difference_update(candidate_machine_ids - aes_new_machine_ids)
            candidate_power = sum((
                powers_by_machine.get(machine_id, {}).get(general_scheme_end, Decimal(0))
                for machine_id in aes_new_machine_ids
            ), Decimal(0))
            if candidate_power > 0:
                planned_station_ids.add(station_id)
        elif technology_quantity_year is not None:
            candidate_power = sum((
                powers_by_machine.get(machine_id, {}).get(technology_quantity_year, Decimal(0))
                for machine_id in candidate_machine_ids
            ), Decimal(0))
            if candidate_power > Decimal(100):
                planned_station_ids.add(station_id)
    for row_key in list(machine_ids_by_zone_row):
        station_id = row_key[-2] if len(row_key) == 7 else row_key[-1]
        if station_id is None or machine_station_names.get(next(iter(machine_ids_by_zone_row[row_key]), None)) != "аэс":
            continue
        new_machine_ids = aes_new_machine_ids_by_station.get(station_id, set())
        active_machine_ids = machine_ids_by_zone_row[row_key] - new_machine_ids
        if active_machine_ids:
            common_key = (
                (*row_key[:-2], None, row_key[-1])
                if len(row_key) == 7 else (*row_key[:-1], None)
            )
            machine_ids_by_zone_row.setdefault(common_key, set()).update(active_machine_ids)
            machine_ids_by_zone_row[row_key].difference_update(active_machine_ids)
        if not machine_ids_by_zone_row[row_key]:
            machine_ids_by_zone_row.pop(row_key)
    for row_key in list(machine_ids_by_zone_row):
        group_key = row_key[-1] if len(row_key) == 7 else None
        station_id = row_key[-2] if len(row_key) == 7 else row_key[-1]
        if station_id is not None and station_id not in planned_station_ids:
            new_key = (
                (*row_key[:-2], None, group_key)
                if len(row_key) == 7 else (*row_key[:-1], None)
            )
            machine_ids_by_zone_row.setdefault(new_key, set()).update(
                machine_ids_by_zone_row.pop(row_key)
            )

    row_specs_by_type = {}
    for row_key in machine_ids_by_zone_row:
        if len(row_key) == 7:
            _, type_id, subtype_id, fuel_category, block_type_key, planned_station_id, equipment_group_id = row_key
            row_spec = (subtype_id, fuel_category, block_type_key, planned_station_id, equipment_group_id)
        else:
            _, type_id, subtype_id, fuel_category, block_type_key, planned_station_id = row_key
            row_spec = (subtype_id, fuel_category, block_type_key, planned_station_id)
        row_specs_by_type.setdefault(type_id, set()).add(row_spec)

    source_row = 0
    names_by_zone = {}
    for technology_type in population_types:
        technology_name = (technology_type.name or "").strip().casefold()
        row_specs = row_specs_by_type.get(technology_type.id, set())
        def row_spec_sort_key(spec):
            if technology_name == "тэс":
                subtype_id, fuel_category, block_type_key, planned_station_id, group_label = spec
                group = thermal_groups_by_label.get(group_label)
                return (
                    group is None,
                    _technology_availability_sort_key(group) if group is not None else 2,
                    group.display_order is None if group is not None else True,
                    group.display_order if group is not None and group.display_order is not None else 0,
                    group.id if group is not None else 0,
                    fuel_category != "gas",
                    fuel_category != "coal",
                    fuel_category or "",
                    planned_station_id is None,
                    planned_station_id or 0,
                )
            subtype_id, fuel_category, block_type_key, planned_station_id = spec
            return (
                subtype_id is not None,
                subtype_id or 0,
                fuel_category != "gas",
                fuel_category != "coal",
                fuel_category or "",
                {"блочная": 0, "неблочная": 1}.get(block_type_key, 2),
                block_type_key or "",
                planned_station_id is None,
                planned_station_id or 0,
            )

        ordered_row_specs = sorted(row_specs, key=row_spec_sort_key)
        for row_spec in ordered_row_specs:
            if technology_name == "тэс":
                subtype_id, fuel_category, block_type_key, planned_station_id, thermal_group_label = row_spec
                equipment_group = thermal_groups_by_label.get(thermal_group_label)
                if equipment_group is None and thermal_group_label not in unclassified_thermal_group_labels:
                    continue
                block_type_key = (
                    (equipment_group.technology_block_type or "").strip().casefold()
                    if equipment_group is not None else None
                )
                equipment_group_id = equipment_group.id if equipment_group is not None else None
            else:
                subtype_id, fuel_category, block_type_key, planned_station_id = row_spec
                equipment_group_id = None
            source_row += 1
            for zone in zones:
                machine_key = (
                    zone.id,
                    technology_type.id,
                    subtype_id,
                    fuel_category,
                    block_type_key,
                    planned_station_id,
                )
                if technology_name == "тэс":
                    machine_key = (*machine_key[:2], None, fuel_category, None, *machine_key[5:], thermal_group_label)
                group_machine_ids = machine_ids_by_zone_row.get(machine_key, set())
                if not group_machine_ids:
                    continue
                is_planned = (
                    planned_station_id is not None
                    and group_machine_ids.issubset(planned_candidate_machine_ids)
                )

                zone_group_ids = {
                    machine_group_by_id[machine_id]
                    for machine_id in group_machine_ids
                    if machine_group_by_id[machine_id] is not None
                }
                zone_groups = sorted(
                    (groups_by_id[group_id] for group_id in zone_group_ids),
                    key=lambda group: (
                        group_station_orders_by_id.get(group.id_station_type) is None,
                        group_station_orders_by_id.get(group.id_station_type) or 0,
                        _technology_availability_sort_key(group),
                        group.display_order is None,
                        group.display_order or 0,
                        group.id,
                    ),
                )
                group = equipment_group if technology_name == "тэс" else None
                uses_one_mw = _technology_group_uses_one_mw(technology_type, group)
                uses_average_power = _technology_group_uses_average_power(technology_type, group)
                year_powers_by_machine = {
                    machine_id: powers_by_machine.get(machine_id, {}).get(technology_quantity_year, Decimal(0))
                    for machine_id in group_machine_ids
                } if technology_quantity_year is not None else {}
                current_power_by_machine = {
                    machine_id: powers_by_machine.get(machine_id, {}).get(current_year, Decimal(0))
                    for machine_id in group_machine_ids
                } if current_year is not None else {}
                surviving_machine_ids = {
                    machine_id for machine_id, power in year_powers_by_machine.items()
                    if power > 0 and current_power_by_machine.get(machine_id, Decimal(0)) > 0
                }

                unit_power = 1 if uses_one_mw else None
                if technology_quantity_year is not None and not uses_one_mw and (
                    uses_average_power or technology_name == "аэс"
                ):
                    power_source = (
                        surviving_machine_ids if technology_name == "аэс" and not is_planned
                        else group_machine_ids
                    )
                    powers = [
                        year_powers_by_machine.get(machine_id, Decimal(0))
                        for machine_id in power_source
                    ]
                    powers = [power for power in powers if power > 0]
                    if powers:
                        unit_power = float(sum(powers, Decimal(0)) / len(powers))
                if technology_name == "аэс" and unit_power is None and general_scheme_end is not None:
                    general_scheme_powers = [
                        powers_by_machine.get(machine_id, {}).get(general_scheme_end, Decimal(0))
                        for machine_id in group_machine_ids
                    ]
                    general_scheme_powers = [power for power in general_scheme_powers if power > 0]
                    if general_scheme_powers:
                        unit_power = float(sum(general_scheme_powers, Decimal(0)) / len(general_scheme_powers))

                numeric_values = {
                    "standard_deviation": 0.2 if technology_name == "виэ" else 0,
                    "transmission_cost": _technology_transmission_cost(technology_type, group),
                }
                if unit_power is not None:
                    numeric_values["unit_power"] = unit_power
                if technology_name != "тэс":
                    numeric_values["quantity_mod"] = 0
                if technology_name == "тэс" and technology_quantity_year is not None:
                    target_year_powers = list(year_powers_by_machine.values())
                    target_year_quantity = (
                        sum((power for power in target_year_powers if power > 0), Decimal(0))
                        if uses_one_mw
                        else sum(1 for power in target_year_powers if power > 0)
                    )
                    numeric_values["quantity_min"] = float(target_year_quantity)
                    if sipr_end is not None:
                        sipr_powers = [
                            powers_by_machine.get(machine_id, {}).get(sipr_end, Decimal(0))
                            for machine_id in group_machine_ids
                        ]
                        sipr_quantity = (
                            sum((power for power in sipr_powers if power > 0), Decimal(0))
                            if uses_one_mw
                            else sum(1 for power in sipr_powers if power > 0)
                        )
                        resource_machine_ids = group_machine_ids & resource_power_by_machine.keys()
                        resource_quantity = (
                            sum((resource_power_by_machine[machine_id] for machine_id in resource_machine_ids),
                                Decimal(0))
                            if uses_one_mw else len(resource_machine_ids)
                        )
                        numeric_values["quantity_mod"] = float(sipr_quantity - resource_quantity)
                elif technology_name == "аэс" and technology_quantity_year is not None:
                    numeric_values["quantity_min"] = 0 if is_planned else len(surviving_machine_ids)
                    numeric_values["quantity_max"] = sum(
                        1 for power in year_powers_by_machine.values() if power > 0
                    )
                elif technology_name in {"гэс", "гаэс", "накопитель (гаэс)", "виэ"} and technology_quantity_year is not None:
                    surviving_quantity = (
                        sum((year_powers_by_machine[machine_id] for machine_id in surviving_machine_ids), Decimal(0))
                        if uses_one_mw else len(surviving_machine_ids)
                    )
                    numeric_values["quantity_min"] = 0 if is_planned else float(surviving_quantity)
                    if technology_name in {"гэс", "гаэс", "накопитель (гаэс)", "виэ"}:
                        numeric_values["quantity_max"] = float(sum(
                            (power for power in year_powers_by_machine.values() if power > 0),
                            Decimal(0),
                        ))
                elif technology_quantity_year is not None:
                    year_powers = list(year_powers_by_machine.values())
                    quantity = (
                        sum((power for power in year_powers if power > 0), Decimal(0))
                        if uses_one_mw
                        else sum(1 for power in year_powers if power > 0)
                    )
                    if quantity > 0:
                        numeric_values["quantity_min"] = float(quantity)

                closed_group_ids = zone_group_ids & closed_equipment_group_ids
                if not zone_group_ids and technology_name != "аэс":
                    row_station_type_names = {
                        machine_station_names[machine_id]
                        for machine_id in group_machine_ids
                        if machine_station_names.get(machine_id)
                    }
                    applicable_group_ids = {
                        group.id for group in groups
                        if group_station_names_by_id.get(group.id_station_type) in row_station_type_names
                    }
                    if applicable_group_ids and applicable_group_ids.issubset(closed_equipment_group_ids):
                        closed_group_ids = applicable_group_ids
                if (
                    closed_group_ids
                    and "quantity_min" in numeric_values
                    and technology_name not in {"гэс", "гаэс", "накопитель (гаэс)", "виэ"}
                    and not (technology_name == "аэс" and is_planned)
                ):
                    numeric_values["quantity_max"] = (
                        float(numeric_values["quantity_min"])
                        + numeric_values.get("quantity_mod", 0)
                    )

                previous_technology_name = None
                if planned_station_id is not None:
                    fuel_label = FUEL_CATEGORIES.get(fuel_category, "").lower()
                    group_name = station_names_by_id[planned_station_id]
                elif technology_name == "тэс":
                    fuel_label = FUEL_CATEGORIES[fuel_category].lower()
                    block_label = (group.technology_block_type or "").strip() if group else ""
                    block_label = block_label or "блочность не указана"
                    previous_subtype_name = next(
                        (name.upper() for name in ("пгу", "псу", "гту") if name in thermal_group_label.casefold()),
                        "Подтип не указан",
                    )
                    previous_technology_name = f"{previous_subtype_name} ({fuel_label}, {block_label})"
                    group_name = thermal_equipment_row_label(
                        thermal_group_label, fuel_category,
                    )
                else:
                    fuel_label = FUEL_CATEGORIES.get(fuel_category, "").lower()
                    group_name = _fallback_technology_group_name(technology_type)
                numeric_values["minimum_power"] = _technology_minimum_power(
                    technology_type, group_name, fuel_category
                )
                zone_names = names_by_zone.setdefault(zone.id, set())
                if group_name in zone_names:
                    if technology_name == "тэс":
                        disambiguator = block_type_key or "блочность не указана"
                        group_name = f"{group_name} [{disambiguator}]"
                    else:
                        disambiguator = fuel_label or "без категории топлива"
                        group_name = f"{group_name} ({disambiguator})"
                    if group_name in zone_names:
                        group_name = f"{group_name} [тип {technology_type.id}]"
                    if group_name in zone_names:
                        group_name = f"{group_name} [{source_row}]"
                zone_names.add(group_name)
                technology_number = _technology_number_for_row(
                    technology_type,
                    group,
                    fuel_category,
                    technology_types,
                )
                matching_old_values = [
                    preserved_values_by_group[key]
                    for group_id in zone_group_ids
                    if (key := (
                        zone.id, technology_type.id, group_id, fuel_category, is_planned
                    )) in preserved_values_by_group
                ]
                if not matching_old_values:
                    group_value_candidates = [
                        values
                        for group_id in zone_group_ids
                        for values in preserved_values_by_group_identity.get((
                            zone.id, technology_type.id, group_id, is_planned,
                        ), ())
                    ]
                    if len(group_value_candidates) == 1:
                        matching_old_values = group_value_candidates
                if planned_station_id is not None:
                    matching_old_values.extend(preserved_planned_values_by_station.get((
                        zone.id, technology_type.id, planned_station_id, fuel_category,
                    ), []))
                    matching_old_values.extend(preserved_planned_values_by_type.get((
                        zone.id, technology_type.id, fuel_category,
                    ), []))
                preserved_fields = (
                    set().union(*(values.keys() for values in matching_old_values))
                    if matching_old_values else set()
                )
                for field in preserved_fields:
                    field_values = {
                        old_values[field] for old_values in matching_old_values if field in old_values
                    }
                    if len(field_values) == 1:
                        numeric_values[field] = field_values.pop()
                if previous_technology_name is not None:
                    numeric_values.update(
                        preserved_values.get((zone.id, previous_technology_name), {})
                    )
                numeric_values.update(preserved_values.get((zone.id, group_name), {}))
                new_technologies.append(RationalStructureCalculationTechnology(
                    calculation_id=calculation_id,
                    energy_zone_id=zone.id,
                    name=group_name,
                    technology_number=technology_number,
                    technology_type_id=technology_type.id,
                    equipment_group_type_id=equipment_group_id,
                    planned_station_id=planned_station_id,
                    fuel_category=fuel_category,
                    source_row=source_row,
                    numeric_values=numeric_values,
                    created_by=username,
                ))
    if calculation_id is None:
        calculation.technologies = new_technologies
    else:
        existing_by_key = {
            (row.energy_zone_id, row.name): row for row in existing_technologies
        }
        retained_keys = set()
        for generated in new_technologies:
            key = (generated.energy_zone_id, generated.name)
            retained_keys.add(key)
            existing = existing_by_key.get(key)
            if existing is None:
                calculation.technologies.append(generated)
                continue
            for field in (
                "technology_number",
                "technology_type_id",
                "equipment_group_type_id",
                "planned_station_id",
                "fuel_category",
                "source_row",
                "numeric_values",
            ):
                setattr(existing, field, getattr(generated, field))
            existing.modified_by = username
        for key, existing in existing_by_key.items():
            if key not in retained_keys:
                calculation.technologies.remove(existing)
                db.session.delete(existing)
    calculation.technology_population_version = TECHNOLOGY_POPULATION_VERSION
    return True


def _calculation_table_state(calculation):
    tables = {
        "Функционалы": calculation.functionals,
        "Энергозоны": calculation.zones,
        "Технологии": calculation.technologies,
        "Матрица МСК": [cell for section in calculation.transfer_sections for cell in section.cells],
    }
    return {
        title: {str(row.id): snapshot_columns(inspect(row).mapper, row) for row in rows}
        for title, rows in tables.items()
    }


def _ensure_editable_tables(calculation, version_id, username=None, *, refresh_automatic_values=False):
    before = _calculation_table_state(calculation)
    changed = False
    if not calculation.functionals:
        _store_functionals(calculation, FUNCTIONAL_ROWS, username)
        changed = True
    if not calculation.zones:
        _store_zones(calculation, _default_zone_rows(version_id), username)
        changed = True
    zones = _energy_zones(version_id)
    latest_calculation = get_latest_calculation(version_id)
    rebuild_technologies = latest_calculation is not None and latest_calculation.id == calculation.id
    technologies_rebuilt = _ensure_technology_rows(
        calculation, version_id, zones, username, rebuild=rebuild_technologies,
    )
    changed = technologies_rebuilt or changed
    if refresh_automatic_values and rebuild_technologies:
        if not technologies_rebuilt:
            changed = _refresh_automatic_technology_values(calculation, version_id) or changed
        with db.session.no_autoflush:
            changed = _refresh_automatic_capital_costs(calculation, version_id) or changed
    for section in calculation.transfer_sections:
        existing_zone_ids = {cell.energy_zone_id for cell in section.cells}
        for zone in zones:
            if zone.id not in existing_zone_ids:
                section.cells.append(RationalStructureCalculationTransferCell(
                    energy_zone_id=zone.id,
                    membership=0,
                    created_by=username,
                ))
                changed = True
    if changed:
        db.session.flush()
        for title, rows in _calculation_table_state(calculation).items():
            queue_rational_change(
                username or "Система", "Автоматически обновлена таблица расчета",
                before=before[title], after=rows, version_id=version_id, entity_id=calculation.id,
                context=f"Расчет №{calculation.number}; таблица {title}",
            )
        db.session.commit()


def _decimal_text(value):
    return format(value.normalize(), "f")


def _functional_context_rows(calculation):
    return [
        {
            "id": row.id,
            "number": row.functional_number,
            "name": row.name,
            "unit": row.unit,
            "maximum": _decimal_text(row.maximum),
            "status": row.status,
        }
        for row in calculation.functionals
    ]


def _zone_context_rows(calculation):
    return [
        {
            "id": row.id,
            "number": row.zone_number,
            "damage_price": _decimal_text(row.damage_price),
            "slope": _decimal_text(row.slope),
            "forward_limit": _decimal_text(row.forward_limit),
            "reverse_limit": _decimal_text(row.reverse_limit),
        }
        for row in calculation.zones
    ]


def _transfer_context_rows(calculation):
    return [
        {
            "id": section.id,
            "name": section.name,
            "source_row": section.source_row,
            "cells": {
                cell.energy_zone_id: {"id": cell.id, "membership": cell.membership}
                for cell in section.cells
            },
        }
        for section in calculation.transfer_sections
    ]


def _planned_technology_name_from_row(row):
    if getattr(row, "equipment_group_type_id", None) is not None:
        return None
    if getattr(row, "fuel_category", None) not in {"gas", "coal"}:
        return None

    name = (row.name or "").strip()
    normalized_name = _normalized_technology_name(name)
    if normalized_name.startswith(("бл. ", "агр. ")):
        name = name[4:].strip()
        if name.casefold().endswith(" уголь"):
            name = name[:-len(" уголь")].rstrip()
        return name
    if " (" in name:
        return name.partition(" (")[0].strip()
    return None


def _technology_name_sort_key(row):
    subtype_name = _planned_technology_name_from_row(row)
    if subtype_name is None:
        return (1, _normalized_technology_name(row.name))
    return (0, _normalized_technology_name(subtype_name))


def _technology_aggregate_details(technologies, version_id, quantity_year, type_names):
    if version_id is None or quantity_year is None:
        return {}

    from app.generation.models.machine.machine_model import Machine
    from app.generation.models.machine.machine_power_model import MachinePower
    from app.generation.models.station.station_model import Station
    from app.generation.services.station_services.station_power_aggregation import machine_not_archived_clause
    from app.refdata.models.refdata_for_stations.machine.tes_machine_type_model import TesMachineType
    from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
    from app.refdata.models.territories.regional_district_model import RegionalDistrict
    from app.refdata.services.year_management_services import (
        get_current_year_info,
        get_general_scheme_end_year,
    )

    groups = filter_by_explicit_db_version(
        EquipmentGroupType.query, EquipmentGroupType, version_id
    ).filter(EquipmentGroupType.id > 0).all()
    groups_by_id = {group.id: group for group in groups}
    group_labels_by_id = {
        group.id: thermal_equipment_group_label(group.name) for group in groups
    }
    group_station_type_ids = {
        group.id_station_type for group in groups if group.id_station_type is not None
    }
    station_types_by_id = {
        station_type.id: station_type
        for station_type in filter_by_explicit_db_version(
            StationType.query, StationType, version_id
        ).filter(StationType.id.in_(group_station_type_ids)).all()
    } if group_station_type_ids else {}
    group_station_names_by_id = {
        station_type_id: (station_type.name or "").strip().casefold()
        for station_type_id, station_type in station_types_by_id.items()
    }
    group_station_names_original_by_id = {
        station_type_id: (station_type.name or "").strip()
        for station_type_id, station_type in station_types_by_id.items()
    }
    station_names_by_row = {}
    for row in technologies:
        group = groups_by_id.get(getattr(row, "equipment_group_type_id", None))
        if group and group.id_station_type in group_station_names_original_by_id:
            station_names = {group_station_names_original_by_id[group.id_station_type]}
        else:
            technology_type_name = type_names.get(getattr(row, "technology_type_id", None), "")
            if not technology_type_name and (
                " – группа оборудования не определена" in (row.name or "")
                or (row.name == "Прочие" and getattr(row, "fuel_category", None) == "other")
            ):
                technology_type_name = "ТЭС"
            if not technology_type_name:
                technology_type_name = _lcoe_technology_type_name(row, "") or row.name
            station_names = _technology_station_type_names(
                SimpleNamespace(name=technology_type_name)
            )
        station_names_by_row[row.id] = {name for name in station_names if name}

    station_names = {
        name for names in station_names_by_row.values() for name in names
    }
    if not station_names:
        return {}

    fuel_categories = _technology_fuel_categories(version_id)
    thermal_sources_by_machine = {}
    needs_thermal_runtime_details = any(
        _normalized_technology_name(_lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )) == "тэс"
        for row in technologies
    )
    if needs_thermal_runtime_details:
        from sqlalchemy import inspect
        from app.rational_structure.services.territory_equipment_services import (
            load_territory_equipment_sources,
        )

        technology_schema = (
            None if db.engine.dialect.name == "sqlite" else TechnologyType.__table__.schema
        )
        if inspect(db.engine).has_table(TechnologyType.__tablename__, schema=technology_schema):
            runtime_rows, runtime_groups, _, _, _ = load_territory_equipment_sources(version_id)
            thermal_sources_by_machine = _thermal_runtime_source_by_machine(
                runtime_rows, runtime_groups,
            )
    year_info = get_current_year_info(version_id)
    current_year = year_info.get("current_year")
    sipr_end = year_info.get("sipr_end") or None
    general_scheme_end = get_general_scheme_end_year(current_year)

    machine_query = db.session.query(
        Machine.id, Machine.machine_number, Machine.machine_name, Machine.id_equipment_group,
        Machine.id_tes_machine_type,
        Station.id, Station.name, StationType.name, RegionalDistrict.id_energy_zone,
        Machine.date_exploitation_expected,
        Machine.date_exploitation, MachinePower.p_ust,
    ).join(
        Station, Machine.id_station == Station.id,
    ).join(
        StationType, Station.id_station_type == StationType.id,
    ).join(
        RegionalDistrict, Station.id_regional_district == RegionalDistrict.id,
    ).outerjoin(
        MachinePower, and_(
            MachinePower.id_machine == Machine.id,
            MachinePower.database_version_id == version_id,
            MachinePower.year_number == quantity_year,
        ),
    ).filter(StationType.name.in_(station_names), machine_not_archived_clause()).order_by(
        Station.name, Machine.machine_number, Machine.id
    )
    for model in (Machine, Station, StationType, RegionalDistrict):
        machine_query = filter_by_explicit_db_version(machine_query, model, version_id)

    station_name_keys = {name.casefold() for name in station_names}
    machine_records = machine_query.all()
    tes_type_ids = {
        record[4] for record in machine_records if record[4] is not None
    }
    tes_type_names = {
        item.id: item.name
        for item in filter_by_explicit_db_version(
            TesMachineType.query, TesMachineType, version_id,
        ).filter(TesMachineType.id.in_(tes_type_ids)).all()
    } if tes_type_ids else {}
    powers_by_machine_and_year = {}
    relevant_years = {year for year in (current_year, general_scheme_end) if year is not None}
    machine_ids_for_power = {record[0] for record in machine_records}
    if relevant_years and machine_ids_for_power:
        power_rows = filter_by_explicit_db_version(
            MachinePower.query, MachinePower, version_id,
        ).filter(
            MachinePower.id_machine.in_(machine_ids_for_power),
            MachinePower.year_number.in_(relevant_years),
            MachinePower.p_ust.isnot(None),
        ).with_entities(MachinePower.id_machine, MachinePower.year_number, MachinePower.p_ust).all()
        for machine_id, year_number, power in power_rows:
            powers_by_machine_and_year.setdefault(machine_id, {})[year_number] = Decimal(str(power))

    machines_by_zone_station_type = {}
    station_row_candidates_by_station = {}
    for record in machine_records:
        (machine_id, machine_number, machine_name, group_id, tes_machine_type_id,
         station_id, station_name, station_type_name, zone_id, expected_year,
         exploitation_year, power) = record
        station_name_key = (station_type_name or "").strip().casefold()
        if station_name_key not in station_name_keys:
            continue
        group = groups_by_id.get(group_id)
        type_name = station_name_key
        fuel_category = fuel_categories.get(machine_id)
        if type_name == "тэс":
            if thermal_machine_is_beyond_sipr_horizon(
                expected_year, exploitation_year, current_year, sipr_end,
            ):
                continue
            thermal_source = thermal_sources_by_machine.get(machine_id)
            if thermal_source is not None:
                group_id = thermal_source["equipment_group_type_id"]
                group = groups_by_id.get(group_id)
                fuel_category = thermal_source["fuel_category"]
            if (
                group is not None
                and group_station_names_by_id.get(group.id_station_type) != station_name_key
            ) or fuel_category not in {"gas", "coal", "other"}:
                continue
        if _is_excluded_technology(station_type_name) or (group and _is_excluded_technology(group.name)):
            continue
        planned_by_year = expected_year is not None or (
            current_year is not None and exploitation_year is not None
            and exploitation_year > current_year
        )
        current_power = powers_by_machine_and_year.get(machine_id, {}).get(
            current_year, Decimal(0),
        )
        general_scheme_power = powers_by_machine_and_year.get(machine_id, {}).get(
            general_scheme_end, Decimal(0),
        )
        is_new_aes_unit = (
            station_name_key == "аэс" and current_power <= 0 and general_scheme_power > 0
        )
        is_planned_candidate = is_new_aes_unit or (
            planned_by_year and station_name_key in {"гэс", "гаэс"}
        )
        is_station_row_candidate = is_new_aes_unit or (
            planned_by_year and station_name_key in {"гэс", "гаэс"}
        )
        machine = {
            "id": machine_id,
            "number": machine_number,
            "name": machine_name,
            "group_id": group_id,
            "group_label": group_labels_by_id.get(group_id),
            "tes_machine_type_name": tes_type_names.get(tes_machine_type_id),
            "station_id": station_id,
            "station": station_name,
            "station_type": station_name_key,
            "zone_id": zone_id,
            "type_name": type_name,
            "fuel_category": fuel_category,
            "power": Decimal(str(power)) if power is not None else None,
            "general_scheme_power": general_scheme_power,
            "planned_candidate": is_planned_candidate,
            "station_row_candidate": is_station_row_candidate,
        }
        machines_by_zone_station_type.setdefault((zone_id, station_name_key), []).append(machine)
        if is_station_row_candidate:
            station_row_candidates_by_station.setdefault(station_id, []).append(machine)

    planned_station_ids = {
        station_id for station_id, candidates in station_row_candidates_by_station.items()
        if sum((
            machine["general_scheme_power"] if machine["station_type"] == "аэс"
            else machine["power"] or Decimal(0)
            for machine in candidates
        ), Decimal(0)) > (
            Decimal(0) if candidates and candidates[0]["station_type"] == "аэс" else Decimal(100)
        )
    }
    details_by_row = {}
    for row in technologies:
        candidates = [
            machine
            for station_type_name in station_names_by_row.get(row.id, ())
            for machine in machines_by_zone_station_type.get(
                (row.energy_zone_id, station_type_name.casefold()),
                (),
            )
        ]
        row_group_id = getattr(row, "equipment_group_type_id", None)
        row_group_label = group_labels_by_id.get(row_group_id)
        row_fuel_category = getattr(row, "fuel_category", None)
        planned_station_id = getattr(row, "planned_station_id", None)
        details = []
        for machine in candidates:
            if planned_station_id is not None:
                if (machine["station_id"] != planned_station_id or not machine["station_row_candidate"]
                        or planned_station_id not in planned_station_ids):
                    continue
            elif (machine["station_row_candidate"] and machine["station_id"] in planned_station_ids):
                continue

            if row_group_id is not None:
                if machine["type_name"] == "тэс":
                    if machine["group_label"] != row_group_label:
                        continue
                elif machine["group_id"] != row_group_id:
                    continue
            elif machine["type_name"] == "тэс":
                if row_fuel_category == "other":
                    if row.name != "Прочие" or machine["fuel_category"] != "other":
                        continue
                else:
                    if machine["group_id"] is not None:
                        continue
                    expected_label = thermal_equipment_row_label(
                        _unclassified_thermal_group_label(machine["tes_machine_type_name"]),
                        row_fuel_category,
                    )
                    if row.name != expected_label:
                        continue
            if row_fuel_category in {"gas", "coal"} and machine["fuel_category"] != row_fuel_category:
                continue
            if machine["power"] is None or machine["power"] <= 0:
                continue
            details.append({
                "year": None,
                "station": machine["station"] or "–",
                "number": machine["number"] or "–",
                "name": machine["name"] or "–",
                "power": machine["power"],
                "station_type": machine["station_type"],
                "station_id": machine["station_id"],
                "machine_id": machine["id"],
                "equipment_group_type_id": machine["group_id"],
                "pgu_machine_id": None,
            })
        if details:
            details_by_row[row.id] = details
    return details_by_row


def _technology_value_display_digits(field, numeric_values):
    if field == "capital_cost" and (
        numeric_values.get("capital_cost_from_tep")
        or numeric_values.get("capital_cost_from_prospective_place")
    ):
        return 2
    return TECHNOLOGY_DISPLAY_DIGITS.get(field, 0)


def _thermal_minimum_power_from_territory(version_id, technologies, type_names):
    thermal_rows = [
        row for row in technologies
        if _normalized_technology_name(_lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )) == "тэс"
        and getattr(row, "fuel_category", None) in {"gas", "coal"}
    ]
    if version_id is None or not thermal_rows:
        return {}

    from sqlalchemy import inspect

    from app.rational_structure.models.territory_input_model import TerritoryInput
    schema = None if db.engine.dialect.name == "sqlite" else TerritoryInput.__table__.schema
    if not inspect(db.engine).has_table(TerritoryInput.__tablename__, schema=schema):
        return {}

    from app.rational_structure.services.territory_equipment_services import (
        equipment_series, load_territory_equipment_sources,
    )
    from app.rational_structure.services.territory_input_services import build_territory_input_context
    from app.rational_structure.services.territory_input_page_services import territory_reference_years
    from app.refdata.services.year_management_services import get_current_year_info
    from app.generation.services.lcoe_calculation_parameters import _lcoe_equipment_group_family

    territory_context = build_territory_input_context(version_id, None, sheet="equipment")
    years = territory_context["years"]
    if not years:
        return {}
    end_year = max(years)
    year_features = territory_reference_years(version_id)[1]
    sipr_end = get_current_year_info(version_id).get("sipr_end") or None
    total_source_year = (
        sipr_end
        if sipr_end is not None and end_year > sipr_end and year_features.get(end_year) == "план"
        else end_year
    )

    runtime_rows, groups, source_technologies, powers, base_year = load_territory_equipment_sources(version_id)
    values_by_row_id = {row.id: (None, None) for row in thermal_rows}
    if not runtime_rows:
        return values_by_row_id
    groups_by_id = {group.id: group for group in groups}
    source_thermal_type_ids = {
        technology.id for technology in source_technologies
        if _normalized_technology_name(technology.name) == "тэс"
    } or {None}
    source_group_ids = {
        row.equipment_group_type_id for row in thermal_rows
        if getattr(row, "equipment_group_type_id", None) is not None
    }
    missing_groups = source_group_ids - groups_by_id.keys()
    if missing_groups:
        extra_groups = filter_by_explicit_db_version(
            EquipmentGroupType.query, EquipmentGroupType, version_id,
        ).filter(EquipmentGroupType.id.in_(missing_groups)).all()
        groups_by_id.update({group.id: group for group in extra_groups})
        groups.extend(extra_groups)
    closed_group_ids = _closed_equipment_group_ids(list(groups_by_id.values()), version_id)
    zone_ids = {row.energy_zone_id for row in thermal_rows}

    for zone_id in zone_ids:
        equipment_rows = equipment_series(
            runtime_rows,
            groups,
            source_technologies,
            powers,
            [end_year],
            base_year,
            zone_id,
            total_years={end_year: total_source_year},
        )
        zone_thermal_rows = [row for row in thermal_rows if row.energy_zone_id == zone_id]
        for row in zone_thermal_rows:
            matches = []
            group_id = getattr(row, "equipment_group_type_id", None)
            group = groups_by_id.get(group_id)
            family = _lcoe_equipment_group_family(group.name) if group is not None else None
            is_closed = group_id in closed_group_ids
            for item in equipment_rows:
                technology_id, fuel, item_group_id = item["key"]
                fuel_category = {"газ": "gas", "уголь": "coal"}.get(
                    _normalized_technology_name(fuel), fuel,
                )
                if technology_id not in source_thermal_type_ids or fuel_category != row.fuel_category:
                    continue
                if isinstance(item_group_id, str) and item_group_id.startswith("lcoe:"):
                    _, item_family, availability = item_group_id.split(":", 2)
                    if family == item_family and (availability == "closed") == is_closed:
                        matches.append(item)
                elif group_id is None:
                    if item_group_id is None:
                        matches.append(item)
                elif item_group_id == group_id:
                    matches.append(item)
                elif isinstance(item_group_id, int):
                    item_group = groups_by_id.get(item_group_id)
                    if (
                        item_group is not None and group is not None
                        and thermal_equipment_group_label(item_group.name)
                        == thermal_equipment_group_label(group.name)
                    ):
                        matches.append(item)
            if matches:
                remaining = sum(
                    (item["series"]["remaining"][0] for item in matches), Decimal("0")
                )
                source_identity = tuple(sorted(
                    (type(item["key"][2]).__name__, str(item["key"][2]))
                    for item in matches
                ))
                if remaining > 0:
                    minimum_power = remaining
                elif remaining < 0:
                    minimum_power = _technology_minimum_power(
                        SimpleNamespace(name=type_names.get(row.technology_type_id, "ТЭС")),
                        getattr(row, "name", ""),
                        row.fuel_category,
                    )
                else:
                    minimum_power = None
                values_by_row_id[row.id] = (minimum_power, source_identity)

    return values_by_row_id


def _collapse_thermal_equipment_rows(rows, equipment_groups_by_id):
    from app.generation.services.lcoe_calculation_parameters import (
        _LCOE_EQUIPMENT_GROUP_DISPLAY_LABELS,
        _lcoe_equipment_group_family,
    )

    result = []
    grouped_rows = {}
    for row in rows:
        if _normalized_technology_name(row.get("technology_type_name")) != "тэс":
            result.append(row)
            continue

        equipment_group = equipment_groups_by_id.get(row.get("equipment_group_type_id"))
        family = _lcoe_equipment_group_family(
            equipment_group.name if equipment_group else None
        )
        fuel_category = row.get("fuel_category")
        availability = _thermal_group_availability_key(equipment_group) if equipment_group else None
        if family is None or fuel_category not in {"gas", "coal", "other"} or availability is None:
            result.append(row)
            continue

        group_key = (
            row["energy_zone_id"],
            family,
            fuel_category,
            availability,
            row.get("planned_station_id"),
        )
        aggregate = grouped_rows.get(group_key)
        if aggregate is None:
            aggregate = {**row, "_family": family, "_members": []}
            grouped_rows[group_key] = aggregate
            result.append(aggregate)
        aggregate["_members"].append((row, equipment_group))

    for row in result:
        members = row.pop("_members", None)
        family = row.pop("_family", None)
        if not members or len(members) < 2:
            continue

        row["member_ids"] = [member["id"] for member, _group in members]
        group_names = list(dict.fromkeys(group.name.strip() for _member, group in members if group.name))
        row["group_names"] = group_names
        display_label = (
            _LCOE_EQUIPMENT_GROUP_DISPLAY_LABELS.get(family)
            or EQUIPMENT_GROUP_DISPLAY_LABELS.get(family)
        )
        if display_label:
            fuel_label = {"gas": "газ", "coal": "уголь"}.get(row["fuel_category"])
            row["name"] = f"{display_label} ({fuel_label})" if fuel_label else display_label
        row["aggregates"] = list({
            aggregate.get("machine_id"): aggregate
            for member, _group in members
            for aggregate in member.get("aggregates", [])
        }.values())
        unit_powers = []
        for aggregate in row["aggregates"]:
            power = aggregate.get("power")
            if power is not None:
                power = Decimal(str(power))
                if power > 0:
                    unit_powers.append(power)
        if unit_powers:
            average_unit_power = sum(unit_powers, Decimal(0)) / len(unit_powers)
            row["numeric_values"]["unit_power"] = format_decimal_for_display(
                average_unit_power,
                digits=_technology_value_display_digits("unit_power", {}),
            ).replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
            row["audit_numeric_values"]["unit_power"] = format(
                average_unit_power.normalize(), "f",
            )
        for field in ("quantity_min", "quantity_mod", "quantity_max"):
            values = [
                Decimal(member["audit_numeric_values"][field])
                for member, _group in members
                if member.get("audit_numeric_values", {}).get(field) not in (None, "")
            ]
            if values:
                total = sum(values, Decimal(0))
                row["numeric_values"][field] = format_decimal_for_display(
                    total, digits=_technology_value_display_digits(field, {})
                ).replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
                row["audit_numeric_values"][field] = format(total.normalize(), "f")
        if any(member.get("minimum_power_from_equipment") for member, _group in members):
            values_by_source = {}
            for member, _group in members:
                audit_value = member.get("audit_numeric_values", {}).get("minimum_power")
                if not member.get("minimum_power_from_equipment") or audit_value in (None, ""):
                    continue
                source_identity = member.get("minimum_power_source_identity") or (member["id"],)
                values_by_source.setdefault(source_identity, Decimal(audit_value))
            total = sum(values_by_source.values(), Decimal(0))
            row["minimum_power_from_equipment"] = True
            if total:
                row["numeric_values"]["minimum_power"] = format_decimal_for_display(
                    total, digits=1,
                ).replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
                row["audit_numeric_values"]["minimum_power"] = format(total.normalize(), "f")
            else:
                row["numeric_values"]["minimum_power"] = ""
                row["audit_numeric_values"]["minimum_power"] = ""

    for row in result:
        row.pop("technology_type_name", None)
    return result


def _technology_context_rows(calculation, version_id, energy_zones, quantity_year=None):
    energy_zones_by_id = {zone.id: zone for zone in energy_zones}
    equipment_group_ids = {
        row.equipment_group_type_id
        for row in calculation.technologies
        if getattr(row, "equipment_group_type_id", None) is not None
    }
    equipment_group_orders = {}
    equipment_group_availability_orders = {}
    equipment_groups_by_id = {}
    closed_equipment_group_ids = set()
    if equipment_group_ids:
        equipment_groups = filter_by_explicit_db_version(
            EquipmentGroupType.query, EquipmentGroupType, version_id
        ).filter(EquipmentGroupType.id.in_(equipment_group_ids)).all()
        equipment_groups_by_id = {group.id: group for group in equipment_groups}
        equipment_group_orders = {
            group.id: group.display_order for group in equipment_groups
        }
        equipment_group_availability_orders = {
            group.id: _technology_availability_sort_key(group)
            for group in equipment_groups
        }
        closed_equipment_group_ids = _closed_equipment_group_ids(
            equipment_groups, version_id
        )

    technologies = sorted(
        (
            row for row in calculation.technologies
            if row.energy_zone_id in energy_zones_by_id
        ),
        key=lambda row: (
            *_energy_zone_sort_key(energy_zones_by_id[row.energy_zone_id].number),
            " – группа оборудования не определена" in (row.name or ""),
            getattr(row, "technology_number", None) is None,
            getattr(row, "technology_number", None) or 0,
            getattr(row, "planned_station_id", None) is not None,
            _technology_name_sort_key(row),
            _normalized_technology_name(row.name),
            row.source_row,
            row.id or 0,
        ),
    )
    for zone_id in energy_zones_by_id:
        equipment_group_positions = [
            index for index, row in enumerate(technologies)
            if row.energy_zone_id == zone_id
            and getattr(row, "equipment_group_type_id", None) in equipment_group_orders
        ]
        ordered_group_rows = sorted(
            (technologies[index] for index in equipment_group_positions),
            key=lambda row: (
                equipment_group_availability_orders.get(row.equipment_group_type_id, 2),
                equipment_group_orders[row.equipment_group_type_id] is None,
                equipment_group_orders[row.equipment_group_type_id] or 0,
                getattr(row, "fuel_category", None) != "gas",
                getattr(row, "fuel_category", None) != "coal",
                row.equipment_group_type_id,
            ),
        )
        for index, row in zip(equipment_group_positions, ordered_group_rows):
            technologies[index] = row

    rows = []
    fallback_suffix = " (без группы оборудования)"
    type_names = _technology_type_names(version_id, technologies)
    territory_minimum_power_by_row = _thermal_minimum_power_from_territory(
        version_id, technologies, type_names,
    )
    lcoe_parameters = _lcoe_parameters_for_fuel_cost() if technologies else {}
    aes_rows = [
        row for row in technologies
        if _normalized_technology_name(_lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )) == "аэс"
    ]
    aes_group_names_by_zone = _aes_equipment_group_names_by_zone(
        version_id, aes_rows, type_names,
    ) if aes_rows else {}
    aggregate_details_available = version_id is not None and quantity_year is not None
    aggregate_details_by_row = _technology_aggregate_details(
        technologies, version_id, quantity_year, type_names,
    )
    aggregate_equipment_group_ids = {
        detail.get("equipment_group_type_id")
        for details in aggregate_details_by_row.values()
        for detail in details
        if detail.get("equipment_group_type_id") is not None
    }
    missing_equipment_group_ids = aggregate_equipment_group_ids - equipment_groups_by_id.keys()
    if missing_equipment_group_ids:
        aggregate_equipment_groups = filter_by_explicit_db_version(
            EquipmentGroupType.query, EquipmentGroupType, version_id,
        ).filter(EquipmentGroupType.id.in_(missing_equipment_group_ids)).all()
        equipment_groups_by_id.update({group.id: group for group in aggregate_equipment_groups})
        closed_equipment_group_ids.update(_closed_equipment_group_ids(
            aggregate_equipment_groups, version_id,
        ))
    average_unit_power_by_row = _average_thermal_unit_power_by_row(
        technologies, type_names, aggregate_details_by_row,
    )
    fuel_costs_by_row = _automatic_fuel_cost_values(
        technologies,
        version_id,
        type_names,
        average_unit_power_by_row,
        closed_equipment_group_ids=closed_equipment_group_ids,
        aggregate_details_by_row=aggregate_details_by_row,
    )
    prospective_aes_values_by_station = _prospective_aes_values_by_station(
        version_id, technologies, type_names,
    )
    prospective_hydro_values_by_station = _prospective_hydro_values_by_station(
        version_id, technologies, type_names,
    )
    needs_renewable_station_types = any(
        _normalized_technology_name(_technology_type_name_for_row(
            row, type_names, equipment_groups_by_id,
        )) in {"вэс", "сэс", "виэ"}
        or _normalized_technology_name(row.name).startswith(("вэс", "сэс", "виэ"))
        for row in technologies
    )
    renewable_station_types_by_zone = (
        _renewable_station_types_by_zone(version_id) if needs_renewable_station_types else {}
    )
    manual_fields = {
        "capital_cost_manual",
        "capital_cost_from_tep",
        "capital_cost_from_prospective_place",
        "modernization_cost_manual",
        "fixed_cost_manual",
        "fuel_cost_winter_manual",
        "fuel_cost_summer_manual",
        "co2_per_fuel_manual",
        "co2_per_energy_manual",
        *(f"{field}_manual" for field in CAPACITY_FACTOR_FIELDS),
    }
    for row in technologies:
        if _is_excluded_technology(row.name):
            continue
        technology_type_name = _lcoe_technology_type_name(
            row, _technology_type_name_for_row(row, type_names, equipment_groups_by_id)
        )
        if (
            not technology_type_name
            and row.name == "Прочие"
            and getattr(row, "fuel_category", None) == "other"
        ):
            technology_type_name = "ТЭС"
        if (
            _normalized_technology_name(row.name) == "прочие"
            and getattr(row, "fuel_category", None) == "other"
            and _normalized_technology_name(technology_type_name) == "тэс"
        ):
            continue
        aggregates = aggregate_details_by_row.get(row.id, [])
        if aggregate_details_available and not aggregates:
            continue
        hydro_row = (
            _normalized_technology_name(technology_type_name) == "гэс"
            or _normalized_technology_name(row.name).startswith("гэс")
        )
        if aggregate_details_available and hydro_row:
            aggregate_power = sum(
                (Decimal(str(aggregate.get("power") or 0)) for aggregate in aggregates),
                Decimal(0),
            )
            if aggregate_power < Decimal(100):
                continue
        name = row.name
        is_fallback = getattr(row, "equipment_group_type_id", None) is None
        has_fallback_suffix = name.casefold().endswith(fallback_suffix.casefold())
        if is_fallback and has_fallback_suffix:
            name = name[:-len(fallback_suffix)]
        numeric_values = dict(row.numeric_values or {})
        minimum_power_from_equipment = row.id in territory_minimum_power_by_row
        minimum_power_source_identity = None
        if minimum_power_from_equipment:
            minimum_power, minimum_power_source_identity = territory_minimum_power_by_row[row.id]
            numeric_values["minimum_power"] = minimum_power
        stored_minimum_power = numeric_values.get("minimum_power")
        if stored_minimum_power is not None and Decimal(str(stored_minimum_power)) < 0:
            numeric_values["minimum_power"] = Decimal("0")
        row_machine_details = aggregate_details_by_row.get(row.id, ())
        row_is_closed = _technology_row_is_closed(
            row, technology_type_name, closed_equipment_group_ids, row_machine_details,
        )
        zero_cost_technology = _technology_row_has_zero_capital_and_modernization_cost(
            row, technology_type_name, closed_equipment_group_ids, row_machine_details,
        )
        zero_automatic_capital_cost = (
            zero_cost_technology and not numeric_values.get("capital_cost_manual")
        )
        if zero_automatic_capital_cost:
            numeric_values["capital_cost"] = Decimal("0")
        hydro_values = prospective_hydro_values_by_station.get(
            getattr(row, "planned_station_id", None), {}
        )
        if (
            hydro_values.get("capital_cost") is not None
            and not numeric_values.get("capital_cost_manual")
            and not zero_cost_technology
        ):
            numeric_values["capital_cost"] = hydro_values["capital_cost"]
        if numeric_values.get("modernization_cost_manual"):
            modernization_cost = numeric_values.get("modernization_cost")
        elif zero_cost_technology:
            modernization_cost = Decimal("0")
        else:
            modernization_cost = _lcoe_modernization_cost_for_technology(
                row,
                lcoe_parameters,
                average_unit_power_by_row.get(row.id),
                technology_type_name,
            )
        if modernization_cost is None:
            numeric_values.pop("modernization_cost", None)
        else:
            numeric_values["modernization_cost"] = modernization_cost
        capacity_factor = _technology_capacity_factor(
            row, _technology_type_name_for_row(row, type_names, equipment_groups_by_id),
            renewable_station_types_by_zone,
        )
        if capacity_factor is not None:
            for field in CAPACITY_FACTOR_FIELDS:
                if not numeric_values.get(f"{field}_manual"):
                    numeric_values[field] = capacity_factor
        automatic_costs = fuel_costs_by_row.get(id(row), {})
        for field in ("fuel_cost_winter", "fuel_cost_summer"):
            if numeric_values.get(f"{field}_manual"):
                continue
            fuel_cost = automatic_costs.get(field)
            if fuel_cost is None:
                numeric_values.pop(field, None)
            else:
                numeric_values[field] = fuel_cost
        if "fixed_cost" in automatic_costs and not numeric_values.get("fixed_cost_manual"):
            fixed_cost = automatic_costs["fixed_cost"]
            if fixed_cost is None:
                numeric_values.pop("fixed_cost", None)
            else:
                numeric_values["fixed_cost"] = fixed_cost
        prospective_values = prospective_aes_values_by_station.get(row.planned_station_id, {})
        for field in (
            "fuel_cost_winter",
            "fuel_cost_summer",
            "fixed_cost",
        ):
            if field in prospective_values and not numeric_values.get(f"{field}_manual"):
                numeric_values[field] = prospective_values[field]
        if "fixed_cost" in hydro_values and not numeric_values.get("fixed_cost_manual"):
            numeric_values["fixed_cost"] = hydro_values["fixed_cost"]
        planned_technology_type = _normalized_technology_name(technology_type_name)
        if (
            getattr(row, "planned_station_id", None) is not None
            and (
                planned_technology_type in {"аэс", "гэс"}
                or _is_gaes_technology(planned_technology_type)
            )
            and not numeric_values.get("fixed_cost_manual")
        ):
            fixed_cost_from_tep = prospective_values.get("fixed_cost")
            if fixed_cost_from_tep is None:
                fixed_cost_from_tep = hydro_values.get("fixed_cost")
            numeric_values["fixed_cost"] = (
                Decimal("0") if fixed_cost_from_tep is None else fixed_cost_from_tep
            )
        is_planned_aes = (
            getattr(row, "planned_station_id", None) is not None
            and _normalized_technology_name(technology_type_name) == "аэс"
        )
        aes_group_names = set(aes_group_names_by_zone.get(row.energy_zone_id, ()))
        equipment_group_id = getattr(row, "equipment_group_type_id", None)
        if not is_planned_aes and _normalized_technology_name(technology_type_name) == "аэс":
            equipment_group = db.session.get(EquipmentGroupType, equipment_group_id) \
                if equipment_group_id is not None else None
            if equipment_group is not None and equipment_group.name:
                aes_group_names.add(equipment_group.name)
        outage_values = (
            {"outage_probability_winter": None, "outage_probability_summer": None}
            if is_planned_aes
            else _technology_outage_probabilities(
                row,
                technology_type_name,
                lcoe_parameters,
                aes_group_names=aes_group_names,
                average_unit_power=average_unit_power_by_row.get(row.id),
            )
        )
        for field, value in outage_values.items():
            if value is None:
                numeric_values.pop(field, None)
            else:
                numeric_values[field] = value
        co2_per_fuel, co2_per_energy = _lcoe_thermal_co2_values(
            row,
            technology_type_name,
            lcoe_parameters,
            average_unit_power=average_unit_power_by_row.get(row.id),
        )
        if not numeric_values.get("co2_per_fuel_manual"):
            numeric_values["co2_per_fuel"] = co2_per_fuel
        if not numeric_values.get("co2_per_energy_manual"):
            if co2_per_energy is None:
                numeric_values.pop("co2_per_energy", None)
            else:
                numeric_values["co2_per_energy"] = co2_per_energy
        if (
            getattr(row, "planned_station_id", None) is not None
            and _normalized_technology_name(technology_type_name) == "аэс"
        ):
            for field in ("outage_probability_winter", "outage_probability_summer"):
                card_value = prospective_values.get(field)
                if card_value is None:
                    numeric_values.pop(field, None)
                else:
                    numeric_values[field] = card_value
        context_row = {
            "id": row.id,
            "minimum_power_from_equipment": minimum_power_from_equipment,
            "minimum_power_source_identity": minimum_power_source_identity,
            "energy_zone_id": row.energy_zone_id,
            "zone_number": energy_zones_by_id[row.energy_zone_id].number,
            "zone_name": energy_zones_by_id[row.energy_zone_id].name,
            "name": name,
            "technology_type_name": technology_type_name,
            "fuel_category": getattr(row, "fuel_category", None),
            "equipment_group_type_id": getattr(row, "equipment_group_type_id", None),
            "is_closed": row_is_closed,
            "planned_station_id": getattr(row, "planned_station_id", None),
            "technology_number": row.technology_number,
            "numeric_values": {
                field: (format_decimal_for_display(
                    value, digits=0 if (
                        field == "capital_cost" and zero_automatic_capital_cost
                        or value == 0 and field in {
                            "transmission_cost",
                            "modernization_cost",
                            "fuel_cost_winter",
                            "fuel_cost_summer",
                            "fixed_cost",
                        }
                        or value == 1 and field in CAPACITY_FACTOR_FIELDS
                    ) else (
                        1 if field == "minimum_power" and minimum_power_from_equipment
                        else _technology_value_display_digits(field, numeric_values)
                    )
                ).replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", "."))
                if value is not None else ""
                for field, value in numeric_values.items()
                if field not in manual_fields
            },
            "audit_numeric_values": {
                field: format(Decimal(str(value)).normalize(), "f") if value is not None else ""
                for field, value in numeric_values.items()
                if field not in manual_fields
            },
        }
        if aggregate_details_available:
            context_row["aggregates"] = aggregates
            context_row["aggregate_year"] = quantity_year
        rows.append(context_row)
    return _collapse_thermal_equipment_rows(rows, equipment_groups_by_id)


def get_latest_calculation(version_id):
    return _calculation_query(version_id).order_by(
        RationalStructureCalculation.id.desc()
    ).first()


def ensure_calculation(version_id):
    calculation = get_latest_calculation(version_id)
    if calculation is not None:
        return calculation

    calculation = RationalStructureCalculation(
        number=1,
        calculation_date=date.today(),
        database_version_id=version_id,
    )
    db.session.add(calculation)
    db.session.flush()
    defaults = {definition["key"]: Decimal(definition["default"]) for definition in PARAMETERS}
    _store_values(calculation, defaults, None)
    _store_functionals(calculation, FUNCTIONAL_ROWS, None)
    _store_zones(calculation, _default_zone_rows(version_id), None)
    db.session.flush()
    queue_rational_change(
        "Система", "Создан начальный расчет рациональной структуры",
        before={}, after={"Параметры оптимизации": defaults, **_calculation_table_state(calculation)},
        version_id=version_id, entity_id=calculation.id, context=f"Расчет №{calculation.number}",
    )
    db.session.commit()
    return calculation


def build_calculation_parameters_context(version_id, selected_id=None, *, refresh_automatic_values=True):
    latest = ensure_calculation(version_id)
    calculations = _calculation_query(version_id).order_by(RationalStructureCalculation.id.desc()).all()
    calculation = latest
    if selected_id is not None:
        calculation = _calculation_query(version_id).filter_by(id=selected_id).first() or latest

    _ensure_editable_tables(
        calculation,
        version_id,
        refresh_automatic_values=refresh_automatic_values,
    )
    energy_zones = _energy_zones(version_id)
    database_version = db.session.get(DatabaseVersion, version_id) if version_id is not None else None
    technology_quantity_year = _technology_quantity_year(version_id)
    values = _parameter_values(calculation)
    coefficient_values = _technology_cost_factor_values(calculation)
    rows = [dict(definition, value=values[definition["key"]]) for definition in PARAMETERS]
    return {
        "calculation": calculation,
        "calculations": calculations,
        "database_version": database_version,
        "rows": rows,
        "coefficient_rows": [
            dict(definition, value=coefficient_values[definition["key"]])
            for definition in TECHNOLOGY_COST_FACTORS
        ],
        "coefficient_values": coefficient_values,
        "functional_rows": _functional_context_rows(calculation),
        "zone_rows": _zone_context_rows(calculation),
        "energy_zones": energy_zones,
        "transfer_rows": _transfer_context_rows(calculation),
        "technology_rows": _technology_context_rows(
            calculation, version_id, energy_zones, technology_quantity_year,
        ),
        "technology_columns": _technology_columns_for_year(technology_quantity_year),
        "technology_quantity_year": technology_quantity_year or "не определен",
        "version_id": version_id,
        "values": values,
    }


def _parse_parameter_value(definition, raw):
    raw = str("" if raw is None else raw).strip().replace(",", ".")
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"Укажите числовое значение параметра «{definition['label']}».") from None
    if not value.is_finite():
        raise ValueError(f"Параметр «{definition['label']}» должен быть конечным числом.")
    if definition.get("integer") and value != value.to_integral_value():
        raise ValueError(f"Параметр «{definition['label']}» должен быть целым числом.")
    if (definition.get("integer") or definition.get("nonnegative")) and value < 0:
        raise ValueError(f"Параметр «{definition['label']}» не может быть отрицательным.")
    return value


def parse_parameter_values(form):
    return {
        definition["key"]: _parse_parameter_value(
            definition, form.get(f"parameter_{definition['key']}")
        )
        for definition in PARAMETERS
    }


def save_calculation_parameter(version_id, calculation_id, parameter_key, raw_value, username):
    calculation = _calculation_query(version_id).filter_by(id=calculation_id).first()
    if calculation is None:
        raise ValueError("Расчет не найден для текущей версии базы данных.")
    definition = next(
        (item for item in (*PARAMETERS, *TECHNOLOGY_COST_FACTORS) if item["key"] == parameter_key),
        None,
    )
    if definition is None:
        raise ValueError("Неизвестный параметр расчета.")

    if definition in TECHNOLOGY_COST_FACTORS:
        definition = {**definition, "nonnegative": True}
    value = _parse_parameter_value(definition, raw_value)
    existing = next((item for item in calculation.parameters if item.parameter_key == parameter_key), None)
    if existing is None:
        existing = RationalStructureCalculationParameter(
            calculation_id=calculation.id,
            parameter_key=parameter_key,
            value=value,
            created_by=username,
        )
        db.session.add(existing)
    else:
        existing.value = value
        existing.modified_by = username
    db.session.commit()
    db.session.refresh(existing)
    return format(existing.value.normalize(), "f")


def _parse_table_decimal(raw_value, label, *, nonnegative=False):
    raw = str("" if raw_value is None else raw_value).strip().replace(",", ".")
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"Поле «{label}» должно содержать число.") from None
    if not value.is_finite():
        raise ValueError(f"Поле «{label}» должно содержать конечное число.")
    if nonnegative and value < 0:
        raise ValueError(f"Поле «{label}» не может быть отрицательным.")
    return value


def _calculation_technology_row_is_planned(row):
    station_id = getattr(row, "planned_station_id", None)
    if station_id is None:
        return (row.name or "").endswith(" (планируемые)")
    if _normalized_technology_name(row.name) == "бн-800":
        # Строка БН-800 может относиться к действующему или планируемому агрегату.
        quantity_min = (row.numeric_values or {}).get("quantity_min")
        try:
            return Decimal(str(quantity_min)) == 0
        except (InvalidOperation, TypeError, ValueError):
            return False
    return True


def _automatic_technology_selection(row):
    row_group = getattr(row, "equipment_group_type_id", None)
    if row_group is None:
        row_group = (
            row.name
            if row.fuel_category in {"gas", "coal"} or getattr(row, "planned_station_id", None) is not None
            else row.equipment_group_type_id
        )
    return (
        row.energy_zone_id,
        row.technology_type_id,
        row_group,
        row.fuel_category,
        _calculation_technology_row_is_planned(row),
    )


def _automatic_technology_values(version_id):
    source = SimpleNamespace(technology_population_version=0, technologies=[])
    _ensure_technology_rows(
        source, version_id, _energy_zones(version_id), rebuild=True
    )
    return {
        _automatic_technology_selection(row): {
            "numeric_values": row.numeric_values or {},
            "technology_number": row.technology_number,
        }
        for row in source.technologies
    }


def _lcoe_thermal_fuel_category(row):
    category = getattr(row, "fuel_category", None)
    if category in {"gas", "coal"}:
        return category
    return "coal" if "уголь" in _normalized_technology_name(row.name) else "gas"


def _technology_modernization_cost(_technology_type_name, capital_cost):
    if capital_cost in (None, ""):
        return None
    try:
        value = Decimal(str(capital_cost).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return value * Decimal("0.6") if value.is_finite() else None


def _technology_capacity_factor(row, technology_type_name, station_types_by_zone):
    resolved_type_name = _lcoe_technology_type_name(row, technology_type_name)
    type_name = _normalized_technology_name(resolved_type_name)
    row_name = _normalized_technology_name(row.name)
    station_types = station_types_by_zone.get(row.energy_zone_id, set())
    combined_factor = (Decimal("0.28") + Decimal("0.17")) / Decimal("2")

    is_thermal = type_name == "тэс" or type_name.startswith("тэс ") or (
        not type_name and row_name.startswith("тэс")
    )
    if type_name == "аэс" or (not type_name and row_name == "аэс") or is_thermal:
        return Decimal("1")
    if type_name == "вэс" or row_name.startswith("вэс"):
        return combined_factor if {"вэс", "сэс"}.issubset(station_types) else Decimal("0.28")
    if type_name == "сэс" or row_name.startswith("сэс"):
        return combined_factor if {"вэс", "сэс"}.issubset(station_types) else Decimal("0.17")
    if type_name == "виэ" or row_name == "виэ":
        if station_types == {"вэс"}:
            return Decimal("0.28")
        if station_types == {"сэс"}:
            return Decimal("0.17")
        return combined_factor
    return None


def _lcoe_technology_type_name(row, technology_type_name):
    if _normalized_technology_name(technology_type_name):
        return technology_type_name
    if getattr(row, "equipment_group_type_id", None) is not None:
        return "ТЭС"

    row_name = _normalized_technology_name(row.name)
    if row_name == "аэс" or "ввэр-1200" in row_name or "ввэр-600" in row_name:
        return "АЭС"
    if row_name == "тэс" or row_name.startswith("тэс "):
        return "ТЭС"
    has_thermal_subtype = any(name in row_name for name in ("псу", "пгу", "гту", "гпа"))
    has_thermal_station = any(name in row_name for name in ("кэс", "тэц"))
    return "ТЭС" if row_name.startswith("тэц") or _thermal_plant_kind(row_name) or (
        has_thermal_subtype and has_thermal_station
    ) else ""


def _thermal_equipment_group_name(row):
    equipment_group_id = getattr(row, "equipment_group_type_id", None)
    if equipment_group_id is not None:
        group = db.session.get(EquipmentGroupType, equipment_group_id)
        if group is not None and group.name:
            return group.name.strip()

    name = (getattr(row, "name", None) or "").strip()
    return re.sub(r"^(?:агр\.|бл\.)\s*", "", name, flags=re.IGNORECASE)


def _thermal_row_needs_average_unit_power(row):
    value = (getattr(row, "numeric_values", None) or {}).get("unit_power")
    if value in (None, ""):
        return True
    equipment_group_id = getattr(row, "equipment_group_type_id", None)
    if equipment_group_id is None:
        return False
    try:
        is_one_mw_placeholder = Decimal(str(value).strip().replace(",", ".")) == Decimal("1")
    except (InvalidOperation, ValueError):
        return False
    if not is_one_mw_placeholder:
        return False
    group = db.session.get(EquipmentGroupType, equipment_group_id)
    return _normalized_technology_name(
        getattr(group, "technology_block_type", None)
    ) == "неблочная"


def _average_thermal_unit_power_by_row(
    technologies, technology_type_names, aggregate_details_by_row,
):
    average_power_by_row = {}
    for row in technologies:
        technology_type_name = _lcoe_technology_type_name(
            row,
            technology_type_names.get(getattr(row, "technology_type_id", None), ""),
        )
        if (
            _normalized_technology_name(technology_type_name) != "тэс"
            or not _thermal_row_needs_average_unit_power(row)
        ):
            continue
        powers = [
            Decimal(str(detail["power"]))
            for detail in aggregate_details_by_row.get(row.id, ())
            if detail.get("power") is not None
        ]
        if powers:
            average_power_by_row[row.id] = sum(powers, Decimal("0")) / len(powers)
    return average_power_by_row


def _thermal_power_is_at_least(row, threshold, average_unit_power=None):
    value = average_unit_power
    if value is None and not _thermal_row_needs_average_unit_power(row):
        value = (getattr(row, "numeric_values", None) or {}).get("unit_power")
    if value not in (None, ""):
        try:
            power = Decimal(str(value).strip().replace(",", "."))
        except (InvalidOperation, ValueError):
            return None
        if not power.is_finite():
            return None
        return power >= Decimal(threshold)

    # Legacy rows may not yet have average unit power; preserve their former
    # block-type mapping until a source average becomes available.
    equipment_group_id = getattr(row, "equipment_group_type_id", None)
    group = db.session.get(EquipmentGroupType, equipment_group_id) if equipment_group_id is not None else None
    block_type = _normalized_technology_name(
        getattr(group, "technology_block_type", None)
    )
    name = _normalized_technology_name(getattr(row, "name", None))
    if block_type == "блочная" or name.startswith("бл. ") or (
        "блочная" in name and "неблочная" not in name
    ):
        return True
    if block_type == "неблочная" or name.startswith("агр. ") or "неблочная" in name:
        return False
    return None


def _lcoe_source_columns(parameters):
    return parameters.get("source_columns", parameters["columns"])


def _lcoe_thermal_column(row, parameters, average_unit_power=None):
    group_name = _normalized_technology_name(_thermal_equipment_group_name(row))
    row_name = _normalized_technology_name(getattr(row, "name", None))
    fuel = _lcoe_thermal_fuel_category(row)
    searchable_name = f"{group_name} {row_name}"
    plant_kind_label = _thermal_plant_kind(group_name)
    plant_kind = plant_kind_label.casefold() if plant_kind_label else None

    if group_name.startswith("пгу"):
        at_least_threshold = _thermal_power_is_at_least(row, "150", average_unit_power)
        if plant_kind is None or at_least_threshold is None:
            return None
        expected_label = f"ПГУ-{'К' if plant_kind == 'кэс' else 'Т'}{'>' if at_least_threshold else '<'}150"
    elif group_name.startswith(("гту", "гпа")):
        if plant_kind is None:
            return None
        expected_label = f"ГТУ-{'К' if plant_kind == 'кэс' else 'Т'}"
    elif group_name.startswith("тэц"):
        at_least_threshold = _thermal_power_is_at_least(row, "170", average_unit_power)
        if at_least_threshold is None:
            return None
        expected_label = f"ТЭЦ_{'газ' if fuel == 'gas' else 'уг'}{'>' if at_least_threshold else '<'}170"
    elif group_name.startswith("псу"):
        at_least_threshold = _thermal_power_is_at_least(row, "170", average_unit_power)
        if plant_kind is None or at_least_threshold is None:
            return None
        expected_label = (
            f"{'КЭС' if plant_kind == 'кэс' else 'ТЭЦ'}_"
            f"{'газ' if fuel == 'gas' else 'уг'}{'>' if at_least_threshold else '<'}170"
        )
    else:
        # Older technology labels may be prefixed by a unit marker rather than
        # the group name itself, so retain the established subtype recognition.
        subtype = next((name for name in ("пгу", "гту", "гпа", "псу") if name in searchable_name), None)
        if plant_kind is None:
            return None
        if subtype in {"гту", "гпа"}:
            expected_label = f"ГТУ-{'К' if plant_kind == 'кэс' else 'Т'}"
        elif subtype == "пгу":
            at_least_threshold = _thermal_power_is_at_least(row, "150", average_unit_power)
            if at_least_threshold is None:
                return None
            expected_label = f"ПГУ-{'К' if plant_kind == 'кэс' else 'Т'}{'>' if at_least_threshold else '<'}150"
        else:
            at_least_threshold = _thermal_power_is_at_least(row, "170", average_unit_power)
            if at_least_threshold is None:
                return None
            expected_label = (
                f"{'КЭС' if plant_kind == 'кэс' else 'ТЭЦ'}_"
                f"{'газ' if fuel == 'gas' else 'уг'}{'>' if at_least_threshold else '<'}170"
            )

    aliases = {expected_label.casefold()}
    if expected_label.startswith(("ТЭЦ_", "КЭС_")):
        aliases.add(expected_label.replace("_уг", "_уголь").casefold())
    return next(
        (
            column for column in _lcoe_source_columns(parameters)
            if column["label"].casefold() in aliases
        ),
        None,
    )


def _lcoe_aes_column(row, parameters, aes_group_names=(), *, group_class_override=None):
    row_name = _normalized_technology_name(row.name)
    equipment_name = next(
        (name for name in (row_name,) if "ввэр-1200" in name or "ввэр-600" in name),
        None,
    )
    if group_class_override is not None:
        group_class = group_class_override
    elif equipment_name is None:
        group_classes = {
            "1200" if "ввэр-1200" in _normalized_technology_name(name)
            else "600" for name in aes_group_names
            if "ввэр-1200" in _normalized_technology_name(name)
            or "ввэр-600" in _normalized_technology_name(name)
        }
        if len(group_classes) != 1:
            return None
        group_class = next(iter(group_classes))
    else:
        group_class = "1200" if "ввэр-1200" in equipment_name else "600"
    expected_label = f"АЭС {group_class}"
    return next(
        (
            column for column in _lcoe_source_columns(parameters)
            if column["label"].casefold() == expected_label.casefold()
        ),
        None,
    )


def _is_ges_over_100_mw(row, technology_type_name, aggregate_unit_power=None):
    if _normalized_technology_name(technology_type_name) != "гэс":
        return False

    row_name = _normalized_technology_name(getattr(row, "name", None))
    if "более 100" in row_name or re.search(r">\s*100", row_name):
        return True

    unit_power = aggregate_unit_power
    if unit_power in (None, ""):
        unit_power = (getattr(row, "numeric_values", None) or {}).get("unit_power")
    if unit_power in (None, ""):
        return False
    try:
        power = Decimal(str(unit_power).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return False
    return power.is_finite() and power > Decimal("100")


def _prospective_place_specific_capital_investment(
    source_model, table_name, place_id, station_id_field, capacity_field,
):
    from sqlalchemy import inspect

    from app.common.services.get_services.years.years_get_services import (
        get_ges_tep_current_price_year_number,
    )
    from app.generation.prospective_places.services.tep_capital_cost_current_year_services import (
        fmt_specific_capital_investment_thous_rub_per_kw_derived,
        get_tep_price_coefficient_by_year_map,
    )
    from config import SCHEMA_GENERATION

    table_schema = None if db.engine.dialect.name == "sqlite" else SCHEMA_GENERATION
    if not inspect(db.engine).has_table(table_name, schema=table_schema):
        return None

    source_rows = source_model.query.filter_by(
        **{station_id_field: place_id}
    ).order_by(source_model.id.asc()).all()
    target_year = get_ges_tep_current_price_year_number()
    coefficients = get_tep_price_coefficient_by_year_map()
    for source_row in source_rows:
        display_value = fmt_specific_capital_investment_thous_rub_per_kw_derived(
            source_row,
            installed_capacity_attr=capacity_field,
            target_year=target_year,
            coeff_by_year=coefficients,
        )
        if display_value in (None, "", "–"):
            continue
        try:
            value = Decimal(str(display_value).strip().replace(",", "."))
        except (InvalidOperation, ValueError):
            continue
        if value.is_finite():
            return value
    return None


def _ges_over_100_specific_capital_investment(version_id):
    from app.generation.prospective_places.models import (
        ProspectivePlaceGesTepSource,
        StationProspectivePlaceGES,
    )

    place_query = StationProspectivePlaceGES.query.filter(
        func.lower(func.trim(StationProspectivePlaceGES.site_name)) == "канкунская гэс"
    )
    if version_id is None:
        place = place_query.filter(StationProspectivePlaceGES.database_version_id.is_(None)).first()
    else:
        place = place_query.filter(
            StationProspectivePlaceGES.database_version_id == version_id
        ).first() or place_query.filter(
            StationProspectivePlaceGES.database_version_id.is_(None)
        ).first()
    if place is None:
        return None

    return _prospective_place_specific_capital_investment(
        ProspectivePlaceGesTepSource,
        "gs_gen_ges_tep_source_project_indicators",
        place.id,
        "id_station_prospective_place_ges",
        "installed_capacity_mw",
    )


def _gaes_specific_capital_investment():
    from app.generation.prospective_places.models import ProspectivePlaceGaesTepSource

    return _prospective_place_specific_capital_investment(
        ProspectivePlaceGaesTepSource,
        "gs_gen_gaes_tep_source_project_indicators",
        5,
        "id_station_prospective_place_gaes",
        "installed_capacity_mw_generator_mode",
    )


def _is_gaes_technology(technology_type_name):
    return "гаэс" in _normalized_technology_name(technology_type_name)


_LCOE_SOURCE_ROWS = {
    "aes_fuel_component": 1010,
    "thermal_condensing_fuel": 1011,
    "thermal_cogeneration_fuel": 1012,
    "fixed_cost": 1021,
    "capital_cost": 1023,
    "emergency_outage": 1037,
    "planned_outage": 1038,
}


def _lcoe_capital_cost_column(
    row, technology_type_name, zone_number, parameters, aes_group_names=(), average_unit_power=None,
    ges_over_100_value=None, gaes_value=None,
):
    """Resolve the LCOE capital-cost column for one rational-structure technology."""
    technology_name = _normalized_technology_name(technology_type_name)
    candidates = []

    if technology_name == "тэс":
        column = _lcoe_thermal_column(row, parameters, average_unit_power)
        candidates = [column] if column is not None else []
    elif technology_name == "аэс":
        column = _lcoe_aes_column(row, parameters, aes_group_names)
        candidates = [column] if column is not None else []
    elif technology_name == "гэс":
        if ges_over_100_value is not None:
            return ges_over_100_value
        expected_label = f"ГЭС {str(zone_number).strip()}"
        candidates = [
            column for column in _lcoe_source_columns(parameters)
            if column["label"].casefold() == expected_label.casefold()
        ]
    elif _is_gaes_technology(technology_name):
        return gaes_value
    else:
        station_type = {"сэс": "СЭС", "вэс": "ВЭС"}.get(technology_name)
        if station_type is not None:
            candidates = [
                column for column in _lcoe_source_columns(parameters)
                if column["label"].casefold() == station_type.casefold()
            ]

    if len(candidates) != 1:
        return None
    row_one = _lcoe_row_by_source_row(parameters, _LCOE_SOURCE_ROWS["capital_cost"])
    if row_one is None:
        return None
    source_value, has_source_value = _lcoe_technology_source_value(
        row_one, candidates[0], row, parameters,
    )
    if not has_source_value:
        source_value = row_one["values"].get(candidates[0]["key"])
    if source_value in (None, ""):
        return None
    try:
        value = Decimal(str(source_value).strip().replace(",", "."))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _lcoe_renewable_cost_row(row, label, parameters):
    matching_group_ids = {
        equipment_column.get("group_id")
        for column in parameters.get("columns", ())
        if _normalized_technology_name(column.get("category")) == "виэ"
        for equipment_column in column.get("group_columns", [column])
        if equipment_column.get("group_id") is not None
        and _normalized_technology_name(
            (equipment_column.get("source_column") or {}).get("label")
        ) == _normalized_technology_name(label)
        and equipment_column.get("availability", column.get("availability")) == "open"
    }
    if len(matching_group_ids) != 1:
        return row
    return SimpleNamespace(
        name=label,
        equipment_group_type_id=next(iter(matching_group_ids)),
        energy_zone_id=getattr(row, "energy_zone_id", None),
        numeric_values=getattr(row, "numeric_values", {}),
    )


def _lcoe_renewable_column_cost(row, label, zone_number, parameters):
    cost_row = _lcoe_renewable_cost_row(row, label, parameters)
    return _lcoe_capital_cost_column(cost_row, label, zone_number, parameters)


def _renewable_installed_capacities(aggregate_details):
    capacities = {"вэс": Decimal("0"), "сэс": Decimal("0")}
    for detail in aggregate_details:
        station_type = _normalized_technology_name(detail.get("station_type"))
        if station_type not in capacities or detail.get("power") in (None, ""):
            continue
        try:
            power = Decimal(str(detail["power"]))
        except (InvalidOperation, ValueError):
            continue
        if power.is_finite() and power > 0:
            capacities[station_type] += power
    return capacities


def _weighted_renewable_cost(capacities, cost_for_label):
    total_capacity = sum(capacities.values(), Decimal("0"))
    if total_capacity <= 0:
        return None

    weighted_cost = Decimal("0")
    for station_type, label in (("вэс", "ВЭС"), ("сэс", "СЭС")):
        capacity = capacities[station_type]
        if capacity == 0:
            continue
        cost = cost_for_label(label)
        if cost is None:
            return None
        weighted_cost += capacity * cost
    return weighted_cost / total_capacity


def _lcoe_renewable_capital_cost(row, zone_number, parameters, aggregate_details):
    return _weighted_renewable_cost(
        _renewable_installed_capacities(aggregate_details),
        lambda label: _lcoe_renewable_column_cost(row, label, zone_number, parameters),
    )


def _lcoe_renewable_fixed_cost_column(row, label, parameters):
    cost_row = _lcoe_renewable_cost_row(row, label, parameters)
    return _lcoe_fixed_cost(cost_row, label, parameters)


def _lcoe_renewable_fixed_cost(row, parameters, aggregate_details):
    return _weighted_renewable_cost(
        _renewable_installed_capacities(aggregate_details),
        lambda label: _lcoe_renewable_fixed_cost_column(row, label, parameters),
    )


def _lcoe_technology_source_value(source_row, fallback_column, technology, parameters):
    """Use the raw value edited for this equipment group on the LCOE page."""
    source_values = source_row.get("source_values")
    equipment_group_id = getattr(technology, "equipment_group_type_id", None)
    if source_values is None or equipment_group_id is None:
        return None, False

    selected_range = None
    label = fallback_column.get("label", "")
    if "<150" in label:
        selected_range = "lt150"
    elif ">150" in label:
        selected_range = "gt150"

    matches = []
    for column in parameters["columns"]:
        for equipment_column in column.get("group_columns", [column]):
            if equipment_column.get("group_id") != equipment_group_id:
                continue
            power_range = equipment_column.get("power_range") or ""
            if power_range and selected_range != power_range:
                continue
            column_zone_id = equipment_column.get("energy_zone_id")
            if column_zone_id is not None and column_zone_id != getattr(technology, "energy_zone_id", None):
                continue
            key = str(equipment_column["key"])
            if key in source_values:
                matches.append(source_values[key])

    if len(matches) == 1:
        return matches[0], True
    return None, False


def _lcoe_thermal_fuel_cost(
    row, technology_type_name, season, parameters, territory_fuel_price, average_unit_power=None,
):
    if _normalized_technology_name(technology_type_name) != "тэс":
        return Decimal("0")
    if season not in {"winter", "summer"} or territory_fuel_price is None:
        return None
    column = _lcoe_thermal_column(row, parameters, average_unit_power)
    if column is None:
        return None
    is_thermal_station = "тэц" in _normalized_technology_name(getattr(row, "name", ""))
    source_row_id = (
        _LCOE_SOURCE_ROWS["thermal_cogeneration_fuel"]
        if season == "winter" and is_thermal_station
        else _LCOE_SOURCE_ROWS["thermal_condensing_fuel"]
    )
    source_row = _lcoe_row_by_source_row(parameters, source_row_id)
    consumption, has_equipment_override = (
        _lcoe_technology_source_value(source_row, column, row, parameters)
        if source_row is not None
        else (None, False)
    )
    if has_equipment_override:
        consumption = _parse_lcoe_numeric_value(consumption)
    else:
        consumption = _lcoe_source_value(parameters, source_row, column["key"])
    if consumption is None:
        return None
    return consumption * territory_fuel_price / Decimal("1000000")


def _lcoe_aes_fuel_cost(
    row, technology_type_name, parameters, aes_group_names=(), *, is_closed=False,
):
    if _normalized_technology_name(technology_type_name) != "аэс":
        return Decimal("0")
    if parameters is None:
        return None
    group_class_override = None
    if is_closed:
        unit_power = _parse_lcoe_numeric_value(
            (getattr(row, "numeric_values", None) or {}).get("unit_power")
        )
        group_class_override = (
            "600" if unit_power is not None and unit_power < Decimal("1000") else "1200"
        )
    column = _lcoe_aes_column(
        row,
        parameters,
        aes_group_names,
        group_class_override=group_class_override,
    )
    source_row_id = _LCOE_SOURCE_ROWS["aes_fuel_component"]
    source_row = _lcoe_row_by_source_row(parameters, source_row_id)
    if column is None or source_row is None:
        return None
    if is_closed:
        return _lcoe_displayed_source_value(parameters, source_row, column)
    return _lcoe_source_value(parameters, source_row, column["key"])


def _lcoe_aes_fixed_cost(row, technology_type_name, parameters, aes_group_names=()):
    if _normalized_technology_name(technology_type_name) != "аэс" or parameters is None:
        return None
    column = _lcoe_aes_column(row, parameters, aes_group_names)
    return _lcoe_fixed_cost_from_column(row, column, parameters)


def _lcoe_fixed_cost_from_column(row, column, parameters):
    if column is None:
        return None
    source_row = _lcoe_row_by_source_row(
        parameters, _LCOE_SOURCE_ROWS["fixed_cost"]
    )
    if source_row is None:
        return None
    value, has_equipment_override = _lcoe_technology_source_value(
        source_row, column, row, parameters,
    )
    value = (
        _parse_lcoe_numeric_value(value)
        if has_equipment_override
        else _lcoe_source_value(parameters, source_row, column["key"])
    )
    if value is None:
        return None
    # LCOE is rubles/kW/year; the table is million rubles/MW/year.
    return value / Decimal("1000")


def _lcoe_fixed_cost(
    row, technology_type_name, parameters, aes_group_names=(), average_unit_power=None,
):
    if parameters is None:
        return None

    normalized_type = _normalized_technology_name(technology_type_name)
    if normalized_type in {"аэс", "гэс"} and getattr(row, "planned_station_id", None) is not None:
        return None

    if normalized_type == "тэс":
        column = _lcoe_thermal_column(row, parameters, average_unit_power)
    elif normalized_type == "аэс":
        column = _lcoe_aes_column(row, parameters, aes_group_names)
    elif normalized_type == "гэс":
        zone_number = getattr(getattr(row, "energy_zone", None), "number", None)
        if zone_number is None:
            return None
        expected_label = f"ГЭС {str(zone_number).strip()}"
        matches = [
            source_column for source_column in _lcoe_source_columns(parameters)
            if source_column["label"].casefold() == expected_label.casefold()
        ]
        column = matches[0] if len(matches) == 1 else None
    else:
        source_label = {"сэс": "СЭС", "вэс": "ВЭС"}.get(normalized_type)
        if source_label is None:
            column = _lcoe_group_source_column(row, parameters)
        else:
            matches = [
                source_column for source_column in _lcoe_source_columns(parameters)
                if source_column["label"].casefold() == source_label.casefold()
            ]
            column = matches[0] if len(matches) == 1 else None

    return _lcoe_fixed_cost_from_column(row, column, parameters)


def _lcoe_group_source_column(row, parameters):
    equipment_group_id = getattr(row, "equipment_group_type_id", None)
    if equipment_group_id is None:
        return None

    matches = []
    for column in parameters.get("columns", ()):
        for equipment_column in column.get("group_columns", [column]):
            if equipment_column.get("group_id") != equipment_group_id:
                continue
            column_zone_id = equipment_column.get("energy_zone_id")
            if column_zone_id is not None and column_zone_id != getattr(row, "energy_zone_id", None):
                continue
            source_column = equipment_column.get("source_column")
            if source_column is not None:
                matches.append(source_column)
    return matches[0] if len(matches) == 1 else None


def _lcoe_modernization_cost_for_technology(
    row, parameters, average_unit_power=None, technology_type_name="",
):
    source_row = _lcoe_row_by_source_row(parameters, 1039) if parameters else None
    if source_row is None and parameters:
        source_row = _lcoe_row_by_source_row(parameters, 2055)
    if source_row is None:
        return _technology_modernization_cost(
            technology_type_name, (getattr(row, "numeric_values", None) or {}).get("capital_cost"),
        )

    fallback_column = _lcoe_thermal_column(row, parameters, average_unit_power)
    equipment_group_id = getattr(row, "equipment_group_type_id", None)
    candidate_columns = []
    if equipment_group_id is not None:
        candidate_columns = [
            column for column in parameters.get("columns", ())
            if any(
                equipment_column.get("group_id") == equipment_group_id
                and equipment_column.get("energy_zone_id") in (None, getattr(row, "energy_zone_id", None))
                for equipment_column in column.get("group_columns", [column])
            )
        ]
    if not candidate_columns and fallback_column is not None:
        candidate_columns = [fallback_column]

    for column in candidate_columns:
        value, has_equipment_value = _lcoe_technology_source_value(
            source_row, column, row, parameters,
        )
        if has_equipment_value:
            return _parse_lcoe_numeric_value(value)
    if equipment_group_id is None:
        return _technology_modernization_cost(
            technology_type_name, (getattr(row, "numeric_values", None) or {}).get("capital_cost"),
        )
    return None


def _lcoe_row_by_source_row(parameters, source_row_id):
    expected = str(source_row_id)
    for row in parameters.get("rows", ()):
        if str(row.get("key")) == expected:
            return row
        if any(
            str(source_id) == expected
            for source_id in (row.get("source_rows") or {}).values()
        ):
            return row
    return None


def _lcoe_source_value(parameters, source_row, column_key):
    if not isinstance(source_row, dict):
        source_row = next(
            (row for row in parameters["rows"] if str(row.get("key")) == str(source_row)),
            None,
        )
    raw_value = source_row["values"].get(str(column_key)) if source_row is not None else None
    return _parse_lcoe_numeric_value(raw_value)


def _lcoe_displayed_source_value(parameters, source_row, source_column):
    source_values = source_row.get("source_values")
    if source_values is not None:
        source_column_key = str(source_column["key"])
        matching_values = []
        for column in parameters.get("columns", ()):
            column_key = str(column.get("key"))
            if column_key not in source_values:
                continue
            group_columns = column.get("group_columns", [column])
            if column_key == source_column_key or any(
                str((group_column.get("source_column") or {}).get("key")) == source_column_key
                for group_column in group_columns
            ):
                matching_values.append(source_values[column_key])
        if len(matching_values) == 1:
            return _parse_lcoe_numeric_value(matching_values[0])
    return _lcoe_source_value(parameters, source_row, source_column["key"])


def _lcoe_outage_source_value(row, source_row_id, column, parameters):
    if column is None:
        return None
    source_row = _lcoe_row_by_source_row(parameters, source_row_id)
    if source_row is None:
        return None
    value, has_equipment_override = _lcoe_technology_source_value(
        source_row, column, row, parameters,
    )
    if has_equipment_override:
        return _parse_lcoe_numeric_value(value)
    return _lcoe_source_value(parameters, source_row, column["key"])


def _lcoe_emission_column(parameters, label):
    expected = _normalized_technology_name(label)
    matches = [
        column for column in _lcoe_source_columns(parameters)
        if _normalized_technology_name(column.get("label")) == expected
    ]
    return matches[0] if len(matches) == 1 else None


def _lcoe_parameter_value_for_column(row, source_row, column, parameters):
    if column is None:
        return None
    source_value, has_equipment_value = _lcoe_technology_source_value(
        source_row, column, row, parameters,
    )
    if has_equipment_value:
        return _parse_lcoe_numeric_value(source_value)

    source_values = source_row.get("source_values")
    if source_values is not None:
        zone_id = getattr(row, "energy_zone_id", None)
        grouped_values = []
        for grouped_column in parameters.get("columns", ()):
            for equipment_column in grouped_column.get("group_columns", [grouped_column]):
                source_column = equipment_column.get("source_column")
                if source_column is None or str(source_column.get("key")) != str(column["key"]):
                    continue
                column_zone_id = equipment_column.get("energy_zone_id")
                if column_zone_id is not None and column_zone_id != zone_id:
                    continue
                value = source_values.get(str(equipment_column.get("key")))
                parsed_value = _parse_lcoe_numeric_value(value)
                if parsed_value is not None:
                    grouped_values.append((column_zone_id, parsed_value))
        if grouped_values:
            exact_zone_values = [value for candidate_zone, value in grouped_values if candidate_zone == zone_id]
            matching_values = exact_zone_values or [
                value for candidate_zone, value in grouped_values if candidate_zone is None
            ]
            if matching_values and all(value == matching_values[0] for value in matching_values):
                return matching_values[0]

    return _lcoe_source_value(parameters, source_row, column["key"])


def _lcoe_thermal_co2_values(row, technology_type_name, parameters, *, average_unit_power=None):
    if _normalized_technology_name(technology_type_name) != "тэс":
        return Decimal("0"), Decimal("0")

    fuel = getattr(row, "fuel_category", None)
    if fuel not in {"gas", "coal"}:
        row_name = _normalized_technology_name(getattr(row, "name", None))
        fuel = "coal" if "уголь" in row_name else "gas" if "газ" in row_name else None
    co2_per_fuel = {"gas": Decimal("1590"), "coal": Decimal("2760")}.get(fuel)
    if co2_per_fuel is None:
        return Decimal("0"), Decimal("0")

    if not parameters:
        return co2_per_fuel, None
    column = _lcoe_thermal_column(row, parameters, average_unit_power)
    if column is None:
        return co2_per_fuel, None

    condensing_row = _lcoe_row_by_source_row(
        parameters, _LCOE_SOURCE_ROWS["thermal_condensing_fuel"]
    )
    if condensing_row is None:
        return co2_per_fuel, None
    condensing_consumption = _lcoe_parameter_value_for_column(
        row, condensing_row, column, parameters,
    )
    if condensing_consumption is None:
        return co2_per_fuel, None

    column_label = _normalized_technology_name(column.get("label"))
    is_cogeneration = column_label.startswith("тэц") or re.match(r"^(пгу|гту)-т", column_label)
    total_consumption = condensing_consumption
    if is_cogeneration:
        cogeneration_row = _lcoe_row_by_source_row(
            parameters, _LCOE_SOURCE_ROWS["thermal_cogeneration_fuel"]
        )
        if cogeneration_row is None:
            return co2_per_fuel, None
        cogeneration_consumption = _lcoe_parameter_value_for_column(
            row, cogeneration_row, column, parameters,
        )
        if cogeneration_consumption is None:
            return co2_per_fuel, None
        total_consumption += cogeneration_consumption

    co2_per_energy = total_consumption * co2_per_fuel / Decimal("1000")
    return co2_per_fuel, co2_per_energy.quantize(Decimal("1"), rounding=ROUND_HALF_UP)



def _technology_outage_probabilities(
    row, technology_type_name, parameters, *, aes_group_names=(), average_unit_power=None,
):
    technology_type = _normalized_technology_name(technology_type_name)
    if technology_type == "аэс":
        column = _lcoe_aes_column(row, parameters, aes_group_names)
        multiplier_winter = Decimal("1")
        multiplier_summer = Decimal("1")
    elif technology_type == "тэс":
        column = _lcoe_thermal_column(row, parameters, average_unit_power)
        multiplier_winter = Decimal("0.5")
        multiplier_summer = Decimal("1.5")
    else:
        return {
            "outage_probability_winter": Decimal("0"),
            "outage_probability_summer": Decimal("0"),
        }

    if column is None:
        return {
            "outage_probability_winter": None,
            "outage_probability_summer": None,
        }

    emergency_outage = _lcoe_outage_source_value(
        row, _LCOE_SOURCE_ROWS["emergency_outage"], column, parameters,
    ) or Decimal("0")
    planned_outage = _lcoe_outage_source_value(
        row, _LCOE_SOURCE_ROWS["planned_outage"], column, parameters,
    ) or Decimal("0")
    return {
        "outage_probability_winter": emergency_outage + planned_outage * multiplier_winter,
        "outage_probability_summer": emergency_outage + planned_outage * multiplier_summer,
    }


def _parse_lcoe_numeric_value(raw_value):
    if raw_value in (None, ""):
        return None
    try:
        value = Decimal(str(raw_value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return value if value.is_finite() else None


def _territory_fuel_price(record, fuel_category, year):
    label = "Средняя цена угля" if fuel_category == "coal" else "Средняя цена газа"
    year_index = next(
        (index for index, record_year in enumerate(record.years or []) if str(record_year) == str(year)),
        None,
    )
    if year_index is None:
        return None
    source_row = next(
        (row for row in record.rows or [] if _normalized_technology_name(row.get("label")) == _normalized_technology_name(label)),
        None,
    )
    values = source_row.get("values", []) if source_row is not None else []
    if year_index >= len(values) or values[year_index] in (None, ""):
        return None
    try:
        value = Decimal(str(values[year_index]).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return value if value.is_finite() else None


def _general_scheme_end_year(version_id):
    if version_id is None:
        return None
    from app.refdata.services.year_management_services import (
        get_current_year_info,
        get_general_scheme_end_year,
    )

    year_info = get_current_year_info(version_id)
    return get_general_scheme_end_year(year_info.get("current_year"))


def _lcoe_parameters_for_fuel_cost():
    from sqlalchemy import inspect

    from app.generation.services.lcoe_calculation_parameters import (
        _DEFAULT_PARAMETERS,
        get_lcoe_calculation_parameters,
    )
    from config import SCHEMA_GENERATION

    table_schema = None if db.engine.dialect.name == "sqlite" else SCHEMA_GENERATION
    if not inspect(db.engine).has_table("gs_gen_lcoe_calculation_parameters", schema=table_schema):
        return _DEFAULT_PARAMETERS
    return get_lcoe_calculation_parameters()


def _automatic_fuel_cost_sources(version_id, zone_ids):
    from sqlalchemy import inspect

    from app.generation.services.lcoe_calculation_parameters import get_lcoe_calculation_parameters
    from app.rational_structure.models.territory_input_model import TerritoryInput
    from config import SCHEMA_GENERATION, SCHEMA_RATIONAL_STRUCTURE

    if version_id is None or not zone_ids:
        return None, {}
    table_schema = None if db.engine.dialect.name == "sqlite" else SCHEMA_GENERATION
    inspector = inspect(db.engine)
    if not inspector.has_table("gs_gen_lcoe_calculation_parameters", schema=table_schema):
        return None, {}
    territory_schema = None if db.engine.dialect.name == "sqlite" else SCHEMA_RATIONAL_STRUCTURE
    if not inspector.has_table("gs_rs_territory_inputs", schema=territory_schema):
        return None, {}

    year = _general_scheme_end_year(version_id)
    if year is None:
        return get_lcoe_calculation_parameters(), {}
    records = filter_by_explicit_db_version(
        TerritoryInput.query, TerritoryInput, version_id
    ).filter(TerritoryInput.energy_zone_id.in_(zone_ids)).all()
    prices_by_zone = {}
    for record in records:
        prices_by_zone[record.energy_zone_id] = {
            "gas": _territory_fuel_price(record, "gas", year),
            "coal": _territory_fuel_price(record, "coal", year),
        }
    return get_lcoe_calculation_parameters(), prices_by_zone


def _automatic_fuel_cost_values(
    technologies,
    version_id,
    technology_type_names,
    average_unit_power_by_row=None,
    *,
    closed_equipment_group_ids=(),
    aggregate_details_by_row=None,
):
    from app.generation.services.lcoe_calculation_parameters import _DEFAULT_PARAMETERS

    values_by_row = {}
    thermal_rows = []
    aes_rows = []
    for row in technologies:
        technology_type_name = _lcoe_technology_type_name(
            row, technology_type_names.get(getattr(row, "technology_type_id", None), "")
        )
        normalized_type_name = _normalized_technology_name(technology_type_name)
        if normalized_type_name == "тэс":
            thermal_rows.append((row, technology_type_name))
        elif normalized_type_name == "аэс":
            aes_rows.append((row, technology_type_name))
        else:
            values_by_row[id(row)] = {
                "fuel_cost_winter": Decimal("0"),
                "fuel_cost_summer": Decimal("0"),
            }

    parameters = _DEFAULT_PARAMETERS if version_id is None else None
    if aes_rows or not thermal_rows:
        parameters = _DEFAULT_PARAMETERS if version_id is None else _lcoe_parameters_for_fuel_cost()
    aes_group_names_by_zone = _aes_equipment_group_names_by_zone(
        version_id, [row for row, _ in aes_rows], technology_type_names,
    )
    for row, technology_type_name in aes_rows:
        fuel_cost = _lcoe_aes_fuel_cost(
            row,
            technology_type_name,
            parameters,
            aes_group_names_by_zone.get(row.energy_zone_id, ()),
            is_closed=_technology_row_is_closed(
                row,
                technology_type_name,
                closed_equipment_group_ids,
                (aggregate_details_by_row or {}).get(getattr(row, "id", None), ()),
            ),
        )
        values_by_row[id(row)] = {
            "fuel_cost_winter": fuel_cost,
            "fuel_cost_summer": fuel_cost,
        }

    if thermal_rows:
        thermal_parameters, prices_by_zone = _automatic_fuel_cost_sources(
            version_id, {row.energy_zone_id for row, _ in thermal_rows}
        )
        if parameters is None:
            parameters = thermal_parameters or _lcoe_parameters_for_fuel_cost()
        for row, technology_type_name in thermal_rows:
            fuel = _lcoe_thermal_fuel_category(row)
            price = prices_by_zone.get(row.energy_zone_id, {}).get(fuel)
            if thermal_parameters is None:
                costs = {"fuel_cost_winter": None, "fuel_cost_summer": None}
            else:
                costs = {
                    field: _lcoe_thermal_fuel_cost(
                        row,
                        technology_type_name,
                        season,
                        thermal_parameters,
                        price,
                        (average_unit_power_by_row or {}).get(getattr(row, "id", None)),
                    )
                    for field, season in (
                        ("fuel_cost_winter", "winter"),
                        ("fuel_cost_summer", "summer"),
                    )
                }
            values_by_row[id(row)] = costs

    for row in technologies:
        technology_type_name = _lcoe_technology_type_name(
            row, technology_type_names.get(getattr(row, "technology_type_id", None), "")
        )
        if _normalized_technology_name(technology_type_name) == "виэ":
            fixed_cost = _lcoe_renewable_fixed_cost(
                row,
                parameters,
                (aggregate_details_by_row or {}).get(getattr(row, "id", None), ()),
            )
        else:
            fixed_cost = _lcoe_fixed_cost(
                row,
                technology_type_name,
                parameters,
                aes_group_names_by_zone.get(getattr(row, "energy_zone_id", None), ()),
                (average_unit_power_by_row or {}).get(getattr(row, "id", None)),
            )
        if fixed_cost is not None:
            values_by_row.setdefault(id(row), {})["fixed_cost"] = fixed_cost
    return values_by_row


def _aes_equipment_group_names_by_zone(version_id, technologies, technology_type_names):
    if version_id is None or not any(
        _normalized_technology_name(_lcoe_technology_type_name(
            row,
            technology_type_names.get(getattr(row, "technology_type_id", None), ""),
        )) == "аэс"
        for row in technologies
    ):
        return {}

    from app.generation.models.machine.machine_model import Machine
    from app.generation.models.station.station_model import Station
    from app.generation.services.station_services.station_power_aggregation import machine_not_archived_clause
    from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
    from app.refdata.models.territories.regional_district_model import RegionalDistrict

    base_query = db.session.query(
        RegionalDistrict.id_energy_zone,
        EquipmentGroupType.name,
    ).join(Station, Station.id_regional_district == RegionalDistrict.id).join(
        StationType, Station.id_station_type == StationType.id,
    ).join(Machine, Machine.id_station == Station.id).outerjoin(
        EquipmentGroupType, Machine.id_equipment_group == EquipmentGroupType.id,
    )
    version_query = base_query
    for model in (RegionalDistrict, Station, StationType, Machine, EquipmentGroupType):
        version_query = filter_by_explicit_db_version(version_query, model, version_id)
    rows = version_query.filter(
        StationType.name.ilike("АЭС"),
        machine_not_archived_clause(),
    ).all()
    if not rows:
        rows = base_query.filter(
            StationType.name.ilike("АЭС"),
            machine_not_archived_clause(),
        ).all()
    group_names = {}
    for zone_id, group_name in rows:
        if group_name:
            group_names.setdefault(zone_id, set()).add(group_name)
    return group_names


def _apply_lcoe_territorial_coefficient(value, technology_type_name, fuel_category, zone_id, averages):
    if value is None or _normalized_technology_name(technology_type_name) != "тэс":
        return value
    coefficient = averages.get(zone_id, {}).get(fuel_category)
    return value * Decimal(str(coefficient)) if coefficient is not None else value


def _technology_type_names(version_id, technologies):
    from app.refdata.models.refdata_for_stations.station.station_type_model import StationType

    type_ids = {
        row.technology_type_id
        for row in technologies
        if getattr(row, "technology_type_id", None) is not None
    }
    if not type_ids:
        return {}

    types = filter_by_explicit_db_version(
        TechnologyType.query, TechnologyType, version_id
    ).filter(TechnologyType.id.in_(type_ids)).all()
    names = {technology_type.id: technology_type.name for technology_type in types}
    if not names:
        return names

    equipment_group_ids = {
        row.equipment_group_type_id
        for row in technologies
        if getattr(row, "equipment_group_type_id", None) is not None
    }
    if not equipment_group_ids:
        return names

    groups = filter_by_explicit_db_version(
        EquipmentGroupType.query, EquipmentGroupType, version_id
    ).filter(EquipmentGroupType.id.in_(equipment_group_ids)).all()
    group_station_type_ids = {
        group.id_station_type for group in groups if group.id_station_type is not None
    }
    station_types = filter_by_explicit_db_version(
        StationType.query, StationType, version_id
    ).filter(StationType.id.in_(group_station_type_ids)).all() if group_station_type_ids else []
    station_names_by_id = {station_type.id: station_type.name for station_type in station_types}
    groups_by_id = {group.id: group for group in groups}
    type_objects_by_id = {technology_type.id: technology_type for technology_type in types}
    current_types = filter_by_explicit_db_version(
        TechnologyType.query, TechnologyType, version_id
    ).all()

    # Старый расчет может хранить ID типа технологии из прежней версии справочника.
    station_names_by_type_id = {}
    for row in technologies:
        technology_type_id = getattr(row, "technology_type_id", None)
        group = groups_by_id.get(getattr(row, "equipment_group_type_id", None))
        station_type_name = station_names_by_id.get(group.id_station_type) if group else None
        if technology_type_id in names and station_type_name:
            station_names_by_type_id.setdefault(technology_type_id, set()).add(station_type_name)

    for technology_type_id, station_type_names in station_names_by_type_id.items():
        current_type = type_objects_by_id[technology_type_id]
        current_station_names = {
            name.casefold() for name in _technology_station_type_names(current_type)
        }
        expected_station_names = {name.casefold() for name in station_type_names}
        if expected_station_names.issubset(current_station_names):
            continue

        matching_types = [
            candidate for candidate in current_types
            if expected_station_names.issubset({
                name.casefold() for name in _technology_station_type_names(candidate)
            })
        ]
        if len(matching_types) == 1:
            names[technology_type_id] = matching_types[0].name
        elif len(station_type_names) == 1:
            names[technology_type_id] = next(iter(station_type_names))

    return names


def _technology_type_name_for_row(row, type_names, equipment_groups_by_id):
    technology_type_id = getattr(row, "technology_type_id", None)
    technology_type_name = type_names.get(technology_type_id, "")
    equipment_group = equipment_groups_by_id.get(
        getattr(row, "equipment_group_type_id", None)
    )
    station_type_name = (
        equipment_group.station_type.name
        if equipment_group and equipment_group.station_type
        else None
    )
    if not station_type_name:
        return technology_type_name

    known_station_names = {
        name.casefold() for name in _technology_station_type_names(
            SimpleNamespace(name=technology_type_name)
        )
    }
    if station_type_name.casefold() not in known_station_names:
        return station_type_name
    return technology_type_name


def _technology_modernization_cost_for_row(version_id, row):
    parameters = _lcoe_parameters_for_fuel_cost()
    average_unit_power = (row.numeric_values or {}).get("unit_power")
    type_names = _technology_type_names(version_id, [row])
    technology_type_name = _lcoe_technology_type_name(
        row, type_names.get(getattr(row, "technology_type_id", None), "")
    )
    return _lcoe_modernization_cost_for_technology(
        row, parameters, average_unit_power, technology_type_name,
    )


def _thermal_capital_cost_factor(row, fuel_category, factor_values):
    group_name = _normalized_technology_name(_thermal_equipment_group_name(row))
    if group_name.startswith("пгу"):
        key = "technologyCostFactorPgu"
    elif group_name.startswith(("гту", "гпа")):
        key = "technologyCostFactorGtu"
    elif fuel_category == "coal":
        key = "technologyCostFactorPsuCoal"
    else:
        return Decimal("1")
    try:
        return Decimal(str(factor_values[key]))
    except (KeyError, InvalidOperation, ValueError):
        return Decimal("1")


def _technology_capital_cost_factor(row, technology_type_name, fuel_category, factor_values):
    technology_name = _normalized_technology_name(technology_type_name)
    if technology_name == "тэс":
        return _thermal_capital_cost_factor(row, fuel_category, factor_values)
    if technology_name == "аэс":
        key = "technologyCostFactorAes"
    elif technology_name == "гэс":
        key = "technologyCostFactorGes"
    elif technology_name in {"виэ", "виэ+снэ", "вэс", "сэс"} or "гаэс" in technology_name:
        key = "technologyCostFactorViesne"
    else:
        key = None
    if key is None:
        return Decimal("1")
    try:
        return Decimal(str(factor_values[key]))
    except (KeyError, InvalidOperation, ValueError):
        return Decimal("1")


def _lcoe_capital_cost_with_coefficients(
    value, row, technology_type_name, fuel_category, zone_id, averages, factor_values,
    *, apply_technology_factor=True,
):
    value = _apply_lcoe_territorial_coefficient(
        value, technology_type_name, fuel_category, zone_id, averages,
    )
    if value is not None and apply_technology_factor:
        value *= _technology_capital_cost_factor(
            row, technology_type_name, fuel_category, factor_values,
        )
    return value


def _prospective_aes_decimal(value, *, zero_when_in_progress=False):
    if value in (None, ""):
        return None
    text = str(value).strip()
    if zero_when_in_progress and "в проработке" in text.casefold():
        return Decimal("0")
    try:
        number = Decimal(text.replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _prospective_aes_card_value(machine_rows, field, *, zero_when_in_progress=False):
    if not machine_rows:
        return None
    raw_values = [getattr(machine, field, None) for machine in machine_rows]
    if any(value is None or not str(value).strip() for value in raw_values):
        return None
    normalized_values = {str(value).strip().casefold() for value in raw_values}
    if len(normalized_values) != 1:
        return None
    return _prospective_aes_decimal(
        raw_values[0], zero_when_in_progress=zero_when_in_progress,
    )


def _prospective_aes_values_by_station(version_id, technologies, type_names):
    from sqlalchemy import inspect

    from app.common.services.database_version_filter import filter_by_explicit_db_version
    from app.generation.models.station.station_model import Station
    from app.generation.prospective_places.models import (
        MachineProspectivePlaceAES,
        StationProspectivePlaceAES,
    )
    from config import SCHEMA_GENERATION

    planned_aes_station_ids = {
        row.planned_station_id
        for row in technologies
        if getattr(row, "planned_station_id", None) is not None
        and _normalized_technology_name(_lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )) == "аэс"
    }
    if not planned_aes_station_ids:
        return {}

    schema = None if db.engine.dialect.name == "sqlite" else SCHEMA_GENERATION
    inspector = inspect(db.engine)
    if not all(inspector.has_table(table, schema=schema) for table in (
        "gs_gen_station_prospective_place_aes",
        "gs_gen_machine_prospective_place_aes",
    )):
        return {}

    stations = filter_by_explicit_db_version(
        Station.query, Station, version_id,
    ).filter(Station.id.in_(planned_aes_station_ids)).all()
    station_codes = {
        station.id: (station.external_code or "").strip()
        for station in stations
        if (station.external_code or "").strip()
    }
    if not station_codes:
        return {}

    places = filter_by_explicit_db_version(
        StationProspectivePlaceAES.query, StationProspectivePlaceAES, version_id,
    ).filter(StationProspectivePlaceAES.external_code.in_(set(station_codes.values()))) \
        .order_by(StationProspectivePlaceAES.id.asc()).all()
    places_by_code = {place.external_code: place for place in places}
    missing_codes = set(station_codes.values()) - places_by_code.keys()
    if missing_codes and version_id is not None:
        unversioned_places = filter_by_explicit_db_version(
            StationProspectivePlaceAES.query, StationProspectivePlaceAES, None,
        ).filter(StationProspectivePlaceAES.external_code.in_(missing_codes)) \
            .order_by(StationProspectivePlaceAES.id.asc()).all()
        for place in unversioned_places:
            places_by_code.setdefault(place.external_code, place)

    place_ids_by_station = {
        station_id: places_by_code[code].id
        for station_id, code in station_codes.items()
        if code in places_by_code
    }
    if not place_ids_by_station:
        return {}

    place_ids = set(place_ids_by_station.values())
    machine_rows = MachineProspectivePlaceAES.query.filter(
        MachineProspectivePlaceAES.id_station_prospective_place_aes.in_(place_ids)
    ).order_by(MachineProspectivePlaceAES.id.asc()).all()
    machines_by_place = {}
    for machine in machine_rows:
        machines_by_place.setdefault(machine.id_station_prospective_place_aes, []).append(machine)

    values_by_station = {}
    card_fields = {
        "capital_cost": ("specific_capital_investment_thous_rub_per_kw", False),
        "fuel_cost_winter": ("specific_fuel_cost_rub_per_kwh", True),
        "fuel_cost_summer": ("specific_fuel_cost_rub_per_kwh", True),
        "fixed_cost": ("specific_fixed_operating_costs_thous_rub_per_kw", True),
        "outage_probability_winter": ("ozp", False),
        "outage_probability_summer": ("vlp", False),
    }
    for station_id, place_id in place_ids_by_station.items():
        source_machines = machines_by_place.get(place_id, ())
        station_values = {}
        for target_field, (source_field, zero_when_in_progress) in card_fields.items():
            value = _prospective_aes_card_value(
                source_machines,
                source_field,
                zero_when_in_progress=zero_when_in_progress,
            )
            if value is not None:
                station_values[target_field] = value
        values_by_station[station_id] = station_values
    return values_by_station


def _prospective_hydro_values_by_station(version_id, technologies, type_names):
    from sqlalchemy import inspect

    from app.common.services.database_version_filter import filter_by_explicit_db_version
    from app.common.services.get_services.years.years_get_services import (
        get_ges_tep_current_price_year_number,
    )
    from app.generation.models.station.station_model import Station
    from app.generation.prospective_places.models import (
        ProspectivePlaceGaesTepSource,
        ProspectivePlaceGesTepSource,
        StationProspectivePlaceGAES,
        StationProspectivePlaceGES,
    )
    from app.generation.prospective_places.services.tep_capital_cost_current_year_services import (
        fmt_thousand_rub_per_kw_scaled,
        get_tep_price_coefficient_by_year_map,
    )
    from config import SCHEMA_GENERATION

    place_models = {
        "ges": (StationProspectivePlaceGES, ProspectivePlaceGesTepSource, "installed_capacity_mw"),
        "gaes": (
            StationProspectivePlaceGAES,
            ProspectivePlaceGaesTepSource,
            "installed_capacity_mw_generator_mode",
        ),
    }
    station_ids_by_kind = {kind: set() for kind in place_models}
    for row in technologies:
        station_id = getattr(row, "planned_station_id", None)
        if station_id is None:
            continue
        technology_type_name = _lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )
        normalized_type = _normalized_technology_name(technology_type_name)
        if normalized_type == "гэс":
            station_ids_by_kind["ges"].add(station_id)
        elif _is_gaes_technology(normalized_type):
            station_ids_by_kind["gaes"].add(station_id)

    if not any(station_ids_by_kind.values()):
        return {}

    table_schema = None if db.engine.dialect.name == "sqlite" else SCHEMA_GENERATION
    inspector = inspect(db.engine)
    values_by_station = {}
    for kind, station_ids in station_ids_by_kind.items():
        if not station_ids:
            continue
        place_model, source_model, capacity_field = place_models[kind]
        if not all(inspector.has_table(model.__tablename__, schema=table_schema) for model in (
            place_model, source_model,
        )):
            continue

        stations = filter_by_explicit_db_version(
            Station.query, Station, version_id,
        ).filter(Station.id.in_(station_ids)).all()
        station_codes = {
            station.id: (station.external_code or "").strip()
            for station in stations
            if (station.external_code or "").strip()
        }
        if not station_codes:
            continue

        places = filter_by_explicit_db_version(
            place_model.query, place_model, version_id,
        ).filter(place_model.external_code.in_(set(station_codes.values()))) \
            .order_by(place_model.id.asc()).all()
        places_by_code = {place.external_code: place for place in places}
        missing_codes = set(station_codes.values()) - places_by_code.keys()
        if missing_codes and version_id is not None:
            unversioned_places = filter_by_explicit_db_version(
                place_model.query, place_model, None,
            ).filter(place_model.external_code.in_(missing_codes)) \
                .order_by(place_model.id.asc()).all()
            for place in unversioned_places:
                places_by_code.setdefault(place.external_code, place)

        places_by_station = {
            station_id: places_by_code[code]
            for station_id, code in station_codes.items()
            if code in places_by_code
        }
        place_ids = {place.id for place in places_by_station.values()}
        if not place_ids:
            continue

        source_place_field = (
            "id_station_prospective_place_ges" if kind == "ges"
            else "id_station_prospective_place_gaes"
        )
        source_rows = source_model.query.filter(
            getattr(source_model, source_place_field).in_(place_ids)
        ).order_by(source_model.id.asc()).all()
        sources_by_place = {}
        for source_row in source_rows:
            place_id = getattr(source_row, source_place_field)
            sources_by_place.setdefault(place_id, []).append(source_row)

        target_year = get_ges_tep_current_price_year_number()
        coefficients = get_tep_price_coefficient_by_year_map()
        for station_id, place in places_by_station.items():
            source_rows_for_place = sources_by_place.get(place.id, ())
            station_values = values_by_station.setdefault(station_id, {})
            station_values.setdefault("capital_cost", Decimal("0"))
            station_values.setdefault("fixed_cost", Decimal("0"))
            capital_cost = _prospective_place_specific_capital_investment(
                source_model,
                source_model.__tablename__,
                place.id,
                "id_station_prospective_place_ges" if kind == "ges"
                else "id_station_prospective_place_gaes",
                capacity_field,
            )
            if capital_cost is not None:
                station_values["capital_cost"] = capital_cost
            for source_row in source_rows_for_place:
                fixed_cost_display = fmt_thousand_rub_per_kw_scaled(
                    source_row.specific_semifixed_operating_costs_thous_rub_per_kw,
                    source_row.year_specific_semifixed_operating_costs,
                    target_year,
                    coefficients,
                )
                fixed_cost = _prospective_aes_decimal(
                    fixed_cost_display, zero_when_in_progress=True,
                )
                if fixed_cost is not None:
                    station_values["fixed_cost"] = fixed_cost
                    break

    return values_by_station


def _refresh_automatic_capital_costs(calculation, version_id):
    from sqlalchemy import inspect

    from app.generation.services.lcoe_calculation_parameters import get_lcoe_calculation_parameters
    from app.generation.services.lcoe_territorial_coefficients import get_lcoe_territorial_coefficient_rows
    from config import SCHEMA_GENERATION

    table_schema = None if db.engine.dialect.name == "sqlite" else SCHEMA_GENERATION
    inspector = inspect(db.engine)
    has_lcoe_parameters = inspector.has_table(
        "gs_gen_lcoe_calculation_parameters", schema=table_schema
    )
    has_lcoe_coefficients = inspector.has_table(
        "gs_gen_lcoe_territorial_coefficients", schema=table_schema
    )

    technologies = calculation.technologies
    if not any(
        row.technology_type_id is not None or _lcoe_technology_type_name(row, "")
        for row in technologies
    ):
        return False
    type_names = _technology_type_names(version_id, technologies)
    prospective_aes_values_by_station = _prospective_aes_values_by_station(
        version_id, technologies, type_names,
    )
    prospective_hydro_values_by_station = _prospective_hydro_values_by_station(
        version_id, technologies, type_names,
    )
    closed_technology_rows = [
        row for row in technologies
        if _normalized_technology_name(_lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )) in {"аэс", "гэс"}
    ]
    renewable_rows = [
        row for row in technologies
        if _normalized_technology_name(_lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )) == "виэ"
    ]
    closed_row_details_by_id = {}
    quantity_year = _technology_quantity_year(version_id) if version_id is not None else None
    if closed_technology_rows and quantity_year is not None:
        closed_row_details_by_id = _technology_aggregate_details(
            closed_technology_rows, version_id, quantity_year, type_names,
        )
    renewable_details_by_row = {}
    if renewable_rows and quantity_year is not None:
        renewable_details_by_row = _technology_aggregate_details(
            renewable_rows, version_id, quantity_year, type_names,
        )
    equipment_group_ids = {
        row.equipment_group_type_id
        for row in technologies
        if getattr(row, "equipment_group_type_id", None) is not None
    }
    equipment_groups = (
        filter_by_explicit_db_version(
            EquipmentGroupType.query, EquipmentGroupType, version_id,
        ).filter(EquipmentGroupType.id.in_(equipment_group_ids)).all()
        if equipment_group_ids else []
    )
    equipment_groups_by_id = {group.id: group for group in equipment_groups}
    aggregate_equipment_group_ids = {
        detail.get("equipment_group_type_id")
        for details in closed_row_details_by_id.values()
        for detail in details
        if detail.get("equipment_group_type_id") is not None
    }
    missing_equipment_group_ids = aggregate_equipment_group_ids - equipment_groups_by_id.keys()
    if missing_equipment_group_ids:
        aggregate_equipment_groups = filter_by_explicit_db_version(
            EquipmentGroupType.query, EquipmentGroupType, version_id,
        ).filter(EquipmentGroupType.id.in_(missing_equipment_group_ids)).all()
        equipment_groups_by_id.update({group.id: group for group in aggregate_equipment_groups})
    closed_equipment_group_ids = _closed_equipment_group_ids(
        equipment_groups_by_id.values(), version_id,
    )
    changed = False
    for row in technologies:
        numeric_values = dict(row.numeric_values or {})
        technology_type_name = _lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )
        machine_details = closed_row_details_by_id.get(row.id, ())
        if _technology_row_has_zero_capital_and_modernization_cost(
            row, technology_type_name, closed_equipment_group_ids, machine_details,
        ):
            row_changed = False
            if not numeric_values.get("capital_cost_manual"):
                if numeric_values.get("capital_cost") != 0:
                    numeric_values["capital_cost"] = 0.0
                    row_changed = True
                for flag in ("capital_cost_from_tep", "capital_cost_from_prospective_place"):
                    if numeric_values.pop(flag, None) is not None:
                        row_changed = True
            if not numeric_values.get("modernization_cost_manual"):
                if numeric_values.get("modernization_cost") != 0:
                    numeric_values["modernization_cost"] = 0.0
                    row_changed = True
            if row_changed:
                row.numeric_values = numeric_values
                changed = True
            continue

        card_value = prospective_aes_values_by_station.get(
            getattr(row, "planned_station_id", None), {}
        ).get("capital_cost")
        if card_value is None or numeric_values.get("capital_cost_manual"):
            continue
        row_changed = numeric_values.get("capital_cost") != float(card_value)
        numeric_values["capital_cost"] = float(card_value)
        if numeric_values.pop("capital_cost_from_tep", None) is not None:
            row_changed = True
        if not numeric_values.get("capital_cost_from_prospective_place"):
            numeric_values["capital_cost_from_prospective_place"] = True
            row_changed = True
        if row_changed:
            row.numeric_values = numeric_values
            changed = True

    for row in technologies:
        if _technology_row_has_zero_capital_and_modernization_cost(
            row,
            _lcoe_technology_type_name(
                row, type_names.get(getattr(row, "technology_type_id", None), "")
            ),
            closed_equipment_group_ids,
            closed_row_details_by_id.get(row.id, ()),
        ):
            continue
        numeric_values = dict(row.numeric_values or {})
        card_value = prospective_hydro_values_by_station.get(
            getattr(row, "planned_station_id", None), {}
        ).get("capital_cost")
        if card_value is None or numeric_values.get("capital_cost_manual"):
            continue
        row_changed = numeric_values.get("capital_cost") != float(card_value)
        numeric_values["capital_cost"] = float(card_value)
        if numeric_values.pop("capital_cost_from_prospective_place", None) is not None:
            row_changed = True
        if not numeric_values.get("capital_cost_from_tep"):
            numeric_values["capital_cost_from_tep"] = True
            row_changed = True
        if row_changed:
            row.numeric_values = numeric_values
            changed = True

    if not (has_lcoe_parameters and has_lcoe_coefficients):
        return changed

    lcoe_parameters = get_lcoe_calculation_parameters()
    zones_by_id = {zone.id: zone for zone in _energy_zones(version_id)}
    coefficient_averages = {
        group["energy_zone"].id: {
            "gas": group["gas_average"],
            "coal": group["coal_average"],
        }
        for group in get_lcoe_territorial_coefficient_rows()
    }
    thermal_rows = [
        row for row in technologies
        if _normalized_technology_name(_lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )) == "тэс"
    ]
    rows_missing_average = [
        row for row in thermal_rows if _thermal_row_needs_average_unit_power(row)
    ]
    average_power_details = {}
    if rows_missing_average and version_id is not None:
        average_power_details = _technology_aggregate_details(
            rows_missing_average, version_id, _technology_quantity_year(version_id), type_names,
        )
    average_power_by_row = _average_thermal_unit_power_by_row(
        thermal_rows, type_names, average_power_details,
    )
    ges_rows = [
        row
        for row in technologies
        if _normalized_technology_name(_lcoe_technology_type_name(
            row, type_names.get(getattr(row, "technology_type_id", None), "")
        )) == "гэс"
    ]
    ges_aggregate_details = {}
    if ges_rows and version_id is not None:
        quantity_year = _technology_quantity_year(version_id)
        if quantity_year is not None:
            ges_aggregate_details = _technology_aggregate_details(
                ges_rows, version_id, quantity_year, type_names,
            )
    ges_over_100_rows = set()
    for row in ges_rows:
        powers = [
            Decimal(str(detail["power"]))
            for detail in ges_aggregate_details.get(row.id, ())
            if detail.get("power") is not None
        ]
        average_unit_power = (
            sum(powers, Decimal("0")) / len(powers)
            if powers
            else None
        )
        if _is_ges_over_100_mw(
            row,
            _lcoe_technology_type_name(
                row, type_names.get(getattr(row, "technology_type_id", None), "")
            ),
            average_unit_power,
        ):
            ges_over_100_rows.add(id(row))
    ges_over_100_value = (
        _ges_over_100_specific_capital_investment(version_id)
        if ges_over_100_rows
        else None
    )
    gaes_rows = {
        id(row)
        for row in technologies
        if _is_gaes_technology(
            _lcoe_technology_type_name(
                row, type_names.get(getattr(row, "technology_type_id", None), "")
            )
        )
    }
    gaes_value = _gaes_specific_capital_investment() if gaes_rows else None
    aes_group_names = _aes_equipment_group_names_by_zone(version_id, technologies, type_names)
    technology_cost_factors = _technology_cost_factor_values(calculation)
    for row in technologies:
        zone = zones_by_id.get(row.energy_zone_id)
        technology_type_name = _lcoe_technology_type_name(
            row, type_names.get(row.technology_type_id, "")
        )
        zero_cost_technology = _technology_row_has_zero_capital_and_modernization_cost(
            row,
            technology_type_name,
            closed_equipment_group_ids,
            closed_row_details_by_id.get(row.id, ()),
        )
        prospective_aes_value = None if zero_cost_technology else prospective_aes_values_by_station.get(
            row.planned_station_id, {}
        ).get("capital_cost")
        prospective_hydro_value = None if zero_cost_technology else prospective_hydro_values_by_station.get(
            getattr(row, "planned_station_id", None), {}
        ).get("capital_cost")
        planned_card_value = prospective_aes_value if prospective_aes_value is not None else prospective_hydro_value
        value = Decimal("0") if zero_cost_technology else planned_card_value
        if value is None:
            if _normalized_technology_name(technology_type_name) == "виэ":
                value = _lcoe_renewable_capital_cost(
                    row,
                    zone.number if zone is not None else "",
                    lcoe_parameters,
                    renewable_details_by_row.get(row.id, ()),
                )
            else:
                value = _lcoe_capital_cost_column(
                    row,
                    technology_type_name,
                    zone.number if zone is not None else "",
                    lcoe_parameters,
                    aes_group_names.get(row.energy_zone_id, ()),
                    average_power_by_row.get(row.id),
                    ges_over_100_value=(ges_over_100_value if id(row) in ges_over_100_rows else None),
                    gaes_value=(gaes_value if id(row) in gaes_rows else None),
                )
        card_value_is_source = (
            prospective_aes_value is not None
            or prospective_hydro_value is not None
            or (id(row) in ges_over_100_rows and ges_over_100_value is not None)
            or (id(row) in gaes_rows and gaes_value is not None)
        )
        if planned_card_value is None and not zero_cost_technology:
            value = _lcoe_capital_cost_with_coefficients(
                value,
                row,
                technology_type_name,
                _lcoe_thermal_fuel_category(row),
                row.energy_zone_id,
                coefficient_averages,
                technology_cost_factors,
                apply_technology_factor=not card_value_is_source,
            )
        numeric_values = dict(row.numeric_values or {})
        if not numeric_values.get("capital_cost_manual"):
            new_value = float(value) if value is not None else None
            row_changed = numeric_values.get("capital_cost") != new_value
            if new_value is None:
                numeric_values.pop("capital_cost", None)
            else:
                numeric_values["capital_cost"] = new_value
            if zero_cost_technology:
                for flag in ("capital_cost_from_tep", "capital_cost_from_prospective_place"):
                    if numeric_values.pop(flag, None) is not None:
                        row_changed = True
            elif prospective_aes_value is not None:
                if numeric_values.pop("capital_cost_from_tep", None) is not None:
                    row_changed = True
                if not numeric_values.get("capital_cost_from_prospective_place"):
                    numeric_values["capital_cost_from_prospective_place"] = True
                    row_changed = True
            elif card_value_is_source:
                if numeric_values.pop("capital_cost_from_prospective_place", None) is not None:
                    row_changed = True
                if not numeric_values.get("capital_cost_from_tep"):
                    numeric_values["capital_cost_from_tep"] = True
                    row_changed = True
            else:
                if numeric_values.pop("capital_cost_from_tep", None) is not None:
                    row_changed = True
                if numeric_values.pop("capital_cost_from_prospective_place", None) is not None:
                    row_changed = True
            if row_changed:
                row.numeric_values = numeric_values
                changed = True
    return changed


def _refresh_automatic_technology_values(calculation, version_id):
    values_by_selection = _automatic_technology_values(version_id)
    changed = False
    for row in calculation.technologies:
        selection = _automatic_technology_selection(row)
        if selection not in values_by_selection:
            continue
        source_values = values_by_selection[selection]
        numeric_values = dict(row.numeric_values or {})
        row_changed = False
        technology_number = source_values["technology_number"]
        if row.technology_number != technology_number:
            row.technology_number = technology_number
            changed = True
        source_numeric_values = source_values["numeric_values"]
        if "minimum_power" in source_numeric_values:
            value = source_numeric_values["minimum_power"]
            if numeric_values.get("minimum_power") != value:
                numeric_values["minimum_power"] = value
                row_changed = True
        for field in ("standard_deviation", "transmission_cost"):
            if field not in numeric_values and field in source_numeric_values:
                numeric_values[field] = source_numeric_values[field]
                row_changed = True
        for field in ("unit_power", "quantity_min", "quantity_mod", "quantity_max"):
            if field == "quantity_max" and field not in source_numeric_values:
                continue
            value = source_numeric_values.get(field)
            if value is None:
                if field in numeric_values:
                    numeric_values.pop(field)
                    row_changed = True
            elif numeric_values.get(field) != value:
                numeric_values[field] = value
                row_changed = True
        if row_changed:
            row.numeric_values = numeric_values
            changed = True
    return changed


def populate_calculation_technology_field(version_id, calculation_id, field, username):
    if not isinstance(field, str) or field not in {"unit_power", "quantity_min"}:
        raise ValueError("Для формирования доступно только поле «Ред., МВт» или «мин.».")

    calculation = _calculation_query(version_id).filter_by(id=calculation_id).first()
    if calculation is None:
        raise ValueError("Расчет не найден для текущей версии базы данных.")
    latest_calculation = get_latest_calculation(version_id)
    if latest_calculation is None or latest_calculation.id != calculation.id:
        raise ValueError("Автоматическое формирование доступно только для последнего расчета.")

    source_values = {
        selection: values["numeric_values"].get(field)
        for selection, values in _automatic_technology_values(version_id).items()
    }

    values = {}
    for row in calculation.technologies:
        key = _automatic_technology_selection(row)
        value = source_values.get(key)
        old_values = row.numeric_values or {}
        numeric_values = dict(old_values)
        if value is None:
            numeric_values.pop(field, None)
            values[str(row.id)] = ""
        else:
            numeric_values[field] = value
            values[str(row.id)] = _decimal_text(Decimal(str(value)))
        row.numeric_values = numeric_values
        row.modified_by = username
        label = dict(TECHNOLOGY_COLUMNS)[field]
        queue_rational_change(
            username, "Автоматически заполнено значение технологии",
            before={label: old_values[field]} if field in old_values else {},
            after={label: numeric_values[field]} if field in numeric_values else {},
            version_id=version_id, entity_id=row.id,
            context=f"Расчет №{calculation.number}; технология {row.id}",
        )

    db.session.commit()
    return values


def _thermal_equipment_family_members(calculation, row, version_id):
    if getattr(row, "equipment_group_type_id", None) is None:
        return [row]

    equipment_group_ids = {
        item.equipment_group_type_id
        for item in calculation.technologies
        if getattr(item, "equipment_group_type_id", None) is not None
    }
    equipment_groups = filter_by_explicit_db_version(
        EquipmentGroupType.query, EquipmentGroupType, version_id
    ).filter(EquipmentGroupType.id.in_(equipment_group_ids)).all()
    groups_by_id = {group.id: group for group in equipment_groups}
    source_group = groups_by_id.get(row.equipment_group_type_id)
    if (
        source_group is None
        or _normalized_technology_name(
            source_group.station_type.name if source_group.station_type else ""
        ) != "тэс"
    ):
        return [row]

    from app.generation.services.lcoe_calculation_parameters import _lcoe_equipment_group_family

    family = _lcoe_equipment_group_family(source_group.name)
    availability = _thermal_group_availability_key(source_group)
    if family is None or availability is None or row.fuel_category not in {"gas", "coal", "other"}:
        return [row]

    return [
        item for item in calculation.technologies
        if item.energy_zone_id == row.energy_zone_id
        and item.fuel_category == row.fuel_category
        and getattr(item, "planned_station_id", None) == getattr(row, "planned_station_id", None)
        and getattr(item, "equipment_group_type_id", None) in groups_by_id
        and _normalized_technology_name(
            groups_by_id[item.equipment_group_type_id].station_type.name
            if groups_by_id[item.equipment_group_type_id].station_type else ""
        ) == "тэс"
        and _lcoe_equipment_group_family(groups_by_id[item.equipment_group_type_id].name) == family
        and _thermal_group_availability_key(
            groups_by_id[item.equipment_group_type_id]
        ) == availability
    ] or [row]


def save_calculation_table_cell(version_id, calculation_id, table, row_id, field, raw_value, username):
    calculation = _calculation_query(version_id).filter_by(id=calculation_id).first()
    if calculation is None:
        raise ValueError("Расчет не найден для текущей версии базы данных.")
    if not isinstance(table, str) or not isinstance(field, str):
        raise ValueError("Некорректное поле таблицы.")
    try:
        row_id = int(row_id)
    except (TypeError, ValueError):
        raise ValueError("Некорректная строка таблицы.") from None

    if table == "functional":
        row = next((item for item in calculation.functionals if item.id == row_id), None)
        if row is None:
            raise ValueError("Функционал не найден в этом расчете.")
        if field == "maximum":
            row.maximum = _parse_table_decimal(raw_value, "Предельное значение")
        elif field == "status":
            status = _parse_table_decimal(raw_value, "Статус", nonnegative=True)
            if status not in (Decimal("0"), Decimal("1")):
                raise ValueError("Статус должен быть равен 0 или 1.")
            row.status = int(status)
        else:
            raise ValueError("Это поле функционала нельзя редактировать.")
        saved_value = str(row.status) if field == "status" else (
            _decimal_text(row.maximum) if field == "maximum" else getattr(row, field)
        )
    elif table == "zone":
        row = next((item for item in calculation.zones if item.id == row_id), None)
        if row is None:
            raise ValueError("Энергозона не найдена в этом расчете.")
        zone_fields = {
            "damage_price": "Цена ущерба",
            "slope": "Кнакл.",
            "forward_limit": "МДП(пр)",
            "reverse_limit": "МДП(обр)",
        }
        label = zone_fields.get(field)
        if label is None:
            raise ValueError("Это поле энергозоны нельзя редактировать.")
        value = _parse_table_decimal(raw_value, label, nonnegative=True)
        setattr(row, field, value)
        saved_value = _decimal_text(getattr(row, field))
    elif table == "transfer_cell":
        row = next((
            cell for section in calculation.transfer_sections for cell in section.cells if cell.id == row_id
        ), None)
        if row is None or field != "membership":
            raise ValueError("Ячейка матрицы МСК не найдена или недоступна для редактирования.")
        membership = _parse_table_decimal(raw_value, "Матрица МСК", nonnegative=True)
        if membership not in (Decimal("0"), Decimal("1")):
            raise ValueError("В матрице МСК допускаются только 0 и 1.")
        row.membership = int(membership)
        saved_value = str(row.membership)
    elif table == "technology":
        row = next((item for item in calculation.technologies if item.id == row_id), None)
        if row is None:
            raise ValueError("Технология не найдена в этом расчете.")
        if field in {"technology_number", "unit_power", "minimum_power", "quantity_min", "quantity_mod"}:
            raise ValueError("Это поле технологии заполняется автоматически и недоступно для редактирования.")
        if field in {key for key, _ in TECHNOLOGY_COLUMNS}:
            co2_fields = {"co2_per_fuel", "co2_per_energy"}
            target_rows = (
                [row] if field in co2_fields
                else _thermal_equipment_family_members(calculation, row, version_id)
            )
            if field == "modernization_cost":
                equipment_group_ids = {
                    target.equipment_group_type_id
                    for target in target_rows
                    if target.equipment_group_type_id is not None
                }
                equipment_groups = (
                    filter_by_explicit_db_version(
                        EquipmentGroupType.query, EquipmentGroupType, version_id,
                    ).filter(EquipmentGroupType.id.in_(equipment_group_ids)).all()
                    if equipment_group_ids else []
                )
                closed_group_ids = _closed_equipment_group_ids(equipment_groups, version_id)
                type_names = _technology_type_names(version_id, target_rows)
                for target in target_rows:
                    if (target.numeric_values or {}).get("modernization_cost_manual"):
                        continue
                    technology_type_name = _lcoe_technology_type_name(
                        target,
                        type_names.get(target.technology_type_id, ""),
                    )
                    if _technology_row_has_zero_capital_and_modernization_cost(
                        target, technology_type_name, closed_group_ids,
                    ):
                        raise ValueError(
                            "Затраты на модернизацию для этой технологии заполняются автоматически."
                        )
            if raw_value in (None, ""):
                field_value = None
                saved_value = ""
            else:
                value = _parse_table_decimal(
                    raw_value,
                    dict(TECHNOLOGY_COLUMNS)[field],
                    nonnegative=field in {"capital_cost", "modernization_cost", "co2_per_fuel", "co2_per_energy"},
                )
                if field in co2_fields and value != value.to_integral_value():
                    raise ValueError("Значение эмиссии CO2 должно быть целым числом.")
                field_value = float(value)
                saved_value = _decimal_text(Decimal(str(field_value)))

            for target_row in target_rows:
                old_values = target_row.numeric_values or {}
                numeric_values = dict(old_values)
                numeric_values[field] = field_value
                if field == "capital_cost":
                    numeric_values["capital_cost_manual"] = True
                    numeric_values.pop("capital_cost_from_tep", None)
                    numeric_values.pop("capital_cost_from_prospective_place", None)
                    if not numeric_values.get("modernization_cost_manual"):
                        numeric_values.pop("modernization_cost", None)
                elif field == "modernization_cost":
                    numeric_values["modernization_cost_manual"] = True
                elif field in {
                    "fixed_cost", "fuel_cost_winter", "fuel_cost_summer", *CAPACITY_FACTOR_FIELDS,
                    *co2_fields,
                }:
                    numeric_values[f"{field}_manual"] = True
                target_row.numeric_values = numeric_values
                target_row.modified_by = username
                # Основное изменение выбранной ячейки описывает маршрут; здесь фиксируем побочные изменения.
                labels = dict(TECHNOLOGY_COLUMNS)
                queue_rational_change(
                    username, "Изменены связанные параметры технологии",
                    before={labels.get(key, key): value for key, value in old_values.items()
                            if target_row is not row or key != field},
                    after={labels.get(key, key): value for key, value in numeric_values.items()
                           if target_row is not row or key != field},
                    version_id=version_id, entity_id=target_row.id,
                    context=f"Расчет №{calculation.number}; технология {target_row.id}; исходная строка {row_id}",
                )
        else:
            raise ValueError("Это поле технологии нельзя редактировать.")
    else:
        raise ValueError("Неизвестная таблица расчета.")

    row.modified_by = username
    db.session.commit()
    db.session.refresh(row)
    return saved_value


def save_calculation_parameters(version_id, calculation_id, form, username):
    calculation = _calculation_query(version_id).filter_by(id=calculation_id).first()
    if calculation is None:
        raise ValueError("Расчет не найден для текущей версии базы данных.")
    values = parse_parameter_values(form)
    _store_values(calculation, values, username)
    db.session.commit()
    return calculation


def create_calculation(version_id, username):
    previous = get_latest_calculation(version_id)
    if previous is None:
        previous = ensure_calculation(version_id)
    _ensure_editable_tables(previous, version_id, username)
    values = {key: Decimal(value) for key, value in _parameter_values(previous).items()}
    values.update({
        key: Decimal(value)
        for key, value in _technology_cost_factor_values(previous).items()
    })
    next_number = db.session.query(func.max(RationalStructureCalculation.number)).filter(
        _version_filter(version_id)
    ).scalar() or 0
    calculation = RationalStructureCalculation(
        number=next_number + 1,
        calculation_date=date.today(),
        database_version_id=version_id,
        created_by=username,
    )
    db.session.add(calculation)
    db.session.flush()
    _store_values(calculation, values, username)
    _store_functionals(calculation, [
        {
            "number": row.functional_number,
            "name": row.name,
            "unit": row.unit,
            "maximum": row.maximum,
            "status": row.status,
        }
        for row in previous.functionals
    ], username)
    _store_zones(calculation, [
        {
            "zone_number": row.zone_number,
            "damage_price": row.damage_price,
            "slope": row.slope,
            "forward_limit": row.forward_limit,
            "reverse_limit": row.reverse_limit,
        }
        for row in previous.zones
    ], username)
    _store_transfer_sections(calculation, [
        {
            "name": section.name,
            "source_row": section.source_row,
            "cells": [
                {"energy_zone_id": cell.energy_zone_id, "membership": cell.membership}
                for cell in section.cells
            ],
        }
        for section in previous.transfer_sections
    ], username)
    db.session.commit()
    return calculation
