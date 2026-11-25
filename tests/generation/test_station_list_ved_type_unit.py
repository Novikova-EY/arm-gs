from types import SimpleNamespace


def _machine(
    group_type,
    tes_type,
    year=2025,
    version_id=7,
    equipment_group_id=17375,
    other_types=(),
):
    equipment_group = None
    if group_type is not None:
        equipment_group = SimpleNamespace(
            station_type=SimpleNamespace(name=group_type)
        )
    yearly_types = []
    for type_year, type_name in [(year, tes_type), *other_types]:
        if type_name is not None:
            yearly_types.append(
                SimpleNamespace(
                    year_number=type_year,
                    database_version_id=version_id,
                    tes_type=SimpleNamespace(name=type_name),
                )
            )
    machine_fuel_param = None
    if equipment_group_id is not None:
        machine_fuel_param = SimpleNamespace(
            equipment_group_id=equipment_group_id,
            database_version_id=version_id,
        )
    return SimpleNamespace(
        equipment_group=equipment_group,
        machine_fuel_param=machine_fuel_param,
        machine_tes_types=yearly_types,
    )


def test_station_list_ved_type_comes_from_previous_year_tes_for_group_member(monkeypatch):
    import app.generation.services.station_services.groupped_services as grouped
    import app.common.services.get_services.years.years_get_services as years

    monkeypatch.setattr(years, "get_current_year", lambda: 2026)
    monkeypatch.setattr(grouped, "get_current_db_version_id", lambda: 7)

    machines = [
        _machine("ТЭЦ", "КЭС"),
        _machine("КЭС", "КЭС"),
        _machine("ТЭЦ", "ТЭЦ", year=2024),
        _machine("КЭС", "ТЭЦ", version_id=6),
        _machine(None, "КЭС", equipment_group_id=None),
        _machine("КЭС", "ТЭЦ", other_types=[(2024, "КЭС")]),
    ]

    grouped._attach_machine_ved_types(machines)

    assert [machine.station_ved_type for machine in machines] == [
        "КЭС",
        "КЭС",
        None,
        None,
        None,
        "ТЭЦ",
    ]
    assert [machine.station_ved_tes_mismatch for machine in machines] == [
        False,
        False,
        False,
        False,
        False,
        True,
    ]


def test_station_list_ved_filter_has_previous_year_comparison_and_ui_controls():
    from pathlib import Path

    filters = Path(
        "app/generation/services/station_services/filters_services.py"
    ).read_text(encoding="utf-8")
    template = Path("app/templates/generation/stations/stations.html").read_text(
        encoding="utf-8"
    )
    controls = Path(
        "app/templates/generation/stations/station_filters_third_row.html"
    ).read_text(encoding="utf-8")
    rows = Path("app/templates/generation/stations/station_rows.html").read_text(
        encoding="utf-8"
    )
    script = Path("app/static/js/generation/stations/station_page_logic.js").read_text(
        encoding="utf-8"
    )

    assert 'year = get_current_year() - 1' in filters
    assert 'MachineFuelParam.equipment_group_id.isnot(None)' in filters
    assert 'ved_tes_mismatch' in filters
    assert "name=\"ved_type_filter\"" in template
    assert 'id="ved-tes-mismatch-toggle"' in controls
    assert controls.index("id=\"ved-tes-mismatch-toggle\"") < controls.index("Станции &gt; 100 МВт")
    assert "VED ≠ ТЭС" not in template
    assert "station_ved_tes_mismatch" in rows
    assert "ved-tes-mismatch-toggle" in script
    assert "getAttribute('aria-pressed') === 'true'" in script
    assert "url.searchParams.delete('ved_tes_mismatch')" in script
