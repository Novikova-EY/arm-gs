const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('app/static/js/electrical_intensity/live_save.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));

function start(field, fetch) {
    const events = {};
    const saveStates = [];
    const container = {
        dataset: {
            eiTerritoryKind: 'fd',
            eiTerritoryId: '4',
            eiVedId: '9',
            eiRowKind: 'graph_point',
            eiCellOrigValue: '0,15',
            eiCellGpHadDisplay: '1',
            eiCellExclude: '0',
            ecSummaryColYear: '2024'
        },
        querySelectorAll: () => [],
        querySelector: () => null
    };
    field.closest = selector => selector === 'td.summary-year-cell' ? container : null;
    const table = {
        dataset: { saveCellUrl: '/save-cell', csrfToken: 'csrf' },
        querySelectorAll: selector => selector === '.lt-ei-graph-point-exclude-toggle' ? [] : [field],
        addEventListener: (name, callback) => { events[name] = callback; }
    };
    let saver;
    const window = {
        bindConsumptionLiveSave(root, selector, save) {
            saver = save;
            return { save };
        },
        addEventListener() {}
    };
    const context = vm.createContext({
        window,
        document: {
            readyState: 'complete',
            getElementById: id => id === 'powerDemandSummaryTable' ? table : {},
            dispatchEvent: event => saveStates.push(event.detail.active)
        },
        CustomEvent,
        FormData,
        fetch
    });
    vm.runInContext(source, context);
    return {
        save: value => saver(value),
        saveStates
    };
}

function input(value) {
    return {
        name: 'cell_value[]',
        value,
        defaultValue: value,
        dataset: { initial: value },
        closest: () => null
    };
}

test('electrical intensity save snapshots each value and exposes pending saves to refresh', async () => {
    const field = input('0,15');
    const requests = [];
    const completions = [];
    const ui = start(field, (url, options) => {
        requests.push({
            value: options.body.get('cell_value[]'),
            territory: options.body.get('territory_id[]'),
            ved: options.body.get('cell_ved_id[]'),
            rowKind: options.body.get('row_kind[]'),
            year: options.body.get('cell_year[]')
        });
        return new Promise(resolve => completions.push(resolve));
    });

    field.value = '0,17';
    const firstSave = ui.save(field);
    await tick();
    field.value = '0,25';
    completions[0]({ ok: true, json: async () => ({ ok: true }) });
    await firstSave;

    assert.deepEqual(requests, [{
        value: '0,17', territory: '4', ved: '9', rowKind: 'graph_point', year: '2024'
    }]);
    assert.equal(field.dataset.initial, '0,17');
    assert.equal(field.value, '0,25');

    const secondSave = ui.save(field);
    await tick();
    assert.deepEqual(requests.map(request => request.value), ['0,17', '0,25']);
    completions[1]({ ok: true, json: async () => ({ ok: true }) });
    await secondSave;

    assert.equal(field.dataset.initial, '0,25');
    assert.deepEqual(ui.saveStates, [true, false, true, false]);
});

test('clearing an elasticity point sends an empty value and records the saved blank', async () => {
    const field = input('0,15');
    let request;
    const ui = start(field, async (_url, options) => {
        request = options.body;
        return { ok: true, json: async () => ({ ok: true, updated: 1 }) };
    });

    field.value = '';
    await ui.save(field);

    assert.equal(request.get('cell_value[]'), '');
    assert.equal(request.get('cell_orig_value[]'), '0,15');
    assert.equal(request.get('cell_gp_had_display[]'), '1');
    assert.equal(request.get('cell_exclude[]'), '0');
    assert.equal(field.dataset.initial, '');
    assert.equal(field.closest('td.summary-year-cell').dataset.eiCellGpHadDisplay, '0');
});

test('data refresh waits for an active cell save before checking for unsaved edits', async () => {
    const source = fs.readFileSync('app/static/js/energy_balance/data_refresh.js', 'utf8');
    const listeners = new Map();
    const requests = [];
    let reloads = 0;
    let confirmations = 0;
    const button = {
        addEventListener: (name, callback) => { button.click = callback; },
        classList: { add() {}, remove() {}, toggle() {} }
    };
    const status = { textContent: '' };
    const loadedAt = { textContent: '' };
    const root = { dataset: { csrfToken: 'csrf' } };
    const config = { revision: '1:data:1', statusUrl: '/revision', refreshUrl: '/refresh' };
    const document = {
        hidden: false,
        addEventListener(name, callback) {
            const callbacks = listeners.get(name) || [];
            callbacks.push(callback);
            listeners.set(name, callbacks);
        },
        removeEventListener(name, callback) {
            listeners.set(name, (listeners.get(name) || []).filter(item => item !== callback));
        },
        querySelectorAll: () => [],
        querySelector: () => null,
        getElementById(id) {
            return {
                energyBalanceDataRefresh: root,
                'energy-balance-refresh-config': { textContent: JSON.stringify(config) },
                energyBalanceRefreshButton: button,
                energyBalanceRefreshStatus: status,
                dataRefreshLoadedAt: loadedAt
            }[id] || null;
        }
    };
    const window = {
        confirm() { confirmations++; return true; },
        setInterval() {},
        addEventListener() {},
        location: { reload() { reloads++; } }
    };
    vm.runInNewContext(source, {
        document,
        window,
        fetch: async url => {
            requests.push(url);
            return { ok: true, redirected: false, json: async () => ({ ok: true, revision: '1:data:1' }) };
        },
        URL,
        Intl
    });

    for (const callback of listeners.get('module-data:saving') || []) {
        callback({ detail: { active: true } });
    }
    const refreshing = button.click();
    await tick();
    assert.deepEqual(requests, []);
    assert.equal(confirmations, 0);

    for (const callback of listeners.get('module-data:saving') || []) {
        callback({ detail: { active: false } });
    }
    await refreshing;
    assert.deepEqual(requests, ['/refresh']);
    assert.equal(confirmations, 0);
    assert.equal(reloads, 1);
});
