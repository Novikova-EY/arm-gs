"""SQL aggregation preserves machine/year joins on both territorial paths."""
from decimal import Decimal

import pytest
from flask import g
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

import app.ecology.models  # noqa: F401
import app.economics.models  # noqa: F401
import app.electrical_intensity.models  # noqa: F401
import app.energy_consumption.models  # noqa: F401
import app.power_demand.models  # noqa: F401
import app.territories.models  # noqa: F401
from app.extensions import db
from app.generation.services.station_services.aggregation_station_services import aggregation_rows as service
from app.refdata.models.energy_systems.regional_district_regional_energy_system_model import (
    regional_district_regional_energy_system,
)
from app.refdata.models.refdata_for_stations.machine.pgu_tes_machine_type_model import (
    PGUTesMachineType,
)


@pytest.fixture
def aggregation_db(app, monkeypatch):
    models = (
        service.Station, service.Machine, service.MachinePower,
        service.PGUMachine, service.PGUMachinePower,
        service.MachineFuel, service.MachineTesType, service.TesType,
        service.TesMachineType, PGUTesMachineType, service.Fuel, service.FuelType,
        service.EnergySystemType, service.UnionEnergySystem,
        service.RegionalEnergySystem, service.RegionalDistrict, service.EnergyUnit,
    )
    engine = create_engine("sqlite://", execution_options={
        "schema_translate_map": {table.schema: None for table in db.metadata.tables.values()}
    })
    for model in models:
        model.__table__.create(engine)
    regional_district_regional_energy_system.create(engine)
    session = scoped_session(sessionmaker(bind=engine))
    monkeypatch.setattr(db, "session", session)
    monkeypatch.setattr(service, "get_unknown_tes_type_id", lambda: 99)
    with app.app_context():
        yield session, engine
    session.remove()
    engine.dispose()


@pytest.mark.parametrize("direct", [True, False])
@pytest.mark.parametrize("version", [None, 7])
def test_aggregation_matches_machine_year_version_and_territory(aggregation_db, direct, version):
    session, engine = aggregation_db
    g.current_db_version = version

    def insert(model, **values):
        session.execute(model.__table__.insert().values(**values))

    insert(service.EnergySystemType, id=1, name="EES")
    insert(service.UnionEnergySystem, id=1, name="OES", id_energy_system_type=1)
    insert(service.RegionalEnergySystem, id=1, name="RES", name_full="RES", name_rp="RES",
           id_union_energy_system=1)
    insert(service.RegionalDistrict, id=1, name="District", name_full="District",
           name_rp="District", name_dp="District")
    session.execute(regional_district_regional_energy_system.insert().values(
        regional_district_id=1, regional_energy_system_id=1))
    insert(service.Station, id=1, external_code="station", name="Station",
           id_regional_district=1, id_regional_energy_system=1 if direct else None,
           id_station_type=1, database_version_id=version)
    for machine_id in (1, 2, 3):
        insert(service.Machine, id=machine_id, external_code=f"machine-{machine_id}",
               machine_name=f"Machine {machine_id}", machine_number=str(machine_id),
               id_station=1, database_version_id=version, is_archived=machine_id == 3)
    for value in (1, 2):
        insert(service.TesType, id=value, name=f"TES {value}", database_version_id=version)
        insert(service.FuelType, id=value, name=f"Fuel type {value}", database_version_id=version)
        insert(service.Fuel, id=value, name=f"Fuel {value}", id_fuel_type=value,
               database_version_id=version)
    for machine_id in (1, 2, 3):
        for year in (2025, 2026, 2027):
            # Machine 2 has no fuel/type: it must survive the outer joins.
            insert(service.MachinePower, id_machine=machine_id, year_number=year,
                   p_ust=machine_id * 10, p_ogr=1, p_rasp=machine_id * 10 - 1,
                   database_version_id=version)
            if machine_id != 2:
                value = 1 if year == 2026 else 2
                insert(service.MachineTesType, id_machine=machine_id, year_number=year,
                       id_tes_type=value, database_version_id=version)
                insert(service.MachineFuel, id_machine=machine_id, year_number=year,
                       id_fuel=value, database_version_id=version)
    # Legacy powers are included, but powers belonging to a different version are not.
    if version is not None:
        insert(service.MachinePower, id_machine=1, year_number=2026, p_ust=5,
               p_ogr=0, p_rasp=5, database_version_id=None)
    insert(service.MachinePower, id_machine=1, year_number=2026, p_ust=1000,
           database_version_id=8)
    session.commit()

    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    rows = service.get_full_aggregation_rows.__wrapped__(2026, 2027, [1])
    actual = {(r.year, r.tes_type_id, r.fuel_type_id): r.p_ust for r in rows}
    assert actual == {
        (2026, 1, 1): Decimal(15 if version is not None else 10),
        (2027, 2, 2): Decimal(10),
        (2026, 99, None): Decimal(20),
        (2027, 99, None): Decimal(20),
    }
    assert all(r.regional_energy_system_id == 1 and r.regional_district_id == 1 for r in rows)
    # The SQL shape matters: joining via Machine.id caused a 70-second nested loop.
    aggregation_sql = [sql for sql in statements if "sum(" in sql.lower()]
    assert len(aggregation_sql) == 4
    machine_power_sql = [
        sql for sql in aggregation_sql
        if "FROM main.gs_gen_machine_powers JOIN main.gs_gen_machines" in sql
    ]
    pgu_power_sql = [sql for sql in aggregation_sql if "sum(main.gs_gen_pgu_machine_powers." in sql]
    assert len(machine_power_sql) == 2
    assert len(pgu_power_sql) == 2
    for sql in machine_power_sql:
        for table in ("gs_gen_machine_tes_types", "gs_gen_machine_fuels"):
            assert f"{table}.id_machine = main.gs_gen_machine_powers.id_machine" in sql
    for sql in pgu_power_sql:
        assert "gs_gen_pgu_machines.id = main.gs_gen_pgu_machine_powers.id_pgu_machine" in sql

    filtered = service.get_full_aggregation_rows.__wrapped__(
        2026, 2027, [1], {"fuel_type_filter": [1], "tes_type_filter": [1]})
    assert len(filtered) == 1
    assert filtered[0].p_ust == actual[(2026, 1, 1)]
    assert service.get_full_aggregation_rows.__wrapped__(2026, 2027, []) == []


def test_pgu_component_power_replaces_parent_power_and_matches_commission_filter(aggregation_db):
    session, _ = aggregation_db
    g.current_db_version = 7

    def insert(model, **values):
        session.execute(model.__table__.insert().values(**values))

    insert(service.EnergySystemType, id=1, name="EES")
    insert(service.UnionEnergySystem, id=1, name="OES", id_energy_system_type=1)
    insert(service.RegionalEnergySystem, id=1, name="RES", name_full="RES", name_rp="RES",
           id_union_energy_system=1)
    insert(service.RegionalDistrict, id=1, name="District", name_full="District",
           name_rp="District", name_dp="District")
    session.execute(regional_district_regional_energy_system.insert().values(
        regional_district_id=1, regional_energy_system_id=1))
    insert(service.Station, id=1, external_code="station", name="Station",
           id_regional_district=1, id_regional_energy_system=1, id_station_type=1,
           database_version_id=7)
    insert(service.TesMachineType, id=8, name="ПГУ", database_version_id=7)
    insert(PGUTesMachineType, id=1, name="ГТ", database_version_id=7)
    insert(PGUTesMachineType, id=2, name="ПТ", database_version_id=7)
    insert(service.Machine, id=1, external_code="machine-1", machine_name="PGU",
           machine_number="1", id_station=1, id_tes_machine_type=8,
           database_version_id=7, is_archived=False)
    insert(service.MachinePower, id_machine=1, year_number=2016, p_ust=900,
           p_ogr=25, p_rasp=75, database_version_id=7)
    insert(service.PGUMachine, id=1, id_parent_machine=1, machine_name="GT-1",
           id_pgu_tes_machine_type=1, database_version_id=7,
           date_commission_year=2016, note="component marker")
    insert(service.PGUMachine, id=2, id_parent_machine=1, machine_name="GT-2",
           id_pgu_tes_machine_type=2, database_version_id=7,
           date_commission_year=2016, note="component marker")
    insert(service.PGUMachinePower, id_pgu_machine=1, year_number=2016, p_ust=120,
           database_version_id=7)
    insert(service.PGUMachinePower, id_pgu_machine=2, year_number=2016, p_ust=80,
           database_version_id=7)
    session.commit()

    from app.generation.services.station_services import station_services

    selected_station_ids = station_services.get_filtered_station_ids(
        {"date_commission_filter": [2016]}
    )
    assert selected_station_ids == [1]

    rows = service.get_full_aggregation_rows.__wrapped__(2016, 2016, selected_station_ids)
    assert sum((row.p_ust or Decimal(0)) for row in rows) == Decimal(200)
    assert sum((row.p_ogr or Decimal(0)) for row in rows) == Decimal(25)
    assert sum((row.p_rasp or Decimal(0)) for row in rows) == Decimal(75)

    filtered = service.get_full_aggregation_rows.__wrapped__(
        2016, 2016, selected_station_ids,
        {"date_commission_filter": [2016], "note_filter": "component marker"},
    )
    assert sum((row.p_ust or Decimal(0)) for row in filtered) == Decimal(200)
    assert sum((row.p_ogr or Decimal(0)) for row in filtered) == Decimal(25)
    assert sum((row.p_rasp or Decimal(0)) for row in filtered) == Decimal(75)

    from app.generation.services.station_services.aggregation_station_services.optimized_aggregation import (
        aggregate_all_at_once,
    )

    regional = aggregate_all_at_once(filtered)
    regional_pgu_rasp = regional[
        "aggregate_regional_districts_by_tes_machine_types"
    ]["aggregated"]["p_rasp"]
    assert regional_pgu_rasp[1][99][8][2016] == Decimal(75)

    from app.generation.services.station_services.station_services import (
        get_filtered_station_ids,
    )

    gt_filters = {"pgu_tes_machine_type_filter": [1]}
    assert get_filtered_station_ids(gt_filters) == [1]
    gt_rows = service.get_full_aggregation_rows.__wrapped__(
        2016, 2016, [1], gt_filters
    )
    assert sum((row.p_ust or Decimal(0)) for row in gt_rows) == Decimal(120)
    assert sum((row.p_ogr or Decimal(0)) for row in gt_rows) == Decimal(0)
    assert sum((row.p_rasp or Decimal(0)) for row in gt_rows) == Decimal(0)

    from app.generation.services.station_services.aggregation_station_services.aggregation_services_regional_districts import (
        aggregate_power_by_regional_districts,
    )

    gt_regional = aggregate_power_by_regional_districts(gt_rows)
    assert gt_regional["aggregated"]["p_ust"][1][2016] == Decimal(120)

    pgu_and_gt_filters = {
        "tes_machine_type_filter": [8],
        "pgu_tes_machine_type_filter": [1],
    }
    parent_rows = service.get_full_aggregation_rows.__wrapped__(
        2016, 2016, [1], pgu_and_gt_filters
    )
    assert sum((row.p_ust or Decimal(0)) for row in parent_rows) == Decimal(900)
    assert sum((row.p_ogr or Decimal(0)) for row in parent_rows) == Decimal(25)
    assert sum((row.p_rasp or Decimal(0)) for row in parent_rows) == Decimal(75)
    parent_regional = aggregate_power_by_regional_districts(parent_rows)
    assert parent_regional["aggregated"]["p_ust"][1][2016] == Decimal(900)


def test_gtu_and_pgu_component_filters_include_both_power_sources(aggregation_db):
    session, _ = aggregation_db
    g.current_db_version = 7

    def insert(model, **values):
        session.execute(model.__table__.insert().values(**values))

    insert(service.EnergySystemType, id=1, name="EES")
    insert(service.UnionEnergySystem, id=1, name="OES", id_energy_system_type=1)
    insert(service.RegionalEnergySystem, id=1, name="RES", name_full="RES", name_rp="RES",
           id_union_energy_system=1)
    insert(service.RegionalDistrict, id=1, name="District", name_full="District",
           name_rp="District", name_dp="District")
    session.execute(regional_district_regional_energy_system.insert().values(
        regional_district_id=1, regional_energy_system_id=1))
    insert(service.Station, id=1, external_code="station", name="Station",
           id_regional_district=1, id_regional_energy_system=1, id_station_type=1,
           database_version_id=7)
    insert(service.TesMachineType, id=8, name="ПГУ", database_version_id=7)
    insert(service.TesMachineType, id=9, name="ГТУ", database_version_id=7)
    insert(PGUTesMachineType, id=1, name="ГТ", database_version_id=7)
    insert(PGUTesMachineType, id=2, name="ПТ", database_version_id=7)
    insert(service.Machine, id=1, external_code="machine-1", machine_name="PGU",
           machine_number="1", id_station=1, id_tes_machine_type=8,
           database_version_id=7, is_archived=False)
    insert(service.Machine, id=2, external_code="machine-2", machine_name="GTU",
           machine_number="2", id_station=1, id_tes_machine_type=9,
           database_version_id=7, is_archived=False)
    insert(service.MachinePower, id_machine=1, year_number=2016, p_ust=900,
           p_ogr=25, p_rasp=75, database_version_id=7)
    insert(service.MachinePower, id_machine=2, year_number=2016, p_ust=200,
           p_ogr=10, p_rasp=20, database_version_id=7)
    insert(service.PGUMachine, id=1, id_parent_machine=1, machine_name="GT-1",
           id_pgu_tes_machine_type=1, database_version_id=7)
    insert(service.PGUMachine, id=2, id_parent_machine=1, machine_name="PT-1",
           id_pgu_tes_machine_type=2, database_version_id=7)
    insert(service.PGUMachinePower, id_pgu_machine=1, year_number=2016, p_ust=120,
           database_version_id=7)
    insert(service.PGUMachinePower, id_pgu_machine=2, year_number=2016, p_ust=80,
           database_version_id=7)
    session.commit()

    from app.generation.services.station_services.pgu_filter_services import (
        build_machine_type_filter,
    )

    machine_filter = build_machine_type_filter(
        service.Machine, service.PGUMachine, [9], [1]
    )
    matched_machines = session.query(service.Machine.id).filter(machine_filter).all()
    assert {row[0] for row in matched_machines} == {1, 2}

    from app.generation.services.station_services.station_services import (
        get_filtered_station_ids,
    )

    component_only_filters = {
        "tes_machine_type_filter": [9],
        "pgu_tes_machine_type_filter": [1],
    }
    assert get_filtered_station_ids(component_only_filters) == [1]
    component_rows = service.get_full_aggregation_rows.__wrapped__(
        2016, 2016, [1], component_only_filters
    )
    assert sum((row.p_ust or Decimal(0)) for row in component_rows) == Decimal(320)
    assert sum((row.p_ogr or Decimal(0)) for row in component_rows) == Decimal(10)
    assert sum((row.p_rasp or Decimal(0)) for row in component_rows) == Decimal(20)

    from app.generation.services.station_services.aggregation_station_services.aggregation_services_regional_districts import (
        aggregate_power_by_regional_districts,
    )
    from app.generation.services.station_services.aggregation_station_services.aggregation_services_regional_energy_systems import (
        aggregate_power_by_regional_energy_systems,
    )
    from app.generation.services.station_services.aggregation_station_services.aggregation_services_union_energy_systems import (
        aggregate_power_by_union_energy_systems,
    )
    from app.generation.services.station_services.aggregation_station_services.aggregation_services_energy_system_types import (
        aggregate_power_by_energy_system_types,
    )
    from app.generation.services.station_services.aggregation_station_services.aggregation_services_total_energy_system_types import (
        aggregate_power_by_total_energy_system_types,
    )

    for aggregate, entity_id in (
        (aggregate_power_by_regional_districts, 1),
        (aggregate_power_by_regional_energy_systems, 1),
        (aggregate_power_by_union_energy_systems, 1),
        (aggregate_power_by_energy_system_types, 1),
    ):
        assert aggregate(component_rows)["aggregated"]["p_ust"][entity_id][2016] == Decimal(320)
    assert aggregate_power_by_total_energy_system_types(component_rows)[
        "aggregated"]["p_ust"][2016
    ] == Decimal(320)

    parent_and_gtu_filters = {
        "tes_machine_type_filter": [8, 9],
        "pgu_tes_machine_type_filter": [1],
    }
    assert get_filtered_station_ids(parent_and_gtu_filters) == [1]
    parent_rows = service.get_full_aggregation_rows.__wrapped__(
        2016, 2016, [1], parent_and_gtu_filters
    )
    assert sum((row.p_ust or Decimal(0)) for row in parent_rows) == Decimal(1100)
    assert sum((row.p_ogr or Decimal(0)) for row in parent_rows) == Decimal(35)
    assert sum((row.p_rasp or Decimal(0)) for row in parent_rows) == Decimal(95)
    assert aggregate_power_by_regional_districts(parent_rows)[
        "aggregated"
    ]["p_ust"][1][2016] == Decimal(1100)
    assert aggregate_power_by_regional_energy_systems(parent_rows)[
        "aggregated"
    ]["p_ust"][1][2016] == Decimal(1100)
    assert aggregate_power_by_union_energy_systems(parent_rows)[
        "aggregated"
    ]["p_ust"][1][2016] == Decimal(1100)
    assert aggregate_power_by_energy_system_types(parent_rows)[
        "aggregated"
    ]["p_ust"][1][2016] == Decimal(1100)
    assert aggregate_power_by_total_energy_system_types(parent_rows)[
        "aggregated"
    ]["p_ust"][2016] == Decimal(1100)
