from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

from jinja2 import DictLoader, Environment

from app.generation.services.modernization_ego_services import STATIC_HEADERS


class _SummaryRowParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.current_row = None
        self.current_cell = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "tr" and "data-modernization-summary-row" in attributes:
            self.current_row = []
            self.rows.append(self.current_row)
        elif tag == "td" and self.current_row is not None:
            self.current_cell = {"attributes": attributes, "text": ""}
            self.current_row.append(self.current_cell)

    def handle_data(self, data):
        if self.current_cell is not None:
            self.current_cell["text"] += data

    def handle_endtag(self, tag):
        if tag == "td":
            self.current_cell = None
        elif tag == "tr":
            self.current_row = None


class _HeaderParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.current_row_classes = ()
        self.row_cells = {}
        self.group_labels = []
        self.filter_indexes = []
        self.period_columns = []
        self.period_buttons = []
        self.column_weights = []
        self.display_columns = []
        self.column_toggle_buttons = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = attributes.get("class", "").split()
        if tag == "tr":
            self.current_row_classes = tuple(classes)
            self.row_cells.setdefault(self.current_row_classes, [])
        elif tag == "th" and self.current_row_classes:
            self.row_cells[self.current_row_classes].append(
                (tuple(classes), attributes.get("colspan"), "")
            )
        elif tag == "input" and "data-column-filter" in attributes:
            self.filter_indexes.append(int(attributes["data-column-filter"]))
        if "data-modernization-period-column" in attributes:
            self.period_columns.append((
                attributes["data-modernization-period-column"],
                "hidden" in attributes,
            ))
        if "data-modernization-column-weight" in attributes:
            self.column_weights.append(float(attributes["data-modernization-column-weight"]))
        if "data-modernization-display-column" in attributes:
            self.display_columns.append((
                attributes["data-modernization-display-column"],
                "hidden" in attributes,
            ))
        if tag == "button" and "data-modernization-column-toggle" in attributes:
            self.column_toggle_buttons.append((
                attributes["data-modernization-column-toggle"],
                attributes.get("aria-pressed"),
            ))
        if tag == "button" and "data-modernization-period-toggle" in attributes:
            self.period_buttons.append((
                attributes["data-modernization-period-toggle"],
                attributes.get("aria-pressed"),
            ))

    def handle_data(self, data):
        if not self.current_row_classes or not self.row_cells[self.current_row_classes]:
            return
        classes, colspan, text = self.row_cells[self.current_row_classes][-1]
        self.row_cells[self.current_row_classes][-1] = (classes, colspan, text + data)


def _template_context():
    year_specs = (
        (2025, "Текущий год"),
        (2026, "СиПР"),
        (2027, "СиПР"),
        (2028, "Генеральная схема"),
        (2029, "Генеральная схема"),
    )
    columns = [
        {
            "index": index,
            "label": label,
            "is_year": False,
            "year_group": "",
            "year_text": "",
            "header_group": "ПГУ" if index in range(10, 14) else "",
            "width_weight": 1.0,
            "active": False,
            "selected": None,
            "options": [{"value": "", "label": "(Пустые)"}],
        }
        for index, label in enumerate(STATIC_HEADERS)
    ]
    for year, group in year_specs:
        columns.append({
            "index": len(columns),
            "label": f"{year} г. ({group})",
            "is_year": True,
            "year_group": group if group in ("СиПР", "Генеральная схема") else "",
            "year_text": f"{year} г.",
            "header_group": "",
            "width_weight": 1.0,
            "active": False,
            "selected": None,
            "options": [{"value": "", "label": "(Пустые)"}],
        })
    columns.append({
        "index": len(columns),
        "label": "Итого 2026–2030",
        "is_year": False,
        "year_group": "",
        "year_text": "",
        "is_total": True,
        "period_group": "medium",
        "period_label": "2026–2030",
        "is_final_total": False,
        "header_group": "",
        "width_weight": 1.5,
        "active": False,
        "selected": None,
        "options": [{"value": "", "label": "(Пустые)"}],
    })
    for label, is_final_total in (
        ("2031–2036", False),
        ("2037–2042", False),
        ("2031–2042", True),
    ):
        columns.append({
            "index": len(columns),
            "label": f"Итого {label}",
            "is_year": False,
            "year_group": "",
            "year_text": "",
            "is_total": True,
            "period_group": "long",
            "period_label": label,
            "is_final_total": is_final_total,
            "header_group": "",
            "width_weight": 1.5,
            "active": False,
            "selected": None,
            "options": [{"value": "", "label": "(Пустые)"}],
        })
    headers = tuple(column["label"] for column in columns)
    return {
        "current_user": SimpleNamespace(is_authenticated=True),
        "period_visibility": {"medium": True, "long": False},
        "show_regions": False,
        "show_pgu": False,
        "show_totals": False,
        "filter_columns": columns,
        "headers": headers,
        "rows": [],
        "regional_summary": {
            "has_rows": False,
            "columns": [],
            "rows": [],
            "total": {"count": 0, "values": []},
            "year_column_start": 6,
            "year_column_end": 11,
        },
        "year_column_start": len(STATIC_HEADERS),
        "year_column_end": len(STATIC_HEADERS) + len(year_specs),
        "total_count": 0,
        "page": 1,
        "per_page": 25,
        "total_pages": 1,
        "first_item": 0,
        "last_item": 0,
        "url_for": lambda *args, **kwargs: "#",
    }


def _render_template(context):
    template_path = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "templates"
        / "generation"
        / "modernization_ego"
        / "modernization_ego.html"
    )
    environment = Environment(loader=DictLoader({
        "base.html": "{% block title %}{% endblock %}{% block extra_head %}{% endblock %}{% block content %}{% endblock %}",
        "generation/modernization_ego/modernization_ego.html": template_path.read_text(encoding="utf-8"),
    }))
    environment.globals["url_for"] = lambda *args, **kwargs: "#"
    return environment.get_template(
        "generation/modernization_ego/modernization_ego.html"
    ).render(**context)


def test_modernization_year_headers_group_years_and_keep_each_filter():
    rendered = _render_template(_template_context())
    parser = _HeaderParser()
    parser.feed(rendered)

    group_row = parser.row_cells[("text-center", "align-middle", "modernization-ego-header-groups")]
    group_cells = [
        (text.strip(), colspan)
        for classes, colspan, text in group_row
        if "modernization-ego-year-group" in classes or "modernization-ego-pgu-group" in classes
    ]
    assert group_cells == [("ПГУ", "4"), ("СиПР", "2"), ("Генеральная схема", "2")]

    year_row = parser.row_cells[("text-center", "align-middle", "modernization-ego-header-years")]
    assert len(year_row) == 8
    assert [text.strip().startswith(label) for (_, _, text), label in zip(
        year_row[:4], ("ГТ, шт", "ГТ, МВт", "ПСУ, МВт", "Всего")
    )] == [True, True, True, True]
    assert sum("modernization-ego-year-column" in classes for classes, _, _ in year_row) == 4
    assert sorted(parser.filter_indexes) == list(range(len(_template_context()["filter_columns"])))
    assert parser.period_buttons == [("medium", "true"), ("long", "false")]
    assert parser.column_toggle_buttons == [("regions", "false"), ("pgu", "false")]
    assert 'data-modernization-column-toggle="pgu" aria-pressed="false"' in rendered
    assert 'data-modernization-regional-summary-toggle aria-expanded="false"' in rendered
    assert sum(group == "regions" and hidden for group, hidden in parser.display_columns) == 4
    assert sum(group == "pgu" and hidden for group, hidden in parser.display_columns) == 9
    assert sum(period == "medium" and not hidden for period, hidden in parser.period_columns) == 7
    assert sum(period == "long" and hidden for period, hidden in parser.period_columns) == 11
    assert 'modernization-ego-total-heading"><strong>Итого</strong><br>2031–2042' in rendered
    assert 'modernization-ego-total-column modernization-ego-total-column-final' in rendered
    assert 'data-modernization-period-column="long" data-modernization-final-total hidden' in rendered
    assert 'data-modernization-period-column="medium" data-modernization-medium-total' in rendered
    assert "data-modernization-year-column" in rendered
    assert len(parser.column_weights) == len(_template_context()["filter_columns"])
    assert all(weight > 0 for weight in parser.column_weights)
    import_export_index = rendered.index("Импорт / Экспорт")
    medium_period_index = rendered.index('data-modernization-period-toggle="medium"')
    result_count_index = rendered.index("Найдено строк:")
    assert import_export_index < medium_period_index < result_count_index
    assert medium_period_index < rendered.index(
        'class="table table-hover table-striped table-bordered modernization-ego-table modernization-ego-main-table"'
    )
    reset_index = rendered.index("Сбросить фильтры")
    regions_toggle_index = rendered.index('data-modernization-column-toggle="regions"')
    pgu_toggle_index = rendered.index('data-modernization-column-toggle="pgu"')
    sums_index = rendered.index("Итоги по РЭС")
    assert reset_index < regions_toggle_index < pgu_toggle_index < sums_index


def test_pgu_region_and_summary_visibility_are_restored_from_page_state():
    context = _template_context()
    context["show_regions"] = True
    context["show_pgu"] = True
    context["show_totals"] = True
    context["rows"] = [SimpleNamespace(
        cells=tuple("" for _ in context["headers"]),
        station_id=None,
        summary_rows_after=[{
            "label": "Тестовый регион",
            "level": "region",
            "count": 1,
            "values": tuple("0" for _ in range(6 + 5 + 4)),
        }],
    )]

    rendered = _render_template(context)

    assert 'class="btn btn-secondary text-dark" type="button" data-modernization-column-toggle="regions" aria-pressed="true"' in rendered
    assert 'class="btn btn-primary" type="button" data-modernization-column-toggle="pgu" aria-pressed="true"' in rendered
    assert 'data-modernization-regional-summary-toggle aria-expanded="true"' in rendered
    assert 'data-modernization-display-column="regions" hidden' not in rendered
    assert 'data-modernization-display-column="pgu" hidden' not in rendered
    assert 'data-modernization-summary-row hidden' not in rendered
    assert 'colspan="7" data-modernization-summary-label' in rendered
    export_index = rendered.index('data-modernization-ego-export>')
    assert rendered.index("Итоги по РЭС") < export_index
    assert 'class="btn btn-outline-success d-inline-flex align-items-center justify-content-center gap-2" type="button"' in rendered
    assert "Экспорт в Excel" in rendered
    assert 'src="#?v=1"' in rendered


def test_modernization_period_visibility_state_controls_button_state():
    context = _template_context()
    context["period_visibility"] = {"medium": False, "long": True}

    rendered = _render_template(context)

    assert 'data-modernization-period-toggle="medium" aria-pressed="false"' in rendered
    assert 'data-modernization-period-toggle="long" aria-pressed="true"' in rendered
    assert 'data-modernization-medium-total hidden' in rendered
    assert 'data-modernization-final-total hidden' in rendered


def test_both_periods_show_all_four_total_columns():
    context = _template_context()
    context["period_visibility"] = {"medium": True, "long": True}

    rendered = _render_template(context)
    parser = _HeaderParser()
    parser.feed(rendered)
    group_row = parser.row_cells[("text-center", "align-middle", "modernization-ego-header-groups")]

    assert sum("modernization-ego-total-column" in classes for classes, _, _ in group_row) == 4
    assert 'data-modernization-period-column="medium" data-modernization-medium-total hidden' not in rendered
    assert 'data-modernization-period-column="long" data-modernization-final-total hidden' not in rendered


def test_regional_summary_totals_render_as_rows_inside_the_main_table():
    context = _template_context()
    values = tuple(str(value) for value in range(1, 16))
    summary_row = {
        "region": "Тестовый регион",
        "count": 3,
        "values": values,
        "label": "Тестовый регион",
        "level": "region",
    }
    context["regional_summary"].update({
        "has_rows": True,
        "has_russia_total": True,
        "rows": [summary_row],
        "total": {"count": 3, "values": values},
    })
    context["rows"] = [SimpleNamespace(
        cells=tuple("строка" for _ in context["headers"]),
        station_id=None,
        pgu_machine_id=None,
        parent_machine_id=None,
        summary_rows_after=[summary_row],
    )]
    context["total_count"] = 1
    context["first_item"] = 1
    context["last_item"] = 1

    rendered = _render_template(context)

    main_table_start = rendered.index("modernization-ego-main-table")
    table_end = rendered.index("</table>", main_table_start)
    summary_row_start = rendered.index('data-modernization-summary-row hidden', main_table_start)
    summary_row_end = rendered.index("</tr>", summary_row_start)
    summary_row = " ".join(rendered[summary_row_start:summary_row_end].split())
    summary_parser = _SummaryRowParser()
    summary_parser.feed(rendered)
    summary_cells = summary_parser.rows[0]
    summary_values_by_column = {
        int(cell["attributes"]["data-modernization-summary-column"]): cell
        for cell in summary_cells
        if "data-modernization-summary-column" in cell["attributes"]
    }
    equipment_row_start = rendered.index('<tr class="align-middle">', main_table_start)
    equipment_row_end = rendered.index("</tr>", equipment_row_start)

    assert main_table_start < equipment_row_start < equipment_row_end < summary_row_start < table_end
    assert 'data-modernization-regional-summary-toggle aria-expanded="false"' in rendered
    assert ">Тестовый регион</td>" in summary_row
    assert summary_row.count('<td class="text-center ') == len(context["filter_columns"][7:])
    assert summary_cells[0]["attributes"]["colspan"] == "9"
    assert "hidden" in summary_values_by_column[7]["attributes"]
    assert "hidden" in summary_values_by_column[8]["attributes"]
    assert summary_values_by_column[7]["text"].strip() == ""
    assert summary_values_by_column[8]["text"].strip() == ""
    assert summary_values_by_column[9]["text"].strip() == "1"
    assert summary_values_by_column[14]["text"].strip() == "6"
    assert summary_values_by_column[20]["text"].strip() == "7"
    assert summary_values_by_column[25]["text"].strip() == "12"
    assert "> 3 </td>" in summary_row
    assert "> 7 </td>" in summary_row
    assert "> 15 </td>" in summary_row
    assert "modernizationRegionSums" not in rendered
    assert '<tr class="table-danger fw-bold modernization-ego-regional-summary-row modernization-ego-summary-level-russia"' in rendered
    assert "Россия, всего" in rendered

    script_path = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "static"
        / "js"
        / "generation"
        / "modernization_ego.js"
    )
    script = script_path.read_text(encoding="utf-8")
    assert 'document.querySelector("[data-modernization-regional-summary-toggle]")' in script
    assert 'document.querySelectorAll("[data-modernization-summary-row]")' in script
    assert "regionalSummaryToggle.addEventListener(\"click\"" in script
    assert 'persistDisplayState("show_totals", visible)' in script
    assert 'persistDisplayState(group === "pgu" ? "show_pgu" : "show_regions", visible)' in script
    assert 'group === "pgu" || group === "regions"' in script
    assert 'group === "pgu" ? "show_pgu" : "show_regions"' in script
    assert 'window.armGsExportExcel(exportButton, exportUrl);' in script
    assert 'params.delete("page");' in script
    assert 'params.set("per_page", "all");' in script
    assert 'params.set("page", link.dataset.page);' in script
    assert 'const params = new URLSearchParams(window.location.search);' in script
    assert 'label.colSpan = visible ? 7 : 9;' in script
    assert 'cell.hidden = !visible;' in script


def test_pagination_is_centered_and_row_counter_is_removed():
    rendered = _render_template(_template_context())

    pagination_start = rendered.index(
        'class="d-flex justify-content-center align-items-center flex-wrap gap-2 mt-2"'
    )
    pagination_parent = rendered[pagination_start:]
    assert "Показаны строки" not in rendered
    assert '<nav aria-label="Пагинация модернизации ЕГО">' in pagination_parent


def test_modernization_event_labels_are_abbreviated_in_the_first_column():
    context = _template_context()
    width = len(context["headers"])
    changed_power = ["" for _ in range(width)]
    no_power_change = ["" for _ in range(width)]
    changed_power[0] = "С изменением мощности"
    no_power_change[0] = "Без изменения мощности"
    context["rows"] = [
        SimpleNamespace(cells=tuple(changed_power), station_id=None),
        SimpleNamespace(cells=tuple(no_power_change), station_id=None),
    ]

    rendered = _render_template(context)

    assert "С изм" in rendered
    assert "Без изм" in rendered
    assert "С изменением мощности" not in rendered
    assert "Без изменения мощности" not in rendered


def test_summary_rows_merge_seven_visible_columns_when_region_columns_are_hidden():
    context = _template_context()
    summary_values = tuple(str(index) for index in range(6 + 5 + 4))
    context["rows"] = [SimpleNamespace(
        cells=tuple("" for _ in context["headers"]),
        station_id=None,
        summary_rows_after=[{
            "label": "Тестовый регион",
            "level": "region",
            "count": 1,
            "values": summary_values,
        }],
    )]

    rendered = _render_template(context)

    assert '<tr class="table-secondary fw-bold modernization-ego-regional-summary-row modernization-ego-summary-level-region"' in rendered
    assert '<td class="modernization-ego-summary-label text-start" colspan="9" data-modernization-summary-label>Тестовый регион</td>' in rendered


def test_summary_rows_use_station_list_colors_for_each_aggregation_level():
    context = _template_context()
    summary_values = tuple(str(index) for index in range(6 + 5 + 4))
    colors_by_level = {
        "region": "table-secondary",
        "regional-system": "table-info",
        "union": "table-primary",
        "type": "table-light",
    }
    context["rows"] = [SimpleNamespace(
        cells=tuple("" for _ in context["headers"]),
        station_id=None,
        pgu_machine_id=None,
        parent_machine_id=None,
        summary_rows_after=[{
            "label": level,
            "level": level,
            "count": 1,
            "values": summary_values,
        } for level in colors_by_level],
    )]

    rendered = _render_template(context)

    for level, color in colors_by_level.items():
        assert f'<tr class="{color} fw-bold modernization-ego-regional-summary-row modernization-ego-summary-level-{level}"' in rendered


def test_modernization_year_columns_share_fixed_width():
    css_path = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "static"
        / "css"
        / "generation"
        / "modernization_ego.css"
    )
    css = css_path.read_text(encoding="utf-8")

    assert ".modernization-ego-table thead th.modernization-ego-year-column" in css
    assert "width: 10rem;\n    min-width: 10rem;\n    max-width: 10rem;" in css
    assert ".modernization-ego-main-table {\n    width: max(100%, 90rem);\n    min-width: 90rem;\n    table-layout: fixed;" in css
    assert ".modernization-ego-main-table.modernization-ego-with-long-period {\n    width: max-content;\n    min-width: 100%;\n    table-layout: fixed;" in css
    assert ".modernization-ego-main-table tbody td {\n    min-width: 0;\n    max-width: none;\n    white-space: normal;" in css
    assert ".modernization-ego-main-table.modernization-ego-with-long-period thead th.modernization-ego-year-column" not in css
    assert ".modernization-ego-main-table tbody td.modernization-ego-event-column {\n    text-align: center;" in css
    assert ".modernization-ego-main-table tbody td:nth-child(n + 10) {\n    text-align: center;" in css
    assert ".table-responsive .modernization-ego-main-table thead tr:nth-child(1) th {\n    top: var(--pd-summary-controls-sticky-height, 0px);\n    z-index: 401;" in css
    assert ".table-responsive .modernization-ego-main-table thead tr:nth-child(2) th {\n    top: calc(var(--pd-summary-controls-sticky-height, 0px) + 2.625rem);\n    z-index: 400;" in css
    assert "background-color: var(--bs-success-bg-subtle, #d1e7dd) !important;" in css
    assert ".modernization-ego-main-table tbody tr.modernization-ego-regional-summary-row > td" in css
    assert "border-top: 2px solid var(--bs-border-color, #dee2e6);" in css
    assert "background-color: var(--bs-info-bg-subtle, #cff4fc) !important;" not in css
    assert ".modernization-ego-summary-label {\n    text-align: left;" in css
    assert "modernization-ego-total-column-final {\n    color: #176b45;" in css
    assert "width: 4.25rem;\n    min-width: 4.25rem;\n    max-width: 4.25rem;" in css
    assert "width: 5rem;\n    min-width: 5rem;\n    max-width: 5rem;" in css


def test_long_period_reuses_compact_widths_and_appends_matching_year_columns():
    root = Path(__file__).resolve().parents[2]
    script = (root / "app" / "static" / "js" / "generation" / "modernization_ego.js").read_text(
        encoding="utf-8"
    )

    assert 'column.hasAttribute("data-modernization-year-column")' in script
    assert "yearWidth: yearWidths.length > 0" in script
    assert 'setPeriodVisibility("medium", true, mediumPeriodButton, false)' in script
    assert 'setPeriodVisibility("long", false, longPeriodButton, false)' in script
    assert 'initialPeriodVisibility.get("long")' in script
    assert "column.hidden = !mediumVisible;" in script
