import base64
import re
from pathlib import Path

import pytest

from flask.templating import render_template
from app.rational_structure.routes import calculation_parameters_routes
from test_calculation_pages import calculation_database, database, http_client


ROOT = Path(__file__).resolve().parents[2]
FILTER_SCRIPT = (ROOT / "app/static/js/rational_structure/calculation_technology_filters.js").read_text(encoding="utf-8")
SHARED_SEARCH_SCRIPT = (ROOT / "app/static/js/common/excel_filter_dropdown_search.js").read_text(encoding="utf-8")


def test_calculation_technology_headers_have_filter_for_every_value_column(
        calculation_database, http_client, monkeypatch):
    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client

    response = client.get("/rational_structure/calculation_parameters")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    header = re.search(
        r'<table[^>]*rs-calculation-technologies-table[^>]*>.*?<thead[^>]*>(.*?)</thead>',
        html,
        re.S,
    ).group(1)
    columns = re.findall(r'data-technology-filter-column="(\d+)"', header)

    assert sorted(columns, key=int) == [str(index) for index in range(23)]
    assert re.search(
        r'<th scope="colgroup" colspan="2">Тип</th>\s*'
        r'<th scope="col" rowspan="2" data-technology-filter-column="2">№ энерго-<br>зоны</th>\s*'
        r'<th scope="col" rowspan="2" data-technology-filter-column="3">Ред\.,',
        header,
        re.S,
    )
    assert '<th scope="col" data-technology-filter-column="0">Название</th>' in header
    assert '<th scope="col" data-technology-filter-column="1">№</th>' in header
    assert "calculation_technology_filters.js" in html


def open_technology_filters(filter_browser):
    headers = "".join(
        f'<th data-technology-filter-column="{index}">Колонка {index + 1}</th>'
        for index in range(23)
    )
    rows = []
    for zone, fuel in (("1", "Газ"), ("2", "Уголь")):
        cells = [f"<td>{zone}</td>", f"<td>{fuel}</td>"] + ["<td>1</td>"] * 21
        rows.append(f"<tr>{''.join(cells)}</tr>")

    html = f"""<!doctype html><meta charset="utf-8"><body>
        <table class="rs-calculation-technologies-table">
            <thead><tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody>
        </table>
        <script>{SHARED_SEARCH_SCRIPT}</script>
        <script>{FILTER_SCRIPT}</script>
    </body>"""
    filter_browser.get("data:text/html;base64," + base64.b64encode(html.encode()).decode())
    filter_browser.implicitly_wait(2)


def test_technology_column_filters_combine_and_coexist_with_shared_dropdown_search(filter_browser):
    open_technology_filters(filter_browser)
    filter_browser.execute_script("""
        document.querySelector('thead th[data-technology-filter-column="0"] button').click();
        const zoneTwo = document.querySelector('#technology-filter-0-menu input[value="2"]');
        zoneTwo.checked = false;
        zoneTwo.dispatchEvent(new Event('change', {bubbles: true}));
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')]
            .map(row => row.hidden);
    """) == [False, False]
    assert filter_browser.execute_script("""
        return document.querySelector('thead th[data-technology-filter-column="0"] button')
            .classList.contains('btn-outline-secondary');
    """)
    filter_browser.execute_script("""
        document.querySelector('#technology-filter-0-menu .excel-filter-actions .btn-primary').click();
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')]
            .map(row => row.hidden);
    """) == [False, True]

    filter_browser.execute_script("""
        document.querySelector('thead th[data-technology-filter-column="1"] button').click();
        const gas = document.querySelector('#technology-filter-1-menu input[value="Газ"]');
        gas.checked = false;
        gas.dispatchEvent(new Event('change', {bubbles: true}));
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')]
            .map(row => row.hidden);
    """) == [False, True]
    filter_browser.execute_script("""
        document.querySelector('#technology-filter-1-menu .excel-filter-actions .btn-primary').click();
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')]
            .map(row => row.hidden);
    """) == [True, True]
    assert filter_browser.execute_script("""
        return !document.querySelector('.rs-technology-filter-empty').hidden
            && document.querySelectorAll('.rs-technology-filter-menu .excel-filter-search').length === 23;
    """)
    filter_browser.execute_script("""
        document.querySelector('thead th[data-technology-filter-column="1"] button').click();
        document.querySelector('#technology-filter-1-menu .excel-filter-actions .btn-outline-secondary').click();
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')].map(row => row.hidden);
    """) == [False, True]

    for close_action in (
        "document.body.click()",
        "document.querySelector('#technology-filter-0-menu input[type=search]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))",
        "document.querySelector('thead th[data-technology-filter-column=\"0\"] button').click()",
        "document.querySelector('thead th[data-technology-filter-column=\"2\"] button').click()",
    ):
        filter_browser.execute_script("""
            document.querySelector('thead th[data-technology-filter-column="0"] button').click();
            const menu = document.querySelector('#technology-filter-0-menu');
            const search = menu.querySelector('input[type="search"]');
            search.value = 'absent';
            search.dispatchEvent(new Event('input', {bubbles: true}));
            const all = menu.querySelector('[data-select-all]');
            all.checked = false;
            all.dispatchEvent(new Event('change', {bubbles: true}));
        """)
        assert filter_browser.execute_script("""
            return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')].map(row => row.hidden);
        """) == [False, True]
        filter_browser.execute_script(close_action)
        assert filter_browser.execute_script("""
            const menu = document.querySelector('#technology-filter-0-menu');
            return !menu.classList.contains('show')
                && menu.querySelector('input[value="1"]').checked
                && !menu.querySelector('input[value="2"]').checked
                && menu.querySelector('input[type="search"]').value === '';
        """)

    filter_browser.execute_script("""
        document.querySelector('thead th[data-technology-filter-column="0"] button').click();
        const all = document.querySelector('#technology-filter-0-menu [data-select-all]');
        all.checked = false;
        all.dispatchEvent(new Event('change', {bubbles: true}));
        document.querySelector('#technology-filter-0-menu .excel-filter-actions .btn-primary').click();
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')].every(row => row.hidden);
    """)
    filter_browser.execute_script("""
        document.querySelector('thead th[data-technology-filter-column="0"] button').click();
        document.querySelector('#technology-filter-0-menu .excel-filter-actions .btn-outline-secondary').click();
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')].map(row => row.hidden);
    """) == [False, False]


@pytest.mark.parametrize("query, unchecked, expected_hidden", (
    ("  гА  ", None, [False, True]),
    ("голь", None, [True, False]),
    ("absent", None, [True, True]),
    ("  ", None, [False, False]),
    ("Газ", "Газ", [True, True]),
    ("", "Уголь", [False, True]),
))
def test_apply_uses_search_and_checked_values(filter_browser, query, unchecked, expected_hidden):
    open_technology_filters(filter_browser)
    filter_browser.execute_script("""
        document.querySelector('thead th[data-technology-filter-column="1"] button').click();
        const menu = document.querySelector('#technology-filter-1-menu');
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
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')].map(row => row.hidden);
    """) == [False, False]
    filter_browser.execute_script("""
        document.querySelector('#technology-filter-1-menu .excel-filter-actions .btn-primary').click();
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')].map(row => row.hidden);
    """) == expected_hidden
    filter_browser.execute_script("""
        document.querySelector('thead th[data-technology-filter-column="1"] button').click();
        const menu = document.querySelector('#technology-filter-1-menu');
        const search = menu.querySelector('input[type="search"]');
        search.value = 'absent';
        search.dispatchEvent(new Event('input', {bubbles: true}));
        menu.querySelector('.excel-filter-actions .btn-outline-secondary').click();
    """)
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('tbody tr:not(.rs-technology-filter-empty)')].map(row => row.hidden);
    """) == [False, False]


def test_energy_zone_bottom_border_overrides_shared_table_styles(filter_browser):
    styles = "\n".join(
        (ROOT / "app/static/css" / path).read_text(encoding="utf-8")
        for path in ("bootstrap.min.css", "table_headers.css",
                     "rational_structure/calculation_parameters.css")
    )
    html = f"""<!doctype html><meta charset="utf-8"><style>{styles}</style>
        <div class="rs-optimization-page">
            <table class="table table-bordered table-striped rs-calculation-technologies-table">
                <thead class="table-success"><tr><th>Zone</th><th>Technology</th></tr></thead>
                <tbody>
                    <tr><td>1</td><th scope="row">First</th></tr>
                    <tr class="rs-energy-zone-last-row"><td>1</td><th scope="row">Last</th></tr>
                    <tr class="rs-energy-zone-last-row"><td>2</td><th scope="row">Only</th></tr>
                </tbody>
            </table>
        </div>"""
    filter_browser.get("data:text/html;base64," + base64.b64encode(html.encode()).decode())
    assert filter_browser.execute_script("""
        return [...document.querySelectorAll('.rs-energy-zone-last-row > *')]
            .map(cell => getComputedStyle(cell).borderBottom);
    """) == ["1px solid rgb(73, 80, 87)"] * 4
    assert filter_browser.execute_script("""
        return getComputedStyle(document.querySelector('tbody tr:first-child td')).borderBottomColor;
    """) != "rgb(73, 80, 87)"


@pytest.fixture(scope="module")
def filter_browser():
    pytest.importorskip("selenium")
    from selenium import webdriver

    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    driver = webdriver.Chrome(options=options)
    yield driver
    driver.quit()
