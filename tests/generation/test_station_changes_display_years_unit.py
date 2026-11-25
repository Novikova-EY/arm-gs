from pathlib import Path

from app.generation.services.station_changes_services.station_changes_services import (
    _station_changes_current_year,
    _station_changes_display_years,
    _station_changes_total_years,
)


def test_station_changes_page_defaults_start_year_to_current_year(monkeypatch):
    from app.generation.routes.station_changes import station_changes_routes

    monkeypatch.setattr(station_changes_routes, "_station_changes_current_year", lambda: 2025)
    resolve_start_year = station_changes_routes._resolve_station_changes_start_year
    resolve_end_year = station_changes_routes._resolve_station_changes_end_year

    assert resolve_start_year(None, "plan", 2014) == 2025
    assert resolve_start_year(None, "fact", 2014) == 2020
    assert resolve_start_year(2018, "plan", 2014) == 2025
    assert resolve_start_year(2018, "fact", 2014) == 2018
    assert resolve_end_year(None, "fact") == 2025
    assert resolve_end_year(None, "plan") == 2031
    assert resolve_end_year(2031, "plan") == 2031


def test_station_changes_current_year_uses_current_estimate_feature():
    assert _station_changes_current_year({2024: "факт", 2025: "Текущий (оценка)", 2026: "план"}) == 2025


def test_planned_changes_table_starts_at_current_year_and_skips_fact_years():
    years = _station_changes_display_years(
        start_year=2022,
        end_year=2028,
        changes_mode="plan",
        year_features={2022: "план", 2023: "факт", 2024: "план", 2025: "текущий (оценка)", 2026: "факт", 2027: "план", 2028: "план"},
        current_year=2024,
    )

    assert years == [2024, 2025, 2027, 2028]


def test_planned_changes_table_keeps_selected_start_if_after_current_year():
    years = _station_changes_display_years(
        start_year=2026,
        end_year=2028,
        changes_mode="plan",
        year_features={2026: "факт", 2027: "план", 2028: "план"},
        current_year=2024,
    )

    assert years == [2027, 2028]


def test_fact_mode_displays_previous_five_years_and_current_year():
    years = _station_changes_display_years(
        start_year=2018,
        end_year=2032,
        changes_mode="fact",
        year_features={},
        current_year=2026,
    )

    assert years == [2021, 2022, 2023, 2024, 2025, 2026]


def test_fact_mode_display_years_still_respect_selected_range():
    years = _station_changes_display_years(
        start_year=2023,
        end_year=2025,
        changes_mode="fact",
        year_features={},
        current_year=2026,
    )

    assert years == [2023, 2024, 2025]


def test_fact_totals_include_fact_years_and_current_year_in_selected_range():
    years = _station_changes_total_years(
        start_year=2021,
        end_year=2030,
        changes_mode="fact",
        year_features={
            2021: "факт",
            2023: "Факт (уточн.)",
            2026: "текущий (оценка)",
            2027: "план",
        },
        current_year=2026,
    )

    assert years == [2021, 2023, 2026]


def test_fact_totals_exclude_current_year_outside_selected_range():
    years = _station_changes_total_years(
        start_year=2021,
        end_year=2025,
        changes_mode="fact",
        year_features={2021: "факт", 2026: "текущий (оценка)"},
        current_year=2026,
    )

    assert years == [2021]


def test_plan_totals_still_include_only_plan_years():
    years = _station_changes_total_years(
        start_year=2021,
        end_year=2026,
        changes_mode="plan",
        year_features={2021: "факт", 2022: "план", 2023: "план", 2024: "текущий (оценка)"},
    )

    assert years == [2022, 2023]


def test_station_changes_templates_iterate_only_display_years():
    template_root = Path("app/templates/generation/station_changes")
    year_templates = [
        path for path in template_root.rglob("*.html")
        if "range(start_year, end_year + 1)" in path.read_text(encoding="utf-8")
    ]

    assert not year_templates
    table_template = (template_root / "station_changes.html").read_text(encoding="utf-8")
    assert "for year in display_years" in table_template
    assert "display_years|length + 1" in table_template
    assert "current_year_marker" in table_template
    filter_template = (template_root / "station_changes_filters_third_row.html").read_text(encoding="utf-8")
    assert 'key not in ["start_year", "end_year", "changes_mode", "page"]' in filter_template
    assert 'name="changes_mode" value="fact"' in filter_template
    assert 'name="changes_mode" value="plan"' in filter_template

    total_templates = (template_root / "aggregated_data").rglob("*.html")
    for path in total_templates:
        template = path.read_text(encoding="utf-8")
        assert "plan_years" not in template
