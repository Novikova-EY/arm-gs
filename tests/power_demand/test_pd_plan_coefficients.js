const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname,
    '../../app/static/js/power_demand/demand_summary_client_render.js'), 'utf8');

class Element {
    constructor(tag) {
        this.tag = tag;
        this.children = [];
        this.attributes = {};
        this.className = '';
        this.classList = {
            add: name => { this.className += ' ' + name; },
            contains: name => this.className.split(/\s+/).includes(name),
        };
    }
    appendChild(child) { this.children.push(child); }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    getAttribute(name) { return this.attributes[name] ?? null; }
    removeAttribute(name) { delete this.attributes[name]; }
}

function setup(editable = true) {
    const context = vm.createContext({
        document: { createElement: tag => new Element(tag) },
        shellConfig: {},
        READONLY_KEYS: {},
        isSouthUesWithoutNtManualRow: () => false,
        isCoeffRoute: cfg => cfg.summary_route_variant === 'coeff',
        coeffBaseYear: () => 2025,
        coeffYearSegment: year => year <= 2025 ? 'reporting' : year <= 2031 ? 'medium' : 'long',
        coeffPlanHideYear: () => false,
        planHideYearCell: () => false,
        displayMwValueForRow: (_row, value) => value,
        summaryYearOutOfRange: () => false,
        applyCoeffManualYearHiddenClass() {},
        isFoCoeffCzTotalRow: () => false,
        isCoeffResSumCalcMaxRow: () => false,
        computeRowClasses: () => '',
        coeffKFormulaTooltip: () => '',
        setDataAttr: (element, key, value) => {
            if (value != null) element.setAttribute(key, value);
        },
    });
    for (const [start, end] of [
        ['function canEditSlice(', 'function isSouthUesWithoutNtManualRow('],
        ['function canEditCell(', 'function perimeterVariantYearOutOfRange('],
        ['function buildYearCell(', 'function appendCoeffMixinEmptyCells('],
        ['function appendCoeffMixinEmptyCells(', 'function buildCoeffKRowTr('],
        ['function buildCoeffKRowTr(', 'function buildPerimeterVariantCell('],
    ]) {
        vm.runInContext(source.slice(source.indexOf(start), source.indexOf(end)), context);
    }
    context.cfg = { can_edit_summary_cells: editable, summary_route_variant: 'coeff' };
    return context;
}

for (const [scope, model, key] of [
    ['oes', 'RegionalEnergySystemDemandParameter', 'combined_on_oes'],
    ['oes', 'UnionEnergySystemDemandParameter', 'combined_on_ees'],
    ['fo', 'FederalDistrictDemandParameter', 'combined_on_cz'],
    ['fo', 'RegionalEnergySystemDemandParameter', 'combined_on_fo'],
    ['ez', 'EnergyZoneDemandParameter', 'combined_on_ees'],
    ['ez', 'RegionalEnergySystemDemandParameter', 'combined_on_ez'],
]) {
    test(`${scope}/${model}: plan k is editable; ordinary combined MW stays read-only`, () => {
        const ctx = setup();
        const row = {
            demand_model_name: model, parameter_key: key, parent_fk_column: 'parent', parent_id: 7,
            year_values: ['800', '974,8', '1218,5'], year_row_ids: [1, 2, null],
            year_k_values: ['0,800', '0,812', '0,812'],
            year_k_full_tooltips: ['0,8', '0,812345', '0,812345'],
            year_coeff_k_stored: ['–', '0,812345', '0,812345'],
        };
        const years = [2025, 2026, 2035];
        const plan = {2026: true, 2035: true};
        const tr = ctx.buildCoeffKRowTr(row, ctx.cfg, years, plan);
        const cells = tr.children.slice(-3);
        assert.equal(cells[0].textContent, '0,800');
        assert.equal(cells[0].children.length, 0);
        for (const index of [1, 2]) {
            const input = cells[index].children[0];
            assert.equal(input.value, '0,812');
            assert.equal(input.attributes['data-parameter-key'], 'coeff_k_' + key);
            assert.equal(input.attributes['data-model'], model);
            assert.equal(input.attributes['data-slice'], String(years[index]));
            assert.equal(input.attributes['data-pd-medium-k-override'], '1');
            assert.equal(input.attributes.title, '0,812345');
            const mw = ctx.buildYearCell(row, years[index], index, ctx.cfg, plan);
            assert.equal(mw.children.length, 0);
            assert.equal(mw.textContent, row.year_values[index]);
        }
        assert.equal(ctx.buildYearCell(row, 2025, 0, ctx.cfg, plan).children[0].tag, 'input');
        ctx.cfg.summary_route_variant = 'max';
        assert.equal(ctx.buildYearCell(row, 2026, 1, ctx.cfg, plan).children[0].tag, 'input');
    });
}

test('dependent calculated rows stay visible in every plan year', () => {
    const ctx = setup();
    ctx.coeffManualVisibleYearRange = () => null;
    ctx.isTerritoryPlanInputEditable = () => false;
    const first = source.indexOf('function coeffPlanHideYear(');
    const last = source.indexOf('function computeRowClasses(', first);
    vm.runInContext(source.slice(first, last), ctx);
    for (const [model, key] of [
        ['UnionEnergySystemDemandParameter', 'calculated_max_power_mw'],
        ['UnionEnergySystemDemandParameter', 'calculated_combined_on_ees_mw'],
        ['FederalDistrictDemandParameter', 'calculated_max_power_mw'],
        ['EnergyZoneDemandParameter', 'calculated_max_power_mw'],
    ]) {
        for (const year of [2026, 2031, 2032, 2043, 2050]) {
            assert.equal(ctx.coeffPlanHideYear({demand_model_name: model, parameter_key: key},
                year, {[year]: true}, ctx.cfg, '100'), false);
        }
    }
});

test('plan-year max-power sum cells are editable inputs and carry save metadata', () => {
    const ctx = setup();
    const row = {
        demand_model_name: 'RegionalEnergySystemDemandParameter',
        parameter_key: 'max_power',
        pd_coeff_max_power_formula_kind: 'res_subject_combined_on_es',
        parent_fk_column: 'id_regional_energy_system', parent_id: 7,
        year_values: ['300'], year_numeric_tooltips: ['300.125'], year_row_ids: [42],
        entity_label: 'РЭС 7', parameter_label: 'Максимальное потребление мощности, МВт',
    };
    const cell = ctx.buildYearCell(row, 2026, 0, ctx.cfg, {2026: true});
    const input = cell.children[0];

    assert.equal(input.tag, 'input');
    assert.equal(input.readOnly, undefined);
    assert.equal(input.value, '300');
    assert.equal(input.className.includes('fuel-param-input'), true);
    assert.equal(input.attributes['data-pd-derived-max-power'], '1');
    assert.equal(input.attributes['data-model'], row.demand_model_name);
    assert.equal(input.attributes['data-parameter-key'], 'max_power');
    assert.equal(input.attributes['data-slice'], '2026');
    assert.equal(input.attributes['data-row-id'], '42');
    assert.equal(input.attributes['data-parent-fk'], 'id_regional_energy_system');
    assert.equal(input.attributes['data-parent-id'], '7');

    const viewContext = setup(false);
    const viewOnly = viewContext.buildYearCell(row, 2026, 0,
        viewContext.cfg, {2026: true});
    assert.equal(viewOnly.children[0].readOnly, true);
});

test('view-only users cannot edit plan k', () => {
    const ctx = setup(false);
    const tr = ctx.buildCoeffKRowTr({
        parameter_key: 'combined_on_fo', demand_model_name: 'RegionalEnergySystemDemandParameter',
        parent_id: 7, year_k_values: ['0,800'],
    }, ctx.cfg, [2026], {2026: true});
    assert.equal(tr.children.at(-1).textContent, '0,800');
    assert.equal(tr.children.at(-1).children.length, 0);
});

test('calculation verification rows are never editable', () => {
    const ctx = setup();
    const row = {
        parameter_key: 'verify_for_calculated_max_power_mw',
        demand_model_name: 'UnionEnergySystemDemandParameter',
        parent_fk_column: 'id_union_energy_system', parent_id: 7,
        year_values: ['10'], year_numeric_tooltips: ['10'], year_row_ids: [3],
        pd_pd_verify_for_row: true,
    };
    assert.equal(ctx.canEditCell(row, ctx.cfg), false);

    const yearCell = ctx.buildYearCell(row, 2026, 0, ctx.cfg, {2026: true});
    assert.equal(yearCell.children.length, 0);
    assert.equal(yearCell.textContent, '10');

    const coeffRow = ctx.buildCoeffKRowTr({
        ...row, year_k_values: ['0,100'], year_coeff_k_stored: ['0,1'],
    }, ctx.cfg, [2026], {2026: true});
    assert.equal(coeffRow.children.at(-1).children.length, 0);
    assert.equal(coeffRow.children.at(-1).textContent, '0,100');
});

const pageSource = fs.readFileSync(path.join(__dirname,
    '../../app/static/js/power_demand/demand_summary_page_main.js'), 'utf8').replace(/\r\n/g, '\n');

function setupSummaryValueComparison() {
    const first = pageSource.indexOf('    function normForCompare(s) {');
    const last = pageSource.indexOf('    var __pdSummaryPageCfg = {};', first);
    const context = vm.createContext({});
    vm.runInContext(pageSource.slice(first, last) +
        '\nglobalThis.summaryCellValuesEqual = summaryCellValuesEqual;', context);
    return context.summaryCellValuesEqual;
}

test('note comparisons preserve spaces and line breaks while numeric comparisons stay normalized', () => {
    const equal = setupSummaryValueComparison();
    const note = {dataset: {parameterKey: 'entity_note'}, getAttribute: () => 'entity_note',
        classList: {contains: () => false}};
    const numeric = {dataset: {parameterKey: 'max_power'}, getAttribute: () => 'max_power',
        classList: {contains: () => false}};
    assert.equal(equal(note, 'Line one\nLine two', 'Line one\nLine two'), true);
    assert.equal(equal(note, 'Line one\nLine two', 'Line one Line two'), false);
    assert.equal(equal(note, 'Note', 'Note '), false);
    assert.equal(equal(numeric, '1 200,0', '1200.0'), true);
});

function setupLiveCalculation(key, editable = true) {
    const handlers = {};
    function element(classes, attributes = {}) {
        const el = new Element('td');
        el.className = classes;
        Object.entries(attributes).forEach(([name, value]) => el.setAttribute(name, value));
        el.matches = selector => selector === 'tr.summary-row-param' && el.classList.contains('summary-row-param');
        return el;
    }
    const maxRow = element('summary-row-param', {'data-parameter-key': 'max_power', 'data-is-block-start': '1'});
    const mwRow = element('summary-row-param', {'data-parameter-key': key});
    const verifyRow = element('summary-row-param pd-pd-verify-for-row', {'data-pd-pd-verify-a': key});
    const kRow = element('summary-row-coeff-k', {'data-parameter-key': key});
    const rows = [maxRow, mwRow, verifyRow, kRow];
    rows.forEach((row, i) => {
        row.previousElementSibling = rows[i - 1] || null;
        row.nextElementSibling = rows[i + 1] || null;
    });
    const cells = [2026, 2035].map(year => {
        const segment = year === 2026 ? 'medium' : 'long';
        const input = element('pd-coeff-medium-k-input', {title: '0,812345'});
        input.value = '0,812';
        const k = element('summary-year-k-cell', {
            'data-summary-year': year, 'data-coeff-year-segment': segment, title: '0,812345',
        });
        const mw = element('summary-year-mw-cell', {'data-summary-year': year, 'data-coeff-year-segment': segment});
        const max = element('summary-year-mw-cell');
        max.textContent = '1200';
        max.querySelector = () => null;
        mw.textContent = '974,8';
        mw.querySelector = () => null;
        k.textContent = '0,812';
        k.querySelector = selector => editable && selector !== 'input.pd-coeff-display-k' ? input : null;
        input.closest = selector => selector === 'tr' ? kRow : selector === '.summary-year-k-cell' ? k : null;
        return {year, segment, input, k, mw, max};
    });
    function yearCell(selector, type) {
        const year = Number(selector.match(/data-summary-year="(\d+)"/)[1]);
        return cells.find(cell => cell.year === year)[type];
    }
    maxRow.querySelector = selector => yearCell(selector, 'max');
    mwRow.querySelector = selector => yearCell(selector, 'mw');
    kRow.querySelectorAll = selector => cells
        .filter(cell => selector.split(',').some(part =>
            part.includes('data-coeff-year-segment="' + cell.segment + '"') &&
            (!part.includes(':has(input.') || editable)))
        .map(cell => cell.k);
    const context = vm.createContext({
        table: {
            addEventListener: (name, listener) => { handlers[name] = listener; },
            querySelectorAll: () => [maxRow, mwRow],
        },
        document: {activeElement: null}, COEFF_K_CALC_DECIMAL_PLACES: 6,
        getRoundingDigits: () => 1,
        getRoundingDigitsK: () => 3,
        getCoeffSourceNumber: () => 0.75,
        isCoeffResSumCalcMaxRow: () => false,
        refreshCoeffAggregatedMwFromRes() {}, refreshCoeffYearKCells() {},
        refreshFoCoeffCzTotals() {}, refreshCoeffVerifyRows() {},
    });
    for (const [start, end] of [
        ['function applyThousandGrouping(', 'function formatMwForParameter('],
        ['function roundCoeffKCalc(', 'function selectedSampleYears('],
        ['function parseCellNumber(', 'function coeffMixinTrForMwTr('],
        ['function entityBlockFromRow(', 'function coeffUnionResSumYear('],
        ['function mwTrFromCoeffControl(', 'function updateMediumKFromMwInput('],
        ['        table.addEventListener("input", function (e) {\n            var t = e.target;\n            if (t && t.classList && t.classList.contains("pd-coeff-medium-k-input"))',
            '        table.addEventListener("change", function (e) {\n            var t = e.target;\n            if (t && t.classList && t.classList.contains("pd-coeff-medium-k-input"))'],
    ]) {
        const first = pageSource.indexOf(start);
        const last = pageSource.indexOf(end, first);
        assert.ok(first >= 0 && last > first, start);
        vm.runInContext(pageSource.slice(first, last), context);
    }
    return {context, cells, mwRow, input: target => handlers.input({target})};
}

for (const key of ['combined_on_oes', 'combined_on_ees', 'combined_on_fo', 'combined_on_cz', 'combined_on_ez']) {
    test(`${key}: input recalculates MW immediately in medium and long periods without blur or save`, () => {
        const state = setupLiveCalculation(key);
        for (const cell of state.cells) {
            state.context.document.activeElement = cell.input;
            for (const [value, expected] of [['0,5', '600,0'], ['0.75', '900,0'], ['0', '0,0'], ['', '–'], ['abc', '–']]) {
                cell.input.value = value;
                state.input(cell.input);
                assert.equal(cell.mw.textContent, expected);
                assert.equal(state.context.document.activeElement, cell.input);
                if (expected === '–') assert.equal(cell.mw.getAttribute('title'), null);
            }
        }
    });
}

test('live calculation uses the edited value instead of a stale tooltip, including clearing', () => {
    const state = setupLiveCalculation('combined_on_ees');
    const cell = state.cells[0];
    cell.input.setAttribute('data-pd-medium-k-override', '1');
    cell.input.value = '0,5';
    state.context.syncMediumMwFromKRow(state.mwRow);
    assert.equal(cell.mw.textContent, '600,0');
    cell.input.value = '';
    state.context.syncMediumMwFromKRow(state.mwRow);
    assert.equal(cell.mw.textContent, '–');
});

test('untouched plan coefficients keep their full precision rather than their rounded input display', () => {
    const state = setupLiveCalculation('combined_on_ees');
    state.context.syncMediumMwFromKRow(state.mwRow);
    state.cells.forEach(cell => assert.equal(cell.mw.textContent, '974,8'));
});

for (const editable of [true, false]) {
    test(`refresh preserves both plan periods instead of reapplying a live source (editable=${editable})`, () => {
        const state = setupLiveCalculation('combined_on_ees', editable);
        state.context.fillAndSyncMediumFromUsedCoeff();
        for (const cell of state.cells) {
            assert.equal(editable ? cell.input.value : cell.k.textContent, '0,812');
            assert.equal(cell.mw.textContent, '974,8');
        }
    });
}

for (const editable of [true, false]) {
    test(`selected coefficient preserves individual plan-year overrides (editable=${editable})`, () => {
        const state = setupLiveCalculation('combined_on_ees', editable);
        for (const cell of state.cells) {
            cell.input.value = '0,5';
            cell.input.setAttribute('data-pd-medium-k-override', '1');
            cell.k.textContent = '0,500';
            cell.k.setAttribute('title', '0,5');
            cell.k.setAttribute('data-pd-medium-k-override', '1');
        }
        state.context.fillAndSyncMediumFromUsedCoeff();
        state.cells.forEach(cell => {
            assert.equal(editable ? cell.input.value : cell.k.textContent, editable ? '0,5' : '0,500');
            assert.equal(cell.mw.textContent, '600,0');
        });
    });
}

for (const parameter of ['combined_on_oes', 'max_power', 'peak_datetime']) {
    test(`${parameter}: client rows reserve separate medium and long source columns`, () => {
        const ctx = setup();
        const row = {parameter_key: parameter, demand_model_name: 'RegionalEnergySystemDemandParameter'};
        const mwRow = new Element('tr');
        ctx.appendCoeffMixinEmptyCells(mwRow, row);
        assert.equal(mwRow.children.length, 7);
        assert.deepEqual(mwRow.children.slice(-2).map(cell => cell.getAttribute('data-coeff-source-period')), ['medium', 'long']);
        const kRow = ctx.buildCoeffKRowTr(row, ctx.cfg, [], {});
        assert.equal(kRow.children.length, 8);
        assert.deepEqual(kRow.children.slice(-2).map(cell => cell.getAttribute('data-coeff-source-period')), ['medium', 'long']);
    });
}
