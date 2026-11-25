# -*- coding: utf-8 -*-
"""Unit tests for Appendix A (Приложение А) export helpers."""

from datetime import date
from io import BytesIO
from types import SimpleNamespace

import pytest
import xlsxwriter
from openpyxl import load_workbook

from app.common.services.help_services import NBSP, apply_excel_nbsp_patterns, to_excel_nbsp
from app.generation.services.station_services.export_station_application_a_helpers import (
    DPM_VIE_NOTE_TEXT,
    appendix_a_station_sort_key,
    append_energy_unit_header_if_needed,
    build_machine_appendix_a_note,
    display_appendix_a_machine_number,
    fuel_rowspan_key,
    keep_machine_for_appendix_a_as_of,
    machine_queue_sort_key,
    norilsk_taimyr_ees_label,
    norilsk_taimyr_file_label,
    regional_energy_system_filter_for_stations,
    regional_energy_system_ids_for_stations,
    regional_energy_system_name_full_for_station,
    should_show_energy_unit_header,
    station_name_number_sort_key,
    subject_has_dpm_vie_basis,
    territory_name_genitive,
    write_appendix_a_note,
    configure_appendix_a_page,
    synchronize_appendix_a_layout,
    write_appendix_a_header,
)


def test_appendix_a_header_matches_approved_sipr_layout():
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    worksheet = workbook.add_worksheet("Приложение А")
    reference_widths = [
        27.33203125, 17.6640625, 12.6640625, 26.33203125, 12.0,
        12.6640625, 7.33203125, 7.33203125, 7.33203125, 7.33203125,
        7.33203125, 7.33203125, 7.33203125, 28.33203125,
    ]
    for column, width in enumerate(reference_widths):
        worksheet.set_column(column, column, width)
    year_headers = [
        "По состоянию на 01.01.2025",
        "2025\u00a0г.",
        "2026\u00a0г.",
        "2027\u00a0г.",
        "2028\u00a0г.",
        "2029\u00a0г.",
        "2030\u00a0г.",
        "2031\u00a0г.",
    ]

    write_appendix_a_header(
        workbook,
        worksheet,
        year_headers=year_headers,
        sipr_end=2031,
        has_dpm_vie=False,
    )
    configure_appendix_a_page(worksheet, print_last_row=65)
    workbook.close()
    synchronize_appendix_a_layout(output)

    sheet = load_workbook(BytesIO(output.getvalue())).active
    assert sheet["A1"].value == "ПРИЛОЖЕНИЕ А"
    assert sheet["A2"].value == (
        "Перечень электростанций, действующих и планируемых к сооружению, "
        "расширению, модернизации и выводу из эксплуатации"
    )
    assert sheet["A4"].value == (
        "Таблица А.1\u00a0–\u00a0Перечень действующих электростанций с указанием состава "
        "генерирующего оборудования и планов по выводу из эксплуатации, реконструкции "
        "(модернизации или\u00a0перемаркировке), вводу в эксплуатацию генерирующего "
        "оборудования в период до 2031\u00a0года"
    )
    assert [sheet.cell(5, column).value for column in range(6, 14)] == year_headers
    assert sheet["F6"].value == "Установленная мощность, МВт"
    assert {str(merged) for merged in sheet.merged_cells.ranges} == {
        "A1:N1", "A2:N2", "A3:N3", "A4:N4", "A5:A6", "B5:B6", "C5:C6",
        "D5:D6", "E5:E6", "F6:M6", "N5:N6",
    }
    assert sheet["A1"].font.name == "Times New Roman"
    assert sheet["A1"].font.sz == 13
    assert sheet["A1"].font.bold is True
    assert sheet["A1"].alignment.horizontal == "center"
    assert sheet["A1"].alignment.vertical == "top"
    assert sheet["A4"].font.sz == 13
    assert sheet["A4"].alignment.horizontal == "justify"
    assert sheet["F5"].font.sz == 10
    assert sheet["F5"].alignment.horizontal == "center"
    assert sheet["F5"].alignment.vertical == "center"
    assert sheet.row_dimensions[4].height == pytest.approx(39.9)
    assert sheet.row_dimensions[5].height == pytest.approx(26.4)
    assert sheet.row_dimensions[6].height == pytest.approx(13.8)
    actual_widths = [sheet.column_dimensions[chr(65 + index)].width for index in range(14)]
    assert actual_widths == reference_widths
    assert len(set(actual_widths[6:13])) == 1
    assert actual_widths[6] == 7.33203125
    assert sheet.page_setup.orientation == "landscape"
    assert str(sheet.page_setup.paperSize) == "8"
    assert sheet.page_setup.scale == 68
    assert sheet.page_setup.fitToWidth is None
    assert sheet.page_setup.fitToHeight is None
    assert sheet.page_setup.firstPageNumber == 1
    assert sheet.page_setup.useFirstPageNumber is True
    assert sheet.sheet_properties.pageSetUpPr.fitToPage is None
    assert sheet.print_title_rows == "$5:$6"
    assert sheet.print_area == "'Приложение А'!$A$1:$N$65"
    assert sheet.page_margins.left == pytest.approx(1.1811023622047245)
    assert sheet.page_margins.right == pytest.approx(0.5905511811023623)
    assert sheet.page_margins.top == pytest.approx(0.7874015748031497)
    assert sheet.page_margins.bottom == pytest.approx(0.7874015748031497)
    assert sheet.page_margins.header == pytest.approx(0.5118110236220472)
    assert sheet.page_margins.footer == pytest.approx(0.5118110236220472)
    assert sheet.HeaderFooter.scaleWithDoc is False
    assert sheet.oddFooter.center.text == "&P"
    assert sheet.sheet_view.view == "pageBreakPreview"
    assert sheet.sheet_view.showZeros is False


def test_appendix_a_page_breaks_do_not_split_station_blocks():
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    worksheet = workbook.add_worksheet("Приложение А")

    configure_appendix_a_page(
        worksheet,
        print_last_row=65,
        station_block_ranges=[(1, 6), (7, 17), (18, 31), (32, 45), (46, 57)],
    )
    workbook.close()

    sheet = load_workbook(BytesIO(output.getvalue())).active
    assert [page_break.id for page_break in sheet.row_breaks.brk] == [23, 51]


def test_appendix_a_dpm_marker_keeps_centered_header_format():
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    worksheet = workbook.add_worksheet("Приложение А")
    write_appendix_a_header(
        workbook,
        worksheet,
        year_headers=["По состоянию на 01.01.2025"] + [f"{year}\u00a0г." for year in range(2025, 2032)],
        sipr_end=2031,
        has_dpm_vie=True,
    )
    workbook.close()

    cell = load_workbook(BytesIO(output.getvalue())).active["D5"]
    assert cell.value == "Тип генерирующего оборудования1)"
    assert cell.font.name == "Times New Roman"
    assert cell.font.sz == 10
    assert cell.alignment.horizontal == "center"
    assert cell.border.left.style == "thin"


# --- 1. empty station number → dash ---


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
def test_display_appendix_a_machine_number(raw, expected):
    assert display_appendix_a_machine_number(raw) == expected


# --- 2. notes: fact current year with exact dates; past years silent ---


def _machine(**kwargs):
    defaults = dict(
        date_commission_fact=None,
        date_joining_fact=None,
        date_relabing_fact=None,
        date_decompressing_fact=None,
        date_exploitation=None,
        date_exploitation_expected=None,
        date_commission_year=None,
        date_decompressing_expected=None,
        date_modernization_power_change_expected=None,
        date_modernization_no_power_change_expected=None,
        is_archived=False,
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_note_fact_decommission_uses_year_not_exact_date():
    m = _machine(date_decompressing_fact="30.09.2025")
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Вывод из эксплуатации в 2025 г."


def test_note_fact_commission_uses_year_not_exact_date():
    m = _machine(date_commission_fact="2025-03-01")
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Ввод в эксплуатацию в 2025 г."


def test_note_past_year_fact_omitted():
    m = _machine(
        date_commission_fact="10.05.2024",
        date_decompressing_fact="01.08.2024",
        date_relabing_fact="12.12.2024",
        date_joining_fact="02.02.2024",
    )
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == ""


def test_note_fact_relabing_dates_are_grouped_under_one_label():
    m = _machine(date_relabing_fact="20.04.2025; 22.04.2025")
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Перемаркировка 20.04.2025, 22.04.2025"


def test_note_fact_relabing_not_modernization():
    m = _machine(
        date_relabing_fact="20.04.2025",
        date_modernization_power_change_expected=2025,
    )
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Перемаркировка 20.04.2025"
    assert "модернизация" not in note


def test_note_fact_joining_not_commission():
    m = _machine(
        date_joining_fact="11.11.2025",
        date_commission_fact="11.11.2025",
        date_exploitation=2025,
    )
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Присоединение 11.11.2025"
    assert "Ввод в эксплуатацию" not in note


def test_note_multiple_fact_events_combined():
    m = _machine(
        date_commission_fact="01.02.2025",
        date_relabing_fact="15.03.2025",
    )
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Ввод в эксплуатацию в 2025 г., перемаркировка 15.03.2025"


def test_note_planned_commission_from_card_ves_ses_snee():
    """Ручные ВЭС/СЭС/СНЭЭ: плановый ввод из карточки «в … г.»."""
    m = _machine(date_exploitation_expected=2026)
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Ввод в эксплуатацию в 2026 г."

    m2 = _machine(date_exploitation=2027)
    note2 = build_machine_appendix_a_note(m2, fact_year=2025, all_years=range(2024, 2032))
    assert note2 == "Ввод в эксплуатацию в 2027 г."


def test_power_change_modernization_uses_short_label():
    m = _machine(date_modernization_power_change_expected=2026)
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Модернизация в 2026 г."


def test_no_power_change_modernization_is_omitted():
    m = _machine(date_modernization_no_power_change_expected=2026)
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == ""


def test_only_power_change_modernization_is_reported():
    m = _machine(
        date_modernization_power_change_expected=2026,
        date_modernization_no_power_change_expected=2027,
    )
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Модернизация в 2026 г."


def test_different_planned_event_types_are_separated_by_comma():
    m = _machine(
        date_exploitation_expected=2026,
        date_decompressing_expected=2027,
    )
    note = build_machine_appendix_a_note(m, fact_year=2025, all_years=range(2024, 2032))
    assert note == "Ввод в эксплуатацию в 2026 г., вывод из эксплуатации в 2027 г."


# --- 5. DPM VIE detection ---


def test_appendix_a_note_has_no_frame_borders_and_matches_reference_style():
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    worksheet = workbook.add_worksheet("Приложение А")
    write_appendix_a_note(
        workbook,
        worksheet,
        DPM_VIE_NOTE_TEXT,
        row_index=6,
        end_column_index=13,
    )
    workbook.close()

    sheet = load_workbook(BytesIO(output.getvalue())).active
    note = sheet["A7"]
    assert note.value == DPM_VIE_NOTE_TEXT
    assert note.value.lstrip("\u00a0").startswith("Примечание\u00a0–\u00a01)\u00a0В соответствии с Правилами")
    assert [note.border.left.style, note.border.right.style, note.border.bottom.style] == [None] * 3
    assert note.font.name == "Times New Roman"
    assert note.font.sz == 13
    assert note.alignment.horizontal == "justify"
    assert note.alignment.vertical == "top"
    assert note.alignment.wrap_text is True
    assert sheet.row_dimensions[7].height == pytest.approx(85.5)
    assert "A7:N7" in {str(merged) for merged in sheet.merged_cells.ranges}


def test_dpm_vie_marker_requires_change_document_on_an_aggregate():
    stations = [
        SimpleNamespace(
            machines=[
                _machine(
                    change_document="  ДПМ\u00a0ВИЭ  ",
                    date_commission_year=None,
                )
            ]
        )
    ]
    assert subject_has_dpm_vie_basis(stations) is True


def test_vie_commission_without_dpm_basis_does_not_trigger_marker():
    stations = [
        SimpleNamespace(
            station_type=SimpleNamespace(name="ВЭС"),
            machines=[_machine(date_commission_year=2025)],
        )
    ]
    assert subject_has_dpm_vie_basis(stations) is False


def test_other_or_archived_change_documents_do_not_trigger_marker():
    stations = [
        SimpleNamespace(machines=[_machine(change_document="ДПМ")]),
        SimpleNamespace(
            machines=[_machine(change_document="ДПМ ВИЭ", is_archived=True)]
        ),
    ]
    assert subject_has_dpm_vie_basis(stations) is False


# --- 6. selected station regional energy system ---


def test_selected_station_uses_direct_regional_energy_system():
    station = SimpleNamespace(
        id_regional_energy_system=12,
        regional_district=SimpleNamespace(
            regional_energy_systems=[SimpleNamespace(id=12), SimpleNamespace(id=13)]
        ),
    )
    assert regional_energy_system_ids_for_stations([station]) == [12]
    assert regional_energy_system_filter_for_stations([station]) == [12]


def test_selected_station_uses_energy_unit_regional_system_before_ambiguous_district():
    station = SimpleNamespace(
        id_regional_energy_system=None,
        energy_unit=SimpleNamespace(id_regional_energy_system=31),
        regional_district=SimpleNamespace(
            regional_energy_systems=[SimpleNamespace(id=21), SimpleNamespace(id=22)]
        ),
    )
    assert regional_energy_system_ids_for_stations([station]) == [31]
    assert regional_energy_system_filter_for_stations([station]) == [31]


def test_selected_station_uses_unique_regional_district_fallback():
    station = SimpleNamespace(
        id_regional_energy_system=None,
        regional_district=SimpleNamespace(regional_energy_systems=[SimpleNamespace(id=21)]),
    )
    assert regional_energy_system_filter_for_stations([station]) == [21]


def test_selected_station_with_ambiguous_or_conflicting_res_does_not_export_all():
    ambiguous_station = SimpleNamespace(
        id_regional_energy_system=None,
        regional_district=SimpleNamespace(
            regional_energy_systems=[SimpleNamespace(id=21), SimpleNamespace(id=22)]
        ),
    )
    linked_station = SimpleNamespace(id_regional_energy_system=21)
    assert regional_energy_system_filter_for_stations([ambiguous_station]) == [0]
    assert regional_energy_system_filter_for_stations([linked_station], [22]) == [0]
    assert regional_energy_system_filter_for_stations([linked_station, SimpleNamespace(id_regional_energy_system=22)]) == [0]


def test_territory_name_uses_name_rp_not_dp():
    rd = SimpleNamespace(
        name_rp="г. Москвы",
        name_dp="г. Москве",
        name_full="г. Москва",
        name="г. Москва",
    )
    assert territory_name_genitive(rd) == "г. Москвы"


def test_norilsk_labels_use_regional_energy_system_name_full():
    assert "Норильск" in norilsk_taimyr_file_label()
    assert "Красноярский" not in norilsk_taimyr_file_label()

    name_full = (
        "Электроэнергетическая система Таймырского Долгано-Ненецкого "
        "муниципального района, Туруханского района и городского округа "
        "г. Норильск Красноярского края"
    )
    station = SimpleNamespace(
        regional_energy_system_obj=SimpleNamespace(name_full=name_full),
        energy_unit=SimpleNamespace(
            name_full="Старое название энергоузла",
            regional_energy_system=SimpleNamespace(name_full="Другая РЭС"),
        ),
    )

    assert regional_energy_system_name_full_for_station(station) == name_full
    assert norilsk_taimyr_ees_label(name_full) == name_full
    assert norilsk_taimyr_ees_label() == "Неизвестно"


def test_norilsk_res_name_falls_back_to_energy_units_parent_res():
    station = SimpleNamespace(
        regional_energy_system_obj=None,
        energy_unit=SimpleNamespace(
            regional_energy_system=SimpleNamespace(name_full="РЭС из справочника")
        ),
        regional_district=SimpleNamespace(
            regional_energy_system=SimpleNamespace(name_full="РЭС субъекта")
        ),
    )
    assert regional_energy_system_name_full_for_station(station) == "РЭС из справочника"


def test_energy_unit_header_is_only_written_for_exported_station_groups():
    rows = []
    header_kwargs = {
        "district_name": "Чукотский автономный округ",
        "energy_unit_name": "Анадырский энергорайон",
        "is_norilsk_taimyr": False,
        "header_written": False,
        "all_years": [2025],
    }

    assert append_energy_unit_header_if_needed(
        rows,
        station_is_exportable=False,
        **header_kwargs,
    ) is False
    assert rows == []

    assert append_energy_unit_header_if_needed(
        rows,
        station_is_exportable=True,
        **header_kwargs,
    ) is True
    assert [row["Электростанция"] for row in rows] == ["Анадырский энергорайон"]

    assert append_energy_unit_header_if_needed(
        rows,
        district_name="Чукотский автономный округ",
        energy_unit_name="Анадырский энергорайон",
        is_norilsk_taimyr=False,
        station_is_exportable=True,
        header_written=True,
        all_years=[2025],
    ) is True
    assert len(rows) == 1


def test_hide_energy_unit_for_norilsk_kamchatka_keep_chukotka():
    assert should_show_energy_unit_header(
        district_name="Камчатский край",
        energy_unit_name="Петропавловский энергорайон",
    ) is False
    assert should_show_energy_unit_header(
        district_name="Чукотский автономный округ",
        energy_unit_name="Анадырский энергорайон",
    ) is True
    assert should_show_energy_unit_header(
        district_name="Красноярский край",
        energy_unit_name="Таймырский Долгано-Ненецкий муниципальный район",
        is_norilsk_taimyr=True,
    ) is False


# --- 7. NBSP patterns ---


@pytest.mark.parametrize(
    "src,fragment",
    [
        ("г. Москва", f"г.{NBSP}Москва"),
        ("с. Ивановка", f"с.{NBSP}Ивановка"),
        ("п. Лесной", f"п.{NBSP}Лесной"),
        ("пос. Зеленогорск", f"пос.{NBSP}Зеленогорск"),
        ("пл. Ленина", f"пл.{NBSP}Ленина"),
        ("р. Волга", f"р.{NBSP}Волга"),
        ("АО «Ярославский технический углерод имени В.Ю. Орлова»", f"В.Ю.{NBSP}Орлова"),
        ("ТЭС Петербургтеплоэнерго для части г. Зеленогорск", f"г.{NBSP}Зеленогорск"),
        ("Энергетический центр г. Санкт-Петербург", f"г.{NBSP}Санкт-Петербург"),
        (f"Энергетический центр г.{NBSP}Санкт-Петербург", f"г.{NBSP}Санкт-Петербург"),
        ("2025 г.", f"2025{NBSP}г."),
        ("№ 12", f"№{NBSP}12"),
        ("110 кВ", f"110{NBSP}кВ"),
        ("4,9 МВт", f"4,9{NBSP}МВт"),
    ],
)
def test_excel_nbsp_patterns(src, fragment):
    assert fragment in apply_excel_nbsp_patterns(src)
    assert fragment in to_excel_nbsp(src, patterns_only=True)


# --- 8. fuel rowspan key merges empty as dash ---


def test_fuel_rowspan_key_empty_is_dash():
    assert fuel_rowspan_key(SimpleNamespace(fuel_so=None)) == "–"
    assert fuel_rowspan_key(SimpleNamespace(fuel_so="")) == "–"
    assert fuel_rowspan_key(SimpleNamespace(fuel_so="не указано")) == "–"
    assert fuel_rowspan_key(SimpleNamespace(fuel_so="Газ")) == "Газ"


# --- 11. keep machines with planned decommission in as_of year ---


def test_keep_machine_planned_decommission_in_as_of_year():
    as_of = date(2025, 1, 1)
    m = _machine(date_decompressing_expected=2025)
    assert keep_machine_for_appendix_a_as_of(m, as_of_date=as_of, sipr_start=2026) is True

    m_old = _machine(date_decompressing_expected=2024)
    assert keep_machine_for_appendix_a_as_of(m_old, as_of_date=as_of, sipr_start=2026) is False

    m_fact_later = _machine(date_decompressing_fact="15.06.2025")
    assert keep_machine_for_appendix_a_as_of(m_fact_later, as_of_date=as_of, sipr_start=2026) is True

    m_fact_as_of = _machine(date_decompressing_fact="01.01.2025")
    assert keep_machine_for_appendix_a_as_of(m_fact_as_of, as_of_date=as_of, sipr_start=2026) is False


# --- 13–14. sorting helpers ---


def test_station_name_number_sort_key_mosenergo_style():
    assert station_name_number_sort_key("ТЭЦ-21") < station_name_number_sort_key("ТЭЦ-22")
    assert station_name_number_sort_key("ТЭЦ-9") < station_name_number_sort_key("ТЭЦ-21")


def test_appendix_a_sorts_by_company_and_natural_station_number():
    def station(name, company, power, station_id):
        return SimpleNamespace(
            name=name,
            gen_companies=company,
            id=station_id,
            machines=[
                SimpleNamespace(
                    is_archived=False,
                    gen_company=SimpleNamespace(name=company),
                )
            ],
            power=power,
        )

    stations = [
        station("ТЭЦ-22", "ПАО «Мосэнерго»", 250, 1),
        station("Иркутская ТЭЦ-12", "ООО «Байкальская энергетическая компания»", 100, 2),
        station("ТЭЦ-21", "ПАО «Мосэнерго»", 50, 3),
        station("ГЭС-2", "ПАО «Мосэнерго»", 300, 4),
        station("ГЭС-1", "ПАО «Мосэнерго»", 20, 5),
    ]

    ordered = sorted(
        stations,
        key=lambda item: appendix_a_station_sort_key(
            item,
            station_type_order=3,
            installed_power=item.power,
        ),
    )

    assert [item.gen_companies for item in ordered] == [
        "ООО «Байкальская энергетическая компания»",
        "ПАО «Мосэнерго»",
        "ПАО «Мосэнерго»",
        "ПАО «Мосэнерго»",
        "ПАО «Мосэнерго»",
    ]
    assert [item.name for item in ordered[1:]] == [
        "ГЭС-1",
        "ГЭС-2",
        "ТЭЦ-21",
        "ТЭЦ-22",
    ]


def test_queue_sort_first_then_second():
    first = SimpleNamespace(machine_group="первая очередь", machine_number="1-3", machine_name="ПГУ", id=1)
    second = SimpleNamespace(machine_group="вторая очередь", machine_number="4-6", machine_name="ПГУ", id=2)
    assert machine_queue_sort_key(first) < machine_queue_sort_key(second)
