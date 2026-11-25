const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname,
    '../../app/static/js/power_demand/demand_summary_client_render.js'), 'utf8');
const section = (start, end) => source.slice(source.indexOf(start), source.indexOf(end));

function setup(scope) {
    const elements = new Map();
    const requests = [];
    const merges = [];
    const renders = [];
    const element = id => {
        if (!elements.has(id)) elements.set(id, {
            id, disabled:false, hidden:true, style:{}, dataset:{ready:'1'}, attrs:{},
            setAttribute(name, value) { this.attrs[name] = value; },
            removeAttribute(name) { delete this.attrs[name]; }
        });
        return elements.get(id);
    };
    const context = vm.createContext({
        window:{}, shellConfig:{scope}, document:{getElementById:element},
        defaultSegments: () => ['core'],
        collectActiveOptionalSegmentsFromWindowFlags: () => ['calc_max', 'verify'],
        reapplyVisibilityAfterSegmentChange() {},
        renderSummaryTableBody(payload) { renders.push(payload); return Promise.resolve(); },
        fetchSegmentPayload(names) {
            return new Promise((resolve, reject) => requests.push({
                names:Array.from(names), reject,
                resolve() {
                    vm.runInContext('Object.assign(loadedSegments, ' +
                        JSON.stringify(Object.fromEntries(names.map(name => [name, true]))) + ')', context);
                    resolve({segments:names});
                }
            }));
        },
        mergeSegmentRowsIntoTbody: (tbody, payload) => merges.push({tbody, payload})
    });
    vm.runInContext(
        section('    function orderSegmentLoadNames', '    function baseVariantCodeForNtVariant') +
        section('    var loadedSegments =', '    function defaultSegments') +
        section('    function loadSegmentIntoTable', '    window.__pdPdSummaryRerenderTableBody') +
        section('    window.__pdSummaryEnsureSegments =', '    window.__pdSummarySegmentForParameterKey') +
        section('    function resetLoadedSegmentsState()', '    /**\n     * Active optional segments') +
        section('    window.__pdPdSummaryRefreshForRounding =', '    window.__pdPdSummaryRefreshAfterDataUpdate ='), context);
    return {context, element, requests, merges, renders, ensure:context.window.__pdSummaryEnsureSegments};
}

for (const scope of ['oes', 'fo', 'ez']) {
    test(`${scope}: optional segments use one request and one DOM merge`, async () => {
        const state = setup(scope);
        const done = state.ensure(['verify', 'chi', 'ee', 'nt_extra', 'calc_max', 'chi']);
        assert.equal(state.requests.length, 1);
        assert.deepEqual(state.requests[0].names, ['nt_extra', 'calc_max', 'ee', 'chi', 'verify']);
        assert.equal(state.element('pdPdSummaryTerritoryCompactToggle').disabled, true);
        assert.equal(state.element('powerDemandSummarySegmentLoadingOverlay').hidden, false);
        for (const suffix of ['Ee', 'Chi', 'NtDetail', 'CalcMax', 'Verification']) {
            assert.equal(state.element(`pdPdSummary${suffix}Toggle`).disabled, false);
        }
        state.requests[0].resolve();
        await done;
        assert.equal(state.merges.length, 1);
        assert.equal(state.element('powerDemandSummarySegmentLoadingOverlay').hidden, true);
        assert.equal(state.element('pdPdSummaryTerritoryCompactToggle').disabled, false);
        await state.ensure(['chi', 'ee']);
        assert.equal(state.requests.length, 1);
    });
}

for (const scope of ['oes', 'fo']) {
    test(`${scope}: combined consumption segments include the NT dependency`, async () => {
        const state = setup(scope);
        const done = state.ensure(['ee', 'chi']);
        assert.deepEqual(state.requests[0].names, ['nt_extra', 'ee', 'chi']);
        state.requests[0].resolve();
        await done;
    });
}

test('failed batch keeps existing rows and releases loading controls', async () => {
    const state = setup('ez');
    const done = state.ensure(['calc_max', 'verify']);
    state.requests[0].reject(new Error('connection lost'));
    await assert.rejects(done, /connection lost/);
    assert.equal(state.merges.length, 0);
    assert.equal(state.element('powerDemandSummarySegmentLoadingOverlay').hidden, true);
    assert.equal(state.element('pdPdSummaryTerritoryCompactToggle').disabled, false);
});


test('rounding reloads core and active optional rows in one render', async () => {
    const state = setup('oes');
    const done = state.context.window.__pdPdSummaryRefreshForRounding();
    assert.equal(state.requests.length, 1);
    assert.deepEqual(state.requests[0].names, ['core', 'calc_max', 'verify']);
    state.requests[0].resolve();
    await done;
    assert.equal(state.renders.length, 1);
    assert.equal(state.merges.length, 0);
});

test('rounding request failure does not replace the existing table', async () => {
    const state = setup('fo');
    const done = state.context.window.__pdPdSummaryRefreshForRounding();
    state.requests[0].reject(new Error('network failure'));
    await assert.rejects(done, /network failure/);
    assert.equal(state.renders.length, 0);
    assert.equal(state.merges.length, 0);
});


test('segment data waits for the complete core before merging', async () => {
    const state = setup('oes');
    let finishCore;
    state.context.window.__pdSummaryRowsReady = new Promise(resolve => { finishCore = resolve; });
    const done = state.ensure(['calc_max', 'verify']);
    state.requests[0].resolve();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(state.merges.length, 0);
    finishCore();
    await done;
    assert.equal(state.merges.length, 1);
});

test('an obsolete segment response cannot merge into a new pagination or rounding view', async () => {
    const state = setup('ez');
    const done = state.ensure(['calc_max', 'verify']);
    vm.runInContext('resetLoadedSegmentsState()', state.context);
    state.requests[0].resolve();
    await done;
    assert.equal(state.merges.length, 0);
});

function fetchSetup() {
    const calls = [];
    const context = vm.createContext({
        window:{location:{search:'?pd_page=1&pd_page_size=2'}}, URLSearchParams,
        effectiveEntityPaginationPageSize: () => 2,
        effectiveEntityPaginationPage: () => 1,
        buildDataUrl: names => '/data.json?pd_data_segments=' + names.join(','),
        fetch(url) { return new Promise((resolve, reject) => calls.push({url, resolve, reject})); }
    });
    vm.runInContext('var loadedSegments = {}; var segmentLoadPromises = {};' +
        section('    function fetchSegmentPayload', '    function loadSegmentIntoTable') +
        section('    function resetLoadedSegmentsState()', '    /**\n     * Active optional segments'), context);
    return {context, calls};
}

test('failed segment requests can be retried', async () => {
    const {context, calls} = fetchSetup();
    const failed = context.fetchSegmentPayload(['calc_max']);
    calls[0].reject(new Error('offline'));
    await assert.rejects(failed, /offline/);
    const retried = context.fetchSegmentPayload(['calc_max']);
    assert.equal(calls.length, 2);
    calls[1].resolve({ok:true, json:async () => ({ok:true})});
    await retried;
    assert.equal(vm.runInContext('loadedSegments.calc_max', context), true);
});

test('late fetch completion does not mark a reset view as loaded', async () => {
    const {context, calls} = fetchSetup();
    const done = context.fetchSegmentPayload(['verify']);
    vm.runInContext('resetLoadedSegmentsState()', context);
    calls[0].resolve({ok:true, json:async () => ({ok:true})});
    await done;
    assert.equal(vm.runInContext('loadedSegments.verify', context), undefined);
});
