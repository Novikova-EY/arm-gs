"""Exercise the real summary handlers and period UI without a working-server connection."""
import base64
import html
import json
from pathlib import Path

import pytest

pytest.importorskip("selenium")
from selenium import webdriver
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parents[2]
YEARS = list(range(2016, 2026)) + [2026, 2031, 2032, 2043, 2050]
REPORT_K = [0.2, 0.7, 0.7, 0.7, 0.7, 0.8, 0.8, 0.8, 0.8, 1]


@pytest.fixture(scope="module")
def period_browser():
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    driver = webdriver.Chrome(options=options)
    driver.set_window_size(1500, 1000)
    yield driver
    driver.quit()


def open_summary(driver, saved_long_source=True, show_period_toggle=False):
    driver.execute_script("if(window.pdCoeffPeriods){window.confirm=()=>true;window.pdCoeffPeriods.confirmDiscard();}")
    cells = {key: [] for key in ("max_power", "combined_on_oes", "k")}
    for i, year in enumerate(YEARS):
        segment = "reporting" if year <= 2025 else "medium" if year <= 2031 else "long"
        common = f'data-summary-year="{year}" data-coeff-year-segment="{segment}"'
        attrs = (f'data-model="RegionalEnergySystemDemandParameter" data-slice="{year}" '
                 'data-parent-fk="id_regional_energy_system" data-parent-id="42"')
        cells["max_power"].append(f'<td class="summary-year-mw-cell" {common}><input '
                                  f'class="fuel-param-input" data-parameter-key="max_power" {attrs} '
                                  'value="1200" data-initial="1200"></td>')
        value = REPORT_K[i] if year <= 2025 else 0.91 if year == 2031 else 0.84
        cells["combined_on_oes"].append(f'<td class="summary-year-mw-cell" {common}>{1200 * value}</td>')
        if year <= 2025:
            cells["k"].append(f'<td class="summary-year-k-cell" title="{value}" {common}>{value}</td>')
        else:
            stored = "0.910000" if year == 2031 else "0.840000" if year == 2032 else ""
            origin = {"source": "gs5", "period": "long", "base_year": 2025, "value": "0.840000"} if year == 2032 and saved_long_source else None
            cells["k"].append(f'<td class="summary-year-k-cell" title="{value}" {common}><input '
                              f'class="pd-coeff-medium-k-input" value="{value}" title="{value}" '
                              f'data-initial="{value}" data-pd-period-managed="1" data-db-coefficient="{stored}" '
                              f'data-coeff-origin="{html.escape(json.dumps(origin), quote=True)}" '
                              f'data-parameter-key="coeff_k_combined_on_oes" {attrs}></td>')
    columns = "".join(f'<td class="summary-coeff-{name}-cell summary-coeff-mixin-cell"></td>' for name in (
        "gs10", "gs10-minmax-trim", "gs5", "sample"))
    columns += '<td><input class="pd-coeff-manual-input" value="0,612345"></td>'
    columns += ''.join(f'<td class="summary-coeff-source-cell summary-coeff-mixin-cell" data-coeff-source-period="{period}"></td>'
                       for period in ("medium", "long"))
    scripts = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in (
        "app/static/js/bootstrap.bundle.min.js",
        "app/static/js/power_demand/coefficient_period_selection.js",
        "app/static/js/power_demand/demand_summary_page_main.js",
    ))
    css = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in (
        "app/static/css/bootstrap.min.css", "app/static/css/power_demand_summary_page.css",
    ))
    document = '<!DOCTYPE html><meta charset="utf-8"><style>' + css + '</style>' + '''<script>
        window.errors=[];window.addEventListener('error',e=>window.errors.push(e.message));
        window.refreshPowerDemandSummaryLayout=()=>{};
        try{sessionStorage.setItem('powerDemandSummaryCoeffYearSegVisibleV2',JSON.stringify({reporting:true,medium:false,long:false}));}catch(e){}
        window.alerts=[];window.alert=message=>window.alerts.push(message);
        window.requests=[];window.reloads=[];
        window.armGsPageScrollRestore={reload:options=>window.reloads.push(options)};
        window.database={2031:{value:'0.910000',source:'individual'},2032:{value:'0.840000',source:'gs5'}};
        window.powerDemandSaveFetch=async (url,options)=>{
            const payload=JSON.parse(options.body);window.requests.push({url,payload});
            if(window.failNext){window.failNext=false;return {ok:false,json:async()=>({ok:false,error:'Ошибка сохранения'})};}
            if(url==='/cell') return {ok:true,json:async()=>({ok:true,display_value:payload.value})};
            const values=[],skipped=[];
            payload.years.forEach(entry=>{
                const saved=window.database[entry.year];
                if(saved&&saved.source==='individual'&&!payload.replace_individual&&!entry.individual){skipped.push(entry.year);return;}
                const value=entry.value==null||entry.value===''?'':Number(String(entry.value).replace(',','.')).toFixed(6);
                const source=entry.individual?'individual':payload.source;
                window.database[entry.year]={value,source};values.push({year:entry.year,value,source});
            });
            return {ok:true,json:async()=>({ok:true,values,skipped_years:skipped,applied_years:values.map(v=>v.year)})};
        };
    </script><button id="demandSummarySaveBtn">Сохранить</button>
    <button id="pdCoeffMixinColsToggle">Расчетные коэффициенты</button>
    <button id="pdCoeffKColsToggle">Строки k</button>
    <select id="rounding_digits"><option value="1">1</option><option value="2">2</option></select>
    <script type="application/json" id="pd-summary-page-config">{"csrf_token":"test"}</script>
    <table id="powerDemandSummaryTable" class="power-demand-summary-table pd-coeff-year-seg-table"
        data-summary-view="oes" data-summary-log-scope="oes" data-summary-route-variant="coeff" data-coeff-base-year="2025"
        data-pd-rounding-digits="1" data-pd-rounding-digits-k="3" data-save-cell-url="/cell"
        data-apply-coefficients-url="/apply" data-coeff-long-loaded="1"
        style="--pd-coeff-mixin-source-col-w:10rem;--pd-coeff-mixin-num-col-w:6.5rem;--pd-coeff-mixin-sample-col-w:7rem"><tbody>
    <tr class="summary-row-param" data-parameter-key="max_power" data-is-block-start="1"
        data-demand-model-name="RegionalEnergySystemDemandParameter" data-parent-fk-column="id_regional_energy_system"
        data-parent-id="42">''' + "".join(cells["max_power"]) + '''</tr>
    <tr class="summary-row-param" data-parameter-key="combined_on_oes" data-demand-model-name="RegionalEnergySystemDemandParameter">''' + "".join(cells["combined_on_oes"]) + '''</tr>
    <tr class="summary-row-coeff-k" data-parameter-key="combined_on_oes">''' + columns + "".join(cells["k"]) + '''</tr>
    <tr class="summary-row-param" data-parameter-key="avg_temp"><td><input class="fuel-param-input" id="temperature"
        data-model="RegionalEnergySystemDemandParameter" data-slice="2025" data-parameter-key="avg_temp" value="1" data-initial="1"></td></tr>
    <tr class="summary-row-param" data-parameter-key="peak_datetime"><td><input class="fuel-param-input" id="datetime"
        data-model="RegionalEnergySystemDemandParameter" data-slice="2025" data-parameter-key="peak_datetime"
        value="01.01.2025 12:00" data-initial="01.01.2025 12:00"></td></tr>
    <tr class="summary-row-param" data-parameter-key="combined_on_ees"><td><input class="fuel-param-input" id="report-combined"
        data-model="RegionalEnergySystemDemandParameter" data-slice="2025" data-parameter-key="combined_on_ees" value="1" data-initial="1"></td></tr>
    </tbody></table>
    <input type="checkbox" name="coeff_sample_years" value="2017" checked>
    <input type="checkbox" name="coeff_sample_years" value="2025" checked>
    <script>''' + scripts + "</script>"
    document = document.replace('<tbody>', '<thead><tr><th colspan="6" class="power-demand-coeff-mixin-group-th">Коэффициенты</th><th data-coeff-source-period="long"></th></tr></thead><tbody>')
    if show_period_toggle:
        document = document.replace('<table id="powerDemandSummaryTable"', '<div id="powerDemandCoeffSegToggles"><button type="button" data-coeff-seg="long" aria-pressed="false">Долгосрочный период</button></div><table id="powerDemandSummaryTable"')
    driver.get("data:text/html;base64," + base64.b64encode(document.encode()).decode())
    assert driver.execute_script("return window.errors") == []
    assert driver.execute_script("return document.querySelectorAll('.pd-coeff-period-panel').length") == 2
    driver.execute_script('''
        const table=document.getElementById('powerDemandSummaryTable');
        if(table.classList.contains('pd-coeff-hide-mixin-columns')) document.getElementById('pdCoeffMixinColsToggle').click();
        if(table.classList.contains('pd-coeff-hide-k-columns')) document.getElementById('pdCoeffKColsToggle').click();
    ''')


def choose(driver, period, source):
    driver.execute_script('''
        const select=document.querySelector('[data-coeff-period="'+arguments[0]+'"] select');
        select.value=arguments[1];select.dispatchEvent(new Event('change',{bubbles:true}));
    ''', period, source)


def values(driver):
    return driver.execute_script("return Array.from(document.querySelectorAll('.pd-coeff-medium-k-input'),el=>el.value)")


def has_manual_badge(driver, year):
    return driver.execute_script('''
        return Array.from(document.querySelectorAll('td.summary-year-k-cell'))
            .some(td=>td.dataset.summaryYear===String(arguments[0])&&td.querySelector('.pd-coeff-manual-badge'));
    ''', year)


def click(driver, period, name):
    driver.execute_script("document.querySelector('[data-coeff-period=\"'+arguments[0]+'\"] .pd-coeff-period-'+arguments[1]).click()", period, name)


def modal_is_open(driver):
    return driver.execute_script("return document.getElementById('pdCoeffManualResetModal')?.classList.contains('show')||false")


def click_reset_modal(driver, action):
    driver.execute_script("document.querySelector('#pdCoeffManualResetModal .pd-coeff-reset-'+arguments[0]).click()", action)


def test_calculation_refresh_of_coefficient_input_is_not_a_user_draft(period_browser):
    driver = period_browser
    open_summary(driver)
    driver.execute_script('''
        const input=document.querySelector('.pd-coeff-medium-k-input[data-slice="2032"]');
        const event=new Event('input',{bubbles:true});
        event.pdSummaryCoefficientRefresh=true;
        input.dispatchEvent(event);
    ''')
    assert not driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")
    assert driver.execute_script("return window.requests.length===0")
    assert driver.execute_script("return !document.querySelector('.pd-coeff-medium-k-input[data-slice=\"2032\"]').hasAttribute('data-pd-medium-k-override')")


def test_independent_periods_preview_without_saving_and_cancel(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "medium", "gs10")
    assert values(driver) == ["0,720", "0.91", "0.84", "0.84", "0.84"]
    choose(driver, "long", "manual")
    assert values(driver) == ["0,720", "0.91", "0,612", "0,612", "0,612"]
    assert driver.execute_script("return window.requests") == []
    click(driver, "long", "cancel")
    assert values(driver) == ["0,720", "0.91", "0.84", "0.84", "0.84"]
    assert driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")
    click(driver, "medium", "cancel")
    WebDriverWait(driver, 3).until(modal_is_open)
    click_reset_modal(driver, "cancel")
    WebDriverWait(driver, 3).until(lambda d: not modal_is_open(d))
    assert values(driver) == ["0.84", "0.91", "0.84", "0.84", "0.84"]
    assert not driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")


@pytest.mark.parametrize("source,expected", [("gs10", "0,720"), ("gs10trim", "0,750"), ("gs5", "0,840"), ("manual", "0,612")])
def test_long_period_accepts_every_calculated_source(period_browser, source, expected):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", source)
    assert values(driver)[:2] == ["0.84", "0.91"]
    assert values(driver)[2:] == [expected] * 3
    assert driver.execute_script("return window.requests.length") == 0


def test_manual_source_previews_the_current_cell_value_after_it_is_entered(period_browser):
    driver = period_browser
    open_summary(driver)
    driver.execute_script('''
        const input=document.querySelector('.pd-coeff-manual-input');
        input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));
    ''')
    choose(driver, "long", "manual")
    assert values(driver)[2:] == ["0.84"] * 3
    driver.execute_script('''
        const input=document.querySelector('.pd-coeff-manual-input');
        input.value='0,612345';input.dispatchEvent(new Event('input',{bubbles:true}));
    ''')
    assert values(driver)[2:] == ["0,612"] * 3
    assert driver.execute_script("return window.requests.length") == 0


def test_apply_keeps_full_precision_and_does_not_establish_a_live_link(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "manual")
    click(driver, "long", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return !window.pdCoeffPeriods.hasDrafts()"))
    result = driver.execute_script('''
        const k=document.querySelector('.pd-coeff-medium-k-input[data-slice="2032"]');
        document.querySelector('.pd-coeff-manual-input').value='0,3';
        window.refreshPowerDemandCoeffMixins();
        return {value:k.value,title:k.title,initial:k.dataset.dbCoefficient,requests:window.requests,
            mw:document.querySelector('tr.summary-row-param[data-parameter-key="combined_on_oes"] [data-summary-year="2032"]').textContent};
    ''')
    assert result["value"] == "0,612"
    assert result["initial"] == "0.612345"
    assert float(result["title"].replace(",", ".")) == 0.612345
    assert result["mw"] == "734,8"
    assert len(result["requests"]) == 1
    assert result["requests"][0]["payload"]["source"] == "manual"
    assert result["requests"][0]["payload"]["period"] == "long"
    assert {entry["year"] for entry in result["requests"][0]["payload"]["years"]} == {2032, 2043, 2050}


def test_failed_apply_preserves_the_draft_and_allows_retry(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "gs10")
    driver.execute_script("window.failNext=true")
    click(driver, "long", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return document.querySelector('[data-coeff-period=long] .pd-coeff-period-status').textContent.includes('Ошибка')"))
    assert values(driver)[2:] == ["0,720"] * 3
    assert driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")
    click(driver, "long", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return !window.pdCoeffPeriods.hasDrafts()"))
    assert driver.execute_script("return window.requests.length") == 2


def test_save_check_preserves_stored_year_exceptions_without_a_replace_control(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "medium", "gs10")
    assert values(driver)[:2] == ["0,720", "0.91"]
    assert driver.execute_script("return document.querySelectorAll('.pd-coeff-period-panel input').length") == 0
    click(driver, "medium", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return !window.pdCoeffPeriods.hasDrafts()"))
    assert driver.execute_script("return window.requests[0].payload.replace_individual") is False
    assert values(driver)[:2] == ["0,720", "0.91"]


def test_manual_year_edit_does_not_autosave_and_can_be_cancelled(period_browser):
    driver = period_browser
    open_summary(driver)
    driver.execute_script('''
        const input=document.querySelector('.pd-coeff-medium-k-input[data-slice="2032"]');
        input.value='0,765432';input.dispatchEvent(new Event('input',{bubbles:true}));
        input.dispatchEvent(new Event('change',{bubbles:true}));input.dispatchEvent(new Event('blur'));
    ''')
    driver.execute_async_script("setTimeout(arguments[0],350)")
    assert driver.execute_script("return window.requests") == []
    click(driver, "long", "cancel")
    WebDriverWait(driver, 3).until(modal_is_open)
    click_reset_modal(driver, "cancel")
    WebDriverWait(driver, 3).until(lambda d: not modal_is_open(d))
    assert values(driver)[2:] == ["0.84"] * 3


def test_protected_coefficients_can_be_reset_to_selected_source_and_undo_reset(period_browser):
    driver = period_browser
    open_summary(driver)
    initial = driver.execute_script('''
        const badge=year=>document.querySelector('td[data-summary-year="'+year+'"] .pd-coeff-manual-badge');
        const manual=badge('2031');
        const automatic=badge('2032');
        const style=getComputedStyle(manual);
        return {manual:manual&&manual.textContent,title:manual&&manual.title,
            automatic:!!automatic,position:style.position,color:style.color,
            border:style.borderTopStyle,fontSize:parseFloat(style.fontSize)};
    ''')
    assert initial == {
        "manual": "Р",
        "title": "Ручной коэффициент – не изменится при автовыборе источника",
        "automatic": False,
        "position": "absolute",
        "color": "rgb(220, 53, 69)",
        "border": "none",
        "fontSize": 10.88,
    }

    choose(driver, "medium", "gs10")
    assert values(driver)[1] == "0.91"
    assert has_manual_badge(driver, 2031)
    click(driver, "medium", "cancel")
    WebDriverWait(driver, 3).until(modal_is_open)
    click_reset_modal(driver, "cancel")
    WebDriverWait(driver, 3).until(lambda d: not modal_is_open(d))
    assert values(driver)[1] == "0.91"
    assert has_manual_badge(driver, 2031)
    assert not driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")

    choose(driver, "long", "gs10")
    assert values(driver)[2] == "0,720"
    assert not has_manual_badge(driver, 2032)
    driver.execute_script('''
        const input=document.querySelector('.pd-coeff-medium-k-input[data-slice="2032"]');
        input.value='0,765432';input.dispatchEvent(new Event('input',{bubbles:true}));
    ''')
    assert driver.execute_script("return document.querySelector('.pd-coeff-manual-badge').textContent") == "Р"
    choose(driver, "long", "gs5")
    assert float(values(driver)[2].replace(",", ".")) == 0.765
    click(driver, "long", "cancel")
    WebDriverWait(driver, 3).until(modal_is_open)
    click_reset_modal(driver, "cancel")
    WebDriverWait(driver, 3).until(lambda d: not modal_is_open(d))
    assert values(driver)[2:] == ["0.84"] * 3
    assert not has_manual_badge(driver, 2032)
    assert not driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")
    assert has_manual_badge(driver, 2031)


def test_red_cross_opens_reset_modal_and_saves_selected_source(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "medium", "gs10")
    assert driver.execute_script("return document.querySelector('[data-coeff-period=medium] .pd-coeff-period-cancel').disabled") is False

    click(driver, "medium", "cancel")
    WebDriverWait(driver, 3).until(modal_is_open)
    preview = driver.execute_script('''
        const modal=document.getElementById('pdCoeffManualResetModal');
        return {saveText:modal.querySelector('.pd-coeff-reset-save').textContent,
            description:modal.querySelector('.pd-coeff-reset-description').textContent,
            hasDetailedTable:!!modal.querySelector('.pd-coeff-reset-years'),
            requests:window.requests.length};
    ''')
    assert preview == {"saveText": "Сохранить",
        "description": "Ручные значения будут заменены значениями источника «ГС (10 лет)».",
        "hasDetailedTable": False, "requests": 0}
    assert values(driver)[:2] == ["0,720", "0.91"]

    click_reset_modal(driver, "save")
    WebDriverWait(driver, 3).until(lambda d: not modal_is_open(d) and d.execute_script("return window.requests.length===1&&!window.pdCoeffPeriods.hasDrafts()"))
    result = driver.execute_script("return {payload:window.requests[0].payload,database:window.database[2031]}")
    assert result["payload"]["source"] == "gs10"
    assert result["payload"]["replace_individual"] is True
    assert result["database"] == {"value": "0.720000", "source": "gs10"}
    assert values(driver)[:2] == ["0,720", "0,720"]
    assert not has_manual_badge(driver, 2031)


def test_reset_modal_keeps_failed_changes_open_for_retry(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "medium", "gs10")
    driver.execute_script("window.failNext=true")
    click(driver, "medium", "cancel")
    WebDriverWait(driver, 3).until(modal_is_open)

    click_reset_modal(driver, "save")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script(
        "return !document.querySelector('#pdCoeffManualResetModal .pd-coeff-reset-feedback').hidden"
    ))
    assert modal_is_open(driver)
    assert driver.execute_script("return window.requests.length===1&&window.pdCoeffPeriods.hasDrafts()")
    assert values(driver)[:2] == ["0,720", "0,720"]

    click_reset_modal(driver, "save")
    WebDriverWait(driver, 3).until(lambda d: not modal_is_open(d) and d.execute_script(
        "return window.requests.length===2&&!window.pdCoeffPeriods.hasDrafts()"
    ))
    assert driver.execute_script("return window.database[2031].source==='gs10'")


def test_reload_opens_three_action_modal_and_saves_discards_or_cancels(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "gs10")

    prevented = driver.execute_script('''
        const event=new KeyboardEvent('keydown',{key:'F5',bubbles:true,cancelable:true});
        window.dispatchEvent(event);
        return event.defaultPrevented;
    ''')
    assert prevented
    WebDriverWait(driver, 3).until(lambda d: d.execute_script(
        "return document.getElementById('pdCoeffUnsavedChangesModal')?.classList.contains('show')"
    ))
    labels = driver.execute_script('''
        return Array.from(document.querySelectorAll('#pdCoeffUnsavedChangesModal .modal-footer button'),
            button=>button.textContent.trim());
    ''')
    assert labels == ["Сохранить", "Не сохранять", "Отмена"]
    layers = driver.execute_script('''
        return {
            backdrop:getComputedStyle(document.querySelector('.modal-backdrop')).zIndex,
            modal:getComputedStyle(document.getElementById('pdCoeffUnsavedChangesModal')).zIndex
        };
    ''')
    assert layers == {"backdrop": "1060", "modal": "1065"}

    driver.execute_script("document.querySelector('.pd-coeff-unsaved-cancel').click()")
    WebDriverWait(driver, 3).until(lambda d: not d.execute_script(
        "return document.getElementById('pdCoeffUnsavedChangesModal').classList.contains('show')"
    ))
    assert driver.execute_script("return window.pdCoeffPeriods.hasDrafts()&&window.requests.length===0")

    driver.execute_script("window.pdCoeffPeriods.requestNavigation(()=>window.navigationContinued=true)")
    driver.execute_script("document.querySelector('.pd-coeff-unsaved-discard').click()")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script(
        "return window.navigationContinued===true&&!window.pdCoeffPeriods.hasDrafts()"
    ))
    assert driver.execute_script("return window.requests.length===0")
    assert values(driver)[2:] == ["0.84"] * 3

    choose(driver, "long", "gs10")
    driver.execute_script("window.navigationContinued=false;window.pdCoeffPeriods.requestNavigation(()=>window.navigationContinued=true)")
    driver.execute_script("document.querySelector('.pd-coeff-unsaved-save').click()")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script(
        "return window.navigationContinued===true&&!window.pdCoeffPeriods.hasDrafts()&&window.requests.length===1"
    ))
    assert driver.execute_script("return window.database[2032].source==='gs10'")


def test_three_base_rows_still_autosave_but_reported_combined_value_does_not(period_browser):
    driver = period_browser
    open_summary(driver)
    driver.execute_script('''
        for(const [selector,value] of [
            ['.fuel-param-input[data-parameter-key=max_power][data-slice="2026"]','1300'],
            ['#temperature','-4,5'],['#datetime','02.01.2025 13:00'],['#report-combined','2']]){
            const input=document.querySelector(selector);input.value=value;
            input.dispatchEvent(new Event('input',{bubbles:true}));
            input.dispatchEvent(new Event('change',{bubbles:true}));
        }
    ''')
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return window.requests.length>=3"))
    driver.execute_async_script("setTimeout(arguments[0],350)")
    assert driver.execute_script("return window.requests.map(r=>r.payload.parameter_key).sort()") == ["avg_temp", "max_power", "peak_datetime"]


def test_missing_source_does_not_apply_a_previous_candidate(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "gs10")
    choose(driver, "long", "sample")
    assert values(driver)[2:] == ["0.84"] * 3
    assert driver.execute_script("return document.querySelector('[data-coeff-period=long] .pd-coeff-period-apply').disabled")
    assert not driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")


def test_rounding_is_blocked_but_global_save_applies_coefficient_drafts(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "gs10")
    driver.execute_script('''
        const select=document.getElementById('rounding_digits');select.value='2';
        select.dispatchEvent(new Event('change',{bubbles:true}));
        document.getElementById('demandSummarySaveBtn').click();
    ''')
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return window.requests.length===1&&!window.pdCoeffPeriods.hasDrafts()"))
    assert driver.execute_script("return document.getElementById('rounding_digits').value") == "1"
    assert len(driver.execute_script("return window.alerts")) == 1
    assert driver.execute_script("return window.requests[0].url") == "/apply"
    assert driver.execute_script("return window.requests[0].payload.source") == "gs10"
    assert values(driver)[2:] == ["0,720"] * 3
    assert len(driver.execute_script("return window.reloads")) == 1


def test_global_save_keeps_failed_coefficient_draft_for_retry(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "gs10")
    driver.execute_script("window.failNext=true;document.getElementById('demandSummarySaveBtn').click()")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script(
        "return document.querySelector('[data-coeff-period=long] .pd-coeff-period-status').textContent.includes('Ошибка')"
    ))
    assert driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")
    assert driver.execute_script("return window.reloads.length") == 0

    driver.execute_script("document.getElementById('demandSummarySaveBtn').click()")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script(
        "return window.requests.length===2&&!window.pdCoeffPeriods.hasDrafts()"
    ))
    assert driver.execute_script("return window.requests.length") == 2
    assert driver.execute_script("return window.reloads.length") == 1


def test_global_save_saves_all_coefficient_periods_and_regular_cells(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "medium", "gs10")
    choose(driver, "long", "manual")
    driver.execute_script('''
        const input=document.querySelector('.fuel-param-input[data-parameter-key="max_power"]');
        input.value='1250';input.dispatchEvent(new Event('input',{bubbles:true}));
        document.getElementById('demandSummarySaveBtn').click();
    ''')
    WebDriverWait(driver, 3).until(lambda d: d.execute_script(
        "return window.requests.length===3&&!window.pdCoeffPeriods.hasDrafts()"
    ))
    requests = driver.execute_script("return window.requests")
    assert [(request["url"], request["payload"].get("period")) for request in requests] == [
        ("/apply", "medium"), ("/apply", "long"), ("/cell", None),
    ]
    assert requests[2]["payload"]["value"] == "1250"
    assert not driver.execute_script("return window.alerts")
    assert len(driver.execute_script("return window.reloads")) == 1


def test_applying_one_period_keeps_the_other_period_draft(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "medium", "gs10")
    choose(driver, "long", "manual")
    click(driver, "long", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return document.querySelector('[data-coeff-period=long] .pd-coeff-period-status').textContent==='Сохранено'"))
    assert values(driver) == ["0,720", "0.91", "0,612", "0,612", "0,612"]
    assert driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")
    click(driver, "medium", "cancel")
    WebDriverWait(driver, 3).until(modal_is_open)
    click_reset_modal(driver, "cancel")
    WebDriverWait(driver, 3).until(lambda d: not modal_is_open(d))
    assert values(driver) == ["0.84", "0.91", "0,612", "0,612", "0,612"]
    assert not driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")


def test_individual_edit_after_source_preview_takes_priority(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "gs10")
    driver.execute_script('''
        const input=document.querySelector('.pd-coeff-medium-k-input[data-slice="2032"]');
        input.value='0,765432';input.dispatchEvent(new Event('input',{bubbles:true}));
    ''')
    click(driver, "long", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return !window.pdCoeffPeriods.hasDrafts()"))
    result = driver.execute_script("return window.requests[0].payload.years.find(entry=>entry.year===2032)")
    assert result["individual"] is True
    assert float(result["value"].replace(",", ".")) == 0.765432
    assert driver.execute_script("return window.database[2032].source") == "individual"


def test_discard_guard_keeps_the_preview_unless_confirmed(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "gs10")
    assert driver.execute_script("window.confirm=()=>false;return window.pdCoeffPeriods.confirmDiscard()") is False
    assert values(driver)[2:] == ["0,720"] * 3
    assert driver.execute_script("window.confirm=()=>true;return window.pdCoeffPeriods.confirmDiscard()") is True
    assert values(driver)[2:] == ["0.84"] * 3
    assert not driver.execute_script("return window.pdCoeffPeriods.hasDrafts()")


def test_sample_column_can_be_copied_to_the_long_period(period_browser):
    driver = period_browser
    open_summary(driver)
    driver.execute_script('''
        const td=document.createElement('td');
        td.innerHTML='<input type="checkbox" name="coeff_sample_years" value="2017" checked><input type="checkbox" name="coeff_sample_years" value="2025" checked>';
        document.querySelector('tr.summary-row-coeff-k').appendChild(td);
        window.refreshPowerDemandCoeffMixins();
    ''')
    choose(driver, "long", "sample")
    assert values(driver)[2:] == ["0,850"] * 3
    assert values(driver)[:2] == ["0.84", "0.91"]
    click(driver, "long", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return !window.pdCoeffPeriods.hasDrafts()"))
    assert driver.execute_script("return window.requests[0].payload.source") == "sample"


def test_year_edit_reveals_apply_controls_even_when_source_columns_were_hidden(period_browser):
    driver = period_browser
    open_summary(driver)
    driver.execute_script('''
        document.getElementById('pdCoeffMixinColsToggle').click();
        const input=document.querySelector('.pd-coeff-medium-k-input[data-slice="2032"]');
        input.value='0,765432';input.dispatchEvent(new Event('input',{bubbles:true}));
    ''')
    result = driver.execute_script('''
        const table=document.getElementById('powerDemandSummaryTable');
        const panel=document.querySelector('[data-coeff-period=long]');
        const select=panel.querySelector('select');
        const apply=panel.querySelector('.pd-coeff-period-apply');
        return {visible:!table.classList.contains('pd-coeff-hide-mixin-columns'),
            applyVisible:getComputedStyle(apply).display!=='none',
            fits:select.getBoundingClientRect().right<=panel.getBoundingClientRect().right+1};
    ''')
    assert result == {"visible": True, "applyVisible": True, "fits": True}


def test_source_dropdown_focus_does_not_highlight_its_cell(period_browser):
    driver = period_browser
    open_summary(driver)
    result = driver.execute_script('''
        const table=document.getElementById('powerDemandSummaryTable');
        table.classList.add('fuel-params-edit-table');
        const select=document.querySelector('[data-coeff-period="long"] select');
        select.focus();select.value='gs10';select.dispatchEvent(new Event('change',{bubbles:true}));
        const cell=select.closest('td');
        const cellStyle=getComputedStyle(cell);
        const selectStyle=getComputedStyle(select);
        return {focusedClass:cell.classList.contains('pd-summary-cell-focused'),
            cellShadow:cellStyle.boxShadow,selectShadow:selectStyle.boxShadow,
            selectOutline:selectStyle.outlineStyle,selectBorder:selectStyle.borderColor};
    ''')
    assert result == {
        "focusedClass": False,
        "cellShadow": "none",
        "selectShadow": "none",
        "selectOutline": "none",
        "selectBorder": "rgb(222, 226, 230)",
    }


def test_each_period_has_its_own_neighboring_dropdown_column(period_browser):
    driver = period_browser
    open_summary(driver)
    result = driver.execute_script('''
        const medium=document.querySelector('[data-coeff-period=medium]');
        const long=document.querySelector('[data-coeff-period=long]');
        const mediumCell=medium.closest('td');
        const longCell=long.closest('td');
        return {distinct:mediumCell!==longCell,neighbors:mediumCell.nextElementSibling===longCell,
            periods:[mediumCell.dataset.coeffSourcePeriod,longCell.dataset.coeffSourcePeriod],
            selects:[mediumCell.querySelectorAll('select').length,longCell.querySelectorAll('select').length],
            sameRow:Math.abs(mediumCell.getBoundingClientRect().top-longCell.getBoundingClientRect().top)<1,
            sideBySide:longCell.getBoundingClientRect().left>=mediumCell.getBoundingClientRect().right-1};
    ''')
    assert result == {"distinct": True, "neighbors": True, "periods": ["medium", "long"],
                      "selects": [1, 1], "sameRow": True, "sideBySide": True}
    choose(driver, "medium", "gs10")
    choose(driver, "long", "manual")
    assert values(driver) == ["0,720", "0.91", "0,612", "0,612", "0,612"]


def test_cells_show_only_a_plain_source_list_and_two_icon_actions_below_it(period_browser):
    driver = period_browser
    open_summary(driver)
    result = driver.execute_script('''
        return Array.from(document.querySelectorAll('.pd-coeff-period-panel'),panel=>{
            const select=panel.querySelector('select');
            const actions=panel.querySelector('.pd-coeff-period-actions');
            const buttons=Array.from(actions.querySelectorAll('button'));
            const status=panel.querySelector('[role=status]');
            return {source:select.value,period:panel.getAttribute('data-coeff-period'),options:Array.from(select.options,option=>option.textContent),
                icons:buttons.map(button=>button.textContent),colors:buttons.map(button=>getComputedStyle(button).color),
                buttonFrames:buttons.map(button=>{
                    const style=getComputedStyle(button);
                    return style.borderTopStyle==='solid'&&parseFloat(style.borderTopWidth)>=1&&parseFloat(style.borderRadius)>0;
                }),
                labels:buttons.map(button=>button.getAttribute('aria-label')),
                below:actions.getBoundingClientRect().top>=select.getBoundingClientRect().bottom,
                sameLine:buttons[0].getBoundingClientRect().top===buttons[1].getBoundingClientRect().top,
                extraControls:panel.querySelectorAll('label,input,.pd-coeff-period-preview').length,
                hiddenStatus:status.classList.contains('visually-hidden')&&status.getBoundingClientRect().height<=1,
                compact:panel.getBoundingClientRect().width<=170};
        });
    ''')
    assert len(result) == 2
    for cell in result:
        assert cell["source"] == "gs5"
        assert cell["options"] == ["СиПР (5 лет)", "ГС (10 лет)", "ГС (10 лет без min и max)", "Выбранный период", "Ручной ввод"]
        assert cell["icons"] == ["✓", "×"]
        assert cell["colors"] == ["rgb(25, 135, 84)", "rgb(220, 53, 69)"]
        assert cell["buttonFrames"] == [True, True]
        assert all(cell["labels"])
        assert cell["below"] and cell["sameLine"] and cell["compact"] and cell["hiddenStatus"]
        assert cell["extraControls"] == 0
    assert driver.execute_script("return window.requests") == []


def test_long_period_defaults_to_gs10_source_when_no_source_has_been_saved(period_browser):
    driver = period_browser
    open_summary(driver, saved_long_source=False)
    assert driver.execute_script("return document.querySelector('[data-coeff-period=medium] select').value") == "gs5"
    assert driver.execute_script("return document.querySelector('[data-coeff-period=long] select').value") == "gs10"


def test_long_source_column_tracks_the_long_period_button(period_browser):
    driver = period_browser
    open_summary(driver, show_period_toggle=True)
    hidden = driver.execute_script('''
        const table=document.getElementById('powerDemandSummaryTable');
        return {classHidden:table.classList.contains('pd-coeff-source-hide-long'),
            header:getComputedStyle(table.querySelector('th[data-coeff-source-period="long"]')).display,
            cell:getComputedStyle(table.querySelector('td[data-coeff-source-period="long"]')).display,
            colspan:table.querySelector('.power-demand-coeff-mixin-group-th').getAttribute('colspan')};
    ''')
    assert hidden == {"classHidden": True, "header": "none", "cell": "none", "colspan": "6"}
    driver.execute_script("document.querySelector('[data-coeff-seg=long]').click()")
    shown = driver.execute_script('''
        const table=document.getElementById('powerDemandSummaryTable');
        return {classHidden:table.classList.contains('pd-coeff-source-hide-long'),
            header:getComputedStyle(table.querySelector('th[data-coeff-source-period="long"]')).display,
            cell:getComputedStyle(table.querySelector('td[data-coeff-source-period="long"]')).display,
            colspan:table.querySelector('.power-demand-coeff-mixin-group-th').getAttribute('colspan')};
    ''')
    assert shown == {"classHidden": False, "header": "table-cell", "cell": "table-cell", "colspan": "7"}


def test_green_check_can_save_the_default_source_without_reselecting_it(period_browser):
    driver = period_browser
    open_summary(driver)
    assert driver.execute_script("return document.querySelector('[data-coeff-period=medium] .pd-coeff-period-apply').disabled") is False
    click(driver, "medium", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return window.requests.length===1&&!window.pdCoeffPeriods.hasDrafts()"))
    assert driver.execute_script("return window.requests[0].payload.source") == "gs5"
    assert values(driver) == ["0,840", "0.91", "0.84", "0.84", "0.84"]


def test_check_captures_an_updated_source_again_without_a_separate_preview_button(period_browser):
    driver = period_browser
    open_summary(driver)
    choose(driver, "long", "manual")
    click(driver, "long", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return !window.pdCoeffPeriods.hasDrafts()"))
    driver.execute_script('''
        const input=document.querySelector('.pd-coeff-manual-input');input.value='0,3';
        input.dispatchEvent(new Event('input',{bubbles:true}));
    ''')
    assert values(driver)[2:] == ["0,612"] * 3
    assert driver.execute_script("return window.requests.length") == 1
    click(driver, "long", "apply")
    WebDriverWait(driver, 3).until(lambda d: d.execute_script("return window.requests.length===2&&!window.pdCoeffPeriods.hasDrafts()"))
    assert values(driver)[2:] == ["0,300"] * 3
    assert values(driver)[:2] == ["0.84", "0.91"]
