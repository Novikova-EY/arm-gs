from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from app.generation.services.station_services.aggregation_station_services.aggregation_services_regional_districts import (
    aggregate_power_by_regional_districts,
)


def test_pgu_component_power_rows_contribute_to_regional_totals():
    component_row = SimpleNamespace(
        regional_district_id=62,
        year=2016,
        p_ust=Decimal("180"),
        p_ogr=None,
        p_rasp=None,
    )

    totals = aggregate_power_by_regional_districts([component_row])

    assert totals["aggregated"]["p_ust"][62][2016] == Decimal("180")
    assert totals["aggregated"]["p_ogr"][62][2016] == Decimal("0")
    assert totals["aggregated"]["p_rasp"][62][2016] == Decimal("0")


def test_pgu_component_query_uses_component_power_and_commission_year_filters():
    source = Path(
        "app/generation/services/station_services/aggregation_station_services/aggregation_rows.py"
    ).read_text(encoding="utf-8")

    assert ".select_from(PGUMachinePower)" in source
    assert "PGUMachinePower.year_number.between(start_year, end_year)" in source
    assert "pgu_cond = build_fn(PGUMachine, filters)" in source
    assert "rows_pgu_direct = _aggregate_rows(aggregation_queries[2], PGUMachinePower.year_number)" in source
    assert "rows_pgu_via_district = _aggregate_rows(aggregation_queries[3], PGUMachinePower.year_number)" in source


def test_pgu_available_power_row_starts_in_same_column_as_power_limit_row():
    template = Path(
        "app/templates/generation/stations/station_rows.html"
    ).read_text(encoding="utf-8")
    ogr_start = template.rindex("<!-- Вторая строка: p_ogr -->")
    rasp_start = template.rindex("<!-- Третья строка: p_rasp -->")
    ogr_row = template[ogr_start:rasp_start]
    rasp_row = template[rasp_start:]

    expected_leading_cells = (
        '<td colspan="{{ 5 if _fuel_wo_eg else 8 }}"></td>\n'
        '            <td></td>\n'
        '            <td class="text-center align-middle"'
    )
    assert expected_leading_cells in ogr_row
    assert expected_leading_cells in rasp_row


def test_parent_power_is_replaced_when_component_power_exists_and_cache_keys_include_pgu_filter():
    aggregation_source = Path(
        "app/generation/services/station_services/aggregation_station_services/aggregation_rows.py"
    ).read_text(encoding="utf-8")
    cache_source = Path(
        "app/generation/services/station_services/aggregation_cache.py"
    ).read_text(encoding="utf-8")

    assert "PGUMachinePower.year_number == MachinePower.year_number" in aggregation_source
    assert "query_direct = query_direct.filter(~pgu_component_power_exists)" in aggregation_source
    assert '"pgu_tes_machine_type_filter"' in cache_source
    assert "AGGREGATION_CACHE_KEY_VERSION = 16" in cache_source
