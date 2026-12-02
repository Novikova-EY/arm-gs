from pathlib import Path

from flask import Flask
from sqlalchemy.dialects import postgresql
from werkzeug.datastructures import MultiDict


def test_station_equipment_group_type_filter_is_parsed_and_active(monkeypatch):
    import app.generation.services.station_services.filters_services as filters

    monkeypatch.setattr(filters, "get_filter_start_year", lambda: 2026)
    monkeypatch.setattr(filters, "get_filter_end_year", lambda: 2042)
    args = MultiDict(
        [
            ("equipment_group_type_filter", "17"),
            ("equipment_group_type_filter", "__none__"),
        ]
    )

    with Flask(__name__).test_request_context():
        parsed = filters.extract_filters_from_args(args)

    assert parsed["equipment_group_type_filter"] == ["17", "__none__"]
    assert filters.has_any_filters(args)


def test_station_equipment_group_type_filter_scopes_type_and_missing_values(monkeypatch):
    import app.electrical_intensity.models  # noqa: F401
    import app.generation.models.station.station_model  # noqa: F401
    from app.generation.models.station.station_model import Station
    import app.generation.services.station_services.filters_services as filters

    monkeypatch.setattr(filters, "get_current_db_version_id", lambda: 7)
    app = Flask(__name__)
    with app.test_request_context():
        type_condition = filters.build_station_equipment_group_type_filter(Station, ["17"])
        none_condition = filters.build_station_equipment_group_type_filter(Station, ["__none__"])

    type_sql = str(type_condition.compile(dialect=postgresql.dialect()))
    none_sql = str(none_condition.compile(dialect=postgresql.dialect()))

    assert "gs_fue_equipment_group_type_stations" in type_sql
    assert "gs_sys_equipment_groups" in type_sql
    assert "equipment_group_type_id" in type_sql
    assert "database_version_id" in type_sql
    assert "NOT (EXISTS" in none_sql
    assert "equipment_group_type_id IS NOT NULL" in none_sql


def test_station_list_displays_equipment_group_type_column_after_tes_machine_type():
    template = Path("app/templates/generation/stations/stations.html").read_text(encoding="utf-8")
    rows = Path("app/templates/generation/stations/station_rows.html").read_text(encoding="utf-8")
    scripts = Path(
        "app/templates/generation/stations/scripts/station_list_scripts.html"
    ).read_text(encoding="utf-8")

    tes_type_index = template.index("Тип <br>агрегата <br>ТЭС")
    equipment_group_type_index = template.index("Тип группы<br>оборудования")
    assert tes_type_index < equipment_group_type_index
    pgu_rows = Path(
        "app/templates/generation/stations/_pgu_components_only_rows.html"
    ).read_text(encoding="utf-8")
    assert 'name="equipment_group_type_filter"' in template
    assert "machine.equipment_group.name if machine.equipment_group else" in rows
    assert "machine.equipment_group.name if machine.equipment_group else" in pgu_rows
    assert "station_equipment_group_type_names_map" not in rows
    assert '"equipment_group_type_filter"' in scripts
