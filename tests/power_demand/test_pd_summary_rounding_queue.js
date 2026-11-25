const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname,
    '../../app/static/js/power_demand/demand_summary_page_main.js'), 'utf8');
const roundingSource = source.slice(source.indexOf('    let roundingRefreshInProgress'),
    source.indexOf('    const roundingSelect'));
const tick = () => new Promise(resolve => setImmediate(resolve));

function setup(inputs = [], save = async () => true) {
    const refreshes = [];
    const alerts = [];
    const window = {
        location: { href: 'http://localhost/summary/?pd_page_size=2&pd_page=1' },
        history: { state: null, replaceState(_state, _title, url) { window.location.href = url; } },
        alert: message => alerts.push(message),
        __pdPdSummaryRefreshForRounding: () => new Promise((resolve, reject) => {
            refreshes.push({ resolve, reject });
        })
    };
    const table = { dataset: {}, querySelectorAll: () => inputs };
    const context = vm.createContext({
        window, table, URL, console: { error() {} }, clearTimeout,
        cellSaveTimers: new Map(), isPdSummaryHistInputAllowed: () => true,
        normForCompare: s => s.trim(),
        summaryCellValuesEqual: (_input, left, right) => left.trim() === right.trim(),
        saveSummaryCell: save
    });
    vm.runInContext('let roundingDigits = 1; let roundingDigitsK = 3;\n' + roundingSource, context);
    const queue = (select, parameter) => context.queueSummaryRoundingChange(select, parameter);
    return { window, table, queue, refreshes, alerts };
}

test('rounding keeps both controls enabled and coalesces queued changes independently', async () => {
    const state = setup();
    const mw = { value: '2', disabled: false };
    const k = { value: '2', disabled: false };
    const done = state.queue(mw, 'rounding_digits');
    assert.equal(state.refreshes.length, 1);
    assert.equal(mw.disabled, false);
    assert.equal(k.disabled, false);
    mw.value = '3';
    await state.queue(mw, 'rounding_digits');
    mw.value = '0';
    await state.queue(mw, 'rounding_digits');
    await state.queue(k, 'rounding_digits_k');
    state.refreshes[0].resolve();
    await tick();
    assert.equal(state.table.dataset.pdRoundingDigits, '0');
    assert.equal(state.refreshes.length, 2);
    state.refreshes[1].resolve();
    await tick();
    assert.equal(state.table.dataset.pdRoundingDigitsK, '2');
    state.refreshes[2].resolve();
    await done;
    const url = new URL(state.window.location.href);
    assert.equal(url.searchParams.get('rounding_digits'), '0');
    assert.equal(url.searchParams.get('rounding_digits_k'), '2');
    assert.equal(url.searchParams.get('pd_page_size'), '2');
    assert.equal(mw.value, '0');
    assert.deepEqual(state.alerts, []);
});

test('failed refresh rolls back applied state without losing a newer selection and allows retry', async () => {
    const state = setup();
    const select = { value: '2', disabled: false };
    const done = state.queue(select, 'rounding_digits');
    select.value = '3';
    await state.queue(select, 'rounding_digits');
    state.refreshes[0].reject(new Error('network failure'));
    await tick();
    assert.equal(select.value, '3');
    assert.equal(state.table.dataset.pdRoundingDigits, '3');
    state.refreshes[1].resolve();
    await done;
    assert.deepEqual(state.alerts, ['network failure']);
    select.value = '0';
    const retry = state.queue(select, 'rounding_digits');
    state.refreshes[2].resolve();
    await retry;
    assert.equal(state.table.dataset.pdRoundingDigits, '0');
    assert.equal(select.disabled, false);
});

test('unsaved cells are saved before refreshing and a save failure preserves the table', async () => {
    let finishSave;
    const input = { value: 'changed', getAttribute: () => 'initial' };
    const state = setup([input], () => new Promise(resolve => { finishSave = resolve; }));
    const select = { value: '2', disabled: false };
    const done = state.queue(select, 'rounding_digits');
    assert.equal(state.refreshes.length, 0);
    finishSave(false);
    await done;
    assert.equal(state.refreshes.length, 0);
    assert.equal(select.value, '1');
    assert.equal(input.value, 'changed');
    assert.equal(new URL(state.window.location.href).searchParams.has('rounding_digits'), false);
});
