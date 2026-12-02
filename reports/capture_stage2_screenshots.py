# -*- coding: utf-8 -*-
"""Capture stage-two module screens with an anonymized display name."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app

BASE = "http://127.0.0.1:5000"
OUT = Path(__file__).parent / "stage2_screenshots"
OUT.mkdir(parents=True, exist_ok=True)
ANONYMIZED_NAME = "ФИО пользователя"
DATABASE_VERSION_ID = 46

PAGES = [
    ("application_home", "/"),
    ("output_documents", "/output_documents_transfer"),
    ("ecology_home", "/ecology/"),
    ("ecology_gis_tek_pg", "/ecology/gis_tek/pg/"),
    ("ecology_gis_tek_zv", "/ecology/gis_tek/pollutants/"),
    ("ecology_analysis_pg", "/ecology/analysis/pg-vse/"),
    ("ecology_operating_tes", "/ecology/operating_tes/vsego/obemy/"),
    ("ecology_new_tes", "/ecology/new_tes/vsego/obemy/"),
    ("ecology_totals", "/ecology/totals_summary/pg-vse/"),
    ("rational_home", "/rational_structure/"),
    ("rational_territory_inputs", "/rational_structure/territory_inputs"),
    ("rational_technical_hub", "/rational_structure/technical_characteristics/hub"),
    ("rational_technical_characteristics", "/rational_structure/technical_characteristics"),
    ("rational_equipment_runtime", "/rational_structure/equipment_runtime"),
    ("rational_calculation_parameters", "/rational_structure/calculation_parameters"),
    ("rational_daily_graphs", "/rational_structure/daily_graphs"),
    ("rational_marginal_price", "/rational_structure/marginal_price"),
    ("rational_results_technologies", "/rational_structure/calculated_values/technologies"),
    ("rational_results_powers", "/rational_structure/calculated_values/powers"),
]


def make_session_cookie() -> str:
    app = create_app()
    with app.test_client() as client:
        with client.session_transaction() as session:
            session["_user_id"] = "1"
            session["_fresh"] = True
            session["database_version_id"] = DATABASE_VERSION_ID
        client.get("/")
        cookie = client.get_cookie("session", domain="localhost")
        if cookie is None:
            raise RuntimeError("Не удалось получить сессионную cookie приложения.")
        return cookie.value


def make_driver() -> webdriver.Chrome:
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1700,1100")
    options.add_argument("--hide-scrollbars")
    options.add_argument("--force-device-scale-factor=1")
    driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(90)
    return driver


def anonymize_header(driver: webdriver.Chrome) -> None:
    driver.execute_script(
        """
        const alias = arguments[0];
        const nodes = document.querySelectorAll('span.me-4.fs-4');
        if (!nodes.length) throw new Error('Не найдена подпись пользователя в шапке.');
        nodes.forEach(node => { node.textContent = alias; });
        document.querySelectorAll('.toast,.alert,.modal-backdrop').forEach(node => {
          node.style.display = 'none';
        });
        """,
        ANONYMIZED_NAME,
    )
    labels = driver.find_elements(By.CSS_SELECTOR, "span.me-4.fs-4")
    if not labels or any(label.text != ANONYMIZED_NAME for label in labels):
        raise RuntimeError("Не удалось проверить обезличенное имя в шапке.")


def capture(driver: webdriver.Chrome, name: str, route: str) -> tuple[str, str]:
    driver.get(BASE + route)
    WebDriverWait(driver, 60).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    time.sleep(1.0)
    anonymize_header(driver)
    body = driver.find_element(By.TAG_NAME, "body").text
    if "Internal Server Error" in body or "Not Found" in body:
        raise RuntimeError(f"Страница вернула ошибку: {route}")
    target = OUT / f"{name}.png"
    driver.save_screenshot(str(target))
    return target.name, driver.title


def main() -> None:
    cookie = make_session_cookie()
    driver = make_driver()
    manifest = ["file\troute\ttitle\tdisplay_name"]
    errors = []
    try:
        driver.get(BASE + "/auth/login")
        driver.delete_all_cookies()
        driver.add_cookie({"name": "session", "value": cookie, "path": "/"})
        for name, route in PAGES:
            try:
                filename, title = capture(driver, name, route)
                manifest.append(f"{filename}\t{route}\t{title}\t{ANONYMIZED_NAME}")
                print(f"OK {filename}")
            except Exception as error:
                errors.append((name, route, str(error)))
                print(f"FAIL {name} {route}: {error}")
    finally:
        driver.quit()
    (OUT / "manifest.tsv").write_text("\n".join(manifest) + "\n", encoding="utf-8")
    if errors:
        print(f"Завершено с ошибками: {len(errors)}")
        for name, route, message in errors:
            print(f"{name}\t{route}\t{message}")
        raise SystemExit(1)
    print(f"Сохранено снимков: {len(PAGES)}")


if __name__ == "__main__":
    main()
