"""Period snapshots must be independent, reproducible and transactional."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import Boolean, Column, Integer, MetaData, Numeric, String, Table, create_engine
from sqlalchemy.orm import Session, registry

from app.power_demand.services import demand_parameter_services as parameters
from app.power_demand.services import pd_coefficient_selection_services as selection


@pytest.fixture
def store(monkeypatch):
    mapper = registry()
    metadata = MetaData()
    demand_table = Table(
        "demand", metadata,
        Column("id", Integer, primary_key=True), Column("year_number", Integer),
        Column("database_version_id", Integer), Column("id_federal_district", Integer),
        Column("is_historical_maximum", Boolean, default=False), Column("perimeter_variant_code", String),
        Column("max_power_consumption_mw", Numeric(25, 3), default=1200),
        Column("coeff_k_combined_on_cz", Numeric(25, 6)), Column("combined_on_cz", Numeric(25, 3)),
        Column("modified_by", String),
    )
    provenance_table = selection.Selection.__table__.to_metadata(metadata, schema=None)

    @mapper.mapped
    class Demand:
        __table__ = demand_table

    @mapper.mapped
    class Provenance:
        __table__ = provenance_table

    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    session = Session(engine)
    Provenance.query = session.query(Provenance)
    monkeypatch.setattr(selection, "Selection", Provenance)
    monkeypatch.setattr(parameters.db, "session", session)
    monkeypatch.setattr(parameters, "_summary_demand_model_class", lambda _: Demand)
    monkeypatch.setattr(parameters, "get_current_version", lambda: 1)
    monkeypatch.setattr(parameters, "all_database_version_ids_for_refdata", lambda: [1, 2])
    monkeypatch.setattr(parameters, "_resolve_summary_parent_id_for_version", lambda fk, pid, vid: pid + 100 * (vid - 1))
    monkeypatch.setattr(parameters, "_username", lambda: "editor")
    monkeypatch.setattr(parameters, "get_year_feature_dict", lambda: {
        2025: "Текущий", 2026: "План", 2031: "План", 2032: "План", 2043: "План", 2050: "План",
    })
    monkeypatch.setattr(parameters, "_maybe_log_pd_summary_cell", Mock())
    log = Mock()
    monkeypatch.setattr(selection, "log_pd_summary_cell_change", log)

    def find(model, **kwargs):
        return session.query(model).filter_by(
            database_version_id=kwargs["database_version_id"], id_federal_district=kwargs["parent_id"],
            year_number=kwargs["year_n"],
        ).first()

    def create(model, **kwargs):
        row = model(database_version_id=kwargs["database_version_id"], id_federal_district=kwargs["parent_id"],
                    year_number=kwargs["year_n"], max_power_consumption_mw=Decimal("1200"))
        session.add(row)
        return row

    monkeypatch.setattr(parameters, "find_demand_row_for_summary_slice_resolving_pvc", find)
    monkeypatch.setattr(parameters, "create_demand_row_for_summary_slice", create)

    def add(year, value="0.8", origin=None):
        row = Demand(year_number=year, database_version_id=1, id_federal_district=42,
                     max_power_consumption_mw=Decimal("1200"), coeff_k_combined_on_cz=Decimal(value))
        session.add(row)
        session.flush()
        if origin:
            session.add(Provenance(demand_model_name="FederalDistrictDemandParameter", demand_row_id=row.id,
                                   parameter_key="coeff_k_combined_on_cz", source=origin, period="long",
                                   base_year=2025, coefficient=Decimal(value)))
        session.commit()
        return row

    yield SimpleNamespace(session=session, Demand=Demand, Provenance=Provenance, add=add, log=log)
    session.close()
    engine.dispose()
    mapper.dispose()


def payload(period="long", years=None, **kwargs):
    return {
        "demand_model_name": "FederalDistrictDemandParameter", "parameter_key": "coeff_k_combined_on_cz",
        "parent_fk_column": "id_federal_district", "parent_id": 42, "perimeter_variant_code": None,
        "summary_log_scope": "fo", "base_year": 2025, "period": period,
        "source": "gs10", "coefficient": "0.712345", "replace_individual": False,
        "years": years if years is not None else [{"year": 2032, "value": "0.712345", "initial": ""}],
        **kwargs,
    }


def test_group_applies_all_years_of_only_one_period_in_all_versions(store):
    medium = store.add(2026, "0.91")
    result = selection.apply_period_coefficients(payload(), base_year=2025)
    assert result["applied_years"] == [2032, 2043, 2050]
    assert medium.coeff_k_combined_on_cz == Decimal("0.91")
    rows = store.session.query(store.Demand).filter(store.Demand.year_number > 2031).all()
    assert len(rows) == 6
    assert all(row.coeff_k_combined_on_cz == Decimal("0.712345") for row in rows)
    assert all(row.combined_on_cz == Decimal("854.814") for row in rows)
    origins = store.session.query(store.Provenance).all()
    assert len(origins) == 6
    assert all(origin.source == "gs10" and origin.period == "long" for origin in origins)
    assert all(origin.coefficient == Decimal("0.712345") and origin.applied_by == "editor" for origin in origins)
    store.log.assert_called_once()


def test_medium_boundary_does_not_touch_long_years(store):
    long = store.add(2032, "0.92")
    result = selection.apply_period_coefficients(payload("medium", [
        {"year": 2031, "value": "0.712345", "initial": ""},
    ]), base_year=2025)
    assert result["applied_years"] == [2026, 2031]
    assert long.coeff_k_combined_on_cz == Decimal("0.92")


@pytest.mark.parametrize("origin", [None, "individual"])
def test_individual_and_legacy_stored_coefficients_are_protected(store, origin):
    row = store.add(2032, origin=origin)
    result = selection.apply_period_coefficients(payload(years=[
        {"year": 2032, "value": "0.712345", "initial": "0.8"},
    ]), base_year=2025)
    assert result["skipped_years"] == [2032]
    assert row.coeff_k_combined_on_cz == Decimal("0.8")


def test_explicit_replace_allows_overwriting_individual_year(store):
    row = store.add(2032, origin="individual")
    result = selection.apply_period_coefficients(payload(years=[
        {"year": 2032, "value": "0.712345", "initial": "0.8"},
    ], replace_individual=True), base_year=2025)
    assert 2032 in result["applied_years"]
    assert row.coeff_k_combined_on_cz == Decimal("0.712345")
    assert store.session.query(store.Provenance).filter_by(demand_row_id=row.id).one().source == "gs10"


def test_previously_applied_common_value_can_be_changed_without_replacing_exceptions(store):
    common = store.add(2032, origin="gs5")
    individual = store.add(2043, "0.95", origin="individual")
    result = selection.apply_period_coefficients(payload(years=[
        {"year": 2032, "value": "0.712345", "initial": "0.8"},
    ]), base_year=2025)
    assert common.coeff_k_combined_on_cz == Decimal("0.712345")
    assert individual.coeff_k_combined_on_cz == Decimal("0.95")
    assert result["skipped_years"] == [2043]


def test_individual_edit_saves_only_that_year_and_marks_it_protected(store):
    row = store.add(2032, origin="gs5")
    result = selection.apply_period_coefficients(payload(source="individual", coefficient=None, years=[
        {"year": 2032, "value": "0.812345", "initial": "0.8", "individual": True},
    ]), base_year=2025)
    assert result["applied_years"] == [2032]
    assert row.coeff_k_combined_on_cz == Decimal("0.812345")
    assert store.session.query(store.Provenance).filter_by(demand_row_id=row.id).one().source == "individual"
    assert store.session.query(store.Demand).filter_by(year_number=2043).count() == 0


def test_individual_coefficient_can_be_cleared(store):
    row = store.add(2032, origin="gs5")
    selection.apply_period_coefficients(payload(source="individual", coefficient=None, years=[
        {"year": 2032, "value": "", "initial": "0.8", "individual": True},
    ]), base_year=2025)
    assert row.coeff_k_combined_on_cz is None
    assert row.combined_on_cz is None


def test_concurrent_change_is_reported_and_nothing_is_written(store):
    row = store.add(2043, "0.9", origin="gs5")
    with pytest.raises(ValueError, match="другим пользователем"):
        selection.apply_period_coefficients(payload(years=[
            {"year": 2032, "value": "0.712345", "initial": ""},
            {"year": 2043, "value": "0.712345", "initial": "0.8"},
        ]), base_year=2025)
    assert row.coeff_k_combined_on_cz == Decimal("0.9")
    assert store.session.query(store.Demand).count() == 1
    store.log.assert_not_called()


def test_failure_after_first_year_rolls_back_coefficients_and_sources(store, monkeypatch):
    save = parameters.save_demand_summary_cell
    calls = []

    def failing_save(*args, **kwargs):
        calls.append(kwargs["slice_key"])
        if len(calls) == 2:
            raise ValueError("failure")
        return save(*args, **kwargs)

    monkeypatch.setattr(parameters, "save_demand_summary_cell", failing_save)
    with pytest.raises(ValueError, match="failure"):
        selection.apply_period_coefficients(payload(), base_year=2025)
    assert store.session.query(store.Demand).count() == 0
    assert store.session.query(store.Provenance).count() == 0
    store.log.assert_not_called()


def test_origins_are_reloaded_and_external_changes_are_treated_as_individual(store):
    row = store.add(2032, origin="gs10")
    rows = [{"parameter_key": "combined_on_cz", "demand_model_name": "FederalDistrictDemandParameter",
             "year_row_ids": [row.id], "year_coeff_k_stored": ["0,800000"]}]
    selection.attach_coefficient_origins(rows, [2032])
    assert rows[0]["year_coeff_k_origins"][0]["source"] == "gs10"
    rows[0]["year_coeff_k_stored"] = ["0,9"]
    selection.attach_coefficient_origins(rows, [2032])
    assert rows[0]["year_coeff_k_origins"] == [None]


@pytest.mark.parametrize("changes", [
    {"base_year": 2024}, {"period": "reporting"}, {"source": "unknown"},
    {"coefficient": "NaN"}, {"coefficient": "Infinity"}, {"coefficient": "x"},
    {"parameter_key": "max_power"}, {"replace_individual": "yes"},
    {"years": []}, {"years": [1]}, {"years": [{"year": 2032}]},
    {"years": [{"year": True, "initial": "", "value": "0.712345"}]},
    {"years": [{"year": 2026, "initial": "", "value": "0.712345"}]},
    {"years": [{"year": 2025, "initial": "", "value": "0.712345"}]},
    {"years": [{"year": 2033, "initial": "", "value": "0.712345"}]},
    {"years": [{"year": 2032, "initial": "", "value": "0.5"}]},
])
def test_invalid_requests_do_not_write_anything(store, changes):
    request = payload()
    request.update(changes)
    with pytest.raises(ValueError):
        selection.apply_period_coefficients(request, base_year=2025)
    assert store.session.query(store.Demand).count() == 0
    assert store.session.query(store.Provenance).count() == 0

@pytest.mark.parametrize("allowed", [False, True])
def test_apply_endpoint_enforces_access_and_returns_json(monkeypatch, allowed):
    from flask import Flask
    from app.power_demand.routes import demand_summary_routes as routes

    app = Flask(__name__)
    monkeypatch.setattr(routes, "can_edit_power_demand", lambda _: allowed)
    monkeypatch.setattr(routes, "_coeff_base_year_n", lambda: 2025)
    apply = Mock(return_value={"applied_years": [2032], "skipped_years": [], "values": []})
    monkeypatch.setattr(routes, "apply_period_coefficients", apply)
    invalidate = Mock()
    monkeypatch.setattr(routes, "invalidate_power_demand_display_caches", invalidate)
    with app.test_request_context("/summary/coeff/apply", method="POST", json=payload()):
        result = routes.demand_summary_apply_coefficients.__wrapped__()
    if allowed:
        assert result.get_json()["ok"] is True
        apply.assert_called_once()
        invalidate.assert_called_once()
    else:
        response, code = result
        assert code == 403 and response.get_json()["ok"] is False
        apply.assert_not_called()
        invalidate.assert_not_called()


@pytest.mark.parametrize("body", [None, [], "invalid"])
def test_apply_endpoint_rejects_non_object_json(monkeypatch, body):
    from flask import Flask
    from app.power_demand.routes import demand_summary_routes as routes

    app = Flask(__name__)
    monkeypatch.setattr(routes, "can_edit_power_demand", lambda _: True)
    with app.test_request_context("/summary/coeff/apply", method="POST", json=body):
        response, code = routes.demand_summary_apply_coefficients.__wrapped__()
    assert code == 400 and response.get_json()["ok"] is False


def test_variant_lookup_can_validate_without_reassigning_a_legacy_row(monkeypatch):
    row = SimpleNamespace(perimeter_variant_code=None)
    monkeypatch.setattr(parameters, "model_supports_perimeter_variant", lambda _: True)
    monkeypatch.setattr(parameters, "perimeter_variant_codes_in_legacy_nt_group", lambda _: [])
    monkeypatch.setattr(parameters, "find_demand_row_for_summary_slice", lambda model, **kw:
                        row if kw["perimeter_variant_code"] is None else None)
    found = parameters.find_demand_row_for_summary_slice_resolving_pvc(
        object, parent_fk_column="id_federal_district", parent_id=42, is_hist=False,
        year_n=2032, perimeter_variant_code="without_nt_without_gaes", reassign_variant=False,
    )
    assert found is row and row.perimeter_variant_code is None


def test_coefficient_selection_migration_upgrades_and_downgrades():
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect
    from config import SCHEMA_POWER_DEMAND

    path = Path("migrations/versions/gs26111801_pd_coefficient_selections.py")
    spec = importlib.util.spec_from_file_location("coefficient_selection_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(f"ATTACH DATABASE ':memory:' AS {SCHEMA_POWER_DEMAND}")
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()
        columns = inspect(connection).get_columns("gs_pd_coefficient_selections", schema=SCHEMA_POWER_DEMAND)
        assert {column["name"] for column in columns} == set(selection.Selection.__table__.columns.keys())
        migration.downgrade()
        assert not inspect(connection).has_table("gs_pd_coefficient_selections", schema=SCHEMA_POWER_DEMAND)
    engine.dispose()
