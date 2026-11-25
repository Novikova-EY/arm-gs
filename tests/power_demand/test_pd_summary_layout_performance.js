const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname,
    '../../app/static/js/power_demand/demand_summary_page_layout.js'), 'utf8');
const clipSource = source.slice(0, source.indexOf('\nif (powerDemandSummaryScrollWrap)'));

test('sticky header clipping batches reads before writes and skips unchanged styles', () => {
    const operations = [];
    const headers = [
        { left: 110, width: 100, expected: '' },
        { left: 10, width: 80, expected: 'inset(0 0 0 100%)' },
        { left: 80, width: 80, expected: 'inset(0 0 0 30px)' }
    ].map((rect, index) => {
        let clipPath = '';
        return {
            expected: rect.expected,
            getBoundingClientRect() { operations.push('read'); return rect; },
            style: {
                get clipPath() { return clipPath; },
                set clipPath(value) { operations.push('write'); clipPath = value; }
            }
        };
    });
    const table = {
        classList: { contains: () => true },
        querySelector: () => ({ getBoundingClientRect: () => ({ right: 110 }) }),
        querySelectorAll: () => headers
    };
    const wrap = { getBoundingClientRect: () => ({ left: 0 }) };
    const context = {
        window: {},
        document: { getElementById: id => id === 'powerDemandSummaryScrollWrap' ? wrap : table }
    };
    vm.runInNewContext(clipSource, context);
    context.window.__pdCoeffClipStickyLeadHeaders();
    assert.deepEqual(operations, ['read', 'read', 'read', 'write', 'write']);
    headers.forEach(header => assert.equal(header.style.clipPath, header.expected));
    operations.length = 0;
    context.window.__pdCoeffClipStickyLeadHeaders();
    assert.deepEqual(operations, ['read', 'read', 'read']);
});


test('note heights are measured after the final block borders are applied', () => {
    const layout = source.slice(source.indexOf('        function repositionEntityCellsAndRowspans()'),
        source.indexOf('        if (!summaryTable.dataset.pdNoteFieldInputBound)'));
    const operations = [];
    const tbody = { querySelectorAll: () => [] };
    const context = vm.createContext({
        summaryTable:{querySelector: () => tbody},
        clearSummaryNoteFieldHeights: () => operations.push('reset'),
        clampRowspansBeforeAggregationHeaders: () => operations.push('rowspans'),
        applyPdBlockRowBackgrounds: () => operations.push('backgrounds'),
        applyPdEntityLevelBorders: () => operations.push('borders'),
        syncSummaryNoteFieldHeights: () => operations.push('measure')
    });
    vm.runInContext(layout + ';repositionEntityCellsAndRowspans();', context);
    assert.deepEqual(operations, ['reset', 'rowspans', 'backgrounds', 'borders', 'measure']);
});


test('sticky row offsets measure every row before setting inherited CSS variables', () => {
    const template = fs.readFileSync(path.join(__dirname, '../../app/templates/base.html'), 'utf8');
    const start = template.indexOf('            function visibleTheadBodyRows');
    const end = template.indexOf('            window.armGsApplyStickyTheadOffsets');
    const source = template.slice(start, end);
    const operations = [];
    const values = {};
    const rows = [0, 30, 60, 90].map(top => ({
        getClientRects: () => [{}],
        get offsetTop() { operations.push('read'); return top; },
        cells: [{rowSpan:1, get offsetHeight() { operations.push('read'); return 30; }}]
    }));
    const table = {
        tHead: {rows, offsetHeight:120},
        style: {
            removeProperty: name => { delete values[name]; },
            setProperty: (name, value) => { operations.push('write'); values[name] = value; }
        }
    };
    const context = vm.createContext({document:{querySelectorAll: () => [table]}});
    vm.runInContext(source + ';applyStickyTheadOffsets();', context);
    const firstWrite = operations.indexOf('write');
    assert.ok(firstWrite > 0);
    assert.ok(operations.slice(firstWrite).every(operation => operation === 'write'));
    assert.equal(values['--sticky-thead-row1-top'], '0px');
    assert.equal(values['--sticky-thead-row2-top'], '29px');
    assert.equal(values['--sticky-thead-row1-height'], '29px');
    assert.equal(values['--sticky-thead-row3-offset'], '59px');
    assert.equal(values['--sticky-thead-row4-offset'], '89px');
});
