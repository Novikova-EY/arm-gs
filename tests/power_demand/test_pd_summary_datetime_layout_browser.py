"""Filling date fields must not redistribute height inside rowspan blocks."""
import base64

import pytest

from test_pd_coeff_numeric_cells_browser import ROOT, numeric_browser
from selenium.webdriver.support.ui import WebDriverWait


@pytest.mark.parametrize("column_width", [80, 180])
def test_date_field_sizing_does_not_move_neighboring_rows(numeric_browser, column_width):
    css = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in (
        "app/static/css/bootstrap.min.css",
        "app/static/css/energy_consumption_live_save.css",
        "app/static/css/power_demand_live_save.css",
        "app/static/css/power_demand_summary_page.css",
    ))
    script = (ROOT / "app/static/js/power_demand/datetime_fields.js").read_text(encoding="utf-8")
    html = f'''<!doctype html><meta charset="utf-8"><style>{css}</style>
        <table id="powerDemandSummaryTable" data-active-summary="oes"
            class="table power-demand-summary-table fuel-params-edit-table pd-coeff-year-seg-table" style="width:800px">
        <tbody>
        <tr data-parameter-key="max_power"><td rowspan="4" style="width:160px">
            <div style="height:540px">Энергосистема</div></td><td>Максимум</td><td>150 000</td></tr>
        <tr data-parameter-key="peak_datetime"><td>Дата максимума</td>
            <td class="summary-year-cell pd-summary-control-cell" style="width:{column_width}px">
            <textarea class="form-control fuel-param-input power-demand-summary-datetime-field"
                data-parameter-key="peak_datetime" data-initial="17.02.2026 11:00">17.02.2026 11:00</textarea></td></tr>
        <tr data-parameter-key="combined_on_oes"><td>Совмещенный максимум ОЭС</td><td>100 000</td></tr>
        <tr data-parameter-key="combined_on_ees"><td>Совмещенный максимум ЕЭС</td><td>90 000</td></tr>
        </tbody></table>
        <script>
        window.rowHeights = [];
        function sample() {{
            window.rowHeights.push(Array.from(document.querySelectorAll('tbody tr'),
                row => row.getBoundingClientRect().height));
            if (window.rowHeights.length < 15) requestAnimationFrame(sample);
        }}
        requestAnimationFrame(sample);
        </script><script>{script}</script>'''
    driver = numeric_browser
    driver.get("data:text/html;base64," + base64.b64encode(html.encode()).decode())
    WebDriverWait(driver, 5).until(lambda browser: browser.execute_script("return rowHeights.length === 15"))
    samples = driver.execute_script("return rowHeights")
    for heights in zip(*samples):
        assert max(heights) - min(heights) < 0.5, samples
    state = driver.execute_script('''
        const field = document.querySelector('textarea');
        const cell = field.closest('td');
        return {value:field.value, initial:field.dataset.initial,
            clipped:field.scrollHeight > field.clientHeight + 1 || field.scrollWidth > field.clientWidth + 1,
            fills:Math.abs(field.getBoundingClientRect().height - cell.clientHeight) <= 1,
            padding:parseFloat(field.style.paddingTop)};
    ''')
    assert state["value"] == state["initial"] == "17.02.2026\n11:00"
    assert state["clipped"] is False
    assert state["fills"] is True
    assert state["padding"] > 3.2
