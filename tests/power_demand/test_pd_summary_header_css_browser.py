"""Border compatibility and style-recalculation regression for large summaries."""
import base64
from pathlib import Path

import pytest

pytest.importorskip('selenium')
from selenium import webdriver


@pytest.fixture(scope='module')
def header_browser():
    options = webdriver.ChromeOptions()
    options.add_argument('--headless=new')
    driver = webdriver.Chrome(options=options)
    yield driver
    driver.quit()


def open_html(driver, html):
    encoded = base64.b64encode(html.encode('utf-8')).decode('ascii')
    driver.get('data:text/html;base64,' + encoded)


@pytest.mark.parametrize('color', ['success', 'light', 'primary'])
@pytest.mark.parametrize('color_on_row', [False, True])
@pytest.mark.parametrize('summary', [False, True])
def test_colored_header_borders(header_browser, color, color_on_row, summary):
    css = (Path(__file__).resolve().parents[2] / 'app/static/css/table_headers.css').read_text(encoding='utf-8')
    header_class = '' if color_on_row else 'table-' + color
    row_class = 'table-' + color if color_on_row else ''
    table_class = 'table power-demand-summary-table' if summary else 'table'
    open_html(header_browser, f'''<style>{css}</style>
        <table class="{table_class}"><thead class="{header_class}">
        <tr class="{row_class}"><th>A</th><th>B</th></tr></thead>
        <tbody><tr><td>1</td><td>2</td></tr></tbody>
        <tbody><tr><td>3</td><td>4</td></tr></tbody></table>''')
    result = header_browser.execute_script('''
        const border = cell => {
            const s = getComputedStyle(cell);
            return [s.borderTopWidth, s.borderRightWidth, s.borderBottomWidth, s.borderLeftWidth];
        };
        return {collapse:getComputedStyle(document.querySelector('table')).borderCollapse,
            head:Array.from(document.querySelectorAll('th'), border),
            body:Array.from(document.querySelectorAll('td'), border)};
    ''')
    assert result == {
        'collapse': 'separate',
        'head': [['1px', '1px', '1px', '1px'], ['1px', '1px', '1px', '0px']],
        'body': [['0px', '1px', '1px', '1px'], ['0px', '1px', '1px', '0px']] * 2,
    }


def test_large_summary_style_recalculation(header_browser):
    css = (Path(__file__).resolve().parents[2] / 'app/static/css/table_headers.css').read_text(encoding='utf-8')
    open_html(header_browser, f'<style>{css}</style>')
    measurements = header_browser.execute_script('''
        const table = document.createElement('table');
        table.className = 'table power-demand-summary-table';
        table.innerHTML = '<thead class="table-success"><tr><th>A</th></tr></thead><tbody>' +
            Array.from({length:250}, () => '<tr>' + '<td><input value="1"></td>'.repeat(30) + '</tr>').join('') + '</tbody>';
        document.body.appendChild(table);
        void table.offsetHeight;
        const measure = () => {
            const start = performance.now();
            for (let i = 0; i < 6; i++) {
                table.style.setProperty('--sticky-thead-row1-top', i + 'px');
                void table.offsetHeight;
            }
            return performance.now() - start;
        };
        measure();
        const current = measure();
        // Recreate the old ancestor search on the same declarations and DOM.
        for (const rule of document.styleSheets[0].cssRules) {
            if (!rule.selectorText || !rule.selectorText.includes('~ tbody')) continue;
            const suffix = rule.selectorText.includes(':first-child') ? ':first-child' : '';
            rule.selectorText = ['success', 'light', 'primary'].flatMap(color => [
                '.table:has(> thead.table-' + color + ') > tbody > tr > *' + suffix,
                '.table:has(> thead > tr.table-' + color + ') > tbody > tr > *' + suffix
            ]).join(',');
        }
        void table.offsetHeight;
        return {current, legacy:measure()};
    ''')
    assert measurements['current'] < measurements['legacy'] * 0.65, measurements
