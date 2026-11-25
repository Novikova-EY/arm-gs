from __future__ import annotations

from app.power_demand.routes import demand_summary_routes as routes
from app.power_demand.services import demand_summary_services as services


def test_coeff_data_json_builds_only_the_requested_core_page(app, monkeypatch):
    captured: dict[str, object] = {}

    def build_context(**kwargs):
        captured.update(kwargs)
        return {
            "active_summary": "fo",
            "summary_route_variant": "coeff",
            "summary_rows": [],
            "years": [],
        }

    def load_full(_scope, loader, *, include_pagination=False):
        captured["include_pagination"] = include_pagination
        return loader()

    monkeypatch.setattr(routes, "cached_load_pd_summary_full_build", load_full)
    monkeypatch.setattr(routes, "cached_load_pd_summary_data", lambda _scope, loader: loader())

    with app.test_request_context(
        "/power_demand/summary/coeff/federal_districts/data.json"
        "?pd_data_segments=core&pd_page=1&pd_page_size=2"
    ):
        response = routes._build_summary_data_json_response(
            scope="fo",
            context_builder=build_context,
            cache_scope="coeff_fo",
        )

    assert response.get_json()["ok"] is True
    assert captured["entity_pagination"] == (1, 2)
    assert captured["include_pagination"] is True


def test_cached_summary_response_uses_current_users_edit_permission(app, monkeypatch):
    cached_payload = {"ok": True, "config": {"can_edit_summary_cells": False}}
    permissions = iter((True, False))
    monkeypatch.setattr(
        routes,
        "cached_load_pd_summary_data",
        lambda _scope, _loader: cached_payload,
    )
    monkeypatch.setattr(
        routes,
        "can_edit_power_demand",
        lambda _user: next(permissions),
    )

    with app.test_request_context(
        "/power_demand/summary/federal_districts/data.json?pd_page=1&pd_page_size=2"
    ):
        can_edit_response = routes._build_summary_data_json_response(
            scope="fo",
            context_builder=lambda **_kwargs: {},
        ).get_json()
        read_only_response = routes._build_summary_data_json_response(
            scope="fo",
            context_builder=lambda **_kwargs: {},
        ).get_json()

    assert can_edit_response["config"]["can_edit_summary_cells"] is True
    assert read_only_response["config"]["can_edit_summary_cells"] is False
    assert cached_payload["config"]["can_edit_summary_cells"] is False


def test_fo_coefficient_prefix_totals_use_unpaged_sources():
    page_rows = [
        {
            "show_entity_cell": True,
            "entity_kind": "centralized_zone",
            "entity_label": "ЦЗ России",
            "entity_rowspan": 1,
            "parameter_key": "max_power",
            "demand_model_name": "CentralizedZoneDemandParameter",
            "year_values": ["100"],
        },
        {
            "show_entity_cell": True,
            "entity_kind": "federal_district",
            "entity_rowspan": 1,
            "parameter_key": "max_power",
            "demand_model_name": "FederalDistrictDemandParameter",
            "year_values": ["30"],
        },
    ]
    all_source_rows = page_rows + [
        {
            "parameter_key": "max_power",
            "demand_model_name": "FederalDistrictDemandParameter",
            "year_values": ["20"],
        },
        {
            "parameter_key": "max_power",
            "demand_model_name": "RegionalEnergySystemDemandParameter",
            "year_values": ["25"],
        },
        {
            "parameter_key": "max_power",
            "demand_model_name": "RegionalEnergySystemDemandParameter",
            "year_values": ["15"],
        },
        {
            "parameter_key": "combined_on_cz",
            "demand_model_name": "RegionalEnergySystemDemandParameter",
            "year_values": ["10"],
        },
        {
            "parameter_key": "combined_on_cz",
            "demand_model_name": "RegionalEnergySystemDemandParameter",
            "year_values": ["5"],
        },
    ]

    services._inject_fo_coeff_cz_total_rows(
        page_rows,
        [2024],
        0,
        total_source_rows=all_source_rows,
    )

    totals = {
        row["parameter_key"]: row["year_values"][0]
        for row in page_rows
        if row.get("pd_fo_coeff_cz_total")
    }
    assert totals["cz_total_sum_fo_max_power"] == "90"
    assert totals["cz_total_sum_res_combined_cz"] == "15"
    assert totals["cz_total_imbalance_mw"] == "85"
