from sqlalchemy import func, and_, literal, case, or_
from app.extensions import db
from app.generation.models.station.station_model import Station
from app.generation.models.machine.machine_model import Machine
from app.generation.models.machine.machine_power_model import MachinePower
from app.generation.models.pgu_machine.pgu_machine_model import PGUMachine
from app.generation.models.pgu_machine.pgu_machine_power_model import PGUMachinePower
from app.generation.models.machine.machine_fuel_model import MachineFuel
from app.generation.models.machine.machine_tes_type_model import MachineTesType
from app.refdata.models.energy_systems.regional_energy_system_model import RegionalEnergySystem
from app.refdata.models.energy_systems.union_energy_system_model import UnionEnergySystem
from app.refdata.models.energy_systems.energy_system_type_model import EnergySystemType
from app.refdata.models.fuels.fuel_model import Fuel
from app.refdata.models.fuels.fuel_type_model import FuelType
from app.refdata.models.refdata_for_stations.machine.tes_machine_type_model import TesMachineType
from app.refdata.models.refdata_for_stations.machine.tes_type_model import TesType
from app.refdata.models.energy_systems.energy_unit_model import EnergyUnit
from app.refdata.models.territories.regional_district_model import RegionalDistrict
from app.generation.services.station_services.aggregation_cache import cache_aggregation
from app.common.services.get_services.stations.tes_type_get_services import (
    get_unknown_tes_type_id,
)
from app.common.services.database_version_filter import filter_by_db_version, get_current_db_version_id


@cache_aggregation
def get_full_aggregation_rows(start_year, end_year, station_ids, filters=None):
    if filters is None:
        filters = {}

    unknown_tes_type_id = get_unknown_tes_type_id()
    unknown_literal = literal(unknown_tes_type_id)
    tes_type_base_expr = case(
        (TesType.id == 0, unknown_literal),
        else_=func.coalesce(TesType.id, unknown_literal),
    )

    def _labeled_tes_type_expr():
        return tes_type_base_expr.label("tes_type_id")

    current_version_id = get_current_db_version_id()

    def _version_cond(model_cls):
        """
        Условие по database_version_id для join'ов:
        - если версия выбрана -> только эта версия
        - если версия не выбрана -> только NULL
        """
        if not hasattr(model_cls, "database_version_id"):
            return literal(True)
        if current_version_id is None:
            return model_cls.database_version_id.is_(None)
        return model_cls.database_version_id == current_version_id

    def _version_cond_power(model_cls):
        """
        Условие для MachinePower/PGUMachinePower: версия или NULL.
        Родитель (Machine) уже отфильтрован по версии, поэтому NULL в дочерней
        таблице считаем legacy-данными той же версии.
        """
        if not hasattr(model_cls, "database_version_id"):
            return literal(True)
        if current_version_id is None:
            return model_cls.database_version_id.is_(None)
        return or_(
            model_cls.database_version_id == current_version_id,
            model_cls.database_version_id.is_(None),
        )

    # ---------------- Обычные агрегаты (машины) ----------------
    # Разделяем выборку на 2 части:
    # 1) электростанции с прямой связью с РЭС (Station.id_regional_energy_system IS NOT NULL)
    # 2) Остальные электростанции – через субъект РФ, как в старой логике

    # Связываем годовые данные непосредственно с MachinePower по агрегату и году:
    # через Machine.id PostgreSQL может выбрать повторный перебор всего года.
    # 1) Прямая связь электростанции с РЭС
    query_direct = (
        db.session.query(
            EnergySystemType.id.label("energy_system_type_id"),
            UnionEnergySystem.id.label("union_energy_system_id"),
            RegionalEnergySystem.id.label("regional_energy_system_id"),
            RegionalDistrict.id.label("regional_district_id"),
            RegionalDistrict.name.label("regional_district_name"),
            UnionEnergySystem.name.label("union_energy_system_name"),
            RegionalEnergySystem.name.label("regional_energy_system_name"),
            EnergyUnit.name.label("energy_unit_name"),
            RegionalDistrict.id_federal_district.label("federal_district_id"),
            RegionalDistrict.id_synchronous_area.label("synchronous_area_id"),
            Station.id_energy_unit.label("energy_unit_id"),
            Station.id_station_type.label("station_type_id"),
            _labeled_tes_type_expr(),
            TesMachineType.id.label("tes_machine_type_id"),
            FuelType.id.label("fuel_type_id"),
            MachinePower.year_number.label("year"),
            func.sum(MachinePower.p_ust).label("p_ust"),
            func.sum(MachinePower.p_ogr).label("p_ogr"),
            func.sum(MachinePower.p_rasp).label("p_rasp"),
        )
        .select_from(MachinePower)
        .join(Machine, and_(Machine.id == MachinePower.id_machine, _version_cond(Machine)))
        .join(Station, and_(Station.id == Machine.id_station, _version_cond(Station)))
        .outerjoin(
            MachineTesType,
            and_(
                MachineTesType.id_machine == MachinePower.id_machine,
                MachineTesType.year_number == MachinePower.year_number,
                _version_cond(MachineTesType),
            ),
        )
        .outerjoin(TesType, and_(TesType.id == MachineTesType.id_tes_type, _version_cond(TesType)))
        .outerjoin(TesMachineType, and_(TesMachineType.id == Machine.id_tes_machine_type, _version_cond(TesMachineType)))
        .outerjoin(
            MachineFuel,
            and_(
                MachineFuel.id_machine == MachinePower.id_machine,
                MachineFuel.year_number == MachinePower.year_number,
                _version_cond(MachineFuel),
            ),
        )
        .outerjoin(Fuel, and_(Fuel.id == MachineFuel.id_fuel, _version_cond(Fuel)))
        .outerjoin(FuelType, and_(FuelType.id == Fuel.id_fuel_type, _version_cond(FuelType)))
        # Территориальная иерархия (субъект РФ можем взять, если есть)
        .outerjoin(Station.regional_district)
        .outerjoin(EnergyUnit, EnergyUnit.id == Station.id_energy_unit)
        # Иерархия РЭС/ОЭС/типов энергосистем по прямой связи
        .join(RegionalEnergySystem, RegionalEnergySystem.id == Station.id_regional_energy_system)
        .join(UnionEnergySystem, UnionEnergySystem.id == RegionalEnergySystem.id_union_energy_system)
        .join(EnergySystemType, EnergySystemType.id == UnionEnergySystem.id_energy_system_type)
        .filter(
            Station.id.in_(station_ids),
            Station.id_regional_energy_system.isnot(None),
            Machine.is_archived.isnot(True),
            MachinePower.year_number.between(start_year, end_year),
            _version_cond_power(MachinePower),
        )
    )

    # Фильтрация по текущей версии БД.
    # Региональные справочники (РЭС, ОЭС, типы) не фильтруем – они общие,
    # Station.id_regional_energy_system ссылается на них независимо от версии.
    query_direct = filter_by_db_version(query_direct, Station)

    # 2) Связь через субъект РФ (fallback для станций без прямой РЭС)
    query_via_district = (
        db.session.query(
            EnergySystemType.id.label("energy_system_type_id"),
            UnionEnergySystem.id.label("union_energy_system_id"),
            RegionalEnergySystem.id.label("regional_energy_system_id"),
            RegionalDistrict.id.label("regional_district_id"),
            RegionalDistrict.name.label("regional_district_name"),
            UnionEnergySystem.name.label("union_energy_system_name"),
            RegionalEnergySystem.name.label("regional_energy_system_name"),
            EnergyUnit.name.label("energy_unit_name"),
            RegionalDistrict.id_federal_district.label("federal_district_id"),
            RegionalDistrict.id_synchronous_area.label("synchronous_area_id"),
            Station.id_energy_unit.label("energy_unit_id"),
            Station.id_station_type.label("station_type_id"),
            _labeled_tes_type_expr(),
            TesMachineType.id.label("tes_machine_type_id"),
            FuelType.id.label("fuel_type_id"),
            MachinePower.year_number.label("year"),
            func.sum(MachinePower.p_ust).label("p_ust"),
            func.sum(MachinePower.p_ogr).label("p_ogr"),
            func.sum(MachinePower.p_rasp).label("p_rasp"),
        )
        .select_from(MachinePower)
        .join(Machine, and_(Machine.id == MachinePower.id_machine, _version_cond(Machine)))
        .join(Station, and_(Station.id == Machine.id_station, _version_cond(Station)))
        .outerjoin(
            MachineTesType,
            and_(
                MachineTesType.id_machine == MachinePower.id_machine,
                MachineTesType.year_number == MachinePower.year_number,
                _version_cond(MachineTesType),
            ),
        )
        .outerjoin(TesType, and_(TesType.id == MachineTesType.id_tes_type, _version_cond(TesType)))
        .outerjoin(TesMachineType, and_(TesMachineType.id == Machine.id_tes_machine_type, _version_cond(TesMachineType)))
        .outerjoin(
            MachineFuel,
            and_(
                MachineFuel.id_machine == MachinePower.id_machine,
                MachineFuel.year_number == MachinePower.year_number,
                _version_cond(MachineFuel),
            ),
        )
        .outerjoin(Fuel, and_(Fuel.id == MachineFuel.id_fuel, _version_cond(Fuel)))
        .outerjoin(FuelType, and_(FuelType.id == Fuel.id_fuel_type, _version_cond(FuelType)))
        # Старый путь: через субъект РФ и M2M связь с РЭС
        .join(Station.regional_district)
        .outerjoin(EnergyUnit, EnergyUnit.id == Station.id_energy_unit)
        .join(RegionalDistrict.regional_energy_systems)
        .join(RegionalEnergySystem.union_energy_system)
        .join(UnionEnergySystem.energy_system_type)
        .filter(
            Station.id.in_(station_ids),
            Station.id_regional_energy_system.is_(None),
            Machine.is_archived.isnot(True),
            MachinePower.year_number.between(start_year, end_year),
            _version_cond_power(MachinePower),
        )
    )

    # Фильтрация по текущей версии БД (территориальные справочники не фильтруем – см. query_direct)
    query_via_district = filter_by_db_version(query_via_district, Station)

    tes_machine_type_ids = filters.get("tes_machine_type_filter") or []
    pgu_type_ids = filters.get("pgu_tes_machine_type_filter") or []
    has_tes_machine_type_filter = bool(tes_machine_type_ids)
    has_pgu_type_filter = bool(pgu_type_ids)
    component_only_filter = has_pgu_type_filter
    selected_pgu_component = PGUMachine.id_pgu_tes_machine_type.in_(pgu_type_ids)

    # Если у ПГУ есть мощность компонентов за этот год, используем ее вместо
    # мощности родительской машины, чтобы не удваивать установленную мощность.
    pgu_component_power_exists = (
        db.session.query(PGUMachinePower.id)
        .join(PGUMachine, PGUMachine.id == PGUMachinePower.id_pgu_machine)
        .filter(
            PGUMachine.id_parent_machine == Machine.id,
            PGUMachinePower.year_number == MachinePower.year_number,
            PGUMachinePower.p_ust.isnot(None),
            _version_cond(PGUMachine),
            _version_cond_power(PGUMachinePower),
        )
        .exists()
    )
    if has_tes_machine_type_filter:
        if has_pgu_type_filter:
            parent_has_selected_component = Machine.pgu_submachines.any(
                selected_pgu_component
            )
            has_no_components = ~Machine.pgu_submachines.any()
            selected_machine_or_matching_parent = or_(
                has_no_components, parent_has_selected_component
            )
            query_direct = query_direct.filter(selected_machine_or_matching_parent)
            query_via_district = query_via_district.filter(selected_machine_or_matching_parent)
    else:
        query_direct = query_direct.filter(~pgu_component_power_exists)
        query_via_district = query_via_district.filter(~pgu_component_power_exists)

    # Рогр и Ррасп у компонентов не хранятся, поэтому берем эти значения из родительской машины.
    parent_power_by_year = (
        db.session.query(
            MachinePower.id_machine.label("machine_id"),
            MachinePower.year_number.label("year"),
            func.sum(MachinePower.p_ogr).label("p_ogr"),
            func.sum(MachinePower.p_rasp).label("p_rasp"),
        )
        .filter(_version_cond_power(MachinePower))
        .group_by(MachinePower.id_machine, MachinePower.year_number)
        .subquery()
    )

    # Компоненты ПГУ хранят мощность отдельно от родительской машины.
    # Привязываем их к той же территориальной иерархии и фильтрам, что и обычные агрегаты.
    def _build_pgu_query(via_district):
        query = (
            db.session.query(
                EnergySystemType.id.label("energy_system_type_id"),
                UnionEnergySystem.id.label("union_energy_system_id"),
                RegionalEnergySystem.id.label("regional_energy_system_id"),
                RegionalDistrict.id.label("regional_district_id"),
                RegionalDistrict.name.label("regional_district_name"),
                UnionEnergySystem.name.label("union_energy_system_name"),
                RegionalEnergySystem.name.label("regional_energy_system_name"),
                EnergyUnit.name.label("energy_unit_name"),
                RegionalDistrict.id_federal_district.label("federal_district_id"),
                RegionalDistrict.id_synchronous_area.label("synchronous_area_id"),
                Station.id_energy_unit.label("energy_unit_id"),
                Station.id_station_type.label("station_type_id"),
                _labeled_tes_type_expr(),
                TesMachineType.id.label("tes_machine_type_id"),
                FuelType.id.label("fuel_type_id"),
                PGUMachinePower.year_number.label("year"),
                func.sum(PGUMachinePower.p_ust).label("p_ust"),
                (
                    literal(None)
                    if component_only_filter
                    else func.max(parent_power_by_year.c.p_ogr)
                ).label("p_ogr"),
                (
                    literal(None)
                    if component_only_filter
                    else func.max(parent_power_by_year.c.p_rasp)
                ).label("p_rasp"),            )
            .select_from(PGUMachinePower)
            .join(
                PGUMachine,
                and_(
                    PGUMachine.id == PGUMachinePower.id_pgu_machine,
                    _version_cond(PGUMachine),
                ),
            )
            .join(Machine, and_(Machine.id == PGUMachine.id_parent_machine, _version_cond(Machine)))
            .join(Station, and_(Station.id == Machine.id_station, _version_cond(Station)))
            .outerjoin(
                parent_power_by_year,
                and_(
                    parent_power_by_year.c.machine_id == Machine.id,
                    parent_power_by_year.c.year == PGUMachinePower.year_number,
                ),
            )
            .outerjoin(EnergyUnit, EnergyUnit.id == Station.id_energy_unit)
            .outerjoin(
                MachineTesType,
                and_(
                    MachineTesType.id_machine == Machine.id,
                    MachineTesType.year_number == PGUMachinePower.year_number,
                    _version_cond(MachineTesType),
                ),
            )
            .outerjoin(TesType, and_(TesType.id == MachineTesType.id_tes_type, _version_cond(TesType)))
            .outerjoin(TesMachineType, and_(TesMachineType.id == Machine.id_tes_machine_type, _version_cond(TesMachineType)))
            .outerjoin(
                MachineFuel,
                and_(
                    MachineFuel.id_machine == Machine.id,
                    MachineFuel.year_number == PGUMachinePower.year_number,
                    _version_cond(MachineFuel),
                ),
            )
            .outerjoin(Fuel, and_(Fuel.id == MachineFuel.id_fuel, _version_cond(Fuel)))
            .outerjoin(FuelType, and_(FuelType.id == Fuel.id_fuel_type, _version_cond(FuelType)))
            .filter(
                Station.id.in_(station_ids),
                Machine.is_archived.isnot(True),
                PGUMachinePower.year_number.between(start_year, end_year),
                PGUMachinePower.p_ust.isnot(None),
                _version_cond_power(PGUMachinePower),
            )
        )
        if via_district:
            query = (
                query.join(Station.regional_district)
                .join(RegionalDistrict.regional_energy_systems)
                .join(RegionalEnergySystem.union_energy_system)
                .join(UnionEnergySystem.energy_system_type)
                .filter(Station.id_regional_energy_system.is_(None))
            )
        else:
            query = (
                query.outerjoin(Station.regional_district)
                .join(RegionalEnergySystem, RegionalEnergySystem.id == Station.id_regional_energy_system)
                .join(UnionEnergySystem, UnionEnergySystem.id == RegionalEnergySystem.id_union_energy_system)
                .join(EnergySystemType, EnergySystemType.id == UnionEnergySystem.id_energy_system_type)
                .filter(Station.id_regional_energy_system.isnot(None))
            )
        return filter_by_db_version(query, Station)

    query_pgu_direct = _build_pgu_query(via_district=False)
    query_pgu_via_district = _build_pgu_query(via_district=True)
    if has_tes_machine_type_filter:
        if has_pgu_type_filter:
            selected_parent_type = Machine.id_tes_machine_type.in_(tes_machine_type_ids)
            query_pgu_direct = query_pgu_direct.filter(~selected_parent_type)
            query_pgu_via_district = query_pgu_via_district.filter(~selected_parent_type)
        else:
            query_pgu_direct = query_pgu_direct.filter(literal(False))
            query_pgu_via_district = query_pgu_via_district.filter(literal(False))
    aggregation_queries = [query_direct, query_via_district, query_pgu_direct, query_pgu_via_district]

    # Apply component type and parent type filters independently to avoid counting both.
    if filters.get("tes_type_filter"):
        aggregation_queries = [q.filter(TesType.id.in_(filters["tes_type_filter"])) for q in aggregation_queries]

    if has_tes_machine_type_filter:
        machine_type_cond = Machine.id_tes_machine_type.in_(tes_machine_type_ids)
        aggregation_queries[0] = aggregation_queries[0].filter(machine_type_cond)
        aggregation_queries[1] = aggregation_queries[1].filter(machine_type_cond)

    if has_pgu_type_filter:
        pgu_type_cond = PGUMachine.id_pgu_tes_machine_type.in_(pgu_type_ids)
        aggregation_queries[2] = aggregation_queries[2].filter(pgu_type_cond)
        aggregation_queries[3] = aggregation_queries[3].filter(pgu_type_cond)

    if filters.get("fuel_type_filter"):
        aggregation_queries = [q.filter(FuelType.id.in_(filters["fuel_type_filter"])) for q in aggregation_queries]

    if filters.get("condition_type_filter"):
        aggregation_queries = [q.filter(Machine.id_condition_type == filters["condition_type_filter"]) for q in aggregation_queries]

    from app.generation.services.station_services.filters_services import (
        build_machine_note_search_condition,
    )

    note_cond = build_machine_note_search_condition(
        Machine, PGUMachine, filters.get("note_filter")
    )
    if note_cond is not None:
        aggregation_queries = [q.filter(note_cond) for q in aggregation_queries]

    if filters.get("machines_without_equipment_group"):
        from app.generation.services.station_services.filters_services import (
            build_machines_without_equipment_group_filter,
        )

        without_group = build_machines_without_equipment_group_filter(Machine)
        aggregation_queries = [q.filter(without_group) for q in aggregation_queries]

    from app.generation.services.station_services.filters_services import (
        build_date_commission_filter,
        build_date_exploitation_filter,
        build_date_decompressing_filter,
        build_date_modernization_filter,
        build_date_modernization_no_power_filter,
        build_relabing_outcome_filter,
    )
    date_filter_builders = (
        build_date_commission_filter,
        build_date_exploitation_filter,
        build_date_decompressing_filter,
        build_date_modernization_filter,
        build_date_modernization_no_power_filter,
        build_relabing_outcome_filter,
    )
    for build_fn in date_filter_builders:
        cond = build_fn(Machine, filters)
        pgu_cond = build_fn(PGUMachine, filters)

        if has_tes_machine_type_filter and has_pgu_type_filter:
            selected_pgu_matches = (
                Machine.pgu_submachines.any(and_(selected_pgu_component, pgu_cond))
                if pgu_cond is not None
                else None
            )
            parent_cond = cond
            if selected_pgu_matches is not None:
                parent_cond = (
                    or_(cond, selected_pgu_matches)
                    if cond is not None
                    else selected_pgu_matches
                )
            if parent_cond is not None:
                aggregation_queries[0] = aggregation_queries[0].filter(parent_cond)
                aggregation_queries[1] = aggregation_queries[1].filter(parent_cond)
        else:
            if cond is not None:
                aggregation_queries[0] = aggregation_queries[0].filter(cond)
                aggregation_queries[1] = aggregation_queries[1].filter(cond)
        if pgu_cond is not None:
            aggregation_queries[2] = aggregation_queries[2].filter(pgu_cond)
            aggregation_queries[3] = aggregation_queries[3].filter(pgu_cond)

    # Проверка топлива (должно совпадать с логикой station_list):
    # показываем строки только для "проблемных" агрегатов:
    # - fuel_so пустое, но топливо по годам задано, ИЛИ
    # - fuel_so заполнено, но не совпадает с топливом по годам (по строке/году).
    if filters.get("fuel_check"):
        current_version_id = get_current_db_version_id()
        if current_version_id is not None:
            mf_version_cond = MachineFuel.database_version_id == current_version_id
        else:
            mf_version_cond = MachineFuel.database_version_id.is_(None)

        fuel_so_missing = or_(
            Machine.fuel_so.is_(None),
            func.trim(Machine.fuel_so) == "",
            func.lower(func.trim(Machine.fuel_so)) == "не указано",
        )

        fuel_type_valid = and_(
            FuelType.id.isnot(None),
            func.lower(FuelType.name) != "не указано",
        )
        # "Мягкое" сравнение (fuel_so может содержать несколько видов топлива)
        match_row_fuel = func.strpos(
            func.lower(func.coalesce(Machine.fuel_so, "")),
            func.lower(FuelType.name),
        ) > 0

        fuel_check_cond = and_(
            mf_version_cond,
            fuel_type_valid,
            or_(fuel_so_missing, ~match_row_fuel),
        )
        aggregation_queries = [q.filter(fuel_check_cond) for q in aggregation_queries]

    # Применяем фильтры по электростанции
    if filters.get("station_type_filter"):
        station_type_cond = Station.id_station_type.in_(filters["station_type_filter"])
        aggregation_queries = [q.filter(station_type_cond) for q in aggregation_queries]

    if filters.get("station_name_filter"):
        name_filter = f"%{filters['station_name_filter']}%"
        station_name_cond = Station.name.ilike(name_filter)
        aggregation_queries = [q.filter(station_name_cond) for q in aggregation_queries]

    from app.generation.services.station_services.filters_services import apply_external_code_sql_filter
    aggregation_queries = [
        apply_external_code_sql_filter(query, filters) for query in aggregation_queries
    ]

    if filters.get("gen_company_filter"):
        from app.refdata.models.gen_companies.gen_company_model import GenCompany

        name_filter = f"%{filters['gen_company_filter']}%"
        aggregation_queries = [
            query.join(Machine.gen_company).filter(GenCompany.name.ilike(name_filter))
            for query in aggregation_queries
        ]

    group_columns = (
        EnergySystemType.id,
        UnionEnergySystem.id,
        RegionalEnergySystem.id,
        RegionalDistrict.id,
        RegionalDistrict.name,
        UnionEnergySystem.name,
        RegionalEnergySystem.name,
        EnergyUnit.name,
        RegionalDistrict.id_federal_district,
        RegionalDistrict.id_synchronous_area,
        Station.id_energy_unit,
        Station.id_station_type,
        tes_type_base_expr,
        TesMachineType.id,
        FuelType.id,
    )

    def _aggregate_rows(query, year_column):
        return query.group_by(*group_columns, year_column).all()

    rows_direct = _aggregate_rows(aggregation_queries[0], MachinePower.year_number)
    rows_via_district = _aggregate_rows(aggregation_queries[1], MachinePower.year_number)
    rows_pgu_direct = _aggregate_rows(aggregation_queries[2], PGUMachinePower.year_number)
    rows_pgu_via_district = _aggregate_rows(aggregation_queries[3], PGUMachinePower.year_number)

    return rows_direct + rows_via_district + rows_pgu_direct + rows_pgu_via_district
