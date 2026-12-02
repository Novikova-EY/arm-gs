"""Editable plan coefficients and their dependent combined-demand values."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.power_demand.services import demand_parameter_services as parameters
from app.power_demand.services import demand_summary_services as summary
from app.power_demand.models.energy_systems.regional_energy_system_demand_parameter_model import RegionalEnergySystemDemandParameter
from app.power_demand.models.energy_systems.union_energy_system_demand_parameter_model import UnionEnergySystemDemandParameter
from app.power_demand.models.energy_systems.energy_zone_demand_parameter_model import EnergyZoneDemandParameter
from app.power_demand.models.territories.federal_district_demand_parameter_model import FederalDistrictDemandParameter
from app.power_demand.models.territories.regional_district_demand_parameter_model import RegionalDistrictDemandParameter


@pytest.mark.parametrize("model,key", [
    (RegionalEnergySystemDemandParameter, "combined_on_oes"),
    (RegionalEnergySystemDemandParameter, "combined_on_ees"),
    (RegionalEnergySystemDemandParameter, "combined_on_fo"),
    (RegionalEnergySystemDemandParameter, "combined_on_cz"),
    (RegionalEnergySystemDemandParameter, "combined_on_ez"),
    (UnionEnergySystemDemandParameter, "combined_on_ees"),
    (FederalDistrictDemandParameter, "combined_on_cz"),
    (EnergyZoneDemandParameter, "combined_on_ees"),
    (RegionalDistrictDemandParameter, "combined_on_oes"),
])
def test_coefficient_save_and_maximum_change_recalculate_combined(model, key):
    # Use mapped columns without requiring a Flask SQLAlchemy session.
    row = SimpleNamespace(__table__=model.__table__, max_power_consumption_mw=Decimal("1200"))
    for column in model.__table__.columns:
        if column.name.startswith("coeff_k_"):
            setattr(row, column.name, None)
    parameters._apply_summary_field_to_row(row, "coeff_k_" + key, "0,812345", rounding_digits=0)
    parameters._update_plan_combined_from_coefficients(row)
    assert getattr(row, key) == Decimal("974.814000")
    row.max_power_consumption_mw = Decimal("1500")
    parameters._update_plan_combined_from_coefficients(row)
    assert getattr(row, key) == Decimal("1218.517500")
    row.max_power_consumption_mw = Decimal("0")
    parameters._update_plan_combined_from_coefficients(row)
    assert getattr(row, key) == 0
    row.max_power_consumption_mw = None
    parameters._update_plan_combined_from_coefficients(row)
    assert getattr(row, key) is None


@pytest.mark.parametrize("model,key", [
    (RegionalEnergySystemDemandParameter, "combined_on_oes"),
    (RegionalEnergySystemDemandParameter, "combined_on_fo"),
    (RegionalEnergySystemDemandParameter, "combined_on_ez"),
    (UnionEnergySystemDemandParameter, "combined_on_ees"),
    (FederalDistrictDemandParameter, "combined_on_cz"),
    (EnergyZoneDemandParameter, "combined_on_ees"),
])
def test_summary_uses_own_stored_coefficient_for_medium_and_long_plan_years(model, key, monkeypatch):
    monkeypatch.setattr(summary, "_summary_rows_include_ues_blocks", lambda _: False)
    monkeypatch.setattr(summary, "enrich_south_fd_with_nt_calculated_max_from_res_and_nt_subjects", lambda *args, **kwargs: None)
    monkeypatch.setattr(summary, "enrich_far_east_fd_calculated_max_from_res_and_tites_eus", lambda *args, **kwargs: None)
    years = [2025, 2026, 2035]
    rows = [
        {"parameter_key": "max_power", "show_entity_cell": True, "entity_rowspan": 2,
         "demand_model_name": model.__name__, "year_values": ["1000", "1200", "1500"]},
        {"parameter_key": key, "show_entity_cell": False, "demand_model_name": model.__name__,
         "year_values": ["800", "900", "900"],
         "year_coeff_k_stored": ["–", "0,812345", "0,712345"]},
    ]
    summary.enrich_summary_rows_coeff_k_columns(
        rows, years, rounding_digits=1, rounding_digits_k=3,
        year_is_plan={2025: False, 2026: True, 2035: True}, coeff_base_year=2025,
    )
    assert rows[1]["year_values"] == ["800", "974,8", "1 068,5"]
    assert rows[1]["year_k_values"] == ["0,800", "0,812", "0,712"]
    assert rows[1]["year_numeric_tooltips"][1] == "974,814"


@pytest.mark.parametrize("year", [2026, 2031, 2032, 2043, 2050])
@pytest.mark.parametrize("existing", [False, True])
def test_save_coefficient_creates_or_updates_plan_row(monkeypatch, existing, year):
    table = FederalDistrictDemandParameter.__table__
    row = SimpleNamespace(
        __table__=table, id=3, database_version_id=1, id_federal_district=42,
        is_historical_maximum=False, year_number=year, perimeter_variant_code=None,
        max_power_consumption_mw=Decimal("1200"), coeff_k_combined_on_cz=None,
        combined_on_cz=None,
    )
    monkeypatch.setattr(parameters, "get_year_feature_dict", lambda: {year: "План"})
    monkeypatch.setattr(parameters, "all_database_version_ids_for_refdata", lambda: [1])
    monkeypatch.setattr(parameters, "get_current_version", lambda: 1)
    monkeypatch.setattr(parameters, "_username", lambda: "editor")
    monkeypatch.setattr(parameters, "_validate_summary_parent_binding", lambda *args: None)
    monkeypatch.setattr(parameters, "_resolve_summary_parent_id_for_version", lambda *args: 42)
    monkeypatch.setattr(parameters, "_summary_demand_model_class", lambda _: SimpleNamespace(
        id_federal_district=42, query=SimpleNamespace(get=lambda _: row),
    ))
    monkeypatch.setattr(parameters, "find_demand_row_for_summary_slice_resolving_pvc",
                        lambda *args, **kwargs: row if existing else None)
    create = MagicMock(return_value=row)
    monkeypatch.setattr(parameters, "create_demand_row_for_summary_slice", create)
    monkeypatch.setattr(parameters, "_maybe_log_pd_summary_cell", lambda *args, **kwargs: None)
    monkeypatch.setattr(parameters.db, "session", MagicMock())
    display = parameters.save_demand_summary_cell(
        "FederalDistrictDemandParameter", "coeff_k_combined_on_cz", "0,812345",
        rounding_digits=0, row_id=3 if existing else None, slice_key=str(year),
        parent_fk_column="id_federal_district", parent_id=42, summary_log_scope="fo",
    )
    assert display == "0,812345"
    assert row.coeff_k_combined_on_cz == Decimal("0.812345")
    assert row.combined_on_cz == Decimal("974.814000")
    assert create.call_count == (0 if existing else 1)


def test_plan_coefficient_log_records_only_coefficient_not_derived_combined_value(monkeypatch):
    row = SimpleNamespace(
        __table__=RegionalEnergySystemDemandParameter.__table__,
        id=None,
        database_version_id=1,
        is_historical_maximum=False,
        year_number=2026,
        max_power_consumption_mw=Decimal("1200"),
        combined_on_oes=Decimal("974.814000"),
        coeff_k_combined_on_oes=Decimal("0.812345"),
    )
    before = {
        **parameters._summary_row_pd_snapshot(row),
        "combined_on_oes": Decimal("960"),
        "coeff_k_combined_on_oes": Decimal("0.8"),
    }
    logged = MagicMock()
    monkeypatch.setattr(parameters, "_username", lambda: "editor")
    monkeypatch.setattr(
        "app.power_demand.services.demand_summary_logging.log_pd_summary_cell_change",
        logged,
    )

    parameters._maybe_log_pd_summary_cell(
        "oes",
        demand_model_name="RegionalEnergySystemDemandParameter",
        parameter_key="coeff_k_combined_on_oes",
        parent_fk_column=None,
        parent_id=None,
        row=row,
        snap_before=before,
        rounding_digits=0,
    )

    logged.assert_called_once()
    detail_chunks = logged.call_args.kwargs["detail_chunks"]
    assert len(detail_chunks) == 2
    assert "coeff_k_combined_on_oes" in detail_chunks[1]
    assert "0,8" in detail_chunks[1]
    assert "0,812345" in detail_chunks[1]
    assert parameters._pd_param_label_for_log("combined_on_oes") not in detail_chunks[1]


def test_flatten_preserves_full_saved_coefficient_precision():
    values = summary._year_coeff_k_stored_for_flat(
        parameter_key="combined_on_fo", demand_model_name="RegionalEnergySystemDemandParameter",
        years=[2026], by_slice={2026: SimpleNamespace(coeff_k_combined_on_fo=Decimal("0.812345"))},
        rounding_digits=3,
    )
    assert values == ["0,812345"]


@pytest.mark.parametrize("plan_year", [2026, 2031, 2032, 2043, 2050])
def test_oes_plan_sum_includes_combined_values_from_multiple_subjects(monkeypatch, plan_year):
    monkeypatch.setattr(summary, "_summary_rows_include_ues_blocks", lambda _: False)
    rows = [
        {"parameter_key": "max_power", "show_entity_cell": True, "entity_rowspan": 3,
         "demand_model_name": "UnionEnergySystemDemandParameter", "id_union_energy_system": 1,
         "year_values": ["1000", "1000"]},
        {"parameter_key": "calculated_max_power_mw", "show_entity_cell": False,
         "demand_model_name": "UnionEnergySystemDemandParameter", "id_union_energy_system": 1,
         "year_values": ["–", "–"]},
        {"parameter_key": "calculated_combined_on_ees_mw", "show_entity_cell": False,
         "demand_model_name": "UnionEnergySystemDemandParameter", "id_union_energy_system": 1,
         "year_values": ["–", "–"]},
        {"parameter_key": "max_power", "show_entity_cell": True, "entity_rowspan": 3,
         "demand_model_name": "RegionalEnergySystemDemandParameter", "id_union_energy_system": 1,
         "id_regional_energy_system": 10, "year_values": ["500", "500"]},
        {"parameter_key": "combined_on_oes", "show_entity_cell": False,
         "demand_model_name": "RegionalEnergySystemDemandParameter", "id_union_energy_system": 1,
         "id_regional_energy_system": 10, "year_values": ["–", "–"],
         "year_coeff_k_stored": ["–", "–"]},
        {"parameter_key": "combined_on_ees", "show_entity_cell": False,
         "demand_model_name": "RegionalEnergySystemDemandParameter", "id_union_energy_system": 1,
         "id_regional_energy_system": 10, "year_values": ["–", "–"],
         "year_coeff_k_stored": ["–", "–"]},
    ]
    for rd_id, maximum, oes_coefficient, ees_coefficient in (
        (20, "200", "0,5", "0,4"), (21, "300", "0,5", "0,4")
    ):
        rows.extend([
            {"parameter_key": "max_power", "show_entity_cell": True, "entity_rowspan": 3,
             "demand_model_name": "RegionalDistrictDemandParameter", "id_union_energy_system": 1,
             "id_regional_energy_system": 10, "id_regional_district": rd_id,
             "year_values": [maximum, maximum]},
            {"parameter_key": "combined_on_oes", "show_entity_cell": False,
             "demand_model_name": "RegionalDistrictDemandParameter", "id_union_energy_system": 1,
             "id_regional_energy_system": 10, "id_regional_district": rd_id,
             "year_values": ["–", "–"], "year_coeff_k_stored": ["–", oes_coefficient]},
            {"parameter_key": "combined_on_ees", "show_entity_cell": False,
             "demand_model_name": "RegionalDistrictDemandParameter", "id_union_energy_system": 1,
             "id_regional_energy_system": 10, "id_regional_district": rd_id,
             "year_values": ["–", "–"], "year_coeff_k_stored": ["–", ees_coefficient]},
        ])

    summary.enrich_summary_rows_coeff_k_columns(
        rows, [2025, plan_year], rounding_digits=1, rounding_digits_k=3,
        year_is_plan={2025: False, plan_year: True}, coeff_base_year=2025,
    )

    assert rows[7]["year_values"] == ["–", "100"]
    assert rows[8]["year_values"] == ["–", "80"]
    assert rows[10]["year_values"] == ["–", "150"]
    assert rows[11]["year_values"] == ["–", "120"]
    assert rows[1]["year_values"] == ["–", "250"]
    assert rows[1]["year_k_values"] == ["–", "0,250"]
    assert rows[2]["year_values"] == ["–", "200"]
    assert rows[2]["year_k_values"] == ["–", "0,200"]


def test_ues_ees_plan_value_is_ready_for_dependent_aggregations():
    rows = [
        {"parameter_key": "max_power", "show_entity_cell": True, "entity_rowspan": 2,
         "demand_model_name": "UnionEnergySystemDemandParameter", "year_values": ["1000", "1200"]},
        {"parameter_key": "combined_on_ees", "show_entity_cell": False,
         "demand_model_name": "UnionEnergySystemDemandParameter", "year_values": ["–", "–"],
         "year_coeff_k_stored": ["–", "0,75"]},
    ]

    summary._materialize_stored_plan_combined_values_for_aggregation(
        rows, [2025, 2026], rounding_digits=1, year_is_plan={2025: False, 2026: True}
    )

    assert rows[1]["year_values"] == ["–", "900"]


@pytest.mark.parametrize("plan_year", [2026, 2031, 2032, 2043, 2050])
@pytest.mark.parametrize("key", [
    "combined_on_es", "combined_on_oes", "combined_on_ees",
    "combined_on_fo", "combined_on_cz", "combined_on_ez",
])
def test_missing_plan_coefficient_uses_reporting_average(monkeypatch, plan_year, key):
    monkeypatch.setattr(summary, "_summary_rows_include_ues_blocks", lambda _: False)
    rows = [
        {"parameter_key": "max_power", "show_entity_cell": True, "entity_rowspan": 2,
         "demand_model_name": "RegionalEnergySystemDemandParameter",
         "year_values": ["1000", "1000", "1200"]},
        {"parameter_key": key,
         "demand_model_name": (
             RegionalDistrictDemandParameter.__name__
             if key == "combined_on_es"
             else RegionalEnergySystemDemandParameter.__name__
         ),
         "year_values": ["700", "900", "–"], "year_coeff_k_stored": ["–", "–", "–"]},
    ]
    summary.enrich_summary_rows_coeff_k_columns(
        rows, [2024, 2025, plan_year], rounding_digits=1, rounding_digits_k=3,
        year_is_plan={2024: False, 2025: False, plan_year: True}, coeff_base_year=2025,
    )
    assert rows[1]["year_k_values"] == ["0,700", "0,900", "0,800"]
    assert rows[1]["year_values"] == ["700", "900", "960"]
