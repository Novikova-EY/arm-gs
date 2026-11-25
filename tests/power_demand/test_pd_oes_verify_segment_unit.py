# -*- coding: utf-8 -*-
"""Строки «Проверка …» на сводке /power_demand/summary/oes/."""

from __future__ import annotations

from unittest.mock import patch

from app.power_demand.services.demand_summary_services import (
    _finalize_oes_summary_context,
    _inject_oes_summary_verification_rows,
    _refresh_oes_summary_verification_row_values,
    enrich_oes_summary_calculated_max_power_from_res_combined,
    enrich_summary_rows_coeff_k_columns,
)
from app.power_demand.services.demand_summary_export_services import (
    _excel_hide_plan_year_cell,
)
from app.power_demand.services.pd_summary_data_segments import PD_SUMMARY_SEGMENT_VERIFY


def _param_row(
    *,
    pk: str,
    year_values: list[str],
    show_entity_cell: bool = False,
    ues_id: int = 1,
    res_id: int | None = None,
    dm: str = "UnionEnergySystemDemandParameter",
) -> dict:
    row: dict = {
        "demand_model_name": dm,
        "parameter_key": pk,
        "parent_fk_column": "id_union_energy_system",
        "parent_id": ues_id,
        "id_union_energy_system": ues_id,
        "year_values": list(year_values),
        "year_numeric_tooltips": list(year_values),
        "show_entity_cell": show_entity_cell,
        "entity_rowspan": 1,
        "entity_label": "ОЭС тест",
        "entity_kind": "union_energy_system",
    }
    if res_id is not None:
        row["demand_model_name"] = "RegionalEnergySystemDemandParameter"
        row["parent_fk_column"] = "id_regional_energy_system"
        row["parent_id"] = res_id
        row["id_regional_energy_system"] = res_id
        row["id_union_energy_system"] = ues_id
    return row


def test_oes_verify_row_values_after_res_aggregation() -> None:
    """Проверка ОЭС = расчетный максимум (сумма combined_on_oes по РЭС) − max_power."""
    years = [2024]
    rows = [
        _param_row(
            pk="max_power",
            year_values=["100"],
            show_entity_cell=True,
            ues_id=10,
        ),
        _param_row(pk="calculated_max_power_mw", year_values=["–"], ues_id=10),
        _param_row(pk="peak_datetime", year_values=[""], ues_id=10),
        _param_row(pk="avg_temp", year_values=[""], ues_id=10),
        _param_row(pk="combined_on_ees", year_values=[""], ues_id=10),
        _param_row(pk="calculated_combined_on_ees_mw", year_values=["–"], ues_id=10),
        _param_row(
            pk="combined_on_oes",
            year_values=["110"],
            ues_id=10,
            res_id=101,
            dm="RegionalEnergySystemDemandParameter",
        ),
    ]
    rows[0]["entity_rowspan"] = len(rows)

    enrich_oes_summary_calculated_max_power_from_res_combined(rows, years, rounding_digits=1)
    _inject_oes_summary_verification_rows(rows, years)

    calc_row = next(r for r in rows if r.get("parameter_key") == "calculated_max_power_mw")
    verify_row = next(
        r for r in rows if r.get("parameter_key") == "verify_for_calculated_max_power_mw"
    )

    assert calc_row["year_values"] == ["110"]
    assert verify_row["year_values"] == ["10"]
    assert verify_row.get("pd_pd_verify_for_row") is True
    assert verify_row.get("demand_model_name") == "UnionEnergySystemDemandParameter"


@patch(
    "app.power_demand.services.demand_summary_services._attach_oes_summary_live_calc_context",
)
@patch(
    "app.power_demand.services.demand_summary_services._inject_oes_summary_verification_rows",
)
@patch(
    "app.power_demand.services.demand_summary_services._inject_chukotka_rd_calculated_max_rows",
)
@patch(
    "app.power_demand.services.demand_summary_services._filter_power_demand_summary_context_segments",
)
@patch(
    "app.power_demand.services.demand_summary_services._tag_common_power_demand_summary_rows",
)
@patch(
    "app.power_demand.services.demand_summary_services._enrich_oes_summary_calculated_max_from_res",
)
def test_finalize_oes_summary_verify_segment_triggers_calc_max_enrichment(
    enrich_mock,
    _tag_mock,
    _filter_mock,
    _chukotka_mock,
    _inject_mock,
    _live_mock,
) -> None:
    ctx = {"summary_rows": [], "years": [2024], "filter_year_list": [2024]}

    _finalize_oes_summary_context(
        ctx, rounding_digits=1, data_segments=frozenset({PD_SUMMARY_SEGMENT_VERIFY})
    )

    enrich_mock.assert_called_once_with(ctx, 1)


def test_ees_and_synchronous_area_verify_rows_compare_the_intended_operands() -> None:
    years = [2025, 2026]
    ees_checks = {
        "calculated_max_power_consumption_mw": "verify_for_calculated_max_power_consumption_mw",
        "calculated_max_ees_russia_mw": "verify_for_calculated_max_ees_russia_mw",
        "calculated_max_ees_via_oes_mw": "verify_for_calculated_max_ees_via_oes_mw",
        "calculated_max_ees_via_es_mw": "verify_for_calculated_max_ees_via_es_mw",
        "calculated_max_ees_via_ez_mw": "verify_for_calculated_max_ees_via_ez_mw",
    }
    ees_rows = [
        {
            "demand_model_name": "EnergySystemTypeDemandParameter",
            "parameter_key": "max_power",
            "year_values": ["100", "200"],
            "year_numeric_tooltips": ["100", "200"],
            "show_entity_cell": True,
            "entity_rowspan": 6,
            "entity_kind": "energy_system_type",
            "entity_label": "ЕЭС России",
        }
    ]
    for offset, calc_key in enumerate(ees_checks, start=10):
        ees_rows.append(
            {
                "demand_model_name": "EnergySystemTypeDemandParameter",
                "parameter_key": calc_key,
                "year_values": [str(100 + offset), str(200 + offset)],
                "year_numeric_tooltips": [str(100 + offset), str(200 + offset)],
                "show_entity_cell": False,
                "entity_kind": "energy_system_type",
                "entity_label": "ЕЭС России",
            }
        )
    sync_rows = [
        {
            "demand_model_name": "SynchronousAreaDemandParameter",
            "parameter_key": "combined_on_ees",
            "year_values": ["70", "80"],
            "year_numeric_tooltips": ["70", "80"],
            "show_entity_cell": True,
            "entity_rowspan": 2,
            "entity_kind": "synchronous_area",
            "entity_label": "Первая синхронная зона",
        },
        {
            "demand_model_name": "SynchronousAreaDemandParameter",
            "parameter_key": "calculated_max_sa_mw",
            "year_values": ["76", "88"],
            "year_numeric_tooltips": ["76", "88"],
            "show_entity_cell": False,
            "entity_kind": "synchronous_area",
            "entity_label": "Первая синхронная зона",
        },
    ]
    ues_rows = [
        {
            "demand_model_name": "UnionEnergySystemDemandParameter",
            "parameter_key": "combined_on_ees",
            "year_values": ["300", "400"],
            "year_numeric_tooltips": ["300", "400"],
            "show_entity_cell": True,
            "entity_rowspan": 2,
            "entity_kind": "union_energy_system",
            "entity_label": "ОЭС тест",
        },
        {
            "demand_model_name": "UnionEnergySystemDemandParameter",
            "parameter_key": "calculated_combined_on_ees_mw",
            "year_values": ["330", "440"],
            "year_numeric_tooltips": ["330", "440"],
            "show_entity_cell": False,
            "entity_kind": "union_energy_system",
            "entity_label": "ОЭС тест",
        },
    ]
    rows = ees_rows + sync_rows + ues_rows

    _inject_oes_summary_verification_rows(rows, years)

    for offset, verify_key in enumerate(ees_checks.values(), start=10):
        verify = next(r for r in rows if r.get("parameter_key") == verify_key)
        assert verify["year_values"] == [str(offset), str(offset)]
        assert verify["pd_pd_verify_a_parameter_key"] in ees_checks
        assert verify["pd_pd_verify_b_parameter_key"] == "max_power"
    sync_verify = next(
        r for r in rows if r.get("parameter_key") == "verify_for_calculated_max_sa_mw"
    )
    assert sync_verify["year_values"] == ["6", "8"]
    assert sync_verify["pd_pd_verify_a_parameter_key"] == "calculated_max_sa_mw"
    assert sync_verify["pd_pd_verify_b_parameter_key"] == "combined_on_ees"
    ues_verify = next(
        r for r in rows if r.get("parameter_key") == "verify_for_calculated_combined_on_ees_mw"
    )
    assert ues_verify["year_values"] == ["30", "40"]
    assert ues_verify["pd_pd_verify_a_parameter_key"] == "calculated_combined_on_ees_mw"
    assert ues_verify["pd_pd_verify_b_parameter_key"] == "combined_on_ees"

    ees_rows[0]["year_values"][1] = "205"
    ees_rows[0]["year_numeric_tooltips"][1] = "205"
    _refresh_oes_summary_verification_row_values(rows, years)
    assert next(
        r for r in rows if r.get("parameter_key") == "verify_for_calculated_max_ees_russia_mw"
    )["year_values"] == ["11", "6"]


def test_refresh_verify_row_values_uses_updated_plan_year_operands() -> None:
    """После заполнения плановых МВт пересчет «Проверка» = a − b."""
    years = [2025, 2026]
    rows = [
        _param_row(
            pk="max_power",
            year_values=["100", "200"],
            show_entity_cell=True,
            ues_id=10,
        ),
        _param_row(pk="calculated_max_power_mw", year_values=["110", "–"], ues_id=10),
    ]
    rows[0]["entity_rowspan"] = 2
    _inject_oes_summary_verification_rows(rows, years)
    verify = next(
        r for r in rows if r.get("parameter_key") == "verify_for_calculated_max_power_mw"
    )
    assert verify["year_values"][1] == "–"

    calc = next(r for r in rows if r.get("parameter_key") == "calculated_max_power_mw")
    calc["year_values"][1] = "210"
    calc["year_numeric_tooltips"][1] = "210"
    _refresh_oes_summary_verification_row_values(rows, years)
    assert verify["year_values"] == ["10", "10"]


def test_coeff_k_enrichment_refreshes_verify_rows() -> None:
    years = [2025]
    rows = [
        _param_row(
            pk="max_power",
            year_values=["100"],
            show_entity_cell=True,
            ues_id=10,
        ),
    ]
    rows[0]["entity_rowspan"] = 1
    with (
        patch(
            "app.power_demand.services.demand_summary_services._summary_rows_include_ues_blocks",
            return_value=False,
        ),
        patch(
            "app.power_demand.services.demand_summary_services._refresh_oes_summary_verification_row_values"
        ) as refresh_mock,
    ):
        enrich_summary_rows_coeff_k_columns(
            rows,
            years,
            rounding_digits=1,
            year_is_plan={2025: False},
            coeff_base_year=2025,
        )
    refresh_mock.assert_called_once_with(rows, years)


def test_excel_does_not_hide_verify_plan_year_cells() -> None:
    row = {
        "parameter_key": "verify_for_calculated_max_power_mw",
        "pd_pd_verify_for_row": True,
        "demand_model_name": "UnionEnergySystemDemandParameter",
    }
    assert (
        _excel_hide_plan_year_cell(
            2026,
            "verify_for_calculated_max_power_mw",
            row,
            {2026: True},
            2025,
        )
        is False
    )
