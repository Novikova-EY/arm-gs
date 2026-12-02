"""Shared filter enhancement must settle, including repeated option labels."""
import base64
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask, request

pytest.importorskip("selenium")
from selenium import webdriver
from selenium.webdriver.support.ui import WebDriverWait


APP_DIR = Path(__file__).resolve().parents[2] / "app"
SCRIPT = (APP_DIR / "static/js/common/excel_filter_dropdown_search.js").read_text(encoding="utf-8")
FILTER_CSS = (APP_DIR / "static/css/common/column_filter_dropdowns.css").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def filter_browser():
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    driver = webdriver.Chrome(options=options)
    yield driver
    driver.quit()


def open_filters(driver, menu_class="dropdown-menu", *, preserve_order=False):
    html = """<!doctype html><meta charset="utf-8"><body>
    <div id="host"></div>
    <script>
    window.observerCalls = 0;
    window.observerLimitReached = false;
    const NativeObserver = MutationObserver;
    window.MutationObserver = class extends NativeObserver {
        constructor(callback) {
            super((records, observer) => {
                // Keep a regression from hanging the browser and test runner.
                if (++window.observerCalls > 20) {
                    window.observerLimitReached = true;
                    observer.disconnect();
                    return;
                }
                callback(records, observer);
            });
        }
    };
    </script><script>""" + SCRIPT + """</script></body>"""
    driver.get("data:text/html;base64," + base64.b64encode(html.encode()).decode())
    driver.execute_script("""
        const menu = document.createElement('div');
        menu.id = 'filter';
        menu.className = arguments[0];
        if (arguments[1]) menu.setAttribute('data-filter-preserve-order', '');
        menu.innerHTML = '<div class="options">' +
            ['Zulu', 'Alpha', 'Zulu', 'Alpha', 'Item 10', 'Item 2'].map((label, index) =>
                '<label><input type="checkbox" name="territory" value="' + index + '">' + label + '</label>'
            ).join('') + '</div>';
        document.getElementById('host').appendChild(menu);
    """, menu_class, preserve_order)
    WebDriverWait(driver, 5).until(
        lambda browser: browser.execute_script("return !!document.querySelector('.excel-filter-no-results')")
    )


def test_dynamic_duplicate_options_settle_and_keep_search_and_selection(filter_browser):
    driver = filter_browser
    open_filters(driver)
    state = driver.execute_script("""
        const rows = Array.from(document.querySelectorAll('.options label'));
        return {limited:window.observerLimitReached,
            labels:rows.map(row => row.textContent),
            duplicates:rows.filter(row => row.classList.contains('excel-filter-option-duplicate')).length,
            searchCount:document.querySelectorAll('.excel-filter-search').length};
    """)
    assert state == {
        "limited": False,
        "labels": ["Alpha", "Alpha", "Item 2", "Item 10", "Zulu", "Zulu"],
        "duplicates": 2,
        "searchCount": 1,
    }
    driver.execute_script("""
        const input = document.querySelector('.options label input');
        input.checked = true;
        input.dispatchEvent(new Event('change', {bubbles:true}));
        const search = document.querySelector('.excel-filter-search');
        search.value = 'zulu';
        search.dispatchEvent(new Event('input', {bubbles:true}));
    """)
    assert driver.execute_script("""
        return Array.from(document.querySelectorAll('.options label input'))
            .filter(input => input.checked).map(input => input.parentElement.textContent);
    """) == ["Alpha", "Alpha"]
    assert driver.execute_script("""
        return Array.from(document.querySelectorAll('.options label'))
            .filter(row => !row.matches('.excel-filter-option-duplicate, .excel-filter-search-hidden'))
            .map(row => row.textContent);
    """) == ["Zulu"]
    driver.execute_script("""
        const search = document.querySelector('.excel-filter-search');
        search.value = 'absent';
        search.dispatchEvent(new Event('input', {bubbles:true}));
    """)
    assert driver.execute_script("return document.querySelector('.excel-filter-no-results').hidden") is False


@pytest.mark.parametrize("menu_class, preserve_order", [
    ("dropdown-menu refdata-filter-menu", False),
    ("dropdown-menu", True),
])
def test_options_keep_server_order(filter_browser, menu_class, preserve_order):
    open_filters(filter_browser, menu_class, preserve_order=preserve_order)
    assert filter_browser.execute_script("""
        return Array.from(document.querySelectorAll('.options label')).map(row => row.textContent);
    """) == ["Zulu", "Alpha", "Zulu", "Alpha", "Item 10", "Item 2"]
    assert filter_browser.execute_script("return window.observerLimitReached") is False


def test_station_territory_filters_keep_order_after_cascade(filter_browser):
    app = Flask(__name__, template_folder=str(APP_DIR / "templates"))
    app.add_url_rule("/station_list", endpoint="station_bp.station_list", view_func=lambda: "")
    options = [{"id": 1, "name": "Янтарная"}, {"id": 2, "name": "Альфа"},
               {"id": 0, "name": "не указано"}]
    filters = {
        "union_energy_system_list": options,
        "federal_district_list": options,
        "union_energy_system_filter": [2],
        "federal_district_filter": [],
    }
    with app.test_request_context("/station_list?union_energy_system_filter=2"):
        template = app.jinja_env.get_template("generation/stations/station_filters_first_row.html")
        field = lambda **kwargs: ""
        markup = template.render(request=request, url_for=app.url_for, **filters, form=SimpleNamespace(
            station_name_filter=field, external_code_filter=field, gen_company_filter=field,
        ))
    station_script = (APP_DIR / "static/js/generation/stations/station_filters_first_row.js").read_text(encoding="utf-8")
    html = (f'<!doctype html><meta charset="utf-8">{markup}'
            f'<script id="filters-data" type="application/json">{json.dumps(filters)}</script>'
            f'<script>{station_script}\ninitializeStationFilters();</script><script>{SCRIPT}</script>')
    driver = filter_browser
    driver.get("data:text/html;base64," + base64.b64encode(html.encode()).decode())

    # The cascade inserts a blank placeholder absent from the initial template.
    WebDriverWait(driver, 5).until(lambda browser: browser.execute_script(
        "return document.querySelector('#union_energy_system option').value === '';"
    ))
    for select_id in ("union_energy_system", "federal_district"):
        assert driver.execute_script("""
            const menu = document.getElementById(arguments[0]).parentElement.querySelector('.dropdown-menu');
            return Array.from(menu.querySelectorAll('label')).map(row => row.textContent.trim());
        """, select_id) == ["Янтарная", "Альфа", "не указано"]
    assert driver.execute_script("return document.querySelector('#union_energy_system').value") == "2"
    assert driver.execute_script("""
        const menu = document.querySelector('#union_energy_system').parentElement.querySelector('.dropdown-menu');
        const search = menu.querySelector('input[placeholder="Поиск..."]');
        search.value = 'аль';
        search.dispatchEvent(new Event('input', {bubbles: true}));
        return Array.from(menu.querySelectorAll('label:not(.d-none):not(.excel-filter-search-hidden)'))
            .map(row => row.textContent.trim());
    """) == ["Альфа"]


def test_station_filter_dropdown_contains_long_option_text(filter_browser):
    html = f"""<!doctype html><meta charset="utf-8">
    <style>
        .dropdown-menu {{ width: auto; min-width: 10rem; white-space: nowrap; }}
        .w-100 {{ width: 100% !important; }}
        .dropdown-item {{ display: block; white-space: nowrap; }}
        {FILTER_CSS}
    </style>
    <div id="stationsTableContainer">
        <div id="dropdown" style="position:relative;width:80px">
            <ul class="dropdown-menu w-100" data-filter-preserve-order>
                <li><label class="dropdown-item"><input type="checkbox">газ НПЗ и другие производства с длинным названием</label></li>
            </ul>
        </div>
    </div>"""
    filter_browser.get("data:text/html;base64," + base64.b64encode(html.encode()).decode())
    dimensions = filter_browser.execute_script("""
        const menu = document.querySelector('.dropdown-menu');
        const label = menu.querySelector('label');
        const menuRect = menu.getBoundingClientRect();
        const labelRect = label.getBoundingClientRect();
        return {
            menuWidth: menuRect.width,
            triggerWidth: document.getElementById('dropdown').getBoundingClientRect().width,
            menuRight: menuRect.right,
            labelRight: labelRect.right,
            labelHeight: labelRect.height,
            fontSize: parseFloat(getComputedStyle(label).fontSize),
            labelOverflow: label.scrollWidth > label.clientWidth
        };
    """)
    assert dimensions["menuWidth"] > dimensions["triggerWidth"]
    assert dimensions["labelRight"] <= dimensions["menuRight"]
    assert dimensions["labelHeight"] > dimensions["fontSize"] * 1.5
    assert dimensions["labelOverflow"] is False
