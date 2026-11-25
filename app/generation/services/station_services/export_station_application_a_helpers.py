# -*- coding: utf-8 -*-
"""Pure helpers for SIPR Appendix A (Приложение А) Excel export."""

from __future__ import annotations

import re
from datetime import date, datetime
from io import BytesIO
from typing import Any, Iterable, Optional
from zipfile import ZIP_DEFLATED, ZipFile
from xml.etree import ElementTree


DASH = "–"

_PLACEHOLDER_NAMES = {
    "не указано",
    "не указана",
    "не указан",
    "не указано.",
    "не указана.",
    "не указан.",
}

_DATE_FMTS = ("%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d")

_QUEUE_ORDER = (
    ("перв", 0),
    ("1 очер", 0),
    ("1-я", 0),
    ("1я", 0),
    ("втор", 1),
    ("2 очер", 1),
    ("2-я", 1),
    ("2я", 1),
    ("треть", 2),
    ("3 очер", 2),
    ("четверт", 3),
    ("4 очер", 3),
)

_HIDE_ENERGY_UNIT_SUBJECT_MARKERS = (
    "камчат",
    "сахалин",
    "магадан",
)

_NORILSK_TAIMYR_MARKERS = (
    "норильск",
    "таймыр",
    "турухан",
)

_STATION_NUMBER_IN_NAME_RE = re.compile(
    r"(?:^|[\s\-––])(?:ТЭЦ|ГРЭС|ТЭС|ГЭС|АЭС|СЭС|ВЭС)?[\s\-––]*(\d+)\s*$",
    re.IGNORECASE,
)


def display_appendix_a_machine_number(machine_number: Any) -> str:
    """Пустой станционный номер в Приложении А → «–»."""
    if machine_number is None:
        return DASH
    text = str(machine_number).strip()
    return text if text else DASH


def parse_date_value(value: Any) -> Optional[date]:
    """Парсит дату из ISO / DD.MM.YYYY / YYYY."""
    if not value:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()

    s = str(value).strip()
    if not s:
        return None

    for fmt in _DATE_FMTS:
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            continue

    if s.isdigit() and len(s) == 4:
        try:
            return date(int(s), 1, 1)
        except Exception:
            return None
    return None


def format_date_dd_mm_yyyy(value: Any) -> Optional[str]:
    dt = parse_date_value(value)
    if dt is None:
        return None
    return dt.strftime("%d.%m.%Y")


def extract_year(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.year
    if isinstance(value, datetime):
        return value.year
    dt = parse_date_value(value)
    if dt is not None:
        return dt.year
    s = str(value).strip()
    if not s:
        return None
    try:
        return int(s[:4])
    except Exception:
        return None


def iter_fact_dates(raw: Any) -> list[date]:
    """Разбирает одно или несколько значений дат (через ; , | пробел)."""
    if not raw:
        return []
    if isinstance(raw, (date, datetime)):
        dt = parse_date_value(raw)
        return [dt] if dt else []

    s = str(raw).strip()
    if not s:
        return []

    parts = re.split(r"[;|,]\s*|\s{2,}|\n+", s)
    if len(parts) == 1:
        # Иногда даты идут через один пробел: «01.02.2025 15.03.2025»
        maybe = re.findall(r"\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2}", s)
        if len(maybe) > 1:
            parts = maybe

    out: list[date] = []
    seen = set()
    for part in parts:
        dt = parse_date_value(part)
        if dt is None or dt in seen:
            continue
        seen.add(dt)
        out.append(dt)
    return out


def regional_energy_system_ids_for_stations(stations: Iterable[Any]) -> list[int]:
    """Resolve the unique РЭС assigned to each selected station."""
    energy_system_ids = set()
    for station in stations or []:
        direct_id = getattr(station, "id_regional_energy_system", None)
        if direct_id is not None:
            energy_system_ids.add(int(direct_id))
            continue

        energy_unit = getattr(station, "energy_unit", None)
        energy_unit_system_id = getattr(energy_unit, "id_regional_energy_system", None)
        if energy_unit_system_id is None:
            energy_unit_system = getattr(energy_unit, "regional_energy_system", None)
            energy_unit_system_id = getattr(energy_unit_system, "id", None)
        if energy_unit_system_id is not None:
            energy_system_ids.add(int(energy_unit_system_id))
            continue

        regional_district = getattr(station, "regional_district", None)
        regional_systems = getattr(regional_district, "regional_energy_systems", None) or []
        fallback_ids = {
            int(energy_system.id)
            for energy_system in regional_systems
            if getattr(energy_system, "id", None) is not None
        }
        if len(fallback_ids) != 1:
            return []
        energy_system_ids.update(fallback_ids)

    return sorted(energy_system_ids)


def regional_energy_system_filter_for_stations(
    stations: Iterable[Any],
    current_filter: Optional[Iterable[int]] = None,
) -> list[int]:
    energy_system_ids = regional_energy_system_ids_for_stations(stations)
    if current_filter:
        if isinstance(current_filter, (str, int)):
            current_filter = [current_filter]
        allowed_ids = {int(value) for value in current_filter}
        energy_system_ids = [
            energy_system_id
            for energy_system_id in energy_system_ids
            if energy_system_id in allowed_ids
        ]
    return energy_system_ids if len(energy_system_ids) == 1 else [0]


def subject_has_dpm_vie_basis(stations: Iterable[Any]) -> bool:
    """True when an exported aggregate has DPM VIE as its change document."""
    for station in stations or []:
        for machine in getattr(station, "machines", None) or []:
            if bool(getattr(machine, "is_archived", False)):
                continue
            document = re.sub(
                r"\s+",
                " ",
                str(getattr(machine, "change_document", None) or "").replace("\u00a0", " "),
            ).strip().casefold()
            if document == "дпм виэ":
                return True
    return False


def territory_name_genitive(rd: Any) -> str:
    """Родительный падеж субъекта для фразы «территория …»."""
    if not rd:
        return "Не указано"
    raw_rp = (getattr(rd, "name_rp", None) or "").strip()
    if raw_rp and raw_rp.lower() not in _PLACEHOLDER_NAMES:
        return raw_rp
    for attr in ("name_full", "name"):
        raw = (getattr(rd, attr, None) or "").strip()
        if raw and raw.lower() not in _PLACEHOLDER_NAMES:
            return raw
    return "Не указано"


def is_norilsk_taimyr_energy_unit(energy_unit_name: Optional[str]) -> bool:
    name = (energy_unit_name or "").strip().lower()
    return bool(name) and any(m in name for m in _NORILSK_TAIMYR_MARKERS)


def is_norilsk_taimyr_station(station: Any) -> bool:
    eu = getattr(station, "energy_unit", None)
    eu_name = None
    if eu is not None:
        eu_name = getattr(eu, "name_full", None) or getattr(eu, "name", None)
    return is_norilsk_taimyr_energy_unit(eu_name)


def regional_energy_system_name_full_for_station(station: Any) -> Optional[str]:
    """Полное наименование РЭС станции из связанного справочника."""
    regional_energy_system = getattr(station, "regional_energy_system_obj", None)
    if regional_energy_system is None:
        energy_unit = getattr(station, "energy_unit", None)
        regional_energy_system = getattr(energy_unit, "regional_energy_system", None)
    if regional_energy_system is None:
        regional_district = getattr(station, "regional_district", None)
        regional_energy_system = getattr(regional_district, "regional_energy_system", None)

    name_full = getattr(regional_energy_system, "name_full", None)
    return str(name_full).strip() if name_full else None


def norilsk_taimyr_ees_label(regional_energy_system_name_full: Optional[str] = None) -> str:
    """Возвращает name_full из справочника РЭС или «Неизвестно», если связи нет."""
    return (regional_energy_system_name_full or "").strip() or "Неизвестно"


def norilsk_taimyr_file_label() -> str:
    return "Норильск_Таймыр"


def should_show_energy_unit_header(
    *,
    district_name: Optional[str],
    energy_unit_name: Optional[str],
    is_norilsk_taimyr: bool = False,
) -> bool:
    """
    Энергорайоны/энергоузлы: скрываем для Норильска/Таймыра, Камчатки, Сахалина,
    Магадана; для Чукотки оставляем.
    """
    eu = (energy_unit_name or "").strip()
    if not eu:
        return False
    eu_l = eu.lower()
    if "не указано" in eu_l or "не указан" in eu_l or eu.startswith("id="):
        return False
    if is_norilsk_taimyr or is_norilsk_taimyr_energy_unit(eu):
        return False
    district_l = (district_name or "").strip().lower()
    if any(m in district_l for m in _HIDE_ENERGY_UNIT_SUBJECT_MARKERS):
        return False
    return True


def append_energy_unit_header_if_needed(
    rows: list[dict[str, Any]],
    *,
    district_name: Optional[str],
    energy_unit_name: Optional[str],
    is_norilsk_taimyr: bool,
    station_is_exportable: bool,
    header_written: bool,
    all_years: Iterable[int],
) -> bool:
    """Добавляет заголовок энергорайона только перед первой выгружаемой станцией."""
    if header_written:
        return True
    if not station_is_exportable or not should_show_energy_unit_header(
        district_name=district_name,
        energy_unit_name=energy_unit_name,
        is_norilsk_taimyr=is_norilsk_taimyr,
    ):
        return False

    rows.append({
        "Электростанция": energy_unit_name,
        "Генерирующая компания": "",
        "Станционный номер": "",
        "Тип генерирующего оборудования": "",
        "Вид топлива": "",
        **{year: None for year in all_years},
        "Примечание": "",
        "_group_rowspan": "",
        "_fuel_rowspan": "",
        "_total_machines": "",
        "Есть группы": "",
    })
    return True


def fuel_display_value(fuel_so: Any) -> str:
    raw = (str(fuel_so).strip() if fuel_so is not None else "")
    if not raw or raw.lower() == "не указано":
        return DASH
    return raw


def fuel_rowspan_key(machine: Any) -> str:
    """Ключ объединения «Вид топлива»; пустое топливо → «–» (ВЭС/СЭС/ГЭС)."""
    return fuel_display_value(getattr(machine, "fuel_so", None))


def machine_queue_sort_key(machine: Any) -> tuple:
    group = (getattr(machine, "machine_group", None) or "").strip().lower()
    queue_rank = 50
    for marker, rank in _QUEUE_ORDER:
        if marker in group:
            queue_rank = rank
            break
    return (
        queue_rank,
        group,
        _machine_number_sort_key(getattr(machine, "machine_number", None)),
        (getattr(machine, "machine_name", None) or "").strip().lower(),
        getattr(machine, "id", 0) or 0,
    )


_DASH_RE = re.compile(r"[\s\-––_]+", re.UNICODE)


def _machine_number_sort_key(value: Any) -> tuple:
    if value is None:
        return (2, "", 10**9, "")
    s = str(value).strip()
    if not s:
        return (2, "", 10**9, "")
    if s.isdigit():
        return (0, "", int(s), "")
    m = re.search(r"\d+", s)
    if m:
        prefix_raw = s[: m.start()]
        prefix_norm = _DASH_RE.sub("", prefix_raw).strip().upper()
        n = int(m.group(0))
        suffix = _DASH_RE.sub("", s[m.end() :]).strip().upper()
        return (1, prefix_norm, n, suffix)
    return (2, _DASH_RE.sub("", s).strip().upper(), 10**9, "")


def station_name_number_sort_key(name: Optional[str]) -> tuple:
    """Группирует одноименные станции и сортирует их порядковые номера по возрастанию."""
    text = (name or "").strip()
    if not text:
        return (1, "", 0, "")

    match = _STATION_NUMBER_IN_NAME_RE.search(text)
    if match is None:
        match = re.search(r"(\d+)(?=\D*$)", text)
    if match is None:
        return (1, "", 0, "")

    number = int(match.group(1))
    family = text[: match.start(1)] + text[match.end(1) :]
    family = _DASH_RE.sub("", family).strip().casefold()
    return (0, family, number, text.casefold())


def primary_gen_company_name(station: Any) -> str:
    names = []
    for m in getattr(station, "machines", None) or []:
        if bool(getattr(m, "is_archived", False)):
            continue
        gc = getattr(m, "gen_company", None)
        if gc and getattr(gc, "name", None):
            names.append(gc.name.strip())
    if not names:
        return ""
    return sorted(names, key=lambda x: x.casefold())[0]


def appendix_a_station_sort_key(
    station: Any,
    *,
    station_type_order: int,
    installed_power: Any,
) -> tuple:
    """Группирует станции по генкомпании, сохраняя естественный порядок номеров."""
    company_name = primary_gen_company_name(station)
    if not company_name:
        company_name = (getattr(station, "gen_companies", None) or "").strip()
    name = (getattr(station, "name", None) or "").strip()
    return (
        company_name.casefold(),
        station_type_order,
        station_name_number_sort_key(name),
        -(installed_power or 0),
        name.casefold(),
        getattr(station, "id", 0) or 0,
    )


def distinct_gen_company_names(station: Any) -> list[str]:
    seen = []
    seen_l = set()
    for m in getattr(station, "machines", None) or []:
        if bool(getattr(m, "is_archived", False)):
            continue
        gc = getattr(m, "gen_company", None)
        name = (getattr(gc, "name", None) or "").strip() if gc else ""
        if not name:
            continue
        key = name.lower()
        if key in seen_l:
            continue
        seen_l.add(key)
        seen.append(name)
    return seen


def build_machine_appendix_a_note(
    machine: Any,
    *,
    fact_year: int,
    all_years: Iterable[int],
) -> str:
    """
    Примечания агрегата для Приложения А.

    Факты ввода и вывода текущего года указываются только годом; остальные события текущего года – с точной датой.
    Прошлые факты – без примечания.
    План (ожидаемые годы в all_years) – «… в YYYY г.».
    Однотипные факт-события объединяются, разные типы перечисляются через запятую.
    """
    years = set(int(y) for y in all_years)
    fact_note_parts: list[str] = []
    planned_note_parts: list[str] = []

    joining_dates = [
        dt for dt in iter_fact_dates(getattr(machine, "date_joining_fact", None))
        if dt.year == fact_year
    ]
    commission_dates = [
        dt for dt in iter_fact_dates(getattr(machine, "date_commission_fact", None))
        if dt.year == fact_year
    ]
    relabing_dates = [
        dt for dt in iter_fact_dates(getattr(machine, "date_relabing_fact", None))
        if dt.year == fact_year
    ]
    decommission_dates = [
        dt for dt in iter_fact_dates(getattr(machine, "date_decompressing_fact", None))
        if dt.year == fact_year
    ]

    commission_dates = [dt for dt in commission_dates if dt not in joining_dates]
    fact_event_groups = (
        ("Присоединение", joining_dates),
        ("Ввод в эксплуатацию", commission_dates),
        ("Перемаркировка", relabing_dates),
        ("Вывод из эксплуатации", decommission_dates),
    )
    for label, event_dates in fact_event_groups:
        if not event_dates:
            continue
        if label in ("Ввод в эксплуатацию", "Вывод из эксплуатации"):
            fact_note_parts.append(f"{label} в {fact_year} г.")
        else:
            dates_text = ", ".join(dt.strftime("%d.%m.%Y") for dt in event_dates)
            fact_note_parts.append(f"{label} {dates_text}")

    has_fact_commission_or_join = bool(joining_dates or commission_dates)

    # Плановый / карточный ввод (в т.ч. ручные ВЭС/СЭС и СНЭЭ), если нет факта текущего года
    if not has_fact_commission_or_join:
        planned_year = None
        for attr in (
            "date_exploitation_expected",
            "date_exploitation",
            "date_commission_year",
        ):
            y = extract_year(getattr(machine, attr, None))
            if y is not None and y in years and y >= fact_year:
                planned_year = y
                break
        if planned_year is not None:
            planned_note_parts.append(f"Ввод в эксплуатацию в {planned_year} г.")

    # Плановый вывод – только если нет факта вывода в текущем году
    if not decommission_dates:
        y = extract_year(getattr(machine, "date_decompressing_expected", None))
        if y is not None and y in years and y >= fact_year:
            planned_note_parts.append(f"Вывод из эксплуатации в {y} г.")

    # Плановая модернизация – не подменяем факт перемаркировки
    if not relabing_dates:
        y = extract_year(getattr(machine, "date_modernization_power_change_expected", None))
        if y is not None and y in years and y >= fact_year:
            planned_note_parts.append(f"Модернизация в {y} г.")

    combined_parts = fact_note_parts + planned_note_parts
    return ", ".join(
        part if index == 0 else part[0].lower() + part[1:]
        for index, part in enumerate(combined_parts)
    )


def keep_machine_for_appendix_a_as_of(
    machine: Any,
    *,
    as_of_date: date,
    sipr_start: int,
) -> bool:
    """
    Фильтр агрегатов на дату as_of (01.01.<sipr_start-1>):
    - факт вывода <= as_of → исключаем;
    - факт вывода > as_of → включаем;
    - плановый вывод: год >= as_of.year → включаем (в т.ч. вывод в течение as_of.year).
    """
    if bool(getattr(machine, "is_archived", False)):
        return False

    fact_dt = parse_date_value(getattr(machine, "date_decompressing_fact", None))
    if fact_dt is not None:
        return fact_dt > as_of_date

    expected_year = extract_year(getattr(machine, "date_decompressing_expected", None))
    if expected_year is None:
        return True
    return expected_year >= as_of_date.year


def write_appendix_a_header(
    workbook,
    worksheet,
    *,
    year_headers,
    sipr_end,
    has_dpm_vie,
):
    """Write the Appendix A title and two-row header in the approved SIPR layout."""
    title_format = workbook.add_format({
        "font_name": "Times New Roman",
        "font_size": 13,
        "bold": True,
        "align": "center",
        "valign": "top",
        "text_wrap": True,
    })
    subtitle_format = workbook.add_format({
        "font_name": "Times New Roman",
        "font_size": 13,
        "align": "justify",
        "valign": "top",
        "text_wrap": True,
        "bottom": 1,
    })
    header_format = workbook.add_format({
        "font_name": "Times New Roman",
        "font_size": 10,
        "align": "center",
        "valign": "vcenter",
        "text_wrap": True,
        "border": 1,
    })

    note_column = 5 + len(year_headers)
    worksheet.merge_range(0, 0, 0, note_column, "ПРИЛОЖЕНИЕ А", title_format)
    worksheet.merge_range(
        1,
        0,
        1,
        note_column,
        "Перечень электростанций, действующих и планируемых к сооружению, "
        "расширению, модернизации и выводу из эксплуатации",
        title_format,
    )
    worksheet.merge_range(2, 0, 2, note_column, "", title_format)
    worksheet.merge_range(
        3,
        0,
        3,
        note_column,
        "Таблица А.1\u00a0–\u00a0Перечень действующих электростанций с указанием состава "
        "генерирующего оборудования и планов по выводу из эксплуатации, реконструкции "
        "(модернизации или\u00a0перемаркировке), вводу в эксплуатацию генерирующего "
        f"оборудования в период до {int(sipr_end)}\u00a0года",
        subtitle_format,
    )

    row_heights = (16.8, 16.8, 16.8, 39.9, 26.4, 13.8)
    for row, height in enumerate(row_heights):
        worksheet.set_row(row, height)

    column_headers = (
        "Электростанция",
        "Генерирующая компания",
        "Станционный номер",
        "Тип генерирующего оборудования",
        "Вид топлива",
    )
    for column, name in enumerate(column_headers):
        value = "" if column == 3 and has_dpm_vie else name
        worksheet.merge_range(4, column, 5, column, value, header_format)
    if has_dpm_vie:
        superscript_format = workbook.add_format({
            "font_name": "Times New Roman",
            "font_size": 10,
            "font_script": 1,
        })
        worksheet.write_rich_string(
            4,
            3,
            header_format,
            column_headers[3],
            superscript_format,
            "1)",
            header_format,
        )

    for column, year_header in enumerate(year_headers):
        worksheet.write(4, 5 + column, year_header, header_format)

    last_year_column = 4 + len(year_headers)
    worksheet.merge_range(
        5,
        5,
        5,
        last_year_column,
        "Установленная мощность, МВт",
        header_format,
    )
    worksheet.merge_range(4, note_column, 5, note_column, "Примечание", header_format)


def write_appendix_a_note(
    workbook,
    worksheet,
    note_text,
    *,
    row_index,
    end_column_index,
):
    note_format = workbook.add_format({
        "font_name": "Times New Roman",
        "font_size": 13,
        "align": "justify",
        "valign": "top",
        "text_wrap": True,
    })
    worksheet.merge_range(
        row_index,
        0,
        row_index,
        end_column_index,
        note_text,
        note_format,
    )
    worksheet.set_row(row_index, 85.5)


def configure_appendix_a_page(
    worksheet,
    *,
    print_last_row,
    station_block_ranges=(),
):
    """Apply the approved SIPR paper, print margins, repeated rows and footer."""
    worksheet.set_landscape()
    worksheet.set_paper(8)
    # Excel ignores manual row breaks in fit-to-page mode.
    worksheet.set_print_scale(68)
    worksheet.repeat_rows(4, 5)
    worksheet.set_margins(
        left=1.1811023622047245,
        right=0.5905511811023623,
        top=0.7874015748031497,
        bottom=0.7874015748031497,
    )
    header_footer_options = {
        "margin": 0.5118110236220472,
        "scale_with_doc": False,
    }
    worksheet.set_header("", header_footer_options)
    worksheet.set_footer(
        '&C&"Times New Roman,обычный"&13&P',
        header_footer_options,
    )
    worksheet.set_start_page(1)
    worksheet.set_pagebreak_view()
    worksheet.hide_zero()
    worksheet.print_area(0, 0, print_last_row - 1, 13)
    worksheet.set_h_pagebreaks(
        [
            6 + boundary
            for boundary in appendix_a_station_page_break_rows(station_block_ranges)
        ]
    )


def appendix_a_station_page_break_rows(
    station_block_ranges,
    *,
    first_page_capacity=28,
    following_page_capacity=36,
):
    """Return row boundaries that keep a station block on one printed page."""
    page_breaks = []
    cursor = 0
    used_rows = 0
    page_capacity = first_page_capacity

    for start, end in station_block_ranges:
        if start < cursor or end <= start:
            continue

        rows_through_station = end - cursor
        if used_rows and used_rows + rows_through_station > page_capacity:
            page_breaks.append(cursor)
            used_rows = 0
            page_capacity = following_page_capacity

        used_rows += rows_through_station
        cursor = end

    return page_breaks


def synchronize_appendix_a_layout(xlsx_buffer: BytesIO) -> None:
    """Set exact Appendix A widths and page setup in the XLSX XML."""
    reference_widths = {
        1: 27.33203125,
        2: 17.6640625,
        3: 12.6640625,
        4: 26.33203125,
        5: 12.0,
        6: 12.6640625,
        7: 7.33203125,
        8: 7.33203125,
        9: 7.33203125,
        10: 7.33203125,
        11: 7.33203125,
        12: 7.33203125,
        13: 7.33203125,
        14: 28.33203125,
    }
    spreadsheet_namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ElementTree.register_namespace("", spreadsheet_namespace)
    ElementTree.register_namespace(
        "r",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    )

    source = BytesIO(xlsx_buffer.getvalue())
    synchronized = BytesIO()
    with ZipFile(source, "r") as source_zip, ZipFile(
        synchronized,
        "w",
        compression=ZIP_DEFLATED,
    ) as synchronized_zip:
        for item in source_zip.infolist():
            content = source_zip.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                root = ElementTree.fromstring(content)
                cols = root.find(f"{{{spreadsheet_namespace}}}cols")
                if cols is not None:
                    original_columns = list(cols)
                    for column in original_columns:
                        cols.remove(column)
                    for column in original_columns:
                        start = int(column.attrib["min"])
                        end = int(column.attrib["max"])
                        for index in range(start, end + 1):
                            attributes = dict(column.attrib)
                            attributes["min"] = str(index)
                            attributes["max"] = str(index)
                            if index in reference_widths:
                                attributes["width"] = str(reference_widths[index])
                            ElementTree.SubElement(cols, f"{{{spreadsheet_namespace}}}col", attributes)
                page_setup = root.find(f"{{{spreadsheet_namespace}}}pageSetup")
                if page_setup is not None:
                    page_setup.attrib.pop("fitToWidth", None)
                    page_setup.attrib["firstPageNumber"] = "1"
                    page_setup.attrib["useFirstPageNumber"] = "1"
                content = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
            synchronized_zip.writestr(item, content)

    xlsx_buffer.seek(0)
    xlsx_buffer.truncate()
    xlsx_buffer.write(synchronized.getvalue())
    xlsx_buffer.seek(0)


DPM_VIE_NOTE_TEXT = (
    "\u00a0" * 9
    + "Примечание\u00a0–\u00a01)\u00a0В соответствии с Правилами оптового рынка электрической "
    "энергии и мощности, утвержденными постановлением Правительства Российской Федерации "
    "от\u00a027.12.2010\u00a0№\u00a01172, поставщики мощности по договорам о предоставлении мощности "
    "квалифицированных генерирующих объектов, функционирующих на основе использования "
    "возобновляемых источников энергии, заключенным по результатам отбора проектов, "
    "вправе изменить планируемое местонахождение генерирующего объекта. В соответствии "
    "с\u00a0постановлением Правительства Российской Федерации от\u00a020.05.2022\u00a0№\u00a0912 поставщик "
    "мощности по указанным договорам вправе до наступления даты начала поставки мощности "
    "осуществить отсрочку начала периода поставки мощности."
)
