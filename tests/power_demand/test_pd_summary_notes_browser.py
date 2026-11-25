"""Notes grow with their content and stay aligned with coefficient headers."""
import base64

import pytest

from test_pd_coeff_numeric_cells_browser import ROOT, numeric_browser


def open_notes(driver, view, editable=True):
    css = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in (
        "app/static/css/bootstrap.min.css",
        "app/static/css/energy_consumption_live_save.css",
        "app/static/css/power_demand_live_save.css",
        "app/static/css/power_demand_summary_page.css",
    ))
    main = (ROOT / "app/static/js/power_demand/demand_summary_page_main.js").read_text(encoding="utf-8")
    visibility = main[main.index("        function syncCoeffPeriodHeaderColspans("):
                      main.index("        window.__pdPdSummaryReapplyCoeffYearVisibility")]
    layout = (ROOT / "app/static/js/power_demand/demand_summary_page_layout.js").read_text(encoding="utf-8")
    heights = layout[layout.index("        function clearSummaryNoteFieldHeights("):
                     layout.index("        function repositionEntityCellsAndRowspans(")]
    binding = layout[layout.index("        if (!summaryTable.dataset.pdNoteFieldInputBound)"):
                     layout.index("        function buildModalKeyMapFromDom(")]
    years = range(2026, 2043)
    headers = "".join(f'<th class="summary-year-col" data-summary-year="{year}" '
                      f'data-coeff-year-segment="{"medium" if year < 2032 else "long"}">{year}</th>' for year in years)
    values = "".join(f'<td class="summary-year-cell" data-summary-year="{year}">15 528,7</td>' for year in years)
    note = ('<textarea rows="1" class="form-control fuel-param-input power-demand-summary-note-field"></textarea>'
            if editable else '<span class="text-break"></span>')
    mode = "editable" if editable else "readonly"
    html = f'''<style>{css}
        .power-demand-summary-table {{ --pd-summary-entity-col-w:10rem; --pd-summary-parameter-col-w:14rem; }}
        .pd-coeff-year-col-hidden {{ display:none !important; }}
        .summary-col-note {{ width:14rem; min-width:6rem; }}
        </style><div class="power-demand-summary-scroll" style="width:800px">
        <table id="powerDemandSummaryTable" data-active-summary="{view}" data-coeff-base-year="2025"
            class="table power-demand-summary-table pd-coeff-year-seg-table fuel-params-edit-table">
        <colgroup><col><col>{'<col class="summary-col-year">' * 17}<col class="summary-col-note"></colgroup>
        <thead><tr class="power-demand-coeff-thead-top"><th colspan="2">Показатели</th>
            <th class="power-demand-coeff-period-th" data-coeff-group="medium" data-pd-coeff-period-cspan-mw="6" colspan="6">Среднесрочный период</th>
            <th class="power-demand-coeff-period-th" data-coeff-group="long" data-pd-coeff-period-cspan-mw="12" colspan="12">Долгосрочный период</th>
            <th class="summary-col-note-header" id="note-header">Примечание</th></tr>
        <tr><th>Энергосистема</th><th>Параметр</th>{headers}<th></th></tr></thead>
        <tbody><tr><td rowspan="3">ОЭС</td><td>Максимум</td>{values}
            <td rowspan="3" class="summary-entity-note-cell pd-summary-note-cell"><div class="summary-entity-note-wrap pd-summary-note-{mode}">{note}</div></td></tr>
        <tr><td>Совмещенное потребление</td>{values}</tr><tr><td>k</td>{values}</tr></tbody></table></div>
        <script>const table = document.querySelector('table'), summaryTable = table;
            {visibility}
            {heights}
            {binding}
            clearManualYearVisibility(); syncSummaryNoteFieldHeights();
        </script>'''
    driver.get("data:text/html;base64," + base64.b64encode(html.encode("utf-8")).decode("ascii"))


@pytest.mark.parametrize("view", ["oes", "fo", "ez"])
def test_notes_header_matches_last_body_column_for_partial_long_period(numeric_browser, view):
    open_notes(numeric_browser, view)
    result = numeric_browser.execute_script('''
        const header = document.getElementById('note-header').getBoundingClientRect();
        const cell = document.querySelector('td.summary-entity-note-cell').getBoundingClientRect();
        return {left:header.left-cell.left, right:header.right-cell.right,
            span:document.querySelector('[data-coeff-group="long"]').colSpan};
    ''')
    assert result["span"] == 11
    assert abs(result["left"]) <= 1
    assert abs(result["right"]) <= 1


@pytest.mark.parametrize("view", ["oes", "fo", "ez"])
@pytest.mark.parametrize("editable", [True, False])
def test_notes_expand_and_shrink_without_internal_scroll(numeric_browser, view, editable):
    open_notes(numeric_browser, view, editable)
    result = numeric_browser.execute_script('''
        const cell = document.querySelector('td.summary-entity-note-cell');
        const field = cell.querySelector('textarea, span');
        const measure = () => ({cell:cell.getBoundingClientRect().height,
            clipped:field.scrollHeight > field.clientHeight + 1 || field.scrollWidth > field.clientWidth + 1,
            overflow:getComputedStyle(field).overflowY});
        const set = text => {
            if (field.tagName === 'TEXTAREA') field.value = text; else field.textContent = text;
            field.dispatchEvent(new Event('input', {bubbles:true}));
            syncSummaryNoteFieldHeights();
            return measure();
        };
        const initial = measure();
        const long = set(('Длинное примечание с переносом строки\\n').repeat(50) + 'слово'.repeat(80));
        const short = set('Короткое примечание');
        for (let i = 0; i < 5; i++) syncSummaryNoteFieldHeights();
        return {initial, long, short, settled:measure()};
    ''')
    assert result["long"]["cell"] > result["initial"]["cell"] * 2
    for state in result.values():
        assert not state["clipped"], state
        assert state["overflow"] not in ("auto", "scroll")
    assert result["short"]["cell"] < result["long"]["cell"]
    assert abs(result["short"]["cell"] - result["settled"]["cell"]) <= 1


def test_manual_year_range_counts_only_loaded_year_columns(numeric_browser):
    open_notes(numeric_browser, "oes")
    result = numeric_browser.execute_script('''
        applyManualYearVisibility(2035, 2050);
        return document.querySelector('[data-coeff-group="long"]').colSpan;
    ''')
    assert result == 8
