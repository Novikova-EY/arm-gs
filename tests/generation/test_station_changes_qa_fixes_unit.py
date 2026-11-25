"""Unit tests for station_changes QA fixes (A–L, focused)."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.generation.services.station_changes_services.aggregation_station_changes_services.aggregation_rows import (
    get_full_aggregation_rows,
)
from app.generation.services.station_changes_services.export_station_changes_services import (
    _get_station_type_ids_for_totals,
)
from app.generation.services.station_changes_services.station_changes_services import (
    assign_machine_powers_changes_by_year,
    display_machine_number,
    _round_power_value,
    _sort_stations_in_hierarchy_by_gen_company,
    _station_gen_company_sort_key,
)


# --- A: plan sums exclude current-year fact ---


def test_aggregation_rows_exclude_current_year_fact_bucket():
    station = SimpleNamespace(
        regional_district=SimpleNamespace(id=1, regional_energy_systems=[]),
        id_energy_unit=None,
        id_station_type=10,
        id_regional_energy_system=None,
        regional_energy_system_obj=None,
    )
    machine = SimpleNamespace(
        event_types={"commission"},
        is_archived=False,
        machine_station=station,
        machine_tes_types=[],
        machine_fuels=[],
        id_tes_machine_type=None,
        powers_by_year=[
            {"year": 2025, "p_ust": "10", "event": "commission", "current_year_bucket": "fact"},
            {"year": 2025, "p_ust": "20", "event": "commission", "current_year_bucket": "plan"},
            {"year": 2026, "p_ust": "30", "event": "commission"},
        ],
    )

    rows = get_full_aggregation_rows([machine])
    assert len(rows) == 2
    assert all(getattr(r, "current_year_bucket", None) != "fact" for r in rows)
    assert {r.p_ust for r in rows} == {Decimal("20"), Decimal("30")}


# --- B: empty machine_number -> dash ---


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, "–"),
        ("", "–"),
        ("   ", "–"),
        ("12", "12"),
        (" 3А ", "3А"),
    ],
)
def test_display_machine_number(raw, expected):
    assert display_machine_number(raw) == expected


# --- C: SNEE in export station type order ---


def test_station_type_order_for_totals_follows_reference():
    reference_types = {4: "АЭС", 8: "ТЭС", 11: "СНЭЭ", 3: "ВЭС", 0: "Не указано"}
    assert _get_station_type_ids_for_totals(reference_types) == [4, 8, 11, 3]


# --- D: фильтры годов используют справочник, ограничения колонок задает маршрут ---


def test_station_changes_year_options_use_reference():
    from pathlib import Path

    text = Path("app/templates/generation/station_changes/station_changes_filters_third_row.html").read_text(
        encoding="utf-8"
    )
    assert text.count("{% for year in get_reference_years() %}") == 2
    assert "range(" not in text


# --- E: float precision capped at 3 decimals when «не округлять» ---


def test_round_power_value_zero_digits_caps_float_noise():
    noisy = 12.300000000000001
    got = _round_power_value(noisy, 0)
    assert got == Decimal("12.300")
    assert str(got) == "12.300"


def test_assign_powers_uses_decimal_without_float_garbage():
    machine = SimpleNamespace(
        machine_powers=[
            SimpleNamespace(year_number=2023, p_ust=100),
            SimpleNamespace(year_number=2024, p_ust=Decimal("100.1") + Decimal("0.2")),
        ],
        machine_name="TG",
        pgu_submachines=[],
        date_relabing_fact="2024-03-01",
        _fact_display_years=lambda value: [2024] if value else [],
    )
    assign_machine_powers_changes_by_year(machine, 2024, 2024, rounding_digits=0)
    assert machine.powers_by_year
    for row in machine.powers_by_year:
        # не более 3 знаков после запятой
        assert abs(row["p_ust"].as_tuple().exponent) <= 3 or row["p_ust"] == row["p_ust"].to_integral()


# --- F: tes_type filter uses year range (code presence) ---


def test_tes_type_filter_uses_between_year_range():
    from pathlib import Path

    text = Path(
        "app/generation/services/station_changes_services/station_changes_services.py"
    ).read_text(encoding="utf-8")
    assert "MachineTesType.year_number.between(start_year, end_year)" in text
    assert "MachineTesType.year_number == current_year" not in text.split("tes_type_filter")[1].split(
        "tes_machine_type_filter"
    )[0]


# --- H: sort stations by gen company ---


def test_sort_stations_in_hierarchy_by_gen_company():
    def _st(name, company):
        gc = SimpleNamespace(name=company, id=hash(company) % 1000) if company else None
        m = SimpleNamespace(gen_company=gc, is_archived=False)
        return SimpleNamespace(name=name, id=hash(name) % 10000, machines=[m])

    a = _st("St-A", "Beta GC")
    b = _st("St-B", "Alpha GC")
    c = _st("St-C", "Alpha GC")
    grouped = {1: {2: {3: {4: [a, b, c]}}}}
    _sort_stations_in_hierarchy_by_gen_company(grouped)
    ordered = grouped[1][2][3][4]
    assert [s.name for s in ordered] == ["St-B", "St-C", "St-A"]
    assert _station_gen_company_sort_key(b) < _station_gen_company_sort_key(a)


# --- I: PGU – only changing parts ---


def test_pgu_capacity_change_shows_only_changed_parts():
    part_changed = SimpleNamespace(
        id=1,
        machine_name="ГТ-1",
        machine_number="1",
        pgu_machine_powers=[
            SimpleNamespace(year_number=2023, p_ust=40),
            SimpleNamespace(year_number=2024, p_ust=50),
        ],
    )
    part_same = SimpleNamespace(
        id=2,
        machine_name="ПТ-1",
        machine_number="2",
        pgu_machine_powers=[
            SimpleNamespace(year_number=2023, p_ust=60),
            SimpleNamespace(year_number=2024, p_ust=60),
        ],
    )
    machine = SimpleNamespace(
        machine_name="ПГУ-1",
        machine_powers=[
            SimpleNamespace(year_number=2023, p_ust=100),
            SimpleNamespace(year_number=2024, p_ust=110),
        ],
        pgu_submachines=[part_changed, part_same],
        date_relabing_fact="2024-03-01",
        _fact_display_years=lambda value: [2024] if value else [],
    )
    assign_machine_powers_changes_by_year(machine, 2024, 2024, rounding_digits=1)
    names = {r.get("display_machine_name") for r in machine.powers_by_year}
    assert names == {"ГТ-1"}
    assert all(r.get("display_machine_name") != "ПГУ-1" for r in machine.powers_by_year)
    deltas = [r for r in machine.powers_by_year if r["event"] == "change_power"]
    assert len(deltas) == 1
    assert deltas[0]["p_ust"] == Decimal("10.0")


# --- J/K: modernization display helpers via assign ---


def test_modernization_events_created_for_capacity_change():
    machine = SimpleNamespace(
        machine_name="ТГ-1",
        machine_powers=[
            SimpleNamespace(year_number=2023, p_ust=100),
            SimpleNamespace(year_number=2024, p_ust=120),
        ],
        pgu_submachines=[],
        date_relabing_fact="2024-03-01",
        _fact_display_years=lambda value: [2024] if value else [],
    )
    assign_machine_powers_changes_by_year(machine, 2024, 2024, rounding_digits=1)
    events = [r["event"] for r in machine.powers_by_year]
    assert events == ["before_modernization", "after_modernization", "change_power"]


def test_modernization_delta_is_rounded_after_subtracting_unrounded_values():
    machine = SimpleNamespace(
        machine_name="Кубанская ГАЭС",
        machine_powers=[
            SimpleNamespace(year_number=2023, p_ust=Decimal("2.65")),
            SimpleNamespace(year_number=2024, p_ust=Decimal("3.13")),
        ],
        pgu_submachines=[],
        date_relabing_fact="2024-03-01",
        _fact_display_years=lambda value: [2024] if value else [],
    )

    assign_machine_powers_changes_by_year(machine, 2024, 2024, rounding_digits=1)

    assert [row["p_ust"] for row in machine.powers_by_year] == [
        Decimal("2.7"),
        Decimal("3.1"),
        Decimal("0.5"),
    ]


def test_pgu_part_delta_is_rounded_after_subtracting_unrounded_values():
    part = SimpleNamespace(
        id=1,
        machine_name="Агрегат-1",
        machine_number="1",
        pgu_machine_powers=[
            SimpleNamespace(year_number=2023, p_ust=Decimal("2.65")),
            SimpleNamespace(year_number=2024, p_ust=Decimal("3.13")),
        ],
    )
    machine = SimpleNamespace(
        machine_name="ПГУ-1",
        machine_powers=[
            SimpleNamespace(year_number=2023, p_ust=Decimal("2.65")),
            SimpleNamespace(year_number=2024, p_ust=Decimal("3.13")),
        ],
        pgu_submachines=[part],
        date_relabing_fact="2024-03-01",
        _fact_display_years=lambda value: [2024] if value else [],
    )

    assign_machine_powers_changes_by_year(machine, 2024, 2024, rounding_digits=1)

    assert [row["p_ust"] for row in machine.powers_by_year] == [
        Decimal("2.7"),
        Decimal("3.1"),
        Decimal("0.5"),
    ]


def test_station_changes_rows_template_modernization_no_merge_number():
    from pathlib import Path

    text = Path("app/templates/generation/station_changes/station_changes_rows.html").read_text(encoding="utf-8")
    assert "before_modernization" in text
    assert "after_modernization" in text
    assert "_row_number if _row_number else" in text
    assert "_split_tes_name" in text
    assert "display_name_before" in text
    assert "display_name_after" in text
    assert "если название не менялось" in text


def test_modernization_display_groups_each_event_across_years():
    from app.generation.services.station_changes_services.station_changes_services import (
        _group_modernization_rows_for_display,
    )

    rows = [
        {"year": 2022, "event": "before_modernization", "p_ust": 800},
        {"year": 2022, "event": "after_modernization", "p_ust": 810},
        {"year": 2022, "event": "change_power", "p_ust": 10},
        {"year": 2023, "event": "before_modernization", "p_ust": 810},
        {"year": 2023, "event": "after_modernization", "p_ust": 820},
        {"year": 2023, "event": "change_power", "p_ust": 10},
    ]

    displayed = _group_modernization_rows_for_display(rows)

    assert [row["event"] for row in displayed] == [
        "before_modernization",
        "after_modernization",
        "change_power",
    ]
    assert [row["values_by_year"] for row in displayed] == [
        {2022: 800, 2023: 810},
        {2022: 810, 2023: 820},
        {2022: 10, 2023: 10},
    ]
    assert len(rows) == 6


def test_station_changes_columns_use_years_from_visible_event_rows():
    from pathlib import Path

    from app.generation.services.station_changes_services.station_changes_services import (
        _changes_column_years,
    )

    event_years = [
        {"year": 2020, "event": "commission"},
        {"year": 2019, "event": "decommission"},
        {"year": 2023, "event": "before_modernization"},
        {"year": 2023, "event": "after_modernization"},
        {"year": 2023, "event": "change_power"},
    ]
    assert _changes_column_years(event_years) == {
        "commission": [2020],
        "decommission": [2019],
        "modernization": [2023],
    }
    assert _changes_column_years([], commission_year_fallback=2018)["commission"] == [2018]
    assert _changes_column_years(
        event_years, commission_year_fallback=2018
    )["commission"] == [2020]

    text = Path("app/templates/generation/station_changes/station_changes_rows.html").read_text(
        encoding="utf-8"
    )
    assert "machine.powers_by_year_display" in text
    assert "power_row.values_by_year" in text
    assert "_changes_column_years.get('commission'" in text
    assert "_changes_column_years.get('decommission'" in text
    assert "_changes_column_years.get('modernization'" in text
    assert "machine.date_decompressing_expected" not in text
    assert "machine.modernization_display" not in text


# --- changes_mode fact|plan ---


def test_power_row_matches_changes_mode_fact_and_plan():
    from app.generation.services.station_changes_services.station_changes_services import (
        power_row_matches_changes_mode,
    )

    year_features = {2024: "факт", 2025: "текущий (оценка)", 2026: "план"}
    fact_bucket = {"year": 2025, "current_year_bucket": "fact", "p_ust": 10}
    plan_bucket = {"year": 2025, "current_year_bucket": "plan", "p_ust": 20}
    plan_year = {"year": 2026, "p_ust": 30}
    fact_year = {"year": 2024, "p_ust": 5}

    assert power_row_matches_changes_mode(fact_bucket, "fact", year_features, 2025)
    assert not power_row_matches_changes_mode(plan_bucket, "fact", year_features, 2025)
    assert power_row_matches_changes_mode(fact_year, "fact", year_features, 2025)
    assert not power_row_matches_changes_mode(plan_year, "fact", year_features, 2025)

    assert power_row_matches_changes_mode(plan_bucket, "plan", year_features, 2025)
    assert not power_row_matches_changes_mode(fact_bucket, "plan", year_features, 2025)
    assert power_row_matches_changes_mode(plan_year, "plan", year_features, 2025)
    assert not power_row_matches_changes_mode(fact_year, "plan", year_features, 2025)


def test_change_in_first_display_year_uses_prior_year_power_and_fact_date():
    from app.generation.services.station_changes_services.station_changes_services import (
        assign_machine_powers_changes_by_year,
        power_row_matches_changes_mode,
    )

    machine = SimpleNamespace(
        machine_name="ПТ-59-90/13",
        machine_powers=[
            SimpleNamespace(year_number=2021, p_ust=60),
            SimpleNamespace(year_number=2022, p_ust=59.1),
            SimpleNamespace(year_number=2023, p_ust=59.1),
        ],
        pgu_submachines=[],
        date_relabing_fact="2022-10-14",
        date_update_fact=None,
        date_modernization_power_change_expected=None,
        _fact_display_years=lambda value: [2022] if value else [],
    )

    assign_machine_powers_changes_by_year(machine, 2022, 2031, rounding_digits=1)

    assert [row["year"] for row in machine.powers_by_year] == [2022, 2022, 2022]
    assert all(
        power_row_matches_changes_mode(row, "fact", {2022: "факт"}, None, machine)
        for row in machine.powers_by_year
    )
    assert not any(
        power_row_matches_changes_mode(row, "plan", {2022: "факт"}, None, machine)
        for row in machine.powers_by_year
    )


def test_multiple_relabeling_fact_dates_keep_each_power_change_in_fact_mode():
    from app.generation.services.station_changes_services.station_changes_services import (
        assign_machine_powers_changes_by_year,
        power_row_matches_changes_mode,
    )

    machine = SimpleNamespace(
        machine_name="LM 2500+G4",
        machine_powers=[
            SimpleNamespace(year_number=2021, p_ust=30),
            SimpleNamespace(year_number=2022, p_ust=24),
            SimpleNamespace(year_number=2023, p_ust=24),
            SimpleNamespace(year_number=2024, p_ust=29.75),
            SimpleNamespace(year_number=2025, p_ust=29.75),
        ],
        pgu_submachines=[],
        date_relabing_fact="2022-07-15, 2024-03-04",
        date_update_fact=None,
        date_modernization_power_change_expected=None,
        _fact_display_years=lambda value: [
            int(token.strip()[:4]) for token in value.split(",") if token.strip()
        ] if value else [],
    )

    assign_machine_powers_changes_by_year(machine, 2014, 2031, rounding_digits=1)
    factual_rows = [
        row for row in machine.powers_by_year
        if power_row_matches_changes_mode(row, "fact", {2022: "факт", 2024: "факт"}, None, machine)
    ]

    assert {row["year"] for row in factual_rows} == {2022, 2024}
    assert all(
        not power_row_matches_changes_mode(row, "plan", {2022: "факт", 2024: "факт"}, None, machine)
        for row in factual_rows
    )


def test_expected_modernization_year_overrides_global_fact_year():
    from app.generation.services.station_changes_services.station_changes_services import (
        power_row_matches_changes_mode,
    )

    year_features = {2025: "факт"}
    machine = SimpleNamespace(
        date_modernization_power_change_expected=2025,
        date_relabing_fact=None,
        date_update_fact=None,
    )
    rows = [
        {"year": 2025, "event": event}
        for event in ("before_modernization", "after_modernization", "change_power")
    ]

    assert all(power_row_matches_changes_mode(row, "plan", year_features, None, machine) for row in rows)
    assert not any(power_row_matches_changes_mode(row, "fact", year_features, None, machine) for row in rows)

    fact_machine = SimpleNamespace(
        date_modernization_power_change_expected=2025,
        date_relabing_fact="2025-05-01",
        date_update_fact=None,
        _fact_display_years=lambda value: [2025] if value else [],
    )
    assert power_row_matches_changes_mode(rows[2], "fact", year_features, None, fact_machine)
    assert not power_row_matches_changes_mode(rows[2], "plan", year_features, None, fact_machine)


def test_commission_classification_uses_actual_date_not_actual_year_fields():
    from app.generation.services.station_changes_services.station_changes_services import (
        power_row_matches_changes_mode,
    )

    row = {"year": 2025, "event": "commission"}
    year_features = {2025: "текущий (оценка)"}
    machine = SimpleNamespace(
        date_exploitation=2025,
        date_commission_year=2025,
        date_commission_fact=None,
        date_exploitation_expected=2025,
        _fact_display_years=lambda value: [],
    )

    assert power_row_matches_changes_mode(row, "plan", year_features, 2025, machine)
    assert not power_row_matches_changes_mode(row, "fact", year_features, 2025, machine)

    machine.date_commission_fact = "2025-02-24"
    machine._fact_display_years = lambda value: [2025] if value else []
    assert power_row_matches_changes_mode(row, "fact", year_features, 2025, machine)
    assert not power_row_matches_changes_mode(row, "plan", year_features, 2025, machine)


def test_relabel_date_does_not_create_a_commission_event_from_yearly_power_data():
    from app.generation.services.station_changes_services.station_changes_services import (
        assign_machine_powers_changes_by_year,
        power_row_matches_changes_mode,
    )

    machine = SimpleNamespace(
        machine_name="TG-1",
        machine_powers=[
            SimpleNamespace(year_number=2022, p_ust=67),
            SimpleNamespace(year_number=2023, p_ust=75),
            SimpleNamespace(year_number=2024, p_ust=75),
        ],
        pgu_submachines=[],
        date_commission_fact=None,
        date_joining_fact=None,
        date_exploitation_expected=None,
        date_commission_year=2023,
        date_exploitation=1965,
        date_relabing_fact="2023-11-30",
        date_update_fact=None,
        date_modernization_power_change_expected=None,
        _fact_display_years=lambda value: [2023] if value else [],
    )

    assign_machine_powers_changes_by_year(machine, 2014, 2031, rounding_digits=1)

    assert [row["event"] for row in machine.powers_by_year] == [
        "before_modernization",
        "after_modernization",
        "change_power",
    ]
    assert all(row["year"] == 2023 for row in machine.powers_by_year)
    assert all(
        power_row_matches_changes_mode(row, "fact", {2023: "факт"}, None, machine)
        for row in machine.powers_by_year
    )
    commission_row = {"year": 2023, "event": "commission"}
    assert not power_row_matches_changes_mode(commission_row, "fact", {2023: "факт"}, None, machine)


def test_machine_general_event_year_pattern_shifts_january_first_to_prior_year():
    import re

    from app.generation.services.station_changes_services.station_changes_services import (
        _machine_general_event_year_pattern,
    )

    pattern_2024 = _machine_general_event_year_pattern(2024, 2024)
    pattern_2025 = _machine_general_event_year_pattern(2025, 2025)

    for january_first in (
        "01.01.2025",
        "01-01-2025",
        "01/01/2025",
        "2025-01-01",
        "2025",
        "2024; 2025",
    ):
        assert re.search(pattern_2024, january_first)
        assert not re.search(pattern_2025, january_first)

    for ordinary_2025_date in (
        "15.06.2025",
        "15-06-2025",
        "15/06/2025",
        "2025-06-15",
    ):
        assert re.search(pattern_2025, ordinary_2025_date)
        assert not re.search(pattern_2024, ordinary_2025_date)


def test_january_first_fact_date_is_classified_in_previous_changes_year():
    from app.generation.models.machine.machine_model import Machine
    from app.generation.services.station_changes_services.station_changes_services import (
        _machine_event_years,
        power_row_matches_changes_mode,
    )

    machine = SimpleNamespace(
        date_relabing_fact="01.01.2025",
        date_update_fact=None,
        date_modernization_power_change_expected=2025,
        _fact_display_years=lambda value: Machine._fact_display_years(None, value),
    )
    fact_years, plan_years = _machine_event_years(machine, "change_power")

    fact_row = {"year": 2024, "event": "change_power"}
    plan_row = {"year": 2025, "event": "change_power"}
    year_features = {2024: "факт", 2025: "план"}

    assert fact_years == {2024}
    assert plan_years == {2025}
    assert power_row_matches_changes_mode(fact_row, "fact", year_features, None, machine)
    assert not power_row_matches_changes_mode(fact_row, "plan", year_features, None, machine)
    assert power_row_matches_changes_mode(plan_row, "plan", year_features, None, machine)
    assert not power_row_matches_changes_mode(plan_row, "fact", year_features, None, machine)


def test_station_changes_candidate_filter_uses_card_general_dates():
    from app.generation.services.station_changes_services.station_changes_services import (
        _machine_general_event_year_filter,
    )

    sql = str(_machine_general_event_year_filter(2018, 2031))
    for field in (
        "date_commission_fact",
        "date_decompressing_fact",
        "date_relabing_fact",
        "date_update_fact",
        "date_modernization_power_change_expected",
    ):
        assert field in sql
    assert "machine_power" not in sql.lower()
    assert "date_commission_year" not in sql
    assert "date_exploitation BETWEEN" not in sql


def test_connection_and_detachment_dates_classify_equipment_events_as_fact():
    from app.generation.services.station_changes_services.station_changes_services import (
        power_row_matches_changes_mode,
    )

    year_features = {2025: "текущий (оценка)"}
    machine = SimpleNamespace(
        date_commission_fact=None,
        date_joining_fact="2025-05-01",
        date_decompressing_fact=None,
        date_detatchment_fact="2025-06-01",
        date_exploitation_expected=2025,
        date_decompressing_expected=2025,
        _fact_display_years=lambda value: [int(value[:4])] if value else [],
    )

    commission = {"year": 2025, "event": "commission"}
    decommission = {"year": 2025, "event": "decommission"}
    assert power_row_matches_changes_mode(commission, "fact", year_features, 2025, machine)
    assert power_row_matches_changes_mode(decommission, "fact", year_features, 2025, machine)


def test_changes_mode_buttons_in_template_and_js():
    from pathlib import Path

    tmpl = Path("app/templates/generation/station_changes/station_changes_filters_third_row.html").read_text(
        encoding="utf-8"
    )
    js = Path("app/static/js/generation/station_changes/station_page_logic.js").read_text(encoding="utf-8")
    assert 'name="changes_mode" value="plan"' in tmpl
    assert 'name="changes_mode" value="fact"' in tmpl
    assert 'key not in ["start_year", "end_year", "changes_mode", "page"]' in tmpl
    assert "Планируемые изменения" in tmpl
    assert "Фактические изменения" in tmpl
    assert "setupChangesModeButtons" not in js
    assert "updateHiddenFields" in js


def test_station_changes_passes_years_and_machine_filters_to_loaders():
    from pathlib import Path

    text = Path(
        "app/generation/services/station_changes_services/station_changes_services.py"
    ).read_text(encoding="utf-8")
    assert "start_year=start_year" in text
    assert "end_year=end_year" in text
    assert "tes_machine_type_filter=filters.get(\"tes_machine_type_filter\")" in text
    assert "tes_type_filter=filters.get(\"tes_type_filter\")" in text


def test_regional_district_totals_include_tes_machine_type_rows():
    from pathlib import Path

    text = Path(
        "app/templates/generation/station_changes/aggregated_data/regional_districts/"
        "aggregated_regional_districts_by_station_type.html"
    ).read_text(encoding="utf-8")
    assert "regional_districts_by_tes_machine_types_yearly_p_ust" in text
    assert "tes_machine_type_list" in text


def test_aggregation_rows_with_commission_and_tes_machine_type():
    """Ввод + тип агрегата: строки агрегации по регионам не пустые."""
    station = SimpleNamespace(
        regional_district=SimpleNamespace(id=7, regional_energy_systems=[]),
        id_energy_unit=None,
        id_station_type=10,
        id_regional_energy_system=None,
        regional_energy_system_obj=None,
    )
    machine = SimpleNamespace(
        event_types={"commission"},
        is_archived=False,
        machine_station=station,
        machine_tes_types=[],
        machine_fuels=[],
        id_tes_machine_type=55,
        powers_by_year=[
            {"year": 2026, "p_ust": "15", "event": "commission"},
        ],
    )
    rows = get_full_aggregation_rows([machine])
    assert len(rows) == 1
    assert rows[0].regional_district_id == 7
    assert rows[0].tes_machine_type_id == 55
    assert rows[0].event_type == "commission"
    assert rows[0].p_ust == Decimal("15")
