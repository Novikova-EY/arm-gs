from pathlib import Path

from flask import Flask
from sqlalchemy.dialects import postgresql
from werkzeug.datastructures import MultiDict


def test_station_list_energy_zone_number_filter_parses_and_counts_as_active(monkeypatch):
    import app.generation.services.station_services.filters_services as filters

    monkeypatch.setattr(filters, "get_filter_start_year", lambda: 2026)
    monkeypatch.setattr(filters, "get_filter_end_year", lambda: 2042)
    query_args = MultiDict(
        [
            ("energy_zone_number_filter", "3"),
            ("energy_zone_number_filter", "4"),
        ]
    )

    with Flask(__name__).test_request_context():
        parsed = filters.extract_filters_from_args(query_args)

    assert parsed["energy_zone_number_filter"] == ["3", "4"]
    assert filters.has_any_filters(query_args)


def test_station_list_energy_zone_number_filter_targets_region_zone_number():
    import app.electrical_intensity.models  # noqa: F401
    import app.generation.services.station_services.station_services as station_services

    condition = station_services._station_energy_zone_number_sql_filter(["3", "4"])
    compiled = str(
        condition.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "gs_sys_energy_zones.number IN ('3', '4')" in compiled
    assert "gs_sys_regional_districts" in compiled
    assert "NOT (EXISTS" in compiled
    assert "gs_sys_energy_system_types.name" in compiled
    assert "'ТИТЭС'" in compiled


def test_station_list_energy_zone_number_filter_is_between_type_and_union_filters():
    template = Path(
        "app/templates/generation/stations/station_filters_first_row.html"
    ).read_text(encoding="utf-8")
    script = Path(
        "app/static/js/generation/stations/station_filters_first_row.js"
    ).read_text(encoding="utf-8")

    type_index = template.index('id="energy_system_type"')
    zone_index = template.index('id="energy_zone_number_filter"')
    union_index = template.index('id="union_energy_system"')

    assert type_index < zone_index < union_index
    assert 'name="energy_zone_number_filter"' in template
    assert 'data-placeholder="№ ЭЗ" title="№ ЭЗ"' in template
    assert "'№ ЭЗ'" in script
    assert "#energy_zone_number_filter" in script
