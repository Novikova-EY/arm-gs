import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def filter_page():
    scripts = "".join(
        f"<script>{(ROOT / path).read_text(encoding='utf-8')}</script>"
        for path in (
            "app/static/js/common/excel_filter_dropdown_search.js",
            "app/static/js/refdata/refdata_column_filters.js",
        )
    )
    headers = "".join(
        f"<th data-refdata-filter-key='refdata_column_{index}' "
        f"data-refdata-filter-options='{json.dumps([{'value': value, 'label': value} for value in values])}'>"
        f"Column {index}</th>"
        for index, values in enumerate((("Gas", "Coal"), ("1", "2"), ("ВЭС", "ГЭС")))
    )
    html = (
        '<!doctype html><meta charset="utf-8"><body>'
        '<table><thead><tr>' + headers + '</tr></thead><tbody>'
        '<tr><td>Gas</td><td>1</td><td><span class="station-type-picker-label" data-empty-label="Выбрать типы станций">ВЭС, СЭС</span><input type="checkbox"></td></tr>'
        '<tr><td>Coal</td><td>2</td><td><span class="station-type-picker-label" data-empty-label="Выбрать типы станций">ГЭС</span><input type="checkbox"></td></tr>'
        '</tbody></table>' + scripts + '</body>'
    ).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/refdata/example"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture(scope="module")
def blank_fuel_filter_page():
    scripts = "".join(
        f"<script>{(ROOT / path).read_text(encoding='utf-8')}</script>"
        for path in (
            "app/static/js/common/excel_filter_dropdown_search.js",
            "app/static/js/refdata/refdata_column_filters.js",
        )
    )
    html = (
        '<!doctype html><meta charset="utf-8"><body>'
        '<table><thead><tr><th data-refdata-filter-key="column_5" '
        'data-refdata-filter-options=\'[{"value":"","label":"(Пустые)"},'
        '{"value":"Газ","label":"Газ"}]\'>Тип основного топлива</th></tr></thead>'
        '<tbody><tr><td>–</td></tr><tr><td>Газ</td></tr></tbody></table>'
        + scripts + '</body>'
    ).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/refdata/equipment_group"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture(scope="module")
def filter_browser():
    pytest.importorskip("selenium")
    from selenium import webdriver

    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    driver = webdriver.Chrome(options=options)
    yield driver
    driver.quit()


def test_empty_fuel_filter_keeps_rows_rendered_with_a_dash(filter_browser, blank_fuel_filter_page):
    driver = filter_browser
    driver.get(blank_fuel_filter_page + "?page=1&column_5=")

    assert driver.execute_script("""
        const state = document.querySelector("th")._refdataFilterState;
        return state.inputs.map(input => [input.value, input.checked]);
    """) == [["", True], ["Газ", False]]
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [False, True]


def test_station_type_filter_matches_displayed_multi_value_cell(filter_browser, filter_page):
    from selenium.webdriver.support.ui import WebDriverWait

    driver = filter_browser
    driver.get(filter_page)
    driver.execute_script("""
        document.querySelectorAll("th")[2].querySelector("button").click();
        const menu = document.querySelectorAll(".refdata-filter-menu")[2];
        const options = [...menu.querySelectorAll('input[type="checkbox"]')];
        options.forEach(option => { option.checked = false; });
        const windType = options.find(option => option.value === "ВЭС");
        windType.checked = true;
        windType.dispatchEvent(new Event("change", {bubbles: true}));
        menu.querySelector(".excel-filter-actions .btn-primary").click();
    """)

    WebDriverWait(driver, 5).until(
        lambda browser: parse_qs(urlsplit(browser.current_url).query).get("refdata_column_2") == ['["ВЭС"]']
    )
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [False, True]


@pytest.mark.parametrize("close_action", (
    "document.body.click()",
    "document.querySelector('.refdata-filter-menu input[type=search]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))",
    "document.querySelector('th button').click()",
    "document.querySelectorAll('th button')[1].click()",
))
def test_pending_selection_does_not_filter_or_navigate(filter_browser, filter_page, close_action):
    driver = filter_browser
    driver.get(filter_page + '?refdata_column_0=%5B%22Gas%22%5D&page=4')
    original_url = driver.current_url
    driver.execute_script("""
        document.querySelector('th button').click();
        const menu = document.querySelector('.refdata-filter-menu');
        const all = menu.querySelector('input[type="checkbox"]');
        all.checked = true;
        all.dispatchEvent(new Event('change', {bubbles: true}));
        const search = menu.querySelector('input[type="search"]');
        search.value = 'Coal';
        search.dispatchEvent(new Event('input', {bubbles: true}));
    """)
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [False, True]
    assert driver.current_url == original_url
    driver.execute_script(close_action)
    assert driver.execute_script("""
        const menu = document.querySelector('.refdata-filter-menu');
        return !menu.classList.contains('show')
            && menu.querySelector('input[value="Gas"]').checked
            && !menu.querySelector('input[value="Coal"]').checked
            && menu.querySelector('input[type="search"]').value === ''
            && document.querySelector('th button').classList.contains('btn-primary');
    """)
    assert driver.current_url == original_url


def test_apply_and_reset_preserve_other_filters_and_reset_pagination(filter_browser, filter_page):
    from selenium.webdriver.support.ui import WebDriverWait

    driver = filter_browser
    driver.get(filter_page + '?refdata_column_1=%5B%221%22%5D&page=4&sort_by=name')
    driver.execute_script("""
        document.querySelector('th button').click();
        const menu = document.querySelector('.refdata-filter-menu');
        const coal = menu.querySelector('input[value="Coal"]');
        coal.checked = false;
        coal.dispatchEvent(new Event('change', {bubbles: true}));
    """)
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [False, True]
    assert driver.execute_script("return document.querySelector('th button').classList.contains('btn-outline-secondary')")
    driver.execute_script("document.querySelector('.refdata-filter-menu .excel-filter-actions .btn-primary').click()")
    WebDriverWait(driver, 5).until(lambda browser: 'refdata_column_0=' in browser.current_url)
    assert parse_qs(urlsplit(driver.current_url).query) == {
        'refdata_column_0': ['["Gas"]'], 'refdata_column_1': ['["1"]'], 'page': ['1'], 'sort_by': ['name'],
    }
    driver.execute_script("""
        document.querySelector('th button').click();
        document.querySelector('.refdata-filter-menu .excel-filter-actions .btn-outline-secondary').click();
    """)
    WebDriverWait(driver, 5).until(lambda browser: 'refdata_column_0=' not in browser.current_url)
    assert parse_qs(urlsplit(driver.current_url).query) == {
        'refdata_column_1': ['["1"]'], 'page': ['1'], 'sort_by': ['name'],
    }
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [False, True]


def test_apply_empty_selection_hides_all_rows(filter_browser, filter_page):
    from selenium.webdriver.support.ui import WebDriverWait

    driver = filter_browser
    driver.get(filter_page)
    driver.execute_script("""
        document.querySelector('th button').click();
        const menu = document.querySelector('.refdata-filter-menu');
        const all = menu.querySelector('input[type="checkbox"]');
        all.checked = false;
        all.dispatchEvent(new Event('change', {bubbles: true}));
    """)
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [False, False]
    driver.execute_script("document.querySelector('.refdata-filter-menu .excel-filter-actions .btn-primary').click()")
    WebDriverWait(driver, 5).until(lambda browser: 'refdata_column_0=' in browser.current_url)
    assert parse_qs(urlsplit(driver.current_url).query)['refdata_column_0'] == ['[]']
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [True, True]


@pytest.mark.parametrize("query, unchecked, expected_values, expected_hidden", (
    ("  gA  ", None, ["Gas"], [False, True]),
    ("oA", None, ["Coal"], [True, False]),
    ("absent", None, [], [True, True]),
    ("  ", None, None, [False, False]),
    ("Gas", "Gas", [], [True, True]),
    ("", "Coal", ["Gas"], [False, True]),
))
def test_apply_uses_search_and_checked_values(
        filter_browser, filter_page, query, unchecked, expected_values, expected_hidden):
    from selenium.webdriver.support import expected_conditions
    from selenium.webdriver.support.ui import WebDriverWait

    driver = filter_browser
    driver.get(filter_page + '?page=4&sort_by=name')
    original_url = driver.current_url
    driver.execute_script("""
        document.querySelector('th button').click();
        const menu = document.querySelector('.refdata-filter-menu');
        const search = menu.querySelector('input[type="search"]');
        search.value = arguments[0];
        search.dispatchEvent(new Event('input', {bubbles: true}));
        if (arguments[1] !== null) {
            const option = [...menu.querySelectorAll('input[type="checkbox"]')]
                .find(input => input.value === arguments[1]);
            option.checked = false;
            option.dispatchEvent(new Event('change', {bubbles: true}));
        }
    """, query, unchecked)
    assert driver.current_url == original_url
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [False, False]
    driver.execute_script("document.querySelector('.refdata-filter-menu .excel-filter-actions .btn-primary').click()")
    WebDriverWait(driver, 5).until(lambda browser: parse_qs(urlsplit(browser.current_url).query).get('page') == ['1'])
    params = parse_qs(urlsplit(driver.current_url).query)
    if expected_values is None:
        assert 'refdata_column_0' not in params
    else:
        assert json.loads(params['refdata_column_0'][0]) == expected_values
    assert params['sort_by'] == ['name']
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == expected_hidden

    table = driver.find_element('tag name', 'table')
    driver.execute_script("""
        document.querySelector('th button').click();
        const menu = document.querySelector('.refdata-filter-menu');
        const search = menu.querySelector('input[type="search"]');
        search.value = 'absent';
        search.dispatchEvent(new Event('input', {bubbles: true}));
        menu.querySelector('.excel-filter-actions .btn-outline-secondary').click();
    """)
    WebDriverWait(driver, 5).until(expected_conditions.staleness_of(table))
    assert 'refdata_column_0' not in parse_qs(urlsplit(driver.current_url).query)
    assert driver.execute_script("return [...document.querySelectorAll('tbody tr')].map(row => row.hidden)") == [False, False]
