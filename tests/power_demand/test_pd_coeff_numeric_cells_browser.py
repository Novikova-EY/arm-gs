"""Numeric coefficient-summary cells must grow instead of wrapping or clipping."""
import base64
from pathlib import Path

import pytest

pytest.importorskip("selenium")
from selenium import webdriver


ROOT = Path(__file__).resolve().parents[2]
NUMBER = "1 234 567 890 123 456 789,123456"


@pytest.fixture(scope="module")
def numeric_browser():
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    driver = webdriver.Chrome(options=options)
    driver.set_window_size(900, 700)
    yield driver
    driver.quit()


def open_summary(driver, view, editable=True, coeff=True):
    css = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in (
        "app/static/css/bootstrap.min.css",
        "app/static/css/power_demand_summary_page.css",
    ))
    classes = "pd-coeff-year-seg-table" if coeff else ""
    if editable:
        classes += " fuel-params-edit-table"
    controls = "".join(f'<td class="summary-year-cell pd-summary-control-cell"><input '
                       f'class="form-control {name}" value="{NUMBER}"></td>' for name in (
                           "fuel-param-input", "pd-coeff-medium-k-input", "pd-coeff-display-k", "pd-coeff-display-mw"))
    html = f'''<style>{css}
        .power-demand-summary-table {{
            --pd-summary-hist-col-w:18rem;
            --pd-coeff-mixin-num-col-w:6.5rem;
            --pd-coeff-mixin-sample-col-w:7rem;
            --pd-coeff-mixin-source-col-w:7.5rem;
        }}</style>
        <div id="powerDemandSummaryScrollWrap" class="power-demand-summary-scroll" style="width:800px">
        <table id="powerDemandSummaryTable" class="table power-demand-summary-table {classes}" data-summary-view="{view}">
        <colgroup>{'<col class="summary-col-year">' * 8}</colgroup>
        <tbody><tr data-parameter-key="max_power">
            <td class="summary-year-cell" id="number">{NUMBER}</td>
            <td class="summary-hist-cell" id="history">{NUMBER}</td>
            {controls}
            <td class="summary-coeff-mixin-cell summary-coeff-gs5-cell" id="coefficient">{NUMBER}</td>
            <td class="summary-coeff-mixin-cell summary-coeff-manual-cell"><input class="form-control pd-coeff-manual-input" value="{NUMBER}"></td>
        </tr><tr data-parameter-key="peak_datetime">
            <td class="summary-year-cell" id="date">17.02.2026 11:00</td>
            <td class="summary-hist-cell" id="history-date">17.02.2026 11:00</td>
            <td class="summary-year-cell pd-summary-control-cell"><textarea class="fuel-param-input power-demand-summary-datetime-field">17.02.2026\n11:00</textarea></td>
        </tr></tbody></table></div>'''
    driver.get("data:text/html;base64," + base64.b64encode(html.encode("utf-8")).decode("ascii"))


@pytest.mark.parametrize("view", ["oes", "fo", "ez"])
@pytest.mark.parametrize("editable", [True, False])
def test_numeric_values_are_complete_and_horizontal_scroll_is_available(numeric_browser, view, editable):
    open_summary(numeric_browser, view, editable)
    result = numeric_browser.execute_script('''
        const wrap = document.getElementById('powerDemandSummaryScrollWrap');
        const values = Array.from(document.querySelectorAll('tr[data-parameter-key="max_power"] > td'), cell => {
            const input = cell.querySelector('input');
            const el = input || cell;
            return {whiteSpace:getComputedStyle(el).whiteSpace, clipped:el.scrollWidth > el.clientWidth + 1,
                ellipsis:getComputedStyle(el).textOverflow === 'ellipsis'};
        });
        wrap.scrollLeft = wrap.scrollWidth;
        return {values, scrolls:wrap.scrollLeft > 0, overflowX:getComputedStyle(wrap).overflowX,
            date:getComputedStyle(document.getElementById('date')).whiteSpace,
            historyDate:getComputedStyle(document.getElementById('history-date')).whiteSpace,
            dateInput:getComputedStyle(document.querySelector('textarea')).whiteSpace};
    ''')
    assert result["values"] == [{"whiteSpace": "nowrap", "clipped": False, "ellipsis": False}] * 8
    assert result["scrolls"]
    assert result["overflowX"] == "auto"
    assert result["date"] == result["historyDate"] == "normal"
    assert result["dateInput"] == "pre-wrap"


def test_input_width_grows_while_typing_without_blur(numeric_browser):
    open_summary(numeric_browser, "oes")
    result = numeric_browser.execute_script('''
        const input = document.querySelector('input.pd-coeff-medium-k-input');
        input.value = '0,1';
        input.focus();
        const before = input.getBoundingClientRect().width;
        input.value = '1234567890123456789,123456';
        input.dispatchEvent(new Event('input', {bubbles:true}));
        return {before, after:input.getBoundingClientRect().width,
            clipped:input.scrollWidth > input.clientWidth + 1, focused:document.activeElement === input};
    ''')
    assert result["after"] > result["before"]
    assert not result["clipped"]
    assert result["focused"]


def test_non_coefficient_summary_keeps_existing_sizing(numeric_browser):
    open_summary(numeric_browser, "oes", coeff=False)
    result = numeric_browser.execute_script('''
        const input = document.querySelector('input.pd-coeff-medium-k-input');
        return {layout:getComputedStyle(document.querySelector('table')).tableLayout,
            fieldSizing:getComputedStyle(input).fieldSizing};
    ''')
    assert result == {"layout": "fixed", "fieldSizing": "fixed"}
