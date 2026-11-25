"""Shared filter enhancement must settle, including repeated option labels."""
import base64
from pathlib import Path

import pytest

pytest.importorskip("selenium")
from selenium import webdriver
from selenium.webdriver.support.ui import WebDriverWait


SCRIPT = (Path(__file__).resolve().parents[2]
          / "app/static/js/common/excel_filter_dropdown_search.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def filter_browser():
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    driver = webdriver.Chrome(options=options)
    yield driver
    driver.quit()


def open_filters(driver, menu_class="dropdown-menu"):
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
        menu.innerHTML = '<div class="options">' +
            ['Zulu', 'Alpha', 'Zulu', 'Alpha', 'Item 10', 'Item 2'].map((label, index) =>
                '<label><input type="checkbox" name="territory" value="' + index + '">' + label + '</label>'
            ).join('') + '</div>';
        document.getElementById('host').appendChild(menu);
    """, menu_class)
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


def test_refdata_options_keep_server_order(filter_browser):
    open_filters(filter_browser, "dropdown-menu refdata-filter-menu")
    assert filter_browser.execute_script("""
        return Array.from(document.querySelectorAll('.options label')).map(row => row.textContent);
    """) == ["Zulu", "Alpha", "Zulu", "Alpha", "Item 10", "Item 2"]
    assert filter_browser.execute_script("return window.observerLimitReached") is False
