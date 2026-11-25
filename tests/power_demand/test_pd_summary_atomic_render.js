const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname,
    '../../app/static/js/power_demand/demand_summary_client_render.js'), 'utf8');
const renderSource = source.slice(source.indexOf('    var RENDER_ROWS_CHUNK_SIZE'),
    source.indexOf('    var currentEntityPagination'));

function setup({hidden = false, failAt = -1} = {}) {
    const frames = [];
    const commits = [];
    const events = [];
    const oldRows = [{id:'existing-row'}];
    const tbody = {
        children:oldRows,
        replaceChildren(fragment) {
            this.children = fragment.children || [fragment];
            commits.push(this.children.slice());
        }
    };
    const fragment = () => ({children:[], appendChild(node) { this.children.push(node); }});
    const context = vm.createContext({
        window:{requestAnimationFrame:callback => frames.push(callback),
            setTimeout:callback => frames.push(callback)},
        document:{
            visibilityState:hidden ? 'hidden' : 'visible',
            getElementById:() => tbody,
            createDocumentFragment:fragment,
            createElement:fragment,
            dispatchEvent:event => events.push(event.type)
        },
        CustomEvent:class { constructor(type) { this.type = type; } },
        console:{error() {}},
        prepareRowsForClientRender:rows => rows,
        isCoeffRoute:() => true,
        buildRowNodes(row) {
            if (row.id === failAt) throw new Error('row render failed');
            return [row, {id:row.id, coefficient:true}];
        },
        finishSummaryTableBodyRender() { events.push('finalized:' + tbody.children.length); }
    });
    vm.runInContext(renderSource, context);
    return {context, frames, commits, events, oldRows, tbody};
}

for (const hidden of [false, true]) {
    test(`large render commits complete blocks once (hidden=${hidden})`, async () => {
        const state = setup({hidden});
        const rows = Array.from({length:130}, (_, id) => ({id}));
        const done = state.context.renderSummaryTableBody({summary_rows:rows});
        assert.equal(state.commits.length, 0);
        while (state.frames.length) {
            assert.equal(state.tbody.children, state.oldRows);
            state.frames.shift()();
            if (state.frames.length) assert.equal(state.commits.length, 0);
        }
        await done;
        assert.equal(state.commits.length, 1);
        assert.equal(state.tbody.children.length, rows.length * 2);
        assert.deepEqual(state.events, ['finalized:260', 'pd-summary-first-chunk-rendered']);
    });
}

test('a failed detached render keeps the old body and does not announce readiness', async () => {
    const state = setup({failAt:25});
    const done = state.context.renderSummaryTableBody({
        summary_rows:Array.from({length:40}, (_, id) => ({id}))
    });
    while (state.frames.length) state.frames.shift()();
    await assert.rejects(done, /row render failed/);
    assert.equal(state.tbody.children, state.oldRows);
    assert.equal(state.commits.length, 0);
    assert.deepEqual(state.events, []);
});

test('small and empty tables are finalized before being announced as ready', async () => {
    for (const rows of [[], [{id:1}]]) {
        const state = setup();
        await state.context.renderSummaryTableBody({summary_rows:rows});
        assert.equal(state.commits.length, 1);
        assert.match(state.events[0], /^finalized:/);
        assert.equal(state.events[1], 'pd-summary-first-chunk-rendered');
    }
});
