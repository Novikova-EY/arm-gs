import pytest
from types import SimpleNamespace

from app.generation.services.station_changes_services.export_station_changes_services import (
    PRIL2_DASH,
    PRIL2_FOOTNOTES,
    HIERARCHY_EXPORT_DEFAULT,
    HIERARCHY_EXPORT_PRIL_B,
    HIERARCHY_EXPORT_PRIL2,
    _compute_station_changes_column_layout,
    _get_sum_years_and_header,
    _pril2_empty_text,
    _write_combined_totals_block,
    _write_machine_power_rows,
    _write_rd_station_data_rows,
    _pril2_mw_value,
    _pril2_object_mw_cell,
    _pril2_row_period_total,
    _power_row_machine_name,
    _power_row_machine_number,
    _should_split_machine_identity,
    _write_machine_identity_cells,
)


def test_sum_years_excludes_current_year_and_shows_sipr_header_when_current_is_start():
    sum_years, header = _get_sum_years_and_header(2025, 2031, 2025)
    assert sum_years == [2026, 2027, 2028, 2029, 2030, 2031]
    assert header == "2026–2031 гг."


def test_sum_years_excludes_current_year_inside_range_and_marks_header():
    sum_years, header = _get_sum_years_and_header(2025, 2031, 2027)
    assert sum_years == [2025, 2026, 2028, 2029, 2030, 2031]
    assert header == "2025–2031 гг.\n(без 2027 г.)"


def test_sum_years_when_current_year_is_none_sums_all_years():
    sum_years, header = _get_sum_years_and_header(2025, 2031, None)
    assert sum_years == [2025, 2026, 2027, 2028, 2029, 2030, 2031]
    assert header == "2025–2031 гг."


def test_current_year_export_header_is_marked_expected_reference(monkeypatch):
    from app.generation.services.station_changes_services import export_station_changes_services

    monkeypatch.setattr(
        export_station_changes_services,
        "get_year_feature_dict",
        lambda: {2026: "текущий (оценка)", 2027: "план"},
    )
    monkeypatch.setattr(export_station_changes_services, "get_current_year", lambda: 2026)

    layout = _compute_station_changes_column_layout(2026, 2027, [], "Документ-основание")

    assert layout["year_headers"] == ["2026 г.\n(ожидается, справочно)", "2027 г."]


def test_combined_totals_use_reference_station_type_order_including_snee():
    writes = []

    class Worksheet:
        def write(self, row, col, value, cell_format=None):
            writes.append((row, col, value))

    station_types = {1: "АЭС", 2: "ТЭС", 3: "СНЭЭ", 4: "ВЭС", 0: "Не указано"}
    _write_combined_totals_block(
        worksheet=Worksheet(),
        merge_if_needed=lambda *args: None,
        text_center_format=None,
        label="ОЭС Юга",
        events_years_map={},
        station_type_events_map={},
        event_types=[("commission", "Ввод мощности")],
        station_type_names=station_types,
        export_years=[2025],
        sum_years=[2025],
        subject_col=0,
        gen_company_col=1,
        station_name_col=2,
        event_col=3,
        station_type_col=4,
        machine_num_col=5,
        machine_name_col=6,
        fuel_col=7,
        years_start_col=8,
        all_years_col=9,
        note_col=10,
        max_merged_row_by_col={},
        current_row=0,
    )

    type_rows = [value for _row, col, value in writes if col == 4]
    assert type_rows == ["Всего", "АЭС", "ТЭС", "СНЭЭ", "ВЭС"]


def test_export_russia_ees_totals_pass_station_type_maps():
    """Регрессия QA C: итоги России/ЕЭС должны получать карту по типам станций."""
    from pathlib import Path

    text = Path(
        "app/generation/services/station_changes_services/export_station_changes_services.py"
    ).read_text(encoding="utf-8")
    assert "aggregate_changes_total_energy_system_types_by_station_types" in text
    assert "total_by_station_map" in text
    assert 'write_combined_totals_block("Итого\\nпо электроэнергетическим системам России", total_events_map, {})' not in text
    assert "_write_machine_identity_cells(" in text
    assert "_write_rd_station_data_rows(" in text
    assert text.count("_run_station_changes_hierarchy_export(") >= 3


def _mod_machine(**kwargs):
    defaults = dict(
        event_types={"before_modernization", "after_modernization", "change_power"},
        machine_number="7",
        machine_name="ПГУ-1",
        display_name="К-215-130 (К-300-240)",
        display_name_before="К-215-130",
        display_name_after="К-300-240",
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_export_machine_number_only_on_before_modernization():
    machine = _mod_machine()
    assert _power_row_machine_number(machine, {"event": "before_modernization"}) == "7"
    assert _power_row_machine_number(machine, {"event": "after_modernization"}) == ""
    assert _power_row_machine_number(machine, {"event": "change_power"}) == ""


def test_export_machine_name_splits_before_after_modernization():
    machine = _mod_machine()
    assert _power_row_machine_name(machine, {"event": "before_modernization"}) == "К-215-130"
    assert _power_row_machine_name(machine, {"event": "after_modernization"}) == "К-300-240"
    assert _power_row_machine_name(machine, {"event": "change_power"}) == ""


def test_export_pgu_part_name_and_number_from_power_row():
    machine = _mod_machine()
    row = {
        "event": "before_modernization",
        "display_machine_name": "ПТ-1",
        "display_machine_number": "2",
    }
    assert _power_row_machine_name(machine, row) == "ПТ-1"
    assert _power_row_machine_number(machine, row) == "2"
    after = {**row, "event": "after_modernization"}
    assert _power_row_machine_number(machine, after) == ""
    assert _power_row_machine_name(machine, after) == ""


def test_export_same_machine_name_only_on_before_modernization():
    machine = _mod_machine(
        machine_name="ПТ-80-130/13",
        display_name="ПТ-80-130/13",
        display_name_before=None,
        display_name_after=None,
    )
    assert _power_row_machine_name(machine, {"event": "before_modernization"}) == "ПТ-80-130/13"
    assert _power_row_machine_name(machine, {"event": "after_modernization"}) == ""
    assert _power_row_machine_name(machine, {"event": "change_power"}) == ""


def test_export_empty_machine_number_is_dash_for_non_mod():
    machine = SimpleNamespace(event_types={"commission"}, machine_number=None, machine_name="ВЭУ")
    assert _power_row_machine_number(machine, {"event": "commission"}) == "–"


def test_write_machine_identity_does_not_merge_on_modernization():
    writes = []
    merges = []

    class _Ws:
        def write(self, r, c, value, fmt=None):
            writes.append((r, c, value))

    def merge_if_needed(r1, c1, r2, c2, value, fmt=None):
        merges.append((r1, c1, r2, c2, value))

    machine = _mod_machine()
    rows = [
        {"event": "before_modernization"},
        {"event": "after_modernization"},
        {"event": "change_power"},
    ]
    assert _should_split_machine_identity(machine, rows) is True
    _write_machine_identity_cells(
        worksheet=_Ws(),
        merge_if_needed=merge_if_needed,
        cell_format=None,
        machine=machine,
        power_rows=rows,
        first_row=10,
        last_row=12,
        machine_num_col=5,
        machine_name_col=6,
    )
    assert merges == []
    assert (10, 5, "7") in writes
    assert (11, 5, "") in writes
    assert (12, 5, "") in writes
    assert (10, 6, "К-215-130") in writes
    assert (11, 6, "К-300-240") in writes
    assert (12, 6, "") in writes


@pytest.mark.parametrize("use_pril2_row_format", [False, True])
def test_station_type_repeats_on_modernization_rows_in_appendices_b_and_2(use_pril2_row_format):
    assert HIERARCHY_EXPORT_PRIL_B.repeat_station_type_for_modernization is True
    assert HIERARCHY_EXPORT_PRIL2.repeat_station_type_for_modernization is True
    assert HIERARCHY_EXPORT_DEFAULT.repeat_station_type_for_modernization is False

    writes = []
    merges = []

    class _Ws:
        def write(self, row, col, value, fmt=None):
            writes.append((row, col, value))

    def merge_if_needed(r1, c1, r2, c2, value, fmt=None):
        merges.append((r1, c1, r2, c2, value))

    station = SimpleNamespace(
        regional_district=SimpleNamespace(name_full="Область", name="Обл."),
        name="Электростанция",
        station_type=SimpleNamespace(name="ТЭС"),
        id_station_type=1,
    )
    machine = _mod_machine(
        fuel_so="Газ",
        gen_company=SimpleNamespace(name="Компания"),
        change_document=None,
    )
    power_rows = [
        {"event": event, "year": 2025, "p_ust": 10}
        for event in ("before_modernization", "after_modernization", "change_power")
    ]

    _write_rd_station_data_rows(
        worksheet=_Ws(),
        merge_if_needed=merge_if_needed,
        text_center_format=None,
        rd_station_plans=[(station, len(power_rows), [(machine, power_rows)])],
        current_row=0,
        rd_id=1,
        ues_id=1,
        union_energy_system_names={1: "ОЭС"},
        energy_unit_names={},
        subject_col=0,
        gen_company_col=1,
        station_name_col=2,
        event_col=3,
        station_type_col=4,
        machine_num_col=5,
        machine_name_col=6,
        fuel_col=7,
        years_start_col=8,
        all_years_col=9,
        note_col=10,
        export_years=[2025],
        sum_years=[2025],
        event_types=[
            ("before_modernization", "До модернизации"),
            ("after_modernization", "После модернизации"),
            ("change_power", "Изменение мощности"),
        ],
        station_type_names={1: "ТЭС"},
        use_pril2_row_format=use_pril2_row_format,
        repeat_station_type_for_modernization=True,
    )

    station_type_values = [value for _row, col, value in writes if col == 4]
    assert station_type_values == ["ТЭС", "ТЭС", "ТЭС"]
    assert not any(c1 == 4 for _r1, c1, _r2, _c2, _value in merges)


def test_export_routes_pass_changes_mode():
    from pathlib import Path

    text = Path("app/generation/routes/station_changes/station_changes_routes.py").read_text(
        encoding="utf-8"
    )
    assert 'filters["changes_mode"] = _resolve_changes_mode_from_request()' in text
    assert '"changes_mode": _resolve_changes_mode_from_request()' in text
    assert "_resolve_start_year" in text
    assert 'STATION_CHANGES_EXPORT_PAYLOAD_VERSION = 11' in text


def test_start_year_selection_is_not_clamped_to_2022():
    from app.generation.routes.station_changes.station_changes_routes import _resolve_start_year

    assert _resolve_start_year("2014", 2024) == 2014
    assert _resolve_start_year(None, 2024) == 2024
    assert _resolve_start_year("invalid", 2014) == 2014


def test_excel_power_row_writer_exports_correctly_rounded_modernization_delta():
    from decimal import Decimal

    from app.generation.services.station_changes_services.station_changes_services import (
        assign_machine_powers_changes_by_year,
    )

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

    for pril2_format in (False, True):
        writes = []

        class Worksheet:
            def write(self, row, col, value, cell_format=None):
                writes.append((row, col, value))

        _write_machine_power_rows(
            worksheet=Worksheet(),
            text_center_format=None,
            filtered_power_rows=machine.powers_by_year,
            current_row=0,
            event_col=0,
            years_start_col=1,
            all_years_col=2,
            export_years=[2024],
            sum_years=[2024],
            event_types=[("change_power", "Изменение мощности")],
            use_pril2_row_format=pril2_format,
        )

        assert any(row == 2 and col == 1 and value == Decimal("0.5") for row, col, value in writes)


def test_pril2_dash_and_empty_mw():
    assert PRIL2_DASH == "–"
    assert _pril2_empty_text(None) == "–"
    assert _pril2_empty_text("–") == "–"
    assert _pril2_empty_text("Газ") == "Газ"
    assert _pril2_mw_value(None) == 0
    assert _pril2_mw_value(0) == 0
    assert _pril2_mw_value(-3) == -3
    assert _pril2_mw_value(53) == 53
    assert _pril2_object_mw_cell(None) is None
    assert _pril2_object_mw_cell(0) is None
    assert _pril2_object_mw_cell(-3) == -3
    assert _pril2_object_mw_cell(53) == 53


def test_pril2_period_total_is_per_row_not_station_sum():
    sum_years = [2026, 2027, 2028, 2029, 2030, 2031]
    assert _pril2_row_period_total(2026, 53, sum_years) == 53
    assert _pril2_row_period_total(2026, 168, sum_years) == 168
    assert _pril2_row_period_total(2025, 75, sum_years) is None
    assert _pril2_row_period_total(2026, -3, sum_years) == -3


def test_pril2_form_source_matches_etalon_layout():
    from pathlib import Path

    text = Path(
        "app/generation/services/station_changes_services/export_station_changes_services.py"
    ).read_text(encoding="utf-8")
    assert '"Тип электростанции1)"' in text
    assert '"Документ-основание1)"' in text
    assert "STATION_CHANGES_STATIC_HEADERS_PRIL2" in text
    assert 'f"A5:{last_col_name}5"' in text
    assert "repeat_rows=(6, 7)" in text
    assert "worksheet.hide_zero()" in text
    assert "_pril2_object_mw_cell(val)" in text
    assert "_write_pril2_footnotes(" in text
    assert "last_col_name, workbook" in text
    assert len(PRIL2_FOOTNOTES) == 7
    assert PRIL2_FOOTNOTES[0][0] == "Примечания"
    assert PRIL2_FOOTNOTES[1][0].startswith("1)")
    assert "Загорской ГАЭС-2" in PRIL2_FOOTNOTES[2][0]
    routes = Path("app/generation/routes/station_changes/station_changes_routes.py").read_text(
        encoding="utf-8"
    )
    assert "Форма «Приложение 2» всегда с итогами" in routes


